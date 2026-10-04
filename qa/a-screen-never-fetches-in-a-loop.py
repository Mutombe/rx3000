# -*- coding: utf-8 -*-
"""No screen in the phone app spins for ever, and none fetches in a loop.

WHY A SHAPE GUARD AND NOT A TEST

Both of this app's loading bugs were the same KIND of mistake: a shape copied
or reached for, correct at every call site, wrong in the hook. Neither showed
up as an error. The first sat on a spinner for ever and the second fetched for
ever, and a test of one screen would have passed on both.

  THE FIRST. Every screen wrote `const [busy, setBusy] = useState(true)` with
  `if (!token) return;` at the top of its own loader, so the line that cleared
  the flag was skipped and a screen opened before the keystore had been read
  never stopped waiting. The user reported it as "the spinner keeps spinning".

  THE SECOND, which was worse and was introduced by the fix. `useLoad` listed
  `onExpired` in its `useCallback` dependencies. It is written at every call
  site as an inline arrow, so it is a new function on every render, so the
  callback was new on every render, so the effect that calls it fired on every
  render: fetch, set state, re-render, fetch again, for as long as the screen
  was open. The screen looked finished and hammered the API on a country's
  mobile data.

So what is checked here is the SHAPE, in the two places it can come back:

  1. `lib/useLoad.ts` decides when to fetch from VALUES only. A function is
     never a reason to fetch again. `fetch`, `onExpired` and `data` must not
     appear in the dependency array that drives the effect.

  2. No screen does its own mount time fetching or holds its own loading flag.
     Every screen that reads goes through the hook, so there is one place for
     this to be got right and one place to look when it is not.

Reads the source. No server, no bundler and no device, which is the point: it
runs in under a second on every change to these files.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "mobile" / "apps" / "rx5000"
HOOK = APP / "lib" / "useLoad.ts"
SCREENS = APP / "app"

#: Screens with no mount time read of their own. A door and a form take what
#: they need from the route and from the person in front of them.
NOTHING_TO_FETCH = {"_layout.tsx", "sign-in.tsx", "work.tsx", "ask.tsx",
                    "scanner.tsx"}


def strip_comments(src: str) -> str:
    """Comments say what must not be done, so they are not evidence of it."""
    src = re.sub(r"/\*.*?\*/", "", src, flags=re.S)
    return re.sub(r"^\s*(//|\*|/\*\*).*$", "", src, flags=re.M)


def the_hook() -> list[str]:
    bad: list[str] = []
    if not HOOK.exists():
        return [f"{HOOK.name} is gone; every screen will grow its own loader "
                f"again, which is the state this hook was written to end"]
    src = strip_comments(HOOK.read_text(encoding="utf-8"))

    # The dependency array of the useCallback that owns the fetching.
    arrays = re.findall(r"\[\s*enabled\s*,?[^\]]*\]", src)
    if not arrays:
        bad.append("useLoad no longer keys its fetching on `enabled`, so a "
                   "screen with no token yet cannot say so and will spin")
    for found in arrays:
        for banned, why in (
            ("fetch", "it is a new arrow on every render, so the effect fires "
                      "on every render and the screen fetches for ever"),
            ("onExpired", "it is a new arrow on every render, so the effect "
                          "fires on every render and the screen fetches for "
                          "ever"),
            ("data", "every successful fetch becomes the reason for the next "
                     "one"),
        ):
            if re.search(rf"\b{banned}\b", found):
                bad.append(f"useLoad lists `{banned}` as a reason to fetch: "
                           f"{why}")

    # And the flags must be cleared by every path, which is one `finally`.
    if "finally" not in src:
        bad.append("useLoad clears its loading flags without a `finally`, so "
                   "a path that returns early leaves a screen waiting for "
                   "ever; that was the original bug")
    return bad


def the_screens() -> list[str]:
    bad: list[str] = []
    for screen in sorted(SCREENS.rglob("*.tsx")):
        name = screen.name
        src = strip_comments(screen.read_text(encoding="utf-8"))

        # The old shape, exactly.
        if re.search(r"useState(<[^>]*>)?\(\s*true\s*\)", src):
            if not re.search(r"useState(<[^>]*>)?\(\s*true\s*\)\s*;?\s*//\s*not loading",
                             src):
                bad.append(f"{name}: holds a `useState(true)` flag. That is "
                           f"the spinner that never stopped; loading belongs "
                           f"to useLoad")

        # A full screen spinner is the opposite of a scoped skeleton and is
        # the rule the whole app was rewritten against.
        if "<Waiting" in src:
            bad.append(f"{name}: draws a full screen <Waiting>. Only the "
                       f"spots where fetched values land may wait, and they "
                       f"wait as skeletons")

        # Mount time fetching outside the hook.
        fetches = re.search(r"useEffect\((?:[^;]|;)*?\.then\(", src)
        if fetches and name not in NOTHING_TO_FETCH:
            bad.append(f"{name}: fetches in its own useEffect. Every read "
                       f"goes through useLoad, so there is one place for this "
                       f"to be right")

        # A screen that reads and does not use the hook.
        reads = re.search(r"\b(patient|driver|staff|scanner)\.\w+\(", src)
        if reads and name not in NOTHING_TO_FETCH and "useLoad" not in src:
            bad.append(f"{name}: calls the API but does not use useLoad, so "
                       f"it has invented its own loading state again")
    return bad


def faults() -> list[str]:
    return the_hook() + the_screens()


def report() -> int:
    bad = faults()
    if not bad:
        n = len(list(SCREENS.rglob("*.tsx")))
        print(f"ok  useLoad decides when to fetch from values only, clears "
              f"its flags by every path, and all {n} screens read through it: "
              f"no screen holds a loading flag, draws a full screen spinner, "
              f"or fetches in its own effect")
        return 0
    print(f"\nFAIL  {len(bad)} way(s) a screen can spin or fetch for ever\n")
    for line in bad:
        print("  " + line)
    return 1


def plant() -> int:
    """Put `onExpired` back in the dependency array, which is the bug exactly.

    Written to the file and taken out again, because this guard reads source
    and there is nothing else to intercept.
    """
    src = HOOK.read_text(encoding="utf-8")
    broken = src.replace("    [enabled, ...deps],",
                         "    [enabled, onExpired, ...deps],", 1)
    if broken == src:
        print("FAIL  could not plant: useLoad's dependency array has moved, "
              "so this guard may be reading the wrong thing")
        return 1
    HOOK.write_text(broken, encoding="utf-8")
    try:
        bad = faults()
    finally:
        HOOK.write_text(src, encoding="utf-8")
    if not bad:
        print("FAIL  a function was made a reason to fetch again and this "
              "said nothing")
        return 1
    print(f"ok  planted fault caught: {bad[0]}")
    return 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report())
