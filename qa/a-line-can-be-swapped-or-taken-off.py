# -*- coding: utf-8 -*-
"""Swapping a medicine and taking a line off, without losing what happened.

"in that modal we should also be able to delete and edit and swap all
medicines."

Editing was there - quantity, directions, diagnosis, supply days. The two new
acts are the ones that need holding:

  1. A SWAP must clear the agreed price. `unit_price_override` is a price
     somebody agreed for THIS medicine. Carried onto a different product it
     bills the new medicine at the old one's price, quietly, and correctly as
     far as every total on the screen can tell.

  2. A REMOVAL must refuse a line that other records point at, must not empty
     a script, and must leave the line's history behind. `script_changes` is
     DETACHED rather than deleted, because the record of what somebody did to
     a line has to outlive the line - otherwise removal is the one alteration
     that erases its own history.

  3. `remove` must be tested with `is True`, not for truthiness. It is
     declared `remove: bool = Body(default=False)`, and a `Body` object is
     truthy until FastAPI resolves it - so a direct Python call that never
     mentioned `remove` went into the removal branch and deleted the line.
     Found by a harness calling the function to prove the swap worked, which
     deleted the line instead. Over HTTP it was always False; the destructive
     default was reachable only from inside, which is the worst place for one.

  4. And the rule the whole modal rests on is untouched: a line that has been
     dispensed cannot be altered at all.

    python -E qa/a-line-can-be-swapped-or-taken-off.py
    python -E qa/a-line-can-be-swapped-or-taken-off.py --plant
"""
import os
import re
import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parents[1]
ROUTER = ROOT / "backend" / "app" / "routers" / "dispensing_extras_router.py"
MODAL = ROOT / "frontend" / "src" / "components" / "AlterScript.tsx"

findings: list[str] = []


def report(ok: bool, said: str) -> None:
    print(f"  {'ok  ' if ok else 'FAIL'}  {said}")
    if not ok:
        findings.append(said)


def sweep() -> None:
    print("A line can be swapped or taken off, and says so afterwards")
    back = ROUTER.read_text(encoding="utf-8", errors="replace")
    front = MODAL.read_text(encoding="utf-8", errors="replace")

    alter = re.search(r'@router\.post\("/prescriptions/\{rx_id\}/alter"\)'
                      r'(.*?)(?=\n@router|\n# ---)', back, re.S)
    remover = re.search(r"def _remove_line\(.*?(?=\n@router)", back, re.S)
    if not alter or not remover:
        report(False, "alter_script or _remove_line has moved")
        return
    alter, remover = alter.group(1), remover.group(0)

    # ---- the dispensed rule, first and unchanged -----------------------
    report("if item.dispensings:" in alter,
           "a dispensed line is still refused before anything else")

    # ---- 1. the swap ---------------------------------------------------
    report("product_id: int | None = Body(default=None)" in back,
           "the endpoint takes a medicine to swap to")
    report("item.product_id = product_id" in alter, "and swaps it")
    report(re.search(r"if item\.unit_price_override is not None:\s*\n"
                     r"\s*record\(\"unit_price_override\"", alter) is not None,
           "a swap clears the price agreed for the OLD medicine, and records "
           "that it did")
    report('record("product_id"' in alter, "the swap itself is recorded")

    # ---- 2. the destructive default ------------------------------------
    report("if remove is True:" in alter,
           "removal is reached only on an explicit True, never on a truthy "
           "Body sentinel")

    # ---- 3. the removal ------------------------------------------------
    # THE THRESHOLD, not only the sentence. The first version checked that
    # the words "Void the whole" were present, which a plant changing `<= 1`
    # to `<= 0` left perfectly intact - the refusal was still written, and
    # simply never reached.
    report("if left <= 1:" in remover,
           "the refusal fires while ONE medicine is left, not none")
    report("Void the whole" in remover,
           "and the message names the way out rather than only saying no")
    for model in ("SaleItem", "RegisterEntry", "OwedItem"):
        report(model in remover,
               f"a line already recorded in {model} is refused")
    report(re.search(r"ScriptChange[\s\S]{0,400}?"
                     r'update\(\{"prescription_item_id": None\}', remover)
           is not None,
           "the line's earlier history is DETACHED, not deleted")
    report('field="removed"' in remover,
           "and the removal writes a record of itself")
    report("RepeatRequest" in remover and ".delete(" in remover,
           "a repeat of the removed line goes with it - its column cannot be "
           "nulled")

    # ---- 4. the modal --------------------------------------------------
    report("swapTo" in front, "the modal offers a swap")
    report(re.search(r"setSwapTo\(null\);\s*setSwapQ\(\"\"\)", front)
           is not None,
           "and a medicine picked for one line does not follow to the next")
    report("product_id: swapTo ? swapTo.id : null" in front,
           "nothing is sent where nothing was picked")
    report("remove: true" in front, "the modal can take a line off")
    report(re.search(r"removeLine[\s\S]{0,900}?required: true", front)
           is not None,
           "a removal asks its own reason, and will not go without one")


PLANTS = [
    (ROUTER,
     "    if remove is True:",
     "    if remove:",
     "the destructive default is reachable from a direct call again"),
    (ROUTER,
     """        if item.unit_price_override is not None:
            record("unit_price_override", item.unit_price_override, "")
            item.unit_price_override = None""",
     """        if False:
            record("unit_price_override", item.unit_price_override, "")
            item.unit_price_override = None""",
     "a swap carries the old medicine's agreed price onto the new one"),
    (ROUTER,
     '''       .update({"prescription_item_id": None}, synchronize_session=False))
    db.add(ScriptChange(''',
     '''       .delete(synchronize_session=False))
    db.add(ScriptChange(''',
     "removing a line erases its own history"),
    (ROUTER,
     "    if left <= 1:",
     "    if left <= 0:",
     "a script can be emptied of every medicine"),
    (MODAL,
     "            item_id: itemId, remove: true, reason: go.value.trim(),",
     "            item_id: itemId, remove: false, reason: go.value.trim(),",
     "the modal stops asking for a removal at all"),
]


def plant() -> int:
    bad = 0
    for path, anchor, broken, says in PLANTS:
        original = path.read_bytes()
        text = original.decode("utf-8").replace("\r\n", "\n")
        if text.count(anchor) != 1:
            print(f"  PLANT   {says}: source moved ({text.count(anchor)})")
            bad += 1
            continue
        path.write_text(text.replace(anchor, broken, 1), encoding="utf-8")
        try:
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            done = subprocess.run(
                [sys.executable, "-E", str(Path(__file__).resolve())],
                capture_output=True, text=True, env=env, cwd=str(ROOT))
            caught = done.returncode != 0
        finally:
            path.write_bytes(original)
        print(f"  {'bites ' if caught else 'MISSED'}  {says}")
        if not caught:
            bad += 1
    return bad


if __name__ == "__main__":
    if "--plant" in sys.argv:
        print("Planting each fault and checking the guard bites")
        raise SystemExit(1 if plant() else 0)
    sweep()
    if findings:
        print(f"\n{len(findings)} finding(s)")
        raise SystemExit(1)
    print("\nclean")
