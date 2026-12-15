/*
  =====================================================================
  SwayScan - firmware PCB, transporte MQTT (Mosquitto)   [entorno pio: mqtt]
  Contrato: docs/contratos/mqtt-plataforma-v1.md (2.1, D-016) = firmware/app y contexto/GUIA_FIRMWARE_COP.md

  Tópicos ({uuid} = device_uuid de la plataforma):
    platforms/{uuid}/commands/start   broker -> ESP32  (payload ignorado, puede ir vacío)
    platforms/{uuid}/commands/stop    broker -> ESP32  (payload ignorado)
    platforms/{uuid}/status/started   ESP32 -> broker  payload VACÍO (0 bytes) al terminar la tara
    platforms/{uuid}/readings         ESP32 -> broker  10 Hz, solo con sesión activa:
        {"timestamp":1250,"cell_1_raw":83210,"cell_2_raw":84521,"cell_3_raw":81234,"cell_4_raw":85432}

  - timestamp  : millis() del ESP32 (ms desde que se encendió).
  - cell_N_raw : lectura del HX711 menos la tara (cuentas, sin factor de calibración).
  Al recibir "start" el ESP32 tara (media de LECTURAS_TARA lecturas por celda, ~2 s,
  la plataforma debe estar VACÍA), publica status/started y empieza a enviar readings.
  Un "start" con sesión activa vuelve a tarar (gana el último).

  Configuración: WiFiManager (red "SwayScan-config"; se abre si falta el broker o
  con BOOT pulsado al arrancar): WiFi, broker, puerto, usuario, clave MQTT y
  device_uuid. Se guardan en el ESP32 (Preferences). Ninguna contraseña está en
  este código ni se imprime por Serial.
  =====================================================================
*/

#include <Arduino.h>
#include <WiFi.h>
#include <WiFiManager.h>
#include <PubSubClient.h>
#include <Preferences.h>
#include "HX711.h"

// ---------------------------------------------------------------------------
// Pines (mismos que main.cpp y firmware/esp32code; no cambiar sin petición explícita)
// ---------------------------------------------------------------------------
const int DOUT_1 = 18, SCK_1 = 19;
const int DOUT_2 = 14, SCK_2 = 27;
const int DOUT_3 = 26, SCK_3 = 25;
const int DOUT_4 = 33, SCK_4 = 32;

const int PIN_DOUT[4] = {DOUT_1, DOUT_2, DOUT_3, DOUT_4};
const int PIN_SCK[4]  = {SCK_1, SCK_2, SCK_3, SCK_4};

// ---------------------------------------------------------------------------
// Constantes
// ---------------------------------------------------------------------------
const char *VERSION_FIRMWARE = "swayscan-fw-0.6-mqtt";
// UUID de la plataforma registrado en la base (se puede cambiar en el portal)
const char *DEVICE_UUID_POR_DEFECTO = "51394058-c336-4ed8-9cbd-0e59b69688d0";

const unsigned long INTERVALO_MUESTRA_MS = 100;  // 10 Hz
const int LECTURAS_TARA = 20;                    // 20 a 10 SPS = 2 s
const unsigned long TIEMPO_MAX_TARA_MS = 4000;
const unsigned long REINTENTO_MQTT_MS = 5000;
const unsigned long CELDA_SIN_DATOS_MS = 1000;
const uint16_t TAMANO_BUFFER_MQTT = 512;
const int PIN_BOTON_CONFIG = 0;                  // botón BOOT

// ---------------------------------------------------------------------------
// Estado
// ---------------------------------------------------------------------------
HX711 celdas[4];
long ultimaLectura[4] = {0, 0, 0, 0};
bool tieneLectura[4] = {false, false, false, false};
unsigned long tUltimaLectura[4] = {0, 0, 0, 0};
unsigned long tUltimoAviso = 0;

bool sesionActiva = false;
unsigned long tProximaMuestra = 0;

// Tara (se hace al recibir start)
bool taraEnCurso = false;
int64_t taraSuma[4];
int taraCuenta[4];
unsigned long taraInicio = 0;
long tara[4] = {0, 0, 0, 0};

