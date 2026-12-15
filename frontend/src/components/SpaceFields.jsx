import { Alert, Select, Text } from "@mantine/core";

// Parking, space, vehicle and tariff selects. `values` and `set` come from
// useSpaceSelection; `locked` disables the fields a reservation already fixes.
export function SpaceFields({ selection, values = selection.values, locked = {} }) {
  const { options, set } = selection;
  return (
    <>
      <Select
        label="Parqueadero"
        data={options.parkings}
        value={values.parkingId}
        onChange={(value) => set.parking(value ?? "")}
        allowDeselect={false}
        required
      />
      <Select
        label="Espacio"
        data={options.spaces}
        value={values.spaceId}
        onChange={(value) => set.space(value ?? "")}
        disabled={locked.space}
        allowDeselect={false}
        required
      />
      <Select
        label="Vehículo"
        data={options.vehicles}
        value={values.vehicleId}
        onChange={(value) => set.vehicle(value ?? "")}
        disabled={locked.vehicle || options.vehicles.length === 0}
        allowDeselect={false}
        required
      />
      <Select
        label="Tarifa"
        data={options.tariffs}
        value={values.tariffId}
        onChange={(value) => set.tariff(value ?? "")}
        disabled={locked.tariff}
        allowDeselect={false}
        required
      />
    </>
  );
}

export function VehicleNotice({ catalog }) {
  if (catalog.vehicleError) {
    return <Alert color="red" variant="light">{`No se pueden cargar tus vehículos: ${catalog.vehicleError}`}</Alert>;
  }
  if (catalog.vehicles.length === 0) {
    return <Text size="sm" c="dimmed">No tienes vehículos registrados. Regístralo en Mis vehículos.</Text>;
  }
  return null;
}
