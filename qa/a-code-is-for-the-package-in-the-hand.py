# -*- coding: utf-8 -*-
"""A code proposed for a medicine is a code for THAT PACKAGE, and that name.

    python -E qa/a-code-is-for-the-package-in-the-hand.py
    python -E qa/a-code-is-for-the-package-in-the-hand.py --plant

WHAT WAS WRONG

`code_proposals` ranks what the national book offers for a shelf label, and
`scheme_codes_remote.py` writes the tiers that are sure enough to write
without a person. Both compare two `match_key`s, and `match_key` deliberately
throws away every word that names a dose form - "inj", "tablets", "supp" -
because a published description and a shelf label disagree about all of them
and agree about the molecule.

That is right for telling two spellings of one medicine apart and it was the
last word on the subject, which left the matcher unable to tell a vial from a
box. Measured against the live catalogue on 28 November 2026, in a sample of
twenty-two proposals from one tier:

    NEXIUM(ESOMEPRAZOLE) 40MG INJ 10S    ->  011358, published as TABLETS
    ESOMEPRAZOLE 40MG INJECTION PCD      ->  011362, published as TABLETS

and on the whole shelf, in the tier that was about to be written to 76
schemes:

    PARACETAMOL (ANTALGIC) 500MG 100S    ->  002552, "PARACETAMOL 500MG
                                              SUPPOSITORIES"

A hundred tablets taking the code for suppositories. The molecule agrees, the
dose agrees, the funder publishes exactly one code for it, and the claim asks
them to pay for the wrong article - which they do, and the pharmacy finds out
in a remittance weeks later. `scheme_codes.nappi_shaped` states the principle:
A WRONG CODE IS WORSE THAN A MISSING ONE, AND IT DOES NOT LOOK WORSE.

THE SECOND FAULT, WHICH IS NOT ABOUT FORM AT ALL

The subset tier lets the book say LESS than our label, because ours carries
the brand, the maker and the pack - "AMLODIPINE 10MG 100S (AMLOVAR)" against
"AMLODIPINE 10MG". That is what makes it work, and it is also this:

    HALF DARROWS H/C 5% DEXTROSE 1000ML  ->  "DEXTROSE 5% 1000ML"

The book's words are a subset of ours and every dose figure agrees. The extra
words are not a brand or a pack; they are the name of a different fluid. Half
strength Darrow's in 5% dextrose is not 5% dextrose.

AND THE THIRD, WHICH DECIDES WHOSE BOOK IS READ AT ALL

`whose_list` asked whether a funder's name appeared ANYWHERE in a scheme's
name. On the live estate's 98 active schemes that produced this:

    NORTHERN, NORTHERN ALLIANCE (ZWG)    read Alliance's list
    NORTHERN USD MANUAL                  read no list at all
    NORTHERN USD BIOMETRIC               read no list at all

Three schemes of one funder, one of them coded, because the word "alliance"
happens to sit in the middle of one name and not the other two. Northern IS
Alliance and claims on Alliance's codes - confirmed from the counter on 28
November 2026 - which is a fact about the funder that no rule about letters
would have produced. It is written down in `scheme_codes.WHOSE` now, the
marker has to be the head of the name, and all three read the same list.

WHAT THIS HOLDS

  A VIAL DOES NOT TAKE A TABLET'S CODE, at any tier, `confirmed` included -
  two routes agreeing on a tablet does not make the vial in the dispenser's
  hand a tablet.
  A SILENT LABEL AGAINST A SUPPOSITORY IS REFUSED. A shelf label is silent
  about a form far more often than the book is, so the silent side is exactly
  where this goes wrong, and nobody writes a suppository, a pessary or a patch
  without saying so. See `drug_code_book.UNMISTAKABLE`.
  AND IT DOES NOT OVER-REFUSE. A label that names no form still matches a
  liquid or an injection, because "CEFACLOR 250MG/5ML" and "NEOSTIGMINE
  2.5MG/ML" say it in their dose figures and a rule that refused them would
  refuse correct matches by the hundred - which is how a warning stops being
  read.
  THE BOOK'S ROW IS ABOUT THE THING OUR LABEL LEADS WITH, so a brand or a
  maker after the molecule still matches and a different medicine in front of
  it does not.
  A SCHEME READS ITS OWN ADMINISTRATOR'S LIST, matched on the front of its
  name and never on a word buried in it.

WHAT IT RUNS AGAINST

Its own empty database, built here and thrown away, holding a book written
here out of the real rows these faults were found on.
"""
from __future__ import annotations

