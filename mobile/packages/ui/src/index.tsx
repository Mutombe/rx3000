/**
 * The pieces every RX5000 screen is built from.
 *
 * Small on purpose. A shared component library that tries to cover everything
 * is one nobody reads and everybody works around; these are the handful of
 * things that would otherwise be written slightly differently on every screen
 * until the two apps stopped looking like one product.
 */
import React, { createContext, useContext } from "react";
import {
  ActivityIndicator,
  KeyboardAvoidingView,
  Platform,
  Pressable,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
  useColorScheme,
  type TextInputProps,
  type ViewStyle,
} from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";

import { TAP, colours, radius, space, type, type Colours } from "./theme";

export * from "./theme";

// `Map` is NOT re-exported here, and that is not an oversight.
//
// It imports react-native-webview, which is a NATIVE module. Anything this
// file touches is touched by every app that imports @rx5000/ui, so
// re-exporting it quietly required the patient app to contain a native module
// it has no use for. It did not contain one, and the app installed, showed
// its icon and died on launch with "RX5000 keeps stopping".
//
// Nothing caught it earlier because npm workspaces hoist the staff app's copy
// to the root node_modules, so Metro resolved it happily and bundled a 2.97 MB
// JavaScript file that referenced a module the binary did not have.
//
// So the rule for this file: the shared entry point imports only what EVERY
// app already depends on. Anything native lives in its own module and is
// imported by the app that declares it, as `@rx5000/ui/Map`.

const Palette = createContext<Colours>(colours("light"));

/** Wraps an app so everything under it reads the same palette. */
export function Skin({ children }: { children: React.ReactNode }) {
  const scheme = useColorScheme() === "dark" ? "dark" : "light";
  return (
    <Palette.Provider value={colours(scheme)}>{children}</Palette.Provider>
  );
}

export const useColours = () => useContext(Palette);

/**
 * The page. Owns the side gutter, the safe areas and the keyboard.
 *
 * BOTH EDGES, not just the top. The first version took only the top inset, so
 * on a phone with gesture navigation the last row of every list sat under the
 * bar you swipe from, and the last thing on a screen is usually the button.
 *
 * AND IT GETS OUT OF THE KEYBOARD'S WAY. A centred sign-in form with the
 * keyboard up is a form behind a keyboard. `KeyboardAvoidingView` costs
 * nothing on a screen with no input on it.
 *
 * `onRefresh` makes the page pull-to-refresh. Every screen here reads
 * something that changes at a counter the person is not standing at, so every
 * screen that reads wants it; passing a handler is the whole of it.
 */
