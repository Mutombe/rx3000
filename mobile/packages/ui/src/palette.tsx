/**
 * The palette, and the one hook everything reads it through.
 *
 * ITS OWN MODULE BECAUSE OF A CIRCULAR IMPORT, which is not a tidiness
 * argument in this repository. It lived in `index.tsx`, and `Avatar.tsx` and
 * `Pin.tsx` both reached back for it with `import { useColours } from
 * "./index"` while `index.tsx` was re-exporting them. That is a cycle:
 * index starts, requires Avatar, Avatar requires index, which is half built
 * and hands back what it has so far, which is nothing.
 *
 * It happens to work today because Babel's module transform turns a named
 * import into a property read at the point of USE, and these are only used
 * inside a component body, long after every module has finished. That is a
 * guarantee nobody should be relying on. This session lost three builds to
 * module shape: a native module re-exported from this entry point into an app
 * that did not declare it, a route file with no default export, and screens
 * importing session state back out of the layout they were rendered by, which
 * expo-router reported as a route "missing the required default export" about
 * a file that had one. Each cost a cloud build and a reinstall to find.
 *
 * So the leaf imports the leaf, nothing imports the barrel, and the cycle
 * cannot come back.
 */
import React, { createContext, useContext } from "react";
import { useColorScheme } from "react-native";

import { colours, type Colours } from "./theme";

const Palette = createContext<Colours>(colours("light"));

/** Wraps an app so everything under it reads the same palette. */
export function Skin({ children }: { children: React.ReactNode }) {
  const scheme = useColorScheme() === "dark" ? "dark" : "light";
  return (
    <Palette.Provider value={colours(scheme)}>{children}</Palette.Provider>
  );
}

export const useColours = () => useContext(Palette);
