import { useState } from "react";
import { api } from "../lib/api.js";
import { loadCatalog, label } from "../lib/catalog.js";
import { fmtDate, localDateTime, newKey, toIso } from "../lib/format.js";
import { RESERVATION_STATUS } from "../lib/labels.js";
import { useAsync } from "../hooks/useAsync.js";
import { useAction } from "../hooks/useAction.js";
import { useSpaceSelection } from "../hooks/useSpaceSelection.js";
import { Async, Badge, DataTable, Field, ViewHead } from "../components/ui.jsx";
import { SpaceFields, VehicleNotice } from "../components/SpaceFields.jsx";

export default function Reservations({ user }) {
  const [formVersion, setFormVersion] = useState(0);
  const state = useAsync(async () => {
    const [catalog, list] = await Promise.all([loadCatalog(user), api("/reservations")]);
    return { catalog, list };
  }, [user.id]);

  return (
    <>
      <ViewHead title="Reservas" description="Reserva un espacio y confirma tu llegada." />
      <Async state={state}>
        {({ catalog, list }) => (
          <>
            <ReservationForm
              key={formVersion}
              catalog={catalog}
              onCreated={() => {
                setFormVersion((v) => v + 1);
                state.reload();
              }}
            />
            <section className="panel">
              <h2>Mis reservas</h2>
              <DataTable
                rows={list}
                columns={[
                  { key: "parking_id", label: "Parqueadero", render: (r) => label(catalog.parkingName, r.parking_id) },
                  { key: "space_id", label: "Espacio", render: (r) => label(catalog.spaceCode, r.space_id) },
                  { key: "vehicle_id", label: "Vehículo", render: (r) => label(catalog.vehiclePlate, r.vehicle_id) },
                  { key: "starts_at", label: "Inicio", render: (r) => fmtDate(r.starts_at) },
                  { key: "ends_at", label: "Fin", render: (r) => fmtDate(r.ends_at) },
                  { key: "status", label: "Estado", render: (r) => <Badge status={r.status} labels={RESERVATION_STATUS} /> },
                  { key: "actions", label: "Acciones", render: (r) => <ReservationActions reservation={r} onChanged={state.reload} /> },
                ]}
                empty="No tienes reservas."
              />
            </section>
          </>
        )}
      </Async>
    </>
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
    <form className="panel" aria-labelledby="reservation-form-title" onSubmit={submit}>
      <h2 id="reservation-form-title">Nueva reserva</h2>
      <VehicleNotice catalog={catalog} />
      <div className="form-grid">
        <SpaceFields selection={selection} />
        <Field label="Inicio">
          <input type="datetime-local" name="starts_at" required value={starts} onChange={(e) => setStarts(e.target.value)} />
        </Field>
        <Field label="Fin">
          <input type="datetime-local" name="ends_at" required value={ends} onChange={(e) => setEnds(e.target.value)} />
        </Field>
        <div className="actions">
          <button type="submit" disabled={pending || catalog.vehicles.length === 0}>Reservar</button>
        </div>
      </div>
    </form>
  );
}

function ReservationActions({ reservation, onChanged }) {
  const { pending, run } = useAction();
  const canConfirm = reservation.status === "pending";
  const canCancel = ["pending", "confirmed"].includes(reservation.status);
  if (!canConfirm && !canCancel) return <span className="hint">Sin acciones</span>;

  return (
    <div className="actions">
      {canConfirm ? (
        <button
          type="button"
          className="small"
          disabled={pending}
          onClick={() => run(() => api(`/reservations/${reservation.id}/confirm`, { method: "POST" }), "Reserva confirmada", onChanged)}
        >
          Confirmar
        </button>
      ) : null}
      {canCancel ? (
        <button
          type="button"
          className="small danger"
          disabled={pending}
          onClick={() => run(() => api(`/reservations/${reservation.id}/cancel`, { method: "POST" }), "Reserva cancelada", onChanged)}
        >
          Cancelar
        </button>
      ) : null}
    </div>
  );
}
