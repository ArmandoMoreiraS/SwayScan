/*
  =====================================================================
  SwayScan - firmware principal (ESP32 DevKit 38 pines + 4x HX711)

  Cumple docs/contratos/esp32-backend-v1.md (versión 1.0, lecturas crudas, D-009):
    presentacion -> al conectar
    muestra      -> 10 Hz, solo entre "iniciar" aceptado y "detener"
    respuesta    -> a iniciar / detener / tarar
  Envía cuentas CRUDAS del HX711 (sin tara, sin factor, sin promediar).
  La calibración y el cero se aplican en el backend.

  Transportes (se elige al compilar, ver platformio.ini):
    TRANSPORTE_USB  (etapa 1): cada mensaje es UNA línea JSON por Serial a 115200.
                    Las líneas que empiezan con '#' son comentarios de depuración.
                    El puente de la PC envía {"tipo":"presentar"} cuando abre su
                    WebSocket: el ESP32 reinicia su estado y manda la presentacion.
    TRANSPORTE_WIFI (etapa 2): cliente WebSocket de ws://<backend>/ws/dispositivo.
                    WiFi y backend se configuran con WiFiManager (red "SwayScan-config";
                    se abre si no hay configuración o con BOOT pulsado al arrancar).
                    Nunca imprime la contraseña WiFi.
  =====================================================================
*/

#include <Arduino.h>
#include <ArduinoJson.h>
#include "HX711.h"

#if defined(TRANSPORTE_WIFI)
#include <WiFi.h>
#include <WiFiManager.h>
#include <WebSocketsClient.h>
#include <Preferences.h>
#elif !defined(TRANSPORTE_USB)
#error "Definir TRANSPORTE_USB o TRANSPORTE_WIFI (ver platformio.ini)"
#endif

// ---------------------------------------------------------------------------
// Pines (mismos que firmware/esp32code; no cambiar sin petición explícita)
// ---------------------------------------------------------------------------
const int DOUT_1 = 18, SCK_1 = 19;
const int DOUT_2 = 14, SCK_2 = 27;
const int DOUT_3 = 26, SCK_3 = 25;
const int DOUT_4 = 33, SCK_4 = 32;

const int PIN_DOUT[4] = {DOUT_1, DOUT_2, DOUT_3, DOUT_4};
const int PIN_SCK[4]  = {SCK_1, SCK_2, SCK_3, SCK_4};
const char *NOMBRE_CELDA[4] = {"C1", "C2", "C3", "C4"};

// ---------------------------------------------------------------------------
// Constantes del contrato
// ---------------------------------------------------------------------------
const char *VERSION_CONTRATO = "1.0";
#if defined(TRANSPORTE_WIFI)
const char *VERSION_FIRMWARE = "swayscan-fw-0.2-wifi";
#else
const char *VERSION_FIRMWARE = "swayscan-fw-0.2-usb";
#endif

const unsigned long INTERVALO_MUESTRA_MS = 100;  // 10 Hz
const int LECTURAS_TARA_POR_DEFECTO = 30;
const int LECTURAS_TARA_MAX = 40;                // 40 a 10 SPS = 4 s (< 5 s de espera)
const unsigned long TIEMPO_MAX_TARA_MS = 4700;
const unsigned long CELDA_SIN_DATOS_MS = 1000;   // aviso por Serial

// ---------------------------------------------------------------------------
// Estado
// ---------------------------------------------------------------------------
HX711 celdas[4];

long ultimaLectura[4] = {0, 0, 0, 0};
bool tieneLectura[4] = {false, false, false, false};
unsigned long tUltimaLectura[4] = {0, 0, 0, 0};
unsigned long tUltimoAviso = 0;

bool conectado = false;
bool pruebaActiva = false;
String pruebaId;
uint32_t seq = 0;
unsigned long tProximaMuestra = 0;

bool taraEnCurso = false;
String taraIdComando;
int taraLecturas = 0;
int64_t taraSuma[4];
int taraCuenta[4];
unsigned long taraInicio = 0;

// ---------------------------------------------------------------------------
// Transporte: enviar una línea/trama de texto
// ---------------------------------------------------------------------------
#if defined(TRANSPORTE_WIFI)
WebSocketsClient ws;
void enviarTexto(const String &texto) { ws.sendTXT(texto.c_str(), texto.length()); }
#else
void enviarTexto(const String &texto) { Serial.println(texto); }
#endif

void enviar(JsonDocument &doc) {
    String texto;
    serializeJson(doc, texto);
    enviarTexto(texto);
}