import os
import pathlib
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

_SCRATCH = Path(os.environ.get("RX_GUARD_DB") or
                (Path(__file__).resolve().parent / "__pycache__"
                 / "package-guard.db"))
_SCRATCH.parent.mkdir(exist_ok=True)
_SCRATCH.unlink(missing_ok=True)
os.environ["DATABASE_URL"] = f"sqlite:///{_SCRATCH.as_posix()}"

from app.database import Base, engine, SessionLocal             # noqa: E402
from app.importers.drug_code_book import match_key, strengths_in  # noqa: E402
from app.models import DrugCode, SchemeProductCode             # noqa: E402
from app.importers.drug_code_book import form_from, form_of
from app.services import code_proposals as cp                   # noqa: E402
from app.services import scheme_codes                           # noqa: E402
from app.tenancy import unscoped                                # noqa: E402

# DELIBERATELY NOT `scheme_codes_remote`, WHICH IS WHERE `whose_list` USED TO
# LIVE. That file points `DATABASE_URL` at SEED_TARGET_URL as its first act,
# at import, before anything can stop it - so a guard importing it to read one
# pure function would have run every check in this file against the LIVE
# estate and created its tables there. The mapping moved into the service
# layer for that reason as much as for tidiness, and the remote tool now
# imports it from here, so there is one mapping and one review of it.

FUNDER = "FIRST MUTUAL"

#: The book, out of the rows the faults were actually found on. Each entry is
#: (code, description) and every one of them is a real published row.
BOOK = [
    # Esomeprazole 40mg: the funder publishes a tablet AND an injection, and
    # they are different codes. This is the pair the form rule exists for.
    ("011358", "ESOZ 40MG (ESOMEPRAZOLE) TABLETS 10S"),
    ("011361", "NEXIUM 40MG INJ"),
    # Paracetamol 500mg: the funder publishes the suppository and nothing
    # else, so a box of tablets has no code here and must not borrow this one.
    ("002552", "PARACETAMOL 500MG SUPPOSITORIES"),
    # Forms a label is allowed to be silent about.
    ("020514", "CEFACLOR SUSPENSION 125MG -75ML"),
    ("005410", "NEOSTIGMINE 2.5MG METHYLSULPHATE INJECTION"),
    # The subset tier: the book says less than our label, correctly.
    ("007127", "AMLODIPINE 10MG"),
    ("001064", "IMIPRAMINE 50MG TABLETS"),
    # And the fluid whose name is a subset of a different fluid's label.
    ("035027", "DEXTROSE 5% 1000ML"),
    # THE SAME MEDICINE UNDER THREE CODES, which is what the funders' files
    # actually look like: Cimas publish three codes reading "METFORMIN 500MG
    # (METFORMIN)" and five reading "IBUPROFEN COATED TABLETS 400MG".
    ("021272", "METFORMIN 500MG TABLETS"),
    ("021318", "METFORMIN 500MG TABLETS"),
    ("021327", "METFORMIN 500MG TABLETS"),
    # ...and a fourth that is NOT the same medicine, because it is modified
    # release. A plain tablet must refuse it and still settle on the three.
    ("021262", "METFORMIN 500MG SR TABLETS"),
    # Two pack sizes of one dressing, told apart by nothing but the size -
    # which `match_key` deletes. The live pair was gauze swabs.
    ("605350", "GAUZE SWABS 75MM X 75MM"),
    ("608390", "GAUZE SWABS 100MM X 100MM"),
    # A molecule the book names with no dose at all, twice. Ours says 200mg
    # and 400mg; neither may be settled, because the shape these two share
    # says nothing about the dose. This is the name tier.
    ("020790", "CIPROFLOXACIN TABLETS"),
    ("020791", "CIPROFLOXACIN TABLETS"),
    # A cream and a syrup of one molecule, for the ORAL column check.
    ("013242", "ACYCLOVIR TOPICAL CREAM"),
    ("015056", "ACYCLOVIR EYE OINTMENT"),
    # ...and the tablet, so that a label reading TOPICAL has something wrong
    # to be given. It was given exactly this: 020735, the tablets.
    ("020735", "ACYCLOVIR 200MG TABLETS"),
    # A dose that CONTRADICTS ours, against one that says nothing. Both are
    # dextrose; 10% is not 5%, and silence at least does not disagree.
    ("035024", "DEXTROSE INJ 10% IN WATER"),
    ("035030", "DEXTROSE"),
]

