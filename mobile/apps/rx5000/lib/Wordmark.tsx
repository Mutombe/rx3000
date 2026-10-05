/**
 * The actual wordmark, rather than the word typed out.
 *
 * The door said `<Title>RX5000</Title>`: the name set in Manrope Extrabold,
 * which is the heading style every other screen uses for "Repeats due" and
 * "My record". So the one screen that exists to say whose product this is was
 * saying it in the same voice as a section label, and the mark itself, which
 * the printed documents and the staff web app both carry, appeared nowhere.
 *
 * TWO FILES, because the mark is navy ink and navy ink disappears on a near
 * black page. The dark variant is the one the staff web app already ships for
 * the same reason; taking it from there rather than recolouring keeps one
 * artwork across paper, laptop and phone.
 *
 * Bundled, not fetched. These are phones on Zimbabwean mobile data and the
 * first thing somebody sees should not wait on a round trip.
 */
import React from "react";
import { Image, useColorScheme } from "react-native";

//: The artwork is 471x149, so the height follows from the width rather than
//: being guessed at: a wordmark with its proportions altered is a wordmark
//: somebody has damaged.
const RATIO = 149 / 471;

export function Wordmark({ width = 168 }: { width?: number }) {
  const dark = useColorScheme() === "dark";
  return (
    <Image
      source={
        dark
          ? require("../assets/wordmark-dark.png")
          : require("../assets/wordmark.png")
      }
      style={{ width, height: width * RATIO }}
      resizeMode="contain"
      accessibilityLabel="RX5000"
    />
  );
}
