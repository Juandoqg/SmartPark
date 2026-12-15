import { useCallback, useEffect, useState } from "react";
import {
  ActionIcon, AppShell, Badge, Burger, Button, Center, Group, Loader, NavLink, Stack, Title, Tooltip,
  useComputedColorScheme, useMantineColorScheme,
} from "@mantine/core";
import { useDisclosure } from "@mantine/hooks";
import {
  IconBell, IconCalendarEvent, IconCar, IconLayoutDashboard, IconListDetails, IconLogout,
  IconMoon, IconParking, IconReportAnalytics, IconSun, IconTicket,
} from "@tabler/icons-react";
import { api, session } from "./lib/api.js";
import { MANAGER_ROLES, ROLE_LABELS } from "./lib/labels.js";
import { Login } from "./views/Login.jsx";
import Dashboard from "./views/Dashboard.jsx";
import Parkings from "./views/Parkings.jsx";
import Vehicles from "./views/Vehicles.jsx";
import Reservations from "./views/Reservations.jsx";
import Sessions from "./views/Sessions.jsx";
import Reports from "./views/Reports.jsx";
import Alerts from "./views/Alerts.jsx";
import Events from "./views/Events.jsx";

const ROUTES = [
  { path: "inicio", label: "Inicio", icon: IconLayoutDashboard, View: Dashboard },
  { path: "parkings", label: "Parqueaderos", icon: IconParking, View: Parkings },
  { path: "vehicles", label: "Mis vehículos", icon: IconCar, View: Vehicles },
  { path: "reservations", label: "Reservas", icon: IconCalendarEvent, View: Reservations },
  { path: "sessions", label: "Sesiones", icon: IconTicket, View: Sessions },
  { path: "reports", label: "Reportes", icon: IconReportAnalytics, View: Reports, managerOnly: true },
  { path: "alerts", label: "Alertas", icon: IconBell, View: Alerts, managerOnly: true },
  { path: "events", label: "Eventos", icon: IconListDetails, View: Events, managerOnly: true },
];

const SESSION_EXPIRED = "Tu sesión expiró. Inicia sesión de nuevo.";

function currentPath() {
  return location.hash.replace(/^#\/?/, "") || "inicio";
}

export default function App() {
  const [status, setStatus] = useState("booting"); // booting | login | ready
  const [user, setUser] = useState(null);
  const [notice, setNotice] = useState("");
  const [path, setPath] = useState(currentPath);
  const [navOpened, { toggle: toggleNav, close: closeNav }] = useDisclosure();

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

  if (status === "booting") {
    return <Center mih="100vh"><Loader /></Center>;
  }
  if (status === "login") {
    return <Login notice={notice} onLogin={boot} />;
  }

  const visible = ROUTES.filter((route) => !route.managerOnly || MANAGER_ROLES.includes(user.role));
  let current = ROUTES.find((route) => route.path === path);
  if (!current || !visible.includes(current)) current = visible[0];
  const { View } = current;

  return (
    <AppShell
      header={{ height: 60 }}
      navbar={{ width: 232, breakpoint: "sm", collapsed: { mobile: !navOpened } }}
      padding="md"
    >
      <AppShell.Header>
        <Group h="100%" px="md" justify="space-between" wrap="nowrap">
          <Group gap="sm" wrap="nowrap">
            <Burger opened={navOpened} onClick={toggleNav} hiddenFrom="sm" size="sm" aria-label="Mostrar menú" />
            <Title order={3} c="teal.7">SmartPark</Title>
          </Group>
          <Group gap="sm" wrap="nowrap">
            <Stack gap={0} align="flex-end" visibleFrom="sm">
              <strong>{user.full_name}</strong>
            </Stack>
            <Badge variant="light" color="teal" visibleFrom="xs">{ROLE_LABELS[user.role] ?? user.role}</Badge>
            <ThemeToggle />
            <Button variant="default" leftSection={<IconLogout size={16} />} onClick={logout}>Salir</Button>
          </Group>
        </Group>
      </AppShell.Header>

      <AppShell.Navbar p="xs">
        <Stack gap={4}>
          {visible.map((route) => {
            const Icon = route.icon;
            return (
              <NavLink
                key={route.path}
                component="a"
                href={`#/${route.path}`}
                label={route.label}
                leftSection={<Icon size={18} stroke={1.6} />}
                active={route.path === current.path}
                onClick={closeNav}
              />
            );
          })}
        </Stack>
      </AppShell.Navbar>

      <AppShell.Main>
        <View key={current.path} user={user} />
      </AppShell.Main>
    </AppShell>
  );
}

function ThemeToggle() {
  const { setColorScheme } = useMantineColorScheme();
  const computed = useComputedColorScheme("light", { getInitialValueInEffect: true });
  const next = computed === "dark" ? "light" : "dark";
  const label = `Cambiar a modo ${next === "dark" ? "oscuro" : "claro"}`;

  return (
    <Tooltip label={label} withArrow>
      <ActionIcon variant="default" size="lg" aria-label={label} onClick={() => setColorScheme(next)}>
        {computed === "dark" ? <IconSun size={18} /> : <IconMoon size={18} />}
      </ActionIcon>
    </Tooltip>
  );
}
