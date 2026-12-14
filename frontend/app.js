import { api, session } from "./js/api.js";
import { field, h } from "./js/dom.js";
import * as operations from "./js/views/operations.js";
import * as management from "./js/views/management.js";

const MANAGER_ROLES = ["manager", "admin"];
const ROLE_LABELS = { user: "Usuario", manager: "Gestor", admin: "Administrador" };
const ROUTES = [
  { path: "parkings", label: "Parqueaderos", view: operations.parkings },
  { path: "vehicles", label: "Mis vehículos", view: operations.vehicles },
  { path: "reservations", label: "Reservas", view: operations.reservations },
  { path: "sessions", label: "Sesiones", view: operations.sessions },
  { path: "reports", label: "Reportes", view: management.reports, managerOnly: true },
  { path: "alerts", label: "Alertas", view: management.alerts, managerOnly: true },
  { path: "events", label: "Eventos", view: management.events, managerOnly: true },
];

const root = document.getElementById("app");
let currentUser = null;
let mainEl = null;

function showLogin(message) {
  currentUser = null;
  mainEl = null;
  const email = h("input", { type: "email", name: "username", autocomplete: "username", required: true });
  const password = h("input", { type: "password", name: "password", autocomplete: "current-password", required: true });
  const errorArea = h("p", { class: "alert", role: "alert", hidden: !message }, message ?? "");
  const submit = h("button", { type: "submit" }, "Entrar");

  root.replaceChildren(
    h("main", { class: "login" },
      h("section", { class: "login-card", "aria-labelledby": "login-title" },
        h("p", { class: "brand" }, "SmartPark"),
        h("h1", { id: "login-title" }, "Inicia sesión"),
        h("form", {
          onsubmit: async (event) => {
            event.preventDefault();
            submit.disabled = true;
            errorArea.hidden = true;
            try {
              const data = await api("/auth/login", {
                method: "POST",
                form: { username: email.value.trim(), password: password.value },
              });
              session.set(data.access_token);
              await boot();
            } catch (error) {
              errorArea.textContent = error.message;
              errorArea.hidden = false;
              submit.disabled = false;
            }
          },
        },
          field("Correo electrónico", email),
          field("Contraseña", password),
          h("div", { class: "actions" }, submit),
          errorArea,
        ),
      ),
    ),
  );
  email.focus();
}

function showShell(user) {
  const visible = ROUTES.filter((route) => !route.managerOnly || MANAGER_ROLES.includes(user.role));
  const main = h("main", { id: "main", tabindex: "-1" });
  root.replaceChildren(
    h("div", { class: "shell" },
      h("aside", { class: "sidebar" },
        h("p", { class: "brand" }, "Smart", h("span", {}, "Park")),
        h("nav", { class: "nav", "aria-label": "Principal" },
          visible.map((route) => h("a", { href: `#/${route.path}`, "data-path": route.path }, route.label)),
        ),
        h("div", { class: "who" },
          h("strong", {}, user.full_name),
          ROLE_LABELS[user.role] ?? user.role,
        ),
        h("button", { type: "button", onclick: logout }, "Cerrar sesión"),
      ),
      main,
    ),
  );
  return main;
}

function logout() {
  session.clear();
  showLogin();
  history.replaceState(null, "", location.pathname);
}

async function route() {
  if (!currentUser || !mainEl) return;
  const path = location.hash.replace(/^#\/?/, "") || "parkings";
  let current = ROUTES.find((item) => item.path === path);
  if (!current || (current.managerOnly && !MANAGER_ROLES.includes(currentUser.role))) current = ROUTES[0];

  for (const link of root.querySelectorAll(".nav a")) {
    if (link.dataset.path === current.path) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  mainEl.focus();
  await current.view(mainEl, { user: currentUser });
}

async function boot() {
  if (!session.token) return showLogin();
  try {
    currentUser = await api("/auth/me");
  } catch (error) {
    // A 401 already switched to the login screen through the session-expired event.
    if (error.status !== 401) showLogin(error.message);
    return;
  }
  mainEl = showShell(currentUser);
  await route();
}

window.addEventListener("hashchange", route);
window.addEventListener("session-expired", () => showLogin("Tu sesión expiró. Inicia sesión de nuevo."));
boot();
