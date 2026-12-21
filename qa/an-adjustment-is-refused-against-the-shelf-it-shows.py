# -*- coding: utf-8 -*-
"""An adjustment is judged against the figure printed above the box.

WHAT WENT WRONG

The stock adjustment dialog prints "Currently N on hand" directly above the
quantity box. A dispenser typed -1 packs of 100 against a dialog reading
102, and got back:

    Adjustment would make stock negative

Three different numbers were in play for that one product:

    102   what the dialog printed - `here`, from `branches.on_hand_many`
     69   the branch's batches as they stand
      4   `product.quantity_on_hand`, WHICH IS WHAT THE CHECK READ

`quantity_on_hand` is a product-level column, not a shelf
(`quantity-on-hand-is-never-a-shelf`), and when it drifts the refusal is
both unarguable and wrong: the screen says 102, the server says no, and
nothing on the page explains the disagreement.

WHAT IS CHECKED

  one source        the guard refuses a check that reads
                    `product.quantity_on_hand`. The figure on the screen
                    comes from `branches.on_hand_many`, so the check reads
                    that - not a second query that happens to agree today.
  expired counts    `on_hand_many` deliberately includes expired stock, and
                    that is RIGHT here even though it is wrong for
                    dispensing: writing off an expired pack is the
                    commonest reason to open this dialog, and a guard that
                    excluded it would refuse exactly the adjustment
                    somebody came to make. A check filtered by
                    `may_go_out()` is the bug wearing a tidier face.
  the refusal says  how many there are and what would fit, because
                    "would make stock negative" over a screen reading 102
                    is a sentence nobody can act on.

Run: python qa/an-adjustment-is-refused-against-the-shelf-it-shows.py [--plant]
"""
from __future__ import annotations

import os
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
STOCK = ROOT / "backend" / "app" / "routers" / "stock_router.py"
MODAL = ROOT / "frontend" / "src" / "pages" / "Stock.tsx"
sys.path.insert(0, str(ROOT / "backend"))


def body_of(src: str, name: str) -> str:
    at = src.find(f"def {name}(")
    if at < 0:
        return ""
    end = src.find("\n@router", at + 1)
    return src[at:end if end > 0 else len(src)]


def faults() -> list[str]:
    bad: list[str] = []
    src = STOCK.open(encoding="utf-8", newline="").read()
    adjust = body_of(src, "adjust_stock")
    if not adjust:
        bad.append("`adjust_stock` is gone from the stock router.")
        return bad

    # THE WHOLE FUNCTION, COMMENTS STRIPPED. Slicing a "window" up to the
    # refusal looked tidier and was wrong twice: the first `raise` in the
    # function is the 404 for an unknown product, and the phrase the slice
    # anchored on also occurs inside the note explaining the check. The
    # note names `product.quantity_on_hand` and `may_go_out()` precisely to
    # say why neither is used, so comments have to go before any search -
    # otherwise the guard reads the explanation as the code and fails
    # source that is correct.
    code = "\n".join(l for l in adjust.splitlines()
                     if not l.lstrip().startswith("#"))

    # THE FIGURE THE CHECK IS MADE AGAINST, named exactly. A blanket search
    # for `product.quantity_on_hand` fails correct source: the adjustment
    # legitimately UPDATES that column once it has been allowed. What must
    # not happen is reading it to decide.
    judged = ""
    for line in code.splitlines():
        if line.strip().startswith("shelf ="):
            judged = line.strip()
            break
    if "product.quantity_on_hand" in judged or not judged:
        bad.append(
            "the adjustment is judged against `product.quantity_on_hand`, "
            "which is a product-level column and not a shelf. When it "
            "drifts from the branch's batches the refusal is unarguable "
            "and wrong - the dialog printed 102, the column held 4, and a "
            "write-off of 100 was refused as making stock negative.")
    if "on_hand_many" not in code:
        bad.append(
            "the adjustment does not read `branches.on_hand_many`, which "
            "is what fills the `here` figure the dialog prints above the "
            "box. Two sources for one number is how they come apart.")
    if "may_go_out" in code:
        bad.append(
            "the adjustment check filters by `may_go_out()`, so expired "
            "stock is not counted - and writing off an expired pack is the "
            "commonest reason to open this dialog. It would refuse exactly "
            "the adjustment somebody came to make.")

    # THE 400, NOT THE FIRST RAISE IN THE FUNCTION. The first is the 404
    # for an unknown product; anchoring there read a refusal that has
    # nothing to do with stock and skipped this check entirely.
    at = code.find("status_code=400")
    refusal = code[at:at + 600] if at >= 0 else ""
    if "shelf" not in refusal:
        bad.append(
            "the refusal still says only that stock would go negative. "
            "Over a dialog reading 102 that is a sentence nobody can act "
            "on - it has to say how many there are.")

    # AND THE DIALOG STILL PRINTS THE FIGURE THE CHECK NOW USES.
    modal = MODAL.open(encoding="utf-8", newline="").read()
    if "adjusting.here" not in modal:
        bad.append(
            "the adjust dialog no longer prints the branch figure, so "
            "there is nothing for the check to agree with.")
    return bad


