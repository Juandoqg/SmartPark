import { useState } from "react";
import { Button, Group, Paper, Select, Stack, Tabs, TextInput } from "@mantine/core";
import { api } from "../lib/api.js";
import { fmtMoney, fmtNumber, fmtPercent, localDateTime, toIso } from "../lib/format.js";
import { DAYS, SPACE_STATUS } from "../lib/labels.js";
import { useAsync } from "../hooks/useAsync.js";
import { Async, DataTable, PageHeader, Panel } from "../components/ui.jsx";
import { OccupancyChart, ParkingBars, PeakHoursHeatmap } from "../components/charts.jsx";

const REPORT_TABS = [
  { value: "ocupacion", label: "Ocupación" },
  { value: "ingresos", label: "Ingresos" },
  { value: "horas", label: "Horas pico" },
  { value: "sesiones", label: "Sesiones" },
  { value: "reservas", label: "Reservas" },
  { value: "comparativo", label: "Comparativo" },
  { value: "usuarios", label: "Usuarios" },
];

export default function Reports() {
  const parkings = useAsync(() => api("/parkings"), []);
  return (
    <Stack gap="lg">
      <PageHeader title="Reportes" description="Ocupación, ingresos y comportamiento. Solo gestores y administradores." />
      <Async state={parkings}>{(list) => <ReportsBody parkings={list} />}</Async>
    </Stack>
  );
}

function ReportsBody({ parkings }) {
  const [draft, setDraft] = useState(() => ({
    start: localDateTime(-30 * 24 * 60),
    end: localDateTime(0),
    parking_id: "",
    bucket: "hour",
  }));
  const [applied, setApplied] = useState(draft);
  const set = (key, value) => setDraft((current) => ({ ...current, [key]: value }));

  return (
    <Stack gap="lg">
      <Paper
        withBorder
        radius="md"
        p="md"
        component="form"
        onSubmit={(event) => {
          event.preventDefault();
          setApplied(draft);
        }}
      >
        <Group align="flex-end" grow wrap="wrap">
          <TextInput type="datetime-local" label="Desde" required value={draft.start} onChange={(e) => set("start", e.currentTarget.value)} />
          <TextInput type="datetime-local" label="Hasta" required value={draft.end} onChange={(e) => set("end", e.currentTarget.value)} />
          <Select
            label="Parqueadero"
            data={[{ value: "", label: "Todos los parqueaderos" }, ...parkings.map((p) => ({ value: p.id, label: p.name }))]}
            value={draft.parking_id}
            onChange={(value) => set("parking_id", value ?? "")}
            allowDeselect={false}
          />
          <Select
            label="Intervalo"
            description="Para la gráfica de ocupación"
            data={[{ value: "hour", label: "Por hora" }, { value: "day", label: "Por día" }]}
            value={draft.bucket}
            onChange={(value) => set("bucket", value ?? "hour")}
            allowDeselect={false}
          />
          <Button type="submit">Generar</Button>
        </Group>
      </Paper>

      <Tabs defaultValue="ocupacion">
        <Tabs.List mb="md">
          {REPORT_TABS.map((tab) => <Tabs.Tab key={tab.value} value={tab.value}>{tab.label}</Tabs.Tab>)}
        </Tabs.List>
        <Tabs.Panel value="ocupacion"><OccupancyTab filters={applied} /></Tabs.Panel>
        <Tabs.Panel value="ingresos"><RevenueTab filters={applied} /></Tabs.Panel>
        <Tabs.Panel value="horas"><PeakTab filters={applied} /></Tabs.Panel>
        <Tabs.Panel value="sesiones">
          <ReportTable
            path="/reports/sessions"
            query={rangeQuery(applied)}
            columns={[
              { key: "parking_name", label: "Parqueadero", render: (r) => r.parking_name ?? "Sin nombre" },
              { key: "total_sessions", label: "Total", numeric: true },
              { key: "completed_sessions", label: "Completadas", numeric: true },
              { key: "avg_duration_minutes", label: "Promedio (min)", numeric: true, render: (r) => fmtNumber(r.avg_duration_minutes, 1) },
              { key: "min_duration_minutes", label: "Mínimo (min)", numeric: true },
              { key: "max_duration_minutes", label: "Máximo (min)", numeric: true },
            ]}
          />
        </Tabs.Panel>
        <Tabs.Panel value="reservas">
          <ReportTable
            path="/reports/reservations"
            query={rangeQuery(applied)}
            columns={[
              { key: "parking_name", label: "Parqueadero", render: (r) => r.parking_name ?? "Sin nombre" },
              { key: "pending", label: "Pendientes", numeric: true },
              { key: "confirmed", label: "Confirmadas", numeric: true },
              { key: "cancelled", label: "Canceladas", numeric: true },
              { key: "no_show", label: "No usadas", numeric: true },
              { key: "completed", label: "Usadas", numeric: true },
            ]}
          />
        </Tabs.Panel>
        <Tabs.Panel value="comparativo"><ComparisonTab filters={applied} /></Tabs.Panel>
        <Tabs.Panel value="usuarios">
          <ReportTable
            path="/reports/users"
            query={{ ...rangeQuery(applied), limit: 20 }}
            columns={[
              { key: "user_name", label: "Usuario", render: (r) => r.user_name ?? "Sin nombre" },
              { key: "sessions_count", label: "Sesiones", numeric: true },
              { key: "total_spent", label: "Gasto total", numeric: true, render: (r) => fmtMoney(r.total_spent, r.currency) },
              { key: "currency", label: "Moneda" },
              { key: "avg_duration_minutes", label: "Duración media (min)", numeric: true, render: (r) => fmtNumber(r.avg_duration_minutes, 1) },
              { key: "reservations_count", label: "Reservas", numeric: true },
              { key: "cancelled_reservations", label: "Canceladas", numeric: true },
              { key: "cancellation_rate", label: "Cancelación", numeric: true, render: (r) => fmtPercent(r.cancellation_rate) },
            ]}
          />
        </Tabs.Panel>
      </Tabs>
    </Stack>
  );
}