export function Page({
  children,
  scroll = true,
  busy,
  onRefresh,
  headered,
  style,
}: {
  children: React.ReactNode;
  scroll?: boolean;
  busy?: boolean;
  onRefresh?: () => void;
  /** This screen sits under a navigation header, which owns the top inset. */
  headered?: boolean;
  style?: ViewStyle;
}) {
  const c = useColours();
  const inner = (
    <View style={[{ padding: space.gutter, gap: space.gap }, style]}>
      {children}
    </View>
  );
  return (
    <SafeAreaView
      style={{ flex: 1, backgroundColor: c.page }}
      // A screen with a header must NOT take the top inset as well: the
      // header has already taken it, and claiming it twice leaves a band of
      // empty page under the title that looks like a bug and is one.
      edges={headered ? ["bottom"] : ["top", "bottom"]}
    >
      <KeyboardAvoidingView
        style={{ flex: 1 }}
        behavior={Platform.OS === "ios" ? "padding" : undefined}
      >
        {scroll ? (
          <ScrollView
            keyboardShouldPersistTaps="handled"
            contentContainerStyle={{ paddingBottom: space.room, flexGrow: 1 }}
            refreshControl={
              onRefresh ? (
                <RefreshControl
                  refreshing={!!busy}
                  onRefresh={onRefresh}
                  tintColor={c.navy}
                />
              ) : undefined
            }
          >
            {inner}
          </ScrollView>
        ) : (
          inner
        )}
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}

export function Title({ children }: { children: React.ReactNode }) {
  const c = useColours();
  return <Text style={[type.title, { color: c.ink }]}>{children}</Text>;
}

export function Section({ children }: { children: React.ReactNode }) {
  const c = useColours();
  return (
    <Text style={[type.section, { color: c.navy, letterSpacing: 0.4 }]}>
      {children}
    </Text>
  );
}

export function Body({
  children,
  soft,
}: {
  children: React.ReactNode;
  soft?: boolean;
}) {
  const c = useColours();
  return (
    <Text style={[type.body, { color: soft ? c.soft : c.body }]}>
      {children}
    </Text>
  );
}

export function Small({ children }: { children: React.ReactNode }) {
  const c = useColours();
  return <Text style={[type.small, { color: c.soft }]}>{children}</Text>;
}

/**
 * A label above a value, which is what nearly every screen here is made of.
 *
 * `missing` says so in words rather than printing a dash. A dash is a
 * character the reader has to interpret, and in this product it has meant
 * both "nothing here" and "not applicable" depending on who wrote the screen.
 */
export function Field({
  label,
  value,
  missing = "not given",
}: {
  label: string;
  value?: string | number | null;
  missing?: string;
}) {
  const c = useColours();
  const empty = value === null || value === undefined || value === "";
  return (
    <View style={{ gap: space.tight }}>
      <Text style={[type.label, { color: c.faint }]}>
        {label.toUpperCase()}
      </Text>
      <Text style={[type.strong, { color: empty ? c.faint : c.body }]}>
        {empty ? missing : String(value)}
      </Text>
    </View>
  );
}

export function Card({
  children,
  tinted,
}: {
  children: React.ReactNode;
  tinted?: boolean;
}) {
  const c = useColours();
  return (
    <View
      style={{
        backgroundColor: tinted ? c.tint : c.page,
        borderColor: c.rule,
        borderWidth: tinted ? 0 : StyleSheet.hairlineWidth * 2,
        borderRadius: radius.card,
        padding: space.gap,
        gap: space.step,
      }}
    >
      {children}
    </View>
  );
}

export function Button({
  children,
  onPress,
  busy,
  disabled,
  quiet,
}: {
  children: React.ReactNode;
  onPress?: () => void;
  busy?: boolean;
  disabled?: boolean;
  quiet?: boolean;
}) {
  const c = useColours();
  const dead = disabled || busy;
  return (
    <Pressable
      onPress={onPress}
      disabled={dead}
      style={({ pressed }) => ({
        minHeight: TAP,
        justifyContent: "center",
        alignItems: "center",
        paddingHorizontal: space.gap,
        borderRadius: radius.snug,
        backgroundColor: quiet ? "transparent" : c.ink,
        borderWidth: quiet ? StyleSheet.hairlineWidth * 2 : 0,
        borderColor: c.rule,
        opacity: dead ? 0.5 : pressed ? 0.85 : 1,
      })}
    >
      {busy ? (
        <ActivityIndicator color={quiet ? c.ink : c.page} />
      ) : (
        <Text
          style={[type.strong, { color: quiet ? c.ink : "#ffffff" }]}
        >
          {children}
        </Text>
      )}
    </Pressable>
  );
}

/**
 * An input with its label above it.
 *
 * `inputMode` is passed through because the one thing that makes a phone
 * number field usable is the numeric keypad opening on its own.
 */
export function Input({
  label,
  hint,
  ...rest
}: TextInputProps & { label: string; hint?: string }) {
  const c = useColours();
  return (
    <View style={{ gap: space.tight }}>
      <Text style={[type.label, { color: c.faint }]}>
        {label.toUpperCase()}
      </Text>
      <TextInput
        placeholderTextColor={c.faint}
        {...rest}
        style={[
          type.body,
          {
            minHeight: TAP + 6,
            color: c.body,
            backgroundColor: c.tint,
            borderRadius: radius.snug,
            paddingHorizontal: space.step,
          },
        ]}
      />
      {hint ? <Small>{hint}</Small> : null}
    </View>
  );
}

/**
 * Something went wrong, said in words somebody can act on.
 *
 * Takes the message the server sent rather than a code. Every refusal in this
 * API is written as a sentence ending somewhere the person can actually go,
 * and re-wording it here would throw that away.
 */
export function Trouble({ says }: { says?: string | null }) {
  const c = useColours();
  if (!says) return null;
  return (
    <View
      style={{
        backgroundColor: c.tint,
        borderLeftColor: c.stop,
        borderLeftWidth: 3,
        borderRadius: radius.snug,
        padding: space.step,
      }}
    >
      <Text style={[type.body, { color: c.stop }]}>{says}</Text>
    </View>
  );
}

export function Waiting({ says }: { says?: string }) {
  const c = useColours();
  return (
    <View style={{ padding: space.room, alignItems: "center", gap: space.step }}>
      <ActivityIndicator color={c.navy} />
      {says ? <Small>{says}</Small> : null}
    </View>
  );
}

/**
 * Nothing to show, said as a sentence rather than an empty screen.
 *
 * An empty list with no words on it is indistinguishable from one that failed
 * to load, and the person holding the phone cannot tell which.
 */
export function Nothing({ says }: { says: string }) {
  return (
    <Card tinted>
      <Body soft>{says}</Body>
    </Card>
  );
}


/**
 * A tappable row in a list.
 *
 * EVERYTHING IN A LIST IS TAPPABLE. The first pharmacy screen drew rows that
 * could not be added as plain cards with a paragraph under them saying why,
 * and a person whose number was on nobody's record saw a screen where nothing
 * responded to touch at all. A row that cannot do the obvious thing still
 * answers the tap and says what to do instead; a row that ignores the finger
 * reads as broken software.
 */
export function Row({
  title,
  note,
  tick,
  onPress,
}: {
  title: string;
  note?: string;
  tick?: boolean;
  onPress?: () => void;
}) {
  const c = useColours();
  return (
    <Pressable
      onPress={onPress}
      style={({ pressed }) => ({
        minHeight: TAP + 12,
        flexDirection: "row",
        alignItems: "center",
        gap: space.step,
        paddingVertical: space.step,
        paddingHorizontal: space.gap,
        borderRadius: radius.card,
        backgroundColor: pressed ? c.tint : "transparent",
        borderWidth: StyleSheet.hairlineWidth * 2,
        borderColor: c.rule,
      })}
    >
      <View style={{ flex: 1, gap: 2 }}>
        <Text style={[type.strong, { color: c.body }]} numberOfLines={1}>
          {title}
        </Text>
        {note ? (
          <Text style={[type.small, { color: c.soft }]} numberOfLines={1}>
            {note}
          </Text>
        ) : null}
      </View>
      <Text style={[type.strong, { color: tick ? c.go : c.faint }]}>
        {tick ? "✓" : "›"}
      </Text>
    </Pressable>
  );
}


/** Centred in whatever space is left. For a door, or an empty hand. */
export function Middle({ children }: { children: React.ReactNode }) {
  return (
    <View style={{ flex: 1, justifyContent: "center", gap: space.gap }}>
      {children}
    </View>
  );
}


/**
 * Five taps, no labels.
 *
 * A rating widget with "very dissatisfied" written under it is a survey, and
 * a survey is a thing people close. Five shapes, one tap, done.
 */
export function Stars({
  value,
  onPick,
}: {
  value: number;
  onPick: (n: number) => void;
}) {
  const c = useColours();
  return (
    <View style={{ flexDirection: "row", gap: space.snug }}>
      {[1, 2, 3, 4, 5].map((n) => (
        <Pressable
          key={n}
          onPress={() => onPick(n)}
          hitSlop={8}
          style={{
            minWidth: TAP,
            minHeight: TAP,
            alignItems: "center",
            justifyContent: "center",
          }}
        >
          <Text style={{ fontSize: 28, color: n <= value ? c.navy : c.rule }}>
            {"★"}
          </Text>
        </Pressable>
      ))}
    </View>
  );
}
