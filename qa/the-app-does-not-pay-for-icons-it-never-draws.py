# -*- coding: utf-8 -*-
"""The 944 KB icon font stays out, for exactly as long as nothing draws it.

WHAT WAS MEASURED

An Android export was 10.55 MB: a 9,405 KB JavaScript bundle and 1.1 MB of
assets. 944 KB of that was `MaterialSymbols_400Regular.ttf`, the second
largest file in the whole download, 8.7% of it, and more than three times the
281 KB of all four Manrope faces, which are the typeface this product actually
sets every screen and every printed document in.

No screen draws a Material Symbol. The icons are Phosphor.

It arrived because `expo-router` requires `expo-symbols`, which imports that
font for each of its weights, and the only caller is the native tab bar's icon
converter. This app has no tab bar; it is a Stack with rows in it. Metro
bundles the static graph and does not shake trees, so a `require` that is
reachable and never executed still brings its assets down a Zimbabwean mobile
connection. `metro.config.js` redirects the font package to a stub and the
export is 9.63 MB.

WHY A GUARD AND NOT A COMMENT, IN BOTH DIRECTIONS

The saving is invisible once taken, and so is its loss. Two different people
can each break this and neither would see anything wrong:

  SOMEBODY ADOPTS NativeTabs. The converter then runs for real, asks for a
  font that resolves to an empty stub, and gets nothing. Blank tab icons, or a
  throw, a long way from the config that caused it. The right move at that
  point is to delete the redirect and take the 944 KB back KNOWINGLY, and this
  guard is what makes that a decision instead of a bug.

  SOMEBODY TIDIES THE REDIRECT AWAY, because it is unusual and nothing
  obviously needs it. The download silently goes back to 10.55 MB. Nothing
  fails, nothing looks different, and the only evidence is a number nobody
  measures twice.

So the rule has two halves and this checks both: the redirect is present while
nothing uses native tabs, and absent if anything does.

This is the same argument as plugins/only-the-chips-phones-have.js, which
keeps 59 MB of Intel libraries out of the APK, and the same reason it throws
rather than returns quietly when it cannot do its job.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "mobile" / "apps" / "rx5000"
METRO = APP / "metro.config.js"
STUB = APP / "metro" / "the-icon-font-no-screen-uses.js"

#: The font package the redirect is aimed at.
FONT = "@expo-google-fonts/material-symbols"

#: What it would mean for something to actually need it. `NativeTabs` is
#: expo-router's native tab bar, whose icon converter is the only caller, and
#: a direct import of expo-symbols is somebody drawing one on purpose.
NEEDS_IT = (
    (r"\bNativeTabs\b", "expo-router's NativeTabs"),
    (r"""["']expo-symbols["']""", "a direct import of expo-symbols"),
    (r"""["']expo-router/native-tabs["']""", "expo-router/native-tabs"),
)


def without_comments(src: str) -> str:
    """Code only. A comment explaining the rule is not a breach of it.

    Both files that document this name `NativeTabs` and `expo-symbols` in
    order to explain why they are absent, so a guard reading comments would
    fail on its own explanation.
    """
    src = re.sub(r"/\*.*?\*/", "", src, flags=re.S)
    return re.sub(r"^\s*//.*$", "", src, flags=re.M)


def drawn_anywhere() -> list[str]:
    """Every place the app genuinely reaches for a Material Symbol."""
    found: list[str] = []
    for src in sorted(APP.rglob("*.ts*")):
        if any(p in {"node_modules", ".expo"} for p in src.parts):
            continue
        code = without_comments(src.read_text(encoding="utf-8"))
        for pattern, says in NEEDS_IT:
            if re.search(pattern, code):
                found.append(f"{src.relative_to(ROOT).as_posix()} uses {says}")
    return found


def redirect_is_in_place() -> bool:
    if not METRO.exists():
        return False
    return FONT in without_comments(METRO.read_text(encoding="utf-8"))


def faults() -> list[str]:
    bad: list[str] = []

    if not METRO.exists():
        return [f"{METRO.relative_to(ROOT).as_posix()} is missing, so this "
                f"guard cannot tell what the bundle carries"]

    redirected = redirect_is_in_place()
    drawn = drawn_anywhere()

    if redirected and drawn:
        for line in drawn:
            bad.append(
                f"{line}, while metro.config.js still redirects {FONT} to an "
                f"empty stub. The icons will be blank or will throw, a long "
                f"way from the config that caused it. Remove the redirect and "
                f"take the 944 KB back on purpose")

    if not redirected and not drawn:
        bad.append(
            f"metro.config.js no longer redirects {FONT}, and nothing in the "
            f"app draws a Material Symbol. That is 944 KB of icon font in "
            f"every download and every over-the-air update, 8.7% of it, for "
            f"an icon set no screen shows. Put the redirect back, or say here "
            f"why it is being paid for")

    if redirected and not STUB.exists():
        bad.append(
            f"metro.config.js redirects {FONT} to "
            f"{STUB.relative_to(ROOT).as_posix()}, which does not exist. "
            f"Every import of that font is now a module resolution error")

    return bad


def report() -> int:
    bad = faults()
    if not bad:
        if redirect_is_in_place():
            print("ok  the 944 KB Material Symbols font is redirected out of "
                  "the bundle and nothing in the app draws one; the export is "
                  "9.63 MB rather than 10.55 MB")
        else:
            print("ok  the app draws Material Symbols, so the font is paid "
                  "for deliberately and the redirect is correctly absent")
        return 0
    print(f"\nFAIL  {len(bad)} thing(s) about an icon font nobody looks at\n")
    for line in bad:
        print("  " + line)
    return 1


def plant() -> int:
    """Adopt native tabs on a screen and check the contradiction is caught."""
    screen = APP / "app" / "index.tsx"
    if not screen.exists():
        print("FAIL  could not plant: mobile/apps/rx5000/app/index.tsx is not "
              "there, so this guard is looking in the wrong place")
        return 1
    if not redirect_is_in_place():
        print("FAIL  could not plant: the redirect is not in metro.config.js, "
              "so there is no contradiction to create")
        return 1
    src = screen.read_text(encoding="utf-8")
    broken = src.replace(
        'import { View } from "react-native";',
        'import { View } from "react-native";\n'
        'import { NativeTabs } from "expo-router/native-tabs";',
        1)
    if broken == src:
        print("FAIL  could not plant: index.tsx no longer imports View from "
              "react-native, so this guard may be reading the wrong thing")
        return 1
    screen.write_text(broken, encoding="utf-8")
    try:
        bad = faults()
    finally:
        screen.write_text(src, encoding="utf-8")
    if not bad:
        print("FAIL  a screen took up native tabs while the font was stubbed "
              "out and this said nothing")
        return 1
    print(f"ok  planted fault caught: {bad[0]}")
    return 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report())