complaints: list[str] = []


def fault(said: str) -> None:
    complaints.append(said)


def offered(name: str, had: str = "", form_column: str = "",
            per_pack=None, pick: bool = False):
    """What the book offers for this label, as the dispensary would see it.

    `form_column` and `per_pack` are the record's own `dosage_form` and
    `units_per_pack`, passed the way `for_products` passes them, because a
    shelf label is not the whole record - see `label_of` and `form_from`.
    """
    db = SessionLocal()
    try:
        with unscoped():
            by_both, by_name = cp._book(db, "ZW", FUNDER)
            index = cp.subsets(db, "ZW", FUNDER)
            forms = cp.forms_by_code(db, "ZW", FUNDER)
            shapes, packs = cp.shapes_by_code(db, "ZW", FUNDER)
        return cp.for_one(name, by_both, by_name, had, index, forms,
                          form_from(form_column, name), shapes, packs,
                          cp.our_pack(name, per_pack), pick)
    finally:
        db.close()


def run() -> list[str]:
    Base.metadata.create_all(engine)
    db = SessionLocal()
    try:
        with unscoped():
            for code, description in BOOK:
                db.add(DrugCode(
                    country="ZW", code=code, description=description,
                    match_key=match_key(description),
                    strengths=strengths_in(description),
                    listed_by=FUNDER, source="guard", active=True))
            db.commit()
    finally:
        db.close()

    # 1. A VIAL DOES NOT TAKE A TABLET'S CODE.
    vial = offered("NEXIUM(ESOMEPRAZOLE) 40MG INJ 10S")
    if "011358" in vial["codes"]:
        fault("an injection was offered 011358, which this funder publishes "
              "as ESOZ 40MG TABLETS. The claim would ask them to pay for a "
              "box of tablets against a vial.")
    if vial["codes"] != ["011361"]:
        fault(f"an injection was not offered the injection's own code: "
              f"{vial['codes']} at {vial['confidence']}. 011361 is 'NEXIUM "
              f"40MG INJ' in this funder's own list, so refusing the tablet "
              f"must not refuse this too.")

    # 2. CONFIRMED IS NOT EXEMPT. The medicine HOLDS the tablet code, so the
    #    two routes agree - and it is still the wrong package.
    held = offered("NEXIUM(ESOMEPRAZOLE) 40MG INJ 10S", "11358")
    if "011358" in held["codes"]:
        fault("a vial carrying the tablet code 011358 was CONFIRMED on it. "
              "Two routes agreeing that a tablet is a tablet says nothing "
              "about the vial in the dispenser's hand.")

    # 3. A SILENT LABEL AGAINST A SUPPOSITORY IS REFUSED.
    tabs = offered("PARACETAMOL (ANTALGIC) 500MG 100S")
    if "002552" in tabs["codes"]:
        fault("a hundred paracetamol tablets were offered 002552, which this "
              "funder publishes as PARACETAMOL 500MG SUPPOSITORIES. Our "
              "label names no form, which is normal, and is not permission.")

    # 4. AND THE SUPPOSITORY ITSELF STILL MATCHES.
    supp = offered("PARACETAMOL SUPPS 500MG 10S")
    if supp["codes"] != ["002552"]:
        fault(f"a paracetamol suppository was not offered the suppository "
              f"code: {supp['codes']} at {supp['confidence']}. Refusing the "
              f"tablets must not cost the thing the code is actually for.")

    # 5. IT DOES NOT OVER-REFUSE A FORM A LABEL MAY LEAVE OUT.
    for label, want, why in (
            ("CEFACLOR SUSP 125MG/75ML", "020514",
             "a suspension, which this funder spells out and we often do not"),
            ("NEOSTIGMINE 2.5MG/ML METHYLSULPHATE", "005410",
             "an ampoule, said by the dose figures and not by a form word")):
        got = offered(label)
        if want not in got["codes"]:
            fault(f"{label!r} lost its code {want} - {why}. The one-sided "
                  f"rule is for suppositories, patches and inhalers only; "
                  f"applied to a liquid it refuses correct matches by the "
                  f"hundred. Got {got['codes']} at {got['confidence']}.")

    # 6. THE BOOK'S ROW IS ABOUT THE THING OUR LABEL LEADS WITH.
    fluid = offered("HALF DARROWS H/C 5% DEXTROSE 1000ML")
    if "035027" in fluid["codes"]:
        fault("half strength Darrow's in 5% dextrose was offered the code "
              "for 'DEXTROSE 5% 1000ML'. The book's words are a subset of "
              "ours and the extra words are a different fluid, not a brand.")

    # 7. AND A BRAND OR A MAKER AFTER THE MOLECULE STILL MATCHES.
    for label, want in (("AMLODIPINE 10MG 100S (AMLOVAR)", "007127"),
                        ("APO-IMIPRAMINE 50MG 1000S", "001064")):
        got = offered(label)
        if want not in got["codes"]:
            fault(f"{label!r} lost its code {want}. The opening-words rule "
                  f"has to reach past a maker's prefix and a brand, or it "
                  f"refuses the labels the subset tier was written for. Got "
                  f"{got['codes']} at {got['confidence']}.")

    # 8. A SCHEME READS ITS OWN ADMINISTRATOR'S LIST.
    for name, want in (
            # ONE FUNDER, THREE SCHEME ROWS, ONE LIST. The substring rule gave
            # the first of these Alliance and the other two nothing.
            ("NORTHERN, NORTHERN ALLIANCE (ZWG)", "ALLIANCE"),
            ("NORTHERN USD BIOMETRIC", "ALLIANCE"),
            ("NORTHERN USD MANUAL", "ALLIANCE"),
            ("ALLIANCE HEALTH", "ALLIANCE"),
            ("ALLIANCE SUPER SELECT BIOMETRIC RTGS", "ALLIANCE"),
            ("AHSS ZIMBABWE", "ALLIANCE"),
            ("CIMAS HEALTHGUARD BIOMETRIC", "CIMAS"),
            ("FMH ZOU STAFF (ZWG)", "FIRST MUTUAL"),
            ("FIDELITY LIFE MEDICAL AID", "FLIMAS"),
            ("PSMAS ZWG", ""),
            ("QUEST VITALITY (USD)", ""),
            # A CONSTRUCTED NAME, and said so: no live scheme is spelled this
            # way today. It is here because with Northern written down as
            # Alliance the estate no longer contains a name the substring rule
            # gets wrong, and the rule is worth keeping anyway - whose list a
            # scheme reads has to be a fact somebody wrote in `WHOSE`, not a
            # word that happens to sit in the middle of its name. A scheme
            # that mentions another funder inherits nothing.
            ("ZIMBABWE ASSURED HEALTH (ADMINISTERED BY CIMAS)", "")):
        got = scheme_codes.whose_list(name)
        if got != want:
            fault(f"{name!r} reads {got or 'no'} list, wanted "
                  f"{want or 'none'}. A scheme handed the wrong "
                  f"administrator's book is handed wrong codes for every "
                  f"medicine it claims.")

    # THE SETTLING RULES. Written as named functions rather than
    # inline, because each one is a rule somebody will want to read on
    # its own - and called from HERE, because this suite's runner calls
    # `run()` and nothing else: a check defined beside them and never
    # called passes forever. Two of the plants went uncaught exactly
    # that way before these lines existed.
    a_duplicate_set_settles_on_one_code()
    a_modified_release_code_is_not_a_plain_tablet()
    a_pack_size_decides_between_two_dressings()
    a_name_match_with_no_dose_is_never_settled()
    an_oral_record_refuses_a_cream()
    a_chosen_code_is_never_a_settled_one()
    a_label_reading_topical_is_not_silent()
    silence_beats_contradiction_in_a_choice()
    a_source_string_fits_the_column_it_goes_in()

    return complaints


