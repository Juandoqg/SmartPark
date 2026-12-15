# 🚗 SmartPark API

Sistema inteligente de gestión de parqueaderos desarrollado con **Python, FastAPI y MongoDB**.

SmartPark permite administrar parqueaderos, espacios, usuarios, vehículos, reservas, estancias y pagos, además de generar alertas, eventos y reportes estadísticos sobre ocupación, ingresos y comportamiento de los usuarios. Incluye una interfaz web en `/app`.

## 🔑 Usuarios de prueba

El seed (`scripts/seed_mongo.py`, que se ejecuta automáticamente con `docker compose up --build`) crea estas cuentas para probar cada tipo de usuario:

| Rol | Correo | Contraseña | Qué puede hacer |
|-----|--------|------------|-----------------|
| `admin` | `admin@smartpark.com` | `Admin#2026` | Todo: usuarios, sedes, espacios, tarifas, todos los vehículos, reportes, alertas y eventos |
| `manager` | `manager@smartpark.com` | `Manager#2026` | Operación de sedes: tarifas, ingresos y salidas, reportes, alertas y eventos |
| `user` | `usuario1@smartpark.com` | `Usuario#2026` | Sus vehículos, reservas, sesiones y pagos (Laura Gómez) |
| `user` | `usuario2@smartpark.com` | `Usuario#2026` | Ídem (Carlos Pérez) |
| `user` | `usuario3@smartpark.com` | `Usuario#2026` | Ídem (Valentina Ríos) |
| `user` | `usuario4@smartpark.com` … `usuario10@smartpark.com` | `Usuario#2026` | Usuarios adicionales con historial |

> ⚠️ Estas credenciales son solo para demos locales. No uses el seed contra una base con datos reales.

## 🚀 Inicio rápido con Docker Compose

Con Docker instalado, un solo comando levanta todo (no hace falta crear `.env`):

```bash
docker compose up --build
```

| Servicio | Qué hace | URL / puerto |
|----------|----------|--------------|
| `frontend` | Interfaz web (React + Mantine) servida por nginx; reenvía `/api` al backend | http://localhost:5173/app/ |
| `backend` | API FastAPI | http://localhost:8000/api/v1 (documentación en http://localhost:8000/docs) |
| `mongodb` | Base de datos principal | `27017` |
| `redis` | Caché, bloqueos, idempotencia y alertas | `6379` |
| `seed` | Se ejecuta una vez cuando el backend está listo, carga los datos de demo y termina | — |

- **Datos de demo:** `scripts/seed_mongo.py` carga 3 sedes, 76 espacios, tarifas, 12 usuarios, vehículos, ~30 días de sesiones con pagos, reservas en todos los estados y eventos, para que los reportes y gráficos tengan información desde el primer momento.
- **Idempotente:** si la base ya tiene datos de demo, el seed no duplica nada. Para empezar de cero: `docker compose down -v` y luego `docker compose up --build`.
- **Redis no necesita datos iniciales:** es caché con TTL y se llena con el uso. La única excepción son los ZSET de alertas para las reservas pendientes y sesiones activas del seed, que el propio seed carga.
- **PostgreSQL es opcional** (perfil `postgres`), ver "Comparación de MongoDB y PostgreSQL".
- Si los puertos `8000` o `5173` ya están ocupados en tu máquina, libéralos antes de levantar el stack; la interfaz en el puerto `5173` usa siempre el backend del stack.

## 🛠️ Tecnologías

- **Python 3.14.5:** lenguaje de programación.
- **FastAPI:** framework para desarrollar la API REST.
- **MongoDB 7:** base de datos NoSQL.
- **PyMongo:** conexión asíncrona con MongoDB.
- **Pydantic:** validación de datos.
- **Uvicorn:** servidor ASGI.
- **React y Vite:** interfaz web en `frontend/`.

## 📋 Requisitos previos

Antes de ejecutar el proyecto, es necesario tener instalado:

- Python 3.14.5.
- Git.
- Docker Desktop.
- MongoDB 7 ejecutándose en Docker.
- Un editor de código (VS Code, PyCharm o IntelliJ IDEA).

Verificar las instalaciones:

```bash
python --version
git --version
docker --version
```

## 📥 1. Clonar el repositorio

```bash
git clone https://github.com/Juandoqg/SmartPark
```

Ingresar al proyecto:

```bash
cd smartpark
```

## 🐍 2. Crear el entorno virtual

Crear el entorno virtual:

```bash
python -m venv .venv
```

Activarlo en Windows PowerShell:

```powershell
.venv\Scripts\activate
```

Si utilizas Linux o macOS:

```bash
source .venv/bin/activate
```

Actualizar pip:

```bash
python -m pip install --upgrade pip
```

## 📦 3. Instalar dependencias

Con el entorno virtual activado, ejecutar:

```bash
pip install -r requirements.txt
```

Si es la primera configuración del proyecto y todavía no existe un `requirements.txt` actualizado, instalar:

