import { useState } from "react";
import { Button, Group, NumberInput, Paper, Stack } from "@mantine/core";
import { api } from "../lib/api.js";
import { loadCatalog, label } from "../lib/catalog.js";
import { fmtDate } from "../lib/format.js";
import { useAsync } from "../hooks/useAsync.js";
import { Async, DataTable, PageHeader, Panel, ShortId } from "../components/ui.jsx";

export default function Alerts({ user }) {
  const catalog = useAsync(() => loadCatalog(user), [user.id]);
  const [draft, setDraft] = useState({ within: 30, over: 240 });
  const [applied, setApplied] = useState(draft);

  return (
    <Stack gap="lg">
      <PageHeader title="Alertas" description="Reservas por vencer y estancias prolongadas." />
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
        <Group align="flex-end" wrap="wrap">
          <NumberInput
            label="Vencen en los próximos (min)"
            min={1}
            max={10080}
            allowDecimal={false}
            value={draft.within}
            onChange={(value) => setDraft({ ...draft, within: value })}
            w={240}
          />
          <NumberInput
            label="Estancias de más de (min)"
            min={1}
            max={100000}
            allowDecimal={false}
            value={draft.over}
            onChange={(value) => setDraft({ ...draft, over: value })}
            w={240}
          />
          <Button type="submit">Actualizar</Button>
        </Group>
      </Paper>
      <Async state={catalog}>
        {(cat) => <AlertResults key={JSON.stringify(applied)} catalog={cat} applied={applied} />}
      </Async>
    </Stack>
  );
}

function AlertResults({ catalog, applied }) {
  const expiring = useAsync(() => api("/alerts/reservations-expiring", { query: { within_minutes: applied.within } }), []);
  const long = useAsync(() => api("/alerts/long-sessions", { query: { over_minutes: applied.over } }), []);

  return (
    <>
      <Panel title="Reservas por vencer">
        <Async state={expiring}>
          {(rows) => (
            <DataTable
              rows={rows}
              columns={[
                { key: "reservation_id", label: "Reserva", render: (r) => <ShortId id={r.reservation_id} /> },
                { key: "parking_id", label: "Parqueadero", render: (r) => label(catalog.parkingName, r.parking_id) },
                { key: "space_id", label: "Espacio", render: (r) => label(catalog.spaceCode, r.space_id) },
                { key: "confirm_deadline", label: "Confirmar antes de", render: (r) => fmtDate(r.confirm_deadline) },
                { key: "minutes_remaining", label: "Minutos restantes", numeric: true },
              ]}
              empty="No hay reservas por vencer en esa ventana."
            />
          )}
        </Async>
      </Panel>
      <Panel title="Estancias prolongadas">
        <Async state={long}>
          {(rows) => (
            <DataTable
              rows={rows}
              columns={[
                { key: "session_id", label: "Sesión", render: (s) => <ShortId id={s.session_id} /> },
                { key: "parking_id", label: "Parqueadero", render: (s) => label(catalog.parkingName, s.parking_id) },
                { key: "space_id", label: "Espacio", render: (s) => label(catalog.spaceCode, s.space_id) },
                { key: "vehicle_id", label: "Vehículo", render: (s) => label(catalog.vehiclePlate, s.vehicle_id) },
                { key: "entry_at", label: "Entrada", render: (s) => fmtDate(s.entry_at) },
                { key: "duration_minutes", label: "Duración (min)", numeric: true },
              ]}
              empty="No hay estancias que superen ese tiempo."
            />
          )}
        </Async>
      </Panel>
    </>
  );
}
