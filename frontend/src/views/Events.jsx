import { useState } from "react";
import { Button, Group, NumberInput, Paper, Select, Stack, Text, TextInput } from "@mantine/core";
import { api } from "../lib/api.js";
import { loadCatalog, label } from "../lib/catalog.js";
import { fmtDate, toIso } from "../lib/format.js";
import { EVENT_TYPES } from "../lib/labels.js";
import { useAsync } from "../hooks/useAsync.js";
import { Async, DataTable, PageHeader, Panel, ShortId } from "../components/ui.jsx";

const EMPTY_FILTERS = { parking_id: "", type: "", start: "", end: "", limit: 100 };

export default function Events({ user }) {
  const catalog = useAsync(() => loadCatalog(user), [user.id]);
  const [draft, setDraft] = useState(EMPTY_FILTERS);
  const [applied, setApplied] = useState(EMPTY_FILTERS);
  const set = (key, value) => setDraft((current) => ({ ...current, [key]: value }));

  return (
    <Stack gap="lg">
      <PageHeader title="Eventos" description="Registro de operaciones: entradas, salidas, reservas y pagos." />
      <Async state={catalog}>
        {(cat) => (
          <>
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
                <Select
                  label="Parqueadero"
                  data={[{ value: "", label: "Todos los parqueaderos" }, ...cat.parkings.map((p) => ({ value: p.id, label: p.name }))]}
                  value={draft.parking_id}
                  onChange={(value) => set("parking_id", value ?? "")}
                  allowDeselect={false}
                  w={220}
                />
                <Select
                  label="Tipo"
                  data={[{ value: "", label: "Todos los tipos" }, ...EVENT_TYPES.map((t) => ({ value: t, label: t }))]}
                  value={draft.type}
                  onChange={(value) => set("type", value ?? "")}
                  allowDeselect={false}
                  w={240}
                />
                <TextInput type="datetime-local" label="Desde" value={draft.start} onChange={(e) => set("start", e.currentTarget.value)} />
                <TextInput type="datetime-local" label="Hasta" value={draft.end} onChange={(e) => set("end", e.currentTarget.value)} />
                <NumberInput label="Máximo" description="Entre 1 y 500" min={1} max={500} allowDecimal={false} value={draft.limit} onChange={(value) => set("limit", value)} w={120} />
                <Button type="submit">Buscar</Button>
              </Group>
            </Paper>
            <Panel title="Eventos">
              <EventList key={JSON.stringify(applied)} catalog={cat} filters={applied} />
            </Panel>
          </>
        )}
      </Async>
    </Stack>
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
            { key: "payload", label: "Detalle", render: (e) => <PayloadSummary payload={e.payload} /> },
          ]}
          empty="No hay eventos para estos filtros."
        />
      )}
    </Async>
  );
}

function PayloadSummary({ payload }) {
  if (!payload || typeof payload !== "object") return "—";
  const text = JSON.stringify(payload);
  return <Text component="code" size="xs" title={text}>{text.length > 80 ? `${text.slice(0, 77)}…` : text}</Text>;
}