```bash
pip install "fastapi[standard]" pymongo pydantic-settings python-dotenv email-validator
```

## ⚙️ 4. Configurar variables de entorno

En la raíz del proyecto existe un archivo `.env.example`.

Crear una copia llamada `.env`:

En PowerShell:

```powershell
Copy-Item .env.example .env
```

Configurar las siguientes variables:

```env
APP_NAME=SmartPark API
APP_VERSION=1.0.0
API_V1_PREFIX=/api/v1

MONGODB_URL=mongodb://localhost:27017
MONGODB_DATABASE=smartpark
```

**Importante:**

- `MONGODB_URL`: dirección de conexión a MongoDB.
- `MONGODB_DATABASE`: nombre de la base de datos que utilizará la aplicación.
- No modificar las variables de entorno sin verificar primero la configuración local.
- El archivo `.env` no debe subirse al repositorio.

## 🐳 5. Configurar MongoDB con Docker

SmartPark utiliza MongoDB 7 como base de datos principal.

Verificar que el contenedor esté ejecutándose:

```bash
docker ps
```

Si todavía no existe un contenedor MongoDB, puedes crear uno:

```bash
docker run -d --name smartpark-mongodb -p 27017:27017 -v smartpark-mongo-data:/data/db mongo:7
```

Verificar que esté activo:

```bash
docker ps
```

La conexión configurada será:

```text
mongodb://localhost:27017
```

**Nota:** Si ya tienes un contenedor MongoDB 7 ejecutándose y exponiendo el puerto `27017`, no necesitas crear otro.

## 🚀 6. Ejecutar el proyecto

Desde la raíz del proyecto, con el entorno virtual activado:

```bash
fastapi dev app/main.py
```

La aplicación estará disponible en:

```text
http://localhost:8000
```

## 📚 7. Documentación de la API

FastAPI genera automáticamente la documentación de los endpoints.

| Recurso | URL |
|---|---|
| Swagger UI | http://localhost:8000/docs |
| ReDoc | http://localhost:8000/redoc |
| Health Check | http://localhost:8000/health |

## 👤 8. Módulo de usuarios

Actualmente se encuentra implementado el módulo inicial de usuarios.

### Registrar usuario

**POST** `/api/v1/users`

Ejemplo de solicitud:

```json
{
  "full_name": "Juan David Quintero",
  "email": "juan@example.com",
  "phone": "3001234567",
  "password": "UnaClaveSegura123"
}
```

El backend exige teléfono y almacena la contraseña como hash Argon2; nunca la devuelve en respuestas. Los registros reciben rol `user`, excepto el correo configurado en `ADMIN_EMAIL`, que recibe rol `admin`.

### Inicio de sesión y roles

- `POST /api/v1/auth/login`: recibe `username` (el correo) y `password` como formulario `application/x-www-form-urlencoded`; responde con JWT Bearer.
- `GET /api/v1/auth/me`: retorna el usuario autenticado y su rol.
- Los roles disponibles son `user`, `manager` y `admin`. Un administrador puede asignar `manager` mediante `PUT /api/v1/users/{user_id}` con `{"role":"manager"}`.
- El helper `require_manager` autoriza `manager` y `admin`; protege los reportes, las alertas y los eventos.
- El registro y login son públicos. Las consultas operativas requieren token; la gestión de usuarios, sedes y espacios requiere rol `admin`. Cada usuario gestiona sus propios vehículos (crear, listar con `GET /api/v1/vehicles/user/{su_id}`, consultar, actualizar y eliminar); intentar operar sobre vehículos de otro usuario o transferirlos devuelve 403. `admin` gestiona todos y es el único que puede listar todos con `GET /api/v1/vehicles`.

Configura `JWT_SECRET_KEY` con un valor aleatorio de al menos 32 caracteres y define `ADMIN_EMAIL` en `.env`. Puedes generar la clave con `python -c "import secrets; print(secrets.token_hex(32))"`. Los tokens usan algoritmo HS256 y vencen según `JWT_ACCESS_TOKEN_EXPIRE_MINUTES`.

El primer administrador se crea registrando el correo definido en `ADMIN_EMAIL` (por ejemplo, `admin@gmail.com`; evita dominios reservados como `.local`). Si ese usuario ya existía antes de esta función, el arranque le asigna el rol `admin`, pero un administrador debe establecerle una contraseña en la base de datos antes del primer inicio de sesión. Para asignar el rol `manager`, inicia sesión como administrador y actualiza el usuario con `PUT /api/v1/users/{user_id}`. Las cuentas existentes sin `password_hash` no podrán iniciar sesión hasta que se les asigne una contraseña.

La contraseña no se cifra para poder recuperarla: se almacena como hash Argon2 con sal. El JWT contiene los claims `sub`, `role`, `email`, `phone`, `iat` y `exp`. La clave JWT se mantiene en `.env` y no se guarda en MongoDB ni PostgreSQL. Las cuentas antiguas sin teléfono deben ser actualizadas por un administrador antes de iniciar sesión.