Preferences prefs;
char mqttHost[65] = "";
char mqttPuerto[7] = "1883";
char mqttUsuario[33] = "";
char mqttClave[65] = "";
char deviceUuid[37] = "";

WiFiClient clienteRed;
PubSubClient mqtt(clienteRed);
String clienteId;
String topStart, topStop, topIniciado, topLecturas;
unsigned long tUltimoReintento = 0;

bool esUuid(const char *s) { return strlen(s) == 36 && s[8] == '-' && s[13] == '-' && s[18] == '-' && s[23] == '-'; }

// ---------------------------------------------------------------------------
// Lectura: timestamp (millis) y lectura menos tara de cada celda
// ---------------------------------------------------------------------------
void publicarMuestra() {
    char payload[180];
    int n = snprintf(payload, sizeof(payload),
                     "{\"timestamp\":%lu,\"cell_1_raw\":%ld,\"cell_2_raw\":%ld,\"cell_3_raw\":%ld,\"cell_4_raw\":%ld}",
                     (unsigned long)millis(),
                     ultimaLectura[0] - tara[0], ultimaLectura[1] - tara[1],
                     ultimaLectura[2] - tara[2], ultimaLectura[3] - tara[3]);
    if (!mqtt.publish(topLecturas.c_str(), (const uint8_t *)payload, n, false)) {
        Serial.println("# Error al publicar lectura");
    }
}

// ---------------------------------------------------------------------------
// Tara no bloqueante: al completarse publica status/started y arranca la sesión
// ---------------------------------------------------------------------------
void empezarTara() {
    sesionActiva = false;
    taraEnCurso = true;
    taraInicio = millis();
    for (int i = 0; i < 4; i++) { taraSuma[i] = 0; taraCuenta[i] = 0; }
    Serial.println("# start: tarando (plataforma vacia)...");
}

void avanzarTara() {
    if (!taraEnCurso) return;
    bool completa = true;
    for (int i = 0; i < 4; i++) if (taraCuenta[i] < LECTURAS_TARA) completa = false;
    if (completa) {
        for (int i = 0; i < 4; i++) tara[i] = (long)llround((double)taraSuma[i] / taraCuenta[i]);
        taraEnCurso = false;
        Serial.printf("# Tara: C1=%ld C2=%ld C3=%ld C4=%ld\n", tara[0], tara[1], tara[2], tara[3]);
        // Confirmación: payload de longitud 0, sin retain (guía §3). Si falla, no se transmite (guía §4.4)
        if (mqtt.publish(topIniciado.c_str(), (const uint8_t *)"", 0, false)) {
            sesionActiva = true;
            tProximaMuestra = millis();
            Serial.println("# status/started enviado (0 bytes). Sesion iniciada");
        } else {
            Serial.println("# Error al publicar status/started: sin sesion");
        }
    } else if (millis() - taraInicio > TIEMPO_MAX_TARA_MS) {
        taraEnCurso = false;
        Serial.printf("# Tara fallida: lecturas C1=%d C2=%d C3=%d C4=%d de %d. Sin sesion\n",
                      taraCuenta[0], taraCuenta[1], taraCuenta[2], taraCuenta[3], LECTURAS_TARA);
    }
}

// ---------------------------------------------------------------------------
// Comandos
// ---------------------------------------------------------------------------
void alRecibir(char *topico, byte *datos, unsigned int largo) {
    // El payload de start y stop se ignora: basta con que llegue el mensaje al tópico
    if (topStart == topico) {
        empezarTara();
    } else if (topStop == topico) {
        if (sesionActiva || taraEnCurso) Serial.println("# Sesion detenida (stop)");
        sesionActiva = false;
        taraEnCurso = false;
    }
}

// ---------------------------------------------------------------------------
// WiFi + configuración (WiFiManager)
// ---------------------------------------------------------------------------
WiFiManagerParameter *pHost, *pPuerto, *pUsuario, *pClave, *pUuid;

