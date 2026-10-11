"""Learning what a supplier calls the lines we already stock.

THE GAP THIS CLOSES

Every purchase order this product has ever sent carries OUR stock code. A
wholesaler's ordering system matches on THEIRS. The gap has been closed by a
person at an order desk reading the description and typing their own number,
which works, costs a few minutes an order, and is the reason every order needs
a human at the other end.

Nobody is going to type four thousand pairs. They arrive the way they already
arrive: as the price list a wholesaler sends, which is keyed on their code and
carries enough beside it to recognise ours.

MATCHING IS A JUDGEMENT, SO IT SAYS HOW SURE IT IS

A barcode is a global identifier and two products sharing one are the same
product. A stock code is ours and exact. A name is neither: "AMOXIL 500" and
"Amoxicillin 500mg" are the same medicine and no amount of string comparison
knows that, while "Adco-Dol" and "Adco-Dol Forte" differ by one word and are
different medicines with different strengths.

So each match carries how it was made, and nothing weak is applied without
somebody looking at it. This is the same shape as claim matching, which learnt
the lesson first: a match found on a surname and a date settles the most lines
and is the one most likely to have settled the wrong one.

WHAT IS NEVER DONE

A price is not written to the product. A supplier's price list is what THEY
charge, and what a pharmacy charges is decided by rules, margins and in places
by regulation. Importing a selling price from a wholesaler's file would be a
shop's prices changed by a document it did not write — see `price_rules` and
`PriceChange`, where that decision belongs. `last_cost` on the pair is recorded
because it is a fact about them.
"""
from __future__ import annotations

import re
from datetime import datetime

from sqlalchemy.orm import Session

from ..models import Product, ProductBarcode, Supplier, SupplierProduct

#: How a pair was found, strongest first. The word is shown to whoever is
#: deciding, so it says what was compared rather than a number out of five.
CERTAIN = "barcode"
EXACT = "our code"
NAMED = "name"
NOTHING = "nothing"

#: Only these are safe to record without somebody reading them. A name match
#: is offered and never applied: see the note at the top of this file.
TRUSTED = (CERTAIN, EXACT)


def _plain(text: str) -> str:
    """A name with everything that is not the medicine taken out.

    Case, punctuation, pack sizes and the words a wholesaler adds to fill a
    column. Deliberately crude: this is used to find CANDIDATES, and anything
    it finds is still shown to a person before it is kept.
    """
    said = (text or "").lower()
    said = re.sub(r"\(.*?\)", " ", said)
    said = re.sub(r"\b\d+\s*(s|ml|mg|g|mcg|iu|tabs?|caps?|pack)\b", " ", said)
    said = re.sub(r"[^a-z0-9 ]+", " ", said)
    return " ".join(said.split())


def _index(db: Session) -> tuple[dict, dict, dict, dict]:
    """Everything we stock, keyed the three ways a supplier's file can name it.

    EVERY KEY HOLDS A LIST, INCLUDING THE ONES THAT OUGHT TO BE UNIQUE.

    The first version kept one product per code with `setdefault`, on the
    reasonable assumption that a stock code identifies a line. It does not.
    This estate has four different compounded preparations carrying
    MIX260900001 — Calamine & Menthol 4812, 8569, 8878 and 7418 — because the
    mixture code is generated per formulation and not per product, and nothing
    has ever required it to be unique.

    So a price file naming that code matched the first of the four, four
    times, and would have recorded a supplier's catalogue number against three
    preparations they were never quoting for. Silently, and discoverable only
    when an order went out with the wrong code on three lines.

    `Product.barcode` has no unique constraint either. It is a global
    identifier by convention and this does not rely on the convention.
    """
    by_barcode: dict[str, list[int]] = {}
    by_code: dict[str, list[int]] = {}
    by_name: dict[str, list[int]] = {}
    #: Every product by id, so the caller never fetches one a row at a time.
    #: A price file is thousands of lines and this walk has already loaded
    #: them all; asking the database again per line is the same work done
    #: once more, line by line, over a connection in another country.
    by_id: dict[int, Product] = {}

    for product in db.query(Product).filter(Product.active).all():
        by_id[product.id] = product
        if product.barcode:
            by_barcode.setdefault(product.barcode.strip(), []).append(product.id)
        if product.stock_code:
            by_code.setdefault(product.stock_code.strip().lower(),
                               []).append(product.id)
        plain = _plain(product.name)
        if plain:
            by_name.setdefault(plain, []).append(product.id)

    # The other barcodes a product answers to. A wholesaler's file carries the
    # outer case barcode as often as the one on the box, and a product that
    # could have been matched on a barcode we hold is the worst kind of miss:
    # certain evidence, thrown away for want of a second lookup.
    for extra in db.query(ProductBarcode).all():
        if extra.code:
            found = by_barcode.setdefault(extra.code.strip(), [])
            if extra.product_id not in found:
                found.append(extra.product_id)

    return by_barcode, by_code, by_name, by_id


def _only(found: list[int] | None, how: str,
          what: str) -> tuple[int | None, str, str] | None:
    """One product, or a refusal saying why there is not one.

    More than one of ours behind a key is not a weaker match, it is no match:
    whichever the query returned first is not an answer. Said rather than
    picked, because the pair would be recorded against the wrong preparation
    and only noticed when an order went out carrying it.
    """
    if not found:
        return None
    if len(found) == 1:
        return found[0], how, ""
    return None, NOTHING, (f"{len(found)} of our lines share that {what}, "
                           f"so this one cannot be told apart")