def a_duplicate_set_settles_on_one_code() -> None:
    """Three codes, one medicine, one answer - and the same answer every run.

    THE FUNDERS PUBLISH DUPLICATES and this is the larger half of what was
    left for a person: 596 of Care Xpress's 3,244 ambiguous pairs are sets
    whose every candidate reduces to the same words, the same dose and the
    same form. There is no wrong answer in one about WHAT is being claimed
    for, so leaving it to a dispenser is asking a question that has no
    content - and the dispenser pays for the delay.
    """
    said = offered("METFORMIN 500MG TABS 60S")
    if said["confidence"] != cp.SAME_MEDICINE:
        fault(f"three codes for one metformin came back {said['confidence']!r} "
              f"rather than settled: {said['codes']}")
        return
    if said["codes"] != ["021272"]:
        fault(f"the duplicate set settled on {said['codes']} rather than the "
              f"lowest code; it has to be the SAME one on every run, or a "
              f"sweep reshuffles the pharmacy's codes each time it is run")
    if "021262" in (said.get("instead_of") or []) + said["codes"]:
        fault("the SR code was among the candidates a plain tablet settled "
              "between; modified release is a different article and a "
              "different price")


def a_modified_release_code_is_not_a_plain_tablet() -> None:
    """The dimension check, on its own.

    Overlap is the wrong test: a CR tablet and a plain tablet are both "oral
    solid", they intersect, and the conflict is never seen. Cimas publish
    four codes for carbamazepine 200mg and one of them is CR.
    """
    said = offered("METFORMIN 500MG SR TABS 60S")
    if said["codes"] != ["021262"]:
        fault(f"an SR tablet was offered {said['codes']} rather than the SR "
              f"code 021262")
    plain = offered("METFORMIN 500MG TABS 60S")
    if "021262" in plain["codes"]:
        fault("a plain metformin tablet was given the SR code")


