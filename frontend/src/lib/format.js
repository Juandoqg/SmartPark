const dateFormat = new Intl.DateTimeFormat("es-CO", { dateStyle: "medium", timeStyle: "short" });
const bucketFormatters = {
  hour: new Intl.DateTimeFormat("es-CO", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }),
  day: new Intl.DateTimeFormat("es-CO", { day: "numeric", month: "short" }),
};

export function fmtDate(value) {
  return value ? dateFormat.format(new Date(value)) : "—";
}

export function fmtBucket(value, bucket) {
  return value ? bucketFormatters[bucket].format(new Date(value)) : "—";
}

export function fmtNumber(value, digits = 0) {
  if (value === null || value === undefined) return "—";
  return Number(value).toLocaleString("es-CO", { maximumFractionDigits: digits });
}

export function fmtMoney(value, currency) {
  if (value === null || value === undefined) return "—";
  // Rows with no sessions come with currency null: show the plain number instead of throwing.
  if (!currency) return fmtNumber(value, 0);
  const digits = currency === "COP" ? 0 : 2;
  return Number(value).toLocaleString("es-CO", { style: "currency", currency, minimumFractionDigits: digits, maximumFractionDigits: digits });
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

// Local day [today 00:00, tomorrow 00:00) as ISO strings, for revenue of the day.
export function todayRange() {
  const from = new Date();
  from.setHours(0, 0, 0, 0);
  const to = new Date(from);
  to.setDate(to.getDate() + 1);
  return { date_from: from.toISOString(), date_to: to.toISOString() };
}

export function newKey() {
  if (crypto.randomUUID) return crypto.randomUUID();
  return [...crypto.getRandomValues(new Uint8Array(16))].map((b) => b.toString(16).padStart(2, "0")).join("");
}
