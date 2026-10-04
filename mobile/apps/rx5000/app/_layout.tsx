/**
 * The shell: fonts, palette, and who is signed in.
 *
 * NO GATE HERE ANY MORE, and that is the change this app was merged for.
 *
 * When this was the patient app alone, the layout could say "no token, go to
 * the door" because there was one kind of token and one door. There are three
 * now, and a person may hold more than one at once: a pharmacy assistant with
 * their own medical record and a counter pairing is signed in twice, to two
 * different things, neither of which is the other's business.
 *
 * So the layout holds no opinion about who you are. The front door decides
 * what to show, and each screen asks for the one credential it needs. A
 * screen that needed a patient session and found none sends you to the
 * patient door, not to a general one.
 *
 * It holds no state of its own either: that lives in lib/who.tsx, because a
 * screen importing it back out of this file is a circular import and
 * expo-router reports that as a route "missing the required default export"
 * about a file that has one.
 */
import { useFonts } from "expo-font";
import { Stack } from "expo-router";
import { StatusBar } from "expo-status-bar";
import React from "react";
import { SafeAreaProvider } from "react-native-safe-area-context";

import { Skin, Waiting, fonts } from "@rx5000/ui";

import { WhoProvider } from "../lib/who";

export default function Layout() {
  const [loaded] = useFonts(fonts);

  return (
    <SafeAreaProvider>
      <Skin>
        <StatusBar style="auto" />
        {!loaded ? (
          <Waiting says="Just a moment" />
        ) : (
          <WhoProvider>
            <Stack>
              <Stack.Screen name="index" options={{ headerShown: false }} />
              <Stack.Screen
                name="sign-in"
                options={{ headerShown: false, gestureEnabled: false }}
              />
              {/* The patient's own */}
              <Stack.Screen name="record" options={{ title: "My record" }} />
              <Stack.Screen
                name="pharmacies"
                options={{ title: "Pharmacies" }}
              />
              <Stack.Screen name="ask" options={{ title: "Ask for it" }} />
              <Stack.Screen
                name="requests"
                options={{ title: "What I asked for" }}
              />
              <Stack.Screen
                name="pharmacist"
                options={{ title: "Ask a pharmacist" }}
              />
              {/* Work */}
              <Stack.Screen name="work" options={{ title: "I work here" }} />
              <Stack.Screen name="scanner" options={{ title: "Scanner" }} />
              <Stack.Screen
                name="round/[token]"
                options={{ title: "My round" }}
              />
            </Stack>
          </WhoProvider>
        )}
      </Skin>
    </SafeAreaProvider>
  );
}
