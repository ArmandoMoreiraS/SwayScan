# Integración del firmware con la plataforma de fuerzas COP

**Objetivo de la primera prueba** — Iniciar una sesión desde la web, recibir una confirmación del ESP, guardar al menos una muestra de las cuatro celdas y ver su centro de presión (COP) al detener la sesión.

El dispositivo solo necesita Wi-Fi y MQTT. FastAPI genera la sesión, la asocia al usuario y al dispositivo, convierte las cuentas y calcula el COP. El ESP nunca necesita acceso a MongoDB, al VPS por SSH ni a GitHub Actions.

## 1. Datos que debes pedir al responsable de la plataforma

| Dato | Cómo obtenerlo |
|---|---|
| `DEVICE_UUID` | UUID del dispositivo registrado en [Dispositivos](https://cop.siaft.net/platform/). Si no se ve en pantalla, el responsable puede consultar `GET /api/v1/devices` en [Swagger](https://cop.siaft.net/api/docs) y copiar el campo `uuid` del equipo correcto. |
| `MQTT_USER` y `MQTT_PASSWORD` | Credenciales del broker para el equipo. Solicítalas por un canal privado. |
| `WIFI_SSID` y `WIFI_PASSWORD` | Red Wi-Fi local de 2,4 GHz con salida TCP al broker. |
| Usuario de prueba | Coordina con el operador qué usuario seleccionará en la web. Su identificador no se configura en el firmware. |

Usa el UUID completo, en minúsculas, con guiones y sin llaves. No uses el UUID del paciente, la MAC del ESP ni un identificador generado al arrancar. Si pruebas un segundo equipo, regístralo con otro UUID.

## 2. Conexión MQTT

| Parámetro | Valor |
|---|---|
| Broker Mosquitto | `13.140.39.10` |
| Puerto | `1883` TCP, sin TLS |
| Protocolo de referencia | MQTT 3.1.1 |
| Client ID | `cop-<device_uuid>`, único entre conexiones activas |
| QoS | `0` |
| Retain | `false` en todas las publicaciones |
| Sesión MQTT | Limpia. Volver a suscribirse tras cada reconexión. |
| Codificación | UTF-8, sin terminador NUL en el mensaje |
| Búfer de referencia | 384 bytes para el paquete MQTT, incluido el topic |

El dominio HTTPS sirve la web y la API. El MQTT de este despliegue usa TCP directo. **El puerto 1883 transmite credenciales y datos sin cifrar.** Usa datos de prueba, evita incluir información personal en los mensajes y coordina una conexión protegida antes de utilizar datos sensibles. No publiques claves en el repositorio, capturas ni registros serie.

## 3. Topics y mensajes

En los cuatro topics, sustituye `<device_uuid>` por el mismo UUID. Respeta minúsculas y guiones. No añadas una barra al principio ni al final.

| Acción del ESP | Topic | Payload |
|---|---|---|
| Suscribirse | `platforms/<device_uuid>/commands/start` | Recibir 0 bytes |
| Suscribirse | `platforms/<device_uuid>/commands/stop` | Recibir 0 bytes |
| Publicar una vez al iniciar | `platforms/<device_uuid>/status/started` | Enviar 0 bytes |
| Publicar una vez por muestra | `platforms/<device_uuid>/readings` | Objeto JSON de cinco enteros |

**Vacío significa longitud cero.** Con PubSubClient usa `mqtt.publish(startedTopic.c_str(), "")`. No envíes las dos comillas como texto, un espacio, un salto de línea, `{}`, `null` ni el UUID. Si el cliente gráfico ofrece la opción, selecciona *Empty payload* y desactiva *Retain*.

Ejemplo completo con un UUID ficticio. Sustitúyelo antes de probar.

```text
platforms/11111111-1111-4111-8111-111111111111/commands/start
platforms/11111111-1111-4111-8111-111111111111/commands/stop
platforms/11111111-1111-4111-8111-111111111111/status/started
platforms/11111111-1111-4111-8111-111111111111/readings
```

El backend escucha `platforms/+/status/started` y `platforms/+/readings`. El signo `+` solo se usa al suscribirse. El ESP publica con el UUID real. La antigua ruta `platforms/readings` ya no sirve.

## 4. Orden obligatorio de la toma

1. **Arranque.** Mantén la plataforma descargada, conecta el Wi-Fi y calcula la tara de cada canal. Si falla una celda, informa por serie y evita confirmar una captura que no puedes realizar.
2. **Espera.** Conecta al broker, registra el callback, suscríbete a STOP y START y atiende el cliente con frecuencia. En PubSubClient llama a `mqtt.loop()` incluso en reposo. Evita bloquearlo mientras esperas al HX711.
3. **START.** El operador selecciona dispositivo y usuario en la web. FastAPI crea una sesión `pending` y envía el comando vacío. El HTTP 200 confirma el envío local del comando, no la recepción en el ESP.
4. **Confirmación.** Cuando el dispositivo esté listo, publica `status/started` vacío en la misma conexión, antes de la primera muestra. Si la publicación falla, no empieces a transmitir. La API pasa la sesión pendiente a `active`. Descarta las muestras recibidas antes de esa transición.
5. **Captura.** Publica un JSON por muestra. Usa un único tiempo para los cuatro canales. Sigue procesando STOP durante la adquisición.
6. **STOP.** Deja de publicar y descarta muestras pendientes. El backend cierra la sesión al enviar STOP. No exige un mensaje `status/stopped`. Sigue conectado a la espera de otra toma.
7. **Si se pierde la conexión**, vuelve a reposo, reconecta y restaura las suscripciones. No reenvíes datos antiguos. El operador debe cerrar la sesión anterior con STOP y comenzar otra con START. Con QoS 0 un comando perdido no se recupera automáticamente.

Solo se permite una sesión abierta por dispositivo. No publiques START directamente desde otro cliente para crear una sesión, porque MongoDB quedaría sin la asociación con el usuario. Tampoco simules una confirmación desde otro cliente mientras esté conectado el ESP real.

## 5. Formato exacto de una muestra

```json
{
  "timestamp": 1250,
  "cell_1_raw": 83210,
  "cell_2_raw": 84521,
  "cell_3_raw": 81234,
  "cell_4_raw": 85432
}
```

| Campo | Significado |
|---|---|
| `timestamp` | Entero no negativo, milisegundos desde el arranque del ESP mediante `millis()`. El backend conserva el valor y registra aparte la hora de recepción. |
| `cell_1_raw` a `cell_4_raw` | Enteros con signo en cuentas del HX711, después de restar la tara individual. Pueden ser negativos. |

Los cinco campos son obligatorios. Se rechazan los campos extra, decimales, números entre comillas, booleanos y valores nulos. No envíes arrays, pesos en kg, coordenadas, UUID, texto de depuración ni una coma al final.

### Tara, calibración y orientación

Para cada canal calcula `raw = lectura_HX711 - offset_en_vacío`. Resta la tara **una sola vez**. El ESP no divide entre el factor de calibración. El backend calcula `cell_i = cell_i_raw / factor_i`. El valor predeterminado es 2280 cuentas/kg para cada canal. Se debe verificar con pesos conocidos antes de interpretar resultados. Informa al responsable del backend si cambia el orden, el signo o la sensibilidad de una celda.

Orientación asumida por las fórmulas del backend, vista desde arriba:

```text
                 +Y
          C3 ┌─────────┐ C2
             │         │
       -X    │  (0,0)  │    +X
             │         │
          C4 └─────────┘ C1
                 -Y
```

Con cargas positivas iguales, el COP debe quedar cerca del centro. Al cargar el lado derecho (C2 y C1) debe aumentar X. Al cargar el lado superior (C3 y C2) debe aumentar Y. La referencia de software usa una plataforma de 50 × 50 cm. Conserva el número de cada canal en el JSON. El backend ya tiene en cuenta su posición física.

El sketch de referencia intenta publicar cada 500 ms (2 Hz nominales). Este intervalo es configurable en el firmware y no implica que el hardware alcance una frecuencia determinada. Comprueba los intervalos reales con las diferencias entre timestamps. Si se comparte SCK, verifica la sincronización de los cuatro canales físicamente.

## 6. Firmware de referencia y configuración

En el repositorio [ricsiav/plataforma-fuerzas-cop](https://github.com/ricsiav/plataforma-fuerzas-cop/tree/main/plataforma-fuerzas-cop-iot/cop_mqtt) usa la carpeta `plataforma-fuerzas-cop-iot/cop_mqtt/`.

1. Abre [cop_mqtt.ino](https://github.com/ricsiav/plataforma-fuerzas-cop/blob/main/plataforma-fuerzas-cop-iot/cop_mqtt/cop_mqtt.ino) con Arduino IDE. Para reproducir la compilación del proyecto usa ESP8266 3.1.2, HX711 Arduino Library 0.7.5 y PubSubClient 2.8. La placa de referencia es NodeMCU 1.0 (ESP-12E).
2. Copia `config.example.h` como `cop_settings.h` en esa misma carpeta. Completa los valores localmente. El archivo privado está excluido de Git.
3. Comprueba el mapeo físico antes de cargar el programa. Selecciona la placa y el puerto USB correctos.
4. Compila, carga y abre el monitor serie a **115200 baudios**. Retira el peso durante la tara. El sketch espera 5 segundos y promedia 10 muestras por canal.
5. Si mantienes tu propio firmware, puedes reutilizar solo el contrato de los apartados 2 a 5.

```cpp
#pragma once
const char* WIFI_SSID = "RED_LOCAL";
const char* WIFI_PASSWORD = "CLAVE_WIFI";
const char* DEVICE_UUID = "UUID_REAL_DEL_DISPOSITIVO";
const char* MQTT_HOST = "13.140.39.10";
const char* MQTT_USER = "USUARIO_MQTT";
const char* MQTT_PASSWORD = "CLAVE_MQTT";
```

| Señal de referencia | NodeMCU | GPIO |
|---|---|---|
| DOUT C1 | D1 | 5 |
| DOUT C2 | D2 | 4 |
| DOUT C3 | D3 | 0 |
| DOUT C4 | D4 | 2 |
| SCK compartido | D5 | 14 |

## 7. Prueba conjunta con el operador

Usa un dispositivo y un usuario de prueba autorizados. La prueba en el dominio real guarda datos en producción.

1. Conecta el ESP y confirma por serie que MQTT está conectado y tiene ambas suscripciones. Si usas MQTT Explorer como observador, elige un Client ID diferente y observa únicamente `platforms/<device_uuid>/#`.
2. En [la plataforma](https://cop.siaft.net/platform/), abre Dispositivos, selecciona el equipo y pulsa **Iniciar**. Elige al usuario de prueba.
3. Comprueba que llega `commands/start`, sale un único `status/started` vacío y después aparecen mensajes `readings`. Registra topic, longitud del payload, timestamp y resultado de publicación sin exponer claves.
4. Haz una toma de 10 segundos. A 500 ms por muestra se esperan alrededor de 20 mensajes si el hardware y la red mantienen el ritmo. Una cuenta exacta no está garantizada.
5. Pulsa **Detener** con el mismo dispositivo y usuario. Comprueba que llega `commands/stop` y cesan las publicaciones.
6. Vuelve a seleccionar el equipo o actualiza la pantalla. La sesión debe figurar como **Finalizada**, con lecturas y una trayectoria COP. Comprueba que también aparezca en el historial del usuario.
7. Si la toma terminó sin lecturas, abre **Sesiones con incidencias** y despliega el intento para ver el motivo y las horas registradas.
8. Repite la prueba. Debe aparecer un UUID de sesión nuevo sin mezclar lecturas anteriores.

Para aislar problemas sin el ESP, usa un cliente MQTT en su lugar. Con el dispositivo físico desconectado, inicia desde la web, publica manualmente el mensaje vacío de confirmación, envía una muestra JSON y detén desde la web. Utiliza exclusivamente un registro de prueba.

### Verificación opcional desde Swagger

Abre [Swagger](https://cop.siaft.net/api/docs). El operador puede usar estas rutas en lugar de los botones de la web. No ejecutes dos START para la misma toma.

| Método y ruta | Uso |
|---|---|
| `GET /api/v1/health` | Comprueba que responde FastAPI. No prueba la conexión del ESP. |
| `POST /api/v1/devices/{device_uuid}/start` | Reserva la sesión y devuelve `data.session_uuid`. |
| `POST /api/v1/devices/{device_uuid}/stop` | Cierra la sesión del mismo usuario. |
| `GET /api/v1/devices/{device_uuid}/readings/sessions` | Revisa estado, fechas, contador y lecturas del equipo. |
| `GET /api/v1/users/{user_uuid}/readings` | Consulta las sesiones del usuario. |
| `GET /api/v1/users/{user_uuid}/readings/sessions/{session_uuid}/raw` | Comprueba los valores de las celdas. |
| `GET /api/v1/users/{user_uuid}/readings/sessions/{session_uuid}` | Consulta las coordenadas COP. |

Ambos POST requieren este cuerpo **HTTP** con el UUID real del usuario. Este JSON nunca se envía al ESP por MQTT.

```json
{"user_uuid":"22222222-2222-4222-8222-222222222222"}
```

## 8. Diagnóstico rápido

| Síntoma | Qué revisar |
|---|---|
| No conecta al broker | Wi-Fi, TCP 1883, credenciales y código de estado del cliente MQTT. |
| Se conecta y desconecta en bucle | Verifica que ningún otro equipo o cliente de diagnóstico use el mismo Client ID. |
| No llega START | Compara el UUID del topic con el de la web. Revisa suscripciones y llamadas a `mqtt.loop()`. Conecta antes de iniciar. |
| Esperando confirmación | Revisa que `status/started` tenga longitud 0, sin retain y con el mismo UUID. |
| El dispositivo no confirmó el inicio | La sesión se cerró sin confirmación. Es el resultado esperado si solo se pulsó START y STOP sin ESP. |
| Esperando primera lectura o finalizada sin lecturas | Revisa la tara, los cuatro HX711, el JSON estricto, el tamaño del paquete y el resultado de `publish()`. |
| HTTP 409 | Hay una sesión abierta o STOP no coincide con el usuario. Verifica el historial y cierra con el mismo usuario antes de reintentar. |
| HTTP 503 al enviar el comando | El operador debe comprobar la conexión entre FastAPI y Mosquitto. |
| El COP está invertido o desplazado | Comprueba orden de canales, orientación, tara, signos y factores de calibración. |

Si el problema persiste, comparte con el responsable **hora y zona horaria de la prueba, UUID del dispositivo, UUID de sesión devuelto por la API, secuencia de topics, longitud del ACK, una muestra de prueba y el error del cliente**. Omite contraseñas y datos personales.
