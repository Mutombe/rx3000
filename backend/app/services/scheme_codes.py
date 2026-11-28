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

#: How long a NAPPI was believed to be, and NOTHING READS IT ANY MORE.
#:
#: It was written from two approved claims carrying 003064 and 007286. Four
#: months and 237 claim lines later the estate says something else: four-digit
#: codes are in approved claims 69% of the time against 45% for six-digit
#: ones, and 5,875 of this catalogue's entries are four digits. Two samples
#: were not a length rule, they were two samples.
#:
#: Kept, and kept here, because this is the shape of the mistake and the next
#: person to reach for a length rule should meet it before they write one -
#: and because the guard that holds the line plants exactly this constant back
#: into `nappi_shaped` to prove it would be caught.
#: See `qa/a-short-code-is-not-a-wrong-code.py`.
NAPPI_DIGITS = range(6, 10)


#: Which words at the FRONT of a medical aid's name say whose code list it
#: adjudicates on.
#:
#: SPELLED OUT RATHER THAN MATCHED LOOSELY. A scheme whose funder cannot be
#: named from its own row is reported as having no list, never guessed at: the
#: nine funders who published are the nine, and PSMAS, Nyaradzo, Masca,
#: Emerald, Budget Health, Ultra-Med, Quest, HMMAS and the Engineering fund
#: are not among them.
#:
#: AND IT IS A PREFIX, NOT A SUBSTRING. This used to ask whether a funder's
#: name appeared anywhere in a scheme's name, which got the right answer for
#: the wrong reason and could not be checked. The case that showed it is
#:
#:     NORTHERN, NORTHERN ALLIANCE (ZWG)        -> ALLIANCE
#:     NORTHERN USD MANUAL / USD BIOMETRIC      -> ALLIANCE
#:
#: Under the substring rule the first of those read Alliance's list because
#: the word "alliance" happens to sit in the middle of its name, and the other
#: two - the same funder, same codes - read no list at all. One scheme of
#: three coded, by an accident of spelling. The answer is that Northern IS
#: Alliance and uses Alliance's codes, which is a fact about the funder that
#: no rule about letters could have produced; it is stated below, where it can
#: be read and corrected, and all three schemes now get the same list.
#:
#: So the marker has to be the head of the name, and whose list each funder
#: reads has to be written down. A substring that lands in the middle of a
#: name is not evidence about who administers a scheme either way.
#:
#: The same change drops "cmed" and "bonv" as free-standing markers: CELLMED
#: CMED BIOMETRIC and BONVIE ZWL MANUAL both lead with the administrator, so
#: nothing needs them, and as substrings they would match any name containing
#: those four letters.
#:
#: Longest marker first, so "FIRST MUTUAL" is not reached by a shorter one.
#: Checked across the whole estate with --schemes, which prints what every
#: scheme resolves to; that listing is the review.
WHOSE = (
    ("FIDELITY LIFE", "FLIMAS"),
    ("FIRST MUTUAL", "FIRST MUTUAL"),
    ("GENERATION", "GENERATION"),
    ("ALLIANCE", "ALLIANCE"),
    ("CELLMED", "CELLMED"),
    ("BONVIE", "BONVIE"),
    ("MAISHA", "MAISHA"),
    ("FLIMAS", "FLIMAS"),
    ("CIMAS", "CIMAS"),
    #: Alliance Health Super Select. Its own pay office, AHSSZWA, also holds
    #: the scheme spelled out in full - "ALLIANCE SUPER SELECT BIOMETRIC
    #: RTGS" - which is what settles whose list it reads.
    ("AHSS", "ALLIANCE"),
    #: Northern and Northern Alliance are Alliance and claim on Alliance's
    #: codes. Confirmed from the counter, 28 November 2026: "Northen Alliance
    #: == Alliance, they use the same code". Not derivable from the name -
    #: "NORTHERN USD MANUAL" says nothing about Alliance at all - which is
    #: why it is a line here rather than a rule.
    ("NORTHERN", "ALLIANCE"),
    ("FMH", "FIRST MUTUAL"),
    ("FBC", "FBC"),
)

#: The nine lists, in the order they are reported.
#: What the sweep stamps against a code it took from a funder's published
#: list, and against one that list could not settle. BOTH CONTAIN "published
#: list", which is load-bearing twice over: `--drop-stale` finds this tool's
#: own rows with `source ILIKE '%published list%'`, and `remember`'s
#: `NOT ILIKE '%counter%'` is what keeps a correction typed at a till from
#: being overwritten by next year's file.
#:
#: AND THEY HAVE TO FIT. `SchemeProductCode.source` is String(40) and the
#: longest funder here is FIRST MUTUAL, so the room for a marker is 27
#: characters. "published list, chosen among several" was 35 and the write
#: died on its first chosen batch, four minutes in, after thousands of good
#: rows had already gone in. Guarded now, in
#: qa/a-code-is-for-the-package-in-the-hand.py.
SAID = "published list"
GUESSED = "published list, chosen"

FUNDERS = ("ALLIANCE", "BONVIE", "CELLMED", "CIMAS", "FBC", "FIRST MUTUAL",
           "FLIMAS", "GENERATION", "MAISHA")

def whose_list(name: str) -> str:
    """The funder whose published list this medical aid reads, or "".

    Matched on the front of the name. See `WHOSE` for why that is not a
    refinement of a substring test but the difference between coding Northern
    Alliance correctly and coding it as Alliance Health.
    """
    head = " ".join(str(name or "").upper().replace(",", " ").split())
    for marker, funder in WHOSE:
        if head == marker or head.startswith(marker + " "):
            return funder
    return ""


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

    THE LENGTH RULE IS GONE, AND IT WAS WRONG. This used to require six to
    nine digits and mark everything else as a code the funder would reject.
    Measured against every claim this pharmacy has actually filed on the NH263
    production estate, 19 November 2026:

        4 digits    26 sent    18 in an APPROVED claim   (69%)
        5 digits    25 sent    14 in an APPROVED claim   (56%)
        6 digits   186 sent    83 in an APPROVED claim   (45%)

    Short codes are approved MORE often than six-digit ones, and not one
    refusal in the log mentions the code at all - they are biometric and test
    environment. Meanwhile 5,875 of this catalogue's own entries are four
    digits, so the rule marked most of the shop. Reported from the counter:

        "4 digit codes are okay just as much as the 6 digit codes, there is
        no need to shame them"

    Right, and the register proves it. A warning that is wrong most of the
    time teaches a dispenser to click past the one that is right, which is
    what this function was written to avoid and what it caused instead. What
    is left is the only thing that is actually true: a code is there, or it is
    not.
    """
    code = (code or "").strip()
    return bool(code)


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
