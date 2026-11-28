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

from ..importers.drug_code_book import (form_conflict, form_of,
                                        form_from, head_words, label_of,
                                        match_key, packs_in, strengths_in)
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
#: THE BOOK PUBLISHES ONE MEDICINE UNDER SEVERAL CODES, and says so itself:
#: every candidate reduces to the same words, the same dose and the same form.
#: Cimas have three codes reading "METFORMIN 500MG  (METFORMIN)" and five
#: reading "IBUPROFEN COATED TABLETS 400MG". Whichever is taken names the
#: medicine in the dispenser's hand, so this is a pick with no wrong answer
#: about WHAT is being claimed for - only about which of the funder's own
#: duplicate codes they would rather receive.
SAME_MEDICINE = "the same medicine under several codes"
#: The pack size or the dimension on our label matches exactly one candidate.
#: `match_key` throws both away, which is right everywhere except here.
PACK_DECIDES = "the pack decides it"
#: ONE OF SEVERAL, CHOSEN RATHER THAN ESTABLISHED. The funder publishes more
#: than one code at this dose and nothing in the database says which: an SR
#: against a plain tablet, a cream against a lotion, a record with no dose
#: against candidates that differ on it. The tier exists so that a chosen
#: code never passes for a settled one - it is written with its own `source`,
#: it is the only tier a later sweep may overturn, and a counter correction
#: beats it like any other import.
#:
#: Asked for from the counter: "just give products their respective codes ...
#: the pharmacist will correct it if they think its worng". Held back until
#: then, and the reason it was held back is still true - a missing code asks
#: the counter a question, while a wrong one has the claim refused while
#: looking answered. What makes it bearable is that it is LABELLED.
CHOSEN = "chosen among several"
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


def forms_by_code(db: Session, country: str = "ZW",
                  listed_by: str = "") -> dict[str, set[str]]:
    """Which dose form(s) the book publishes each code as.

    Per CODE and not per row, because the book describes one code several ways
    and only some of its descriptions name a form: 011358 is "ESOZ 40MG
    (ESOMEPRAZOLE) TABLETS 10S" at one funder and "NEXIUM(ESOMEPRAZOLE) 40MG"
    at another, the second saying nothing. Asked row by row, a label reading
    INJ matches the silent row and the conflict is never seen - which is
    exactly how it was missed. Folded per code, the code is known to be
    published as a tablet and a vial is refused against it.
    """
    out: dict[str, set[str]] = {}
    query = (db.query(DrugCode.code, DrugCode.description, DrugCode.listed_by)
             .filter(DrugCode.country == country, DrugCode.active.is_(True)))
    if listed_by:
        query = query.filter(DrugCode.listed_by.ilike(f"%{listed_by}%"))
    for code, description, lists in query.all():
        if listed_by and listed_by.strip().upper() not in [
                part.strip().upper() for part in str(lists or "").split(",")]:
            continue
        found = form_of(description)
        if found:
            out.setdefault(code, set()).update(found)
    return out


def _agrees_on_form(name: str, codes: set[str],
                    forms: dict[str, set[str]] | None,
                    ours: set[str] | None = None) -> set[str]:
    """Those of these codes that could be the same package as this label.

    A WRONG CODE IS WORSE THAN A MISSING ONE, and this is the version of that
    which survived every other check in this module. Measured on the live
    catalogue, in a sample of twenty-two proposals from the subset tier, twice:

        NEXIUM(ESOMEPRAZOLE) 40MG INJ 10S   ->  011358, published as TABLETS
        ESOMEPRAZOLE 40MG INJECTION PCD     ->  011362, published as TABLETS

    `FORM_WORDS` strips "inj" and "tablets" before anything is compared, which
    is right for telling two spellings of one medicine apart and leaves the
    matcher unable to tell a vial from a box. The funder is then asked to pay
    for the wrong package of the right molecule, which they do, and the
    pharmacy finds out in a remittance.

    Silence is not disagreement - see `form_conflict`. A code the book names no
    form for is left alone, which is most of them.
    """
    if not forms:
        return codes
    # NO EARLY RETURN WHEN OUR LABEL NAMES NO FORM. That is what this did
    # first, and it left the half of the fault that matters: a shelf label is
    # silent about the form far more often than the book is, so the silent
    # side is exactly where a suppository takes a tablet's place. The rule for
    # a one-sided answer lives in `form_conflict` - see `UNMISTAKABLE` - and
    # it has to be asked rather than skipped.
    #
    # AND `ours` MAY COME FROM THE RECORD RATHER THAN THE NAME. A catalogue
    # line reading "DICLOFENAC" with TABLET in its `dosage_form` column states
    # its form; it just does not state it in the field this used to read. See
    # `form_from`. It cannot be appended to `name` instead, because
    # `match_key` would take the word into the key - see `label_of`.
    ours = form_of(name) if ours is None else ours
    return {c for c in codes if not form_conflict(ours, forms.get(c, set()))}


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
    # THE BOOK'S ROW HAS TO BE ABOUT THE THING OUR LABEL LEADS WITH. See
    # `head_words`: without this, "HALF DARROWS H/C 5% DEXTROSE 1000ML" takes
    # the code for "DEXTROSE 5% 1000ML", because the book's words are a subset
    # of ours and every dose figure agrees. The extra words are a different
    # fluid, not a brand.
    head = head_words(name)
    found = set()
    for word in mine:
        for words, theirs, code in index.get(word, ()):
            if words <= mine and theirs == strengths and (words & head):
                found.add(code)
    return found


