import { useState } from "react";
import { Box, Group, Paper, SimpleGrid, Stack, Text, Tooltip, UnstyledButton } from "@mantine/core";
import { api } from "../lib/api.js";
import { SPACE_COLORS, SPACE_STATUS } from "../lib/labels.js";
import { useAsync } from "../hooks/useAsync.js";
import { Async, DataTable, Kpi, PageHeader, Panel, StatusBadge } from "../components/ui.jsx";

export default function Parkings() {
  const list = useAsync(() => api("/parkings"), []);
  const [selectedId, setSelectedId] = useState(null);

  return (
    <Stack gap="lg">
      <PageHeader title="Parqueaderos" description="Disponibilidad por sede y espacio." />
      <Async state={list}>
        {(parkings) => parkings.length === 0 ? (
          <Text c="dimmed">No hay parqueaderos registrados.</Text>
        ) : (
          <>
            <SimpleGrid cols={{ base: 1, sm: 2, xl: 3 }}>
              {parkings.map((parking) => (
                <UnstyledButton key={parking.id} onClick={() => setSelectedId(parking.id)} aria-pressed={parking.id === selectedId}>
                  <Paper
                    withBorder
                    radius="md"
                    p="md"
                    h="100%"
                    style={{ borderColor: parking.id === selectedId ? "var(--mantine-color-teal-6)" : undefined, borderWidth: 2 }}
                  >
                    <Text fw={600}>{parking.name}</Text>
                    <Text size="sm" c="dimmed">{`${parking.address}, ${parking.city}`}</Text>
                  </Paper>
                </UnstyledButton>
              ))}
            </SimpleGrid>
            {selectedId ? (
              <ParkingDetail key={selectedId} parking={parkings.find((p) => p.id === selectedId)} />
            ) : (
              <Text c="dimmed" ta="center" py="lg">Selecciona un parqueadero para ver su disponibilidad.</Text>
            )}
          </>
        )}
      </Async>
    </Stack>
  );
}

function ParkingDetail({ parking }) {
  const detail = useAsync(async () => {
    const [availability, spaces] = await Promise.all([
      api(`/parkings/${parking.id}/availability`),
      api(`/parkings/${parking.id}/spaces`),
    ]);
    return { availability, spaces };
  }, [parking.id]);

  return (
    <Async state={detail}>
      {({ availability, spaces }) => (
        <Stack gap="md">
          <SimpleGrid cols={{ base: 1, sm: 2 }}>
            <Kpi label={parking.name} value={String(availability.available_count)} hint={`libres de ${spaces.length} espacios`} />
          </SimpleGrid>
          <Panel title="Espacios" actions={<Legend />}>
            <Group gap={6} mb="lg" aria-label="Mapa de espacios">
              {spaces.map((space) => {
                const text = `${space.space_code}: ${SPACE_STATUS[space.status] ?? space.status}`;
                return (
                  <Tooltip key={space.id} label={text} withArrow>
                    <Box
                      role="img"
                      aria-label={text}
                      w={26}
                      h={26}
                      radius="sm"
                      bg={`${SPACE_COLORS[space.status] ?? "gray"}.6`}
                    />
                  </Tooltip>
                );
              })}
            </Group>
            <DataTable
              rows={spaces}
              columns={[
                { key: "space_code", label: "Código" },
                { key: "zone_name", label: "Zona" },
                { key: "allowed_vehicle_types", label: "Vehículos", render: (s) => s.allowed_vehicle_types.join(", ") },
                { key: "status", label: "Estado", render: (s) => <StatusBadge value={s.status} labels={SPACE_STATUS} colors={SPACE_COLORS} /> },
              ]}
              empty="Este parqueadero no tiene espacios."
            />
          </Panel>
        </Stack>
      )}
    </Async>
  );
}

function Legend() {
  return (
    <Group gap="xs">
      {Object.entries(SPACE_STATUS).map(([key, text]) => (
        <StatusBadge key={key} value={key} labels={SPACE_STATUS} colors={SPACE_COLORS} />
      ))}
    </Group>
  );
}
