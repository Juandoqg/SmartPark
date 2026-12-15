import { useState } from "react";
import { api } from "../lib/api.js";
import { fmtBucket, fmtDate, fmtMoney, fmtNumber, fmtPercent, localDateTime, toIso } from "../lib/format.js";
import { DAYS, SPACE_STATUS } from "../lib/labels.js";
import { useAsync } from "../hooks/useAsync.js";
import { Async, DataDisclosure, DataTable, Field, ViewHead } from "../components/ui.jsx";
import { BarChart, Heatmap, LineChart } from "../components/charts.jsx";

const pad = (n) => String(n).padStart(2, "0");

export default function Reports() {
  const parkings = useAsync(() => api("/parkings"), []);
  return (
    <>
      <ViewHead title="Reportes" description="Ocupación, ingresos, uso y comportamiento. Solo gestores y administradores." />
      <Async state={parkings}>{(list) => <ReportsBody parkings={list} />}</Async>
    </>
  );
}

function ReportsBody({ parkings }) {
  const [draft, setDraft] = useState({
    start: localDateTime(-30 * 24 * 60),
    end: localDateTime(0),
    parking_id: "",
    bucket: "hour",
  });
  const [applied, setApplied] = useState(draft);

  return (
    <>
      <form
        className="panel"
        aria-label="Filtros de reportes"
        onSubmit={(event) => {
          event.preventDefault();
          setApplied(draft);
        }}
      >
        <div className="form-grid">
          <Field label="Desde">
            <input type="datetime-local" required value={draft.start} onChange={(e) => setDraft({ ...draft, start: e.target.value })} />
          </Field>
          <Field label="Hasta">
            <input type="datetime-local" required value={draft.end} onChange={(e) => setDraft({ ...draft, end: e.target.value })} />
          </Field>
          <Field label="Parqueadero" hint="Vacío incluye todas las sedes.">
            <select value={draft.parking_id} onChange={(e) => setDraft({ ...draft, parking_id: e.target.value })}>
              <option value="">Todos los parqueaderos</option>
              {parkings.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
          </Field>
          <Field label="Intervalo" hint="Para la línea de ocupación.">
            <select value={draft.bucket} onChange={(e) => setDraft({ ...draft, bucket: e.target.value })}>
              <option value="hour">Por hora</option>
              <option value="day">Por día</option>
            </select>
          </Field>
          <div className="actions">
            <button type="submit">Generar</button>
          </div>
        </div>
      </form>
      <ReportSections key={JSON.stringify(applied)} applied={applied} />
    </>
  );
}

function ReportSections({ applied }) {
  return (
    <>
      <OccupancySection applied={applied} />
      <PeakHoursSection applied={applied} />
      <RevenueSection applied={applied} />
      <ComparisonSection applied={applied} />
      <TablesSection applied={applied} />
    </>
  );
}

// ---------- Gráficas ----------

function OccupancySection({ applied }) {
  if (!applied.parking_id) {
    return (
      <section className="panel" aria-labelledby="occupancy-title">
        <h2 id="occupancy-title">Ocupación en el tiempo</h2>
        <p className="empty">Elige un parqueadero en los filtros para ver su ocupación.</p>
      </section>
    );
  }
  return (
    <section className="panel" aria-labelledby="occupancy-title">
      <h2 id="occupancy-title">Ocupación en el tiempo</h2>
      <OccupancyChart applied={applied} />
    </section>
  );
}

function OccupancyChart({ applied }) {
  const state = useAsync(() => api("/reports/occupancy-timeline", {
    query: {
      parking_id: applied.parking_id,
      start: toIso(applied.start),
      end: toIso(applied.end),
      bucket: applied.bucket,
    },
  }), []);

  return (
    <Async state={state}>
      {(items) => items.length === 0 ? (
        <p className="empty">Sin datos en este rango.</p>
      ) : (
        <>
          <p className="chart-axis-title">Ocupación (%) por {applied.bucket === "day" ? "día" : "hora"}, en hora local</p>
          <LineChart
            points={items.map((i) => ({ label: fmtBucket(i.bucket_start, applied.bucket), value: i.occupancy_rate }))}
            formatY={(v) => fmtPercent(v)}
            yMax={100}
            area
            ariaLabel="Gráfica de ocupación del parqueadero en el tiempo"
          />
          <DataDisclosure>
            <DataTable
              rows={items}
              columns={[
                { key: "bucket_start", label: "Inicio del intervalo", render: (i) => fmtDate(i.bucket_start) },
                { key: "active_sessions", label: "Sesiones activas", numeric: true },
                { key: "occupancy_rate", label: "Ocupación", numeric: true, render: (i) => fmtPercent(i.occupancy_rate) },
              ]}
            />
          </DataDisclosure>
        </>
      )}
    </Async>
  );
}

function PeakHoursSection({ applied }) {
  const state = useAsync(() => api("/reports/peak-hours", {
    query: { start: toIso(applied.start), end: toIso(applied.end), parking_id: applied.parking_id },
  }), []);

  return (
    <section className="panel" aria-labelledby="peak-title">
      <h2 id="peak-title">Horas pico (UTC)</h2>
      <Async state={state}>
        {(items) => {
          if (!items.length) return <p className="empty">Sin sesiones en este rango.</p>;
          const cells = new Map(items.map((i) => [`${i.day_of_week}-${i.hour}`, i.sessions_count]));
          const busiest = items
            .filter((i) => i.sessions_count > 0)
            .sort((a, b) => b.sessions_count - a.sessions_count)
            .slice(0, 5);
          return (
            <div className="split">
              <div>
                <p className="chart-axis-title">Sesiones por día y hora (UTC)</p>
                <Heatmap
                  cells={cells}
                  days={DAYS}
                  describe={(day, hour, count) => `${day} ${pad(hour)}:00 UTC: ${count} sesiones`}
                />
              </div>
              <div>
                <h3>Franjas con más sesiones</h3>
                <DataTable
                  rows={busiest.map((i) => ({ day: DAYS[i.day_of_week - 1], hour: `${pad(i.hour)}:00`, sessions_count: i.sessions_count }))}
                  columns={[
                    { key: "day", label: "Día" },
                    { key: "hour", label: "Hora UTC" },
                    { key: "sessions_count", label: "Sesiones", numeric: true },
                  ]}
                  empty="Sin datos."
                />
              </div>
            </div>
          );
        }}
      </Async>
    </section>
  );
}

function RevenueSection({ applied }) {
  const state = useAsync(() => api("/reports/revenue", {
    query: { date_from: toIso(applied.start), date_to: toIso(applied.end), parking_id: applied.parking_id },
  }), []);

  return (
    <section className="panel" aria-labelledby="revenue-title">
      <h2 id="revenue-title">Ingresos por sede</h2>
      <Async state={state}>
        {(items) => items.length === 0 ? (
          <p className="empty">Sin ingresos en este rango.</p>
        ) : (
          <>
            <BarChart
              items={items.map((r) => ({ label: r.parking_name ?? "Sin nombre", value: Number(r.revenue) }))}
              formatValue={(v) => fmtMoney(v, items[0].currency ?? "COP")}
              ariaLabel="Gráfica de ingresos por parqueadero"
            />
            <DataDisclosure>
              <DataTable
                rows={items}
                columns={[
                  { key: "parking_name", label: "Parqueadero" },
                  { key: "revenue", label: "Ingresos", numeric: true, render: (r) => fmtMoney(r.revenue, r.currency ?? "COP") },
                  { key: "completed_sessions", label: "Sesiones completadas", numeric: true },
                  { key: "average_duration_minutes", label: "Duración media (min)", numeric: true, render: (r) => fmtNumber(r.average_duration_minutes, 1) },
                ]}
              />
            </DataDisclosure>
          </>
        )}
      </Async>
    </section>
  );
}

function ComparisonSection({ applied }) {
  const state = useAsync(() => api("/reports/parkings-comparison", {
    query: { start: toIso(applied.start), end: toIso(applied.end) },
  }), []);

  return (
    <section className="panel" aria-labelledby="comparison-title">
      <h2 id="comparison-title">Comparativo entre sedes</h2>
      <Async state={state}>
        {(items) => items.length === 0 ? (
          <p className="empty">No hay parqueaderos para comparar.</p>
        ) : (
          <>
            <p className="chart-axis-title">Ocupación actual por sede (%)</p>
            <BarChart
              items={items.map((r) => ({ label: r.parking_name ?? "Sin nombre", value: Number(r.occupancy_rate) }))}
              formatValue={(v) => fmtPercent(v)}
              yMax={100}
              ariaLabel="Gráfica comparativa de ocupación por parqueadero"
            />
            <DataDisclosure>
              <DataTable
                rows={items}
                columns={[
                  { key: "parking_name", label: "Parqueadero" },
                  { key: "city", label: "Ciudad" },
                  { key: "revenue", label: "Ingresos", numeric: true, render: (r) => fmtMoney(r.revenue, r.currency ?? "COP") },
                  { key: "sessions_count", label: "Sesiones", numeric: true },
                  { key: "occupancy_rate", label: "Ocupación", numeric: true, render: (r) => fmtPercent(r.occupancy_rate) },
                ]}
              />
            </DataDisclosure>
          </>
        )}
      </Async>
    </section>
  );
}

// ---------- Tablas ----------

const TABLE_REPORTS = {
  occupancy: {
    label: "Ocupación actual",
    params: (f) => ({ parking_id: f.parking_id }),
    columns: [
      { key: "parking_name", label: "Parqueadero" },
      { key: "total_spaces", label: "Espacios", numeric: true },
      { key: "by_status", label: "Por estado", render: (r) => statusSummary(r.by_status) },
      { key: "occupancy_rate", label: "Ocupación", numeric: true, render: (r) => fmtPercent(r.occupancy_rate) },
    ],
  },
  revenue: {
    label: "Ingresos",
    params: (f) => ({ date_from: f.start, date_to: f.end, parking_id: f.parking_id }),
    columns: [
      { key: "parking_name", label: "Parqueadero" },
      { key: "revenue", label: "Ingresos", numeric: true, render: (r) => fmtMoney(r.revenue, r.currency ?? "COP") },
      { key: "completed_sessions", label: "Sesiones completadas", numeric: true },
      { key: "average_duration_minutes", label: "Duración media (min)", numeric: true, render: (r) => fmtNumber(r.average_duration_minutes, 1) },
    ],
  },
  sessions: {
    label: "Estancias",
    params: (f) => ({ start: f.start, end: f.end, parking_id: f.parking_id }),
    columns: [
      { key: "parking_name", label: "Parqueadero" },
      { key: "total_sessions", label: "Total", numeric: true },
      { key: "completed_sessions", label: "Completadas", numeric: true },
      { key: "avg_duration_minutes", label: "Promedio (min)", numeric: true, render: (r) => fmtNumber(r.avg_duration_minutes, 1) },
      { key: "min_duration_minutes", label: "Mínimo (min)", numeric: true },
      { key: "max_duration_minutes", label: "Máximo (min)", numeric: true },
    ],
  },
  reservations: {
    label: "Reservas",
    params: (f) => ({ start: f.start, end: f.end, parking_id: f.parking_id }),
    columns: [
      { key: "parking_name", label: "Parqueadero" },
      { key: "pending", label: "Pendientes", numeric: true },
      { key: "confirmed", label: "Confirmadas", numeric: true },
      { key: "cancelled", label: "Canceladas", numeric: true },
      { key: "expired", label: "Vencidas", numeric: true },
      { key: "completed", label: "Completadas", numeric: true },
    ],
  },
  "parkings-comparison": {
    label: "Comparativo entre sedes",
    params: (f) => ({ start: f.start, end: f.end }),
    columns: [
      { key: "parking_name", label: "Parqueadero" },
      { key: "city", label: "Ciudad" },
      { key: "revenue", label: "Ingresos", numeric: true, render: (r) => fmtMoney(r.revenue, r.currency ?? "COP") },
      { key: "sessions_count", label: "Sesiones", numeric: true },
      { key: "occupancy_rate", label: "Ocupación", numeric: true, render: (r) => fmtPercent(r.occupancy_rate) },
    ],
  },
  users: {
    label: "Comportamiento de usuarios",
    params: (f) => ({ start: f.start, end: f.end, parking_id: f.parking_id, limit: 20 }),
    columns: [
      { key: "user_name", label: "Usuario" },
      { key: "sessions_count", label: "Sesiones", numeric: true },
      { key: "total_spent", label: "Gasto total", numeric: true, render: (r) => fmtMoney(r.total_spent) },
      { key: "avg_duration_minutes", label: "Duración media (min)", numeric: true, render: (r) => fmtNumber(r.avg_duration_minutes, 1) },
      { key: "reservations_count", label: "Reservas", numeric: true },
      { key: "cancelled_reservations", label: "Canceladas", numeric: true },
      { key: "cancellation_rate", label: "Cancelación", numeric: true, render: (r) => fmtPercent(r.cancellation_rate) },
    ],
  },
};

function statusSummary(byStatus = {}) {
  return Object.entries(byStatus).map(([key, count]) => `${SPACE_STATUS[key] ?? key}: ${count}`).join("; ");
}

function TablesSection({ applied }) {
  const [report, setReport] = useState("occupancy");
  return (
    <section className="panel" aria-labelledby="tables-title">
      <h2 id="tables-title">Tablas</h2>
      <Field label="Reporte">
        <select value={report} onChange={(e) => setReport(e.target.value)}>
          {Object.entries(TABLE_REPORTS).map(([value, r]) => <option key={value} value={value}>{r.label}</option>)}
        </select>
      </Field>
      <TableReport key={report} report={report} applied={applied} />
    </section>
  );
}

function TableReport({ report, applied }) {
  const config = TABLE_REPORTS[report];
  const state = useAsync(() => api(`/reports/${report}`, {
    query: config.params({
      start: toIso(applied.start),
      end: toIso(applied.end),
      parking_id: applied.parking_id,
    }),
  }), []);

  return (
    <div>
      <Async state={state}>
        {(rows) => <DataTable rows={rows} columns={config.columns} />}
      </Async>
    </div>
  );
}