def padded(code: str) -> str:
    """The pharmacy's own code in the form a funder adjudicates on, or "".

    Only ever used to COMPARE against a code the book arrived at some other
    way. Padding on its own proves nothing - see the note on `CONFIRMED`.
    """
    text = (code or "").strip()
    return text.zfill(6) if text.isdigit() and len(text) <= 6 else ""


def choose(name: str, codes: set[str], shapes: dict | None) -> str:
    """One of several, on the best evidence left, and the same one every run.

    NOT ARBITRARY WHERE IT DOES NOT HAVE TO BE. Ranked by how much of our
    label's own wording the candidate's description shares - which catches the
    brand, the salt and the extra word that `match_key` keeps but that the
    equality tiers could not use because they need the whole key to agree -
    then by whether it names our dose, then by the lowest code so that two
    runs never disagree.

    It remains a choice. Where the candidates differ in a way our record does
    not mention - "SYNALAR N CREAM 15G" against SYNALAR C, both sharing
    exactly "synalar" and "cream" - nothing here can do better than be
    consistent and say so. See `CHOSEN`.
    """
    mine = set(match_key(name).split())
    dose = strengths_in(name)

    def rank(code: str):
        best = (0, 0)
        for shape in (shapes or {}).get(code, ()):
            key, their_dose = shape[0], shape[1]
            # SILENCE BEATS CONTRADICTION. A description that names no
            # strength does not disagree with ours; one that names a
            # different strength does, and picking it sends a claim for
            # another medicine. Sampled before this rule existed:
            # "DEXTROSE 5% 1000ML" took 035024, published as 10%, and a
            # metformin recorded at 850mg took the 500mg code.
            agrees = 2 if their_dose and their_dose == dose else (
                1 if not their_dose or not dose else 0)
            best = max(best, (len(set(key.split()) & mine), agrees))
        return (-best[0], -best[1], code)

    return sorted(codes, key=rank)[0]


def _one_of(codes: set[str], on: str, shapes, packs, our_pack,
            duplicates: bool = True, pick: bool = False) -> dict:
    """A settled pick where `settle` can make one, and `SEVERAL` otherwise.

    `duplicates` is False for the name tier, where the dose agreement that
    makes the duplicate rule safe was never established - see the note at
    that tier. The PACK rule still applies there, because it is evidence off
    our own label about WHICH candidate this is, rather than a statement that
    the choice does not matter.
    """
    picked, tier, why = settle(codes, shapes if duplicates else None,
                               packs, our_pack)
    if not picked and pick:
        # NOTHING ESTABLISHED IT, SO IT IS CHOSEN. Only when asked for: the
        # default is still to leave the set for a person. See `CHOSEN`.
        return {"confidence": CHOSEN,
                "codes": [choose(on, codes, shapes)],
                "on": f"{on}; one of {len(codes)}, chosen",
                "instead_of": sorted(codes)}
    if picked:
        return {"confidence": tier, "codes": [picked], "on": f"{on}; {why}",
                # The ones it was picked out of, so a reviewer can see the
                # choice rather than just its result.
                "instead_of": sorted(c for c in codes if c != picked)}
    return {"confidence": SEVERAL, "codes": sorted(codes), "on": on}