PLANTS = [
    (STOCK,
     '''    shelf = int(branch_svc.on_hand_many(
        db, [product.id], branch_id).get(product.id, 0) or 0)''',
     '''    shelf = product.quantity_on_hand''',
     "the check reads the product column again",
     "not a shelf"),
    (STOCK,
     '''    shelf = int(branch_svc.on_hand_many(
        db, [product.id], branch_id).get(product.id, 0) or 0)''',
     '''    shelf = int(db.query(func.coalesce(
        func.sum(StockBatch.quantity_remaining), 0)).filter(
            StockBatch.product_id == product.id,
            helpers.may_go_out()).scalar() or 0)''',
     "the check excludes expired stock",
     "commonest reason to open this dialog"),
    (STOCK,
     '''            detail=f"There are {shelf} unit(s) of {product.name} on this "
                   f"branch's shelf, so {body.quantity_delta} cannot come "
                   f"off it. Adjust by {-shelf} or less, or move stock in "
                   f"first.")''',
     '''            detail="Adjustment would make stock negative")''',
     "the refusal stops saying how many there are",
     "sentence nobody can act on"),
]


def plant() -> int:
    bad = 0
    for path, find, hurt_with, label, must_say in PLANTS:
        original = path.open(encoding="utf-8", newline="").read()
        needle, hurt = find, hurt_with
        if needle not in original and "\r\n" in original:
            needle = needle.replace("\n", "\r\n")
            hurt = hurt.replace("\n", "\r\n")
        if needle not in original:
            print(f"  CANNOT PLANT {label}: the source has moved on")
            bad += 1
            continue
        try:
            path.open("w", encoding="utf-8", newline="").write(
                original.replace(needle, hurt, 1))
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            done = subprocess.run(
                [sys.executable, "-E", str(pathlib.Path(__file__))],
                capture_output=True, text=True, env=env)
            said = done.stdout + done.stderr
            if done.returncode == 0:
                print(f"  MISSED  {label}")
                bad += 1
            elif must_say not in said:
                print(f"  CAUGHT BUT SAID THE WRONG THING  {label}")
                print("    " + said.strip().replace("\n", "\n    ")[:600])
                bad += 1
            else:
                print(f"  seen    {label}")
        finally:
            path.open("w", encoding="utf-8", newline="").write(original)
    return bad


if __name__ == "__main__":
    if "--plant" in sys.argv:
        print("planting the mistakes this guard exists to catch:")
        missed = plant()
        print(f"\n{len(PLANTS) - missed}/{len(PLANTS)} plants seen")
        raise SystemExit(1 if missed else 0)
    problems = faults()
    for p in problems:
        print(f"FAIL: {p}")
    if not problems:
        print("PASS: an adjustment is judged against the same figure the "
              "dialog prints above the box, expired stock included, and the "
              "refusal says how many there are.")
    raise SystemExit(1 if problems else 0)
