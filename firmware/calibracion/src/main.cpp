/*
  =====================================================================
  SwayScan - Sketch de calibración
  Envía por Serial las lecturas crudas (sin tara ni escala) de las 4 celdas:
      R,crudo1,crudo2,crudo3,crudo4
  Las líneas que empiezan con '#' son mensajes informativos.
  Pines idénticos al firmware principal (firmware/esp32code/esp32code.ino).
  =====================================================================
*/

#include <Arduino.h>
#include "HX711.h"

const int DOUT_1 = 18, SCK_1 = 19;
const int DOUT_2 = 14, SCK_2 = 27;
const int DOUT_3 = 26, SCK_3 = 25;
const int DOUT_4 = 33, SCK_4 = 32;

HX711 celdas[4];
const int PIN_DOUT[4] = {DOUT_1, DOUT_2, DOUT_3, DOUT_4};
const int PIN_SCK[4]  = {SCK_1, SCK_2, SCK_3, SCK_4};

long crudo[4] = {0, 0, 0, 0};
const unsigned long INTERVALO_MS = 100;  // 10 líneas por segundo
unsigned long ultimoEnvio = 0;

void setup() {
    Serial.begin(115200);
    delay(500);
    // Prueba de pines DOUT: con pull-up y pull-down internos.
    //   pullup=1 pulldown=0 -> el pin está suelto (cable DT abierto)
    //   pullup=0 pulldown=0 -> algo lo fuerza a GND (módulo sin VCC o corto a GND)
    //   pullup=1 pulldown=1 -> el módulo lo mantiene en alto (normal mientras convierte)
    for (int i = 0; i < 4; i++) {
        pinMode(PIN_DOUT[i], INPUT_PULLUP);   delay(5); int arriba = digitalRead(PIN_DOUT[i]);
        pinMode(PIN_DOUT[i], INPUT_PULLDOWN); delay(5); int abajo  = digitalRead(PIN_DOUT[i]);
        Serial.printf("# pines C%d (GPIO%d): pullup=%d pulldown=%d\n", i + 1, PIN_DOUT[i], arriba, abajo);
    }
    for (int i = 0; i < 4; i++) {
        celdas[i].begin(PIN_DOUT[i], PIN_SCK[i]);
        delay(50);
    }
    Serial.println("# SwayScan calibracion: lecturas crudas");
    Serial.println("# listo");
}

// Diagnóstico: lecturas por segundo de cada celda y estado del pin DOUT.
// Un HX711 sano a 10 SPS da ~10 lecturas/s. 0 lecturas con DOUT=1 -> sin alimentación o sin conexión.
// Muchas lecturas con valor fijo y DOUT=0 -> DOUT a GND o el módulo no está entregando datos.
unsigned long lecturas[4] = {0, 0, 0, 0};
unsigned long ultimoDiag = 0;

void loop() {
    for (int i = 0; i < 4; i++) {
        if (celdas[i].is_ready()) {
            crudo[i] = celdas[i].read();
            lecturas[i]++;
        }
    }
    if (millis() - ultimoEnvio >= INTERVALO_MS) {
        ultimoEnvio = millis();
        Serial.printf("R,%ld,%ld,%ld,%ld\n", crudo[0], crudo[1], crudo[2], crudo[3]);
    }
    if (millis() - ultimoDiag >= 1000) {
        ultimoDiag = millis();
        Serial.printf("# diag lecturas/s=%lu,%lu,%lu,%lu DOUT=%d,%d,%d,%d\n",
                      lecturas[0], lecturas[1], lecturas[2], lecturas[3],
                      digitalRead(PIN_DOUT[0]), digitalRead(PIN_DOUT[1]),
                      digitalRead(PIN_DOUT[2]), digitalRead(PIN_DOUT[3]));
        for (int i = 0; i < 4; i++) lecturas[i] = 0;
    }
}
