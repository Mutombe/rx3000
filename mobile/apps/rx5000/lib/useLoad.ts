/**
 * Fetching something, in the one way this app fetches things.
 *
 * WHY THIS EXISTS: THE SAME BUG, FIVE TIMES
 *
 * Every screen wrote its own `const [busy, setBusy] = useState(true)` and its
 * own `if (!token) return;` at the top of its own loader. That early return
 * skipped the line that clears the flag, so a screen opened before the
 * keystore had been read sat on a spinner FOREVER. It was not one bug in one
 * screen; it was one shape copied into five, and fixing the instance would
 * have left the shape.
 *
 * So there is one hook and the screens have no loading state of their own.
 * The invariant it guarantees, which no call site can break:
 *
 *   `loading` is true ONLY while a first fetch is actually in flight. Not
 *   before it starts, not when it cannot start, and never after it settles,
 *   whatever way it settled.
 *
 * `enabled` is how "we have no token yet" is expressed. A disabled load is
 * not a loading load: it has not been asked for, so nothing spins and the
 * screen draws its empty state, which is the honest picture.
 *
 * FIRST LOAD AND A PULL ARE DIFFERENT THINGS, and are two flags. First load
 * is the skeleton's job and a pull is the refresh control's. Driving the
 * control off the loading flag is what pinned a stray spinner at the top of
 * every screen on its first frame.
 */
import { useCallback, useEffect, useRef, useState } from "react";

import { ApiError } from "@rx5000/api";

type Load<T> = {
  data: T | null;
  /** A first fetch is in flight. Draw skeletons. */
  loading: boolean;
  /** Somebody pulled. Draw the refresh control, keep the data on screen. */
  refreshing: boolean;
  error: string | null;
  /** Fetch again, as a pull. */
  refresh: () => void;
  /** Fetch again, silently, keeping whatever is on screen. */
  reload: () => void;
};

export function useLoad<T>(
  fetch: () => Promise<T>,
  deps: unknown[],
  options: {
    /** False while the thing the fetch needs is not known yet. */
    enabled?: boolean;
    /** A 401 is not an error to read, it is a sign-in to do. */
    onExpired?: () => void;
  } = {},
): Load<T> {
  const { enabled = true, onExpired } = options;
  const [data, setData] = useState<T | null>(null);
  const [loading, setLoading] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  //: So a reply that arrives after the screen has gone does not set state on
  //: a dead component, and so a slow first reply cannot overwrite a fast
  //: second one.
  const alive = useRef(true);
  const run = useRef(0);

  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);

  const go = useCallback(
    async (how: "first" | "pull" | "quiet") => {
      if (!enabled) {
        // Nothing to fetch with. Said by showing an empty screen, not by
        // spinning at somebody indefinitely.
        setLoading(false);
        setRefreshing(false);
        return;
      }
      const mine = ++run.current;
      if (how === "first") setLoading(true);
      if (how === "pull") setRefreshing(true);
      try {
        const got = await fetch();
        if (!alive.current || mine !== run.current) return;
        setData(got);
        setError(null);
      } catch (e) {
        if (!alive.current || mine !== run.current) return;
        if (e instanceof ApiError && e.status === 401) {
          onExpired?.();
          return;
        }
        setError(e instanceof ApiError ? e.message : String(e));
      } finally {
        // ALWAYS, by every path. This is the line the early returns used to
        // skip, and the whole reason this hook exists.
        if (alive.current && mine === run.current) {
          setLoading(false);
          setRefreshing(false);
        }
      }
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [enabled, onExpired, ...deps],
  );

  useEffect(() => {
    go(data === null ? "first" : "quiet");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [go]);

  return {
    data,
    loading,
    refreshing,
    error,
    refresh: () => go("pull"),
    reload: () => go("quiet"),
  };
}
