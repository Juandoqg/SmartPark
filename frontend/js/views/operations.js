import { api } from "../api.js";
import { loadCatalog, label, SPACE_STATUS, VEHICLE_TYPES } from "../catalog.js";
import {
  badge, field, fmtDate, fmtMoney, h, heading, loading, localDateTime, newKey,
  runAction, select, showError, table, toIso,
} from "../dom.js";

const RESERVATION_STATUS = {
  pending: "Pendiente",
  confirmed: "Confirmada",
  cancelled: "Cancelada",
  expired: "Vencida",
  completed: "Completada",
};
const SESSION_STATUS = { active: "Activa", completed: "Completada" };
const PAYMENT_STATUS = { paid: "Pagado", pending: "Pendiente" };
const PAYMENT_METHODS = [
  { value: "cash", label: "Efectivo" },
  { value: "card", label: "Tarjeta" },
  { value: "transfer", label: "Transferencia" },
];
const SPACE_COLORS = { available: "#1F9D67", occupied: "#E0662B", reserved: "#6B5BD6", out_of_service: "#7A8594" };

// ---------- Parqueaderos ----------

export async function parkings(main) {
  const intro = heading("Parqueaderos", "Disponibilidad por sede y espacio.");
  main.replaceChildren(intro, loading());
  try {
    const list = await api("/parkings");
    const detail = h("section", { class: "panel", "aria-live": "polite" }, h("p", { class: "empty" }, "Selecciona un parqueadero para ver su disponibilidad."));
    const buttons = [];
    const items = list.map((parking) => {
      const button = h(
        "button",
        { type: "button", class: "parking-item", "aria-pressed": "false" },
        h("strong", {}, parking.name),
        h("span", {}, parking.address),
        h("span", {}, parking.city),
      );
      button.addEventListener("click", async () => {
        buttons.forEach((other) => other.setAttribute("aria-pressed", "false"));
        button.setAttribute("aria-pressed", "true");
        detail.replaceChildren(loading());
        try {
          detail.replaceChildren(...(await parkingDetail(parking)));
        } catch (error) {
          detail.replaceChildren(h("p", { class: "alert", role: "alert" }, error.message));
        }
      });
      buttons.push(button);
      return h("li", {}, button);
    });

    main.replaceChildren(
      intro,
      list.length
        ? h("div", { class: "board" }, h("ul", { class: "parking-list", "aria-label": "Parqueaderos" }, items), detail)
        : h("p", { class: "empty" }, "No hay parqueaderos registrados."),
    );
  } catch (error) {
    showError(main, error);
  }
}

async function parkingDetail(parking) {
  const [availability, spaces] = await Promise.all([
    api(`/parkings/${parking.id}/availability`),
    api(`/parkings/${parking.id}/spaces`),
  ]);
  return [
    h("h2", {}, parking.name),
    h("p", {}, `${parking.address}, ${parking.city}`),
    h("p", { class: "gauge-value" },
      String(availability.available_count),
      h("small", {}, ` libres de ${spaces.length}`),
    ),
    h("div", { class: "segments" }, spaces.map((space) =>
      h("span", {
        class: `segment segment--${space.status}`,
        title: `${space.space_code}: ${SPACE_STATUS[space.status] ?? space.status}`,
        role: "img",
        "aria-label": `${space.space_code}: ${SPACE_STATUS[space.status] ?? space.status}`,
      }),
    )),
    h("div", { class: "legend" }, Object.entries(SPACE_STATUS).map(([key, text]) =>
      h("span", { style: `--c: ${SPACE_COLORS[key]}` }, text),
    )),
    h("h3", {}, "Espacios"),
    table(spaces, {
      columns: [
        { key: "space_code", label: "Código" },
        { key: "zone_name", label: "Zona" },
        { key: "allowed_vehicle_types", label: "Vehículos", render: (s) => s.allowed_vehicle_types.join(", ") },
        { key: "status", label: "Estado", render: (s) => badge(s.status, SPACE_STATUS) },
      ],
      empty: "Este parqueadero no tiene espacios.",
    }),
  ];
}

// ---------- Mis vehículos ----------

