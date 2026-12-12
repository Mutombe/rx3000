"""Nothing in this codebase is defined twice at the top of its own module.

WHAT THIS IS FOR.

`member_standing` already held `_remember(key, answer)` - the held-answer
cache that stops a lookup and the Add that follows it both paying for the
same funder call. A second `_remember(db, patient, fund)` was written at
the bottom of the same module for an unrelated job.

PYTHON REBINDS THE NAME AND SAYS NOTHING. The first function stopped
existing. Every `_remember(remember, answer)` became a call to the new
one with two arguments and raised TypeError inside the sweep, which then
reported that the administrator had nobody on the membership at all.

It shipped. A dispenser at the counter was told a working card was
unknown, on both the console and the patient form:

    "FIRST MUTUAL HEALTH ZWG have nobody on this membership number under
     00, 01, 02, 03, 04, 05."

There is no error to find after the fact: the module imports cleanly, the
tests that touch the surviving function pass, and the one that vanished
is simply gone. The only moment it is visible is the moment it is typed.
"""
from __future__ import annotations

import ast
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
LOOK_IN = [ROOT / "backend" / "app"]

# A module may legitimately rebind a name: a typing-only import, a
# conditional definition, a property and its setter. Only a SECOND plain
# def/class at the top level of a module, outside any `if`/`try`, counts.
def twins(path: pathlib.Path) -> list[tuple[str, int, int]]:
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except SyntaxError:
        return []
    seen: dict[str, int] = {}
    found: list[tuple[str, int, int]] = []
    for node in tree.body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                                 ast.ClassDef)):
            continue
        # A decorated redefinition is usually deliberate - `@x.setter`,
        # `@overload`, `@singledispatch.register`.
        if node.decorator_list:
            continue
        if node.name in seen:
            found.append((node.name, seen[node.name], node.lineno))
        else:
            seen[node.name] = node.lineno
    return found


def checks() -> list[str]:
    wrong: list[str] = []

    def say(ok: bool, what: str) -> None:
        print(("  OK   " if ok else "   X   ") + what)
        if not ok:
            wrong.append(what)

    files = sorted(p for root in LOOK_IN for p in root.rglob("*.py"))
    say(len(files) > 50, f"there are {len(files)} modules to read")

    hits: list[str] = []
    for p in files:
        for name, first, second in twins(p):
            hits.append(f"{p.relative_to(ROOT).as_posix()}: "
                        f"{name} at line {first}, again at {second}")
    for h in hits:
        print("        " + h)
    say(not hits,
        f"no module defines the same name twice at its top level "
        f"({len(hits)} found)")

    # AND THE ONE THAT BIT: the cache and the fund-writer are two names.
    ms = (ROOT / "backend" / "app" / "services" / "member_standing.py")
    src = ms.read_text(encoding="utf-8")
    say("def _remember(key: tuple, answer: dict)" in src,
        "the held-answer cache still exists under its own name")
    say("def _write_down_the_fund(" in src,
        "and the fund-writer has a different one")

    return wrong


def main() -> int:
    wrong = checks()
    if wrong:
        print(f"\nFAIL a name is defined twice and one of them is gone "
              f"({len(wrong)} wrong)")
        return 1
    print("\nok   nothing is defined twice at the top of its own module")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