### Consultar usuarios

**GET** `/api/v1/users`

### Respuestas principales

| Código | Descripción |
|---|---|
| 201 | Usuario creado correctamente |
| 200 | Consulta exitosa |
| 409 | Ya existe un usuario con ese correo |
| 422 | Error de validación de los datos |

## 🏗️ 9. Arquitectura del proyecto

El proyecto utiliza una arquitectura por capas sencilla:

```text
app/
│
├── config/
│   └── settings.py
│
├── database/
│   └── mongodb.py
│
├── controllers/
│   └── user_controller.py
│
├── services/
│   └── user_service.py
│
├── repositories/
│   └── user_repository.py
│
├── schemas/
│   └── user_schema.py
│
├── utils/
│
└── main.py
```

### Responsabilidades

- **Controllers:** reciben las peticiones HTTP y gestionan las respuestas.
- **Services:** contienen las reglas de negocio.
- **Repositories:** gestionan las operaciones de persistencia en MongoDB.
- **Schemas:** validan y estructuran los datos de entrada y salida.
- **Database:** administra la conexión con MongoDB.
- **Config:** centraliza las configuraciones de la aplicación.

### Flujo de ejecución

```text
HTTP Request
     |
     v
Controller
     |
     v
Service
     |
     v
Repository
     |
     v
MongoDB
```

## 🧪 10. Ejecutar pruebas

Con el entorno virtual activado, ejecutar desde la raíz del proyecto:

```bash
python -m pytest -q
```

Para visualizar los resultados detallados:

```bash
python -m pytest -v
```

Pruebas de integración:

```bash
python -m pytest -m integration -q
```

## 🔄 11. Detener la aplicación

Para detener el servidor FastAPI:

```text
CTRL + C
```

Para desactivar el entorno virtual:

```bash
deactivate
```

## 👥 12. Equipo de desarrollo

Proyecto académico desarrollado por:

- Juan José Hincapié Tascón.
- Alejandro Luna.
- Juan David Quintero García.
- Sofía Quenoran.
- Juan José Ospina.

**Fecha de entrega:** 22 de diciembre de 2026.

---

**SmartPark API** — Sistema inteligente de gestión de parqueaderos.

## Comparación de MongoDB y PostgreSQL

La persistencia se puede elegir al iniciar con `DATABASE_BACKEND`. Usuarios, vehículos, sedes, espacios, tarifas, reservas y sesiones funcionan con MongoDB y PostgreSQL. Pagos, alertas, eventos y los reportes distintos de `occupancy` y `revenue` solo están disponibles con MongoDB y responden `501` con PostgreSQL. Los servicios no conocen la base de datos: dependen de interfaces de repositorio (puertos) y cada base implementa su propio adaptador, que traduce sus errores (por ejemplo, claves duplicadas) a `RepositoryConflictError`. La prueba `tests/test_services_are_db_agnostic.py` falla si algún módulo de `app/services/` importa `pymongo`, `bson`, `asyncpg` o un repositorio concreto. MongoDB es la base principal; PostgreSQL es un segundo adaptador usado para comparar rendimiento, por eso no implementa todos los módulos.

Con Docker Compose, MongoDB sigue siendo la opción inicial y PostgreSQL no se levanta por defecto (perfil `postgres`). Para probar PostgreSQL, activa el perfil e inicia con la variable de entorno:

```powershell
$env:DATABASE_BACKEND = "postgresql"
docker compose --profile postgres up --build
```

Para volver a MongoDB:

```powershell
$env:DATABASE_BACKEND = "mongodb"
docker compose up --build
```

El servicio de PostgreSQL está incluido en Compose bajo el perfil `postgres`. El seed de demo solo carga MongoDB. `POSTGRES_URL` puede configurarse para cambiar la conexión.

En PostgreSQL, el `PATCH` de espacios está disponible y el índice `reservations_by_status_start` acelera las consultas de reservas por estado y hora de inicio. Como el resto del esquema, se crea con `CREATE INDEX IF NOT EXISTS`, también en bases ya existentes.

### CRUD de sedes y zonas

El siguiente recurso es `parkings`, que registra una sede y sus zonas. Las zonas se almacenan embebidas en MongoDB y en la tabla relacionada `parking_zones` en PostgreSQL; la API entrega ambas con la misma estructura.

- `POST /api/v1/parkings`: crea una sede con una o más zonas.
- `GET /api/v1/parkings`: lista las sedes.
- `GET /api/v1/parkings/{parking_id}`: consulta una sede.
- `PUT /api/v1/parkings/{parking_id}`: actualiza uno o más campos; al enviar `zones`, reemplaza la lista completa.
- `DELETE /api/v1/parkings/{parking_id}`: elimina una sede.

