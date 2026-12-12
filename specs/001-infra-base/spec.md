# Spec 001 — Infraestructura base (entorno de contenedores)

- **Estado:** Implementada (2026-12-12)
- **Fecha:** 2026-12-12
- **Solicitud original:** [solicitud.md](solicitud.md)

## 1. Objetivo
Disponer de un entorno reproducible que, con **un solo comando**, levante los cuatro servicios de SwayScan
(backend FastAPI, frontend Angular, PostgreSQL y MongoDB) configurados desde un archivo `.env`, con las bases de
datos aisladas de la red exterior. Es la base sobre la que se construyen las specs 002–006; está dirigida a la persona
que desarrolla la tesis y a quien tenga que reproducir el entorno.

## 2. Alcance
- **Incluye:**
  - Orquestación con `docker compose` (fijado por la constitución, principio VIII) de: backend (esqueleto existente en
    `backend/app/`), frontend (proyecto `swayscan-web` en `frontend/`), PostgreSQL y MongoDB.
  - Configuración por variables de entorno en `.env`, con un `.env.example` versionado que documenta todas las variables
    sin valores secretos reales.
  - Aislamiento de red: PostgreSQL y MongoDB solo accesibles desde la red interna de compose.
  - Un mecanismo verificable de salud del backend que informe si alcanza cada base de datos.
  - Comprobación verificable de que el frontend se sirve y alcanza al backend.
  - Instrucciones mínimas para levantar, detener y verificar el entorno.
- **No incluye:**
  - **Proxy HTTPS/TLS** (spec posterior). Mientras tanto, el tráfico no va cifrado: **desviación temporal** de los
    principios VI y VIII (ver §8).
  - **Login, usuarios y roles** (spec posterior de login/roles). Excepción temporal acordada, ver §6 y §8.
  - Esquema de tablas o colecciones de dominio (pacientes, evaluaciones, pruebas, series). El registro mínimo de
    "prueba" con UUID se especifica en la **002 adquisicion-control**.
  - Adquisición, comandos al ESP32, simulador (002), cálculo de COP (003), plotter (004), persistencia de series en
    Mongo (005) y firmware WiFi/WebSocket (006). El firmware queda fuera de contenedores (principio VIII).
  - Despliegue en el servidor definitivo, copias de seguridad y monitorización.

## 3. Escenarios de uso
1. Como desarrolladora, quiero levantar todo el sistema con un solo comando para trabajar sin instalar Postgres ni Mongo
   en mi máquina.
2. Como desarrolladora, quiero copiar `.env.example` a `.env`, ajustar valores y arrancar, para no tener secretos en el repo.
3. Como desarrolladora, quiero consultar un estado de salud del backend que me diga si llega a PostgreSQL y a MongoDB,
   para diagnosticar fallos de entorno antes de trabajar en features.
4. Como desarrolladora, quiero abrir el frontend en el navegador y ver que se comunica con el backend, para confirmar que
   la cadena navegador → frontend → backend funciona.
5. Como tribunal/revisor de la tesis, quiero reproducir el entorno desde el repositorio siguiendo instrucciones breves.

