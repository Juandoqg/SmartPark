import { useState } from "react";
import { Button, Group, Modal, Stack, TextInput } from "@mantine/core";
import { useDisclosure } from "@mantine/hooks";
import { IconPlus } from "@tabler/icons-react";
import { api } from "../lib/api.js";
import { loadCatalog, label } from "../lib/catalog.js";
import { fmtDate, localDateTime, newKey, toIso } from "../lib/format.js";
import { RESERVATION_COLORS, RESERVATION_STATUS } from "../lib/labels.js";
import { useAsync } from "../hooks/useAsync.js";
import { useAction } from "../hooks/useAction.js";
import { useSpaceSelection } from "../hooks/useSpaceSelection.js";
import { Async, DataTable, PageHeader, Panel, StatusBadge } from "../components/ui.jsx";
import { SpaceFields, VehicleNotice } from "../components/SpaceFields.jsx";

export default function Reservations({ user }) {
  const state = useAsync(async () => {
    const [catalog, list] = await Promise.all([loadCatalog(user), api("/reservations")]);
    return { catalog, list };
  }, [user.id]);
  const [opened, { open, close }] = useDisclosure(false);

  return (
    <Stack gap="lg">
      <PageHeader
        title="Reservas"
        description="Reserva un espacio y confirma tu llegada."
        actions={<Button leftSection={<IconPlus size={16} />} onClick={open}>Nueva reserva</Button>}
      />
      <Async state={state}>
        {({ catalog, list }) => (
          <Panel title="Mis reservas">
            <DataTable
              rows={list}
              columns={[
                { key: "parking_id", label: "Parqueadero", render: (r) => label(catalog.parkingName, r.parking_id) },
                { key: "space_id", label: "Espacio", render: (r) => label(catalog.spaceCode, r.space_id) },
                { key: "vehicle_id", label: "Vehículo", render: (r) => label(catalog.vehiclePlate, r.vehicle_id) },
                { key: "starts_at", label: "Inicio", render: (r) => fmtDate(r.starts_at) },
                { key: "ends_at", label: "Fin", render: (r) => fmtDate(r.ends_at) },
                { key: "status", label: "Estado", render: (r) => <StatusBadge value={r.status} labels={RESERVATION_STATUS} colors={RESERVATION_COLORS} /> },
                { key: "actions", label: "Acciones", render: (r) => <ReservationActions reservation={r} onChanged={state.reload} /> },
              ]}
              empty="No tienes reservas."
            />
          </Panel>
        )}
      </Async>
      <Modal opened={opened} onClose={close} title="Nueva reserva" size="lg">
        <Async state={state}>
          {({ catalog }) => (
            <ReservationForm catalog={catalog} onCreated={() => { close(); state.reload(); }} />
          )}
        </Async>
      </Modal>
    </Stack>
  );
}

function ReservationForm({ catalog, onCreated }) {
  const selection = useSpaceSelection(catalog);
  const [starts, setStarts] = useState(() => localDateTime(60));
  const [ends, setEnds] = useState(() => localDateTime(180));
  const [idempotencyKey] = useState(newKey);
  const { pending, run } = useAction();

  function submit(event) {
    event.preventDefault();
    const { values } = selection;
    run(
      () => api("/reservations", {
        method: "POST",
        body: {
          space_id: values.spaceId,
          vehicle_id: values.vehicleId,
          tariff_id: values.tariffId,
          starts_at: toIso(starts),
          ends_at: toIso(ends),
          idempotency_key: idempotencyKey,
        },
      }),
      "Reserva creada",
      onCreated,
    );
  }

  return (
    <form onSubmit={submit}>
      <Stack gap="md">
        <VehicleNotice catalog={catalog} />
        <SpaceFields selection={selection} />
        <Group grow>
          <TextInput type="datetime-local" label="Inicio" required value={starts} onChange={(e) => setStarts(e.currentTarget.value)} />
          <TextInput type="datetime-local" label="Fin" required value={ends} onChange={(e) => setEnds(e.currentTarget.value)} />
        </Group>
        <Group justify="flex-end">
          <Button type="submit" loading={pending} disabled={catalog.vehicles.length === 0}>Reservar</Button>
        </Group>
      </Stack>
    </form>
  );
}

function ReservationActions({ reservation, onChanged }) {
  const { pending, run } = useAction();
  const canConfirm = reservation.status === "pending";
  const canCancel = ["pending", "confirmed"].includes(reservation.status);
  if (!canConfirm && !canCancel) return <span>—</span>;

  return (
    <Group gap="xs" wrap="nowrap">
      {canConfirm ? (
        <Button
          size="compact-sm"
          variant="light"
          loading={pending}
          onClick={() => run(() => api(`/reservations/${reservation.id}/confirm`, { method: "POST" }), "Reserva confirmada", onChanged)}
        >
          Confirmar
        </Button>
      ) : null}
      {canCancel ? (
        <Button
          size="compact-sm"
          variant="light"
          color="red"
          loading={pending}
          onClick={() => run(() => api(`/reservations/${reservation.id}/cancel`, { method: "POST" }), "Reserva cancelada", onChanged)}
        >
          Cancelar
        </Button>
      ) : null}
    </Group>
  );
}
