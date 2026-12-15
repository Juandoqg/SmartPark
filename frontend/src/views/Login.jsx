import { useState } from "react";
import { Alert, Button, Center, Paper, PasswordInput, Stack, Text, TextInput, Title } from "@mantine/core";
import { api, session } from "../lib/api.js";

export function Login({ notice, onLogin }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState(notice);
  const [busy, setBusy] = useState(false);

  async function submit(event) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const data = await api("/auth/login", {
        method: "POST",
        form: { username: email.trim(), password },
      });
      session.set(data.access_token);
      onLogin();
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  }

  return (
    <Center mih="100vh" p="md">
      <Paper withBorder shadow="md" radius="lg" p="xl" w="100%" maw={380}>
        <Stack gap="lg">
          <div>
            <Text size="sm" fw={600} c="teal.7">SmartPark</Text>
            <Title order={2}>Inicia sesión</Title>
            <Text size="sm" c="dimmed">Gestiona reservas, entradas y cobros.</Text>
          </div>
          <form onSubmit={submit}>
            <Stack gap="md">
              <TextInput
                label="Correo electrónico"
                type="email"
                name="username"
                autoComplete="username"
                required
                autoFocus
                value={email}
                onChange={(event) => setEmail(event.currentTarget.value)}
              />
              <PasswordInput
                label="Contraseña"
                name="password"
                autoComplete="current-password"
                required
                value={password}
                onChange={(event) => setPassword(event.currentTarget.value)}
              />
              {error ? <Alert color="red" variant="light">{error}</Alert> : null}
              <Button type="submit" loading={busy} fullWidth>Entrar</Button>
            </Stack>
          </form>
        </Stack>
      </Paper>
    </Center>
  );
}
