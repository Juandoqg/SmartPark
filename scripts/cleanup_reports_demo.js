// Elimina solo los documentos demo creados por seed_reports_demo.js.
// Uso:
//   Get-Content -Raw .\scripts\cleanup_reports_demo.js |
//     docker compose exec -T mongodb mongosh --quiet "mongodb://localhost:27017/smartpark"

const collections = ["parking_sessions", "reservations", "parking_spaces", "parkings"];
for (const name of collections) {
  const result = db[name].deleteMany({ demo: true });
  print(name + ": " + result.deletedCount + " eliminados");
}
