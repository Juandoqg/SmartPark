import { useState } from "react";
import { niceCeil } from "../lib/format.js";

// Hand-rolled SVG charts. Colours come from CSS tokens (see styles.css), each
// chart has an aria-label, and every chart is paired with a table by the caller.

const W = 720;
const H = 260;
const PAD = { top: 16, right: 16, bottom: 36, left: 56 };
const PLOT_W = W - PAD.left - PAD.right;
const PLOT_H = H - PAD.top - PAD.bottom;
const BASE = PAD.top + PLOT_H;

function gridTicks(top, formatY) {
  return [0, 0.25, 0.5, 0.75, 1].map((fraction) => {
    const value = fraction * top;
    const y = BASE - (value / top) * PLOT_H;
    return (
      <g key={fraction}>
        <line x1={PAD.left} x2={W - PAD.right} y1={y} y2={y} className="chart-grid" />
        <text x={PAD.left - 8} y={y} textAnchor="end" dominantBaseline="middle" className="chart-tick">
          {formatY(value)}
        </text>
      </g>
    );
  });
}

// Line (or area) over an ordered series, with a crosshair and tooltip on hover.
// points: [{ label, value }] where label is already formatted for the axis.
export function LineChart({ points, formatY, yMax, area = false, ariaLabel }) {
  const [hover, setHover] = useState(null);
  const n = points.length;
  const top = yMax ?? niceCeil(Math.max(0, ...points.map((p) => p.value)));
  const x = (i) => PAD.left + (n <= 1 ? PLOT_W / 2 : (i * PLOT_W) / (n - 1));
  const y = (value) => BASE - (value / top) * PLOT_H;
  const line = points.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p.value).toFixed(1)}`).join(" ");
  const areaPath = n ? `${line} L${x(n - 1).toFixed(1)},${BASE} L${x(0).toFixed(1)},${BASE} Z` : "";
  const step = Math.max(1, Math.ceil(n / 8));

  function handleMove(event) {
    if (!n) return;
    const rect = event.currentTarget.getBoundingClientRect();
    const px = ((event.clientX - rect.left) / rect.width) * W;
    const index = Math.round(((px - PAD.left) / PLOT_W) * (n - 1));
    setHover(Math.min(n - 1, Math.max(0, index)));
  }

  const active = hover === null ? null : points[hover];

  return (
    <div className="chart">
      <svg
        viewBox={`0 0 ${W} ${H}`}
        role="img"
        aria-label={ariaLabel}
        onMouseMove={handleMove}
        onMouseLeave={() => setHover(null)}
      >
        {gridTicks(top, formatY)}
        {points.map((p, i) => (i % step === 0 ? (
          <text key={i} x={x(i)} y={BASE + 20} textAnchor="middle" className="chart-tick">{p.label}</text>
        ) : null))}
        {area && areaPath ? <path d={areaPath} className="chart-area" /> : null}
        <path d={line} className="chart-line" />
        {active ? (
          <>
            <line x1={x(hover)} x2={x(hover)} y1={PAD.top} y2={BASE} className="chart-cursor" />
            <circle cx={x(hover)} cy={y(active.value)} r={4.5} className="chart-dot" />
          </>
        ) : null}
      </svg>
      {active ? (
        <div className="chart-tip" style={{ left: `${(x(hover) / W) * 100}%` }}>
          <strong>{active.label}</strong>
          {formatY(active.value)}
        </div>
      ) : null}
    </div>
  );
}

// Vertical bars with a direct value label on each bar. items: [{ label, value }].
export function BarChart({ items, formatValue, ariaLabel, yMax }) {
  const top = yMax ?? niceCeil(Math.max(0, ...items.map((item) => item.value)));
  const slot = PLOT_W / Math.max(1, items.length);
  const barWidth = Math.min(72, slot * 0.6);

  return (
    <div className="chart">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={ariaLabel}>
        {gridTicks(top, formatValue)}
        {items.map((item, i) => {
          const cx = PAD.left + slot * (i + 0.5);
          const height = (item.value / top) * PLOT_H;
          const short = item.label.length > 16 ? `${item.label.slice(0, 15)}…` : item.label;
          return (
            <g key={`${item.label}-${i}`}>
              <rect x={cx - barWidth / 2} y={BASE - height} width={barWidth} height={height} rx={2} className="chart-bar">
                <title>{`${item.label}: ${formatValue(item.value)}`}</title>
              </rect>
              <text x={cx} y={BASE - height - 6} textAnchor="middle" className="chart-value">{formatValue(item.value)}</text>
              <text x={cx} y={BASE + 20} textAnchor="middle" className="chart-tick">{short}</text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}

// 7 x 24 grid of counts (rows: weekday, columns: hour). cells: Map "day-hour" -> count
// where day is ISO 1..7. Intensity is the count relative to the maximum.
export function Heatmap({ cells, days, describe }) {
  const max = Math.max(1, ...cells.values());
  const grid = [<span key="corner" />, ...Array.from({ length: 24 }, (_, hour) => (
    <span key={`h${hour}`} className="h-hour" aria-hidden="true">{hour % 3 === 0 ? String(hour) : ""}</span>
  ))];

  days.forEach((day, index) => {
    grid.push(<span key={`l${index}`} className="h-label">{day.slice(0, 3)}</span>);
    for (let hour = 0; hour < 24; hour += 1) {
      const count = cells.get(`${index + 1}-${hour}`) ?? 0;
      const text = describe(day, hour, count);
      grid.push(
        <span
          key={`${index}-${hour}`}
          className="heat"
          style={{ "--heat": count / max }}
          role="img"
          title={text}
          aria-label={text}
        />,
      );
    }
  });

  return (
    <div>
      <div className="heatmap">{grid}</div>
      <div className="heat-legend">
        Menos
        <i aria-hidden="true" />
        Más
      </div>
    </div>
  );
}
