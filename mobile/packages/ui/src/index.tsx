/**
 * The pieces every RX5000 screen is built from.
 *
 * Small on purpose. A shared component library that tries to cover everything
 * is one nobody reads and everybody works around; these are the handful of
 * things that would otherwise be written slightly differently on every screen
 * until the two apps stopped looking like one product.
 */
import React, { useEffect, useRef } from "react";
import {
  ActivityIndicator,
  Animated,
  KeyboardAvoidingView,
  Platform,
  Pressable,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
  type TextInputProps,
  type ViewStyle,
} from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { StatusBar } from "expo-status-bar";

import { useColours } from "./palette";
import { TAP, radius, space, type } from "./theme";

export * from "./theme";
export * from "./palette";
export * from "./Avatar";
export * from "./Pin";
export * from "./Switch";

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
  refreshing,
  onRefresh,
  headered,
  style,
}: {
  children: React.ReactNode;
  scroll?: boolean;
  /**
   * TRUE ONLY WHEN SOMEBODY PULLED.
   *
   * It used to be the screen's whole loading flag, so on first paint the
   * refresh control was already spinning: a stray spinner pinned at the top
   * of a page that had not been asked to refresh anything. First load is the
   * skeleton's job; this is the gesture's.
   */
  refreshing?: boolean;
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
    <>
      {/*
        THE CLOCK AND THE BATTERY HAVE TO BE READABLE TOO, and what is behind
        them depends on this screen: a headered screen has the navy bar up
        there and needs white icons, a screen without one has the page's own
        ground and should follow the theme. The app used to say "auto"
        everywhere, which put black icons on the navy header.
      */}
      <StatusBar style={headered ? "light" : "auto"} />
      {/*
        THE RAIL. The navigation bar is the wordmark's navy and the lockup
        puts red against it, so every screen under a bar gets the same hairline
        the logo does. It is two points of the screen and it is the difference
        between a navy app and this one.
      */}
      {headered ? (
        <View style={{ height: 3, backgroundColor: c.brand }} />
      ) : null}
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
                    refreshing={!!refreshing}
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
    </>
  );
}

export function Title({ children }: { children: React.ReactNode }) {
  const c = useColours();
  return <Text style={[type.title, { color: c.ink }]}>{children}</Text>;
}

/**
 * A section heading, with the brand's own rule beside it.
 *
 * THE RULE IS THE BRAND, SAID ON EVERY SCREEN. The mark is navy and red; the
 * app was all navy and read as somebody else's product. A 3pt red rule before
 * a heading is the lockup's own device, costs no room, and cannot be mistaken
 * for a warning because it carries no words and never stands alone.
 */
export function Section({ children }: { children: React.ReactNode }) {
  const c = useColours();
  return (
    <View style={{ flexDirection: "row", alignItems: "center", gap: space.snug }}>
      <View
        style={{
          width: 3,
          alignSelf: "stretch",
          minHeight: 14,
          borderRadius: 2,
          backgroundColor: c.brand,
        }}
      />
      <Text style={[type.section, { color: c.navy, letterSpacing: 0.4 }]}>
        {children}
      </Text>
    </View>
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
  waiting,
  wide = 54,
}: {
  label: string;
  value?: string | number | null;
  missing?: string;
  /**
   * THE VALUE HAS NOT ARRIVED YET, which is a different thing from there
   * being no value, and the field says so differently: a shimmer where the
   * figure will be, not the words for its absence. Writing "not given" over
   * a number that is on its way is a lie the screen then has to take back.
   *
   * The LABEL is drawn either way, because the label was never waiting.
   */
  waiting?: boolean;
  /** How wide the waiting figure is. Set it to the width of the real one. */
  wide?: number;
}) {
  const c = useColours();
  const empty = value === null || value === undefined || value === "";
  return (
    <View style={{ gap: space.tight }}>
      <Text style={[type.label, { color: c.faint }]}>
        {label.toUpperCase()}
      </Text>
      {waiting ? (
        // Matched to the line height of type.strong so the row does not
        // change height when the figure lands.
        <View style={{ height: 20, justifyContent: "center" }}>
          <Bone w={wide} h={15} />
        </View>
      ) : (
        <Text style={[type.strong, { color: empty ? c.faint : c.body }]}>
          {empty ? missing : String(value)}
        </Text>
      )}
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
        backgroundColor: quiet ? "transparent" : c.action,
        borderWidth: quiet ? StyleSheet.hairlineWidth * 2 : 0,
        borderColor: c.rule,
        opacity: dead ? 0.5 : pressed ? 0.85 : 1,
      })}
    >
      {busy ? (
        <ActivityIndicator color={quiet ? c.ink : c.onAction} />
      ) : (
        <Text
          style={[type.strong, { color: quiet ? c.ink : c.onAction }]}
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
  icon,
  busy,
  onPress,
}: {
  title: string;
  note?: string;
  tick?: boolean;
  /** Drawn on the left. A row with an icon is scanned; one without is read. */
  icon?: React.ReactNode;
  /** This row is doing something. Shown ON THE ROW rather than over the
   *  screen, because the rest of the list is still usable and greying it all
   *  out to say one row is busy is a lie about what is happening. */
  busy?: boolean;
  onPress?: () => void;
}) {
  const c = useColours();
  return (
    <Pressable
      onPress={busy ? undefined : onPress}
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
      {icon}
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
      {busy ? (
        <ActivityIndicator color={c.navy} />
      ) : (
        <Text style={[type.strong, { color: tick ? c.go : c.faint }]}>
          {tick ? "✓" : "›"}
        </Text>
      )}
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
  size = 28,
}: {
  value: number;
  /** Omitted where a rating is being REPORTED rather than asked for. */
  onPick?: (n: number) => void;
  size?: number;
}) {
  const c = useColours();

  /* ASKED FOR AND REPORTED ARE THE SAME FIVE STARS AND NOT THE SAME CONTROL.
     A rating already left, shown on a line of history, must not be five tap
     targets 44 points tall: it would be the biggest thing on the row, it
     would invite a tap that does nothing, and a screen reader would offer
     five buttons where there is nothing to press. So without `onPick` this
     renders as text and announces itself as the one fact it is. */
  if (!onPick) {
    return (
      <Text
        accessibilityLabel={`Rated ${value} out of 5`}
        style={{ fontSize: size, color: c.brand, letterSpacing: 1 }}
      >
        {"★".repeat(value) + "☆".repeat(Math.max(0, 5 - value))}
      </Text>
    );
  }

  return (
    <View style={{ flexDirection: "row", gap: space.snug }}>
      {[1, 2, 3, 4, 5].map((n) => (
        <Pressable
          key={n}
          onPress={() => onPick(n)}
          hitSlop={8}
          accessibilityRole="button"
          accessibilityLabel={`${n} out of 5`}
          style={{
            minWidth: TAP,
            minHeight: TAP,
            alignItems: "center",
            justifyContent: "center",
          }}
        >
          {/* The brand's red, because a rating is the one warm thing a
              person is asked for here and navy stars read as a form. It is
              decoration by the palette's own rule: nothing is wrong because a
              star is red. */}
          <Text style={{ fontSize: size, color: n <= value ? c.brand : c.rule }}>
            {"★"}
          </Text>
        </Pressable>
      ))}
    </View>
  );
}