// Se llama al pulsar Save en el portal: guarda el broker en ese momento,
// aunque la conexión WiFi falle después (antes solo se guardaba al cerrar el portal)
void guardarParametrosPortal() {
    strlcpy(mqttHost, pHost->getValue(), sizeof(mqttHost));
    strlcpy(mqttPuerto, pPuerto->getValue(), sizeof(mqttPuerto));
    strlcpy(mqttUsuario, pUsuario->getValue(), sizeof(mqttUsuario));
    if (strlen(pClave->getValue()) > 0) strlcpy(mqttClave, pClave->getValue(), sizeof(mqttClave));
    if (esUuid(pUuid->getValue())) strlcpy(deviceUuid, pUuid->getValue(), sizeof(deviceUuid));
    prefs.putString("host", mqttHost);
    prefs.putString("puerto", mqttPuerto);
    prefs.putString("usuario", mqttUsuario);
    prefs.putString("clave", mqttClave);
    prefs.putString("uuid", deviceUuid);
    Serial.printf("# Configuracion guardada: broker %s:%s, usuario '%s', clave %s\n", mqttHost, mqttPuerto,
                  mqttUsuario, strlen(mqttClave) ? "guardada" : "VACIA");
}

void configurarRed() {
    prefs.begin("swayscan-mqtt", false);
    prefs.getString("host", "").toCharArray(mqttHost, sizeof(mqttHost));
    prefs.getString("puerto", "1883").toCharArray(mqttPuerto, sizeof(mqttPuerto));
    prefs.getString("usuario", "").toCharArray(mqttUsuario, sizeof(mqttUsuario));
    prefs.getString("clave", "").toCharArray(mqttClave, sizeof(mqttClave));
    prefs.getString("uuid", DEVICE_UUID_POR_DEFECTO).toCharArray(deviceUuid, sizeof(deviceUuid));

    WiFiManager wm;
    WiFiManagerParameter paramHost("host", "Broker MQTT (IP o dominio)", mqttHost, sizeof(mqttHost) - 1);
    WiFiManagerParameter paramPuerto("puerto", "Puerto MQTT", mqttPuerto, sizeof(mqttPuerto) - 1);
    WiFiManagerParameter paramUsuario("usuario", "Usuario MQTT", mqttUsuario, sizeof(mqttUsuario) - 1);
    // La contraseña no se precarga en el portal; vacía = conservar la guardada
    WiFiManagerParameter paramClave("clave", "Clave MQTT (vacia = no cambiar)", "", sizeof(mqttClave) - 1, "type='password'");
    WiFiManagerParameter paramUuid("uuid", "device_uuid", deviceUuid, sizeof(deviceUuid) - 1);
    pHost = &paramHost; pPuerto = &paramPuerto; pUsuario = &paramUsuario; pClave = &paramClave; pUuid = &paramUuid;
    wm.addParameter(pHost);
    wm.addParameter(pPuerto);
    wm.addParameter(pUsuario);
    wm.addParameter(pClave);
    wm.addParameter(pUuid);
    wm.setSaveParamsCallback(guardarParametrosPortal);
    wm.setConfigPortalTimeout(180);

    pinMode(PIN_BOTON_CONFIG, INPUT_PULLUP);
    bool forzarPortal = (digitalRead(PIN_BOTON_CONFIG) == LOW) || strlen(mqttHost) == 0;

    bool ok;
    if (forzarPortal) {
        Serial.println("# Abriendo portal: conectate a la red WiFi 'SwayScan-config' (http://192.168.4.1)");
        ok = wm.startConfigPortal("SwayScan-config");
    } else {
        Serial.println("# Conectando a la WiFi guardada...");
        ok = wm.autoConnect("SwayScan-config");
    }

    prefs.end();

    if (!ok || strlen(mqttHost) == 0) {
        Serial.println("# Sin WiFi o sin broker configurado. Reiniciando...");
        delay(1000);
        ESP.restart();
    }
    if (!esUuid(deviceUuid)) strlcpy(deviceUuid, DEVICE_UUID_POR_DEFECTO, sizeof(deviceUuid));

    WiFi.setAutoReconnect(true);
    Serial.printf("# WiFi conectada a '%s', IP %s\n", WiFi.SSID().c_str(), WiFi.localIP().toString().c_str());
    Serial.printf("# device_uuid %s\n", deviceUuid);
}

