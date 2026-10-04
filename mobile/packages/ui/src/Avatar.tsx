/**
 * A person's mark, drawn from their own name and nothing else.
 *
 * WHY IT IS GENERATED HERE RATHER THAN FETCHED
 *
 * Every hosted avatar service is a request to somebody else's server, made
 * from a pharmacy's connection, carrying the one thing that identifies the
 * person it is about. That is a privacy leak dressed as a picture: a third
 * party learns which patients opened an app and when. It is also a blank
 * circle on a dead line, which is most of this country's connections some of
 * the time.
 *
 * So the mark is computed from a seed, on the handset, in about a
 * millisecond. The same person always gets the same mark on every device,
 * because the seed is their own identifier and the arithmetic is fixed.
 *
 * WHY BLOBS AND NOT INITIALS
 *
 * Initials collide constantly in a pharmacy's book: two Tendai Moyos is a
 * Tuesday. A shape and a colour pair are recognised without being read, which
 * is what an avatar is for, and they carry no meaning somebody could take
 * offence at or read as a face.
 */
import React, { useMemo } from "react";
import { View } from "react-native";
import Svg, { Path, Circle } from "react-native-svg";

import { useColours } from "./index";

/** A small, fast, stable hash. Same seed, same mark, on every handset. */
function hashed(seed: string): number {
  let h = 2166136261;
  for (let i = 0; i < seed.length; i++) {
    h ^= seed.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return h >>> 0;
}

/** A blob: a closed path of points pushed out from a centre by varying radii. */
function blob(rng: () => number, size: number, wobble: number): string {
  const points = 6;
  const middle = size / 2;
  const base = size * 0.38;
  const at: [number, number][] = [];
  for (let i = 0; i < points; i++) {
    const angle = (i / points) * Math.PI * 2;
    const r = base * (1 - wobble / 2 + rng() * wobble);
    at.push([middle + Math.cos(angle) * r, middle + Math.sin(angle) * r]);
  }
  // Closed and smoothed through the midpoints, so it reads as a shape rather
  // than as a polygon somebody forgot to round.
  let d = "";
  for (let i = 0; i < at.length; i++) {
    const now = at[i]!;
    const next = at[(i + 1) % at.length]!;
    const mid: [number, number] = [
      (now[0] + next[0]) / 2,
      (now[1] + next[1]) / 2,
    ];
    d += i === 0 ? `M${mid[0]},${mid[1]}` : "";
    const after = at[(i + 2) % at.length]!;
    const nextMid: [number, number] = [
      (next[0] + after[0]) / 2,
      (next[1] + after[1]) / 2,
    ];
    d += `Q${next[0]},${next[1]} ${nextMid[0]},${nextMid[1]}`;
  }
  return d + "Z";
}

export function Avatar({
  seed,
  size = 44,
}: {
  seed: string;
  size?: number;
}) {
  const c = useColours();

  const { front, back, shapes } = useMemo(() => {
    let state = hashed(seed || "rx5000") || 1;
    const rng = () => {
      // xorshift. Deterministic, and nothing here needs more than that.
      state ^= state << 13;
      state ^= state >>> 17;
      state ^= state << 5;
      return ((state >>> 0) % 10000) / 10000;
    };
    // Hues taken around the wordmark's navy rather than the whole wheel: a
    // set of avatars should look like one product, not like a paint chart.
    // The logo's red is excluded, because red in this product means stop.
    const hue = 196 + Math.floor(rng() * 80);        // blue through indigo
    return {
      back: `hsl(${hue}, 46%, 92%)`,
      front: `hsl(${hue}, 54%, 38%)`,
      shapes: [blob(rng, size, 0.5), blob(rng, size, 0.75)],
    };
  }, [seed, size]);

  return (
    <View
      style={{
        width: size,
        height: size,
        borderRadius: size / 2,
        overflow: "hidden",
        backgroundColor: c.tint,
      }}
    >
      <Svg width={size} height={size}>
        <Circle cx={size / 2} cy={size / 2} r={size / 2} fill={back} />
        <Path d={shapes[0]!} fill={front} opacity={0.45} />
        <Path d={shapes[1]!} fill={front} opacity={0.9} />
      </Svg>
    </View>
  );
}