Se validan el nombre, dirección, ciudad y zonas; cada sede debe tener entre 1 y 50 zonas y no se permiten nombres de zona repetidos sin distinguir mayúsculas. Los campos de creación son obligatorios y las actualizaciones parciales rechazan cuerpos vacíos, campos desconocidos y valores nulos.

### Espacios y disponibilidad

Los espacios se administran en la colección `parking_spaces` de MongoDB (o en la tabla equivalente de PostgreSQL). Cada espacio está asociado a una sede y zona, tiene un código único dentro de la sede, tipos de vehículo admitidos y un estado (`available`, `occupied`, `reserved` o `out_of_service`). `reserved` lo asigna el sistema (ver más abajo).

- `POST /api/v1/parkings/{parking_id}/spaces`: crea un espacio.
- `GET /api/v1/parkings/{parking_id}/spaces`: lista espacios; admite filtros opcionales `status` y `vehicle_type`.
- `GET /api/v1/parkings/{parking_id}/availability`: consulta espacios disponibles y cantidad; admite `vehicle_type`.
- `GET /api/v1/parking-spaces/{space_id}`: consulta un espacio.
- `PATCH /api/v1/parking-spaces/{space_id}`: actualiza código, zona, tipos admitidos o estado.
- `DELETE /api/v1/parking-spaces/{space_id}`: elimina un espacio.

El `parking_id` se toma de la ruta y no se repite en el JSON. El cuerpo del espacio incluye `zone_id`, que debe existir dentro de la sede. Los tipos canónicos del sistema son `carro`, `moto` y `bicicleta`; también se aceptan `car`, `motorcycle` y `bicycle` como alias y se normalizan a esos valores.

#### Reserva automática de espacios

Un espacio pasa a `reserved` cuando tiene una reserva `pending` o `confirmed` cuya ventana de retención `[starts_at - RESERVATION_HOLD_MINUTES_BEFORE, ends_at)` contiene el momento actual (15 minutos por defecto). Cuando ninguna reserva queda en esa ventana, vuelve a `available`.

- Solo cambian automáticamente `available` y `reserved`. Los estados `occupied` y `out_of_service` nunca se sobrescriben.
- La sincronización se ejecuta antes de consultar disponibilidad, listar espacios o registrar una entrada, después de crear, confirmar o cancelar una reserva, y en cada pasada de la tarea programada de reservas (ver Ciclo de vida de la reserva).
- `GET /api/v1/parkings/{parking_id}/availability` cuenta solo los espacios en estado `available`.

### Redis opcional

Redis almacena temporalmente el resultado de disponibilidad por sede y tipo de vehículo. MongoDB o PostgreSQL siguen siendo la fuente persistente. La caché expira según `REDIS_AVAILABILITY_TTL_SECONDS` y se invalida cuando se crea, actualiza o elimina un espacio, y cuando la sincronización automática cambia el estado de algún espacio a `reserved` o `available`.

En `.env`, configurar `REDIS_ENABLED=true` para activar la integración o `false` para ejecutar sin ella. `REDIS_URL` define la conexión. Con Docker Compose, Redis está disponible en el puerto 6379; la aplicación no usa la caché cuando la opción está desactivada.

### Uso de Redis

| Uso | Clave | TTL | Sin Redis |
|---|---|---|---|
| Disponibilidad por sede y tipo | `smartpark:availability:{parking_id}:{vehicle_type}` (`all` si no se filtra) | `REDIS_AVAILABILITY_TTL_SECONDS` | Consulta directa a la base de datos |
| Lock por espacio al reservar | `smartpark:space-lock:{space_id}` | 15 s | La base impide el cruce por sí sola: MongoDB con un lock por espacio en `space_locks` y PostgreSQL con `pg_advisory_xact_lock` |
| Idempotencia de pagos | `smartpark:idempotency:payment:{idempotency_key}` | `REDIS_IDEMPOTENCY_TTL_SECONDS` (86400 por defecto) | Índices únicos de MongoDB |
| Alertas | ZSET `smartpark:alerts:reservations` (score = fecha límite de confirmación) y `smartpark:alerts:sessions` (score = entrada) | Sin TTL; los miembros se quitan al confirmar, cancelar, marcar como no usada, completar (al ingresar con la reserva) o salir | Consulta equivalente en MongoDB, también si el ZSET está vacío |
| Caché de reportes | `smartpark:report:{nombre}:{parámetros JSON}` | `REDIS_REPORT_TTL_SECONDS` (60 por defecto) | El reporte se calcula en cada petición |

Si Redis falla al leer o escribir caché, la operación continúa con la base de datos. La excepción es el lock de reservas: si no puede adquirirse, la reserva responde `409`.

### Tarifas y reservas

Las tarifas se guardan en la colección `tariffs` y se consultan por sede, tipo de vehículo y estado. Un `manager` o `admin` puede crearlas con `POST /api/v1/tariffs`, cuyo cuerpo incluye `parking_id`, o con `POST /api/v1/parkings/{parking_id}/tariffs`, donde `parking_id` se toma de la ruta y el cuerpo puede omitirlo; si el cuerpo trae otro valor, responde `422`. Ambos reciben `name`, `vehicle_type`, `hourly_rate` y, opcionalmente, `currency`, `reservation_rate` y `billing_increment_minutes`.

