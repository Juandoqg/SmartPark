import { useState } from "react";
import { api } from "../lib/api.js";
import { VEHICLE_TYPES } from "../lib/labels.js";
import { useAsync } from "../hooks/useAsync.js";
import { useAction } from "../hooks/useAction.js";
import { Async, DataTable, Field, ViewHead } from "../components/ui.jsx";

export default function Vehicles({ user }) {
  const list = useAsync(() => api(`/vehicles/user/${user.id}`), [user.id]);
  const [plate, setPlate] = useState("");
  const [type, setType] = useState(VEHICLE_TYPES[0].value);
  const { pending, run } = useAction();

  function submit(event) {
    event.preventDefault();
    run(
      () => api("/vehicles", {
        method: "POST",
        body: { plate: plate.trim() || null, vehicle_type: type, user_id: user.id },
      }),
      "Vehículo registrado",
      list.reload,
    );
  }

  return (
    <>
      <ViewHead title="Mis vehículos" description="Vehículos asociados a tu cuenta." />
      <form className="panel" aria-labelledby="vehicle-form-title" onSubmit={submit}>
        <h2 id="vehicle-form-title">Registrar vehículo</h2>
        <div className="form-grid">
          <Field label="Placa" hint="Carros y motos requieren placa: 5 a 10 letras, números o guiones.">
            <input name="plate" maxLength={10} autoComplete="off" value={plate} onChange={(e) => setPlate(e.target.value)} />
          </Field>
          <Field label="Tipo">
            <select name="vehicle_type" value={type} onChange={(e) => setType(e.target.value)}>
              {VEHICLE_TYPES.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}
            </select>
          </Field>
          <div className="actions">
            <button type="submit" disabled={pending}>Registrar vehículo</button>
          </div>
        </div>
      </form>
      <section className="panel">
        <h2>Vehículos registrados</h2>
        <Async state={list}>
          {(vehicles) => (
            <DataTable
              rows={vehicles}
              columns={[
                { key: "plate", label: "Placa" },
                { key: "vehicle_type", label: "Tipo" },
              ]}
              empty="Aún no tienes vehículos registrados."
            />
          )}
        </Async>
      </section>
    </>
  );
}
