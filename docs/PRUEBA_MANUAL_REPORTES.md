# Prueba manual: 4 reportes nuevos + caché Redis

Esta guía no requiere Python instalado en tu máquina: la API, MongoDB, Redis y las pruebas corren dentro de los contenedores de `docker-compose.yml`. Los comandos están probados en PowerShell (Windows) desde la raíz del proyecto.

## 1. Preparar `.env`

Si todavía no existe `.env`:

```powershell
Copy-Item .env.example .env
```

Edita `.env` y asegúrate de tener:

```env
JWT_SECRET_KEY=<una cadena aleatoria de al menos 32 caracteres>
ADMIN_EMAIL=admin@gmail.com
REDIS_ENABLED=true
```

`REDIS_ENABLED=true` es necesario para que la API cree la conexión con Redis; `.env.example` trae `false` por defecto. En Docker Compose, la API siempre apunta a `redis://redis:6379/0`, así que no necesitas cambiar `REDIS_URL`.

Puedes generar la clave con:

```powershell
-join ((48..57) + (65..90) + (97..122) | Get-Random -Count 48 | ForEach-Object { [char]$_ })
```

Si ya tenías contenedores de SmartPark de otro entorno, detenlos antes para evitar conflictos de nombres y puertos (`docker compose down`; no uses `-v` si quieres conservar datos).

## 2. Levantar los contenedores

```powershell
docker compose up --build -d
docker compose ps
```

Debes ver los cuatro servicios arriba y, cuando termine el healthcheck, MongoDB, Redis y PostgreSQL como `healthy`. La API queda en el puerto 8000:

```powershell
Invoke-RestMethod http://localhost:8000/health
```

Respuesta esperada: `status = UP`.

## 3. Crear el administrador y obtener el token

El endpoint de reportes exige rol `manager` o `admin`. Si registras el correo configurado en `ADMIN_EMAIL`, el usuario recibe rol `admin`.

```powershell
$base = "http://localhost:8000/api/v1"
$adminBody = @{
  full_name = "Admin SmartPark"
  email = "admin@gmail.com"
  phone = "3001234567"
  password = "AdminClave123"
} | ConvertTo-Json

try {
  Invoke-RestMethod -Method Post -Uri "$base/users" -ContentType "application/json" -Body $adminBody | Out-Null
  Write-Output "Administrador creado"
} catch {
  Write-Output "El administrador ya existía (o el correo no coincide con ADMIN_EMAIL); continúa con el login"
}

$login = Invoke-RestMethod -Method Post -Uri "$base/auth/login" `
  -ContentType "application/x-www-form-urlencoded" `
  -Body @{ username = "admin@gmail.com"; password = "AdminClave123" }
$headers = @{ Authorization = "Bearer $($login.access_token)" }
Write-Output ("Token listo, expira en {0} segundos" -f $login.expires_in)
```

Si el administrador ya existía con otra contraseña, usa esas credenciales en el login. Mantén esta misma ventana de PowerShell porque `$base` y `$headers` se reutilizan en los pasos siguientes.

## 4. Cargar datos de demostración

El script crea dos sedes, seis espacios, seis estancias y cinco reservas. Es idempotente: si lo ejecutas varias veces, reemplaza solo sus documentos demo (marcados con `demo: true`).

```powershell
Get-Content -Raw .\scripts\seed_reports_demo.js |
  docker compose exec -T mongodb mongosh --quiet "mongodb://localhost:27017/smartpark"
```

Al final debe imprimir:

```text
parkings: 2,
parking_spaces: 6,
parking_sessions: 6,
reservations: 5
```

Mongosh puede mostrar varios prompts `smartpark>`; es normal. Si ya tenías datos reales en la base, los reportes también los incluirán, por lo que los totales serán mayores que los de esta guía.

Los datos demo incluyen:

- **Sede Central** (`64b000000000000000000001`): 4 espacios, 2 estancias completadas y 1 activa. Ingresos COP 15000.00.
- **Sede Norte** (`64b000000000000000000002`): 2 espacios, 2 estancias completadas y 1 activa. Ingresos COP 9000.00.
- 5 reservas: 2 confirmadas, 2 canceladas y 1 confirmada con `ends_at` hace una hora (debe salir como **vencida**).
- Estancias iniciadas en horas 08, 09, 10 y 12 UTC de los dos días anteriores, para que la hora pico sea las 08:00.

## 5. Probar los cuatro reportes

Todos estos comandos se ejecutan en la misma ventana de PowerShell del paso 3. Se esperan los valores indicados si solo tienes los datos demo.

### 5.1 Horas y días de mayor ocupación

