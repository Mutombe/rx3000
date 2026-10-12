"""A code the catalogue cannot place always reaches the operator.

    python qa/an-unknown-pack-is-never-a-dead-end.py

THE FAULT THIS EXISTS FOR

A third of this catalogue has no barcode at all, so a scan that matches
nothing is the ordinary case rather than the error case. The stock screen
answered it with `if (!r.found || !r.product) return;` and nothing else.

From the scan box that was survivable, because `ScanBar` draws its own panel
underneath for a code it could not place. From a PAIRED PHONE it was silence:
a phone scan does not go through the bar, it arrives at the page's own handler
and ended at that return. Somebody stood at a shelf, scanned a pack, heard the
phone beep, and watched the screen do nothing. The product looks broken and
the pack looks unreadable, when in fact the catalogue simply did not have it.

The till had the same hole on the same path, in the branch where a miss came
back with no near matches or with several.

WHAT IT INSISTS ON

Every screen that resolves a scan must do something an operator can see when
it misses. One of:

  * the miss branch speaks or opens something — a toast, or the panel that
    offers to attach the code to a product, or to create one; or
  * the screen renders a `<ScanBar>` and does not take the miss off it, in
    which case the bar's own panel is the answer and the page is right to
    return quietly.

Passing `onMiss` to the bar means the page took the miss over, so the page is
then held to the first rule. That is the whole point of the prop: exactly one
of the two draws the panel, and neither may draw nothing.

WHAT IT DOES NOT CATCH, STATED RATHER THAN IMPLIED

It catches a miss branch that says nothing AT ALL. It does not catch a branch
that speaks on one path and not another, because deciding which paths through
a block can reach a bare `return` is not something a regular expression can
be trusted with.

That is not a theoretical gap. The till's miss branch spoke when exactly one
near match came back and the product then failed to load, and was silent when
there were none or several — which is the common case. This guard passed that
file both before and after the fix. The silence was found by reading it.

WHY A SOURCE CHECK

Because the failure is a silence. There is no error, no console line and no
network call to notice: the screen is simply unchanged, and from outside it
looks identical to a screen that is still thinking about it.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "frontend" / "src"

#: The miss branch, however each screen spells it.
MISS = re.compile(r"if\s*\(\s*!\s*(?:\w+)\.found\b")

#: Something an operator can see. `onMiss` counts as handing it to a screen
#: that this guard then checks in its own right.
SPEAKS = (
    "toast.", "setUnknown", "setMiss", "onMiss(", "AttachBarcode",
    "setAttach", "setNotFound",
)

failures: list[str] = []


def check(ok: bool, said: str) -> None:
    print(f"  {'ok  ' if ok else 'FAIL'} {said}")
    if not ok:
        failures.append(said)


def body_after(text: str, at: int) -> str:
    """The `if` block starting at `at`, brace matched, or the one statement."""
    open_at = text.find("{", at)
    end_of_line = text.find("\n", at)
    # `if (...) return;` with no braces at all.
    if open_at == -1 or (end_of_line != -1 and open_at > end_of_line):
        return text[at:end_of_line if end_of_line != -1 else len(text)]
    depth = 0
    for i in range(open_at, len(text)):
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
            if depth == 0:
                return text[open_at:i + 1]
    return text[at:]


if not SRC.exists():
    print(f"cannot run: the front end is not at {SRC}")
    sys.exit(2)

print("\n  screens that resolve a scan\n")

looked_at = 0
for file in sorted(SRC.rglob("*.tsx")):
    text = file.read_text(encoding="utf-8")
    hits = list(MISS.finditer(text))
    if not hits:
        continue
    # A scan, not some other kind of "found".
    if "/api/scan" not in text and "ScanResult" not in text:
        continue
    looked_at += 1

    # The bar answers a miss for this screen unless the screen took it over,
    # AND unless the screen also takes scans from a paired phone. A phone
    # scan does not pass through the bar, so a screen subscribed to the feed
    # has a capture route the bar cannot speak for and has to answer itself.
    # This is not a hypothetical: it is the exact shape of the bug on the
    # stock screen, the till and the goods receipt, all three of which
    # rendered a bar and were silent to a phone.
    bar_answers = ("<ScanBar" in text and "onMiss" not in text
                   and "useScanFeed" not in text)

    spoke = False
    for m in hits:
        block = body_after(text, m.start())
        if any(s in block for s in SPEAKS):
            spoke = True
            break

    if bar_answers:
        check(True, f"{file.name}: the scan bar answers a miss for it")
    else:
        line = text[:hits[0].start()].count("\n") + 1
        check(spoke,
              f"{file.name}: a miss reaches the operator"
              if spoke else
              f"{file.name}:{line} returns on a miss without saying "
              f"anything. It takes scans from a paired phone, which do not "
              f"pass through `ScanBar`, so there is nothing to draw a panel "
              f"for them. A phone scan here is silence")

print(f"\n  {looked_at} screen(s) take a scan result\n")

if failures:
    print(f"{len(failures)} check(s) failed. A scan that vanishes is the "
          f"complaint this whole feature exists to answer, and a page that "
          f"returns quietly looks exactly like one that is still thinking.")
    sys.exit(1)
print("Every screen that takes a scan has an answer for a code it cannot "
      "place.")