def a_pack_size_decides_between_two_dressings() -> None:
    """The only thing telling two codes apart is the thing `match_key` drops.

    Both descriptions reduce to the two words "gauze swabs". The size is not
    a strength to `strengths_in` either, whose units are mg, mcg, g, ml, iu
    and %, so without `packs_in` these two are indistinguishable and one of
    them is the right code.
    """
    said = offered("GAUZE SWABS 100MM X100MM 100S")
    if said["codes"] != ["608390"]:
        fault(f"the 100mm swabs were offered {said['codes']} rather than "
              f"608390, the 100mm code")
    other = offered("GAUZE SWABS 75MM X 75MM 100S")
    if other["codes"] != ["605350"]:
        fault(f"the 75mm swabs were offered {other['codes']} rather than "
              f"605350")


def a_name_match_with_no_dose_is_never_settled() -> None:
    """THE CHECK THAT COST THE MOST TO LEARN.

    `settle` was first offered the name tier as well, and in a sample of
    sixteen live picks it produced a tablet with a syrup's code, one product
    with another's, and one code standing for two strengths:

        KETOCONAZOLE 200MG 1000S     -> 020402 KETOCONAZOLE SYRUP
        SYNALAR N CREAM 15G          -> 013048 SYNALAR C CREAM
        CIPROFLOXACIN 250MG 100S     -> 020790 CIPROFLOXACIN TABLETS
        CIPROFLOXACIN 500MG 100S     -> 020790 CIPROFLOXACIN TABLETS

    The candidates ARE all the same shape as each other, which is exactly
    what `settle` asks - but the shape they share carries no dose, so
    agreeing with each other is not agreeing with the medicine in the hand.
    Two strengths cannot share one answer.
    """
    at_250 = offered("CIPROFLOXACIN 250MG 100S")
    at_500 = offered("CIPROFLOXACIN 500MG 100S")
    for dose, said in (("250mg", at_250), ("500mg", at_500)):
        if said["confidence"] != cp.SEVERAL:
            fault(f"ciprofloxacin {dose} came back {said['confidence']!r} on "
                  f"a name match with no dose on either side; that is the "
                  f"tier NAME_ONLY exists to hold back")
    if (at_250["confidence"] == at_500["confidence"] == cp.SAME_MEDICINE
            and at_250["codes"] == at_500["codes"]):
        fault("250mg and 500mg ciprofloxacin were given the same code")


