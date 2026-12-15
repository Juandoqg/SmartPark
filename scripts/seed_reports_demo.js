// Datos de demostracion para los reportes de SmartPark (MongoDB).
// Uso con Docker Compose:
//   docker compose exec -T mongodb mongosh --quiet \
//     "mongodb://localhost:27017/smartpark" < scripts/seed_reports_demo.js
//
// El script es idempotente: borra y vuelve a insertar solo los documentos demo.

const demoParkingIds = [
  ObjectId("64b000000000000000000001"),
  ObjectId("64b000000000000000000002"),
];
const demoSpaceIds = [
  ObjectId("64b000000000000000000101"),
  ObjectId("64b000000000000000000102"),
  ObjectId("64b000000000000000000103"),
  ObjectId("64b000000000000000000104"),
  ObjectId("64b000000000000000000201"),
  ObjectId("64b000000000000000000202"),
];
const demoSessionIds = [
  ObjectId("64b000000000000000000301"),
  ObjectId("64b000000000000000000302"),
  ObjectId("64b000000000000000000303"),
  ObjectId("64b000000000000000000304"),
  ObjectId("64b000000000000000000305"),
  ObjectId("64b000000000000000000306"),
];
const demoReservationIds = [
  ObjectId("64b000000000000000000401"),
  ObjectId("64b000000000000000000402"),
  ObjectId("64b000000000000000000403"),
  ObjectId("64b000000000000000000404"),
  ObjectId("64b000000000000000000405"),
];

const now = new Date();
const hours = (value) => value * 60 * 60 * 1000;
const dayAt = (dayOffset, hour, minute) => {
  const date = new Date(now);
  date.setUTCDate(date.getUTCDate() + dayOffset);
  date.setUTCHours(hour, minute, 0, 0);
  return date;
};
const after = (date, milliseconds) => new Date(date.getTime() + milliseconds);

db.parking_sessions.deleteMany({ _id: { $in: demoSessionIds } });
db.reservations.deleteMany({ _id: { $in: demoReservationIds } });
db.parking_spaces.deleteMany({ _id: { $in: demoSpaceIds } });
db.parkings.deleteMany({ _id: { $in: demoParkingIds } });

db.parkings.insertMany([
  {
    _id: demoParkingIds[0],
    demo: true,
    name: "Sede Central",
    address: "Calle 10 # 20-30",
    city: "Cali",
    zones: [{ zone_id: "z-central", name: "Principal", level: 1 }],
    created_at: now,
    updated_at: now,
  },
  {
    _id: demoParkingIds[1],
    demo: true,
    name: "Sede Norte",
    address: "Carrera 7 # 100-20",
    city: "Bogota",
    zones: [{ zone_id: "z-norte", name: "Principal", level: 1 }],
    created_at: now,
    updated_at: now,
  },
]);

db.parking_spaces.insertMany([
  {
    _id: demoSpaceIds[0],
    demo: true,
    parking_id: demoParkingIds[0],
    zone_id: "z-central",
    zone_name: "Principal",
    space_code: "A-01",
    allowed_vehicle_types: ["carro"],
    status: "occupied",
    created_at: now,
    updated_at: now,
  },
  {
    _id: demoSpaceIds[1],
    demo: true,
    parking_id: demoParkingIds[0],
    zone_id: "z-central",
    zone_name: "Principal",
    space_code: "A-02",
    allowed_vehicle_types: ["carro"],
    status: "occupied",
    created_at: now,
    updated_at: now,
  },
  {
    _id: demoSpaceIds[2],
    demo: true,
    parking_id: demoParkingIds[0],
    zone_id: "z-central",
    zone_name: "Principal",
    space_code: "A-03",
    allowed_vehicle_types: ["moto"],
    status: "occupied",
    active_session_id: demoSessionIds[3],
    created_at: now,
    updated_at: now,
  },
  {
    _id: demoSpaceIds[3],
    demo: true,
    parking_id: demoParkingIds[0],
    zone_id: "z-central",
    zone_name: "Principal",
    space_code: "A-04",
    allowed_vehicle_types: ["carro", "moto"],
    status: "available",
    created_at: now,
    updated_at: now,
  },
  {
    _id: demoSpaceIds[4],
    demo: true,
    parking_id: demoParkingIds[1],
    zone_id: "z-norte",
    zone_name: "Principal",
    space_code: "B-01",
    allowed_vehicle_types: ["carro"],
    status: "occupied",
    active_session_id: demoSessionIds[4],
    created_at: now,
    updated_at: now,
  },
  {
    _id: demoSpaceIds[5],
    demo: true,
    parking_id: demoParkingIds[1],
    zone_id: "z-norte",
    zone_name: "Principal",
    space_code: "B-02",
    allowed_vehicle_types: ["carro", "moto"],
    status: "available",
    created_at: now,
    updated_at: now,
  },
]);