## 4. Requisitos funcionales
| ID | Requisito | Criterio de aceptación (Dado / Cuando / Entonces) |
|---|---|---|
| RF-01 | Un único comando levanta los cuatro servicios. | Dado un clon limpio del repo con `.env` creado a partir de `.env.example`, cuando se ejecuta el comando documentado de arranque, entonces backend, frontend, PostgreSQL y MongoDB quedan en ejecución sin pasos manuales adicionales. |
| RF-02 | Toda la configuración variable (credenciales de BD, nombres de BD, puertos publicados, URL del backend vista por el frontend, orígenes CORS) se lee de variables de entorno definidas en `.env`. | Dado un `.env` con un valor cambiado (p. ej. la contraseña de PostgreSQL), cuando se recrea el entorno, entonces el sistema usa el nuevo valor sin editar ningún otro archivo versionado. |
| RF-03 | Existe un `.env.example` versionado que lista **todas** las variables requeridas, con valores de ejemplo no secretos y un comentario por variable. | Dado el repositorio, cuando se inspecciona el control de versiones, entonces `.env.example` está versionado y `.env` no; y cada variable leída por algún servicio aparece en `.env.example`. |
| RF-04 | Si falta una variable obligatoria, el arranque falla con un mensaje que identifica la variable, sin mostrar valores secretos. | Dado un `.env` sin la contraseña de PostgreSQL, cuando se arranca, entonces el servicio afectado no arranca y el log indica el nombre de la variable faltante, sin imprimir ninguna contraseña. |
| RF-05 | PostgreSQL y MongoDB no publican puertos hacia el host ni hacia redes externas; solo son accesibles desde los servicios de la red interna de compose. | Dado el entorno levantado, cuando se intenta conectar a los puertos de PostgreSQL y MongoDB desde el host (o desde otra máquina), entonces la conexión es rechazada; y cuando el backend se conecta desde la red interna, entonces la conexión tiene éxito. |
| RF-06 | El backend expone un estado de salud que informa, por separado, el estado de PostgreSQL y de MongoDB. | Dado el entorno levantado, cuando se consulta el estado de salud del backend, entonces la respuesta indica el estado global y un estado individual "disponible/no disponible" para PostgreSQL y para MongoDB. |
| RF-07 | El estado de salud refleja la caída de una base de datos sin que el backend se caiga. | Dado el entorno levantado, cuando se detiene solo el contenedor de MongoDB (o de PostgreSQL) y se consulta la salud, entonces el backend responde, marca esa base como no disponible, marca el estado global como degradado y la otra base sigue como disponible. |
| RF-08 | El backend se recupera sin reiniciarse cuando la base caída vuelve. | Dado RF-07, cuando la base detenida se vuelve a arrancar, entonces una consulta de salud posterior la reporta disponible sin reiniciar el backend. |
| RF-09 | El frontend se sirve accesible desde el navegador del host. | Dado el entorno levantado, cuando se abre en el navegador la URL documentada del frontend, entonces carga la aplicación `swayscan-web` sin errores en la consola relacionados con la carga. |
| RF-10 | El frontend muestra si alcanza al backend, consultando su estado de salud (el frontend solo presenta lo que devuelve el backend). | Dado el entorno levantado, cuando se abre el frontend, entonces se muestra una indicación visible del estado del backend y de cada base según lo reportado por el backend; y si se detiene el backend, entonces el frontend indica que no puede alcanzarlo. |
| RF-11 | Los servicios arrancan en un orden que evita fallos por dependencias no listas (el backend no queda en estado de error permanente porque una base tarde en arrancar). | Dado un arranque desde cero, cuando las bases tardan más que el backend en estar listas, entonces, tras el tiempo de RNF-01, el estado de salud reporta ambas bases como disponibles sin intervención manual. |
| RF-12 | Los datos de PostgreSQL y MongoDB persisten entre reinicios del entorno (volúmenes con nombre). | Dado un dato escrito en cada base, cuando se detiene y se vuelve a levantar el entorno con el comando normal, entonces el dato sigue presente; y existe un comando documentado y explícito para borrar los datos. |
| RF-13 | Existe documentación breve (README o sección equivalente) con: requisitos previos, cómo crear `.env`, comando de arranque, comando de parada, cómo verificar salud y cómo borrar datos. | Dado una persona sin contexto previo, cuando sigue la documentación, entonces llega a ver RF-06 y RF-10 satisfechos. |
| RF-14 | El backend en contenedor arranca sin depender de hardware local (puerto Serial). | Dado un host sin ESP32 conectado, cuando se levanta el entorno, entonces el backend arranca y responde a la salud; el Serial queda solo para depuración fuera de contenedores (principio II). |
| RF-15 | La plataforma sigue pudiendo desarrollarse fuera de contenedores con las herramientas actuales (venv + `pyproject.toml` en backend, `npm` en frontend). Este modo se mantiene soportado. | Dado el flujo actual de desarrollo local, cuando se aplica esta spec, entonces `python -m venv` + instalación desde `pyproject.toml` y `npm run build` siguen funcionando. |