// ---------------------------------------------------------------------------
// Mensajes al backend
// ---------------------------------------------------------------------------
void enviarPresentacion() {
    JsonDocument doc;
    doc["tipo"] = "presentacion";
    doc["contrato"] = VERSION_CONTRATO;
    doc["firmware"] = VERSION_FIRMWARE;
    doc["origen"] = "real";
    enviar(doc);
}

void responder(const String &id, const char *resultado, const char *motivo = nullptr) {
    JsonDocument doc;
    doc["tipo"] = "respuesta";
    doc["id"] = id;
    doc["resultado"] = resultado;
    if (motivo) doc["motivo"] = motivo;
    enviar(doc);
}

void enviarMuestra() {
    JsonDocument doc;
    doc["tipo"] = "muestra";
    doc["prueba_id"] = pruebaId;
    doc["seq"] = seq;
    doc["t_ms"] = (uint32_t)millis();
    JsonObject crudo = doc["celdas_crudo"].to<JsonObject>();
    for (int i = 0; i < 4; i++) crudo[NOMBRE_CELDA[i]] = (int32_t)ultimaLectura[i];
    doc["origen"] = "real";
    enviar(doc);
    seq++;
}

// ---------------------------------------------------------------------------
// Comandos del backend
// ---------------------------------------------------------------------------
void detenerPrueba() {
    pruebaActiva = false;
    pruebaId = "";
    seq = 0;
}

void cancelarTara() {
    taraEnCurso = false;
    taraIdComando = "";
}

// Nueva conexión: se arranca sin prueba (contrato, sección 2) y se presenta
void nuevaConexion() {
    conectado = true;
    detenerPrueba();
    cancelarTara();
    enviarPresentacion();
}

void comandoIniciar(const String &id, const String &idPrueba) {
    if (idPrueba.length() != 36) { responder(id, "rechazado", "prueba_id_invalido"); return; }
    if (taraEnCurso) { responder(id, "rechazado", "tara_en_curso"); return; }
    if (pruebaActiva && idPrueba != pruebaId) { responder(id, "rechazado", "otra_prueba_activa"); return; }
    if (!pruebaActiva) {
        pruebaActiva = true;
        pruebaId = idPrueba;
        seq = 0;
        tProximaMuestra = millis();
    }
    responder(id, "aceptado");
    Serial.printf("# Prueba iniciada: %s\n", pruebaId.c_str());
}

void comandoDetener(const String &id, const String &idPrueba) {
    if (!pruebaActiva || idPrueba != pruebaId) { responder(id, "rechazado", "prueba_no_activa"); return; }
    Serial.printf("# Prueba detenida: %s (%lu muestras)\n", pruebaId.c_str(), (unsigned long)seq);
    detenerPrueba();
    responder(id, "aceptado");
}

void comandoTarar(const String &id, int lecturas) {
    if (pruebaActiva) { responder(id, "rechazado", "prueba_activa"); return; }
    if (taraEnCurso) { responder(id, "rechazado", "tara_en_curso"); return; }
    if (lecturas < 1) lecturas = LECTURAS_TARA_POR_DEFECTO;
    if (lecturas > LECTURAS_TARA_MAX) lecturas = LECTURAS_TARA_MAX;
    taraEnCurso = true;
    taraIdComando = id;
    taraLecturas = lecturas;
    taraInicio = millis();
    for (int i = 0; i < 4; i++) { taraSuma[i] = 0; taraCuenta[i] = 0; }
    Serial.printf("# Tara: midiendo vacio (%d lecturas por celda)...\n", lecturas);
}

// Se llama en cada loop; responde cuando las 4 celdas tienen sus lecturas
void avanzarTara() {
    if (!taraEnCurso) return;
    bool completa = true;
    for (int i = 0; i < 4; i++) if (taraCuenta[i] < taraLecturas) completa = false;

    if (completa) {
        JsonDocument doc;
        doc["tipo"] = "respuesta";
        doc["id"] = taraIdComando;
        doc["resultado"] = "terminado";
        JsonObject vacio = doc["vacio_crudo"].to<JsonObject>();
        for (int i = 0; i < 4; i++) {
            double media = (double)taraSuma[i] / taraCuenta[i];
            vacio[NOMBRE_CELDA[i]] = round(media * 10.0) / 10.0;
        }
        doc["lecturas"] = taraLecturas;
        enviar(doc);
        Serial.println("# Tara terminada.");
        cancelarTara();
    } else if (millis() - taraInicio > TIEMPO_MAX_TARA_MS) {
        responder(taraIdComando, "rechazado", "celdas_sin_lecturas");
        Serial.printf("# Tara rechazada: lecturas C1=%d C2=%d C3=%d C4=%d de %d\n",
                      taraCuenta[0], taraCuenta[1], taraCuenta[2], taraCuenta[3], taraLecturas);
        cancelarTara();
    }
}

