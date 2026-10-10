# -*- coding: utf-8 -*-
"""No compiled JavaScript sits beside the TypeScript it was compiled from.

WHAT THIS IS FOR, WHICH IS NOT TIDINESS

`npm run typecheck` in `mobile/` was `tsc --build --force` against a tsconfig
that never said `noEmit`. So the command documented for CHECKING the app was a
command that COMPILED it, in place, writing a `.js` beside every source it
read. Eight files, and one of them was `app.config.js`.

Expo reads `app.config.js` IN PREFERENCE to `app.config.ts`.

So from that moment the app's configuration came from a frozen copy: the
permissions it asks for, the over-the-air manifest URL it fetches updates
from, the runtime version that decides whether a handset may accept a bundle,
and the EAS project id it builds under. Editing `app.config.ts` changed
nothing. Nothing warned, nothing failed, and nothing was wrong except which
file the build was reading. A bad `runtimeVersion` reaching handsets this way
is a crash on launch with no way back except a reinstall.

The shadowing is general rather than particular to that one file. Metro
resolves `.js` ahead of `.tsx`, so a stale `index.js` in `packages/ui/src`
serves an old copy of the design system to the bundler while the `.tsx` beside
it is the file everybody is editing. That is a bug with no symptom at the
place you would look for one.

TWO THINGS ARE CHECKED, AND THE SECOND IS THE IMPORTANT ONE

The debris: no `.js` next to a `.ts` or `.tsx` of the same name. This catches
the state after it has happened.

The cause: the workspace tsconfig still says `noEmit`, and the typecheck script
does not use `tsc --build`, which drives projects by their own settings and is
how `noEmit` came to be ignored in the first place. This catches it before it
happens, which is the only version of this guard worth having, because the
debris is invisible and the person who creates it has no reason to look.

HAND WRITTEN JAVASCRIPT IS FINE. `babel.config.js`, `metro.config.js` and the
two build plugins are JavaScript because the toolchain requires it, and none
of them has a TypeScript file of the same name. A `.js` is only ever a fault
here when it is sitting on top of a source.
"""
from __future__ import annotations

import json

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MOBILE = ROOT / "mobile"

#: Never walked. Dependencies, build output and the native projects are full
#: of compiled JavaScript that is meant to be there.
SKIP = {"node_modules", ".expo", "dist", "android", "ios", "build", ".git"}


def jsonc(text: str) -> dict:
    """Parse JSON with comments, without mistaking a path pattern for one.

    This walks the string rather than using a regex, and the reason is in the
    very file it reads: `"@rx5000/ui/*"` contains `/*`. A regex stripping
    block comments opens one there and runs to the next `*/`, which is inside
    the path mapping two lines below, swallowing both. The first version of
    this guard did exactly that and reported the config unparseable, which is
    a guard failing on the file it exists to approve.

    So a comment is only a comment OUTSIDE a string literal.
    """
    out: list[str] = []
    i, n = 0, len(text)
    in_string = False
    while i < n:
        ch = text[i]
        if in_string:
            out.append(ch)
            if ch == "\\" and i + 1 < n:          # an escape, taken whole
                out.append(text[i + 1])
                i += 2
                continue
            if ch == '"':
                in_string = False
            i += 1
            continue
        if ch == '"':
            in_string = True
            out.append(ch)
            i += 1
            continue
        if text.startswith("//", i):
            while i < n and text[i] != "\n":
                i += 1
            continue
        if text.startswith("/*", i):
            end = text.find("*/", i + 2)
            i = n if end == -1 else end + 2
            continue
        out.append(ch)
        i += 1
    return json.loads("".join(out))


def sources() -> list[Path]:
    """Every TypeScript file in the workspace that somebody edits."""
    found: list[Path] = []
    for path in MOBILE.rglob("*"):
        if not path.is_file():
            continue
        if any(part in SKIP for part in path.relative_to(MOBILE).parts):
            continue
        if path.suffix in {".ts", ".tsx"} and not path.name.endswith(".d.ts"):
            found.append(path)
    return sorted(found)


