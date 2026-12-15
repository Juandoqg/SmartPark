import { useCallback, useEffect, useState } from "react";
import { api, session } from "./lib/api.js";
import { MANAGER_ROLES, ROLE_LABELS } from "./lib/labels.js";
import { NotifyContext } from "./lib/notify.js";
import { Login } from "./views/Login.jsx";
import Parkings from "./views/Parkings.jsx";
import Vehicles from "./views/Vehicles.jsx";
import Reservations from "./views/Reservations.jsx";
import Sessions from "./views/Sessions.jsx";
import Reports from "./views/Reports.jsx";
import Alerts from "./views/Alerts.jsx";
import Events from "./views/Events.jsx";

const ROUTES = [
  { path: "parkings", label: "Parqueaderos", View: Parkings },
  { path: "vehicles", label: "Mis vehículos", View: Vehicles },
  { path: "reservations", label: "Reservas", View: Reservations },
  { path: "sessions", label: "Sesiones", View: Sessions },
  { path: "reports", label: "Reportes", View: Reports, managerOnly: true },
  { path: "alerts", label: "Alertas", View: Alerts, managerOnly: true },
  { path: "events", label: "Eventos", View: Events, managerOnly: true },
];

const SESSION_EXPIRED = "Tu sesión expiró. Inicia sesión de nuevo.";

function currentPath() {
  return location.hash.replace(/^#\/?/, "") || "parkings";
}

export default function App() {
  const [status, setStatus] = useState("booting"); // booting | login | ready
  const [user, setUser] = useState(null);
  const [notice, setNotice] = useState("");
  const [path, setPath] = useState(currentPath);
  const [toast, setToast] = useState(null);

  const notify = useCallback((message, tone = "ok") => setToast({ message, tone, id: Date.now() }), []);

  useEffect(() => {
    if (!toast) return undefined;
    const timer = setTimeout(() => setToast(null), 4000);
    return () => clearTimeout(timer);
  }, [toast]);

  const showLogin = useCallback((message = "") => {
    setUser(null);
    setNotice(message);
    setStatus("login");
  }, []);

  const boot = useCallback(async () => {
    if (!session.token) return showLogin();
    try {
      setUser(await api("/auth/me"));
      setStatus("ready");
    } catch (error) {
      // A 401 already switched to the login screen through the session-expired event.
      if (error.status !== 401) showLogin(error.message);
    }
  }, [showLogin]);

  useEffect(() => {
    boot();
    const onHash = () => setPath(currentPath());
    const onExpired = () => showLogin(SESSION_EXPIRED);
    window.addEventListener("hashchange", onHash);
    window.addEventListener("session-expired", onExpired);
    return () => {
      window.removeEventListener("hashchange", onHash);
      window.removeEventListener("session-expired", onExpired);
    };
  }, [boot, showLogin]);

  function logout() {
    session.clear();
    history.replaceState(null, "", location.pathname);
    showLogin();
  }

  const visible = ROUTES.filter((route) => !route.managerOnly || MANAGER_ROLES.includes(user?.role));
  let current = ROUTES.find((route) => route.path === path);
  if (!current || !visible.includes(current)) current = visible[0];

  let screen;
  if (status === "booting") {
    screen = <p className="loading" role="status">Cargando…</p>;
  } else if (status === "login") {
    screen = <Login notice={notice} onLogin={boot} />;
  } else {
    const { View } = current;
    screen = (
      <div className="shell">
        <aside className="sidebar">
          <p className="brand">Smart<span>Park</span></p>
          <nav className="nav" aria-label="Principal">
            {visible.map((route) => (
              <a
                key={route.path}
                href={`#/${route.path}`}
                data-path={route.path}
                aria-current={route.path === current.path ? "page" : undefined}
              >
                {route.label}
              </a>
            ))}
          </nav>
          <div className="who">
            <strong>{user.full_name}</strong>
            {ROLE_LABELS[user.role] ?? user.role}
          </div>
          <button type="button" onClick={logout}>Cerrar sesión</button>
        </aside>
        <main id="main" tabIndex={-1} key={current.path}>
          <View user={user} />
        </main>
      </div>
    );
  }

  return (
    <NotifyContext.Provider value={notify}>
      <a className="skip-link" href="#main">Ir al contenido</a>
      {screen}
      <div id="toast" role="status" aria-live="polite" className={toast ? `show${toast.tone === "error" ? " error" : ""}` : ""}>
        {toast?.message}
      </div>
    </NotifyContext.Provider>
  );
}
