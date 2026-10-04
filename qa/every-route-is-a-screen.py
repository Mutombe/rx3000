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

AND THE SECOND SHAPE, WHICH COST ANOTHER BUILD

A route must not import another route. Every screen did
`import { useSession } from "./_layout"`, and the layout is the module
expo-router loads first and which renders the Stack that loads the screens. A
screen reaching back into it asks for a module still half way through being
evaluated.

That one does not fail where you would look either. The router reported

    Route "./pharmacies.tsx" is missing the required default export

about a file that plainly has one, then died inside expo-router itself with
"Cannot read property 'ErrorBoundary' of undefined", because what it had been
handed was undefined rather than a screen.

WHAT THIS CHECKS

Each file under `app/` either default-exports something or is one expo-router
itself defines (+html, +not-found, +native-intent); and no file under `app/`
imports another file under `app/`. Shared state goes in `lib/`, which both the
layout and the screens may import without anybody waiting on anybody.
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
#: A relative import, which is the only kind that can reach another route.
RELATIVE = re.compile(
    r"""^\s*(?:import|export)[^'"]*?from\s*['"](\.[^'"]+)['"]""", re.M)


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
            # A route reaching into another route. See the module note: this
            # presents as a missing default export on a file that has one.
            for spec in RELATIVE.findall(text):
                target = (path.parent / spec).resolve()
                try:
                    target.relative_to(routes.resolve())
                except ValueError:
                    continue
                bad.append(
                    f"{app_dir.name}: app/{path.relative_to(routes)} imports "
                    f"{spec!r}, which is another route. expo-router loads the "
                    f"layout first and it loads the screens, so a screen "
                    f"importing back out of one gets a module that is still "
                    f"being evaluated. Put the shared part in "
                    f"{app_dir.name}/lib/.")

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
    """Both shapes: a helper among the routes, and a route importing a route.

    Both are planted at once and both must be caught, because a guard that
    grew a second rule and only ever exercises the first is a guard that
    quietly covers half of what it claims.
    """
    stray = APPS / "patient" / "app" / "notify.ts"
    stray.write_text(
        "export function askToBeTold() {\n  return 'on';\n}\n",
        encoding="utf-8")
    screen = APPS / "patient" / "app" / "record.tsx"
    original = screen.read_text(encoding="utf-8")
    screen.write_text(
        original.replace('from "../lib/session"', 'from "./_layout"', 1),
        encoding="utf-8")
    try:
        bad = faults()
        caught = {
            "a module with no component": any("no default export" in b
                                              for b in bad),
            "a route importing a route": any("another route" in b
                                             for b in bad),
        }
    finally:
        stray.unlink(missing_ok=True)
        screen.write_text(original, encoding="utf-8")

    missed = [name for name, hit in caught.items() if not hit]
    if missed:
        print(f"FAIL  planted and not caught: {'; '.join(missed)}")
        return 1
    print(f"ok  both planted faults caught, e.g. {bad[0]}")
    return 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report())
