import { useState } from "react";
import { api, session } from "../lib/api.js";
import { Alert, Field } from "../components/ui.jsx";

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
    <main className="login">
      <section className="login-card" aria-labelledby="login-title">
        <p className="brand">SmartPark</p>
        <h1 id="login-title">Inicia sesión</h1>
        <form onSubmit={submit}>
          <Field label="Correo electrónico">
            <input
              type="email"
              name="username"
              autoComplete="username"
              required
              autoFocus
              value={email}
              onChange={(event) => setEmail(event.target.value)}
            />
          </Field>
          <Field label="Contraseña">
            <input
              type="password"
              name="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(event) => setPassword(event.target.value)}
            />
          </Field>
          <div className="actions">
            <button type="submit" disabled={busy}>Entrar</button>
          </div>
          {error ? <Alert>{error}</Alert> : null}
        </form>
      </section>
    </main>
  );
}
