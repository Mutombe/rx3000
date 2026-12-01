# -*- coding: utf-8 -*-
"""Anything that uses Escape says so, by spending it.

WHY THIS EXISTS

    "yes do the escape key properly"

Escape now shuts the dialog in front of you — `components/ModalClose.tsx`
mounts it, `frontend/src/modalEscape.ts` is the mechanism, and
qa/escape-shuts-one-thing.mjs drives it in a real browser.

That only works because of one convention, and the convention is the fragile
part. `modalEscape` sees the key in the CAPTURE phase, before anything else,
and then waits a tick and asks whether anybody spent it:

    if (e.defaultPrevented) return;

So a menu, a suggestion list, a date panel or a pinned tooltip INSIDE a dialog
has to say `e.preventDefault()` when it takes Escape for itself. If it does
not, the key reads as unclaimed, and the dialog closes as well — taking
whatever was half-typed in it with it. That is a worse fault than the one
Escape was added to fix, and it is invisible: both things happen, the dialog
goes, and it looks like the dialog simply closed.

Sixteen handlers were loose when this was written. The convention was not new
— `hooks/useHotkeys` already says "an Escape something closer already used is
spent" and honours it — but nothing held anyone to it.

STOPPROPAGATION IS NOT THE SIGNAL, and this is the part that is easy to get
wrong twice. `stopPropagation` leaves nothing on the event for anybody to
read, and `modalEscape` has already run by the time it is called, because it
listens in the capture phase. One handler used it alone and had to be
corrected; the rule is `preventDefault`, every time.

THE ONE EXCEPTION, which is the whole reason this is a list and not a rule:
`components/Tooltips.tsx` is mounted for the life of the app and its handler
runs on EVERY Escape in the product. If it spent the key unconditionally it
would swallow Escape everywhere and no dialog would ever close. It takes the
key only when a tip is actually pinned, which is checked for below rather than
waved through.

Run: python -E qa/escape-is-spent-where-it-is-used.py [--plant]
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "frontend" / "src"
MECHANISM = SRC / "modalEscape.ts"
SHUT = SRC / "components" / "ModalClose.tsx"

#: How far after the test to look for the spend. Long enough to clear a
#: comment explaining the decision, short enough that it has to be THIS
#: branch's `preventDefault` and not the next handler's.
WINDOW = 420

#: Handlers that take Escape conditionally, with the condition. Each is here
#: because spending the key unconditionally would be wrong, and the reason is
#: the point.
CONDITIONAL = {
    "components/Tooltips.tsx":
        ("pinned.current",
         "mounted for the life of the app, so it sees every Escape in the "
         "product. Spending it unconditionally would swallow the key "
         "everywhere and no dialog would ever close again"),
}

#: The mechanism itself reads the key rather than using it.
NOT_A_USER = {"modalEscape.ts"}


def sources() -> list[Path]:
    out = []
    for suffix in ("*.ts", "*.tsx"):
        for path in sorted(SRC.rglob(suffix)):
            if "node_modules" in path.parts:
                continue
            out.append(path)
    return out


def every_use_spends_it() -> list[str]:
    """Each handler that acts on Escape calls preventDefault for it."""
    wrong = []
    uses = re.compile(r"\.key\s*(?:!==?|===?)\s*\"Escape\"")
    for path in sources():
        if path.name in NOT_A_USER:
            continue
        rel = path.relative_to(SRC).as_posix()
        src = path.read_text(encoding="utf-8")
        for hit in uses.finditer(src):
            after = src[hit.end():hit.end() + WINDOW]
            line = src.count("\n", 0, hit.start()) + 1
            if "preventDefault" not in after:
                wrong.append(
                    f"FAIL {rel}:{line} acts on Escape without spending it. "
                    f"Add `e.preventDefault()`, or the dialog this sits "
                    f"inside closes as well and takes the form with it")
                continue
            if rel in CONDITIONAL:
                needs, why = CONDITIONAL[rel]
                # The spend must be guarded, and by the stated condition.
                spend = after[:after.find("preventDefault")]
                if needs not in spend and needs not in src[max(0, hit.start() - 200):hit.end()]:
                    wrong.append(
                        f"FAIL {rel}:{line} spends Escape unconditionally. It "
                        f"is {why}, so the spend has to be behind "
                        f"`{needs}`")
    return wrong


def the_mechanism_is_still_the_mechanism() -> list[str]:
    """The three things modalEscape has to keep doing."""
    wrong = []
    if not MECHANISM.exists():
        return ["modalEscape.ts is gone"]
    src = MECHANISM.read_text(encoding="utf-8")

    if "addEventListener(\"keydown\", onKey, true)" not in src:
        wrong.append("FAIL the listener is no longer in the capture phase, so "
                     "a menu that opened after the dialog is reached first "
                     "and the key is decided by registration order")
    if "setTimeout(" not in src:
        wrong.append("FAIL the decision is no longer deferred, so it is made "
                     "while the dispatch is still running - before any menu "
                     "inside the dialog has had the chance to spend the key. "
                     "A microtask is not late enough either: microtasks drain "
                     "BETWEEN event listeners")
    if "defaultPrevented" not in src:
        wrong.append("FAIL nothing reads defaultPrevented, so a key something "
                     "else already used shuts the dialog too")
    if "stack[stack.length - 1]" not in src:
        wrong.append("FAIL the stack is gone, so a dialog opened over another "
                     "no longer shuts first")
    if "function inFront()" not in src or ".contains(" not in src:
        wrong.append("FAIL the dialog in front is picked by registration "
                     "order alone again. Two dialogs mounted in one commit "
                     "register in the order their X's appear in the markup, "
                     "not the order they are stacked - so with the outer X "
                     "written after the nested dialog, Escape shuts the "
                     "OUTER one. Measured in "
                     "qa/escape-shuts-one-thing.react.mjs")

    hotkeys = (SRC / "hooks" / "useHotkeys.ts").read_text(encoding="utf-8")
    if "openDialogs() > 0" not in hotkeys:
        wrong.append("FAIL useHotkeys no longer stands down for an open "
                     "dialog, so Escape on a dialog over the dispensary "
                     "clears the script behind it instead of closing it - "
                     "which is a counter losing a six-line script to the key "
                     "everybody presses to shut a window")

    if "useEscapeShuts" not in SHUT.read_text(encoding="utf-8"):
        wrong.append("FAIL ModalClose does not mount Escape, so the fifty "
                     "dialogs that have no handler of their own are back to "
                     "the X and the backdrop only")
    return wrong


CHECKS = [
    ("every use of Escape spends it", every_use_spends_it),
    ("the mechanism still does its three things",
     the_mechanism_is_still_the_mechanism),
]


def report() -> int:
    wrong: list[str] = []
    for said, check in CHECKS:
        found = check()
        print(("  ok   " if not found else "  FAIL ") + said)
        for line in found:
            print("         " + line)
        wrong += found
    if wrong:
        print(f"\n{len(wrong)} problem(s)")
        return 1
    print("\nAnything that uses Escape says so.")
    return 0


def plant() -> int:
    """Let a row menu dismiss itself without spending the key."""
    where = SRC / "components" / "RowMenu.tsx"
    src = where.read_text(encoding="utf-8")
    broken = src.replace(
        'if (e.key === "Escape") { e.preventDefault(); setOpen(false); }',
        'if (e.key === "Escape") { setOpen(false); }')
    if broken == src:
        print("could not plant: RowMenu does not spend Escape as expected")
        return 1
    where.write_text(broken, encoding="utf-8")
    try:
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        done = subprocess.run([sys.executable, "-E", str(Path(__file__))],
                              capture_output=True, text=True, env=env)
        said = done.stdout + done.stderr
        print(said)
        if "acts on Escape without spending it" in said:
            print("PLANT CAUGHT")
            return 0
        print("PLANT MISSED - a menu that closes the dialog behind it passed")
        return 1
    finally:
        where.write_text(src, encoding="utf-8")


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report())
