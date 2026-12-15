import { useState } from "react";
import { notifications } from "@mantine/notifications";

// Runs an async action: tracks `pending` for disabling buttons, reports the
// outcome as a notification, and calls `after` (usually close + reload) on success.
export function useAction() {
  const [pending, setPending] = useState(false);

  async function run(action, successMessage, after) {
    setPending(true);
    try {
      await action();
      notifications.show({ message: successMessage, color: "teal" });
      if (after) await after();
    } catch (error) {
      notifications.show({ title: "No se pudo completar", message: error.message, color: "red" });
    } finally {
      setPending(false);
    }
  }

  return { pending, run };
}