// Filters as API params. Dates are sent as ISO strings; the range end is exclusive.
function rangeQuery(filters) {
  return { start: toIso(filters.start), end: toIso(filters.end), parking_id: filters.parking_id };
}

// Loads one report and hands the rows to `children`; errors and loading are handled here.
function Fetched({ path, query, children }) {
  const state = useAsync(() => api(path, { query }), [path, JSON.stringify(query)]);
  return <Async state={state}>{children}</Async>;
}

function ReportTable({ path, query, columns }) {
  return (
    <Panel>
      <Fetched path={path} query={query}>
        {(rows) => <DataTable rows={rows} columns={columns} />}
      </Fetched>
    </Panel>
  );
}

function OccupancyTab({ filters }) {
  return (
    <Stack gap="lg">
      <Panel title="Ocupación en el tiempo" description="Porcentaje de espacios en servicio ocupados.">
        <OccupancyChart
          parkingId={filters.parking_id}
          start={toIso(filters.start)}
          end={toIso(filters.end)}
          bucket={filters.bucket}
        />
      </Panel>
      <Panel title="Ocupación actual por parqueadero">
        <Fetched path="/reports/occupancy" query={{ parking_id: filters.parking_id }}>
          {(rows) => (
            <DataTable
              rows={rows}
              columns={[
                { key: "parking_name", label: "Parqueadero", render: (r) => r.parking_name ?? "Sin nombre" },
                { key: "total_spaces", label: "Espacios", numeric: true },
                {
                  key: "by_status",
                  label: "Por estado",
                  render: (r) => Object.entries(r.by_status).map(([key, count]) => `${SPACE_STATUS[key] ?? key}: ${count}`).join("; "),
                },
                { key: "occupancy_rate", label: "Ocupación", numeric: true, render: (r) => fmtPercent(r.occupancy_rate) },
              ]}
            />
          )}
        </Fetched>
      </Panel>
    </Stack>
  );
}

function RevenueTab({ filters }) {
  return (
    <Fetched path="/reports/revenue" query={{ date_from: toIso(filters.start), date_to: toIso(filters.end), parking_id: filters.parking_id }}>
      {(rows) => <RevenueContent rows={rows} />}
    </Fetched>
  );
}