## 5. Requisitos no funcionales
| ID | Requisito | Métrica |
|---|---|---|
| RNF-01 | Tiempo hasta entorno sano (imágenes ya construidas, máquina de desarrollo). | ≤ 120 s desde el comando de arranque hasta salud con ambas bases disponibles. |
| RNF-02 | Tiempo de respuesta del estado de salud con ambas bases disponibles. | < 1 s. |
| RNF-03 | Tiempo máximo que el estado de salud tarda en responder cuando una base no responde (no debe colgarse). | ≤ 3 s de espera por base; la respuesta llega aunque ambas estén caídas. |
| RNF-04 | Solo software gratuito/libre (principio VIII). | 100 % de imágenes y dependencias con licencia libre o gratuita. |
| RNF-05 | Versiones fijadas (no "latest") de las imágenes de PostgreSQL, MongoDB, Python y Node para reproducibilidad. | 0 imágenes con etiqueta flotante. PostgreSQL 16, MongoDB 7, Python 3.11, Node 24 (Angular 21; la subida a Angular 22 sería una spec aparte). |
| RNF-06 | Ningún secreto aparece en el repo, en logs ni en la salida del estado de salud. | Búsqueda de los valores de `.env` en el repo y en los logs de arranque: 0 coincidencias. |
| RNF-07 | El entorno funciona en la máquina de desarrollo (Windows 11 con Docker Desktop) y, cuando exista, en el servidor definitivo (Linux). | Arranque y verificación RF-06/RF-10 exitosos en ambos. |
| RNF-08 | Sin TLS, el backend y el frontend solo son accesibles desde la propia máquina. | Desde otra máquina de la red, la conexión a los puertos publicados es rechazada; desde `localhost`, funciona. |

## 6. Datos y contratos afectados
- **Serial ESP32 → backend:** sin cambios (contrato Serial v1 se mantiene solo para depuración).
- **ESP32 ↔ backend (WebSocket):** sin cambios; se define en 002/006.
- **WebSocket backend → frontend:** sin cambios. El endpoint WebSocket del esqueleto no se toca en esta spec.
- **REST:** **cambia.** Hoy `GET /health` devuelve solo `{"status": "ok"}`. Esta spec extiende la respuesta de salud
  para incluir el estado global y el de PostgreSQL y MongoDB (RF-06/RF-07). Es el **primer contrato REST**: debe
  quedar documentado y versionado en `docs/contratos/` (p. ej. REST v1, recurso de salud) y el frontend debe
  consumirlo en la misma feature (principio III). Forma exacta de la respuesta: se fija en el plan/contrato,
  respetando RF-06/RF-07. Mientras no haya login, la salud es pública y no expone
  detalles internos (hosts, versiones, errores con credenciales); su acceso con login se decide en la spec de login.
- **Modelo ONNX:** sin cambios.
- **PostgreSQL / MongoDB:** se crean las instancias y las bases vacías; **no** se crean tablas ni colecciones de
  dominio en esta spec. La herramienta y convención de migraciones de PostgreSQL se definen en la **002**,
  que crea la primera tabla. El backend usa el usuario de BD definido en `.env` (sin usuario de privilegios mínimos
  en esta etapa; se endurece en la spec de seguridad/login).
- **Decisión pendiente de registro:** hace falta una entrada **D-006** en `docs/contexto/decisiones.md` que registre
  (1) la excepción temporal de login (hasta la spec de login/roles, PostgreSQL solo guardará el registro mínimo de
  "prueba" con UUID definido en la 002) y (2) la desviación temporal sin proxy TLS hasta su spec. **Esta spec no la
  redacta;** registrada como **D-006** en `docs/contexto/decisiones.md`.

## 7. Casos límite y errores
- **`.env` ausente:** el arranque falla con un mensaje claro que remite a copiar `.env.example` (RF-04).
- **`.env.example` ignorado por git:** la regla actual `.env.*` del `.gitignore` también ignora `.env.example`;
  debe quedar versionado (RF-03).
- **Puerto publicado ocupado en el host** (backend o frontend): el arranque informa del conflicto; el puerto es
  configurable por `.env` (RF-02).
- **Base de datos lenta en arrancar o caída:** el backend no se cae; la salud la reporta no disponible (RF-07, RF-11).
- **Credenciales de BD incorrectas:** la salud reporta la base como no disponible; el log indica fallo de
  autenticación sin imprimir la contraseña (RNF-06).
- **Cambio de credenciales con datos ya persistidos:** las imágenes oficiales de BD suelen aplicar las credenciales
  solo en la primera inicialización del volumen; la documentación debe advertirlo e indicar cómo reinicializar.
- **Backend detenido:** el frontend se sigue sirviendo y muestra que no alcanza al backend (RF-10).
- **CORS:** el origen desde el que se sirve el frontend debe estar permitido en el backend vía `.env`; si no, el
  frontend lo reporta como backend no alcanzable.
