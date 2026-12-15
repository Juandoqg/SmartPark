import { useCallback, useEffect, useState } from "react";

// Runs `load` on mount and whenever `deps` change. Previous data stays visible
// while a reload runs, so actions do not blank the view. Views that need fresh
// state per filter set remount through a `key` instead.
export function useAsync(load, deps = []) {
  const [state, setState] = useState({ data: null, error: null });
  const [version, setVersion] = useState(0);

  useEffect(() => {
    let active = true;
    load().then(
      (data) => active && setState({ data, error: null }),
      (error) => active && setState({ data: null, error }),
    );
    return () => {
      active = false;
    };
    // `load` is recreated on every render; `deps` and `version` decide reloads.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [version, ...deps]);

  const reload = useCallback(() => setVersion((value) => value + 1), []);
  return { data: state.data, error: state.error, loading: state.data === null && state.error === null, reload };
}
