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
import { View } from "react-native";
import { SafeAreaProvider } from "react-native-safe-area-context";

import { Skin, fonts, useColours } from "@rx5000/ui";

import { WhoProvider } from "../lib/who";

export default function Layout() {
  const [loaded] = useFonts(fonts);

  return (
    <SafeAreaProvider>
      <Skin>
        <StatusBar style="auto" />
        {/*
          NO SPINNER HERE EITHER. The typeface takes a few frames off the
          bundle and nothing is drawn against it, because everything this app
          would draw is set in that typeface: drawing it in the platform's
          default and reflowing a moment later is a flash of the wrong product.
          So the brand's own ground, and then the app. A spinner over 80ms is
          a worse thing to look at than 80ms of nothing.
        */}
        {!loaded ? (
          <Ground />
        ) : (
          <WhoProvider>
            <Routes />
          </WhoProvider>
        )}
      </Skin>
    </SafeAreaProvider>
  );
}

/** The brand's ground, and nothing on it. Used for the few frames the
 *  typeface takes, where there is genuinely nothing honest to say yet. */
function Ground() {
  const c = useColours();
  return <View style={{ flex: 1, backgroundColor: c.page }} />;
}

/**
 * The screens, and the one bar they all sit under.
 *
 * ITS OWN COMPONENT so it can read the palette. `useColours` only answers
 * inside `Skin`, and `Skin` is rendered BY the layout, so the layout itself is
 * outside its own provider. Typing the navy in as a literal was the way round
 * that, and a literal is exactly what this app had to stop doing: see
 * theme.ts, where a fill and the ink on it are now defined together.
 */
function Routes() {
  const c = useColours();
  return (
    <Stack
      screenOptions={{
        // The bar is the brand, stated outright, at the top of every screen.
        // It was the stack's default: a white bar with black text, which is
        // Android's chrome sitting on top of our product.
        headerStyle: { backgroundColor: c.bar },
        headerTintColor: c.onBar,
        headerTitleStyle: {
          fontFamily: "Manrope-Bold",
          fontSize: 17,
          color: c.onBar,
        },
        headerShadowVisible: false,
      }}
    >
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
                name="today"
                options={{ title: "Today at a glance" }}
              />
              <Stack.Screen name="round" options={{ title: "My round" }} />
    </Stack>
  );
}
