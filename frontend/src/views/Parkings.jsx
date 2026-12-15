import { useState } from "react";
import { api } from "../lib/api.js";
import { SPACE_STATUS } from "../lib/labels.js";
import { useAsync } from "../hooks/useAsync.js";
import { Async, Badge, DataTable, ViewHead } from "../components/ui.jsx";

const SPACE_COLORS = { available: "#1F9D67", occupied: "#E0662B", reserved: "#6B5BD6", out_of_service: "#7A8594" };

export default function Parkings() {
  const list = useAsync(() => api("/parkings"), []);
  const [selectedId, setSelectedId] = useState(null);

  return (
    <>
      <ViewHead title="Parqueaderos" description="Disponibilidad por sede y espacio." />
      <Async state={list}>
        {(parkings) => parkings.length ? (
          <div className="board">
            <ul className="parking-list" aria-label="Parqueaderos">
              {parkings.map((parking) => (
                <li key={parking.id}>
                  <button
                    type="button"
                    className="parking-item"
                    aria-pressed={parking.id === selectedId}
                    onClick={() => setSelectedId(parking.id)}
                  >
                    <strong>{parking.name}</strong>
                    <span>{parking.address}</span>
                    <span>{parking.city}</span>
                  </button>
                </li>
              ))}
            </ul>
            {selectedId ? (
              <ParkingDetail key={selectedId} parking={parkings.find((p) => p.id === selectedId)} />
            ) : (
              <section className="panel" aria-live="polite">
                <p className="empty">Selecciona un parqueadero para ver su disponibilidad.</p>
              </section>
            )}
          </div>
        ) : (
          <p className="empty">No hay parqueaderos registrados.</p>
        )}
      </Async>
    </>
  );
}

function ParkingDetail({ parking }) {
  const detail = useAsync(async () => {
    const [availability, spaces] = await Promise.all([
      api(`/parkings/${parking.id}/availability`),
      api(`/parkings/${parking.id}/spaces`),
    ]);
    return { availability, spaces };
  }, []);

  return (
    <section className="panel" aria-live="polite">
      <Async state={detail}>
        {({ availability, spaces }) => (
          <>
            <h2>{parking.name}</h2>
            <p>{`${parking.address}, ${parking.city}`}</p>
            <p className="gauge-value">
              {String(availability.available_count)}
              <small>{` libres de ${spaces.length}`}</small>
            </p>
            <div className="segments">
              {spaces.map((space) => {
                const text = `${space.space_code}: ${SPACE_STATUS[space.status] ?? space.status}`;
                return <span key={space.id} className={`segment segment--${space.status}`} title={text} role="img" aria-label={text} />;
              })}
            </div>
            <div className="legend">
              {Object.entries(SPACE_STATUS).map(([key, text]) => (
                <span key={key} style={{ "--c": SPACE_COLORS[key] }}>{text}</span>
              ))}
            </div>
            <h3>Espacios</h3>
            <DataTable
              rows={spaces}
              columns={[
                { key: "space_code", label: "Código" },
                { key: "zone_name", label: "Zona" },
                { key: "allowed_vehicle_types", label: "Vehículos", render: (s) => s.allowed_vehicle_types.join(", ") },
                { key: "status", label: "Estado", render: (s) => <Badge status={s.status} labels={SPACE_STATUS} /> },
              ]}
              empty="Este parqueadero no tiene espacios."
            />
          </>
        )}
      </Async>
    </section>
  );
}