| Endpoint | Acceso | Filtros |
|---|---|---|
| `GET /api/v1/tariffs` | Usuario autenticado | `parking_id`, `vehicle_type`, `active` (todas las sedes o una) |
| `GET /api/v1/parkings/{parking_id}/tariffs` | Usuario autenticado | `active` |
| `PATCH /api/v1/parkings/{parking_id}/tariffs/{tariff_id}` | `manager` o `admin` | Actualiza precio, nombre, incremento o estado |

Desactivar una tarifa conserva su historial.

Un usuario autenticado crea una reserva con `POST /api/v1/reservations`, que queda en estado `pending`, enviando `space_id`, `vehicle_id`, `tariff_id`, `starts_at`, `ends_at` (fechas ISO 8601 con zona horaria) y `idempotency_key` (única por usuario). `GET /api/v1/reservations` lista sus reservas y `POST /api/v1/reservations/{reservation_id}/cancel` cancela una reserva `pending` o `confirmed`; el cuerpo exige el motivo: `{"reason": "..."}` (de 3 a 200 caracteres). El cálculo estimado suma la tarifa de reserva y el cobro por bloques configurados, redondeando cada fracción al siguiente bloque. La reserva conserva una copia de la tarifa y el estimado para que cambios futuros no alteren el precio histórico; el cobro final pertenece al flujo de salida/pago.

#### Ciclo de vida de la reserva

| Estado | Significado |
|---|---|
| `pending` | Vigente. Debe confirmarse antes de `starts_at + RESERVATION_CONFIRM_GRACE_MINUTES` (15 minutos por defecto) |
| `confirmed` | Vigente. Confirmada por su dueño con `POST /api/v1/reservations/{reservation_id}/confirm` |
| `completed` | Usada: su titular ingresó al espacio con ella. Guarda `session_id` y `resolved_at` |
| `no_show` | No usada: una `confirmed` llegó a `ends_at` sin ingreso, o una `pending` no se confirmó a tiempo. Guarda `resolved_at` |
| `cancelled` | Cancelada desde `pending` o `confirmed`. Guarda `cancelled_by`, `cancelled_at` y `cancellation_reason` |

- Confirmar solo funciona desde `pending` y solo para el dueño. Si la reserva no existe, no está pendiente, no es del usuario o ya no está vigente, responde `404`.
- Cancelar puede hacerlo el dueño o un `manager`/`admin`, y queda registrado quién fue. Responde `404` si la reserva no existe, no es visible para el usuario o ya no está `pending` ni `confirmed`, y `422` si falta el motivo.
- Las reservas `pending` y `confirmed` bloquean el solapamiento de horarios en el mismo espacio.
- Una tarea programada resuelve las reservas no usadas cada `RESERVATION_SWEEP_INTERVAL_SECONDS` (60 segundos por defecto; `0` la desactiva): las marca `no_show`, las quita de las alertas, registra `reservation.no_show` y libera su espacio. Con varias instancias del backend, un bloqueo en Redis (`SET NX EX`) hace que solo una ejecute cada pasada. Además, crear, listar o confirmar reservas aplica la misma resolución antes de responder.
- Al arrancar, las reservas antiguas con estado `expired` se migran a `no_show`.

Las sesiones representan las estancias reales. `POST /api/v1/sessions/entry` inicia una sesión con `parking_id`, `space_id`, `vehicle_id`, `tariff_id` e `idempotency_key`, y acepta `reservation_id` opcional. El usuario solo puede ingresar un vehículo propio; manager/admin puede registrar ingresos operativos. La API valida sede, compatibilidad y tarifa activa, guarda una copia de la tarifa, marca el espacio ocupado y evita más de una sesión activa por espacio. `GET /api/v1/sessions` lista las sesiones del usuario; manager/admin puede consultar todas, filtrando por `parking_id` y `status` (`active` o `completed`).

#### Ingreso con reserva

Si el espacio está `reserved`, o si se envía `reservation_id`, solo puede ingresar el titular de una reserva `pending` o `confirmed` para ese espacio cuya ventana de retención contenga el momento actual. Sin `reservation_id`, el servidor busca esa reserva por usuario y espacio. Si no existe una reserva vigente, responde `409`:

| Caso | Mensaje |
|---|---|
| Espacio `reserved` sin reserva vigente del usuario | `El espacio está reservado; solo puede ingresar el titular de una reserva vigente` |
| `reservation_id` no vigente para ese espacio y usuario | `La reserva indicada no está vigente para este espacio y usuario` |
| Espacio que no está `available` ni `reserved` (`occupied`, `out_of_service`) | `El espacio no está disponible` |

Al ingresar con una reserva, esta pasa a `completed`, sale del ZSET de alertas y se registra el evento `reservation.completed`.

