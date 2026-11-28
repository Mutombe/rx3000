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
from app.models import DrugCode                                 # noqa: E402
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
]

complaints: list[str] = []


def fault(said: str) -> None:
    complaints.append(said)


def offered(name: str, had: str = ""):
    """What the book offers for this label, as the dispensary would see it."""
    db = SessionLocal()
    try:
        with unscoped():
            by_both, by_name = cp._book(db, "ZW", FUNDER)
            index = cp.subsets(db, "ZW", FUNDER)
            forms = cp.forms_by_code(db, "ZW", FUNDER)
        return cp.for_one(name, by_both, by_name, had, index, forms)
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

    return complaints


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
