import { Field } from "./ui.jsx";

function Options({ items }) {
  return items.map((item) => <option key={item.value} value={item.value}>{item.label}</option>);
}

// Parking, space, vehicle and tariff selects. `values` and `set` come from
// useSpaceSelection; `locked` lists the fields disabled by the caller
// (for example when a reservation already fixes them).
export function SpaceFields({ selection, values = selection.values, locked = {} }) {
  const { options, set } = selection;
  return (
    <>
      <Field label="Parqueadero">
        <select name="parking_id" required value={values.parkingId} onChange={(e) => set.parking(e.target.value)}>
          <Options items={options.parkings} />
        </select>
      </Field>
      <Field label="Espacio">
        <select name="space_id" required value={values.spaceId} disabled={locked.space} onChange={(e) => set.space(e.target.value)}>
          <Options items={options.spaces} />
        </select>
      </Field>
      <Field label="Vehículo">
        <select
          name="vehicle_id"
          required
          value={values.vehicleId}
          disabled={locked.vehicle || options.vehicles.length === 0}
          onChange={(e) => set.vehicle(e.target.value)}
        >
          <Options items={options.vehicles} />
        </select>
      </Field>
      <Field label="Tarifa">
        <select name="tariff_id" required value={values.tariffId} disabled={locked.tariff} onChange={(e) => set.tariff(e.target.value)}>
          <Options items={options.tariffs} />
        </select>
      </Field>
    </>
  );
}

export function VehicleNotice({ catalog }) {
  if (catalog.vehicleError) {
    return <p className="alert" role="alert">{`No se pueden cargar tus vehículos: ${catalog.vehicleError}`}</p>;
  }
  if (catalog.vehicles.length === 0) {
    return <p className="hint">No tienes vehículos registrados. Regístralo en Mis vehículos.</p>;
  }
  return null;
}