def shadows() -> list[str]:
    """A `.js` sitting on a `.ts` or `.tsx` of the same name."""
    bad: list[str] = []
    for src in sources():
        twin = src.with_suffix(".js")
        if not twin.exists():
            continue
        where = twin.relative_to(ROOT).as_posix()
        if twin.name == "app.config.js":
            bad.append(
                f"{where} exists beside {src.name}. Expo reads this file IN "
                f"PREFERENCE to the TypeScript one, so the app's permissions, "
                f"its update manifest URL, its runtime version and its EAS "
                f"project id are all being read from a compiled copy that "
                f"stopped changing when it was written. Delete it, and find "
                f"what emitted it")
        else:
            bad.append(
                f"{where} is a compiled copy of {src.name} sitting beside it. "
                f"Metro resolves .js ahead of .tsx, so the bundle is being "
                f"built from this and not from the file being edited. Delete "
                f"it, and find what emitted it")
    return bad


def the_cause() -> list[str]:
    """Whether the thing that emitted them can still do it."""
    bad: list[str] = []

    config = MOBILE / "tsconfig.json"
    if not config.exists():
        return [f"{config.relative_to(ROOT).as_posix()} is missing, so this "
                f"guard cannot tell whether the workspace typecheck emits"]

    # tsconfig permits comments, and this one is full of them on purpose.
    try:
        settings = jsonc(config.read_text(encoding="utf-8")).get(
            "compilerOptions", {})
    except json.JSONDecodeError as broken:
        return [f"mobile/tsconfig.json will not parse ({broken}), so nothing "
                f"can be said about whether it emits"]

    if settings.get("noEmit") is not True:
        bad.append(
            "mobile/tsconfig.json does not set `noEmit: true`. Running the "
            "workspace typecheck will compile every source beside itself, "
            "and one of the files it writes is app.config.js, which Expo "
            "then reads in preference to app.config.ts")

    package = MOBILE / "package.json"
    if package.exists():
        scripts = json.loads(package.read_text(encoding="utf-8")).get(
            "scripts", {})
        for name, line in scripts.items():
            if "tsc" in line and "--build" in line:
                bad.append(
                    f"the `{name}` script runs `tsc --build`, which drives "
                    f"each project by its own settings and ignores the "
                    f"`noEmit` above it. That is exactly how the compiled "
                    f"copy of app.config.ts came to be written. Use "
                    f"`tsc -p <config> --noEmit`")

    return bad


def faults() -> list[str]:
    return shadows() + the_cause()


def report() -> int:
    bad = faults()
    if not bad:
        n = len(sources())
        print(f"ok  none of the {n} TypeScript source(s) in mobile/ has a "
              f"compiled copy sitting on top of it, the workspace tsconfig "
              f"still says noEmit, and no script reaches for tsc --build")
        return 0
    print(f"\nFAIL  {len(bad)} compiled copy or cause of one\n")
    for line in bad:
        print("  " + line)
    return 1


def plant() -> int:
    """Write the exact file that caused this, and check it is noticed.

    `app.config.js`, because that is the one that did the damage, and because
    a guard that only catches the harmless cases is worse than none: it
    reports green on the state it exists to prevent.
    """
    real = MOBILE / "apps" / "rx5000" / "app.config.ts"
    if not real.exists():
        print("FAIL  could not plant: mobile/apps/rx5000/app.config.ts is not "
              "there, so this guard is looking in the wrong place")
        return 1
    fake = real.with_suffix(".js")
    if fake.exists():
        print(f"FAIL  could not plant: {fake.name} is already present, which "
              f"is the fault itself and should have been reported")
        return 1
    fake.write_text(
        "// Planted by qa/a-compiled-copy-never-shadows-its-source.py\n"
        "module.exports = { name: 'RX5000' };\n", encoding="utf-8")
    try:
        bad = shadows()
    finally:
        fake.unlink()
    if not bad:
        print("FAIL  a compiled app.config.js was written beside the real one "
              "and this said nothing")
        return 1
    print(f"ok  planted fault caught: {bad[0]}")
    return 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report())