```powershell
Invoke-RestMethod -Headers $headers -Uri "$base/reports/peak-hours" | ConvertTo-Json -Depth 6
```

Verifica:

- `total_sessions = 6`.
- `by_hour` contiene las horas 8, 9, 10 y 12.
- `peak_hour.hour = 8` con `sessions = 3`.
- `by_weekday` muestra los dos días de las estancias y `peak_weekday` es el día que concentra 4 sesiones.
- `average_duration_minutes = 60.0` (promedio de las 4 estancias completadas).

Filtro por sede:

```powershell
Invoke-RestMethod -Headers $headers -Uri "$base/reports/peak-hours?parking_id=64b000000000000000000001"
```

Para Sede Central debe dar `total_sessions = 3` y `peak_hour.hour = 8`.

### 5.2 Historial y duración de estancias

```powershell
Invoke-RestMethod -Headers $headers -Uri "$base/reports/sessions" | ConvertTo-Json -Depth 6
```

Verifica:

- `total_sessions = 6`, `active_sessions = 2`, `completed_sessions = 4`.
- `average_duration_minutes = 60.0`.
- La lista `sessions` viene ordenada de la más reciente a la más antigua.
- Las estancias activas tienen `exit_at = null`, `duration_minutes = null` y `total_amount = null`.

Filtros:

```powershell
Invoke-RestMethod -Headers $headers -Uri "$base/reports/sessions?status=active"
Invoke-RestMethod -Headers $headers -Uri "$base/reports/sessions?limit=2"
```

- Con `status=active`: `total_sessions = 2`, `active_sessions = 2`, `completed_sessions = 0`.
- Con `limit=2`: el resumen sigue mostrando 6 estancias, pero la lista `sessions` trae 2.

### 5.3 Reservas confirmadas, canceladas y vencidas

```powershell
Invoke-RestMethod -Headers $headers -Uri "$base/reports/reservations" | ConvertTo-Json -Depth 6
```

Verifica:

- `total_reservations = 5`, `confirmed = 2`, `cancelled = 2`, `expired = 1`, `other = 0`.
- `by_parking`: Sede Central con 2 reservas (1 confirmada, 1 cancelada) y Sede Norte con 3 (1 confirmada, 1 cancelada, 1 vencida).

La reserva vencida está guardada con `status = "confirmed"` y `ends_at` en el pasado: la clasificación de vencida la calcula MongoDB en la agregación con `$$NOW`, sin apoyarse en el servicio de reservas. Comprueba el filtro por sede:

```powershell
Invoke-RestMethod -Headers $headers -Uri "$base/reports/reservations?parking_id=64b000000000000000000001"
```

Para Sede Central debe dar `total_reservations = 2`, `confirmed = 1`, `cancelled = 1`, `expired = 0`.

### 5.4 Comparativa de ingresos y ocupación entre sedes

Primero define un rango que cubra las salidas de las estancias demo:

```powershell
$from = (Get-Date).ToUniversalTime().AddDays(-7).ToString("yyyy-MM-ddTHH:mm:ssZ")
$to = (Get-Date).ToUniversalTime().AddDays(1).ToString("yyyy-MM-ddTHH:mm:ssZ")
Invoke-RestMethod -Headers $headers -Uri "$base/reports/comparison?date_from=$from&date_to=$to" | ConvertTo-Json -Depth 6
```

Verifica por sede:

| Sede | Espacios | Ocupados | Ocupación | Estancias completadas | Ingresos |
|---|---:|---:|---:|---:|---:|
| Sede Central | 4 | 3 | 75.0% | 2 | COP 15000.00 |
| Sede Norte | 2 | 1 | 50.0% | 2 | COP 9000.00 |

La ocupación es actual (de `parking_spaces`); los ingresos son de las estancias completadas cuya salida cae en `[date_from, date_to)`. El filtro opcional `parking_id` limita la comparativa a una sede.

## 6. Comprobar la caché Redis

Después de las llamadas anteriores deben existir claves con el prefijo `smartpark:reports:`:

```powershell
docker compose exec -T redis redis-cli --scan --pattern "smartpark:reports:*"
$keys = docker compose exec -T redis redis-cli --scan --pattern "smartpark:reports:*"
foreach ($key in $keys) {
  $ttl = docker compose exec -T redis redis-cli ttl $key
  Write-Output "$key TTL=$ttl"
}
```

Debes ver claves para `peak-hours`, `sessions`, `reservations` y `comparison`, con TTL de 60 segundos o menos y mayor que 0. La clave incluye el hash de los filtros; si repites una consulta con los mismos filtros dentro del TTL, la API responde desde Redis.

