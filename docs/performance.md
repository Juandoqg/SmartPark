# Comparación de rendimiento: PostgreSQL vs MongoDB vs MongoDB + Redis

## Objetivo

Medir si el uso de una base de datos relacional (PostgreSQL) frente a MongoDB, y la caché de Redis, produce una mejora en el tiempo de ejecución de los endpoints de SmartPark. Se comparan tres configuraciones con el mismo conjunto de datos y la misma carga:

- **a. PostgreSQL** (`DATABASE_BACKEND=postgresql`, `REDIS_ENABLED=false`)
- **b. MongoDB** (`DATABASE_BACKEND=mongodb`, `REDIS_ENABLED=false`)
- **c. MongoDB + Redis** (`DATABASE_BACKEND=mongodb`, `REDIS_ENABLED=true`)

Además se compara la caché de reportes con Redis activado frente a desactivado, sobre los tres reportes de agregación de MongoDB.

## Entorno

| Elemento | Valor |
|---|---|
| Equipo | MacBook Pro, Apple Silicon (arm64) |
| Sistema operativo | Darwin 27.2.0 (`uname -a`: Darwin Kernel Version 27.2.0) |
| Docker | 29.10.1 (Docker Desktop para macOS) |
| Imágenes | `postgres:16` (PostgreSQL 16.16), `mongo:7` (mongod v7.0.45), `redis:7` (Redis 7.4.12), `grafana/k6` (versión no registrada en la ejecución) |
| Servidor de aplicación | uvicorn, un solo worker, sin recarga, en el host (Python del `.venv`) |
| Generador de carga | k6 en contenedor Docker, alcanzando el host por `host.docker.internal` |
| Carga | 10 VUs constantes, 20 s por escenario, bucle cerrado sin pausas |

Cada escenario es un endpoint en una configuración. Para cada configuración se levantan contenedores nuevos (`sp-perf-*`) en puertos aleatorios de localhost, se siembra la base de datos desde cero y luego se ejecutan los escenarios.

## Conjunto de datos

Sembrado con `perf/seed.py`, por la API HTTP, igual para las tres configuraciones:

- 22 usuarios: 1 administrador (bootstrap con `ADMIN_EMAIL`), 1 gerente y 20 usuarios.
- 2 sedes, cada una con 2 zonas, 2 tarifas (carro y moto) y 40 espacios (80 en total).
- 50 vehículos: 20 de los usuarios y 30 del administrador (pool de escritura, un espacio y un vehículo por VU).
- 10 sesiones cerradas en la sede 2. En MongoDB, cada una tiene además un pago registrado.
- 10 reservas pendientes en la sede 2.

**Diferencia en PostgreSQL:** los pagos son exclusivos de MongoDB (requisito de la especificación). `POST /sessions/{id}/payments` responde 501 en PostgreSQL, así que las 10 sesiones quedan cerradas sin pago. El resto del conjunto es el mismo.

## Metodología

- Un escenario por endpoint y configuración. Los endpoints de lectura son `GET /parkings`, `GET /parkings/{id}/availability` y `GET /reservations`. El de escritura es `POST /sessions/entry` seguido de `POST /sessions/{id}/exit`, con clave de idempotencia única por petición.
- Los reportes (`GET /reports/occupancy`, `/revenue`, `/peak-hours`) existen solo en MongoDB. Se ejecutan en las configuraciones b y c para comparar la caché de reportes.
- Métricas de k6: latencia media y p95 de `http_req_duration`, peticiones por segundo y porcentaje de error (`http_req_failed`). Se guarda el resumen JSON completo de cada escenario.
- Ejecución principal: `perf/run.sh` (ejecución 4). Para comprobar la repetibilidad se repitió b y c en la ejecución 3, con el mismo código de carga y el mismo conjunto de datos.

## Resultados (ejecución 4, 10 VUs, 20 s)

Todos los escenarios tuvieron 0,00 % de error.

| Configuración | Endpoint | Peticiones | req/s | Media (ms) | p95 (ms) | Error % |
|---|---|---:|---:|---:|---:|---:|
| PostgreSQL (sin Redis) | parkings | 40852 | 2042.2 | 4.84 | 6.11 | 0.00 |
| PostgreSQL (sin Redis) | availability | 22293 | 1114.3 | 8.93 | 10.59 | 0.00 |
| PostgreSQL (sin Redis) | reservations | 40769 | 2038.2 | 4.85 | 5.77 | 0.00 |
| PostgreSQL (sin Redis) | write | 20008 | 999.6 | 9.91 | 14.18 | 0.00 |
| MongoDB (sin Redis) | parkings | 46626 | 2331.0 | 4.25 | 6.05 | 0.00 |
| MongoDB (sin Redis) | availability | 21271 | 1063.1 | 9.36 | 11.55 | 0.00 |
| MongoDB (sin Redis) | reservations | 37262 | 1862.8 | 5.32 | 6.65 | 0.00 |
| MongoDB (sin Redis) | write | 17584 | 878.7 | 11.30 | 13.72 | 0.00 |
| MongoDB + Redis | parkings | 45034 | 2251.5 | 4.40 | 6.48 | 0.00 |
| MongoDB + Redis | availability | 21150 | 1056.9 | 9.40 | 15.24 | 0.00 |
| MongoDB + Redis | reservations | 35080 | 1753.7 | 5.65 | 8.46 | 0.00 |
| MongoDB + Redis | write | 12972 | 648.3 | 15.33 | 21.78 | 0.00 |

### Caché de reportes (solo MongoDB)

