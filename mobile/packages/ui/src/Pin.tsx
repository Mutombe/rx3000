/**
 * Four digits, in four boxes.
 *
 * WHY NOT ONE TEXT FIELD WITH A WIDE LETTER SPACING
 *
 * That is what this was, and it is what the web portal was before it got
 * `PinInput`. One field asks a person to count characters: with a sloppy
 * keyboard and a cracked screen the difference between three digits and four
 * is a glance at a caret. Four boxes make the count the shape of the control,
 * so being finished is something you can see from across a room.
 *
 * HOW IT IS BUILT, AND WHY THAT WAY
 *
 * ONE real input, hidden behind the boxes, holding all four digits. Four
 * separate inputs is the obvious build and it is a trap: every one of them
 * owns focus, backspace at the start of an empty box has to hand focus
 * backwards by hand, a paste lands entirely in box one, and the software
 * keyboard's autofill of an SMS code fills one box with four characters. One
 * input gets paste, autofill, backspace and the keyboard's own cursor for
 * free, because they are the platform's job and not ours.
 *
 * The boxes are therefore a drawing of the input's value. The caret is drawn
 * too, as the box that is next, because a real caret cannot be in them.
 *
 * ACCESSIBLE DESPITE BEING A DRAWING. The hidden field is a real text input
 * with a real label, so a screen reader announces "Code, edit box" and the
 * digits typed into it, rather than four unlabelled squares.
 */
import React, { useRef, useState } from "react";
import { Platform, Pressable, Text, TextInput, View } from "react-native";

import { useColours } from "./palette";
import { radius, space, type } from "./theme";

/** How many digits. Four, everywhere in this product. See portal_pins.py. */
export const DIGITS = 4;

export function Pin({
  value,
  onChange,
  onFilled,
  label = "Code",
  hint,
  autoFocus,
  disabled,
}: {
  value: string;
  onChange: (digits: string) => void;
  /** Called the moment the fourth digit lands, so nobody presses a button. */
  onFilled?: (digits: string) => void;
  label?: string;
  hint?: string;
  autoFocus?: boolean;
  disabled?: boolean;
}) {
  const c = useColours();
  const field = useRef<TextInput>(null);
  const [focused, setFocused] = useState(false);

  const digits = value.replace(/\D/g, "").slice(0, DIGITS);

  const take = (raw: string) => {
    const kept = raw.replace(/\D/g, "").slice(0, DIGITS);
    onChange(kept);
    // SUBMITS ITSELF. Four digits is the whole of the answer: there is nothing
    // else on this step to check, so asking for a tap afterwards is asking
    // somebody to confirm that they typed what they typed.
    if (kept.length === DIGITS) onFilled?.(kept);
  };

  return (
    <View style={{ gap: space.tight }}>
      <Text style={[type.label, { color: c.faint }]}>
        {label.toUpperCase()}
      </Text>

      <Pressable
        onPress={() => field.current?.focus()}
        accessibilityRole="none"
        style={{ flexDirection: "row", gap: space.snug }}
      >
        {Array.from({ length: DIGITS }).map((_, i) => {
          const at = digits[i];
          // The box that is next, which is the caret this control cannot have.
          const here = focused && i === digits.length;
          return (
            <View
              key={i}
              style={{
                flex: 1,
                aspectRatio: 0.84,
                maxWidth: 68,
                borderRadius: radius.card,
                borderWidth: here || at ? 2 : 1,
                borderColor: here ? c.navy : at ? c.rule : c.rule,
                backgroundColor: at ? c.tint : c.page,
                alignItems: "center",
                justifyContent: "center",
              }}
            >
              <Text
                style={[
                  type.title,
                  { color: c.ink, fontSize: 26, lineHeight: 32 },
                ]}
              >
                {at ?? ""}
              </Text>
            </View>
          );
        })}
      </Pressable>

      {hint ? (
        <Text style={[type.small, { color: c.soft }]}>{hint}</Text>
      ) : null}

      {/*
        THE REAL INPUT. Off screen rather than invisible: `opacity: 0` on
        Android leaves a control that still swallows the taps meant for the
        boxes above it, and `display: none` is a control the keyboard cannot
        focus at all.
      */}
      <TextInput
        ref={field}
        value={digits}
        onChangeText={take}
        onFocus={() => setFocused(true)}
        onBlur={() => setFocused(false)}
        editable={!disabled}
        autoFocus={autoFocus}
        keyboardType="number-pad"
        inputMode="numeric"
        textContentType="oneTimeCode"
        autoComplete={Platform.OS === "android" ? "sms-otp" : "one-time-code"}
        maxLength={DIGITS}
        accessibilityLabel={label}
        style={{
          position: "absolute",
          // Far enough that no gesture reaches it, and still laid out, so the
          // keyboard and the autofill bar treat it as the focused field.
          left: -4000,
          width: 1,
          height: 1,
          opacity: 0,
        }}
      />
    </View>
  );
}