def _one(row: dict, by_barcode, by_code, by_name) -> tuple[int | None, str, str]:
    """Which product this row is, how it was decided, and anything to say."""
    barcode = (row.get("line.barcode") or "").strip()
    said = _only(by_barcode.get(barcode) if barcode else None, CERTAIN, "barcode")
    if said:
        return said

    code = (row.get("line.code") or "").strip().lower()
    said = _only(by_code.get(code) if code else None, EXACT, "stock code")
    if said:
        return said

    plain = _plain(row.get("line.their_name") or row.get("line.name") or "")
    said = _only(by_name.get(plain) if plain else None, NAMED, "name")
    if said:
        return said
    return None, NOTHING, ""


def read(db: Session, supplier: Supplier, rows: list[dict]) -> dict:
    """What a supplier's file says, matched against what we stock.

    Decides nothing. Returns every row with what it was matched to and how,
    so the screen can apply the certain ones and ask about the rest.
    """
    by_barcode, by_code, by_name, by_id = _index(db)
    held = {
        pair.product_id: pair for pair in
        db.query(SupplierProduct)
        .filter(SupplierProduct.supplier_id == supplier.id).all()}

    out: list[dict] = []
    for n, row in enumerate(rows, start=1):
        their_code = (row.get("line.their_code") or "").strip()
        product_id, how, note = _one(row, by_barcode, by_code, by_name)
        product = by_id.get(product_id) if product_id else None
        was = held.get(product_id) if product_id else None
        out.append({
            "row": n,
            "their_code": their_code,
            "their_name": (row.get("line.their_name")
                           or row.get("line.name") or "").strip(),
            "their_cost": _number(row.get("line.unit_cost")),
            "their_pack": _whole(row.get("line.units_per_pack")),
            "product_id": product_id,
            "product": product.name if product else "",
            "matched_on": how,
            "note": note,
            "trusted": how in TRUSTED,
            # What we already hold for this pair, so a file that disagrees
            # with the record says so rather than overwriting it quietly.
            "had_code": (was.their_code if was else ""),
            "changes_code": bool(was and their_code
                                 and was.their_code != their_code),
        })

    matched = [r for r in out if r["product_id"]]
    trusted = [r for r in matched if r["trusted"]]
    return {
        "supplier_id": supplier.id,
        "supplier": supplier.name,
        "rows": out,
        "read": len(out),
        "matched": len(matched),
        "trusted": len(trusted),
        "needs_a_look": len(matched) - len(trusted),
        "unmatched": len(out) - len(matched),
        "message": (
            f"{len(out)} line(s) read. {len(trusted)} matched on a barcode or "
            f"our own code and can be taken as they are; "
            f"{len(matched) - len(trusted)} matched on a name and want a look; "
            f"{len(out) - len(matched)} match nothing we stock."),
    }


def keep(db: Session, supplier: Supplier, rows: list[dict], *,
         source: str = "") -> dict:
    """Record the pairs somebody has accepted.

    Takes what was accepted rather than re-reading the file, for the same
    reason the buying suggestion does: between seeing the matches and pressing
    the button a person may have dropped half of them, and re-deciding here
    would record something they refused.
    """
    kept = 0
    changed = 0
    # TWO QUERIES, NOT TWO PER LINE.
    #
    # Accepting a price file is a bulk operation by nature — four hundred
    # lines is an ordinary morning — and a `db.get` plus a `db.query` inside
    # the loop is eight hundred round trips to a database in another country.
    # Both sides are fetched once, keyed, and looked up.
    wanted = {int(raw["product_id"]) for raw in rows
              if raw.get("product_id")}
    exists = {product.id for product in db.query(Product.id)
              .filter(Product.id.in_(wanted)).all()} if wanted else set()
    held = {
        pair.product_id: pair for pair in
        db.query(SupplierProduct)
        .filter(SupplierProduct.supplier_id == supplier.id,
                SupplierProduct.product_id.in_(wanted)).all()} if wanted else {}

    for raw in rows:
        product_id = raw.get("product_id")
        their_code = (raw.get("their_code") or "").strip()
        if not product_id or not their_code:
            continue
        if int(product_id) not in exists:
            continue
        pair = held.get(int(product_id))
        if pair is None:
            pair = SupplierProduct(supplier_id=supplier.id,
                                   product_id=product_id)
            db.add(pair)
            held[int(product_id)] = pair
            kept += 1
        elif pair.their_code != their_code:
            changed += 1
        pair.their_code = their_code
        if raw.get("their_name"):
            pair.their_name = str(raw["their_name"])[:200]
        pack = _whole(raw.get("their_pack"))
        if pack and pack > 0:
            pair.pack_size = pack
        cost = _number(raw.get("their_cost"))
        if cost:
            pair.last_cost = cost
        pair.source = source or "a price file"
        pair.updated_at = datetime.utcnow()
    db.commit()
    return {
        "kept": kept, "changed": changed,
        "message": (f"{kept} new code(s) recorded"
                    + (f", {changed} changed" if changed else "")
                    + f" for {supplier.name}."
                    if kept or changed else
                    f"Nothing was recorded for {supplier.name}."),
    }


def _number(value) -> float:
    """A price out of a supplier's file, which is a string of somebody's idea.

    Thousands separators, a currency mark, a trailing minus. Anything that
    does not reduce to a number is nothing, because a cost read wrongly is
    worse than a cost not read.
    """
    if value in (None, ""):
        return 0.0
    said = re.sub(r"[^0-9.\-]", "", str(value))
    try:
        return round(float(said), 4)
    except ValueError:
        return 0.0


def _whole(value) -> int:
    try:
        return int(float(re.sub(r"[^0-9.\-]", "", str(value or ""))))
    except ValueError:
        return 0