def settle(codes: set[str], shapes: dict | None, packs: dict | None,
           our_pack: set[str] | None) -> tuple[str, str, str]:
    """One code out of several, or ("", "", "") when nothing settles it.

    ONLY WHERE THE BOOK ITSELF SETTLES IT. Neither rule here guesses: the
    first fires when the funder has published the same medicine more than
    once, the second when our label names the pack and one candidate shares
    it. Everything else is left ambiguous on purpose - 189 pairs whose record
    carries no dose while the candidates differ on it, 183 whose candidates
    are different articles, and 1,673 with a real difference between them. A
    wrong code is worse than a missing one, and for those the deciding fact is
    not in the database at all.

    WHICH DUPLICATE. The lowest code, because it has to be the same one on
    every run - a sweep that reshuffles a pharmacy's codes each time it is run
    is worse than one that never ran. It is arbitrary and it is correctable:
    the field in Pay & Dispense overwrites it and is stamped so no later sweep
    can take it back.
    """
    # THE PACK FIRST, because it is evidence off our own label about which
    # of these candidates this is, where the duplicate rule below only ever
    # says that choosing between them does not matter. Asked in the other
    # order, a set the pack could have decided is settled arbitrarily instead.
    if packs and our_pack:
        hits = [c for c in codes if our_pack & (packs.get(c) or set())]
        if len(hits) == 1:
            return (hits[0], PACK_DECIDES,
                    f"the pack is {'/'.join(sorted(our_pack))}")

    if shapes:
        # Non-empty INTERSECTION, not equality, because one code can carry
        # several descriptions: First Mutual's 007247 is published as both
        # "LOSARTAN 50MG TAB" and "LOSARTAN 25MG TABLETS", and 007248 only as
        # the 50mg. Both are published for the 50mg tablet, which is the
        # medicine in hand, so they are interchangeable for it.
        common = None
        for code in codes:
            shape = shapes.get(code) or frozenset()
            common = shape if common is None else (common & shape)
            if not common:
                break
        if common:
            return min(codes), SAME_MEDICINE, "the book publishes it twice"

    return "", "", ""


def our_pack(name: str, units_per_pack=None) -> set[str]:
    """The pack this shelf line is, from its name and from its own column.

    `units_per_pack` is carried because a label does not always write the
    count it does hold: "GAUZE SWABS 100MM X100MM" with 100 in the column is
    a hundred swabs whether or not anybody typed 100S.
    """
    found = packs_in(name)
    try:
        n = int(float(units_per_pack))
    except (TypeError, ValueError):
        n = 0
    if n > 0:
        found = found | {f"{n}s"}
    return found


def shapes_by_code(db: Session, country: str = "ZW",
                   listed_by: str = "") -> tuple[dict, dict]:
    """What each code is published AS, and the packs it is published IN.

    `shapes[code]` is a set of (words, doses, form) triples - one per
    description the book carries for that code - which is what lets two codes
    be compared for being the same medicine. `packs[code]` is every pack count
    and dimension its descriptions mention.

    Per code and not per row, for the reason in `forms_by_code`.
    """
    shapes: dict[str, set] = {}
    packs: dict[str, set] = {}
    query = (db.query(DrugCode.code, DrugCode.description, DrugCode.listed_by)
             .filter(DrugCode.country == country, DrugCode.active.is_(True)))
    if listed_by:
        query = query.filter(DrugCode.listed_by.ilike(f"%{listed_by}%"))
    for code, description, lists in query.all():
        if listed_by and listed_by.strip().upper() not in [
                part.strip().upper() for part in str(lists or "").split(",")]:
            continue
        shapes.setdefault(code, set()).add(
            (match_key(description), strengths_in(description),
             frozenset(form_of(description)),
             # THE PACK IS PART OF WHAT THE CODE IS. Left out of this tuple,
             # two codes that reduce to the same words are called the same
             # medicine however differently they are packed - and the guard
             # caught it on the pair the pack rule exists for:
             #
             #     605350  GAUZE SWABS 75MM X 75MM
             #     608390  GAUZE SWABS 100MM X 100MM
             #
             # both "gauze swabs" to `match_key`, both silent about dose and
             # form, and not the same article at all.
             frozenset(packs_in(description))))
        found = packs_in(description)
        if found:
            packs.setdefault(code, set()).update(found)
    return shapes, packs


