import { useState } from "react";
import { api } from "../lib/api.js";
import { loadCatalog, label } from "../lib/catalog.js";
import { fmtDate, toIso } from "../lib/format.js";
import { EVENT_TYPES } from "../lib/labels.js";
import { useAsync } from "../hooks/useAsync.js";
import { Async, DataTable, Field, ShortId, ViewHead } from "../components/ui.jsx";

const EMPTY_FILTERS = { parking_id: "", type: "", start: "", end: "", limit: "100" };

export default function Events({ user }) {
  const catalog = useAsync(() => loadCatalog(user), [user.id]);
  const [draft, setDraft] = useState(EMPTY_FILTERS);
  const [applied, setApplied] = useState(EMPTY_FILTERS);

  return (
    <>
      <ViewHead title="Eventos" description="Registro de operaciones: entradas, salidas, reservas y pagos." />
      <Async state={catalog}>
        {(cat) => (
          <>
            <form
              className="panel"
              aria-label="Filtros de eventos"
              onSubmit={(event) => {
                event.preventDefault();
                setApplied(draft);
              }}
            >
              <div className="form-grid">
                <Field label="Parqueadero">
                  <select value={draft.parking_id} onChange={(e) => setDraft({ ...draft, parking_id: e.target.value })}>
                    <option value="">Todos los parqueaderos</option>
                    {cat.parkings.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                  </select>
                </Field>
                <Field label="Tipo">
                  <select value={draft.type} onChange={(e) => setDraft({ ...draft, type: e.target.value })}>
                    <option value="">Todos los tipos</option>
                    {EVENT_TYPES.map((t) => <option key={t} value={t}>{t}</option>)}
                  </select>
                </Field>
                <Field label="Desde">
                  <input type="datetime-local" value={draft.start} onChange={(e) => setDraft({ ...draft, start: e.target.value })} />
                </Field>
                <Field label="Hasta">
                  <input type="datetime-local" value={draft.end} onChange={(e) => setDraft({ ...draft, end: e.target.value })} />
                </Field>
                <Field label="Máximo" hint="Entre 1 y 500.">
                  <input type="number" min="1" max="500" value={draft.limit} onChange={(e) => setDraft({ ...draft, limit: e.target.value })} />
                </Field>
                <div className="actions">
                  <button type="submit">Buscar</button>
                </div>
              </div>
            </form>
            <section className="panel" aria-live="polite">
              <h2>Eventos</h2>
              <EventList key={JSON.stringify(applied)} catalog={cat} filters={applied} />
            </section>
          </>
        )}
      </Async>
    </>
  );
}

function EventList({ catalog, filters }) {
  const list = useAsync(() => api("/events", {
    query: {
      parking_id: filters.parking_id,
      type: filters.type,
      start: toIso(filters.start),
      end: toIso(filters.end),
      limit: filters.limit,
    },
  }), []);

  return (
    <Async state={list}>
      {(events) => (
        <DataTable
          rows={events}
          columns={[
            { key: "created_at", label: "Fecha", render: (e) => fmtDate(e.created_at) },
            { key: "type", label: "Tipo" },
            { key: "parking_id", label: "Parqueadero", render: (e) => label(catalog.parkingName, e.parking_id) },
            { key: "entity_id", label: "Entidad", render: (e) => <ShortId id={e.entity_id} /> },
            { key: "user_id", label: "Usuario", render: (e) => <ShortId id={e.user_id} /> },
            { key: "payload", label: "Detalle", render: (e) => payloadSummary(e.payload) },
          ]}
          empty="No hay eventos para estos filtros."
        />
      )}
    </Async>
  );
}

function payloadSummary(payload) {
  if (!payload || typeof payload !== "object") return "—";
  const text = JSON.stringify(payload);
  return <code title={text}>{text.length > 80 ? `${text.slice(0, 77)}…` : text}</code>;
}
