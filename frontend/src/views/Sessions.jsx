import { useState } from "react";
import { Button, Group, Modal, Select, Stack, Text } from "@mantine/core";
import { useDisclosure } from "@mantine/hooks";
import { IconPlus } from "@tabler/icons-react";
import { api } from "../lib/api.js";
import { loadCatalog, label } from "../lib/catalog.js";
import { fmtDate, fmtMoney, newKey } from "../lib/format.js";
import {
  PAYMENT_COLORS, PAYMENT_METHODS, PAYMENT_STATUS, RESERVATION_STATUS, SESSION_COLORS, SESSION_STATUS, reservationStatus,
} from "../lib/labels.js";
import { useAsync } from "../hooks/useAsync.js";
import { useAction } from "../hooks/useAction.js";
import { useSpaceSelection } from "../hooks/useSpaceSelection.js";
import { Async, DataTable, PageHeader, Panel, StatusBadge } from "../components/ui.jsx";
import { SpaceFields, VehicleNotice } from "../components/SpaceFields.jsx";

const STATUS_FILTER = [
  { value: "", label: "Todas" },
  { value: "active", label: "Activas" },
  { value: "completed", label: "Completadas" },
];

export default function Sessions({ user }) {
  const state = useAsync(async () => {
    const [catalog, reservations] = await Promise.all([loadCatalog(user), api("/reservations")]);
    return { catalog, reservations };
  }, [user.id]);

  return (
    <Stack gap="lg">
      <PageHeader title="Sesiones" description="Entradas, salidas y cobros de estancias." />
      <Async state={state}>
        {({ catalog, reservations }) => (
          <SessionsBody catalog={catalog} reservations={reservations} onReload={state.reload} />
        )}
      </Async>
    </Stack>
  );
}

function SessionsBody({ catalog, reservations, onReload }) {
  const [draft, setDraft] = useState({ parking_id: "", status: "" });
  const [applied, setApplied] = useState(draft);
  const sessions = useAsync(() => api("/sessions", { query: applied }), [applied]);
  const [entryOpened, { open: openEntry, close: closeEntry }] = useDisclosure(false);
  const [paymentSession, setPaymentSession] = useState(null);

  // Entries change spaces and reservations too; exits and payments only the list.
  const refresh = () => {
    sessions.reload();
    onReload();
  };

  const parkingOptions = [{ value: "", label: "Todos los parqueaderos" }, ...catalog.parkings.map((p) => ({ value: p.id, label: p.name }))];

  return (
    <>
      <Panel
        title="Sesiones registradas"
        actions={<Button leftSection={<IconPlus size={16} />} onClick={openEntry}>Registrar entrada</Button>}
      >
        <form
          onSubmit={(event) => {
            event.preventDefault();
            setApplied(draft);
          }}
        >
          <Group align="flex-end" mb="md" wrap="wrap">
            <Select
              label="Parqueadero"
              data={parkingOptions}
              value={draft.parking_id}
              onChange={(value) => setDraft({ ...draft, parking_id: value ?? "" })}
              allowDeselect={false}
              w={240}
            />
            <Select
              label="Estado"
              data={STATUS_FILTER}
              value={draft.status}
              onChange={(value) => setDraft({ ...draft, status: value ?? "" })}
              allowDeselect={false}
              w={180}
            />
            <Button type="submit" variant="default">Aplicar filtros</Button>
          </Group>
        </form>
        <Async state={sessions}>
          {(rows) => (
            <DataTable
              rows={rows}
              columns={[
                { key: "parking_id", label: "Parqueadero", render: (s) => label(catalog.parkingName, s.parking_id) },
                { key: "space_id", label: "Espacio", render: (s) => label(catalog.spaceCode, s.space_id) },
                { key: "vehicle_id", label: "Vehículo", render: (s) => label(catalog.vehiclePlate, s.vehicle_id) },
                { key: "entry_at", label: "Entrada", render: (s) => fmtDate(s.entry_at) },
                { key: "exit_at", label: "Salida", render: (s) => fmtDate(s.exit_at) },
                { key: "total_amount", label: "Total", numeric: true, render: (s) => fmtMoney(s.total_amount, s.tariff_snapshot?.currency) },
                { key: "status", label: "Estado", render: (s) => <StatusBadge value={s.status} labels={SESSION_STATUS} colors={SESSION_COLORS} /> },
                { key: "payment_status", label: "Pago", render: (s) => <StatusBadge value={s.payment_status} labels={PAYMENT_STATUS} colors={PAYMENT_COLORS} /> },
                {
                  key: "actions",
                  label: "Acciones",
                  render: (s) => <SessionActions session={s} onExited={refresh} onPayments={() => setPaymentSession(s)} />,
                },
              ]}
              empty="No hay sesiones para estos filtros."
            />
          )}
        </Async>
      </Panel>

      <Modal opened={entryOpened} onClose={closeEntry} title="Registrar entrada" size="lg">
        <EntryForm
          catalog={catalog}
          reservations={reservations}
          onDone={() => {
            closeEntry();
            refresh();
          }}
        />
      </Modal>

      <Modal opened={paymentSession !== null} onClose={() => setPaymentSession(null)} title="Pagos de la sesión" size="lg">
        {paymentSession ? (
          <PaymentsForm
            session={paymentSession}
            onPaid={() => {
              setPaymentSession(null);
              refresh();
            }}
          />
        ) : null}
      </Modal>
    </>
  );
}

