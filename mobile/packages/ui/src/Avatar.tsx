/**
 * The drawn face everybody in this product has, on the phone as on the laptop.
 *
 * THE SAME FACE, WHICH IS THE WHOLE POINT
 *
 * The first version of this file hand rolled its own blobs: a hash, a noise
 * function and some quadratic curves, which looked perfectly good on its own
 * and was a different person from the one the dispensary's screens draw for
 * the same name. An avatar that is one thing in the app and another in the
 * till is worse than no avatar, because it reads as two different people.
 *
 * So it is the same library, with the same seed and the same options as
 * `frontend/src/components/Blobatar.tsx`: `blobatar` has no dependencies and
 * returns a string of SVG, and `react-native-svg` renders a string of SVG.
 * Nothing had to be ported and nothing can drift.
 *
 * NOTHING TO STORE, UPLOAD OR MODERATE. A pharmacy is not a social network.
 * Every person is drawn from a string, the same face for ever, and two people
 * with the same initials look nothing alike. See that file's note.
 *
 * The seed is the person's own display name, matching `defaultSeed` there, so
 * somebody who has never opened a profile page still has a face of their own
 * the first time they sign in, and the same one on every device.
 */
import { blobatar } from "blobatar";
import React, { useMemo } from "react";
import { View } from "react-native";
import { SvgXml } from "react-native-svg";

import { useColours } from "./palette";

/** What a person is drawn from when they have not picked a seed.
 *
 *  Kept identical to the web's `defaultSeed`, including the fallbacks, so one
 *  person is one face whichever screen they are looked at on.
 */
export function defaultSeed(
  name?: string | null,
  id?: number | string,
): string {
  const said = (name ?? "").trim();
  if (said) return said;
  // Somebody with no name on record still gets a face rather than a hole.
  return id != null ? `user-${id}` : "somebody";
}

export function Avatar({
  seed,
  name,
  id,
  size = 44,
}: {
  /** The chosen seed. Empty or missing falls back to the name. */
  seed?: string | null;
  name?: string | null;
  id?: number | string;
  size?: number;
}) {
  const c = useColours();
  const use = (seed ?? "").trim() || defaultSeed(name, id);

  // Drawn once per seed. It is a few hundred bytes of SVG and the seed does
  // not change while the screen is open.
  const svg = useMemo(
    () => blobatar(use, { background: "circle" }),
    [use],
  );

  return (
    <View
      style={{
        width: size,
        height: size,
        borderRadius: size / 2,
        overflow: "hidden",
        // Behind the face, for the moment before the SVG paints and for the
        // circle's own antialiased edge.
        backgroundColor: c.tint,
      }}
      // The face carries nothing a screen reader needs that the name beside
      // it does not already give, and reading out "avatar" before every row
      // is noise.
      accessibilityElementsHidden
      importantForAccessibility="no-hide-descendants"
    >
      <SvgXml xml={svg} width={size} height={size} />
    </View>
  );
}
