"""No name is used that was never imported, anywhere in the backend.

WHAT THIS CAUGHT, AND WHY IT IS WORTH A GUARD OF ITS OWN.

Two faults found by reading the production audit trail on 29 November 2026,
both of them a name in scope nowhere:

  * `MedicalAid` was imported INSIDE one function and used in another, where
    `history_views` joins and filters on it. Every call raised NameError. 24
    of them on production - the most frequent fault on the system - and the
    Dispensing history filter bar had simply been dead, for weeks, with no
    one connecting "that screen does nothing" to a server error.

  * `GoodsReceiptLine` was never imported at all, so taking a line back off
    a delivery 500'd. On the same screen whose add-line was also broken, so
    both halves of booking in stock were down and the DELETE route had
    plainly never been called once.

WHY THE USUAL DEFENCES ALL MISS IT.

A NameError inside a request handler is indistinguishable from any other
unhandled error: the server returns 500, the screen says "Something went
wrong at our end", and the module still imports perfectly - so every import
check, every start-up probe and every test that does not call that exact line
stays green. The file is syntactically fine. It only fails when a person
walks into it.

That is what makes it the right thing to check statically rather than by
testing harder. A test can only cover the lines somebody thought to cover; a
name either resolves or it does not, and that can be decided for the whole
backend at once in about a second.

WHAT IT DOES NOT DO. It is pyflakes' undefined-name check and nothing else -
not style, not unused imports, not line length. One rule, because a guard
that reports forty things nobody intends to fix gets skipped, and then the
one that mattered is skipped with it.

Run:   python -E qa/a-name-that-is-used-is-imported.py
Plant: python -E qa/a-name-that-is-used-is-imported.py --plant
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TARGET = ROOT / "backend" / "app"


def undefined_names() -> list[str]:
    """Every "undefined name" pyflakes reports under backend/app."""
    done = subprocess.run(
        [sys.executable, "-E", "-m", "pyflakes", str(TARGET)],
        capture_output=True, text=True, cwd=str(ROOT))
    if done.returncode not in (0, 1):
        raise SystemExit(
            f"pyflakes could not run (exit {done.returncode}):\n"
            f"{done.stderr.strip()[:400]}\n"
            f"Install it with: python -m pip install pyflakes")
    return [l.strip() for l in done.stdout.splitlines()
            if "undefined name" in l.lower()]


def report() -> int:
    bad = undefined_names()
    if not bad:
        print("ok    every name used in backend/app resolves")
        print("\nAll checks passed: nothing is waiting to NameError at a "
              "counter.")
        return 0
    for line in bad:
        # Said as what it costs, not as a lint code. Each of these is a 500
        # on whichever screen reaches it, and nothing else will report it.
        print(f"FAIL  {line}")
    print(f"\n{len(bad)} name(s) used and never imported. Each one is a 500 "
          f"on the screen that reaches it, and the module still imports, so "
          f"nothing else in this repo will tell you.")
    return 1


def plant() -> int:
    """Take an import back out, the way both real faults arrived.

    `MedicalAid` off `dispensing_router`, which is literally the fault that
    was live. Restored in a `finally`, and the check is a subprocess anyway,
    so there is no imported module to go stale.
    """
    target = ROOT / "backend" / "app" / "routers" / "dispensing_router.py"
    src = target.read_text(encoding="utf-8")
    broken = src.replace("    MedicalAid,)", "    )", 1)
    if broken == src:
        print("FAIL  could not plant: the MedicalAid import is no longer "
              "shaped the way this guard expects, so plant mode tests "
              "nothing")
        return 1
    target.write_text(broken, encoding="utf-8")
    try:
        caught = bool(undefined_names())
    finally:
        target.write_text(src, encoding="utf-8")
    if caught:
        print("ok  planted fault caught: MedicalAid used with nothing "
              "importing it, which is exactly what killed Dispensing "
              "history on production")
        return 0
    print("FAIL  the planted fault went unreported")
    return 1


if __name__ == "__main__":
    raise SystemExit(plant() if "--plant" in sys.argv else report())