`POST /api/v1/sessions/{session_id}/exit` cierra la sesión del usuario autenticado o permite que manager/admin registre la salida. El servidor calcula duración real en minutos y cobra bloques completos con `hourly_rate` y `billing_increment_minutes`, redondeando el importe a dos decimales. La sesión queda con `payment_status: pending` hasta que se registre su pago (ver Pagos). La salida libera el espacio e invalida la caché Redis de disponibilidad.

### Pagos

`POST /api/v1/sessions/{session_id}/payments` registra el cobro de una sesión cerrada por su `total_amount` exacto.

```json
{
  "method": "cash",
  "idempotency_key": "pago-sesion-0001"
}
```

- `method`: `cash`, `card` o `transfer`. `idempotency_key`: entre 8 y 128 caracteres. Los campos desconocidos se rechazan.
- Responde `201` con el pago (`id`, `session_id`, `parking_id`, `user_id`, `amount`, `method`, `status: "paid"`, `idempotency_key`, `created_at`) y marca la sesión con `payment_status: paid`.
- `GET /api/v1/sessions/{session_id}/payments` lista los pagos de la sesión.
- Pueden consultarla el dueño de la sesión, `manager` y `admin`. Otro usuario recibe `403`.

| Código | Caso |
|---|---|
| 201 | Pago registrado |
| 200 | Reintento con la misma `idempotency_key` para la misma sesión: devuelve el pago original sin cobrar de nuevo |
| 404 | La sesión no existe |
| 403 | La sesión pertenece a otro usuario |
| 409 | La sesión sigue activa, ya fue pagada, o la clave de idempotencia ya se usó en otra sesión |
| 422 | Datos inválidos |
| 501 | Backend PostgreSQL |

Evitar duplicados: con Redis, la clave se reserva con `SET NX` en `smartpark:idempotency:payment:{idempotency_key}` durante `REDIS_IDEMPOTENCY_TTL_SECONDS`. Siempre existen índices únicos en MongoDB para `payments.idempotency_key` y `payments.session_id`. Un reintento con la misma clave para la misma sesión devuelve `200` con el pago original y no registra otro pago ni otro evento.

MongoDB y PostgreSQL conservan los datos persistentes mediante repositorios específicos seleccionados por `DATABASE_BACKEND`. Redis conserva la caché de disponibilidad existente y adquiere un lock temporal por espacio durante la creación de una reserva; el lock tiene TTL de 15 segundos y se libera solo si pertenece a esa operación. Ambos backends garantizan una clave única de idempotencia por usuario y mantienen índices de consulta por espacio/horario y usuario/fecha.


### Reportes

Los reportes requieren rol `manager` o `admin`. MongoDB los calcula con agregaciones (`$match`, `$group`, `$lookup`, `$unionWith`, `$project`, `$sort`). Con PostgreSQL, `occupancy` y `revenue` se calculan con consultas SQL agrupadas y devuelven la misma estructura; el resto de reportes solo está disponible con MongoDB y responde `501`.

`GET /api/v1/reports/occupancy` devuelve, por sede, el total de espacios, la cantidad en cada estado (`available`, `occupied`, `reserved`, `out_of_service`) y `occupancy_rate`: el porcentaje de espacios ocupados sobre los que están en servicio. El parámetro opcional `parking_id` limita el resultado a una sede.

`GET /api/v1/reports/occupancy/export` devuelve ese mismo reporte como archivo CSV descargable (`text/csv`, UTF-8 con BOM para que Excel muestre bien los acentos), con una fila por sede y una columna por estado. Acepta `parking_id`, reutiliza el mismo cálculo y la misma caché de Redis del reporte JSON, y no cambia el comportamiento de los demás endpoints.

`GET /api/v1/reports/revenue?date_from=...&date_to=...` devuelve, por sede y moneda, los ingresos (`revenue`), la cantidad de sesiones completadas y la duración promedio en minutos de las sesiones cuya salida ocurrió en el rango. `date_from` se incluye y `date_to` se excluye; ambas son fechas ISO 8601 y, si no traen zona horaria, se interpretan como UTC. `parking_id` es opcional. El índice `sessions_by_status_exit_date` respalda el filtro por estado y fecha de salida.

`GET /api/v1/reports/occupancy-timeline` devuelve la ocupación por intervalos (`bucket=hour` o `bucket=day`, `hour` por defecto). Sin `start` ni `end`, el rango son las últimas 24 horas hasta el momento de la petición. Cada intervalo, incluidos los que no tienen sesiones (valor 0), indica `active_sessions` (sesiones que se solapan con él) y `occupancy_rate` (0 a 100, sobre los espacios en servicio actuales: total menos `out_of_service`, limitado a 100). El rango admite como máximo 744 intervalos; si se supera, responde `422`.

