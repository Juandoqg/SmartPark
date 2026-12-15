import { useState } from "react";
import { Button, Group, Modal, Stack, Text, Textarea, TextInput } from "@mantine/core";
import { useDisclosure } from "@mantine/hooks";
import { IconPlus } from "@tabler/icons-react";
import { api } from "../lib/api.js";
import { loadCatalog, label } from "../lib/catalog.js";
import { fmtDate, localDateTime, newKey, toIso } from "../lib/format.js";
import { RESERVATION_COLORS, RESERVATION_STATUS, reservationStatus } from "../lib/labels.js";
import { useAsync } from "../hooks/useAsync.js";
import { useAction } from "../hooks/useAction.js";
import { useSpaceSelection } from "../hooks/useSpaceSelection.js";
import { Async, DataTable, PageHeader, Panel, ShortId, StatusBadge } from "../components/ui.jsx";
import { SpaceFields, VehicleNotice } from "../components/SpaceFields.jsx";

const REASON_MIN = 3;
const REASON_MAX = 200;

export default function Reservations({ user }) {
  const state = useAsync(async () => {
    const [catalog, list] = await Promise.all([loadCatalog(user), api("/reservations")]);
    return { catalog, list };
  }, [user.id]);
  const [opened, { open, close }] = useDisclosure(false);
  const [cancelling, setCancelling] = useState(null);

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
                {
                  key: "status",
                  label: "Estado",
                  render: (r) => (
                    <StatusBadge value={reservationStatus(r.status)} labels={RESERVATION_STATUS} colors={RESERVATION_COLORS} />
                  ),
                },
                { key: "detail", label: "Detalle", render: (r) => <ReservationOutcome reservation={r} userId={user.id} /> },
                {
                  key: "actions",
                  label: "Acciones",
                  render: (r) => (
                    <ReservationActions
                      reservation={r}
                      onChanged={state.reload}
                      onCancel={() => setCancelling(r)}
                    />
                  ),
                },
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
      {cancelling ? (
        <CancelReservationModal
          reservation={cancelling}
          onClose={() => setCancelling(null)}
          onCancelled={state.reload}
        />
      ) : null}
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

// Who and why for cancelled reservations, the resolution date for used and unused ones.
function ReservationOutcome({ reservation, userId }) {
  const status = reservationStatus(reservation.status);
  if (status === "cancelled") {
    const who = reservation.cancelled_by === userId ? "Tú" : "Gestor/Administrador";
    return (
      <Text size="sm">
        {`Cancelada por: ${who} el ${fmtDate(reservation.cancelled_at)} · Motivo: ${reservation.cancellation_reason ?? "—"}`}
      </Text>
    );
  }
  if (status === "completed") {
    return (
      <Group gap={6} wrap="nowrap">
        <Text size="sm">{`Usada el ${fmtDate(reservation.resolved_at)}`}</Text>
        <ShortId id={reservation.session_id} />
      </Group>
    );
  }
  if (status === "no_show") {
    return <Text size="sm" c="dimmed">{`Sin entrada registrada (${fmtDate(reservation.resolved_at)})`}</Text>;
  }
  return "—";
}

function ReservationActions({ reservation, onChanged, onCancel }) {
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
        <Button size="compact-sm" variant="light" color="red" onClick={onCancel}>
          Cancelar
        </Button>
      ) : null}
    </Group>
  );
}

// Cancelling requires a reason (3..200 characters); the backend records who cancelled.
function CancelReservationModal({ reservation, onClose, onCancelled }) {
  const [reason, setReason] = useState("");
  const { pending, run } = useAction();
  const trimmed = reason.trim();
  const valid = trimmed.length >= REASON_MIN && trimmed.length <= REASON_MAX;

  function submit(event) {
    event.preventDefault();
    if (!valid) return;
    run(
      () => api(`/reservations/${reservation.id}/cancel`, { method: "POST", body: { reason: trimmed } }),
      "Reserva cancelada",
      () => {
        onClose();
        onCancelled();
      },
    );
  }

  return (
    <Modal opened onClose={onClose} title="Cancelar reserva">
      <form onSubmit={submit}>
        <Stack gap="md">
          <Textarea
            label="Motivo de la cancelación"
            required
            autosize
            minRows={3}
            maxLength={REASON_MAX}
            value={reason}
            onChange={(e) => setReason(e.currentTarget.value)}
            description={`${trimmed.length}/${REASON_MAX} caracteres (mínimo ${REASON_MIN})`}
            error={reason.length > 0 && !valid ? `Escribe entre ${REASON_MIN} y ${REASON_MAX} caracteres` : undefined}
          />
          <Group justify="flex-end">
            <Button variant="default" onClick={onClose}>Volver</Button>
            <Button type="submit" color="red" loading={pending} disabled={!valid}>Cancelar reserva</Button>
          </Group>
        </Stack>
      </form>
    </Modal>
  );
}
