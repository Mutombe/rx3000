"""What the code book suggests for a medicine, and how sure it is.

A claim line is adjudicated on the drug code. Measured on this installation,
of the 1,480 medicines Care Xpress has actually dispensed, 793 carry no code at
all and 606 carry a code that cannot be one - a four or five digit number out
of the pharmacy's own catalogue, sitting in the field the funder adjudicates
on. Eighty-one could be a real code.

WHY THIS PROPOSES AND DOES NOT WRITE

Because matching 16,457 shelf labels to 30,830 published descriptions by text
cannot be done safely without a person, and that was measured before this was
written rather than assumed:

* Padding the pharmacy's own four-digit codes to six digits put 2,227 of them
  in the book, and only 410 of those named the same medicine. "DOVE COTTON
  BUDS PKT 100S" came out as "essentiale capsules". The four-digit numbers are
  catalogue numbers, not drug codes with the zeros eaten.
* Matching on the words of the name put "1ML SYRINGE PROCEDURE" against both a
  10ml syringe and a box of 21G needles, because what those three labels share
  is the word "syringe" or "needle" and nothing else.
* It proposed a different code for medicines that already carried a valid one.
  Which of the two is right is not a question text can answer.

`scheme_codes.nappi_shaped` already says why this matters: "A WRONG CODE IS
WORSE THAN A MISSING ONE, AND IT DOES NOT LOOK WORSE." A blank is marked on
the screen and fixed at the counter. A plausible wrong code reads as answered
and comes back from the funder weeks later as `A21 Drug/Tariff code/ICD not
found`, by which time the medicine has gone and so has the patient.

So this ranks candidates, says what each match rests on, and writes nothing.
The writing is `scheme_codes.remember`, which is what the dispensary's own
correction field already calls and what somebody reviewing a list will call -
in both cases a person has seen the medicine and the candidate together.

HOW SURE IT IS, IN THE ORDER A PHARMACIST SHOULD TRUST IT

  `name and strength`  the molecule words and every dose figure agree, and the
                       book has exactly one code for that pair. The strongest
                       thing text can say.
  `molecule and strength`
                       the book names the molecule and the dose, and our label
                       says the same plus a brand, a maker or a pack. Every
                       dose figure still has to agree and the funder has to
                       publish one code. Only offered when a funder is named,
                       because the code is theirs and not the book's.
  `name`               the molecule words agree and the strength does not
                       appear, or is not in the book's description. One code.
  `several`            the above matched more than one code. Shown, never
                       picked: those are usually pack sizes of the same
                       medicine, and which pack this shelf line is cannot be
                       read off its name.
  `nothing`            not in the book under any spelling we can recognise.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from ..importers.drug_code_book import match_key, strengths_in
from ..models import DrugCode, Product
from . import scheme_codes

#: How sure a proposal is, strongest first.
#:
#: TWO INDEPENDENT ROUTES TO THE SAME CODE is the only tier safe to write
#: without a person, and it was not designed - it was found. Padding the
#: pharmacy's own codes to six digits is not evidence on its own: it put
#: "DOVE COTTON BUDS" against "essentiale capsules" 1,817 times. Matching the
#: name is not conclusive on its own either: it put "1ML SYRINGE PROCEDURE"
#: against a box of needles. But where the name match lands on exactly the
#: code the pharmacy already holds once it is padded, the two agree having
#: started from different things - the label's words and the label's number -
#: and a coincidence would have to be a coincidence twice over.
CONFIRMED = "confirmed"
NAME_AND_STRENGTH = "name and strength"

#: The book names the molecule and the dose; our label says more.
#:
#: A SHELF LABEL IS WRITTEN FOR A DISPENSER AND THE BOOK IS NOT. Ours
#: carries the brand in brackets, the manufacturer, the pack: "AMLODIPINE
#: 10MG 100S (AMLOVAR)" where the book says "AMLODIPINE 10MG". `match_key`
#: compares two sets of words for EQUALITY, which is right for the book
#: against itself and wrong against a label, so one word in brackets was
#: enough to miss the code entirely. Measured on the medicines Care Xpress
#: has dispensed, letting the book's words be a subset of ours doubles to
#: triples what every funder can code, and ambiguity nearly vanishes with
#: it: BonVie goes from 30 matched to 63 with ONE still-ambiguous case.
#:
#: THE DOSE IS WHAT MAKES IT SAFE AND IS REQUIRED HERE, with no exception
#: for a label that carries none. A subset match on words alone is the
#: "COUGH DROPS" trap with fewer words to go wrong: "syringe" is a subset
#: of "1ML SYRINGE PROCEDURE" and of a box of needles. Every dose figure
#: on the label must appear on the book row, and the funder must publish
#: exactly one code for that pair.
MOLECULE_AND_STRENGTH = "molecule and strength"
NAME_ONLY = "name"
SEVERAL = "several"
NOTHING = "nothing"


def _book(db: Session, country: str = "ZW",
          listed_by: str = "") -> tuple[dict, dict]:
    """The code book keyed two ways: by name and strength, and by name alone.

    Read whole, once, because this is asked for a list of medicines at a time
    and fifteen thousand rows is a few megabytes against a query per line.

    `listed_by` NARROWS IT TO ONE FUNDER AND THAT IS A CORRECTNESS MATTER, not
    a saving. The book holds 020079 for amoxycillin 250mg capsules under seven
    funders and 020734 under two. Read whole, a pharmacy holding 020734 has
    `CONFIRMED` returned for BonVie - two routes agreeing on a code BonVie
    does not publish and will refuse. Each funder has to be asked about their
    own list or the strongest tier in this module is the one that lies.
    """
    by_both: dict[tuple[str, str], set[str]] = {}
    by_name: dict[str, set[str]] = {}
    query = (db.query(DrugCode.code, DrugCode.match_key, DrugCode.strengths,
                      DrugCode.listed_by)
             .filter(DrugCode.country == country, DrugCode.active.is_(True)))
    if listed_by:
        query = query.filter(DrugCode.listed_by.ilike(f"%{listed_by}%"))
    for code, key, strengths, lists in query.all():
        if not key:
            continue
        # ilike matches a substring of a comma list, so the name is confirmed
        # against the list itself - otherwise "FBC" would take rows listed by
        # nobody of that name.
        if listed_by and listed_by.strip().upper() not in [
                part.strip().upper() for part in str(lists or "").split(",")]:
            continue
        by_both.setdefault((key, strengths or ""), set()).add(code)
        by_name.setdefault(key, set()).add(code)
    return by_both, by_name


def subsets(db: Session, country: str = "ZW",
            listed_by: str = "") -> dict[str, list[tuple]]:
    """The book indexed for the subset test, optionally one funder's only.

    Keyed on each word of the book's name, so a label is tested against
    the rows that share a word with it rather than against all fifteen
    thousand. `listed_by` narrows it to one funder because A CODE IS PER
    FUNDER: amoxycillin 250mg capsules is 020079 at seven of them and
    020734 at First Mutual and Flimas, so a book read whole would offer
    two codes for one medicine and call it ambiguous when neither funder
    is in any doubt.
    """
    out: dict[str, list[tuple]] = {}
    query = (db.query(DrugCode.code, DrugCode.match_key,
                      DrugCode.strengths, DrugCode.listed_by)
             .filter(DrugCode.country == country,
                     DrugCode.active.is_(True)))
    if listed_by:
        query = query.filter(DrugCode.listed_by.ilike(f"%{listed_by}%"))
    for code, key, strengths, lists in query.all():
        if not key:
            continue
        # ilike matches a substring, and the column holds a comma list, so
        # the name is confirmed against the list itself. Without this
        # "FBC" would also take every row listed by nobody of that name.
        if listed_by and listed_by.strip().upper() not in [
                part.strip().upper() for part in str(lists or "").split(",")]:
            continue
        words = frozenset(key.split())
        for word in words:
            out.setdefault(word, []).append((words, strengths or "", code))
    return out


def _subset_codes(name: str, index: dict[str, list[tuple]]) -> set[str]:
    """Codes whose whole name is contained in this label, at its dose."""
    mine = frozenset(match_key(name).split())
    strengths = strengths_in(name)
    if not mine or not strengths:
        return set()
    found = set()
    for word in mine:
        for words, theirs, code in index.get(word, ()):
            if words <= mine and theirs == strengths:
                found.add(code)
    return found


def padded(code: str) -> str:
    """The pharmacy's own code in the form a funder adjudicates on, or "".

    Only ever used to COMPARE against a code the book arrived at some other
    way. Padding on its own proves nothing - see the note on `CONFIRMED`.
    """
    text = (code or "").strip()
    return text.zfill(6) if text.isdigit() and len(text) <= 6 else ""


def for_one(name: str, by_both: dict, by_name: dict, has: str = "",
            index: dict | None = None) -> dict:
    """What the book offers for one shelf label.

    `index` is `subsets()`, and passing it adds the
    `MOLECULE_AND_STRENGTH` tier. Left out, this answers exactly as it
    always did - the callers that do not have a funder in hand have no
    business proposing a per-funder code.
    """
    key = match_key(name)
    if not key:
        return {"confidence": NOTHING, "codes": [], "on": ""}
    strengths = strengths_in(name)
    mine = padded(has)

    # A STRENGTH THAT IS NOT THERE AGREES WITH NOTHING. The pair key holds ""
    # for a book row whose description carries no dose figure, so asking for
    # (key, "") finds the rows that are equally silent and answers in the voice
    # of the strongest tier - "name and strength" - on the strength of neither
    # side having one. That is what "COUGH DROPS" and "NEEDLES" matched on.
    # Where the label says no dose, the name is all there is, and the tier
    # below is the honest one; this is what the tier list in this module's own
    # docstring has always said `name` means.
    exact = by_both.get((key, strengths), set()) if strengths else set()
    loose = by_name.get(key, set())
    # Worked out before the tiers rather than inside one, because the
    # pharmacy's own code has to be checked against these too: a label the
    # equality keys miss is exactly the label whose brand is in brackets, and
    # refusing it the `CONFIRMED` tier would leave the strongest evidence in
    # the whole module unreachable for the labels it most applies to.
    wider = _subset_codes(name, index) if index is not None else set()

    # THE TWO ROUTES AGREE. Checked against every candidate set, including the
    # ambiguous ones: where the book offers five codes for a molecule and one
    # of them is the code the pharmacy already holds, that is the pack this
    # shelf line is - which is exactly the question the name could not answer.
    if mine and (mine in exact or mine in loose or mine in wider):
        return {"confidence": CONFIRMED, "codes": [mine],
                "on": f"{key} names it, and {has} is {mine} once padded"}

    if len(exact) == 1:
        return {"confidence": NAME_AND_STRENGTH, "codes": sorted(exact),
                "on": f"{key} at {strengths}" if strengths else key}
    if len(exact) > 1:
        return {"confidence": SEVERAL, "codes": sorted(exact),
                "on": f"{key} at {strengths}"}

    # OUR LABEL SAYS MORE THAN THE BOOK DOES, which is not a disagreement.
    # Asked only once the equality tiers have found nothing, so no match
    # that used to be made is made differently now.
    if index is not None:
        if len(wider) == 1:
            return {"confidence": MOLECULE_AND_STRENGTH,
                    "codes": sorted(wider),
                    "on": f"{key} at {strengths}, the book saying less"}
        if len(wider) > 1:
            return {"confidence": SEVERAL, "codes": sorted(wider),
                    "on": f"{key} at {strengths}, the book saying less"}
    if len(loose) == 1:
        return {"confidence": NAME_ONLY, "codes": sorted(loose), "on": key}
    if len(loose) > 1:
        return {"confidence": SEVERAL, "codes": sorted(loose), "on": key}
    return {"confidence": NOTHING, "codes": [], "on": key}


def describe(db: Session, codes: list[str],
             country: str = "ZW") -> dict[str, dict]:
    """What the book says each of these codes is, and who publishes it."""
    if not codes:
        return {}
    out: dict[str, dict] = {}
    for row in (db.query(DrugCode)
                .filter(DrugCode.country == country,
                        DrugCode.code.in_(list(codes)[:200])).all()):
        at = out.setdefault(row.code, {"code": row.code, "descriptions": [],
                                       "listed_by": set()})
        if row.description not in at["descriptions"]:
            at["descriptions"].append(row.description)
        at["listed_by"].update(f for f in (row.listed_by or "").split(",") if f)
    for at in out.values():
        at["listed_by"] = sorted(at["listed_by"])
    return out


def for_products(db: Session, products: list[Product],
                 country: str = "ZW", listed_by: str = "") -> list[dict]:
    """A proposal for each of these medicines, with what it stands on.

    Every row says what the medicine carries TODAY as well as what the book
    offers, because the decision is between the two and a screen showing only
    the proposal invites somebody to accept one over a code that was right.

    `listed_by` names the funder whose code is wanted - "BONVIE", "FIRST
    MUTUAL" - and is how this is asked for one medical aid at a time. THAT IS
    THE SHAPE THE ANSWER ACTUALLY HAS: amoxycillin 250mg capsules is 020079 at
    seven funders and 020734 at two, so one code per medicine is right for
    seven and refused by two. Named, the subset tier is offered as well.
    """
    by_both, by_name = _book(db, country, listed_by)
    index = subsets(db, country, listed_by) if listed_by else None
    out = []
    for product in products:
        had = (product.nappi_code or "").strip()
        guess = for_one(product.name or "", by_both, by_name, had, index)
        out.append({
            "product_id": product.id,
            "name": product.name,
            "has": had,
            # Whether this medicine has a code at all. It used to be
            # whether the code was six to nine digits, and the estate
            # disagrees: four-digit codes appear in APPROVED claims 69% of
            # the time against 45% for six-digit ones. What is still worth
            # saying is that a medicine with NOTHING cannot be claimed.
            # See `scheme_codes.nappi_shaped`.
            "has_is_usable": scheme_codes.nappi_shaped(had),
            "listed_by": listed_by,
            "confidence": guess["confidence"],
            "codes": guess["codes"],
            "matched_on": guess["on"],
        })
    return out
