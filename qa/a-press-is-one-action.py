"""One press of a button is one action, not two.

WHY THIS GUARD EXISTS

`SetThePrice`'s action button was a `BusyButton type="submit"` carrying an
`onClick`, inside a `<form onSubmit={...}>` that called the same handler.
`BusyButton` runs the handler and does not `preventDefault`, so the native
submit fired as well: ONE PRESS, TWO CALLS.

For a price that meant two `POST /api/price-override` in flight at once, two
step-up prompts racing, one authorisation written and orphaned, and the other
coming back "that price authorisation has already been used". The error path
does not close the dialog, so what a dispenser saw was a button that did
nothing and a modal that would not shut - reported exactly that way.

`ChooseACode` had the identical shape and was saved only by its handler's own
busy flag, which is a race rather than a defence: `setBusy(true)` is batched,
so a second synchronous call still sees `false`.

THE RULE. A button inside a form either submits it or handles a click - never
both. The form's `onSubmit` is what makes Enter work and is kept; the button
drops `type="submit"`. A plain `<button type="submit">` with no `onClick` is
fine, and so is a `BusyButton` with an `onClick` and no submit type.

    python -E qa/a-press-is-one-action.py
    python -E qa/a-press-is-one-action.py --plant
"""

from __future__ import annotations

import io
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SRC = ROOT / "frontend" / "src"
PRICE = SRC / "components" / "SetThePrice.tsx"

#: A `BusyButton` opening tag, with everything up to its `>`. Non-greedy, and
#: `[^>]*` would stop at the `>` inside a nested brace expression - so this
#: takes the whole tag and inspects it as one piece.
TAG = re.compile(r"<BusyButton\b(.*?)>", re.S)


def faults() -> list[str]:
    said: list[str] = []
    for path in sorted(SRC.rglob("*.tsx")):
        text = io.open(path, encoding="utf-8", errors="replace").read()
        for match in TAG.finditer(text):
            attrs = match.group(1)
            if 'type="submit"' not in attrs:
                continue
            if "onClick" not in attrs:
                # Submits the form and nothing else. That is one action.
                continue
            line = text.count("\n", 0, match.start()) + 1
            said.append(
                f"{path.relative_to(ROOT)}:{line} has a BusyButton that both "
                f"submits its form and handles a click. One press runs the "
                f"handler and submits, so it fires twice - two authorisations, "
                f"two prompts, and the second meets the first's record.")
    return said


def plant() -> int:
    """Put the fault back and check the guard still sees it."""
    original = io.open(PRICE, encoding="utf-8", newline="").read()
    for nl in ("\r\n", "\n"):
        find = '<BusyButton className="btn primary" busyLabel="Authorising…"'
        if original.count(find) == 1:
            hurt = original.replace(
                find,
                '<BusyButton type="submit" className="btn primary" '
                'busyLabel="Authorising…"')
            break
    else:
        print(f"{'the submit type put back on the price button':<50} "
              f"COULD NOT PLANT")
        return 1
    io.open(PRICE, "w", encoding="utf-8", newline="").write(hurt)
    try:
        out = subprocess.run(
            [sys.executable, "-E", str(pathlib.Path(__file__).resolve())],
            capture_output=True, text=True, cwd=str(ROOT))
        seen = "fires twice" in (out.stdout + out.stderr)
        print(f"{'the submit type put back on the price button':<50} "
              f"{'seen' if seen else 'MISSED'}")
    finally:
        io.open(PRICE, "w", encoding="utf-8", newline="").write(original)
    return 0 if seen else 1


if __name__ == "__main__":
    if "--plant" in sys.argv:
        raise SystemExit(plant())
    bad = faults()
    for line in bad:
        print(" - " + line)
    print("ok  no button both submits its form and handles its own click"
          if not bad else "")
    raise SystemExit(1 if bad else 0)