function EntryForm({ catalog, reservations, onDone }) {
  const selection = useSpaceSelection(catalog);
  const [reservationId, setReservationId] = useState("");
  const [idempotencyKey] = useState(newKey);
  const { pending, run } = useAction();
  const { parkingId } = selection.values;

  const reservationOptions = [
    { value: "", label: "Sin reserva" },
    ...reservations
      .filter((r) => r.parking_id === parkingId && ["pending", "confirmed"].includes(r.status))
      .map((r) => ({
        value: r.id,
        label: `${label(catalog.spaceCode, r.space_id)}, ${fmtDate(r.starts_at)} a ${fmtDate(r.ends_at)} (${RESERVATION_STATUS[reservationStatus(r.status)]})`,
      })),
  ];
  // A reservation fixes space, vehicle and tariff; the backend checks it against the entry.
  const reservation = reservationId
    ? reservations.find((r) => r.id === reservationId && r.parking_id === parkingId)
    : undefined;
  const values = reservation
    ? { ...selection.values, spaceId: reservation.space_id, vehicleId: reservation.vehicle_id, tariffId: reservation.tariff_id }
    : selection.values;
  const locked = { space: !!reservation, vehicle: !!reservation, tariff: !!reservation };

  function submit(event) {
    event.preventDefault();
    run(
      () => api("/sessions/entry", {
        method: "POST",
        body: {
          parking_id: parkingId,
          space_id: values.spaceId,
          vehicle_id: values.vehicleId,
          tariff_id: values.tariffId,
          idempotency_key: idempotencyKey,
          ...(reservation ? { reservation_id: reservation.id } : {}),
        },
      }),
      "Entrada registrada",
      onDone,
    );
  }

  return (
    <form onSubmit={submit}>
      <Stack gap="md">
        <VehicleNotice catalog={catalog} />
        <SpaceFields selection={selection} values={values} locked={locked} />
        <Select
          label="Reserva"
          description="Solo tus reservas pendientes o confirmadas del parqueadero elegido."
          data={reservationOptions}
          value={reservationId}
          onChange={(value) => setReservationId(value ?? "")}
          allowDeselect={false}
        />
        <Group justify="flex-end">
          <Button type="submit" loading={pending} disabled={catalog.vehicles.length === 0}>Registrar entrada</Button>
        </Group>
      </Stack>
    </form>
  );
}

function SessionActions({ session, onExited, onPayments }) {
  const { pending, run } = useAction();
  return (
    <Group gap="xs" wrap="nowrap">
      {session.status === "active" ? (
        <Button
          size="compact-sm"
          variant="light"
          loading={pending}
          onClick={() => run(() => api(`/sessions/${session.id}/exit`, { method: "POST" }), "Salida registrada", onExited)}
        >
          Registrar salida
        </Button>
      ) : null}
      <Button size="compact-sm" variant="default" onClick={onPayments}>Pagos</Button>
    </Group>
  );
}

function PaymentsForm({ session, onPaid }) {
  const payments = useAsync(() => api(`/sessions/${session.id}/payments`), [session.id]);
  const [method, setMethod] = useState(PAYMENT_METHODS[0].value);
  const [idempotencyKey] = useState(newKey);
  const { pending, run } = useAction();
  const canPay = session.status === "completed" && session.payment_status !== "paid";

  function submit(event) {
    event.preventDefault();
    run(
      () => api(`/sessions/${session.id}/payments`, {
        method: "POST",
        body: { method, idempotency_key: idempotencyKey },
      }),
      "Pago registrado",
      onPaid,
    );
  }

  return (
    <Stack gap="md">
      <Text size="sm" c="dimmed">{`Total de la estancia: ${fmtMoney(session.total_amount, session.tariff_snapshot?.currency)}`}</Text>
      <Async state={payments}>
        {(list) => (
          <DataTable
            rows={list}
            columns={[
              { key: "created_at", label: "Fecha", render: (p) => fmtDate(p.created_at) },
              { key: "method", label: "Método", render: (p) => PAYMENT_METHODS.find((m) => m.value === p.method)?.label ?? p.method },
              { key: "amount", label: "Monto", numeric: true, render: (p) => fmtMoney(p.amount, session.tariff_snapshot?.currency) },
              { key: "status", label: "Estado", render: (p) => <StatusBadge value={p.status} labels={PAYMENT_STATUS} colors={PAYMENT_COLORS} /> },
            ]}
            empty="Aún no hay pagos registrados."
          />
        )}
      </Async>
      {canPay ? (
        <form onSubmit={submit}>
          <Group align="flex-end">
            <Select
              label="Método"
              data={PAYMENT_METHODS}
              value={method}
              onChange={(value) => setMethod(value ?? PAYMENT_METHODS[0].value)}
              allowDeselect={false}
              w={220}
            />
            <Button type="submit" loading={pending}>Registrar pago</Button>
          </Group>
        </form>
      ) : (
        <Text size="sm" c="dimmed">
          {session.status === "active"
            ? "La sesión sigue activa: registra la salida antes de cobrar."
            : "Esta sesión ya está pagada."}
        </Text>
      )}
    </Stack>
  );
}