Los reportes `peak-hours`, `sessions`, `reservations`, `parkings-comparison` y `users` aceptan `start` y `end` opcionales en ISO 8601 (`start` incluido, `end` excluido; sin zona horaria se interpretan como UTC) y responden `422` si `start` no es anterior a `end`. Las tasas son porcentajes de 0 a 100 y las horas están en UTC. Todos los reportes (incluidos `occupancy` y `revenue`) guardan su resultado en Redis como `smartpark:report:{nombre}:{parámetros}` durante `REDIS_REPORT_TTL_SECONDS` (60 segundos por defecto); sin Redis, el reporte se calcula en cada petición.

| Endpoint | Parámetros | Filtra por | Campos principales |
|---|---|---|---|
| `GET /api/v1/reports/peak-hours` | `parking_id`, `start`, `end` | Entrada de la sesión (`entry_at`) | `day_of_week` (1 = lunes ... 7 = domingo), `hour` (0-23, UTC), `sessions_count`; ordenado por cantidad descendente |
| `GET /api/v1/reports/sessions` | `parking_id`, `start`, `end` | Entrada (`entry_at`) | Por sede: `total_sessions`, `completed_sessions`, `avg_duration_minutes`, `min_duration_minutes`, `max_duration_minutes` (duraciones solo de sesiones completadas) |
| `GET /api/v1/reports/reservations` | `parking_id`, `start`, `end` | Inicio de la reserva (`starts_at`) | Por sede: `pending`, `confirmed`, `cancelled`, `no_show`, `completed` (las antiguas `expired` cuentan como `no_show`) |
| `GET /api/v1/reports/parkings-comparison` | `start`, `end` | Entrada (`entry_at`) | Una fila por sede y moneda: `currency`, `revenue` (sesiones completadas), `sessions_count`, `occupancy_rate` actual de la sede (no histórica). Una sede sin sesiones aparece con `currency: null` e ingreso 0 |
| `GET /api/v1/reports/occupancy-timeline` | `parking_id`, `start`, `end`, `bucket` (`hour` o `day`) | Solapamiento de sesiones con cada intervalo | Por intervalo: `bucket_start`, `active_sessions`, `occupancy_rate`; orden cronológico |
| `GET /api/v1/reports/users` | `parking_id`, `start`, `end`, `limit` (1-100, 20 por defecto) | Sesiones por `entry_at`, reservas por `starts_at` | Una fila por usuario y moneda: `user_name`, `currency`, `sessions_count`, `total_spent`, `avg_duration_minutes`, `reservations_count`, `cancelled_reservations`, `cancellation_rate` (%). `limit` cuenta usuarios, no filas; un usuario con solo reservas aparece con `currency: null`. Orden: mayor gasto en alguna moneda, descendente |

Notas:

- `completed` en reservas cuenta las reservas usadas al ingresar al espacio (ver Sesiones).
- `occupancy-timeline` sin `end` calcula el rango con la hora de cada petición, así que la clave de caché cambia en cada llamada y el resultado no se reutiliza. Con `end` explícito, la caché sí se aprovecha.
- `/reports/revenue` filtra por fecha de salida (`exit_at`); `parkings-comparison` y `users` usan la fecha de entrada. Ningún reporte suma importes de monedas distintas.

## 🔔 Alertas

Solo para `manager` y `admin`, y solo con MongoDB (`501` con PostgreSQL).

| Endpoint | Parámetro | Devuelve |
|---|---|---|
| `GET /api/v1/alerts/reservations-expiring` | `within_minutes` (1-10080, 30 por defecto) | Reservas `pending` cuya fecha límite de confirmación cae dentro de la ventana: `reservation_id`, `parking_id`, `space_id`, `user_id`, `starts_at`, `confirm_deadline`, `minutes_remaining` |
| `GET /api/v1/alerts/long-sessions` | `over_minutes` (1-100000, 240 por defecto) | Sesiones activas con entrada anterior al umbral: `session_id`, `parking_id`, `space_id`, `vehicle_id`, `user_id`, `entry_at`, `duration_minutes` |

Con Redis, las alertas leen los ZSET de alertas y consultan MongoDB por los ids obtenidos. Sin Redis, o si Redis falla, consultan MongoDB directamente. Si el ZSET está vacío (por ejemplo, después de reiniciar Redis), también consultan MongoDB, así que no se pierden alertas.

## 🧾 Eventos

`GET /api/v1/events` lista los eventos del más reciente al más antiguo. Solo para `manager` y `admin`, y solo con MongoDB (`501` con PostgreSQL).

Filtros: `parking_id`, `type`, `start` (incluido), `end` (excluido) y `limit` (1-500, 100 por defecto). Cada evento devuelve `id`, `type`, `parking_id`, `entity_id`, `user_id`, `payload` y `created_at`.