export async function vehicles(main, { user }) {
  const intro = heading("Mis vehículos", "Vehículos asociados a tu cuenta.");
  main.replaceChildren(intro, loading());
  try {
    const list = await api(`/vehicles/user/${user.id}`);
    const plate = h("input", { name: "plate", maxlength: "10", autocomplete: "off", "aria-describedby": "plate-hint" });
    const type = select(VEHICLE_TYPES, { name: "vehicle_type" });
    const submit = h("button", { type: "submit" }, "Registrar vehículo");
    const form = h(
      "form",
      {
        class: "panel",
        "aria-labelledby": "vehicle-form-title",
        onsubmit: (event) => {
          event.preventDefault();
          runAction(
            submit,
            () => api("/vehicles", {
              method: "POST",
              body: { plate: plate.value.trim() || null, vehicle_type: type.value, user_id: user.id },
            }),
            "Vehículo registrado",
            () => vehicles(main, { user }),
          );
        },
      },
      h("h2", { id: "vehicle-form-title" }, "Registrar vehículo"),
      h("div", { class: "form-grid" },
        field("Placa", plate, "Carros y motos requieren placa: 5 a 10 letras, números o guiones."),
        field("Tipo", type),
        h("div", { class: "actions" }, submit),
      ),
    );
    main.replaceChildren(
      intro,
      form,
      h("section", { class: "panel" },
        h("h2", {}, "Vehículos registrados"),
        table(list, {
          columns: [
            { key: "plate", label: "Placa" },
            { key: "vehicle_type", label: "Tipo" },
          ],
          empty: "Aún no tienes vehículos registrados.",
        }),
      ),
    );
  } catch (error) {
    showError(main, error);
  }
}

// ---------- Shared form selects: space and tariff follow the parking ----------

function parkingScopedSelects(catalog, vehicleItems) {
  const parking = select(catalog.parkings.map((p) => ({ value: p.id, label: p.name })), { name: "parking_id", required: true });
  const space = select([], { name: "space_id", required: true });
  const tariff = select([], { name: "tariff_id", required: true });
  const vehicle = select(vehicleItems, { name: "vehicle_id", required: true, disabled: vehicleItems.length === 0 });

  const fill = () => {
    const spaces = catalog.spaces.filter((s) => s.parking_id === parking.value && s.status !== "out_of_service");
    const tariffs = catalog.tariffs.filter((t) => t.parking_id === parking.value);
    space.replaceChildren(...select(spaces.map((s) => ({ value: s.id, label: `${s.space_code} (${SPACE_STATUS[s.status]})` }))).children);
    tariff.replaceChildren(...select(tariffs.map((t) => ({ value: t.id, label: `${t.name}: ${fmtMoney(t.hourly_rate, t.currency)} por hora` }))).children);
  };
  parking.addEventListener("change", fill);
  fill();
  return { parking, space, tariff, vehicle };
}

function vehicleOptions(catalog) {
  return catalog.vehicles.map((v) => ({ value: v.id, label: `${v.plate ?? "Sin placa"} (${v.vehicle_type})` }));
}

function vehicleNotice(catalog) {
  if (catalog.vehicleError) return h("p", { class: "alert", role: "alert" }, `No se pueden cargar tus vehículos: ${catalog.vehicleError}`);
  if (catalog.vehicles.length === 0) return h("p", { class: "hint" }, "No tienes vehículos registrados. Regístralo en Mis vehículos.");
  return null;
}

// ---------- Reservas ----------

export async function reservations(main, { user }) {
  const intro = heading("Reservas", "Reserva un espacio y confirma tu llegada.");
  main.replaceChildren(intro, loading());
  try {
    const [catalog, list] = await Promise.all([loadCatalog(user), api("/reservations")]);
    main.replaceChildren(
      intro,
      reservationForm(main, user, catalog),
      h("section", { class: "panel" },
        h("h2", {}, "Mis reservas"),
        table(list, {
          columns: [
            { key: "parking_id", label: "Parqueadero", render: (r) => label(catalog.parkingName, r.parking_id) },
            { key: "space_id", label: "Espacio", render: (r) => label(catalog.spaceCode, r.space_id) },
            { key: "vehicle_id", label: "Vehículo", render: (r) => label(catalog.vehiclePlate, r.vehicle_id) },
            { key: "starts_at", label: "Inicio", render: (r) => fmtDate(r.starts_at) },
            { key: "ends_at", label: "Fin", render: (r) => fmtDate(r.ends_at) },
            { key: "status", label: "Estado", render: (r) => badge(r.status, RESERVATION_STATUS) },
            { key: "actions", label: "Acciones", render: (r) => reservationActions(main, user, r) },
          ],
          empty: "No tienes reservas.",
        }),
      ),
    );
  } catch (error) {
    showError(main, error);
  }
}

