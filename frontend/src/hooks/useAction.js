import { useState } from "react";
import { useNotify } from "../lib/notify.js";

// Runs an async action: tracks `pending` for disabling buttons, reports the
// outcome as a toast, and calls `after` (usually a reload) on success.
export function useAction() {
  const notify = useNotify();
  const [pending, setPending] = useState(false);

  async function run(action, successMessage, after) {
    setPending(true);
    try {
      await action();
      notify(successMessage);
      if (after) await after();
    } catch (error) {
      notify(error.message, "error");
    } finally {
      setPending(false);
    }
  }

  return { pending, run };
}
