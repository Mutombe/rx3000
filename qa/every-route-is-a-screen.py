# -*- coding: utf-8 -*-
"""Every file in an app's routes folder is a screen the router can draw.

THE FAILURE THIS CATCHES, WHICH KILLED THE APP ON A REAL PHONE TWICE

expo-router is file-based: EVERY file under `app/` is a route, and every route
must default-export a React component. A helper dropped in there because it
belonged to that app is not a helper, it is a broken route.

`app/notify.ts` exported two functions and no component. The router built a
route out of it, found nothing to draw, and the app died on launch with
"RX5000 keeps stopping" and no other message anywhere.

It typechecked. expo-doctor gave it 18 of 18. Metro bundled it without a
word. It built in the cloud, installed, and drew its icon. Every signal
available short of running it on a handset said the app was fine.

WHAT THIS CHECKS

Each file under `app/` either default-exports something, or is one of the few
names expo-router itself defines (+html, +not-found, +native-intent). Anything
else belongs in `lib/`, and the message says so, because the fix is to move
the file rather than to add a component to it.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APPS = ROOT / "mobile" / "apps"

#: Files expo-router owns, which do not need a component.
ROUTER_OWNS = {"+html", "+not-found", "+native-intent", "+middleware"}

DEFAULT = re.compile(r"^\s*export\s+default\b", re.M)


def faults() -> list[str]:
    bad: list[str] = []
    if not APPS.is_dir():
        return ["mobile/apps is missing"]

    for app_dir in sorted(p for p in APPS.iterdir() if p.is_dir()):
        routes = app_dir / "app"
        if not routes.is_dir():
            bad.append(f"{app_dir.name} has no app/ directory, so it has no "
                       f"routes at all")
            continue
        screens = 0
        for path in sorted(routes.rglob("*")):
            if not path.is_file():
                continue
            if path.suffix not in (".ts", ".tsx", ".js", ".jsx"):
                bad.append(
                    f"{app_dir.name}: {path.relative_to(routes)} is in the "
                    f"routes folder and is not a module at all")
                continue
            if path.stem in ROUTER_OWNS:
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue
            if DEFAULT.search(text):
                screens += 1
                continue
            bad.append(
                f"{app_dir.name}: app/{path.relative_to(routes)} has no "
                f"default export. expo-router makes a route of every file in "
                f"app/ and draws its default export; this one has nothing to "
                f"draw and the app dies on launch. Move it to "
                f"{app_dir.name}/lib/.")
        if not screens:
            bad.append(f"{app_dir.name} has no drawable route")
    return bad


def report() -> int:
    bad = faults()
    if not bad:
        count = sum(1 for app in APPS.iterdir() if (app / "app").is_dir()
                    for f in (app / "app").rglob("*") if f.is_file())
        print(f"ok  all {count} file(s) in the routes folders are screens the "
              f"router can draw; nothing else is hiding in there")
        return 0
    print(f"\nFAIL  {len(bad)} file(s) the router cannot draw\n")
    for line in bad:
        print("  " + line)
    print("\n  This typechecks, bundles, builds, installs and draws its icon.")
    print("  It fails only when somebody opens it.")
    return 1


def plant() -> int:
    """Put a helper back among the routes, which is how it happened."""
    stray = APPS / "patient" / "app" / "notify.ts"
    stray.write_text(
        "export function askToBeTold() {\n  return 'on';\n}\n",
        encoding="utf-8")
    try:
        bad = faults()
    finally:
        stray.unlink(missing_ok=True)
    if not bad:
        print("FAIL  a module with no component was put in the routes folder "
              "and this said nothing")
        return 1
    print(f"ok  planted fault caught: {bad[0]}")
    return 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report())
