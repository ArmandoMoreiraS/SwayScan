/*
  =====================================================================
  Báscula de 4 celdas - salida CSV por Serial (USB)
  Placa: ESP32 DevKit de 38 pines
  Formato: tiempo_ms,celda1_kg,celda2_kg,celda3_kg,celda4_kg,total_kg
  Comandos por Serial: 't' = tarar de nuevo
  =====================================================================
*/

#include <Arduino.h>
#include "HX711.h"

const int DOUT_1 = 18, SCK_1 = 19;
const int DOUT_2 = 14, SCK_2 = 27;
const int DOUT_3 = 26, SCK_3 = 25;
const int DOUT_4 = 33, SCK_4 = 32;

HX711 celda1, celda2, celda3, celda4;

float factorCal1 = -16030.0;
float factorCal2 = 17845.0;
float factorCal3 = 20305.0;
float factorCal4 = -16495.0;

const unsigned long INTERVALO_MS = 200;   // una fila cada 200 ms (5 por segundo)
unsigned long ultimoEnvio = 0;

float p1 = 0, p2 = 0, p3 = 0, p4 = 0;

void tararTodo() {
    celda1.tare(); celda2.tare(); celda3.tare(); celda4.tare();
}

void setup() {
    Serial.begin(115200);
    delay(500);

    celda1.begin(DOUT_1, SCK_1); delay(50);
    celda2.begin(DOUT_2, SCK_2); delay(50);
    celda3.begin(DOUT_3, SCK_3); delay(50);
    celda4.begin(DOUT_4, SCK_4); delay(50);

    celda1.set_scale(factorCal1);
    celda2.set_scale(factorCal2);
    celda3.set_scale(factorCal3);
    celda4.set_scale(factorCal4);

    // Los mensajes que empiezan con '#' los ignora el script de Python
    Serial.println("# Asegurate de que las 4 celdas esten VACIAS.");
    Serial.println("# Tarando en 3 segundos...");
    delay(3000);
    tararTodo();
    Serial.println("# Tara completada.");

    Serial.println("tiempo_ms,celda1_kg,celda2_kg,celda3_kg,celda4_kg,total_kg");
}

void loop() {
    // Comando de tara desde la PC
    if (Serial.available()) {
        char c = Serial.read();
        if (c == 't' || c == 'T') {
            Serial.println("# Tarando...");
            tararTodo();
            Serial.println("# Tara completada.");
        }
    }

    if (celda1.is_ready()) p1 = celda1.get_units(1);
    if (celda2.is_ready()) p2 = celda2.get_units(1);
    if (celda3.is_ready()) p3 = celda3.get_units(1);
    if (celda4.is_ready()) p4 = celda4.get_units(1);

    if (millis() - ultimoEnvio >= INTERVALO_MS) {
        ultimoEnvio = millis();
        float total = p1 + p2 + p3 + p4;
        Serial.printf("%lu,%.3f,%.3f,%.3f,%.3f,%.3f\n", millis(), p1, p2, p3, p4, total);
    }
} 
