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
              {/*
                HEADERS ON THE INNER SCREENS, AND THAT IS NOT DECORATION.
                Every screen had headerShown false, so Record and Pharmacies
                opened with no back arrow and no title. On a phone with
                gesture navigation and no visible buttons that is a room with
                the door painted over: the system gesture still works, and
                nothing on the screen says so. The header carries the way out
                and names where you are, which is two things the screens were
                each repeating in their own words anyway.
              */}
              <Stack>
                <Stack.Screen name="index" options={{ headerShown: false }} />
                <Stack.Screen
                  name="sign-in"
                  options={{ headerShown: false, gestureEnabled: false }}
                />
                <Stack.Screen name="record" options={{ title: "My record" }} />
                <Stack.Screen
                  name="pharmacies"
                  options={{ title: "Pharmacies" }}
                />
                <Stack.Screen name="ask" options={{ title: "Ask for it" }} />
                <Stack.Screen
                  name="pharmacist"
                  options={{ title: "Ask a pharmacist" }}
                />
                <Stack.Screen
                  name="requests"
                  options={{ title: "What I asked for" }}
                />
              </Stack>
            </Gate>
          </SessionProvider>
        )}
      </Skin>
    </SafeAreaProvider>
  );
}