const tariffSnapshot = {
  name: "Tarifa demo",
  vehicle_type: "carro",
  currency: "COP",
  hourly_rate: NumberDecimal("6000.00"),
  reservation_rate: NumberDecimal("0.00"),
  billing_increment_minutes: 60,
};
const sessionVehicleIds = [
  ObjectId("64b000000000000000000501"),
  ObjectId("64b000000000000000000502"),
  ObjectId("64b000000000000000000503"),
  ObjectId("64b000000000000000000504"),
  ObjectId("64b000000000000000000505"),
  ObjectId("64b000000000000000000506"),
];

const sessionBase = (id, parkingId, spaceId, vehicleId, entryAt, extra) => ({
  _id: id,
  demo: true,
  parking_id: parkingId,
  space_id: spaceId,
  user_id: ObjectId("64b0000000000000000000aa"),
  created_by: ObjectId("64b0000000000000000000bb"),
  vehicle_id: vehicleId,
  tariff_id: ObjectId("64b0000000000000000000cc"),
  tariff_snapshot: tariffSnapshot,
  entry_at: entryAt,
  payment_status: "pending",
  idempotency_key: `demo-session-${id.toString().slice(-3)}`,
  created_at: entryAt,
  updated_at: entryAt,
  ...extra,
});

db.parking_sessions.insertMany([
  sessionBase(demoSessionIds[0], demoParkingIds[0], demoSpaceIds[0], sessionVehicleIds[0], dayAt(-2, 8, 0), {
    exit_at: dayAt(-2, 9, 0),
    duration_minutes: 60,
    total_amount: NumberDecimal("6000.00"),
    status: "completed",
  }),
  sessionBase(demoSessionIds[1], demoParkingIds[0], demoSpaceIds[1], sessionVehicleIds[1], dayAt(-2, 8, 30), {
    exit_at: dayAt(-2, 10, 0),
    duration_minutes: 90,
    total_amount: NumberDecimal("9000.00"),
    status: "completed",
  }),
  sessionBase(demoSessionIds[2], demoParkingIds[1], demoSpaceIds[5], sessionVehicleIds[2], dayAt(-2, 9, 0), {
    exit_at: dayAt(-2, 9, 30),
    duration_minutes: 30,
    total_amount: NumberDecimal("4000.00"),
    status: "completed",
  }),
  sessionBase(demoSessionIds[3], demoParkingIds[0], demoSpaceIds[2], sessionVehicleIds[3], dayAt(-2, 10, 0), {
    status: "active",
  }),
  sessionBase(demoSessionIds[4], demoParkingIds[1], demoSpaceIds[4], sessionVehicleIds[4], dayAt(-1, 8, 0), {
    status: "active",
  }),
  sessionBase(demoSessionIds[5], demoParkingIds[1], demoSpaceIds[5], sessionVehicleIds[5], dayAt(-1, 12, 0), {
    exit_at: dayAt(-1, 13, 0),
    duration_minutes: 60,
    total_amount: NumberDecimal("5000.00"),
    status: "completed",
  }),
]);

const reservationBase = (id, parkingId, spaceId, startsAt, endsAt, status, key) => ({
  _id: id,
  demo: true,
  parking_id: parkingId,
  space_id: spaceId,
  user_id: ObjectId("64b0000000000000000000dd"),
  vehicle_id: ObjectId("64b0000000000000000000ee"),
  tariff_id: ObjectId("64b0000000000000000000cc"),
  tariff_snapshot: tariffSnapshot,
  estimated_total: NumberDecimal("6000.00"),
  starts_at: startsAt,
  ends_at: endsAt,
  status,
  idempotency_key: key,
  created_at: now,
  updated_at: now,
});

db.reservations.insertMany([
  reservationBase(
    demoReservationIds[0], demoParkingIds[0], demoSpaceIds[3],
    after(now, hours(24)), after(now, hours(26)), "confirmed", "demo-reservation-1",
  ),
  reservationBase(
    demoReservationIds[1], demoParkingIds[0], demoSpaceIds[2],
    after(now, hours(48)), after(now, hours(50)), "cancelled", "demo-reservation-2",
  ),
  reservationBase(
    demoReservationIds[2], demoParkingIds[1], demoSpaceIds[5],
    after(now, hours(72)), after(now, hours(74)), "confirmed", "demo-reservation-3",
  ),
  reservationBase(
    demoReservationIds[3], demoParkingIds[1], demoSpaceIds[5],
    after(now, hours(96)), after(now, hours(98)), "cancelled", "demo-reservation-4",
  ),
  // Confirmada con ends_at en el pasado: el reporte debe clasificarla como vencida.
  reservationBase(
    demoReservationIds[4], demoParkingIds[1], demoSpaceIds[4],
    after(now, -hours(3)), after(now, -hours(1)), "confirmed", "demo-reservation-5",
  ),
]);

print("Datos demo cargados:");
printjson({
  parkings: db.parkings.countDocuments({ _id: { $in: demoParkingIds } }),
  parking_spaces: db.parking_spaces.countDocuments({ _id: { $in: demoSpaceIds } }),
  parking_sessions: db.parking_sessions.countDocuments({ _id: { $in: demoSessionIds } }),
  reservations: db.reservations.countDocuments({ _id: { $in: demoReservationIds } }),
});