def an_oral_record_refuses_a_cream() -> None:
    """ORAL is not silence.

    It is the commonest `dosage_form` at Care Xpress - 3,763 catalogue lines
    - and `form_of` does not know the word, so the record read as having said
    nothing and "ACYCLOVIR 200MG 25S" was offered three TOPICAL CREAM codes
    and an EYE OINTMENT. ORAL does not say which oral form it is; it says
    the thing is swallowed, which is enough to refuse all four.
    """
    said = offered("ACYCLOVIR 200MG 25S", form_column="ORAL")
    for wrong, what in (("013242", "a topical cream"),
                        ("015056", "an eye ointment")):
        if wrong in said["codes"] + (said.get("instead_of") or []):
            fault(f"a record whose dosage_form is ORAL was offered {wrong}, "
                  f"which the book publishes as {what}")
    if said["codes"] != ["020735"]:
        fault(f"a record whose dosage_form is ORAL was offered "
              f"{said['codes']} rather than the tablets' code 020735; ORAL "
              f"does not say WHICH oral form, but it rules out every form "
              f"that is not swallowed")
    # AND THE CASE THE FAULT WAS FOUND IN: a record with no dose at all,
    # where every acyclovir code is a candidate and the column is the only
    # thing that can refuse the creams. With a dose on the label the tablet
    # matches at the equality tier and the creams never get that far, so the
    # check above cannot see whether ORAL was read or ignored.
    nodose = offered("ACYCLOVIR 25S", form_column="ORAL")
    if nodose["codes"] != ["020735"]:
        fault(f"a record with no dose and ORAL in its column was offered "
              f"{nodose['codes']} rather than only the tablets' 020735; the "
              f"creams and the eye ointment are not swallowed")

    silent = offered("ACYCLOVIR TOPICAL CREAM 5G", form_column="TOPICAL")
    if "013242" not in silent["codes"] + (silent.get("instead_of") or []):
        fault(f"a cream was not offered the cream's code: {silent}")


def a_chosen_code_is_never_a_settled_one() -> None:
    """Every pair gets an answer under --pick, and says that it was chosen.

    Asked for from the counter: "just give products their respective codes
    for the 2045 man, the pharmacist will correct it if they think its
    worng". The reason it was held back still holds - a missing code asks the
    counter a question, a wrong one has the claim refused while LOOKING
    answered - so the whole safety of it is the label. A chosen row carries
    its own `confidence`, its own `source` in the database, and the codes it
    was chosen from.

    OFF BY DEFAULT, because a default that quietly invents an answer is the
    same fault with nobody's name on it.
    """
    left = offered("CIPROFLOXACIN 250MG 100S")
    if left["confidence"] != cp.SEVERAL:
        fault(f"without --pick, an unsettleable set came back "
              f"{left['confidence']!r} rather than left alone")

    took = offered("CIPROFLOXACIN 250MG 100S", pick=True)
    if took["confidence"] != cp.CHOSEN:
        fault(f"with --pick, an unsettleable set came back "
              f"{took['confidence']!r} rather than {cp.CHOSEN!r}")
        return
    if len(took["codes"]) != 1:
        fault(f"a chosen answer carried {len(took['codes'])} codes; the point "
              f"of it is that there is exactly one")
    if not took.get("instead_of"):
        fault("a chosen code did not record what it was chosen from, so "
              "nobody can see it was a choice")
    if took["codes"] == offered("CIPROFLOXACIN 250MG 100S",
                                pick=True)["codes"] is None:
        fault("two identical runs chose differently")

    # OFF BY DEFAULT IN THE SWEEP TOO, read out of the source rather than
    # imported: `scheme_codes_remote` points DATABASE_URL at the live estate
    # the moment it is imported, so this guard must never import it - and a
    # rule nobody can check is a rule that drifts. There is no plant for this
    # one for the same reason; the line is the check.
    sweep = (ROOT / "backend/scheme_codes_remote.py").read_text(
        encoding="utf-8")
    if 'pick = "--pick" in sys.argv' not in sweep:
        fault("the sweep no longer takes --pick from the command line, so "
              "every ambiguous pair may be being answered on every run with "
              "nobody having asked for it")

    # And the ranking is used, not ignored: the candidate that shares more of
    # the label's own wording wins over the lower code.
    picked = cp.choose(
        "AZITHRAL (AZITHROMYCIN) 500MG 3S", {"020807", "020808"},
        {"020807": {("azithromycin", "500mg", frozenset(), frozenset())},
         "020808": {("azithral azithromycin", "500mg", frozenset(),
                     frozenset())}})
    if picked != "020808":
        fault(f"the choice ignored the brand the label and the description "
              f"share: took {picked} rather than 020808")


