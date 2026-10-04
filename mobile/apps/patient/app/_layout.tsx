/**
 * The patient app's shell: fonts, palette, and the door policy.
 *
 * It holds no state of its own. The session lives in lib/session.tsx, because
 * a screen importing it back out of this file is a circular import and
 * expo-router reports that as a route "missing the required default export"
 * about a file that has one. See that module's note.
 */
import { useFonts } from "expo-font";
import { Stack, useRouter, useSegments } from "expo-router";
import { StatusBar } from "expo-status-bar";
import React, { useEffect } from "react";
import { SafeAreaProvider } from "react-native-safe-area-context";

import { Skin, Waiting, fonts } from "@rx5000/ui";

import { SessionProvider, useSession } from "../lib/session";

/**
 * Whether you are allowed to be where you are.
 *
 * One place decides it. Doing this per screen is how an app ends up with the
 * one screen that forgot, which is always the one showing a record.
 */
function Gate({ children }: { children: React.ReactNode }) {
  const { token, ready } = useSession();
  const segments = useSegments();
  const router = useRouter();

  useEffect(() => {
    if (!ready) return;
    const atTheDoor = segments[0] === "sign-in";
    if (!token && !atTheDoor) router.replace("/sign-in");
    if (token && atTheDoor) router.replace("/");
  }, [ready, token, segments, router]);

  if (!ready) return <Waiting says="Just a moment" />;
  return <>{children}</>;
}

export default function Layout() {
  const [loaded] = useFonts(fonts);

  return (
    <SafeAreaProvider>
      <Skin>
        <StatusBar style="auto" />
        {!loaded ? (
          <Waiting says="Just a moment" />
        ) : (
          <SessionProvider>
            <Gate>
              <Stack screenOptions={{ headerShown: false }} />
            </Gate>
          </SessionProvider>
        )}
      </Skin>
    </SafeAreaProvider>
  );
}