/**
 * A block where a fetched value will land.
 *
 * SCOPED, WHICH IS THE WHOLE RULE. Only the spots where fetched values land
 * may shimmer. Labels, headings and anything the screen already knows are
 * drawn at once, on the first frame, because they are not waiting on
 * anything and a page that greys itself out entirely tells a person nothing
 * except that something is happening somewhere.
 *
 * A full screen spinner is the opposite of this and was what every screen in
 * this app used to do. It says "wait" and nothing else: not what is coming,
 * not how much, not whether it will be worth it. A skeleton the shape of the
 * answer says all three before the answer arrives, and the screen does not
 * jump when it does.
 */
export function Bone({
  w = "100%",
  h = 14,
  round = 6,
}: {
  w?: number | string;
  h?: number;
  round?: number;
}) {
  const c = useColours();
  const pulse = useRef(new Animated.Value(0.45)).current;

  useEffect(() => {
    const beat = Animated.loop(
      Animated.sequence([
        Animated.timing(pulse, {
          toValue: 1,
          duration: 700,
          useNativeDriver: true,
        }),
        Animated.timing(pulse, {
          toValue: 0.45,
          duration: 700,
          useNativeDriver: true,
        }),
      ]),
    );
    beat.start();
    return () => beat.stop();
  }, [pulse]);

  return (
    <Animated.View
      style={{
        width: w as never,
        height: h,
        borderRadius: round,
        backgroundColor: c.rule,
        opacity: pulse,
      }}
    />
  );
}

/**
 * A card's worth of skeleton: a line of title and a line under it.
 *
 * Sized to what actually goes there, so the page does not jump when the
 * values land. A skeleton of the wrong height is a worse lie than a spinner,
 * because it promises a shape it does not keep.
 */
export function BoneCard({ lines = 2 }: { lines?: number }) {
  const c = useColours();
  return (
    <View
      style={{
        backgroundColor: c.page,
        borderColor: c.rule,
        borderWidth: StyleSheet.hairlineWidth * 2,
        borderRadius: radius.card,
        padding: space.gap,
        gap: space.snug,
      }}
    >
      <Bone w="62%" h={16} />
      {Array.from({ length: Math.max(0, lines - 1) }).map((_, n) => (
        <Bone key={n} w={n % 2 ? "48%" : "80%"} h={12} />
      ))}
    </View>
  );
}

/** A list of rows, waiting. Same height as the rows that replace it. */
export function BoneRows({ rows = 4 }: { rows?: number }) {
  return (
    <View style={{ gap: space.snug }}>
      {Array.from({ length: rows }).map((_, n) => (
        <View
          key={n}
          style={{ height: TAP + 12, justifyContent: "center", gap: 6 }}
        >
          <Bone w={`${70 - n * 7}%`} h={15} />
          <Bone w="34%" h={11} />
        </View>
      ))}
    </View>
  );
}