Si ya pasó más de un minuto desde el paso 5, repite las cuatro llamadas antes de revisar las claves.

### Prueba fina de caché (opcional; hacer rápido, antes de que venza el TTL)

1. Vacía la caché de reportes, llama a reservas y anota los contadores.

```powershell
$keys = docker compose exec -T redis redis-cli --scan --pattern "smartpark:reports:*"
foreach ($key in $keys) { docker compose exec -T redis redis-cli del $key | Out-Null }
Invoke-RestMethod -Headers $headers -Uri "$base/reports/reservations"
```

Con datos demo deben salir `confirmed = 2`, `cancelled = 2`, `expired = 1`.

2. Cambia en MongoDB la reserva demo vencida (id `64b000000000000000000405`) de `confirmed` a `cancelled` y vuelve a llamar inmediatamente al reporte:

```powershell
@'
db.reservations.updateOne({_id: ObjectId("64b000000000000000000405")}, {$set: {status: "cancelled"}})
'@ | docker compose exec -T mongodb mongosh --quiet "mongodb://localhost:27017/smartpark"
Invoke-RestMethod -Headers $headers -Uri "$base/reports/reservations"
```

Si la caché sigue caliente, la respuesta debe conservar `cancelled = 2`, `expired = 1` aunque MongoDB ya cambió.

3. Borra las claves de reportes y repite la llamada:

```powershell
$keys = docker compose exec -T redis redis-cli --scan --pattern "smartpark:reports:*"
foreach ($key in $keys) { docker compose exec -T redis redis-cli del $key | Out-Null }
Invoke-RestMethod -Headers $headers -Uri "$base/reports/reservations"
```

Ahora debe recalcular: `cancelled = 3`, `expired = 0`.

4. Restaura los datos demo y limpia la caché:

```powershell
Get-Content -Raw .\scripts\seed_reports_demo.js |
  docker compose exec -T mongodb mongosh --quiet "mongodb://localhost:27017/smartpark"
$keys = docker compose exec -T redis redis-cli --scan --pattern "smartpark:reports:*"
foreach ($key in $keys) { docker compose exec -T redis redis-cli del $key | Out-Null }
```

## 7. Validaciones y permisos (comprobaciones rápidas)

Estas llamadas deben fallar aunque el reporte sea válido:

| Caso | Llamada | Código esperado |
|---|---|---|
| `parking_id` inválido | `GET /api/v1/reports/peak-hours?parking_id=no-es-id` | 422 |
| `status` inválido en sesiones | `GET /api/v1/reports/sessions?status=pending` | 422 |
| Rango invertido | `GET /api/v1/reports/reservations?date_from=2026-12-10T00:00:00Z&date_to=2026-12-01T00:00:00Z` | 422 |
| Sin token | `GET /api/v1/reports/peak-hours` | 401 |
| Usuario sin rol manager/admin | llamada con el token de un usuario normal | 403 |
| Reportes con backend PostgreSQL | `DATABASE_BACKEND=postgresql` | 200 (los 6 reportes funcionan en ambos backends) |

Un ejemplo para ver el 422 desde PowerShell:

```powershell
try {
  Invoke-RestMethod -Headers $headers -Uri "$base/reports/peak-hours?parking_id=no-es-id"
} catch {
  Write-Output $_.Exception.Response.StatusCode.value__
}
```

## 8. Confirmar que no se rompió lo existente

Los reportes anteriores siguen funcionando con las mismas respuestas:

```powershell
Invoke-RestMethod -Headers $headers -Uri "$base/reports/occupancy"
Invoke-RestMethod -Headers $headers -Uri "$base/reports/revenue?date_from=$from&date_to=$to"
```

Con los datos demo, `occupancy` debe dar 75.0% para Sede Central y 50.0% para Sede Norte, y `revenue` debe dar COP 15000.00 y COP 9000.00 respectivamente. Estos dos reportes no usan la caché Redis, igual que antes de este cambio.

Ejecuta las pruebas automatizadas dentro del contenedor:

```powershell
docker compose exec -T backend pytest -q
```

Deben pasar las 74 pruebas.

## 9. Limpiar los datos demo y detener los contenedores

Para quitar solo los documentos de demostración (sin tocar tus datos reales):

```powershell
Get-Content -Raw .\scripts\cleanup_reports_demo.js |
  docker compose exec -T mongodb mongosh --quiet "mongodb://localhost:27017/smartpark"
```

Para detener los contenedores conservando los volúmenes:

```powershell
docker compose down
```

Si quieres eliminar también los datos persistidos de prueba, usa `docker compose down -v` (esto borra los volúmenes de MongoDB y PostgreSQL).
