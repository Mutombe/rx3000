# -*- coding: utf-8 -*-
"""Every dialog's X is wired to something that shuts that dialog.

WHY THIS EXISTS

    "the modals in the cash office page do not close"

Both of them. And neither was a layout fault or a stuck state - they were
written like this:

    <ModalClose onClose={close} />

There is no `close` in either module. `close` is `window.close`, which a page
the user navigated to is not permitted to call, so pressing the X ran a
function that silently did nothing. Twice, on the one screen a teller has to
get out of to serve the next customer.

WHAT MAKES THIS THE WORST KIND OF BUG

Nothing was wrong. `close` is a real identifier with a real value, so
TypeScript type-checked it (`() => void`, which is exactly what `onClose`
wants), the bundler bundled it, the console stayed silent, and the button
rendered perfectly. The same is true of `open`, `print`, `stop`, `focus`,
`blur`, `name` and `status` - the window object is full of short English words
that are also the obvious name for a local handler, and every one of them will
type-check in a prop that takes a function.

So this cannot be caught by the compiler and it cannot be caught by reading,
because the line reads correctly. It is caught by asking, of each dialog:
does the thing you handed `onClose` exist in this file?

WHAT IS GUARDED

  1. no ModalClose, and no `onClose=` / `onClick=` on a dialog's own
     furniture, is handed a bare global that happens to be callable
  2. whatever each ModalClose is handed is declared in its own module, or is
     a prop of the component it sits in
  3. ModalClose does not claim a way out it does not provide

Run: python -E qa/a-dialog-can-be-shut.py [--plant]
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "frontend" / "src"
SHUT = SRC / "components" / "ModalClose.tsx"

#: Short English words that are properties of `window`, and are therefore
#: valid, callable, correctly typed - and wrong - in `onClose={...}`.
#:
#: Not the whole of `window`: these are the ones somebody would plausibly
#: reach for as the name of a local handler. `close` is the one that bit,
#: `print` and `stop` are the two that would bite next.
THE_WINDOW_OWNS = {
    "close", "open", "print", "stop", "focus", "blur", "alert", "confirm",
    "prompt", "find", "scroll", "back", "forward", "reload", "postMessage",
}

#: Whose onClose is being read. `ModalClose` is the X; the other two are the
#: dialog's own shell, and a backdrop wired to `window.close` is the same bug
#: with a bigger hit area.
CALLS = re.compile(
    r"<ModalClose\b[^>]*?\bonClose=\{([A-Za-z_$][\w$]*)\}"
    r"|className=\"modal-backdrop\"\s+onClick=\{([A-Za-z_$][\w$]*)\}"
)


def screens() -> list[Path]:
    out = []
    for path in sorted(SRC.rglob("*.tsx")):
        if "node_modules" in path.parts:
            continue
        out.append(path)
    return out


def nothing_is_wired_to_the_window() -> list[str]:
    """1 and 2. Each X names something its own file declares."""
    wrong = []
    for path in screens():
        src = path.read_text(encoding="utf-8")
        rel = path.relative_to(ROOT).as_posix()
        for hit in CALLS.finditer(src):
            named = hit.group(1) or hit.group(2)
            line = src.count("\n", 0, hit.start()) + 1
            if named in THE_WINDOW_OWNS:
                wrong.append(
                    f"FAIL {rel}:{line} shuts a dialog with `{named}`, which "
                    f"is not declared in that file - so it is "
                    f"`window.{named}` and the press does nothing")
                continue
            # Declared here, or handed in as a prop. Both are real.
            declared = re.search(
                r"\b(?:function|const|let|var)\s+" + re.escape(named) + r"\b"
                r"|\b" + re.escape(named) + r"\s*[,}:]"  # destructured prop
                r"|\b" + re.escape(named) + r"\s*=\s*(?:use|\()",
                src)
            if not declared:
                wrong.append(
                    f"FAIL {rel}:{line} shuts a dialog with `{named}`, which "
                    f"that file never declares")
    return wrong


def the_promise_matches_the_component() -> list[str]:
    """3. It must not advertise an Escape it has not got.

    The docstring said Escape worked "and they were already there" for long
    enough that it was quoted back as a reason not to add one. A comment that
    is load-bearing and false is worse than no comment.
    """
    src = SHUT.read_text(encoding="utf-8")
    body = src[src.find("export default function"):]

    # Escape is MOUNTED here and MECHANISED in modalEscape.ts, so listening
    # means either: a key handler in this file, or the hook that carries one.
    # (It was briefly the first and is now the second. The point of this check
    # is that the sentence in the file tracks whichever it is.)
    listens = ("keydown" in body or "addEventListener" in body
               or "useEscapeShuts" in body)

    # The two headings this file may carry, and they are opposites. Quoting
    # the old promise in order to withdraw it is not making it, so what is
    # read is the heading, which somebody adding or removing the key has to
    # edit either way.
    withdrawn = "ONE OF TWO WAYS OUT" in src
    kept = "THREE WAYS OUT" in src
    mentions = "Escape" in src

    if mentions and not listens and not withdrawn:
        return ["FAIL ModalClose talks about Escape, does not listen for a "
                "key, and does not say it has not got one - so the sentence "
                "is a promise to whoever reads it next and it is not kept"]
    if listens and withdrawn:
        return ["FAIL ModalClose mounts Escape and still says it is one of "
                "TWO ways out. The heading is now wrong, and it is the "
                "sentence somebody will read instead of the code"]
    if kept and not listens:
        return ["FAIL ModalClose says Escape is one of three ways out and "
                "mounts nothing. See qa/escape-is-spent-where-it-is-used.py "
                "and qa/escape-shuts-one-thing.mjs"]
    return []


CHECKS = [
    ("no dialog is shut by the window", nothing_is_wired_to_the_window),
    ("the X promises only what it does", the_promise_matches_the_component),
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
    print("\nEvery dialog's X is wired to something that shuts it.")
    return 0


def plant() -> int:
    """Put the original bug back and prove the check catches it.

    In a fresh subprocess with no bytecode written, per the house rule.
    """
    where = SRC / "components" / "TillReading.tsx"
    src = where.read_text(encoding="utf-8")
    broken = src.replace("<ModalClose onClose={onClose} />",
                         "<ModalClose onClose={close} />")
    if broken == src:
        print("could not plant: TillReading does not wire its X as expected")
        return 1
    where.write_text(broken, encoding="utf-8")
    try:
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        done = subprocess.run([sys.executable, "-E", str(Path(__file__))],
                              capture_output=True, text=True, env=env)
        said = done.stdout + done.stderr
        print(said)
        if "is not declared in that file" in said:
            print("PLANT CAUGHT")
            return 0
        print("PLANT MISSED - a dialog whose X calls window.close passed")
        return 1
    finally:
        where.write_text(src, encoding="utf-8")


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report())
