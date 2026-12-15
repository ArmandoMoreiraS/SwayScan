# SwayScan

Plataforma de 4 celdas de carga con ESP32 para medir peso y validar el centro de presión (COP).

## Estructura

| Carpeta | Contenido |
|---|---|
| `firmware/` | Código del ESP32 (Arduino) |
| `backend/` | Adquisición y procesamiento de datos |
| `frontend/` | Interfaz de usuario |

## Entorno con Docker (desarrollo)

Levanta backend, frontend, PostgreSQL y MongoDB con un solo comando. Es solo para desarrollo (sin TLS ni inicio de sesión todavía).

### Requisitos previos
- Docker Desktop con Compose v2 (`docker compose version` debe responder).
- Windows 11 o Linux.

### Primera vez: configurar `.env`
1. Copiar la plantilla y crear el archivo `.env` en la raíz del repositorio:
   - Windows (PowerShell o cmd): `copy .env.example .env`
   - Linux: `cp .env.example .env`
2. Editar `.env` y **cambiar** `POSTGRES_PASSWORD` y `MONGO_PASSWORD` por contraseñas propias.
   El archivo `.env` no se sube al repositorio (está en `.gitignore`).

### Arrancar
```bash
docker compose up -d --build
```

Cuando los contenedores estén arriba (puede tardar la primera vez mientras se descargan imágenes):

- Frontend: `http://localhost:4200`
- Salud del backend: `http://localhost:8000/health`

Respuesta de ejemplo con ambas bases disponibles:

```json
{ "estado": "ok", "postgres": "disponible", "mongo": "disponible" }
```

Si una base está caída, `estado` vale `degradado` y esa base aparece como `no_disponible`. El contrato completo está en [docs/contratos/rest-v1.md](docs/contratos/rest-v1.md).

### Parar y borrar datos
- Parar los contenedores (los datos se conservan):
  ```bash
  docker compose down
  ```
- Borrar también los datos de PostgreSQL y MongoDB:
  ```bash
  docker compose down -v
  ```
  **Atención:** `down -v` borra de forma irreversible todas las bases de datos del entorno.

### Ver logs
```bash
docker compose logs -f backend
```

### Advertencias
- **Credenciales:** las variables `POSTGRES_*` y `MONGO_*` solo se aplican al crear los volúmenes por primera vez.
  Si cambias una contraseña con datos ya creados, la autenticación falla. En ese caso, haz `docker compose down -v` (borra los datos) y vuelve a arrancar.
- **Cambios en `frontend/package-lock.json`:** reconstruir la imagen y borrar el volumen de dependencias:
  ```bash
  docker compose down
  docker compose build frontend
  docker volume rm <proyecto>_frontend_node_modules
  docker compose up -d
  ```
  `<proyecto>` es el nombre del proyecto de compose (por defecto, el nombre de la carpeta en minúsculas).
- **Puertos:** `BACKEND_PORT` y `FRONTEND_PORT` cambian los puertos del host. `BACKEND_PUBLIC_URL` y `CORS_ORIGINS` deben ser coherentes con esos puertos
  (`BACKEND_PUBLIC_URL` debe usar el mismo puerto que `BACKEND_PORT`, y `CORS_ORIGINS` debe incluir el origen del frontend en formato JSON).
- **Exposición:** los puertos publicados solo escuchan en `127.0.0.1`. PostgreSQL y MongoDB no publican ningún puerto al host.
  No hay TLS ni inicio de sesión todavía (decisión D-006): **no uses datos reales de pacientes** en este entorno.

