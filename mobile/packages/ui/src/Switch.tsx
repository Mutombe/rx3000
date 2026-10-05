/**
 * Two or three choices, side by side, one of them on.
 *
 * WHAT IT REPLACED, AND WHY THAT WAS WRONG
 *
 * Three cards, each with a heading, a sentence of explanation and a button
 * that opened a form inside it. An accordion. On a laptop that is a tidy way
 * to put three things on one page; on a phone it is a screen where most of
 * what you can see is description of things you are not doing, the form you
 * want is below the fold, and opening one pushes the others around.
 *
 * A person arriving here is ONE of those things. They are driving today, or
 * they are on the counter. They are not comparing the options. So the choice
 * is one tap across the top, the chosen thing fills the screen, and the words
 * explaining the others are gone, because the tab already says what it is.
 *
 * NOT A SET OF BUTTONS. The whole control is one object with one outline and a
 * filled slot that moves: that is what says "these are alternatives, one is
 * on" rather than "here are three things you could press", which is what a row
 * of separate buttons says.
 */
import React from "react";
import { Pressable, Text, View } from "react-native";

import { useColours } from "./palette";
import { TAP, radius, space, type } from "./theme";

export type Choice<T extends string> = {
  value: T;
  label: string;
  /** Drawn above the label. A tab with a mark is found without reading. */
  icon?: React.ReactNode;
};

export function Switch<T extends string>({
  value,
  choices,
  onPick,
}: {
  value: T;
  choices: Choice<T>[];
  onPick: (value: T) => void;
}) {
  const c = useColours();
  return (
    <View
      style={{
        flexDirection: "row",
        backgroundColor: c.tint,
        borderRadius: radius.card,
        padding: space.tight,
        gap: space.tight,
      }}
    >
      {choices.map((choice) => {
        const on = choice.value === value;
        return (
          <Pressable
            key={choice.value}
            onPress={() => onPick(choice.value)}
            accessibilityRole="tab"
            accessibilityState={{ selected: on }}
            style={({ pressed }) => ({
              flex: 1,
              minHeight: TAP,
              flexDirection: "row",
              alignItems: "center",
              justifyContent: "center",
              gap: space.snug,
              borderRadius: radius.card - space.tight,
              // The filled slot. `action` and `onAction` as a pair, because a
              // fill names its own ink: see theme.ts.
              backgroundColor: on ? c.action : "transparent",
              opacity: pressed ? 0.85 : 1,
            })}
          >
            {choice.icon}
            <Text
              style={[
                type.strong,
                { color: on ? c.onAction : c.soft, fontSize: 15 },
              ]}
              numberOfLines={1}
            >
              {choice.label}
            </Text>
          </Pressable>
        );
      })}
    </View>
  );
}
