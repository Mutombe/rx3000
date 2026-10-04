/**
 * The staff app's shell.
 *
 * Signs in differently from the patient app and deliberately so. A driver
 * arrives by the signed shift link the pharmacy already sends them, which is
 * a sixteen hour token and the thing the round has always run on; there is no
 * second account to forget. The till and head office will sign in as staff
 * users, which is the existing `get_current_user` path.
 */
import { useFonts } from "expo-font";
import { Stack } from "expo-router";
import { StatusBar } from "expo-status-bar";
import React from "react";
import { SafeAreaProvider } from "react-native-safe-area-context";

import { Skin, Waiting, fonts } from "@rx5000/ui";

export default function Layout() {
  const [loaded] = useFonts(fonts);
  return (
    <SafeAreaProvider>
      <Skin>
        <StatusBar style="auto" />
        {loaded ? (
          <Stack>
            <Stack.Screen name="index" options={{ headerShown: false }} />
            <Stack.Screen name="scanner" options={{ title: "Scanner" }} />
            <Stack.Screen
              name="round/[token]"
              options={{ title: "My round" }}
            />
          </Stack>
        ) : (
          <Waiting />
        )}
      </Skin>
    </SafeAreaProvider>
  );
}
