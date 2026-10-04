/**
 * Who is signed in, and the only place that knows.
 *
 * WHY THIS IS NOT IN app/_layout.tsx, WHERE IT STARTED
 *
 * It was, and every screen did `import { useSession } from "./_layout"`. That
 * is a circular import: the layout is the module expo-router loads FIRST and
 * it renders the Stack that loads the screens, so a screen importing back out
 * of the layout is asking for a module that is still half way through being
 * evaluated.
 *
 * It does not fail where you would look for it. The router reported
 *
 *     Route "./pharmacies.tsx" is missing the required default export
 *
 * about a file that plainly has one, and then died with "Cannot read property
 * 'ErrorBoundary' of undefined" inside expo-router itself, because the module
 * it had been handed was undefined rather than a screen.
 *
 * So the state lives here, outside app/, and both the layout and the screens
 * import it from the same place. Nothing imports a route.
 */
import React, { createContext, useContext, useEffect, useState } from "react";

import { forget, recall, remember } from "@rx5000/api/store";

type Session = {
  token: string | null;
  /** False until the keystore has been read once. */
  ready: boolean;
  signIn: (token: string) => Promise<void>;
  signOut: () => Promise<void>;
};

const Who = createContext<Session>({
  token: null,
  ready: false,
  signIn: async () => {},
  signOut: async () => {},
});

export const useSession = () => useContext(Who);

/**
 * Reads the keystore once and hands the answer down.
 *
 * Once, here, rather than per screen: a screen that asks for itself renders
 * signed-out for a frame on every launch, which on a cold start over a slow
 * connection is long enough to see and to tap.
 */
export function SessionProvider({ children }: { children: React.ReactNode }) {
  const [token, setToken] = useState<string | null>(null);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    let alive = true;
    recall().then((found) => {
      if (!alive) return;
      setToken(found);
      setReady(true);
    });
    return () => {
      alive = false;
    };
  }, []);

  return (
    <Who.Provider
      value={{
        token,
        ready,
        signIn: async (fresh) => {
          await remember(fresh);
          setToken(fresh);
        },
        signOut: async () => {
          await forget();
          setToken(null);
        },
      }}
    >
      {children}
    </Who.Provider>
  );
}
