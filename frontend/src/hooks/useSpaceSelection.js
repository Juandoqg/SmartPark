import { useState } from "react";
import { fmtMoney } from "../lib/format.js";
import { pick } from "../lib/catalog.js";
import { SPACE_STATUS } from "../lib/labels.js";

// Parking / space / tariff / vehicle selection shared by the reservation and
// entry forms. Space and tariff follow the chosen parking; an invalid choice
// falls back to the first option, so no effect is needed to keep them in sync.
export function useSpaceSelection(catalog) {
  const [parking, setParking] = useState("");
  const [space, setSpace] = useState("");
  const [tariff, setTariff] = useState("");
  const [vehicle, setVehicle] = useState("");

  const parkingOptions = catalog.parkings.map((p) => ({ value: p.id, label: p.name }));
  const parkingId = pick(parking, parkingOptions);
  const spaceOptions = catalog.spaces
    .filter((s) => s.parking_id === parkingId && s.status !== "out_of_service")
    .map((s) => ({ value: s.id, label: `${s.space_code} (${SPACE_STATUS[s.status]})` }));
  const tariffOptions = catalog.tariffs
    .filter((t) => t.parking_id === parkingId)
    .map((t) => ({ value: t.id, label: `${t.name}: ${fmtMoney(t.hourly_rate, t.currency)} por hora` }));
  const vehicleOptions = catalog.vehicles.map((v) => ({ value: v.id, label: `${v.plate ?? "Sin placa"} (${v.vehicle_type})` }));

  return {
    options: { parkings: parkingOptions, spaces: spaceOptions, tariffs: tariffOptions, vehicles: vehicleOptions },
    values: {
      parkingId,
      spaceId: pick(space, spaceOptions),
      tariffId: pick(tariff, tariffOptions),
      vehicleId: pick(vehicle, vehicleOptions),
    },
    set: { parking: setParking, space: setSpace, tariff: setTariff, vehicle: setVehicle },
  };
}
