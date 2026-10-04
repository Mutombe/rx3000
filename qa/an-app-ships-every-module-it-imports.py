# -*- coding: utf-8 -*-
"""Nothing an app imports is missing from the app that ships it.

THE FAILURE THIS CATCHES, WHICH HAPPENED ON A REAL PHONE

The patient app installed, drew its icon, and died on launch with "RX5000
keeps stopping". No error anywhere before that: it typechecked, expo-doctor
gave it 18 of 18, the cloud build succeeded and Metro produced a 2.97 MB
bundle without a word.

The cause was one line in the shared package's entry point:

    export * from "./Map";          // Map.tsx imports react-native-webview

`react-native-webview` is a NATIVE module and only the staff app declared it.
Everything the shared entry point touches is touched by every app that imports
it, so the patient app's JavaScript required a native module that its binary
did not contain, and Android killed it at startup.

Nothing caught it because npm workspaces HOIST: the staff app's copy sits in
the root node_modules, so Metro resolved it, bundled it, and was right to.
The resolver's question is "can I find this file", and the question that
mattered was "will this module exist in that binary".

WHAT THIS CHECKS

Every bare module an app can reach through the shared packages is declared by
that app, or is one of the few that React Native itself provides. It reads the
imports rather than the bundle, because the bundle is exactly the artefact
that looked fine.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MOBILE = ROOT / "mobile"

#: Provided by the runtime, so nobody declares them.
GIVEN = {"react", "react-native", "react/jsx-runtime"}

#: Shared packages, and the file an app gets when it imports the package by
#: name. Anything reachable from here is reachable by EVERY consumer.
SHARED = {
    "@rx5000/ui": MOBILE / "packages/ui/src/index.tsx",
    "@rx5000/api": MOBILE / "packages/api/src/index.ts",
}

IMPORT = re.compile(
    r"""^\s*(?:import|export)[^'"]*?from\s*['"]([^'"]+)['"]""", re.M)
REQUIRE = re.compile(r"""\brequire\(\s*['"]([^'"]+)['"]\s*\)""")


def imports_of(path: Path) -> set[str]:
    """Bare and relative module specifiers in one file.

    Reads tolerantly: the tree carries .tsbuildinfo and other things a glob
    for TypeScript picks up and a UTF-8 decoder will not have.
    """
    if not path.is_file():
        return set()
    try:
        text = path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return set()
    return set(IMPORT.findall(text)) | set(REQUIRE.findall(text))


def reachable(entry: Path, seen: set[Path] | None = None) -> set[str]:
    """Every bare module reachable from a file, following relative imports."""
    seen = seen if seen is not None else set()
    if entry in seen or not entry.exists():
        return set()
    seen.add(entry)

    bare: set[str] = set()
    for spec in imports_of(entry):
        if not spec.startswith("."):
            bare.add(spec)
            continue
        target = (entry.parent / spec).resolve()
        for suffix in ("", ".ts", ".tsx", ".js", "/index.ts", "/index.tsx"):
            candidate = Path(str(target) + suffix)
            if candidate.is_file():
                bare |= reachable(candidate, seen)
                break
    return bare


def package_of(spec: str) -> str:
    """`expo-router/entry` -> `expo-router`, `@a/b/c` -> `@a/b`."""
    bits = spec.split("/")
    return "/".join(bits[:2]) if spec.startswith("@") else bits[0]


def faults() -> list[str]:
    bad: list[str] = []
    for app_dir in sorted((MOBILE / "apps").iterdir()):
        manifest = app_dir / "package.json"
        if not manifest.is_file():
            continue
        declared = set(json.loads(manifest.read_text())
                       .get("dependencies", {}))

        # What the app itself writes, plus everything the shared entry points
        # drag in behind it.
        needed: set[str] = set()
        screens = [f for pattern in ("*.ts", "*.tsx")
                   for f in (app_dir / "app").rglob(pattern)]
        for screen in screens:
            needed |= {package_of(s) for s in imports_of(screen)
                       if not s.startswith(".")}
        for name, entry in SHARED.items():
            if name in declared or name in needed:
                needed |= {package_of(s) for s in reachable(entry)}

        for module in sorted(needed):
            if module in GIVEN or module in declared:
                continue
            # A deep import of a shared package is fine: it is only loaded by
            # the app that wrote it, which is the whole point of the fix.
            if module in SHARED:
                continue
            bad.append(
                f"{app_dir.name}: imports {module!r} and does not declare it. "
                f"npm workspaces hoist, so Metro will resolve it and the "
                f"binary will not contain it.")
    return bad


def report() -> int:
    bad = faults()
    if not bad:
        apps = [p.name for p in (MOBILE / "apps").iterdir() if p.is_dir()]
        print(f"ok  {', '.join(sorted(apps))} each declare every module they "
              f"can reach, their own and the shared packages' both")
        return 0
    print(f"\nFAIL  {len(bad)} module(s) an app imports and does not ship\n")
    for line in bad:
        print("  " + line)
    print("\n  This does not fail the bundle. It installs, draws its icon")
    print("  and dies on launch, which is where it was found the first time.")
    return 1


def plant() -> int:
    """Put the re-export back and watch the patient app lose its footing."""
    index = SHARED["@rx5000/ui"]
    original = index.read_text(encoding="utf-8")
    index.write_text(
        original.replace('export * from "./theme";',
                         'export * from "./theme";\nexport * from "./Map";', 1),
        encoding="utf-8")
    try:
        bad = faults()
    finally:
        index.write_text(original, encoding="utf-8")
    if not bad:
        print("FAIL  the shared entry point was made to re-export a native "
              "module again and this said nothing")
        return 1
    print(f"ok  planted fault caught: {bad[0]}")
    return 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report())
