import { api } from "./api.js";

// Loads parkings, spaces, tariffs and the user's vehicles: used to show readable
// names next to ids and to fill form selects. Vehicles are admin-only in the
// API for other users, so their failure is reported as a message instead of
// breaking the view.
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

// Returns `current` when it is one of the options, otherwise the first option.
export function pick(current, options) {
  return options.some((option) => option.value === current) ? current : options[0]?.value ?? "";
}
