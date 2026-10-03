/**
 * The patient app's shell: fonts, palette, and whether anybody is signed in.
 *
 * The session is read once here and handed down, rather than each screen
 * asking the keystore. A screen that reads the token for itself is a screen
 * that renders signed-out for a frame on every launch, which on a cold start
 * over a slow connection is long enough to see.
 */
import { useFonts } from "expo-font";
import { Stack, useRouter, useSegments } from "expo-router";
import { StatusBar } from "expo-status-bar";
import React, { createContext, useContext, useEffect, useState } from "react";
import { SafeAreaProvider } from "react-native-safe-area-context";

import { Skin, Waiting, fonts } from "@rx5000/ui";
import { forget, recall, remember } from "@rx5000/api/store";

type Session = {
  token: string | null;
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

export default function Layout() {
  const [loaded] = useFonts(fonts);
  const [token, setToken] = useState<string | null>(null);
  const [ready, setReady] = useState(false);
  const segments = useSegments();
  const router = useRouter();

  useEffect(() => {
    recall().then((found) => {
      setToken(found);
      setReady(true);
    });
  }, []);

  // One place decides whether you are allowed to be where you are. Doing this
  // per screen is how an app ends up with one screen that forgot.
  useEffect(() => {
    if (!ready || !loaded) return;
    const inDoor = segments[0] === "sign-in";
    if (!token && !inDoor) router.replace("/sign-in");
    if (token && inDoor) router.replace("/");
  }, [ready, loaded, token, segments, router]);

  const value: Session = {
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
  };

  return (
    <SafeAreaProvider>
      <Skin>
        <StatusBar style="auto" />
        {!loaded || !ready ? (
          <Waiting says="Just a moment" />
        ) : (
          <Who.Provider value={value}>
            <Stack screenOptions={{ headerShown: false }} />
          </Who.Provider>
        )}
      </Skin>
    </SafeAreaProvider>
  );
}