| Tipo | `entity_id` | `payload` |
|---|---|---|
| `session.entry` | id de la sesión | `space_id`, `vehicle_id` |
| `session.exit` | id de la sesión | `duration_minutes`, `total_amount` |
| `reservation.created` | id de la reserva | `space_id`, `starts_at`, `ends_at` |
| `reservation.confirmed` | id de la reserva | `{}` |
| `reservation.cancelled` | id de la reserva | `reason` |
| `reservation.no_show` | id de la reserva | — |
| `payment.registered` | id del pago | `session_id`, `amount`, `method` |
| `reservation.completed` | id de la reserva | `session_id`, `space_id` |

Los eventos se registran en la misma operación. Si su escritura falla, el error queda en el log y la operación de negocio no falla.

## 🖥️ Interfaz web

La interfaz es una SPA en React + Vite, ubicada en `frontend/`. Todos sus textos están en español.

Cubre el inicio de sesión, sedes y disponibilidad, vehículos, reservas (crear, confirmar, cancelar), sesiones (entrada, salida y pago) y, para `manager` y `admin`, reportes, alertas y eventos. Los reportes incluyen gráficas: línea de ocupación por horario, mapa de calor de horas pico y barras de ingresos y comparativos.

Cada usuario registra y lista sus propios vehículos desde la sección "Mis vehículos" y luego los usa para reservar o registrar entradas.

### Desarrollo

Con la API en ejecución en `http://localhost:8000`:

```bash
cd frontend
npm ci
npm run dev
```

Vite muestra la URL local (por defecto `http://localhost:5173`) y redirige las peticiones `/api` a `http://localhost:8000`.

### Producción

```bash
cd frontend
npm run build
```

El build genera `frontend/dist`. FastAPI sirve esa carpeta en `http://localhost:8000/app` solo si existe al iniciar la aplicación (ejecución local sin Docker). Con Docker Compose, el servicio `frontend` (`docker/frontend.Dockerfile` + nginx) construye la interfaz y la sirve en `http://localhost:5173/app/`; la imagen del backend ya no incluye el frontend.

## 🎭 Simulador de entradas y salidas

`scripts/simulator.py` genera entradas, salidas y, opcionalmente, reservas y pagos a través de la API HTTP, para demos y datos de prueba.

```bash
python scripts/simulator.py --base-url http://localhost:8000 --email <admin> --password <clave> --setup --rate 2 --duration 30 --pay
```

| Opción | Descripción |
|---|---|
| `--email`, `--password` | Cuenta `admin` o `manager` (obligatoria) |
| `--base-url` | URL de la API (`http://localhost:8000` por defecto) |
| `--parking-id` | Sede a usar; por defecto, la sede del simulador o la primera |
| `--rate` | Eventos por segundo (2 por defecto) |
| `--duration` | Duración en segundos (300 por defecto) |
| `--max-stay-minutes` | Estancia máxima antes de forzar la salida (120 por defecto) |
| `--reservations` | Crea también reservas |
| `--pay` | Registra pagos de las sesiones cerradas |
| `--seed` | Semilla del generador aleatorio (42 por defecto) |
| `--setup` | Crea los datos de demo que falten antes de simular; requiere cuenta `admin` |

Notas:

- Las cuentas de demo (`sim.userNN@smartpark-sim.com`) usan una contraseña fija definida en el script. Son solo para demos locales.
- `--max-stay-minutes` se mide con el reloj real, no con un tiempo simulado.
- Con PostgreSQL, los pagos responden `501`; el simulador deja de intentar pagar esas sesiones.
- El script requiere `httpx`, incluido en `requirements.txt`.

## ⚡ Pruebas de performance

La comparación de tiempos entre PostgreSQL, MongoDB sin Redis y MongoDB con Redis, y el efecto de la caché de reportes, está en [docs/performance.md](docs/performance.md). Los escenarios de k6 están en `perf/` y se ejecutan con `perf/run.sh`.

## 🗄️ Colecciones e índices de MongoDB

| Colección | Índices |
|---|---|
| `payments` | Únicos: `idempotency_key` (`unique_payment_idempotency`) y `session_id` (`unique_payment_session`) |
| `parking_events` | `(parking_id, created_at desc)` (`events_by_parking_created`) y `(type, created_at desc)` (`events_by_type_created`) |
| `reservations` | `(status, starts_at)` (`reservations_by_status_start`) y `(parking_id, created_at desc)` (`reservations_by_parking_created`) |
| `parking_sessions` | `(status, entry_at)`, `(parking_id, entry_at desc)` y `(user_id, entry_at desc)` |
| `space_locks` | TTL sobre `expires_at` (`expire_space_locks`). Su `_id` es el espacio: solo una operación a la vez revisa el cruce de horarios e inserta la reserva. El lock vence a los 15 s si el proceso falla |

## ⚠️ Limitaciones conocidas

- Sin `end`, la caché de `occupancy-timeline` no se reutiliza (ver Reportes).
- Una reserva puede tardar hasta `RESERVATION_SWEEP_INTERVAL_SECONDS` en pasar a `no_show` si nadie consulta reservas mientras tanto.
- La interfaz web no tiene pruebas automatizadas.
