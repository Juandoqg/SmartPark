import { useState } from "react";
import { Button, Modal, Select, Stack, TextInput, Group } from "@mantine/core";
import { useDisclosure } from "@mantine/hooks";
import { IconPlus } from "@tabler/icons-react";
import { api } from "../lib/api.js";
import { VEHICLE_TYPES } from "../lib/labels.js";
import { useAsync } from "../hooks/useAsync.js";
import { useAction } from "../hooks/useAction.js";
import { Async, DataTable, PageHeader, Panel } from "../components/ui.jsx";

export default function Vehicles({ user }) {
  const list = useAsync(() => api(`/vehicles/user/${user.id}`), [user.id]);
  const [opened, { open, close }] = useDisclosure(false);

  return (
    <Stack gap="lg">
      <PageHeader
        title="Mis vehículos"
        description="Vehículos asociados a tu cuenta."
        actions={<Button leftSection={<IconPlus size={16} />} onClick={open}>Nuevo vehículo</Button>}
      />
      <Panel>
        <Async state={list}>
          {(vehicles) => (
            <DataTable
              rows={vehicles}
              columns={[
                { key: "plate", label: "Placa", render: (v) => v.plate ?? "Sin placa" },
                { key: "vehicle_type", label: "Tipo", render: (v) => VEHICLE_TYPES.find((t) => t.value === v.vehicle_type)?.label ?? v.vehicle_type },
              ]}
              empty="Aún no tienes vehículos registrados."
            />
          )}
        </Async>
      </Panel>
      <Modal opened={opened} onClose={close} title="Registrar vehículo">
        <VehicleForm userId={user.id} onCreated={() => { close(); list.reload(); }} />
      </Modal>
    </Stack>
  );
}

function VehicleForm({ userId, onCreated }) {
  const [plate, setPlate] = useState("");
  const [type, setType] = useState(VEHICLE_TYPES[0].value);
  const { pending, run } = useAction();

  function submit(event) {
    event.preventDefault();
    run(
      () => api("/vehicles", {
        method: "POST",
        body: { plate: plate.trim() || null, vehicle_type: type, user_id: userId },
      }),
      "Vehículo registrado",
      onCreated,
    );
  }

  return (
    <form onSubmit={submit}>
      <Stack gap="md">
        <TextInput
          label="Placa"
          description="Carros y motos requieren placa: 5 a 10 letras, números o guiones."
          maxLength={10}
          autoComplete="off"
          value={plate}
          onChange={(event) => setPlate(event.currentTarget.value)}
        />
        <Select
          label="Tipo"
          data={VEHICLE_TYPES}
          value={type}
          onChange={(value) => setType(value ?? VEHICLE_TYPES[0].value)}
          allowDeselect={false}
        />
        <Group justify="flex-end">
          <Button type="submit" loading={pending}>Registrar vehículo</Button>
        </Group>
      </Stack>
    </form>
  );
}