function reservationForm(main, user, catalog) {
  const { parking, space, tariff, vehicle } = parkingScopedSelects(catalog, vehicleOptions(catalog));
  const starts = h("input", { type: "datetime-local", name: "starts_at", required: true, value: localDateTime(60) });
  const ends = h("input", { type: "datetime-local", name: "ends_at", required: true, value: localDateTime(180) });
  const submit = h("button", { type: "submit", disabled: catalog.vehicles.length === 0 || null }, "Reservar");

  return h(
    "form",
    {
      class: "panel",
      "aria-labelledby": "reservation-form-title",
      onsubmit: (event) => {
        event.preventDefault();
        runAction(
          submit,
          () => api("/reservations", {
            method: "POST",
            body: {
              space_id: space.value,
              vehicle_id: vehicle.value,
              tariff_id: tariff.value,
              starts_at: toIso(starts.value),
              ends_at: toIso(ends.value),
              idempotency_key: newKey(),
            },
          }),
          "Reserva creada",
          () => reservations(main, { user }),
        );
      },
    },
    h("h2", { id: "reservation-form-title" }, "Nueva reserva"),
    vehicleNotice(catalog),
    h("div", { class: "form-grid" },
      field("Parqueadero", parking),
      field("Espacio", space),
      field("Vehículo", vehicle),
      field("Tarifa", tariff),
      field("Inicio", starts),
      field("Fin", ends),
      h("div", { class: "actions" }, submit),
    ),
  );
}

function reservationActions(main, user, reservation) {
  const reload = () => reservations(main, { user });
  const buttons = [];
  if (reservation.status === "pending") {
    const confirm = h("button", { type: "button", class: "small" }, "Confirmar");
    confirm.addEventListener("click", () =>
      runAction(confirm, () => api(`/reservations/${reservation.id}/confirm`, { method: "POST" }), "Reserva confirmada", reload),
    );
    buttons.push(confirm);
  }
  if (["pending", "confirmed"].includes(reservation.status)) {
    const cancel = h("button", { type: "button", class: "small danger" }, "Cancelar");
    cancel.addEventListener("click", () =>
      runAction(cancel, () => api(`/reservations/${reservation.id}/cancel`, { method: "POST" }), "Reserva cancelada", reload),
    );
    buttons.push(cancel);
  }
  return h("div", { class: "actions" }, buttons.length ? buttons : h("span", { class: "hint" }, "Sin acciones"));
}

// ---------- Sesiones ----------

export async function sessions(main, { user }) {
  const intro = heading("Sesiones", "Entradas, salidas y cobros de estancias.");
  main.replaceChildren(intro, loading());
  try {
    const catalog = await loadCatalog(user);
    const paymentArea = h("div", { "aria-live": "polite" });
    const listArea = h("div");
    let filters = {};
    const refresh = async (next) => {
      if (next) filters = next;
      await refreshSessionList(listArea, paymentArea, catalog, () => refresh(), filters);
    };

    main.replaceChildren(
      intro,
      sessionEntryForm(main, user, catalog),
      h("section", { class: "panel" },
        h("h2", {}, "Sesiones registradas"),
        sessionFilters(catalog, refresh),
        listArea,
        paymentArea,
      ),
    );
    await refresh();
  } catch (error) {
    showError(main, error);
  }
}

function sessionFilters(catalog, onFilter) {
  const parkingFilter = select(
    [{ value: "", label: "Todos" }, ...catalog.parkings.map((p) => ({ value: p.id, label: p.name }))],
    { name: "parking_id", "aria-label": "Filtrar por parqueadero" },
  );
  const statusFilter = select(
    [{ value: "", label: "Todas" }, { value: "active", label: "Activas" }, { value: "completed", label: "Completadas" }],
    { name: "status", "aria-label": "Filtrar por estado" },
  );
  return h(
    "form",
    {
      class: "form-grid",
      onsubmit: (event) => {
        event.preventDefault();
        onFilter({ parking_id: parkingFilter.value, status: statusFilter.value });
      },
    },
    field("Parqueadero", parkingFilter),
    field("Estado", statusFilter),
    h("div", { class: "actions" }, h("button", { type: "submit", class: "secondary" }, "Aplicar filtros")),
  );
}