- **URL del backend vista por el frontend:** el navegador está en el host, no dentro de la red de compose; la URL
  configurada debe ser alcanzable desde el navegador. Con el servidor de desarrollo, la URL es la del backend publicada en el host
  (`http://localhost:<puerto backend>`), configurable por `.env`.
- **Sin ESP32 ni puerto Serial:** el backend arranca igualmente (RF-14).

## 8. Chequeo de constitución
| Principio | Cumple | Nota |
|---|---|---|
| 0. Propósito y dominio | ✅ | Infraestructura habilitadora; no toca dominio clínico ni muestra resultados. |
| I. Spec antes que código | ✅ | Esta spec precede a plan y tareas. Requiere aprobación. |
| II. Arquitectura | ⚠️ Parcial | Se levantan backend, frontend, PostgreSQL y MongoDB tal como en el diagrama. Falta el proxy HTTPS (spec posterior). El frontend no calcula: solo presenta la salud que reporta el backend. Serial fuera de contenedores. |
| III. Contratos explícitos y versionados | ✅ | Cambia el contrato REST de salud: se documenta y versiona en `docs/contratos/` y se actualizan backend y frontend en la misma feature. |
| IV. Datos y persistencia | ✅ | Se crean las instancias; sin esquema de dominio. Postgres seguirá siendo dueño de los UUID (002). Sin datos sintéticos. |
| V. Análisis y ML | ✅ N/A | Sin cambios. ONNX Runtime ya es dependencia del esqueleto. |
| VI. Seguridad y privacidad | ⚠️ **Desviación temporal** | (1) **Sin TLS**: tráfico en claro hasta la spec del proxy; uso restringido a entorno de desarrollo/red de confianza, sin datos reales de pacientes. (2) **Sin login**: excepción temporal acordada (decisión (a)); a registrar en **D-006**. Se cumple: secretos solo en `.env`, nada en repo ni logs, bases no expuestas. |
| VII. Calidad y pruebas | ✅ | Criterios verificables (RF-05..RF-10). La lógica de salud del backend se prueba con `pytest`; el frontend debe pasar `npm run build`. |
| VIII. Infraestructura | ⚠️ **Desviación temporal** | Compose, software libre, `.env` + `.env.example`, un comando, bases no expuestas, firmware fuera: cumple. **No cumple aún** "solo el proxy expone puertos (443/80)": hasta la spec del proxy, backend y frontend publican sus propios puertos hacia el host. |
| IX. Simplicidad | ✅ | Solo lo necesario para levantar y verificar el entorno; sin esquema, sin auth, sin proxy. |
| X. Flujo de git | ✅ | Trabajo en `feature/001-infra-base` desde `develop`; commits `[001] …`. |

## 9. Decisiones de aclaración (2026-12-12)
Resueltas con la persona; ya no quedan preguntas abiertas.

| # | Tema | Decisión |
|---|---|---|
| 1 | Cómo se sirve el frontend | Servidor de desarrollo (`ng serve`) con recarga, código montado desde el host. El build estático llega con la spec del proxy. |
| 2 | Modos | Solo desarrollo. El modo producción llega con la spec del proxy TLS. |
| 3 | Recarga del backend | Sí: código montado desde el host y recarga automática del servidor. |
| 4 | Persistencia | Sí, volúmenes con nombre (RF-12), con comando documentado para borrarlos. |
| 5 | Versiones de BD | PostgreSQL 16 y MongoDB 7. |
| 6 | Node / Angular | Node 24 con Angular 21. Angular 22 sería una spec aparte. |
| 7 | Migraciones | Se definen en la 002. |
| 8 | Usuario de BD | El definido en `.env`; privilegios mínimos en la spec de seguridad/login. |
| 9 | Salud con login | Se decide en la spec de login. Mientras tanto, pública y sin detalles internos. |
| 10 | Puertos | Backend 8000 y frontend 4200 por defecto, configurables en `.env`. |
| 11 | Tiempos | RNF-01 ≤ 120 s; RNF-02 < 1 s; RNF-03 ≤ 3 s por base. |
| 12 | Sistema operativo | Docker Desktop en Windows 11 ahora; servidor definitivo Linux. |
| 13 | Desarrollo sin contenedores | Se mantiene soportado (RF-15). |
| 14 | Acceso sin TLS | Solo desde `localhost`: los puertos publicados se enlazan a `127.0.0.1` hasta que exista el proxy (RNF-08). |