def a_label_reading_topical_is_not_silent() -> None:
    """TOPICAL is a form word that names a form, and said neither.

    It is in `FORM_WORDS`, so `match_key` strips it and it never reaches the
    key - and it was in no `FORM_CLASSES` group, so `form_of` did not see it
    either. The label therefore said nothing about its form and
    "ACYCLOVIR TOPICAL 20G" was given 020735, "ACYCLOVIR 200MG TABLETS".
    """
    if "topical" not in form_of("ACYCLOVIR TOPICAL 20G"):
        fault("a label reading TOPICAL still says nothing about its form")
    said = offered("ACYCLOVIR TOPICAL 20G", pick=True)
    if "020735" in said["codes"]:
        fault("a topical preparation was given the tablets' code 020735")


def silence_beats_contradiction_in_a_choice() -> None:
    """Of two candidates, the one that does not disagree about the dose.

    A description naming no strength does not contradict ours; one naming a
    different strength does, and picking it sends the claim for another
    medicine. "DEXTROSE 5% 1000ML" took 035024, published as 10%.
    """
    took = cp.choose(
        "DEXTROSE 5% 1000ML", {"035024", "035030"},
        {"035024": {("dextrose water", "10%", frozenset({"inject"}),
                     frozenset())},
         "035030": {("dextrose", "", frozenset(), frozenset())}})
    if took != "035030":
        fault(f"a choice took {took}, whose dose contradicts the label, over "
              f"035030, which says nothing about the dose")


def a_source_string_fits_the_column_it_goes_in() -> None:
    """Every `source` the sweep can stamp, measured against the column.

    `SchemeProductCode.source` is String(40). "FIRST MUTUAL published list,
    chosen among several" is 48, and Postgres does not truncate - it refuses:

        psycopg.errors.StringDataRightTruncation: value too long for type
        character varying(40)

    Four minutes into a run, on the first chosen batch, with thousands of
    good rows already committed. SQLite silently accepts an over-long string,
    so no local run and no test on the local snapshot could ever have caught
    this; only the column's own declared length can.
    """
    room = SchemeProductCode.source.type.length
    for funder in scheme_codes.FUNDERS:
        for marker in (scheme_codes.SAID, scheme_codes.GUESSED):
            stamp = f"{funder} {marker}"
            if len(stamp) > room:
                fault(f"the source {stamp!r} is {len(stamp)} characters and "
                      f"the column holds {room}; Postgres refuses the whole "
                      f"insert rather than truncating")


