"""What each funder calls a medicine, and where that answer came from.

A claim line is adjudicated on a NAPPI code. The funder matches the code, not
the name, so a line carrying the wrong one is paid for the wrong medicine and a
line carrying none is not paid at all — and the pharmacy finds out weeks later
in a remittance, by which time the medicine has gone and the patient has too.

Three things this module exists to keep straight:

* **The code belongs to a (scheme, medicine) pair, not to a medicine.** Each
  funder issues its own. Cimas publishes a list; most never say anything.
* **There is a fallback, and it must be labelled as one.** Where a scheme has
  said nothing, the pharmacy's own general NAPPI is the best guess available and
  is better than a blank — but the dispenser has to be able to see that it is a
  guess, or they will trust it exactly as far as they trust a published one.
* **Correcting it corrects the catalogue.** The code is the same on every script
  that medicine will ever appear on, so it is taught once and kept.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy.exc import IntegrityError

from sqlalchemy.orm import Session

from ..models import MedicalAid, Product, SchemeProductCode, User

#: Where an answer came from, in the order a dispenser should trust it.
SCHEME = "scheme"        # this funder's own code, published or typed here
GENERAL = "general"      # the pharmacy's own NAPPI, standing in
NONE = "none"

#: How long a real NAPPI is. Six and seven digits are the common forms and nine
#: occurs with a check digit; the two approved claims this software has filed
#: carried 003064 and 007286.
NAPPI_DIGITS = range(6, 10)


def nappi_shaped(code: str) -> bool:
    """Whether a code could be a NAPPI at all.

    A WRONG CODE IS WORSE THAN A MISSING ONE, AND IT DOES NOT LOOK WORSE.

    A line with no code is marked on the screen and the dispenser fixes it. A
    line carrying the pharmacy's own catalogue number instead of a NAPPI looks
    answered, reads as answered, and is rejected by the funder weeks later -
    `A21 Drug/Tariff code/ICD not found`, observed from Alliance Health on 18
    October 2026 against a four-digit code.

    This is not a hypothetical. At one pharmacy on this installation 6,078 of
    7,833 coded products carry a four-digit catalogue code in the NAPPI field
    and 57 medicines carry a numeric code of NAPPI length - so almost every
    claim line would have been rejected for a field that appeared filled in.

    Deliberately shape only, and deliberately generous: this cannot say whether
    a NAPPI is the RIGHT NAPPI, only whether it could be one at all. Being
    wrong in the strict direction would mark correct codes and teach dispensers
    to click past the mark, which is how a warning stops working.

    Asked of every code regardless of where it came from. A four-digit code is
    refused by the funder whether the pharmacy's catalogue supplied it, an
    importer did, or a dispenser typed it, so there is no origin that earns the
    benefit of the doubt. Nothing is blocked by it - the code is still stored
    and still sent, because a pharmacy may know something this does not; what
    changes is that the screen says what the funder will do with it.
    """
    code = (code or "").strip()
    return bool(code) and code.isdigit() and len(code) in NAPPI_DIGITS


def for_products(db: Session, medical_aid_id: int | None,
                 product_ids: list[int]) -> dict[int, dict]:
    """The code each of these medicines claims under, in one query pair.

    Asked for a whole basket at once rather than a line at a time: this is read
    on every keystroke while a script is being built, and a query per line is a
    round trip per line on the screen a pharmacy spends its day on.
    """
    wanted = [int(p) for p in product_ids if p]
    if not wanted:
        return {}

    products = {p.id: p for p in db.query(Product).filter(Product.id.in_(wanted)).all()}
    mine: dict[int, SchemeProductCode] = {}
    if medical_aid_id:
        mine = {row.product_id: row for row in
                db.query(SchemeProductCode)
                .filter(SchemeProductCode.medical_aid_id == medical_aid_id,
                        SchemeProductCode.product_id.in_(wanted))
                .all()}

    out: dict[int, dict] = {}
    for product_id in wanted:
        product = products.get(product_id)
        if product is None:
            continue
        row = mine.get(product_id)
        if row is not None and (row.code or "").strip():
            held = row.code.strip()
            shaped = nappi_shaped(held)
            out[product_id] = {
                "product_id": product_id, "code": held,
                "origin": SCHEME, "source": row.source or "",
                # ONE RULE, WHOEVER SUPPLIED IT. A code that cannot be a NAPPI
                # is rejected by the funder whether it was published, imported
                # or typed at the counter, so trusting it because a human
                # asserted it would put the mark on the catalogue's mistakes and
                # not on the ones made here. Nothing is blocked: the value is
                # stored and sent, and the screen says what will happen to it.
                "doubtful": not shaped,
                "said": ("" if shaped else
                         f"{held} is stored as this scheme's code but cannot be "
                         f"a NAPPI, so the funder will not identify the medicine "
                         f"from it. The NAPPI is on the box."),
                "set_by": (row.set_by.full_name or row.set_by.username)
                          if row.set_by else "",
                "updated_at": row.updated_at.isoformat() if row.updated_at else "",
            }
        elif (product.nappi_code or "").strip():
            borrowed = product.nappi_code.strip()
            shaped = nappi_shaped(borrowed)
            out[product_id] = {
                "product_id": product_id, "code": borrowed,
                "origin": GENERAL, "source": "the pharmacy's own NAPPI",
                "set_by": "", "updated_at": "",
                # Only ever said of the pharmacy's own code standing in. A code
                # the funder published, or one a dispenser typed off the box, is
                # this funder's answer and is not second-guessed on its length.
                "doubtful": not shaped,
                "said": ("" if shaped else
                         f"{borrowed} is the pharmacy's catalogue number, not a "
                         f"NAPPI - a funder cannot identify the medicine from "
                         f"it and will reject the line. The NAPPI is on the "
                         f"box."),
            }
        else:
            out[product_id] = {"product_id": product_id, "code": "",
                               "origin": NONE, "source": "", "set_by": "",
                               "updated_at": "", "doubtful": False, "said": ""}
    return out


def remember(db: Session, *, medical_aid_id: int, product_id: int, code: str,
             user: User | None = None, source: str = "typed at the counter",
             pharmacy_id: int | None = None) -> SchemeProductCode:
    """Keep what this funder calls this medicine, from now on.

    An empty code deletes the scheme's own entry rather than storing a blank,
    so "no, that was wrong" falls back to the pharmacy's general NAPPI instead
    of being pinned to nothing.
    """
    code = (code or "").strip()[:24]
    row = (db.query(SchemeProductCode)
           .filter(SchemeProductCode.medical_aid_id == medical_aid_id,
                   SchemeProductCode.product_id == product_id).first())
    if not code:
        if row is not None:
            db.delete(row)
            db.commit()
        return row
    if row is None:
        row = SchemeProductCode(medical_aid_id=medical_aid_id, product_id=product_id)
        if pharmacy_id is not None:
            row.pharmacy_id = pharmacy_id
        db.add(row)
    row.code = code
    row.source = source
    row.set_by_id = user.id if user else None
    row.updated_at = datetime.utcnow()
    # TEACHING THE SAME CODE TWICE MUST NOT BE AN ERROR.
    #
    # `uq_scheme_product_code` is unique on (medical_aid_id, product_id), and
    # the read above happens before the write. Two saves of the same line that
    # overlap - the counter's field fires on Enter AND on blur, and two tills
    # can be taught the same medicine in the same second - both read nothing,
    # both insert, and the loser got "Something went wrong at our end". Three
    # of those in the trail on 2026-11-17 within two minutes, all on scheme 6,
    # while somebody worked down a list. The code WAS saved by the sibling
    # request, so the screen showed a success and a fault together, which is
    # the worst thing a screen can say.
    #
    # Nothing here needs a lock. The constraint has already decided who holds
    # the row; this re-reads it and writes the same answer onto it, so both
    # callers end up having said what they came to say. The last writer wins,
    # which is what a dispenser typing a code off the box expects.
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        held = (db.query(SchemeProductCode)
                .filter(SchemeProductCode.medical_aid_id == medical_aid_id,
                        SchemeProductCode.product_id == product_id).first())
        if held is None:
            # Not the race, then: something else about this row is refused and
            # saying so is better than reporting a success nobody got.
            raise
        held.code = code
        held.source = source
        held.set_by_id = user.id if user else None
        held.updated_at = datetime.utcnow()
        if pharmacy_id is not None and getattr(held, "pharmacy_id", None) is None:
            held.pharmacy_id = pharmacy_id
        db.commit()
        db.refresh(held)
        return held
    db.refresh(row)
    return row


def missing_for(db: Session, medical_aid_id: int | None,
                product_ids: list[int]) -> list[int]:
    """Which of these cannot be claimed as they stand.

    A medicine standing on the pharmacy's general NAPPI is NOT counted missing
    where that NAPPI could be one: it has a code and the claim will carry it.

    It IS counted where the standing-in code cannot be a NAPPI at all, because
    the funder's answer to those is the same as its answer to a blank - the line
    is rejected - and a dispenser told "nothing is missing" about a line that
    will not be paid has been told the wrong thing. See `nappi_shaped`.
    """
    known = for_products(db, medical_aid_id, product_ids)
    return [pid for pid, row in known.items()
            if row["origin"] == NONE or row.get("doubtful")]