def for_one(name: str, by_both: dict, by_name: dict, has: str = "",
            index: dict | None = None,
            forms: dict[str, set[str]] | None = None,
            our_form: set[str] | None = None,
            shapes: dict | None = None,
            packs: dict | None = None,
            our_pack: set[str] | None = None,
            pick: bool = False) -> dict:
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
    # EVERY TIER, NOT JUST THE SUBSET ONE. The equality keys compare two
    # `match_key`s, and `match_key` has already thrown the form away, so
    # "ESOMEPRAZOLE 40MG INJECTION" and "ESOMEPRAZOLE TABLETS 40MG" are the
    # same key. Applied here, once, before the tiers are decided - a candidate
    # that cannot be this package should not be able to reach the strongest
    # tier in the module, and `confirmed` is not exempt: two routes agreeing on
    # a tablet does not make the vial in the dispenser's hand a tablet.
    exact = _agrees_on_form(name, exact, forms, our_form)
    loose = _agrees_on_form(name, loose, forms, our_form)
    # Worked out before the tiers rather than inside one, because the
    # pharmacy's own code has to be checked against these too: a label the
    # equality keys miss is exactly the label whose brand is in brackets, and
    # refusing it the `CONFIRMED` tier would leave the strongest evidence in
    # the whole module unreachable for the labels it most applies to.
    wider = _agrees_on_form(
        name, _subset_codes(name, index) if index is not None else set(),
        forms, our_form)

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
        return _one_of(exact, f"{key} at {strengths}", shapes, packs, our_pack,
                       pick=pick)

    # OUR LABEL SAYS MORE THAN THE BOOK DOES, which is not a disagreement.
    # Asked only once the equality tiers have found nothing, so no match
    # that used to be made is made differently now.
    if index is not None:
        if len(wider) == 1:
            return {"confidence": MOLECULE_AND_STRENGTH,
                    "codes": sorted(wider),
                    "on": f"{key} at {strengths}, the book saying less"}
        if len(wider) > 1:
            return _one_of(wider, f"{key} at {strengths}, the book saying less",
                           shapes, packs, our_pack, pick=pick)
    if len(loose) == 1:
        return {"confidence": NAME_ONLY, "codes": sorted(loose), "on": key}
    if len(loose) > 1:
        # NOT SETTLED, DELIBERATELY. `settle` is offered the two tiers where
        # the dose figures had to agree to get here, and never this one, where
        # neither side named a dose at all. Measured on the live catalogue the
        # first time it was offered this tier, in a sample of sixteen:
        #
        #     KETOCONAZOLE 200MG 1000S     -> 020402 KETOCONAZOLE SYRUP
        #     SYNALAR N CREAM 15G          -> 013048 SYNALAR C CREAM
        #     CIPROFLOXACIN 250MG 100S     -> 020790 CIPROFLOXACIN TABLETS
        #     CIPROFLOXACIN 500MG 100S     -> 020790 CIPROFLOXACIN TABLETS
        #
        # a tablet given a syrup's code, one product given another's, and one
        # code standing for two strengths. The candidates ARE all the same
        # shape as each other, which is what `settle` asks - but the shape
        # they share says nothing about the dose, so agreeing with each other
        # is not agreeing with the medicine in hand. This is the tier
        # `NAME_ONLY` exists to hold back; see its note.
        #
        # THE PACK RULE IS STILL ALLOWED, and has to be: this is where every
        # item with no dose on either side lands - dressings, swabs, cotton
        # wool - and the pack is the only thing that tells those apart at
        # all. `GAUZE SWABS 100MM X100MM 100S` against 605350 (75mm) and
        # 608390 (100mm) is not a dose question and never reaches a tier
        # that asks about one. `duplicates=False` withholds the other rule.
        return _one_of(loose, key, shapes, packs, our_pack,
                       duplicates=False, pick=pick)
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
    forms = forms_by_code(db, country, listed_by)
    shapes, packs = shapes_by_code(db, country, listed_by)
    out = []
    for product in products:
        had = (product.nappi_code or "").strip()
        # THE WHOLE RECORD, NOT THE NAME FIELD. See `label_of`: a catalogue
        # line reading "CARVEDILOL" with 12.5mg in its strength column is not
        # a medicine whose strength is unknown.
        label = label_of(product.name or "",
                         getattr(product, "strength", "") or "")
        guess = for_one(label, by_both, by_name, had, index, forms,
                        form_from(getattr(product, "dosage_form", "") or "",
                                  product.name or ""),
                        shapes, packs,
                        our_pack(product.name or "",
                                 getattr(product, "units_per_pack", None)))
        out.append({
            "product_id": product.id,
            "name": product.name,
            # What was actually matched on, where it is not the name alone.
            # A reviewer reading "CARVEDILOL -> 007284" needs to see that the
            # 12.5mg came from the record rather than from nowhere.
            "matched_label": label if label != (product.name or "") else "",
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