def plant() -> int:
    """Three plants, each the state one of the three rules was found in."""
    plants = (
        ("the form rule stops refusing anything",
         ROOT / "backend/app/importers/drug_code_book.py",
         # ONE LINE, NOT A BLOCK. These files are stored with CRLF and the
         # source is read with `newline=""` so the plant can be restored byte
         # for byte - which means a multi-line anchor written here with "\\n"
         # matches nothing and the plant silently cannot be set.
         "    if not theirs:",
         "    if True:   # planted: nothing is ever a form conflict"),
        ("the subset tier stops asking what the label leads with",
         ROOT / "backend/app/services/code_proposals.py",
         "            if words <= mine and theirs == strengths and (words & head):",
         "            if words <= mine and theirs == strengths:"),
        # Northern is deliberately NOT the plant any more: it reads
        # Alliance's list either way now, so planting the substring rule has
        # to be caught on a scheme the rule would get wrong, which is what
        # the check below is for. Planting the FACT instead - Northern's line
        # removed from `WHOSE` - is the regression that would actually happen,
        # because that line is the only thing that knows it.
        # A chosen code that passes for a settled one is the whole of
        # what can go wrong here: it is written with the same `source`, the
        # till cannot tell the counter it was a guess, and a later run will
        # not revise it.
        ("a source marker outgrows its column",
         ROOT / "backend/app/services/scheme_codes.py",
         'GUESSED = "published list, chosen"',
         'GUESSED = "published list, chosen among several"'),
        ("TOPICAL stops naming a form",
         ROOT / "backend/app/importers/drug_code_book.py",
         '                "paste", "liniment", "topical"),',
         '                "paste", "liniment"),'),
        ("a contradicting dose stops being ranked last",
         ROOT / "backend/app/services/code_proposals.py",
         "                1 if not their_dose or not dose else 0)",
         "                1)"),
        ("a chosen code stops saying it was chosen",
         ROOT / "backend/app/services/code_proposals.py",
         '        return {"confidence": CHOSEN,',
         '        return {"confidence": NAME_AND_STRENGTH,'),
        ("a duplicate set is picked between arbitrarily",
         ROOT / "backend/app/services/code_proposals.py",
         '            return min(codes), SAME_MEDICINE, "the book publishes it twice"',
         '            return max(codes), SAME_MEDICINE, "planted: not the lowest"'),
        ("modified release stops being a dimension",
         ROOT / "backend/app/importers/drug_code_book.py",
         "    if (RELEASE in ours) != (RELEASE in theirs):",
         "    if False:   # planted: SR and plain are the same article"),
        # The DUPLICATE rule let into the name tier, which is the state
        # the live sample was taken in: a tablet with a syrup's code,
        # one product with another's, and one code for two strengths.
        # The pack rule is deliberately still allowed there, so the
        # plant is the flag and not the call.
        ("the name tier is settled by duplicates too",
         ROOT / "backend/app/services/code_proposals.py",
         "                       duplicates=False, pick=pick)",
         "                       duplicates=True, pick=pick)"),
        ("ORAL goes back to meaning nothing",
         ROOT / "backend/app/importers/drug_code_book.py",
         '    "oral": SWALLOWED,',
         '    "oral": frozenset(),   # planted'),
        ("Northern stops being Alliance",
         ROOT / "backend/app/services/scheme_codes.py",
         '    ("NORTHERN", "ALLIANCE"),',
         '    # ("NORTHERN", "ALLIANCE"),   planted'),
    )

    bad = 0
    for said, src, good, broken in plants:
        was = src.read_text(encoding="utf-8", newline="")
        if was.count(good) != 1:
            print(f"PLANT CANNOT BE SET ({said}) - the line it edits has "
                  f"moved:\n  {good.strip()}")
            bad += 1
            continue
        mine = pathlib.Path(tempfile.gettempdir()) / "rx-package-plant.db"
        mine.unlink(missing_ok=True)
        try:
            src.write_text(was.replace(good, broken, 1),
                           encoding="utf-8", newline="")
            # A fresh process, with no bytecode written: this one has already
            # imported the module, and rewriting a file it holds proves
            # nothing - while a cached .pyc of the PLANTED module outlives the
            # restore and fails the next honest run on correct source.
            done = subprocess.run(
                [sys.executable, "-E", "-B", str(pathlib.Path(__file__))],
                capture_output=True, text=True, cwd=str(ROOT),
                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1",
                     "RX_GUARD_DB": str(mine),
                     "DATABASE_URL": f"sqlite:///{mine.as_posix()}"})
            if "FAIL" not in done.stdout:
                print(f"PLANT NOT CAUGHT ({said}):")
                print((done.stdout or done.stderr)[-800:])
                bad += 1
                continue
            print(f"plant caught - {said}:")
            for line in done.stdout.splitlines():
                if line.startswith("  ") and line.strip():
                    print("   " + line.strip()[:150])
                    break
        finally:
            src.write_text(was, encoding="utf-8", newline="")
            mine.unlink(missing_ok=True)
    return bad


if __name__ == "__main__":
    if "--plant" in sys.argv:
        raise SystemExit(plant())
    wrong = run()
    # Windows will not unlink a file sqlite still holds, and the pool keeps a
    # connection open after the last session is closed.
    engine.dispose()
    _SCRATCH.unlink(missing_ok=True)
    if wrong:
        print(f"\nFAIL  {len(wrong)} thing(s) wrong with which code this "
              f"product proposes for a package\n")
        for c in wrong:
            print("  " + c)
        print()
        raise SystemExit(1)
    print("\nok  a proposed code is for the package in the hand, from the "
          "list that scheme actually claims against\n")