### Desarrollo sin contenedores
Sigue siendo posible: con el venv del backend (`backend/.venv`) y un `backend/.env` que defina las seis variables obligatorias
(`POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `MONGO_USER`, `MONGO_PASSWORD`, `MONGO_DB`), y con `npm start` dentro de `frontend/`.

## Migraciones

Las migraciones son los cambios de esquema de PostgreSQL. Viven en `backend/migrations/NNNN_nombre.sql` (por ejemplo, `0001_pruebas.sql`) y se aplican en orden numérico.

- **Automáticas:** el servicio `migraciones` del `docker-compose.yml` las aplica en cada `docker compose up -d`. El backend espera a que termine correctamente (`service_completed_successfully`), así que no arranca con el esquema a medias.
- **Sin contenedores:** para aplicarlas a mano con el venv del backend:
  ```bash
  cd backend
  python -m app.infra.migraciones
  ```
- **Inmutables:** un archivo ya aplicado no se edita. Un cambio de esquema nuevo va en un archivo nuevo con el siguiente número.
- **Si falla:** el servicio `migraciones` termina con código distinto de 0 y el log nombra el archivo que falló. Ese archivo no se aplica, el backend no arranca hasta que se corrija y se vuelva a ejecutar `docker compose up -d`. Lo ya aplicado se conserva.

## Calibración por software (spec 003)

La calibración convierte las cuentas crudas del HX711 en kg y calcula el centro de presión (COP) en el backend; el firmware no calcula nada. Lo que hace:

- **Cero:** la tara (`POST /dispositivo/tarar`) registra el vacío como cero en PostgreSQL. Una prueba real exige un cero de menos de 5 min.
- **Conversión y malla de 9 posiciones:** la persona coloca una pesa en cada una de las 9 posiciones de ajuste; el backend ajusta un modelo de posición (`polinomio_posicion_v1`) con esas capturas.
- **Validación con persona:** 5 posiciones de validación (V1..V5) y una persona de pie comprueban el modelo. Criterios: error de peso ≤ **2 %** y error de COP ≤ **8 mm** (D-010) en las posiciones de validación, y error de peso ≤ 2 % con la persona. Si algún criterio falla, la calibración queda `rechazada` y no se usa.
- **Validación rápida:** 3 posiciones (centro y diagonal C2–C4) con la pesa de 20 lb. Vale **12 h**; si falla, la calibración vigente queda *en duda* y no se usan pruebas hasta que una validación pase.

**Posiciones sobre la placa.** Origen en el centro de los 4 apoyos; apoyos a ±250 mm. Vista superior con el montaje `C3 C2 / C4 C1`: +x hacia la derecha (lado de C1 y C2) y +y hacia arriba (lado de C2 y C3). Marcar en la placa:

| Id | x (mm) | y (mm) | Pesa | Uso |
|---|---|---|---|---|
| A1 | −200 | 200 | 20 lb | ajuste |
| A2 | 0 | 200 | 20 lb | ajuste |
| A3 | 200 | 200 | 20 lb | ajuste y validación rápida |
| A4 | 200 | 0 | 20 lb | ajuste |
| A5 | 0 | 0 | 20 lb | ajuste y validación rápida (centro) |
| A6 | −200 | 0 | 20 lb | ajuste |
| A7 | −200 | −200 | 20 lb | ajuste y validación rápida |
| A8 | 0 | −200 | 20 lb | ajuste |
| A9 | 200 | −200 | 20 lb | ajuste |
| V1 | −100 | 100 | 20 lb | validación |
| V2 | 100 | 100 | 20 lb | validación |
| V3 | 100 | −100 | 20 lb | validación |
| V4 | −100 | −100 | 20 lb | validación |
| V5 | 0 | 0 | 10 lb | validación (centro) |

La tolerancia de colocación es de ±5 mm. La persona se pesa con una báscula de 0,1 kg.

**Qué se necesita:**
- Pesas de 20 lb y 10 lb con su masa **verificada** (la masa que se introduce, en kg).
- Báscula de 0,1 kg para el peso de la persona.
- `sens.json` con la sensibilidad aproximada por celda, en cuentas/kg: `{"C1": <cuentas/kg>, "C2": <cuentas/kg>, "C3": <cuentas/kg>, "C4": <cuentas/kg>}`. Lo crea la persona; **no está en el repositorio**.
- El backend con PostgreSQL disponible (si no, `calibrar` responde `503`).

**Script de laboratorio** (`scripts/calibrar_plataforma.py`, solo biblioteca estándar). Desde la raíz del repositorio, con el backend en `http://127.0.0.1:8000` (ajustar `--url` si se cambió `BACKEND_PORT`):

```bash
python scripts/calibrar_plataforma.py calibrar --sensibilidades sens.json --pesas 20lb=<kg> 10lb=<kg> --peso-persona <kg>
python scripts/calibrar_plataforma.py validar-rapida
python scripts/calibrar_plataforma.py estado
python scripts/calibrar_plataforma.py listar
python scripts/calibrar_plataforma.py retirar --id <uuid> --motivo "estructura movida"
```

`calibrar` imprime la indicación de cada paso y espera Enter; si una captura se rechaza, muestra el motivo y repite el paso. Al terminar imprime el estado, los criterios fallidos, los errores máximos y el id. `estado` muestra la calibración vigente y el cero; `retirar` quita la vigente con un motivo obligatorio. Códigos de salida: `0` aceptada o pasa, `1` rechazada o falla, `2` error de uso o de comunicación.

**Simulado (SIMULADO):** para probar el procedimiento sin hardware, `calibrar --simulado` arranca el simulador en el mismo proceso, mueve una pesa virtual y no pide Enter:

```bash
python scripts/calibrar_plataforma.py calibrar --simulado
```

Todas sus líneas van marcadas con `SIMULADO:`. Los pesos, la mecánica y los resultados son **SIMULADOS** (inventados): no representan a ninguna persona ni a la plataforma real y no sirven para medir.

**Aviso:** esta herramienta es de investigación y apoyo. Sus resultados no constituyen un diagnóstico médico.

## Simulador del ESP32

El simulador (`scripts/simulador_esp32.py`, firmware `simulador-0.2`) se conecta al backend por WebSocket igual que el ESP32 real y envía **datos SIMULADOS**. La señal se genera en kg SIMULADOS (10 kg ± 0,5 kg con fases distintas) y se transforma en **cuentas crudas SIMULADAS** con un cero y una sensibilidad por celda inventados (con signos distintos), que **no son los de la plataforma** ni los de ninguna calibración; la señal no es representativa de ninguna persona ni de ningún ensayo real. Sus mensajes llevan `origen: "simulado"` y **no** llevan calibración (el backend asigna `SIMULADO` al registro de la prueba). `tarar` devuelve un vacío SIMULADO.

El contrato ESP32↔backend v1.0 usa lecturas crudas de 24 bits (D-009); la conversión a kg es de la spec 003.

**Pesa virtual y mecánica SIMULADA (spec 003).** El simulador puede colocar una pesa virtual (`colocar_pesa`), una persona virtual (`colocar_persona`, con el COP oscilando alrededor de (10, −5) mm) o quitarlas (`quitar_pesa`). Entonces la señal sale de una mecánica **SIMULADA**: cero y sensibilidad inventados por celda, pérdida de carga que depende de la posición (el centro responde un 15 % más que las esquinas), factor por celda, deriva del cero y ruido gaussiano con semilla fija. Son los escenarios de la verificación: deriva excesiva (`configurar(deriva_cuentas_por_s={"C1": 400})`), ruido excesivo (`configurar(ruido_cuentas=2000)`) y cambio de mecánica (`cambiar_mecanica(factor_celda={"C1": 1.25})`). **Por defecto el simulador no cambia**: sin pesa virtual emite la señal senoidal de siempre, y `tarar` devuelve el vacío SIMULADO.

Desde el host (con el backend publicado en `127.0.0.1`; ajustar el puerto si se cambió `BACKEND_PORT`):

```bash
backend/.venv/Scripts/python scripts/simulador_esp32.py --url ws://127.0.0.1:8000/ws/dispositivo
```

Opciones principales: `--modo` (ver tabla), `--hz` (frecuencia de emisión, 10 por defecto), `--cantidad` (muestras del modo `sin_prueba`) y `--desconecta-tras` (muestras antes del corte en `desconecta`).

Como servicio opcional de Docker, con el perfil `simulador` (no arranca con el `up -d` normal):

```bash
docker compose --profile simulador up -d simulador
docker compose --profile simulador rm -sf simulador
```

Modos de fallo:

| Modo | Comportamiento |
|---|---|
| `normal` | Presenta el dispositivo, responde a los comandos y envía muestras válidas durante una prueba. |
| `sin_presentacion` | Conecta sin enviar la presentación. El backend no lo muestra como conectado. |
| `version_incompatible` | Declara la versión de contrato `2.0`. El backend cierra con 4001. |
| `sin_prueba` | Tras presentarse, envía muestras sin prueba iniciada. El backend las descarta. |
| `invalidas` | Durante una prueba, 1 de cada 3 muestras está mal formada (campo ausente, valor no numérico, NaN, tres celdas, celda con decimal o celda fuera de rango de 24 bits). |
| `salta_seq` | Al llegar a `seq` 5 salta 3 números (3 muestras perdidas). |
| `duplica` | Cada 5 muestras reenvía la última (duplicada). |
| `desordena` | Cada 10 muestras envía `n+1` antes que `n` (fuera de orden). |
| `desconecta` | Tras `--desconecta-tras` muestras corta el transporte sin cierre limpio. |
| `rechaza_iniciar` | Responde `rechazado` a `iniciar`. |
| `no_responde` | Ignora todos los comandos y no envía muestras. |
| `pierde_primera` | No envía la primera respuesta de cada `id` de comando; las siguientes sí. Así el backend tiene que reenviar (D-014, fila F40). |
| `iniciar_sin_respuesta` | Acepta `iniciar` y transmite muestras, pero nunca confirma `iniciar`. El backend da 504 y envía `detener` sin esperar (RF-06c). |

**Aviso:** recargar el backend (`docker compose restart backend`) corta la conexión del simulador y de cualquier ESP32 real. Hay que volver a conectarlo.

## Puente USB (spec 004, etapa 1 con la placa por cable)

Reenvía el puerto serie del ESP32 (USB) al WebSocket del backend, para laboratorio y depuración. Con la placa conectada por USB:

```bash
backend/.venv/Scripts/python.exe -m pip install -r scripts/requirements.txt
python scripts/puente_usb.py --puerto COM3 --url ws://localhost:8000/ws/dispositivo
```

Antes de arrancarlo, cerrar el Monitor Serie y `probar_usb.py`, y parar el simulador (si no, el backend responde `4002`).
Guía completa, códigos de cierre y verificaciones con la placa: [scripts/README-puente-usb.md](scripts/README-puente-usb.md).

## Control de pruebas por REST

El frontend inicia y detiene las pruebas con REST, y el backend envía el comando al dispositivo por WebSocket. Los contratos están versionados en:

- [docs/contratos/rest-v1.md](docs/contratos/rest-v1.md): `GET /health`, `POST /pruebas`, `POST /pruebas/{id}/detener`, `POST /dispositivo/tarar` y `GET /estado`.
- [docs/contratos/esp32-backend-v1.md](docs/contratos/esp32-backend-v1.md): mensajes entre el ESP32 (o el simulador) y el backend.

## Medición en el navegador (spec 005)

La pantalla de medición (`http://localhost:4200`) muestra la plataforma en tiempo real: la trayectoria del COP en el plano X-Y, el COP X e Y frente al tiempo y el peso. Recibe los datos por `/ws/stream` (contrato [docs/contratos/ws-stream-v1.md](docs/contratos/ws-stream-v1.md)) y envía los comandos por REST.

**Flujo de una prueba:**

1. Comprobar en la pantalla que el dispositivo está conectado.
2. **Tarar** con la plataforma vacía. Sin un cero reciente la prueba no usa la calibración para el peso y el COP.
3. Elegir la **condición** (1: ojos abiertos, superficie rígida; 2: ojos cerrados, rígida; 3: ojos abiertos, blanda; 4: ojos cerrados, blanda) y la **duración** en segundos, y pulsar **Iniciar**.
4. Seguir el plotter. La vista de la trayectoria puede ser *Plataforma completa* o *Ajustada a la trayectoria* (solo cambia la escala de la vista).
5. **Detener** termina la prueba antes de tiempo; si no se pulsa, termina al cumplir la duración. La pantalla conserva lo dibujado al terminar.

**Mensajes de error.** Cada error muestra un mensaje y, cuando hay una acción posible, una indicación. Los conflictos de estado llegan como HTTP 409 con el código del backend:

| Código | Mensaje y qué hacer |
|---|---|
| `prueba_activa` | Hay una prueba en curso: deténgala o espere a que termine. |
| `operacion_en_curso` | Espere a que termine la operación en curso. |
| `procedimiento_en_curso` | Hay una calibración o validación en curso. |
| `dispositivo_no_conectado` | Conecte el dispositivo. |
| `cero_desactualizado` | Tare de nuevo con la plataforma vacía. |
| `sin_calibracion_vigente`, `validacion_rapida_requerida`, `calibracion_en_duda` | Ejecute la calibración o la validación rápida con el script de laboratorio (`scripts/calibrar_plataforma.py`). |

Otros errores usan su propio código (por ejemplo `postgres_no_disponible`, HTTP 503, o `dispositivo_rechazo`, HTTP 502): reintente en unos segundos.

**Datos SIMULADOS.** Cuando la prueba es de origen simulado, la pantalla muestra la etiqueta **DATOS SIMULADOS**. Sin calibración vigente, la prueba se hace en modo `sin_calibracion`: la pantalla muestra el crudo de las celdas, pero no el peso ni el COP.

**Sin hardware.** Para probar la pantalla sin la placa (todo SIMULADO):

```bash
docker compose up -d --build
python scripts/simulador_esp32.py --url ws://127.0.0.1:8000/ws/dispositivo --modo normal
python scripts/calibrar_plataforma.py calibrar --simulado   # calibración SIMULADA; arranca su propio simulador
```

Ajuste el puerto del `--url` si cambió `BACKEND_PORT`. No ejecute a la vez el simulador anterior y `calibrar --simulado`: los dos simulan el mismo dispositivo.

**Limitaciones.**

- **Las series no se guardan todavía.** La prueba queda registrada en PostgreSQL, pero las series crudas en MongoDB llegan en una spec posterior de persistencia.
- **Herramienta de investigación y apoyo.** Sus resultados no constituyen un diagnóstico médico; la pantalla lo indica.

## Verificación automática

`scripts/verificar_entorno.py` comprueba el entorno Docker completo de extremo a extremo, usando el simulador:

```bash
python scripts/verificar_entorno.py              # infraestructura, flujos A, B y C, y calibración
python scripts/verificar_entorno.py --solo infra # solo I01..I12
python scripts/verificar_entorno.py --solo flujo # solo F01..F40
python scripts/verificar_entorno.py --solo calibracion # solo C01..C15, S01..S09 (stream) y las finales
```

- **Qué hace:** deja el entorno arriba, ejecuta las comprobaciones (cada una es una fila PASA/FALLA con su requisito), detiene y restaura PostgreSQL, MongoDB y el backend cuando un escenario lo necesita, y al final imprime la tabla. Sale con código 0 solo si todas las filas pasan.
- **Duración:** menos de 10 minutos sin el grupo de calibración. El grupo `calibracion` (C01..C15) añade unos 10 minutos (dos calibraciones completas con el simulador y dos validaciones rápidas). Dentro de él, el grupo stream (S01..S09) añade unos 2,5 minutos. Con ambos el límite es de 20 minutos (la fila `T` lo comprueba). La ejecución completa tiene 78 filas (69 anteriores, con F33 enmendada y F40 añadida, más S01..S09).
- **Requisitos:** Docker Desktop en marcha y un `.env` en la raíz del repositorio. No se publica ningún secreto.
- **Seguridad de los datos:** no borra volúmenes (no usa `down -v`), no imprime valores de `.env` y solo borra los registros `origen='simulado'` que la propia verificación creó. Al terminar deja el entorno sano y el simulador detenido.
- **Comprobaciones:** `I01..I12` (infraestructura: compose, arranque, salud, puertos, caídas de bases, frontend y logs), `F01..F40` (migraciones, conexión, control de pruebas, recepción de muestras, fallos y recuperación), `F36`/`F37` (estado final sin cambios en `.env` ni en git, y registros previos intactos) `C01..C15` (calibración, spec 003: cero, calibración completa con el simulador, ficha, inmutabilidad, rechazos, validación rápida, retirada, procedimiento en curso y limpieza) y `S01..S09` (stream `/ws/stream`, spec 005: estado inicial, muestras sin calibración y calibradas, contadores frente a PostgreSQL, fallos del simulador, plataforma vacía, saturación, carga de tres clientes con latencia, captura de validación y ausencia de secretos).
- **Calibración en la verificación:** todo es **SIMULADO**. Antes de empezar guarda la calibración simulada vigente y la retira; al terminar borra solo las calibraciones, ceros y validaciones simulados que creó y restaura la vigente previa. `C15` comprueba que los conteos son los iniciales y que las respuestas no contienen secretos.
- **Filas de la enmienda D-009 (lecturas crudas):**
  - `F38`: muestras con decimal, fuera de rango o bool inválidas; negativas y extremos válidos (cliente WebSocket directo que se presenta como simulado).
  - `F39`: `tarar` con `terminado` sin vacío válido se rechaza (502 `dispositivo_rechazo`); con vacío válido se acepta (200) y `ultimo_vacio` se actualiza.
  - `F25` (enmienda 002, D-014): modo `no_responde`, `iniciar` 504 en 4,5 s o menos y `tarar` 504 en 10,5 s o menos (con el reenvío).
  - `F40` (enmienda 002, D-014): modo `pierde_primera`, `iniciar` 201, `detener` 200 sin advertencias, `tarar` 200 y `dispositivo.reenvios` +3.
- **Qué queda manual** (no lo comprueba el script):
  - consola del navegador;
  - indicación visual en la interfaz;
  - recarga en caliente del frontend;
  - acceso remoto por HTTPS;
  - clon limpio del repositorio y arranque desde cero con este README;
  - ejecución en Linux;
  - arranque con volumen vacío.
