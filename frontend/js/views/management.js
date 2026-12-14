import { api } from "../api.js";
import { loadCatalog, label, SPACE_STATUS } from "../catalog.js";
import {
  field, fmtDate, fmtMoney, fmtNumber, fmtPercent, h, heading, loading, localDateTime,
  select, shortId, showError, table, toIso,
} from "../dom.js";

const DAYS = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"];
const EVENT_TYPES = [
  "session.entry", "session.exit", "reservation.created", "reservation.confirmed",
  "reservation.cancelled", "reservation.expired", "payment.registered",
];

function parkingSelect(parkings) {
  return select(
    [{ value: "", label: "Todos los parqueaderos" }, ...parkings.map((p) => ({ value: p.id, label: p.name }))],
    { name: "parking_id" },
  );
}

// ---------- Reportes ----------

const REPORTS = {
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
    params: (f) => ({ date_from: toIso(f.start), date_to: toIso(f.end), parking_id: f.parking_id }),
    columns: [
      { key: "parking_name", label: "Parqueadero" },
      { key: "revenue", label: "Ingresos", numeric: true, render: (r) => fmtMoney(r.revenue, r.currency ?? "COP") },
      { key: "completed_sessions", label: "Sesiones completadas", numeric: true },
      { key: "average_duration_minutes", label: "Duración media (min)", numeric: true, render: (r) => fmtNumber(r.average_duration_minutes, 1) },
    ],
  },
  "peak-hours": {
    label: "Horas pico (UTC)",
    params: (f) => ({ start: toIso(f.start), end: toIso(f.end), parking_id: f.parking_id }),
    render: peakHours,
  },
  sessions: {
    label: "Estancias",
    params: (f) => ({ start: toIso(f.start), end: toIso(f.end), parking_id: f.parking_id }),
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
    params: (f) => ({ start: toIso(f.start), end: toIso(f.end), parking_id: f.parking_id }),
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
    params: (f) => ({ start: toIso(f.start), end: toIso(f.end) }),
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
    params: (f) => ({ start: toIso(f.start), end: toIso(f.end), parking_id: f.parking_id, limit: 20 }),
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

export async function reports(main, { user }) {
  const intro = heading("Reportes", "Ocupación, ingresos, uso y comportamiento. Solo gestores y administradores.");
  main.replaceChildren(intro, loading());
  try {
    const parkings = await api("/parkings");
    const reportSelect = select(Object.entries(REPORTS).map(([value, r]) => ({ value, label: r.label })), { name: "report" });
    const start = h("input", { type: "datetime-local", name: "start", value: localDateTime(-30 * 24 * 60), required: true });
    const end = h("input", { type: "datetime-local", name: "end", value: localDateTime(0), required: true });
    const parking = parkingSelect(parkings);
    const output = h("section", { class: "panel", "aria-live": "polite" });

    const run = async () => {
      const report = REPORTS[reportSelect.value];
      output.replaceChildren(h("h2", {}, report.label), loading());
      try {
        const data = await api(`/reports/${reportSelect.value}`, {
          query: report.params({ start: start.value, end: end.value, parking_id: parking.value }),
        });
        output.replaceChildren(h("h2", {}, report.label), report.render ? report.render(data) : table(data, { columns: report.columns }));
      } catch (error) {
        output.replaceChildren(h("h2", {}, report.label), h("p", { class: "alert", role: "alert" }, error.message));
      }
    };

    main.replaceChildren(
      intro,
      h("form", {
        class: "panel",
        "aria-label": "Filtros de reportes",
        onsubmit: (event) => {
          event.preventDefault();
          run();
        },
      },
        h("div", { class: "form-grid" },
          field("Reporte", reportSelect),
          field("Desde", start),
          field("Hasta", end),
          field("Parqueadero", parking, "Aplica a los reportes que lo admiten."),
          h("div", { class: "actions" }, h("button", { type: "submit" }, "Generar")),
        ),
      ),
      output,
    );
    await run();
  } catch (error) {
    showError(main, error);
  }
}

// Heatmap of sessions per weekday and hour (UTC, as stored) plus the busiest slots.
function peakHours(items) {
  if (!items.length) return h("p", { class: "empty" }, "Sin sesiones en este rango.");
  const max = Math.max(1, ...items.map((i) => i.sessions_count));
  const counts = new Map(items.map((i) => [`${i.day_of_week}-${i.hour}`, i.sessions_count]));

  const grid = [h("span", {}), ...Array.from({ length: 24 }, (_, hour) =>
    h("span", { class: "h-hour", "aria-hidden": "true" }, hour % 3 === 0 ? String(hour) : ""),
  )];
  DAYS.forEach((day, index) => {
    grid.push(h("span", { class: "h-label" }, day.slice(0, 3)));
    for (let hour = 0; hour < 24; hour += 1) {
      const count = counts.get(`${index + 1}-${hour}`) ?? 0;
      const text = `${day} ${String(hour).padStart(2, "0")}:00 UTC: ${count} sesiones`;
      grid.push(h("span", { class: "heat", style: `--heat: ${count / max}`, role: "img", title: text, "aria-label": text }));
    }
  });

  const top = items.filter((i) => i.sessions_count > 0).slice(0, 5);
  return h("div", { class: "split" },
    h("div", {},
      h("div", { class: "heatmap" }, grid),
      h("div", { class: "heat-legend" }, "Menos", h("i", { "aria-hidden": "true" }), "Más"),
    ),
    h("div", {},
      h("h3", {}, "Franjas con más sesiones"),
      table(top.map((i) => ({
        day: DAYS[i.day_of_week - 1],
        hour: `${String(i.hour).padStart(2, "0")}:00`,
        sessions_count: i.sessions_count,
      })), {
        columns: [
          { key: "day", label: "Día" },
          { key: "hour", label: "Hora UTC" },
          { key: "sessions_count", label: "Sesiones", numeric: true },
        ],
        empty: "Sin datos.",
      }),
    ),
  );
}

// ---------- Alertas ----------

export async function alerts(main, { user }) {
  const intro = heading("Alertas", "Reservas por vencer y estancias prolongadas.");
  main.replaceChildren(intro, loading());
  try {
    const catalog = await loadCatalog(user);
    const within = h("input", { type: "number", name: "within_minutes", min: "1", max: "10080", value: "30", required: true });
    const over = h("input", { type: "number", name: "over_minutes", min: "1", max: "100000", value: "240", required: true });
    const reservationArea = h("div", { "aria-live": "polite" });
    const sessionArea = h("div", { "aria-live": "polite" });

    const load = async () => {
      reservationArea.replaceChildren(loading());
      sessionArea.replaceChildren(loading());
      try {
        const expiring = await api("/alerts/reservations-expiring", { query: { within_minutes: within.value } });
        reservationArea.replaceChildren(table(expiring, {
          columns: [
            { key: "reservation_id", label: "Reserva", render: (r) => shortId(r.reservation_id) },
            { key: "parking_id", label: "Parqueadero", render: (r) => label(catalog.parkingName, r.parking_id) },
            { key: "space_id", label: "Espacio", render: (r) => label(catalog.spaceCode, r.space_id) },
            { key: "confirm_deadline", label: "Confirmar antes de", render: (r) => fmtDate(r.confirm_deadline) },
            { key: "minutes_remaining", label: "Minutos restantes", numeric: true },
          ],
          empty: "No hay reservas por vencer en esa ventana.",
        }));
      } catch (error) {
        reservationArea.replaceChildren(h("p", { class: "alert", role: "alert" }, error.message));
      }
      try {
        const long = await api("/alerts/long-sessions", { query: { over_minutes: over.value } });
        sessionArea.replaceChildren(table(long, {
          columns: [
            { key: "session_id", label: "Sesión", render: (s) => shortId(s.session_id) },
            { key: "parking_id", label: "Parqueadero", render: (s) => label(catalog.parkingName, s.parking_id) },
            { key: "space_id", label: "Espacio", render: (s) => label(catalog.spaceCode, s.space_id) },
            { key: "vehicle_id", label: "Vehículo", render: (s) => label(catalog.vehiclePlate, s.vehicle_id) },
            { key: "entry_at", label: "Entrada", render: (s) => fmtDate(s.entry_at) },
            { key: "duration_minutes", label: "Duración (min)", numeric: true },
          ],
          empty: "No hay estancias que superen ese tiempo.",
        }));
      } catch (error) {
        sessionArea.replaceChildren(h("p", { class: "alert", role: "alert" }, error.message));
      }
    };

    main.replaceChildren(
      intro,
      h("form", {
        class: "panel",
        "aria-label": "Umbrales de alerta",
        onsubmit: (event) => {
          event.preventDefault();
          load();
        },
      },
        h("div", { class: "form-grid" },
          field("Vencen en los próximos (min)", within),
          field("Estancias de más de (min)", over),
          h("div", { class: "actions" }, h("button", { type: "submit" }, "Actualizar")),
        ),
      ),
      h("section", { class: "panel" }, h("h2", {}, "Reservas por vencer"), reservationArea),
      h("section", { class: "panel" }, h("h2", {}, "Estancias prolongadas"), sessionArea),
    );
    await load();
  } catch (error) {
    showError(main, error);
  }
}

// ---------- Eventos ----------

export async function events(main, { user }) {
  const intro = heading("Eventos", "Registro de operaciones: entradas, salidas, reservas y pagos.");
  main.replaceChildren(intro, loading());
  try {
    const catalog = await loadCatalog(user);
    const parking = parkingSelect(catalog.parkings);
    const type = select([{ value: "", label: "Todos los tipos" }, ...EVENT_TYPES.map((t) => ({ value: t, label: t }))], { name: "type" });
    const start = h("input", { type: "datetime-local", name: "start" });
    const end = h("input", { type: "datetime-local", name: "end" });
    const limit = h("input", { type: "number", name: "limit", min: "1", max: "500", value: "100" });
    const output = h("section", { class: "panel", "aria-live": "polite" });

    const load = async () => {
      output.replaceChildren(loading());
      try {
        const list = await api("/events", {
          query: {
            parking_id: parking.value,
            type: type.value,
            start: toIso(start.value),
            end: toIso(end.value),
            limit: limit.value,
          },
        });
        output.replaceChildren(h("h2", {}, "Eventos"), table(list, {
          columns: [
            { key: "created_at", label: "Fecha", render: (e) => fmtDate(e.created_at) },
            { key: "type", label: "Tipo" },
            { key: "parking_id", label: "Parqueadero", render: (e) => label(catalog.parkingName, e.parking_id) },
            { key: "entity_id", label: "Entidad", render: (e) => shortId(e.entity_id) },
            { key: "user_id", label: "Usuario", render: (e) => shortId(e.user_id) },
            { key: "payload", label: "Detalle", render: (e) => payloadSummary(e.payload) },
          ],
          empty: "No hay eventos para estos filtros.",
        }));
      } catch (error) {
        output.replaceChildren(h("h2", {}, "Eventos"), h("p", { class: "alert", role: "alert" }, error.message));
      }
    };

    main.replaceChildren(
      intro,
      h("form", {
        class: "panel",
        "aria-label": "Filtros de eventos",
        onsubmit: (event) => {
          event.preventDefault();
          load();
        },
      },
        h("div", { class: "form-grid" },
          field("Parqueadero", parking),
          field("Tipo", type),
          field("Desde", start),
          field("Hasta", end),
          field("Máximo", limit, "Entre 1 y 500."),
          h("div", { class: "actions" }, h("button", { type: "submit" }, "Buscar")),
        ),
      ),
      output,
    );
    await load();
  } catch (error) {
    showError(main, error);
  }
}

function payloadSummary(payload) {
  if (!payload || typeof payload !== "object") return "—";
  const text = JSON.stringify(payload);
  return h("code", { title: text }, text.length > 80 ? `${text.slice(0, 77)}…` : text);
}
