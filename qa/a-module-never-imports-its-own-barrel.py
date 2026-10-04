# -*- coding: utf-8 -*-
"""Nothing in the shared UI package imports the entry point that exports it.

WHY THIS IS WORTH A GUARD OF ITS OWN

Three builds were lost in one session to the shape of a module rather than to
anything in it, and each one cost a cloud build, a download and a reinstall to
find:

  A native module re-exported from the shared entry point into an app that did
  not declare it. Metro resolved it from the hoisted workspace copy, bundled
  2.97 MB of JavaScript referencing a module the binary did not contain, and
  the app installed, showed its icon and died. That one has its own guard now:
  an-app-ships-every-module-it-imports.py.

  A helper left in the routes folder with no default export, which expo-router
  routes anyway. every-route-is-a-screen.py.

  Screens importing session state back out of the layout that renders them,
  which is a cycle, and which expo-router reports as a route "missing the
  required default export" about a file that plainly has one.

This is the third shape. `index.tsx` re-exports `Avatar.tsx` and `Pin.tsx`, and
both of them reached back for `useColours` with `import { useColours } from
"./index"`. Index starts, requires Avatar, Avatar requires index, index is half
built and hands back what it has so far, which is nothing.

IT HAPPENS TO WORK, WHICH IS THE DANGEROUS PART. Babel's module transform turns
a named import into a property read at the point of USE, and these are used
inside a component body long after every module has finished loading. So the
cycle is invisible until somebody calls one at module scope, or a bundler
changes its interop, and then an app that has shipped stops starting.

THE RULE, which is what this checks: a leaf imports a leaf. Nothing imports the
barrel. Shared state lives in its own small module and both the barrel and the
leaves import that.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MOBILE = ROOT / "mobile"

#: The entry points other modules in the same folder must never reach back for.
#: A folder's barrel is for the OUTSIDE; inside it, the leaves are the API.
BARRELS = {"index.tsx", "index.ts"}


def imports_of(src: str) -> list[str]:
    """Every relative module this file pulls in, comments stripped.

    A comment that names the mistake is not the mistake, and the file that
    documents this rule names `"./index"` in order to explain it.
    """
    src = re.sub(r"/\*.*?\*/", "", src, flags=re.S)
    src = re.sub(r"^\s*//.*$", "", src, flags=re.M)
    found = re.findall(r"""from\s+["'](\.[^"']*)["']""", src)
    found += re.findall(r"""import\s+["'](\.[^"']*)["']""", src)
    return found


def resolves_to_barrel(where: Path, spec: str) -> bool:
    """Whether a relative import lands on its own folder's entry point."""
    target = (where.parent / spec).resolve()
    if target.name in {"index", "index.tsx", "index.ts"}:
        return True
    # A bare folder import, like "..", resolves to that folder's index.
    if target.is_dir():
        return any((target / b).exists() for b in BARRELS)
    return False


def faults() -> list[str]:
    bad: list[str] = []
    looked = 0
    for folder in sorted(MOBILE.glob("packages/*/src")):
        barrel = next((folder / b for b in BARRELS if (folder / b).exists()),
                      None)
        if barrel is None:
            continue
        for leaf in sorted(folder.rglob("*.ts*")):
            if leaf.name in BARRELS:
                continue
            looked += 1
            for spec in imports_of(leaf.read_text(encoding="utf-8")):
                if resolves_to_barrel(leaf, spec):
                    bad.append(
                        f"{folder.parent.name}/{leaf.name} imports "
                        f"{spec!r}, which is the entry point that exports it. "
                        f"That is a cycle: the entry point hands back nothing "
                        f"while it is still building. Put the shared thing in "
                        f"its own module and import that")
    if not looked:
        bad.append("no shared package modules were found to check, so this "
                   "guard is looking in the wrong place")
    return bad


def report() -> int:
    bad = faults()
    if not bad:
        n = sum(1 for f in MOBILE.glob("packages/*/src")
                for _ in f.rglob("*.ts*"))
        print(f"ok  none of the {n} module(s) in the shared packages imports "
              f"the entry point that exports it; the leaves import the "
              f"leaves and nothing imports the barrel")
        return 0
    print(f"\nFAIL  {len(bad)} circular import(s) through a package's entry "
          f"point\n")
    for line in bad:
        print("  " + line)
    return 1


def plant() -> int:
    """Point a leaf back at the barrel, which is exactly how it was written."""
    leaf = MOBILE / "packages" / "ui" / "src" / "Pin.tsx"
    src = leaf.read_text(encoding="utf-8")
    broken = src.replace('from "./palette";', 'from "./index";', 1)
    if broken == src:
        print("FAIL  could not plant: Pin.tsx no longer imports the palette, "
              "so this guard may be reading the wrong thing")
        return 1
    leaf.write_text(broken, encoding="utf-8")
    try:
        bad = faults()
    finally:
        leaf.write_text(src, encoding="utf-8")
    if not bad:
        print("FAIL  a leaf was pointed back at its own barrel and this said "
              "nothing")
        return 1
    print(f"ok  planted fault caught: {bad[0]}")
    return 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report())