| Reporte | Sin caché: media / p95 (ms), req/s | Con Redis: media / p95 (ms), req/s |
|---|---|---|
| occupancy | 4.62 / 5.60, 2145.9 | 4.19 / 6.04, 2362.2 |
| revenue | 18.05 / 20.65, 551.2 | 5.10 / 6.93, 1940.4 |
| peak-hours | 11.20 / 14.71, 886.9 | 3.74 / 5.45, 2649.1 |

Repetición en la ejecución 3 (mismo diseño, distinta corrida): sin caché, occupancy 4.70 ms, revenue 18.32 ms, peak-hours 11.30 ms; con Redis, 3.74 ms, 3.96 ms y 3.98 ms. La dirección del efecto se repite; la magnitud en occupancy y en peak-hours varía entre corridas.

## Análisis

**Redis en reportes.** Es la mejora más clara. El reporte `revenue` baja su latencia media de 18,05 a 5,10 ms y sube de 551 a 1940 req/s. Esto es consistente con el costo de la agregación: filtrar y agrupar en cada petición las sesiones completadas del rango (`$match` + `$group` sobre `parking_sessions`) es el paso caro, y con TTL de 60 s las peticiones repetidas con los mismos parámetros se sirven desde caché. `occupancy` tiene un costo de agregación bajo, así que la mejora es menor.

**Redis en lecturas y escritura.** No se observó una mejora consistente. En `availability` la media fue prácticamente igual (9,36 frente a 9,40 ms) y el p95 empeoró (11,55 frente a 15,24 ms). En la ejecución 3 la caché sí mejoró la media (9,14 frente a 7,50 ms), lo que indica que la diferencia está dentro del ruido de la medición. Con un conjunto pequeño, MongoDB responde rápido sin caché, y cada lectura con Redis añade un viaje de red. En `write`, Redis empeoró la latencia (11,30 a 15,33 ms); el coste de los bloqueos de espacio en Redis es una explicación plausible, aunque no se midió aisladamente.

**PostgreSQL frente a MongoDB.** En los endpoints compartidos, las diferencias son pequeñas (dentro de aproximadamente un 15 %):

- `parkings`: MongoDB un poco más rápido (4,25 frente a 4,84 ms).
- `reservations`: PostgreSQL un poco más rápido (4,85 frente a 5,32 ms).
- `availability`: prácticamente igual (8,93 frente a 9,36 ms).
- `write`: PostgreSQL más rápido (9,91 frente a 11,30 ms). Una causa plausible, no medida, es que MongoDB registra un evento en `parking_events` por cada entrada y salida, mientras que en PostgreSQL esa grabación no existe (los eventos son exclusivos de MongoDB). La escritura en PostgreSQL además reclama el espacio con un `UPDATE ... WHERE status='available'` dentro de una transacción.

En una carga pequeña, la diferencia entre motores viene más del diseño de las consultas y de las escrituras adicionales que del motor en sí. El pool de conexiones de asyncpg y el de PyMongo no se ajustaron en este experimento.

**Conclusión.** Para este conjunto de datos y esta carga, PostgreSQL y MongoDB ofrecen latencias muy parecidas en los endpoints compartidos, y Redis solo aporta una mejora medible en los reportes de agregación. Los reportes no tienen equivalente en PostgreSQL en este proyecto, así que la comparación relacional frente a MongoDB en agregaciones no se pudo medir.

## Amenazas a la validez

- Una sola máquina (portátil de escritorio con Docker Desktop para macOS). Docker en macOS corre en una máquina virtual y el generador de carga comparte CPU con la aplicación y las bases de datos.
- Carga cerrada de 10 VUs durante 20 s, sin pausas. Mide capacidad bajo saturación, no latencia con tráfico real.
- Conjunto de datos pequeño (2 sedes, 80 espacios, 22 usuarios). Con estos volúmenes el motor no tiene mucho trabajo y la caché del propio motor queda caliente.
- Las cachés están calientes: la caché de disponibilidad (TTL 30 s) y la de reportes (TTL 60 s) se llenan en el primer segundo.
- Los reportes solo se miden en MongoDB, por diseño de la especificación.
- En PostgreSQL no hay pagos: las 10 sesiones quedan cerradas sin pago. El conjunto difiere en eso.
- Una sola corrida para la configuración a. Las configuraciones b y c (incluidos los reportes) se repitieron una vez (ejecución 3); los resultados crudos de esa repetición no se guardaron en el repositorio. El ruido entre corridas es de varios por ciento en los endpoints y mayor en algunos de ellos (por ejemplo, `availability` con Redis).
- No se registró la versión de la imagen `grafana/k6`.

## Defecto encontrado en la aplicación

`POST /api/v1/parkings/{parking_id}/tariffs` responde **422** si el cuerpo no incluye también `parking_id`, aunque el identificador ya va en la ruta (`TariffCreate` exige el campo en el cuerpo). Esto ya existe en la línea base `15224e1`. El seed lo evita enviando `parking_id` en el cuerpo. No se corrigió el código de la aplicación en esta tarea.

## Cómo reproducir

Requisitos: Docker en ejecución, el entorno `.venv` del proyecto con sus dependencias y `openssl`.

```bash
perf/run.sh                      # VUS=10 DURATION=20s por defecto
VUS=10 DURATION=20s RESULTS_DIR=<dir> perf/run.sh
```

El script ejecuta las tres configuraciones, deja los resúmenes JSON de k6 y `results.md` en `RESULTS_DIR` (por defecto, un directorio temporal) y elimina los contenedores `sp-perf-*` y el proceso de uvicorn al terminar. `perf/summarize.py <dir>` regenera la tabla a partir de los JSON.