void procesarMensaje(const char *datos, size_t largo) {
    JsonDocument doc;
    if (deserializeJson(doc, datos, largo)) { Serial.println("# Mensaje no es JSON valido, ignorado"); return; }
    String tipo = doc["tipo"] | "";

#if defined(TRANSPORTE_USB)
    // Solo USB: el puente avisa que abrió (o reabrió) su WebSocket con el backend
    if (tipo == "presentar") { nuevaConexion(); Serial.println("# Presentacion enviada"); return; }
#endif

    String id = doc["id"] | "";
    if (id.length() == 0) return;  // sin id no se puede responder

    if (tipo == "iniciar")       comandoIniciar(id, doc["prueba_id"] | "");
    else if (tipo == "detener")  comandoDetener(id, doc["prueba_id"] | "");
    else if (tipo == "tarar")    comandoTarar(id, doc["lecturas"] | LECTURAS_TARA_POR_DEFECTO);
    else                         responder(id, "rechazado", "comando_desconocido");
}

// ---------------------------------------------------------------------------
// Transporte USB: lectura de líneas por Serial
// ---------------------------------------------------------------------------
#if defined(TRANSPORTE_USB)
char bufferLinea[512];
size_t largoLinea = 0;
bool lineaDesbordada = false;

void atenderSerial() {
    while (Serial.available()) {
        char c = (char)Serial.read();
        if (c == '\r') continue;
        if (c == '\n') {
            if (!lineaDesbordada && largoLinea > 0) procesarMensaje(bufferLinea, largoLinea);
            if (lineaDesbordada) Serial.println("# Linea demasiado larga, ignorada");
            largoLinea = 0;
            lineaDesbordada = false;
        } else if (largoLinea < sizeof(bufferLinea) - 1) {
            bufferLinea[largoLinea++] = c;
        } else {
            lineaDesbordada = true;
        }
    }
}
#endif

// ---------------------------------------------------------------------------
// Transporte WiFi: WiFiManager + WebSocket
// ---------------------------------------------------------------------------
#if defined(TRANSPORTE_WIFI)
const char *RUTA_WS = "/ws/dispositivo";
const uint16_t PUERTO_POR_DEFECTO = 8000;
const int PIN_BOTON_CONFIG = 0;  // botón BOOT de la placa

Preferences prefs;
char direccionBackend[65] = "";   // "ip:puerto" o "ws://ip:puerto"
bool guardarParametros = false;

void configurarRed() {
    prefs.begin("swayscan", false);
    String guardada = prefs.getString("backend", "");
    guardada.toCharArray(direccionBackend, sizeof(direccionBackend));

    WiFiManager wm;
    WiFiManagerParameter paramBackend("backend", "Backend (ip:puerto, p. ej. 192.168.1.50:8000)",
                                      direccionBackend, sizeof(direccionBackend) - 1);
    wm.addParameter(&paramBackend);
    wm.setSaveParamsCallback([]() { guardarParametros = true; });
    wm.setConfigPortalTimeout(180);  // 3 min y reinicia si nadie configura

    pinMode(PIN_BOTON_CONFIG, INPUT_PULLUP);
    bool forzarPortal = (digitalRead(PIN_BOTON_CONFIG) == LOW) || strlen(direccionBackend) == 0;

    bool ok;
    if (forzarPortal) {
        Serial.println("# Abriendo portal de configuracion: conectate a la red WiFi 'SwayScan-config'");
        ok = wm.startConfigPortal("SwayScan-config");
    } else {
        Serial.println("# Conectando a la WiFi guardada...");
        ok = wm.autoConnect("SwayScan-config");
    }

    if (guardarParametros) {
        strncpy(direccionBackend, paramBackend.getValue(), sizeof(direccionBackend) - 1);
        direccionBackend[sizeof(direccionBackend) - 1] = '\0';
        prefs.putString("backend", direccionBackend);
        Serial.printf("# Backend guardado: %s\n", direccionBackend);
    }
    prefs.end();

    if (!ok || strlen(direccionBackend) == 0) {
        Serial.println("# Sin WiFi o sin backend configurado. Reiniciando...");
        delay(1000);
        ESP.restart();
    }

    // Solo se imprime la red y la IP, nunca la contraseña
    Serial.printf("# WiFi conectada a '%s', IP %s\n", WiFi.SSID().c_str(), WiFi.localIP().toString().c_str());
}

