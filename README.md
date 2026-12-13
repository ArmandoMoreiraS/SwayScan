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

## Simulador del ESP32

El simulador (`scripts/simulador_esp32.py`, firmware `simulador-0.2`) se conecta al backend por WebSocket igual que el ESP32 real y envía **datos SIMULADOS**. La señal se genera en kg SIMULADOS (10 kg ± 0,5 kg con fases distintas) y se transforma en **cuentas crudas SIMULADAS** con un cero y una sensibilidad por celda inventados (con signos distintos), que **no son los de la plataforma** ni los de ninguna calibración; la señal no es representativa de ninguna persona ni de ningún ensayo real. Sus mensajes llevan `origen: "simulado"` y **no** llevan calibración (el backend asigna `SIMULADO` al registro de la prueba). `tarar` devuelve un vacío SIMULADO.

El contrato ESP32↔backend v1.0 usa lecturas crudas de 24 bits (D-009); la conversión a kg es de la spec 003.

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

**Aviso:** recargar el backend (`docker compose restart backend`) corta la conexión del simulador y de cualquier ESP32 real. Hay que volver a conectarlo.

## Control de pruebas por REST

El frontend inicia y detiene las pruebas con REST, y el backend envía el comando al dispositivo por WebSocket. Los contratos están versionados en:

- [docs/contratos/rest-v1.md](docs/contratos/rest-v1.md): `GET /health`, `POST /pruebas`, `POST /pruebas/{id}/detener`, `POST /dispositivo/tarar` y `GET /estado`.
- [docs/contratos/esp32-backend-v1.md](docs/contratos/esp32-backend-v1.md): mensajes entre el ESP32 (o el simulador) y el backend.

## Verificación automática

`scripts/verificar_entorno.py` comprueba el entorno Docker completo de extremo a extremo, usando el simulador:

```bash
python scripts/verificar_entorno.py              # infraestructura y flujos A, B y C
python scripts/verificar_entorno.py --solo infra # solo I01..I12
python scripts/verificar_entorno.py --solo flujo # solo F01..F39
```

- **Qué hace:** deja el entorno arriba, ejecuta las comprobaciones (cada una es una fila PASA/FALLA con su requisito), detiene y restaura PostgreSQL, MongoDB y el backend cuando un escenario lo necesita, y al final imprime la tabla. Sale con código 0 solo si todas las filas pasan.
- **Duración:** menos de 10 minutos (la fila `T` lo comprueba).
- **Requisitos:** Docker Desktop en marcha y un `.env` en la raíz del repositorio. No se publica ningún secreto.
- **Seguridad de los datos:** no borra volúmenes (no usa `down -v`), no imprime valores de `.env` y solo borra los registros `origen='simulado'` que la propia verificación creó. Al terminar deja el entorno sano y el simulador detenido.
- **Comprobaciones:** `I01..I12` (infraestructura: compose, arranque, salud, puertos, caídas de bases, frontend y logs), `F01..F39` (migraciones, conexión, control de pruebas, recepción de muestras, fallos y recuperación) y `F36`/`F37` (estado final sin cambios en `.env` ni en git, y registros previos intactos).
- **Filas de la enmienda D-009 (lecturas crudas):**
  - `F38`: muestras con decimal, fuera de rango o bool inválidas; negativas y extremos válidos (cliente WebSocket directo que se presenta como simulado).
  - `F39`: `tarar` con `terminado` sin vacío válido se rechaza (502 `dispositivo_rechazo`); con vacío válido se acepta (200) y `ultimo_vacio` se actualiza.
- **Qué queda manual** (no lo comprueba el script):
  - consola del navegador;
  - indicación visual en la interfaz;
  - recarga en caliente del frontend;
  - acceso remoto por HTTPS;
  - clon limpio del repositorio y arranque desde cero con este README;
  - ejecución en Linux;
  - arranque con volumen vacío.
