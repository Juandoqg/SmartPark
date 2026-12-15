import { useState } from "react";
import { Group, Select, SimpleGrid, Stack } from "@mantine/core";
import { api } from "../lib/api.js";
import { loadCatalog } from "../lib/catalog.js";
import { fmtMoney, fmtNumber, todayRange } from "../lib/format.js";
import { MANAGER_ROLES } from "../lib/labels.js";
import { useAsync } from "../hooks/useAsync.js";
import { Async, Kpi, PageHeader, Panel } from "../components/ui.jsx";
import { OccupancyChart } from "../components/charts.jsx";

export default function Dashboard({ user }) {
  const isManager = MANAGER_ROLES.includes(user.role);
  const state = useAsync(async () => {
    const [catalog, activeSessions, revenue] = await Promise.all([
      loadCatalog(user),
      api("/sessions", { query: { status: "active" } }),
      isManager ? api("/reports/revenue", { query: todayRange() }) : null,
    ]);
    return { catalog, activeSessions, revenue };
  }, [user.id]);

  return (
    <Stack gap="lg">
      <PageHeader title={`Hola, ${user.full_name.split(" ")[0]}`} description="Estado de los parqueaderos ahora mismo." />
      <Async state={state}>
        {({ catalog, activeSessions, revenue }) => {
          const count = (status) => catalog.spaces.filter((space) => space.status === status).length;
          const todayRevenue = revenue ? revenueByCurrency(revenue) : [];
          return (
            <>
              <SimpleGrid cols={{ base: 2, sm: 3, lg: isManager ? 5 : 4 }}>
                <Kpi label="Espacios disponibles" value={fmtNumber(count("available"))} hint={`de ${fmtNumber(catalog.spaces.length)} espacios`} />
                <Kpi label="Espacios ocupados" value={fmtNumber(count("occupied"))} color="orange" />
                <Kpi label="Espacios reservados" value={fmtNumber(count("reserved"))} color="violet" />
                <Kpi label="Sesiones activas" value={fmtNumber(activeSessions.length)} color="blue" />
                {isManager ? (
                  <Kpi
                    label="Ingresos de hoy"
                    value={todayRevenue.length ? todayRevenue.map(({ currency, total }) => fmtMoney(total, currency)).join(" · ") : fmtMoney(0, "COP")}
                    hint="Todas las sedes, por moneda"
                  />
                ) : null}
              </SimpleGrid>
              {isManager ? <OccupancyPanel parkings={catalog.parkings} /> : null}
            </>
          );
        }}
      </Async>
    </Stack>
  );
}

// Sums revenue rows per currency; amounts in different currencies are never added together.
function revenueByCurrency(rows) {
  const totals = new Map();
  for (const row of rows) {
    totals.set(row.currency, (totals.get(row.currency) ?? 0) + Number(row.revenue));
  }
  return [...totals].map(([currency, total]) => ({ currency, total }));
}

function OccupancyPanel({ parkings }) {
  const [parkingId, setParkingId] = useState("");
  const options = [{ value: "", label: "Todos los parqueaderos" }, ...parkings.map((p) => ({ value: p.id, label: p.name }))];
  return (
    <Panel
      title="Ocupación en las últimas 24 horas"
      description="Porcentaje de espacios en servicio ocupados, por hora local."
      actions={<Group><Select data={options} value={parkingId} onChange={(value) => setParkingId(value ?? "")} allowDeselect={false} w={240} aria-label="Parqueadero" /></Group>}
    >
      <OccupancyChart parkingId={parkingId} bucket="hour" />
    </Panel>
  );
}
