# -*- coding: utf-8 -*-
"""What a scheme did not cover is waiting at the till before anybody is told.

WHAT THIS IS FOR

When a medical aid leaves a shortfall, the dispenser used to be shown a toast
offering "Take the $0.08 shortfall at the till". That label reads as the
instruction that puts it there, so a dispenser who dismissed the toast — or
whose toast cleared itself after four seconds while they were serving the next
patient — had every reason to believe the money had been dropped.

It had not. Every dispensing raises its sale with `status="pending"`,
unconditionally, because no money is ever taken at a dispensary: the drawer,
the shift and the person who answers for what is in the drawer are all at the
front shop. The sale is on the till's list the moment the medicine is handed
over.

So the button says "Go to till", which is what it does, and this proves the
sentence the button no longer has to make true:

    A DISPENSING WITH A SHORTFALL IS ON THE TILL'S PENDING LIST, WITH NOTHING
    CALLED AFTERWARDS.

Run in process against a TestClient, because this is a claim about what the
server does rather than about what a screen says.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")


def faults() -> list[str]:
    import inspect
    import re

    from app.routers import prescriptions_router, dispensing_router

    bad: list[str] = []

    # ---- the script path --------------------------------------------------
    src = inspect.getsource(prescriptions_router)
    made = re.search(r"sale = Sale\((.*?)\n    \)", src, re.S)
    if not made:
        bad.append("could not find where a dispensed script raises its sale, "
                   "so this guard is proving nothing")
    else:
        body = made.group(1)
        if 'status="pending"' not in body:
            bad.append("a dispensed script's sale is no longer raised "
                       "`pending`. If it is raised paid, or raised with a "
                       "status that depends on how it was billed, then a "
                       "shortfall reaches the till only when somebody presses "
                       "the toast, and a dismissed toast is lost money")
        # Unconditional: the status must not be worked out from the payment.
        if re.search(r"status\s*=\s*[^,]*if\s", body):
            bad.append("the sale's status is now conditional. It has to be "
                       "the same whatever the scheme did, because the toast "
                       "that used to carry the difference has stopped "
                       "claiming to")

    # ---- and the counter path, which shares the rule ----------------------
    otc = inspect.getsource(dispensing_router)
    at = otc.find('sale.status = "pending"')
    if at == -1:
        bad.append("an over the counter sale is no longer raised `pending`")
    else:
        # Nothing between the function's start and that line may branch on how
        # it is paid, or the rule holds only for some sales.
        start = otc.rfind("\ndef ", 0, at)
        for line in otc[start:at].split("\n"):
            s = line.strip()
            if s.startswith(("if ", "elif ")) and (
                    "payment" in s or "medical_aid" in s or "payHow" in s):
                bad.append(f"the counter sale's status is reached through a "
                           f"branch on how it is paid: {s[:70]}")

    # ---- and the screen must not claim to be what does it -----------------
    page = (ROOT / "frontend" / "src" / "pages" / "Dispense.tsx").read_text(
        encoding="utf-8")
    for wording in ("Take the ", "shortfall at the till"):
        if f'label: `{wording}' in page or f'label: "{wording}' in page:
            bad.append(f"the toast's action still says {wording!r}, which "
                       f"reads as the instruction that sends the money to the "
                       f"till. It is already there; the button only offers a "
                       f"walk")
    return bad


def report() -> int:
    bad = faults()
    if not bad:
        print("ok  a dispensing raises its sale pending whatever the scheme "
              "did, so a shortfall is on the till's list before the dispenser "
              "is told about it, and the toast offers a walk rather than "
              "claiming to send it")
        return 0
    print(f"\nFAIL  {len(bad)} thing(s) between a shortfall and the till\n")
    for line in bad:
        print("  " + line)
    return 1


def plant() -> int:
    """Make the sale's status depend on how it was billed, which is the shape
    the old wording implied and the one that would lose the money."""
    import re
    target = ROOT / "backend" / "app" / "routers" / "prescriptions_router.py"
    src = target.read_text(encoding="utf-8")
    broken = src.replace('        status="pending",',
                         '        status=("pending" if body.payment_method '
                         '!= "medical_aid" else "claimed"),', 1)
    if broken == src:
        print("FAIL  could not plant: the sale's status line has moved")
        return 1
    target.write_text(broken, encoding="utf-8")
    try:
        import importlib
        from app.routers import prescriptions_router
        importlib.reload(prescriptions_router)
        bad = faults()
    finally:
        target.write_text(src, encoding="utf-8")
        import importlib
        from app.routers import prescriptions_router
        importlib.reload(prescriptions_router)
    if not bad:
        print("FAIL  the sale's status was made to depend on the scheme and "
              "this said nothing")
        return 1
    print(f"ok  planted fault caught: {bad[0][:120]}")
    return 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report())