// ---------------------------------------------------------------------------
// MQTT (reconexión no bloqueante)
// ---------------------------------------------------------------------------
void conectarMqtt() {
    Serial.printf("# Conectando a MQTT %s:%s...\n", mqttHost, mqttPuerto);
    bool ok = mqtt.connect(clienteId.c_str(), mqttUsuario, mqttClave);
    if (ok) {
        Serial.println("# MQTT conectado");
        mqtt.subscribe(topStart.c_str(), 0);
        mqtt.subscribe(topStop.c_str(), 0);
        Serial.println("# Suscrito a commands/start y commands/stop");
    } else {
        // Códigos de PubSubClient: -2 sin red/broker, 4 usuario/clave, 5 no autorizado
        Serial.printf("# Error MQTT: %d\n", mqtt.state());
    }
}

// ---------------------------------------------------------------------------
// Lectura de celdas (no bloqueante)
// ---------------------------------------------------------------------------
void leerCeldas() {
    for (int i = 0; i < 4; i++) {
        if (celdas[i].is_ready()) {
            ultimaLectura[i] = celdas[i].read();  // cuentas crudas de 24 bits con signo
            tieneLectura[i] = true;
            tUltimaLectura[i] = millis();
            if (taraEnCurso && taraCuenta[i] < LECTURAS_TARA) { taraSuma[i] += ultimaLectura[i]; taraCuenta[i]++; }
        }
    }
    if (millis() - tUltimoAviso > 5000) {
        for (int i = 0; i < 4; i++) {
            if (!tieneLectura[i] || millis() - tUltimaLectura[i] > CELDA_SIN_DATOS_MS) {
                Serial.printf("# AVISO: C%d sin lecturas\n", i + 1);
                tUltimoAviso = millis();
            }
        }
    }
}

// ---------------------------------------------------------------------------
void setup() {
    Serial.begin(115200);
    delay(300);
    Serial.printf("# SwayScan %s\n", VERSION_FIRMWARE);

    for (int i = 0; i < 4; i++) { celdas[i].begin(PIN_DOUT[i], PIN_SCK[i]); delay(50); }

    configurarRed();

    String base = String("platforms/") + deviceUuid;
    topStart      = base + "/commands/start";
    topStop       = base + "/commands/stop";
    topIniciado   = base + "/status/started";
    topLecturas   = base + "/readings";
    clienteId = String("cop-") + deviceUuid;  // guía §2: único entre conexiones activas

    mqtt.setServer(mqttHost, (uint16_t)atoi(mqttPuerto));
    mqtt.setCallback(alRecibir);
    mqtt.setBufferSize(TAMANO_BUFFER_MQTT);
    mqtt.setKeepAlive(15);
}

void loop() {
    leerCeldas();

    if (WiFi.status() != WL_CONNECTED || !mqtt.connected()) {
        // Sin conexión no hay sesión: el backend debe enviar un nuevo start
        if (sesionActiva || taraEnCurso) { Serial.println("# Conexion perdida: sesion detenida"); sesionActiva = false; taraEnCurso = false; }
        if (WiFi.status() == WL_CONNECTED && millis() - tUltimoReintento >= REINTENTO_MQTT_MS) {
            tUltimoReintento = millis();
            conectarMqtt();
        }
        return;
    }
    mqtt.loop();
    avanzarTara();

    if (sesionActiva && (long)(millis() - tProximaMuestra) >= 0) {
        tProximaMuestra += INTERVALO_MUESTRA_MS;
        if ((long)(millis() - tProximaMuestra) > (long)INTERVALO_MUESTRA_MS) tProximaMuestra = millis() + INTERVALO_MUESTRA_MS;
        if (tieneLectura[0] && tieneLectura[1] && tieneLectura[2] && tieneLectura[3]) publicarMuestra();
    }
}