// The chart plots one currency at a time; amounts in different currencies are never summed.
function RevenueContent({ rows }) {
  const currencies = uniqueCurrencies(rows);
  const [chosen, setChosen] = useState(currencies[0]);
  const currency = currencies.includes(chosen) ? chosen : currencies[0];
  const chartRows = rows.filter((r) => r.currency === currency);

  return (
    <Stack gap="lg">
      {currencies.length > 1 ? (
        <Select
          label="Moneda del gráfico"
          data={currencies.map((c) => ({ value: c, label: c }))}
          value={currency}
          onChange={(value) => setChosen(value ?? currency)}
          allowDeselect={false}
          w={200}
        />
      ) : null}
      <Panel title="Ingresos por parqueadero" description={currency ? `Montos en ${currency}` : undefined}>
        {chartRows.length ? (
          <ParkingBars rows={chartRows} dataKey="revenue" label="ingresos" formatValue={(v) => fmtMoney(v, currency)} />
        ) : null}
      </Panel>
      <Panel>
        <DataTable
          rows={rows}
          columns={[
            { key: "parking_name", label: "Parqueadero", render: (r) => r.parking_name ?? "Sin nombre" },
            { key: "revenue", label: "Ingresos", numeric: true, render: (r) => fmtMoney(r.revenue, r.currency) },
            { key: "currency", label: "Moneda" },
            { key: "completed_sessions", label: "Sesiones completadas", numeric: true },
            { key: "average_duration_minutes", label: "Duración media (min)", numeric: true, render: (r) => fmtNumber(r.average_duration_minutes, 1) },
          ]}
          empty="Sin ingresos en este rango."
        />
      </Panel>
    </Stack>
  );
}

function uniqueCurrencies(rows) {
  return [...new Set(rows.map((r) => r.currency).filter(Boolean))];
}

function PeakTab({ filters }) {
  return (
    <Fetched path="/reports/peak-hours" query={rangeQuery(filters)}>
      {(items) => {
        const busiest = items
          .filter((i) => i.sessions_count > 0)
          .sort((a, b) => b.sessions_count - a.sessions_count)
          .slice(0, 5);
        return (
          <Stack gap="lg">
            <Panel
              title="Sesiones por día y hora (UTC)"
              description="Cuanto más oscuro el bloque, más sesiones. La tabla muestra las franjas con más sesiones."
            >
              {items.length ? <PeakHoursHeatmap items={items} /> : <DataTable rows={[]} columns={[]} empty="Sin sesiones en este rango." />}
            </Panel>
            <Panel title="Franjas con más sesiones">
              <DataTable
                rows={busiest.map((i) => ({ day: DAYS[i.day_of_week - 1], hour: `${String(i.hour).padStart(2, "0")}:00`, sessions_count: i.sessions_count }))}
                columns={[
                  { key: "day", label: "Día" },
                  { key: "hour", label: "Hora UTC" },
                  { key: "sessions_count", label: "Sesiones", numeric: true },
                ]}
                empty="Sin datos."
              />
            </Panel>
          </Stack>
        );
      }}
    </Fetched>
  );
}

function ComparisonTab({ filters }) {
  return (
    <Fetched path="/reports/parkings-comparison" query={{ start: toIso(filters.start), end: toIso(filters.end) }}>
      {(rows) => (
        <Stack gap="lg">
          <Panel title="Ocupación actual por sede">
            {rows.length ? (
              // A parking has one row per currency; the occupancy bar needs one per parking.
              <ParkingBars
                rows={[...new Map(rows.map((r) => [r.parking_id, r])).values()]}
                dataKey="occupancy_rate"
                label="ocupación (%)"
                formatValue={(v) => `${v} %`}
                yMax={100}
              />
            ) : null}
          </Panel>
          <Panel>
            <DataTable
              rows={rows}
              columns={[
                { key: "parking_name", label: "Parqueadero", render: (r) => r.parking_name ?? "Sin nombre" },
                { key: "city", label: "Ciudad", render: (r) => r.city ?? "—" },
                { key: "revenue", label: "Ingresos", numeric: true, render: (r) => fmtMoney(r.revenue, r.currency) },
                { key: "currency", label: "Moneda" },
                { key: "sessions_count", label: "Sesiones", numeric: true },
                { key: "occupancy_rate", label: "Ocupación", numeric: true, render: (r) => fmtPercent(r.occupancy_rate) },
              ]}
              empty="No hay parqueaderos para comparar."
            />
          </Panel>
        </Stack>
      )}
    </Fetched>
  );
}
