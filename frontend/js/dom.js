// Small DOM helpers. Text is always inserted as text (never innerHTML) so API
// values cannot inject markup.

export function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value === undefined || value === null || value === false) continue;
    if (key === "class") el.className = value;
    else if (key.startsWith("on") && typeof value === "function") el.addEventListener(key.slice(2), value);
    else el.setAttribute(key, value === true ? "" : String(value));
  }
  el.append(...children.flat().filter((child) => child !== null && child !== undefined && child !== false));
  return el;
}

export function heading(title, description) {
  return h("header", { class: "view-head" }, h("h1", {}, title), description ? h("p", {}, description) : null);
}

export function loading() {
  return h("p", { class: "loading", role: "status" }, "Cargando…");
}

export function showError(container, error) {
  container.replaceChildren(h("p", { class: "alert", role: "alert" }, error.message));
}

export function field(labelText, control, hint) {
  return h("label", { class: "field" }, labelText, control, hint ? h("small", {}, hint) : null);
}

export function options(items) {
  return items.map((item) => h("option", { value: item.value }, item.label));
}

export function select(items, attrs = {}) {
  return h("select", attrs, options(items));
}

export function badge(status, labels = {}) {
  return h("span", { class: `badge badge--${status}` }, labels[status] ?? status ?? "—");
}

export function shortId(id) {
  return id ? h("code", { title: id }, String(id).slice(-6)) : "—";
}

export function notify(message, tone = "ok") {
  const toast = document.getElementById("toast");
  toast.textContent = message;
  toast.className = `show${tone === "error" ? " error" : ""}`;
  clearTimeout(notify.timer);
  notify.timer = setTimeout(() => (toast.className = ""), 4000);
}

// Runs an async action on a button: disables it while pending, reports the
// result, and calls `after` on success (typically to reload the view).
export async function runAction(button, action, successMessage, after) {
  button.disabled = true;
  try {
    await action();
    notify(successMessage);
    if (after) await after();
  } catch (error) {
    notify(error.message, "error");
  } finally {
    button.disabled = false;
  }
}

export function humanize(key) {
  const text = key.replaceAll("_", " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

export function formatValue(value) {
  if (value === null || value === undefined || value === "") return "—";
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}

// Generic table. `columns` is [{key, label, render?}] and is shown first; any
// other keys found in the rows are appended automatically, so new API fields
// show up without a frontend change.
export function table(rows, { columns = [], empty = "Sin resultados para estos filtros." } = {}) {
  if (!rows.length) return h("p", { class: "empty" }, empty);

  const known = new Set(columns.map((column) => column.key));
  const extras = [...new Set(rows.flatMap((row) => Object.keys(row)))].filter((key) => !known.has(key));
  const all = [
    ...columns,
    ...extras.map((key) => ({ key, label: humanize(key) })),
  ];

  return h(
    "div",
    { class: "table-wrap" },
    h(
      "table",
      {},
      h(
        "thead",
        {},
        h("tr", {}, all.map((column) => h("th", { scope: "col", class: column.numeric ? "num" : "" }, column.label))),
      ),
      h(
        "tbody",
        {},
        rows.map((row) =>
          h(
            "tr",
            {},
            all.map((column) => {
              const raw = row[column.key];
              const content = column.render ? column.render(row) : formatValue(raw);
              return h("td", { class: column.numeric ? "num" : "" }, content);
            }),
          ),
        ),
      ),
    ),
  );
}

const dateFormat = new Intl.DateTimeFormat("es-CO", { dateStyle: "medium", timeStyle: "short" });

export function fmtDate(value) {
  return value ? dateFormat.format(new Date(value)) : "—";
}

export function fmtNumber(value, digits = 0) {
  if (value === null || value === undefined) return "—";
  return Number(value).toLocaleString("es-CO", { maximumFractionDigits: digits });
}

export function fmtMoney(value, currency = "COP") {
  if (value === null || value === undefined) return "—";
  return Number(value).toLocaleString("es-CO", { style: "currency", currency, maximumFractionDigits: 0 });
}

// Backend returns percentages already scaled to 0-100.
export function fmtPercent(value) {
  return value === null || value === undefined ? "—" : `${fmtNumber(value, 1)} %`;
}

// Converts a datetime-local value (local time) to an ISO string for the API.
export function toIso(localValue) {
  return localValue ? new Date(localValue).toISOString() : undefined;
}

// Current local time (plus `minutes`) formatted for a datetime-local input.
export function localDateTime(minutes = 0) {
  const date = new Date(Date.now() + minutes * 60 * 1000);
  date.setMinutes(date.getMinutes() - date.getTimezoneOffset());
  return date.toISOString().slice(0, 16);
}

export function newKey() {
  if (crypto.randomUUID) return crypto.randomUUID();
  return [...crypto.getRandomValues(new Uint8Array(16))].map((b) => b.toString(16).padStart(2, "0")).join("");
}
