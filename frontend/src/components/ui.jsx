import { formatValue, humanize } from "../lib/format.js";
import { FIELD_LABELS } from "../lib/labels.js";

export function ViewHead({ title, description }) {
  return (
    <header className="view-head">
      <h1>{title}</h1>
      {description ? <p>{description}</p> : null}
    </header>
  );
}

export function Loading() {
  return <p className="loading" role="status">Cargando…</p>;
}

export function Alert({ children }) {
  return <p className="alert" role="alert">{children}</p>;
}

// Renders the state of an useAsync result: error, loading, or the data.
export function Async({ state, children }) {
  if (state.error) return <Alert>{state.error.message}</Alert>;
  if (state.loading) return <Loading />;
  return children(state.data);
}

export function Field({ label, hint, children }) {
  return (
    <label className="field">
      {label}
      {children}
      {hint ? <small>{hint}</small> : null}
    </label>
  );
}

export function Badge({ status, labels }) {
  return <span className={`badge badge--${status}`}>{labels?.[status] ?? status ?? "—"}</span>;
}

export function ShortId({ id }) {
  return id ? <code title={id}>{String(id).slice(-6)}</code> : "—";
}

// Generic table. Columns come first; any other key found in the rows is appended
// with its Spanish label (or a humanized fallback), so new API fields still show.
export function DataTable({ rows, columns = [], empty = "Sin resultados para estos filtros." }) {
  if (!rows.length) return <p className="empty">{empty}</p>;

  const known = new Set(columns.map((column) => column.key));
  const extras = [...new Set(rows.flatMap((row) => Object.keys(row)))].filter((key) => !known.has(key));
  const all = [
    ...columns,
    ...extras.map((key) => ({ key, label: FIELD_LABELS[key] ?? humanize(key) })),
  ];

  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            {all.map((column) => (
              <th key={column.key} scope="col" className={column.numeric ? "num" : undefined}>{column.label}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, index) => (
            <tr key={row.id ?? index}>
              {all.map((column) => (
                <td key={column.key} className={column.numeric ? "num" : undefined}>
                  {column.render ? column.render(row) : formatValue(row[column.key])}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// Collapsible data table that sits under a chart as its accessible alternative.
export function DataDisclosure({ children }) {
  return (
    <details className="data-disclosure">
      <summary>Ver datos en tabla</summary>
      {children}
    </details>
  );
}
