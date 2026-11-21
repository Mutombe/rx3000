# -*- coding: utf-8 -*-
"""`GET /api/products/{id}` does not return a product, and nothing may pretend.

WHAT THIS IS ABOUT

The endpoint answers the product RECORD PAGE: the product, its batches, its
movements, its shelf figures and its price history, with the product itself
one level down.

    { "product": {...}, "batches": [...], "movements": [...], ... }

Called as though it returned a product, nothing throws. `got.id` is simply
`undefined`, and what follows is quiet and expensive:

  - the till put a basket line on screen whose product was the wrapper - no
    id, no name, no price - and a medicine priced minutes earlier looked as
    though its price had not saved;
  - `fleshOutShotLines` matched `it.product.id === full.id` and matched
    nothing, so every line read off a photographed prescription silently kept
    the thin product it was drawn with: no price, no schedule, no stock;
  - and `editingCell` compared `cellEdit?.id === it.product.id`, which is TRUE
    when both are undefined, then read `.col` off null - taking the whole
    dispensary console down to a blank page with no error anywhere.

`products.ts` exists for exactly this and unwraps it once. This guard is the
part a comment cannot do: it fails the next call site that goes round it.

Run: python -E qa/a-product-is-asked-for-through-one-door.py [--plant]
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "frontend" / "src"

#: The door. Everything else asking for one product by id must come through it
#: or unwrap `.product` where it stands.
DOOR = SRC / "products.ts"

#: A GET of one product by id, however it is written.
ASKS = re.compile(r"""api\.get\s*(<[^>]*>)?\s*\(\s*[`"']/api/products/\$?\{?""")

#: The answer being treated as a product. A call typed as the envelope -
#: `<Detail>`, `<{ product: Product }>`, `<any>` - is the caller knowing what
#: it asked for; `<Product>` is the caller being wrong.
AS_A_PRODUCT = re.compile(r"api\.get\s*<\s*Product\s*(\[\])?\s*>")

#: Unwrapping it on the spot. Not elegant, but correct, and three screens did
#: it before `fetchProduct` existed.
UNWRAPS = re.compile(r"\.product\s*(\?\?|\|\||:)|<\s*\{\s*product\s*:")


def faults() -> list[str]:
    bad: list[str] = []

    if not DOOR.exists():
        return [f"{DOOR.relative_to(ROOT)} is gone, and with it the one place "
                "that knows this endpoint's shape"]
    door = DOOR.read_text(encoding="utf-8")
    if "fetchProduct" not in door or ".product ?? res" not in door:
        bad.append("products.ts no longer unwraps the record-page envelope, "
                   "so the door itself is the bug")

    for path in sorted(SRC.rglob("*.ts")) + sorted(SRC.rglob("*.tsx")):
        if path == DOOR:
            continue
        text = path.read_text(encoding="utf-8")
        if "/api/products/" not in text:
            continue
        where = path.relative_to(ROOT).as_posix()
        for number, line in enumerate(text.splitlines(), start=1):
            if not ASKS.search(line):
                continue
            # A sub-resource is its own endpoint and is not this envelope.
            if re.search(r"/api/products/\$?\{[^}]*\}/\w", line):
                continue
            # The call and the two lines after it, because the unwrapping is
            # usually on the next line.
            near = "\n".join(text.splitlines()[number - 1:number + 2])
            if AS_A_PRODUCT.search(line) and not UNWRAPS.search(near):
                bad.append(
                    f"{where}:{number} asks GET /api/products/{{id}} and takes "
                    "the answer for a Product. It is the record page's "
                    "envelope: the id comes back undefined, nothing throws, "
                    "and the line on screen has no price. Use fetchProduct "
                    "from products.ts")

    # The comparison that turned the quiet version of this into a blank page.
    disp = (SRC / "pages" / "Dispense.tsx").read_text(encoding="utf-8")
    cell = disp.find("function editingCell")
    if cell == -1:
        bad.append("Dispense.tsx no longer has editingCell, so the guard "
                   "below cannot check it")
    else:
        # Comments stripped first: this guard's own fix carries the broken
        # expression in a comment explaining it, and a guard that reads its
        # own explanation as the fault fails forever on correct source.
        body = chr(10).join(
            line for line in disp[cell:cell + 900].splitlines()
            if not line.lstrip().startswith(("//", "*", "/*")))
        if "cellEdit?.id === it.product.id" in body:
            bad.append(
                "Dispense.tsx editingCell compares `cellEdit?.id === "
                "it.product.id`, which is true when BOTH are undefined - "
                "nobody editing, and a line whose product arrived without an "
                "id - and then reads .col off null. It must refuse a null "
                "cellEdit and a line with no id outright")

    return bad


def report() -> int:
    bad = faults()
    if not bad:
        print("ok  every ask for one product by id either comes through "
              "fetchProduct or unwraps the record-page envelope where it "
              "stands, and a line with no id is never treated as the cell "
              "being edited")
        return 0
    print(f"\nFAIL  {len(bad)} call(s) treating a record-page envelope as a "
          "product\n")
    for line in dict.fromkeys(bad):
        print("  " + line)
    return 1


def plant() -> int:
    """Put the footgun back where it has already gone off twice."""
    target = SRC / "pages" / "Dispense.tsx"
    src = target.read_text(encoding="utf-8")
    anchor = "        const full = await fetchProduct(line.product_id);"
    if anchor not in src:
        print("FAIL  could not plant: fleshOutShotLines no longer fetches "
              "through the door")
        return 1
    broken = src.replace(
        anchor,
        "        const full = await api.get<Product>"
        "(`/api/products/${line.product_id}`);", 1)
    target.write_text(broken, encoding="utf-8")
    try:
        bad = faults()
    finally:
        target.write_text(src, encoding="utf-8")
    if bad:
        print("ok  planted fault caught: " + bad[0][:160])
        return 0
    print("FAIL  the planted fault went unreported")
    return 1


if __name__ == "__main__":
    raise SystemExit(plant() if "--plant" in sys.argv else report())
