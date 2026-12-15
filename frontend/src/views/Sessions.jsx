import { useState } from "react";
import { api } from "../lib/api.js";
import { loadCatalog, label } from "../lib/catalog.js";
import { fmtDate, fmtMoney, newKey } from "../lib/format.js";
import { PAYMENT_METHODS, PAYMENT_STATUS, RESERVATION_STATUS, SESSION_STATUS } from "../lib/labels.js";
import { useAsync } from "../hooks/useAsync.js";
import { useAction } from "../hooks/useAction.js";
import { useSpaceSelection } from "../hooks/useSpaceSelection.js";
import { Async, Badge, DataTable, Field, ViewHead } from "../components/ui.jsx";
import { SpaceFields, VehicleNotice } from "../components/SpaceFields.jsx";

export default function Sessions({ user }) {
  const [formVersion, setFormVersion] = useState(0);
  const [listVersion, setListVersion] = useState(0);
  const [draft, setDraft] = useState({ parking_id: "", status: "" });
  const [applied, setApplied] = useState(draft);
  const state = useAsync(async () => {
    const [catalog, reservations] = await Promise.all([loadCatalog(user), api("/reservations")]);
    return { catalog, reservations };
  }, [user.id]);

  // Entry changes the spaces, reservations and the list; exits and payments only the list and catalog.
  const refresh = () => {
    state.reload();
    setListVersion((v) => v + 1);
  };
  const entryDone = () => {
    setFormVersion((v) => v + 1);
    refresh();
  };

  return (
    <>
      <ViewHead title="Sesiones" description="Entradas, salidas y cobros de estancias." />
      <Async state={state}>
        {({ catalog, reservations }) => (
          <>
            <EntryForm key={formVersion} catalog={catalog} reservations={reservations} onDone={entryDone} />
            <section className="panel">
              <h2>Sesiones registradas</h2>
              <form
                className="form-grid"
                aria-label="Filtros de sesiones"
                onSubmit={(event) => {
                  event.preventDefault();
                  setApplied(draft);
                }}
              >
                <Field label="Parqueadero">
                  <select value={draft.parking_id} onChange={(e) => setDraft({ ...draft, parking_id: e.target.value })}>
                    <option value="">Todos</option>
                    {catalog.parkings.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                  </select>
                </Field>
                <Field label="Estado">
                  <select value={draft.status} onChange={(e) => setDraft({ ...draft, status: e.target.value })}>
                    <option value="">Todas</option>
                    <option value="active">Activas</option>
                    <option value="completed">Completadas</option>
                  </select>
                </Field>
                <div className="actions">
                  <button type="submit" className="secondary">Aplicar filtros</button>
                </div>
              </form>
              <SessionList key={`${JSON.stringify(applied)}-${listVersion}`} filters={applied} catalog={catalog} onChanged={refresh} />
            </section>
          </>
        )}
      </Async>
    </>
  );
}

function EntryForm({ catalog, reservations, onDone }) {
  const selection = useSpaceSelection(catalog);
  const [reservationId, setReservationId] = useState("");
  const [idempotencyKey] = useState(newKey);
  const { pending, run } = useAction();
  const { parkingId } = selection.values;

  const reservationOptions = reservations
    .filter((r) => r.parking_id === parkingId && ["pending", "confirmed"].includes(r.status))
    .map((r) => ({
      value: r.id,
      label: `${label(catalog.spaceCode, r.space_id)}, ${fmtDate(r.starts_at)} a ${fmtDate(r.ends_at)} (${RESERVATION_STATUS[r.status]})`,
    }));
  // A reservation fixes space, vehicle and tariff; the backend checks it against the entry.
  const reservation = reservationOptions.some((o) => o.value === reservationId)
    ? reservations.find((r) => r.id === reservationId)
    : null;
  const values = reservation
    ? { ...selection.values, spaceId: reservation.space_id, vehicleId: reservation.vehicle_id, tariffId: reservation.tariff_id }
    : selection.values;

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

  const locked = { space: !!reservation, vehicle: !!reservation, tariff: !!reservation };
  return (
    <form className="panel" aria-labelledby="entry-form-title" onSubmit={submit}>
      <h2 id="entry-form-title">Registrar entrada</h2>
      <VehicleNotice catalog={catalog} />
      <div className="form-grid">
        <SpaceFields selection={selection} values={values} locked={locked} />
        <Field label="Reserva (opcional)" hint="Solo tus reservas pendientes o confirmadas del parqueadero elegido.">
          <select value={reservation ? reservation.id : ""} onChange={(e) => setReservationId(e.target.value)}>
            <option value="">Sin reserva</option>
            {reservationOptions.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
          </select>
        </Field>
        <div className="actions">
          <button type="submit" disabled={pending || catalog.vehicles.length === 0}>Registrar entrada</button>
        </div>
      </div>
    </form>
  );
}

function SessionList({ filters, catalog, onChanged }) {
  const list = useAsync(() => api("/sessions", { query: filters }), []);
  const [paymentsFor, setPaymentsFor] = useState(null);

  return (
    <Async state={list}>
      {(sessions) => {
        const selected = sessions.find((s) => s.id === paymentsFor);
        return (
          <>
            <DataTable
              rows={sessions}
              columns={[
                { key: "parking_id", label: "Parqueadero", render: (s) => label(catalog.parkingName, s.parking_id) },
                { key: "space_id", label: "Espacio", render: (s) => label(catalog.spaceCode, s.space_id) },
                { key: "vehicle_id", label: "Vehículo", render: (s) => label(catalog.vehiclePlate, s.vehicle_id) },
                { key: "entry_at", label: "Entrada", render: (s) => fmtDate(s.entry_at) },
                { key: "exit_at", label: "Salida", render: (s) => fmtDate(s.exit_at) },
                { key: "total_amount", label: "Total", numeric: true, render: (s) => fmtMoney(s.total_amount, s.tariff_snapshot?.currency) },
                { key: "status", label: "Estado", render: (s) => <Badge status={s.status} labels={SESSION_STATUS} /> },
                { key: "payment_status", label: "Pago", render: (s) => <Badge status={s.payment_status} labels={PAYMENT_STATUS} /> },
                {
                  key: "actions",
                  label: "Acciones",
                  render: (s) => (
                    <SessionActions session={s} onExited={onChanged} onPayments={() => setPaymentsFor(s.id)} />
                  ),
                },
              ]}
              empty="No hay sesiones para estos filtros."
            />
            {selected ? (
              <PaymentsPanel key={selected.id} session={selected} onPaid={() => {
                setPaymentsFor(null);
                onChanged();
              }}
              />
            ) : null}
          </>
        );
      }}
    </Async>
  );
}

function SessionActions({ session, onExited, onPayments }) {
  const { pending, run } = useAction();
  return (
    <div className="actions">
      {session.status === "active" ? (
        <button
          type="button"
          className="small"
          disabled={pending}
          onClick={() => run(() => api(`/sessions/${session.id}/exit`, { method: "POST" }), "Salida registrada", onExited)}
        >
          Registrar salida
        </button>
      ) : null}
      <button type="button" className="small secondary" onClick={onPayments}>Pagos</button>
    </div>
  );
}

function PaymentsPanel({ session, onPaid }) {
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
    <section className="panel" aria-labelledby="payments-title">
      <h2 id="payments-title">Pagos de la sesión</h2>
      <Async state={payments}>
        {(list) => (
          <DataTable
            rows={list}
            columns={[
              { key: "created_at", label: "Fecha", render: (p) => fmtDate(p.created_at) },
              { key: "method", label: "Método", render: (p) => PAYMENT_METHODS.find((m) => m.value === p.method)?.label ?? p.method },
              { key: "amount", label: "Monto", numeric: true, render: (p) => fmtMoney(p.amount) },
              { key: "status", label: "Estado", render: (p) => <Badge status={p.status} labels={PAYMENT_STATUS} /> },
            ]}
            empty="Aún no hay pagos registrados."
          />
        )}
      </Async>
      {canPay ? (
        <form className="form-grid" onSubmit={submit}>
          <Field label="Método">
            <select name="method" value={method} onChange={(e) => setMethod(e.target.value)}>
              {PAYMENT_METHODS.map((m) => <option key={m.value} value={m.value}>{m.label}</option>)}
            </select>
          </Field>
          <div className="actions">
            <button type="submit" disabled={pending}>Registrar pago</button>
          </div>
        </form>
      ) : (
        <p className="hint">
          {session.status === "active"
            ? "La sesión sigue activa: registra la salida antes de cobrar."
            : "Esta sesión ya está pagada."}
        </p>
      )}
    </section>
  );
}