// Separa "ws://host:puerto/..." o "host:puerto" en host y puerto
void separarDireccion(const char *dir, String &host, uint16_t &puerto) {
    String s = String(dir);
    s.trim();
    if (s.startsWith("ws://")) s = s.substring(5);
    int barra = s.indexOf('/');
    if (barra >= 0) s = s.substring(0, barra);
    int dosPuntos = s.lastIndexOf(':');
    if (dosPuntos > 0) {
        host = s.substring(0, dosPuntos);
        puerto = (uint16_t)s.substring(dosPuntos + 1).toInt();
        if (puerto == 0) puerto = PUERTO_POR_DEFECTO;
    } else {
        host = s;
        puerto = PUERTO_POR_DEFECTO;
    }
}

void eventoWs(WStype_t tipo, uint8_t *datos, size_t largo) {
    switch (tipo) {
        case WStype_CONNECTED:
            Serial.println("# WebSocket conectado; enviando presentacion");
            nuevaConexion();
            break;
        case WStype_DISCONNECTED:
            if (conectado) Serial.println("# WebSocket desconectado; reintentando...");
            conectado = false;
            detenerPrueba();
            cancelarTara();
            break;
        case WStype_TEXT:
            procesarMensaje((const char *)datos, largo);
            break;
        default:
            break;
    }
}
#endif

// ---------------------------------------------------------------------------
// Lectura de celdas (no bloqueante)
// ---------------------------------------------------------------------------
void leerCeldas() {
    for (int i = 0; i < 4; i++) {
        if (celdas[i].is_ready()) {
            long v = celdas[i].read();  // cuentas crudas de 24 bits con signo
            ultimaLectura[i] = v;
            tieneLectura[i] = true;
            tUltimaLectura[i] = millis();
            if (taraEnCurso && taraCuenta[i] < taraLecturas) {
                taraSuma[i] += v;
                taraCuenta[i]++;
            }
        }
    }

    // Aviso si una celda deja de responder (p. ej. falla de soldadura)
    if (millis() - tUltimoAviso > 5000) {
        for (int i = 0; i < 4; i++) {
            if (!tieneLectura[i] || millis() - tUltimaLectura[i] > CELDA_SIN_DATOS_MS) {
                Serial.printf("# AVISO: %s sin lecturas\n", NOMBRE_CELDA[i]);
                tUltimoAviso = millis();
            }
        }
    }
}

// ---------------------------------------------------------------------------
void setup() {
    Serial.begin(115200);
    delay(300);
    Serial.printf("# SwayScan %s (contrato %s)\n", VERSION_FIRMWARE, VERSION_CONTRATO);

    for (int i = 0; i < 4; i++) {
        celdas[i].begin(PIN_DOUT[i], PIN_SCK[i]);
        delay(50);
    }

#if defined(TRANSPORTE_WIFI)
    configurarRed();
    String host;
    uint16_t puerto;
    separarDireccion(direccionBackend, host, puerto);
    Serial.printf("# Conectando a ws://%s:%u%s\n", host.c_str(), puerto, RUTA_WS);
    ws.begin(host, puerto, RUTA_WS);
    ws.onEvent(eventoWs);
    ws.setReconnectInterval(3000);
    ws.enableHeartbeat(15000, 3000, 2);
#else
    // USB: se presenta al arrancar; el puente puede pedir otra con {"tipo":"presentar"}
    nuevaConexion();
#endif
}

void loop() {
#if defined(TRANSPORTE_WIFI)
    ws.loop();
#else
    atenderSerial();
#endif
    leerCeldas();
    avanzarTara();

    if (pruebaActiva && conectado && (long)(millis() - tProximaMuestra) >= 0) {
        tProximaMuestra += INTERVALO_MUESTRA_MS;
        // Si el loop se atrasó mucho, se resincroniza en vez de enviar ráfagas
        if ((long)(millis() - tProximaMuestra) > (long)INTERVALO_MUESTRA_MS) tProximaMuestra = millis() + INTERVALO_MUESTRA_MS;
        bool todas = tieneLectura[0] && tieneLectura[1] && tieneLectura[2] && tieneLectura[3];
        if (todas) enviarMuestra();
    }
}