async function refreshSessionList(listArea, paymentArea, catalog, reloadAll, filters) {
  const list = await api("/sessions", { query: filters });
  paymentArea.replaceChildren();
  listArea.replaceChildren(
    table(list, {
      columns: [
        { key: "parking_id", label: "Parqueadero", render: (s) => label(catalog.parkingName, s.parking_id) },
        { key: "space_id", label: "Espacio", render: (s) => label(catalog.spaceCode, s.space_id) },
        { key: "vehicle_id", label: "Vehículo", render: (s) => label(catalog.vehiclePlate, s.vehicle_id) },
        { key: "entry_at", label: "Entrada", render: (s) => fmtDate(s.entry_at) },
        { key: "exit_at", label: "Salida", render: (s) => fmtDate(s.exit_at) },
        { key: "total_amount", label: "Total", numeric: true, render: (s) => fmtMoney(s.total_amount, s.tariff_snapshot?.currency) },
        { key: "status", label: "Estado", render: (s) => badge(s.status, SESSION_STATUS) },
        { key: "payment_status", label: "Pago", render: (s) => badge(s.payment_status, PAYMENT_STATUS) },
        { key: "actions", label: "Acciones", render: (s) => sessionActions(s, paymentArea, reloadAll) },
      ],
      empty: "No hay sesiones para estos filtros.",
    }),
  );
}

function sessionEntryForm(main, user, catalog) {
  const { parking, space, tariff, vehicle } = parkingScopedSelects(catalog, vehicleOptions(catalog));
  const submit = h("button", { type: "submit", disabled: catalog.vehicles.length === 0 || null }, "Registrar entrada");

  return h(
    "form",
    {
      class: "panel",
      "aria-labelledby": "entry-form-title",
      onsubmit: (event) => {
        event.preventDefault();
        runAction(
          submit,
          () => api("/sessions/entry", {
            method: "POST",
            body: {
              parking_id: parking.value,
              space_id: space.value,
              vehicle_id: vehicle.value,
              tariff_id: tariff.value,
              idempotency_key: newKey(),
            },
          }),
          "Entrada registrada",
          () => sessions(main, { user }),
        );
      },
    },
    h("h2", { id: "entry-form-title" }, "Registrar entrada"),
    vehicleNotice(catalog),
    h("div", { class: "form-grid" },
      field("Parqueadero", parking),
      field("Espacio", space),
      field("Vehículo", vehicle),
      field("Tarifa", tariff),
      h("div", { class: "actions" }, submit),
    ),
  );
}

function sessionActions(session, paymentArea, reloadAll) {
  const buttons = [];
  if (session.status === "active") {
    const exit = h("button", { type: "button", class: "small" }, "Registrar salida");
    exit.addEventListener("click", () =>
      runAction(exit, () => api(`/sessions/${session.id}/exit`, { method: "POST" }), "Salida registrada", reloadAll),
    );
    buttons.push(exit);
  }
  const payments = h("button", { type: "button", class: "small secondary" }, "Pagos");
  payments.addEventListener("click", () => showPayments(paymentArea, session, reloadAll));
  buttons.push(payments);
  return h("div", { class: "actions" }, buttons);
}

async function showPayments(area, session, reloadAll) {
  area.replaceChildren(h("section", { class: "panel" }, h("h2", {}, "Pagos de la sesión"), loading()));
  try {
    const payments = await api(`/sessions/${session.id}/payments`);
    const canPay = session.status === "completed" && session.payment_status !== "paid";
    const method = select(PAYMENT_METHODS, { name: "method", "aria-label": "Método de pago" });
    const submit = h("button", { type: "submit" }, "Registrar pago");
    const form = canPay
      ? h(
          "form",
          {
            class: "form-grid",
            onsubmit: (event) => {
              event.preventDefault();
              runAction(
                submit,
                () => api(`/sessions/${session.id}/payments`, {
                  method: "POST",
                  body: { method: method.value, idempotency_key: newKey() },
                }),
                "Pago registrado",
                async () => {
                  area.replaceChildren();
                  await reloadAll();
                },
              );
            },
          },
          field("Método", method),
          h("div", { class: "actions" }, submit),
        )
      : h("p", { class: "hint" },
          session.status === "active"
            ? "La sesión sigue activa: registra la salida antes de cobrar."
            : "Esta sesión ya está pagada.",
        );

    area.replaceChildren(
      h("section", { class: "panel" },
        h("h2", {}, "Pagos de la sesión"),
        table(payments, {
          columns: [
            { key: "created_at", label: "Fecha", render: (p) => fmtDate(p.created_at) },
            { key: "method", label: "Método", render: (p) => PAYMENT_METHODS.find((m) => m.value === p.method)?.label ?? p.method },
            { key: "amount", label: "Monto", numeric: true, render: (p) => fmtMoney(p.amount) },
            { key: "status", label: "Estado", render: (p) => badge(p.status, PAYMENT_STATUS) },
          ],
          empty: "Aún no hay pagos registrados.",
        }),
        form,
      ),
    );
  } catch (error) {
    area.replaceChildren(h("p", { class: "alert", role: "alert" }, error.message));
  }
}
