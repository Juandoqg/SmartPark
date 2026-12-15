import { Fragment } from "react";
import { AreaChart, BarChart } from "@mantine/charts";
import { Box, Text, Tooltip } from "@mantine/core";
import { api } from "../lib/api.js";
import { useAsync } from "../hooks/useAsync.js";
import { fmtBucket } from "../lib/format.js";
import { DAYS } from "../lib/labels.js";
import { Async } from "./ui.jsx";

const HOURS = Array.from({ length: 24 }, (_, hour) => hour);
const pad = (n) => String(n).padStart(2, "0");

// Occupancy (%) over time, one line; fetches its own data so reports and the dashboard share it.
export function OccupancyChart({ parkingId = "", start, end, bucket = "hour" }) {
  const state = useAsync(
    () => api("/reports/occupancy-timeline", { query: { parking_id: parkingId, start, end, bucket } }),
    [parkingId, start, end, bucket],
  );

  return (
    <Async state={state}>
      {(items) => items.length === 0 ? (
        <Text c="dimmed" ta="center" py="lg">Sin datos en este rango.</Text>
      ) : (
        <AreaChart
          h={260}
          data={items.map((item) => ({ intervalo: fmtBucket(item.bucket_start, bucket), ocupacion: item.occupancy_rate }))}
          dataKey="intervalo"
          series={[{ name: "ocupacion", color: "teal.6" }]}
          curveType="monotone"
          withGradient
          yAxisProps={{ domain: [0, 100] }}
          valueFormatter={(value) => `${value} %`}
        />
      )}
    </Async>
  );
}

// Sessions per weekday and UTC hour. One hue, opacity = share of the busiest cell.
// The table next to it lists the exact values.
export function PeakHoursHeatmap({ items }) {
  const counts = new Map(items.map((item) => [`${item.day_of_week}-${item.hour}`, item.sessions_count]));
  const max = Math.max(1, ...items.map((item) => item.sessions_count));

  return (
    <Box style={{ overflowX: "auto" }}>
      <Box style={{ display: "grid", gridTemplateColumns: "84px repeat(24, minmax(24px, 1fr))", gap: 4, minWidth: 720 }}>
        <span />
        {HOURS.map((hour) => (
          <Text key={hour} size="xs" c="dimmed" ta="center">{pad(hour)}</Text>
        ))}
        {DAYS.map((day, index) => (
          <Fragment key={day}>
            <Text size="sm" c="dimmed" style={{ alignSelf: "center" }}>{day}</Text>
            {HOURS.map((hour) => {
              const count = counts.get(`${index + 1}-${hour}`) ?? 0;
              const label = `${day} ${pad(hour)}:00 UTC: ${count} sesiones`;
              return (
                <Tooltip key={hour} label={label} withArrow>
                  <Box
                    role="img"
                    aria-label={label}
                    h={28}
                    style={{
                      borderRadius: 4,
                      background: count ? "var(--mantine-color-teal-6)" : "var(--mantine-color-default-border)",
                      opacity: count ? 0.15 + 0.85 * (count / max) : 1,
                    }}
                  />
                </Tooltip>
              );
            })}
          </Fragment>
        ))}
      </Box>
    </Box>
  );
}

// One bar per parking; `value` is already numeric.
export function ParkingBars({ rows, dataKey, label, formatValue, yMax }) {
  return (
    <BarChart
      h={260}
      data={rows.map((row) => ({ parque: row.parking_name ?? "Sin nombre", [label]: Number(row[dataKey]) }))}
      dataKey="parque"
      series={[{ name: label, color: "teal.6" }]}
      valueFormatter={formatValue}
      yAxisProps={yMax ? { domain: [0, yMax] } : undefined}
    />
  );
}
