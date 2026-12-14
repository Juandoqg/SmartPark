import { api } from "./api.js";

export const SPACE_STATUS = {
  available: "Disponible",
  occupied: "Ocupado",
  reserved: "Reservado",
  out_of_service: "Fuera de servicio",
};

export const VEHICLE_TYPES = [
  { value: "carro", label: "Carro" },
  { value: "moto", label: "Moto" },
  { value: "bicicleta", label: "Bicicleta" },
];

// Loads the parkings, spaces and tariffs used to show readable names next to
// ids and to fill form selects. Vehicles are admin-only in the API, so their
// failure is reported as a message instead of breaking the view.
export async function loadCatalog(user) {
  const parkings = await api("/parkings");
  const vehiclesPromise = api(`/vehicles/user/${user.id}`).then(
    (vehicles) => ({ vehicles, vehicleError: null }),
    (error) => ({ vehicles: [], vehicleError: error.message }),
  );
  const [spaceLists, tariffLists, { vehicles, vehicleError }] = await Promise.all([
    Promise.all(parkings.map((parking) => api(`/parkings/${parking.id}/spaces`))),
    Promise.all(parkings.map((parking) => api(`/parkings/${parking.id}/tariffs`, { query: { active: true } }))),
    vehiclesPromise,
  ]);

  const spaces = spaceLists.flat();
  const tariffs = tariffLists.flat();
  return {
    parkings,
    spaces,
    tariffs,
    vehicles,
    vehicleError,
    parkingName: byId(parkings, (p) => p.name),
    spaceCode: byId(spaces, (s) => s.space_code),
    vehiclePlate: byId(vehicles, (v) => v.plate ?? v.vehicle_type),
  };
}

function byId(items, pick) {
  return new Map(items.map((item) => [item.id, pick(item)]));
}

export function label(map, id) {
  return map.get(id) ?? (id ? String(id).slice(-6) : "—");
}
