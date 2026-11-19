# -*- coding: utf-8 -*-
"""The code book is loaded whole, and no code is ever written by guesswork.

WHAT WAS WRONG

A claim line is adjudicated on the drug code and the pharmacy had no book to
read one out of. Measured on this installation: of the 1,480 medicines Care
Xpress has actually dispensed, 793 carried no code at all and 606 carried a
code that cannot be one - a four or five digit number out of the pharmacy's own
catalogue, sitting in the field the funder adjudicates on. Eighty-one could be
a real code. 94% of what goes over the counter was unidentifiable to a funder,
and Alliance Health rejected a live claim for exactly that on 18 October 2026:
"A21 Drug/Tariff code/ICD not found".

THE TEMPTING WRONG FIX, WHICH THIS GUARD EXISTS TO REFUSE

Their files write the same code padded and unpadded - Alliance 000127, BonVie
127 - because Excel reads a code as a number and eats the leading zeros. From
which it is one short step to padding the pharmacy's own four-digit codes and
calling the problem solved. That was measured: it put 2,227 of them in the
book and only 410 named the same medicine. "DOVE COTTON BUDS PKT 100S" came
out as "essentiale capsules". Those four-digit numbers are catalogue numbers.

Matching on the name alone is no safer. It put "1ML SYRINGE PROCEDURE" against
both a 10ml syringe and a box of 21G needles, and proposed a different code for
medicines that already carried a valid one.

`scheme_codes.nappi_shaped` already states the principle this rests on: A WRONG
CODE IS WORSE THAN A MISSING ONE, AND IT DOES NOT LOOK WORSE. A blank is marked
on the screen and fixed at the counter. A plausible wrong code reads as
answered and comes back weeks later in a remittance.

WHAT THIS HOLDS

  EVERY CODE IS SIX DIGITS, ZERO-PADDED, so none of them is refused by the
  shape check the claim path already applies.
  THE BOOK IS GLOBAL and loading it writes against no pharmacy's products.
  A RE-RUN CHANGES NOTHING, which is what makes next year's edition a command.
  EVERY LAYOUT THEIR FILES ARRIVE IN IS READ - including the one whose header
  is on the second row under a title containing the word "codes", which read
  as a header loads the names as codes and 39 rows of 1,046.
  ONE CELL HOLDING THREE CODES BECOMES THREE CODES.
  NOTHING IS PROPOSED FROM PADDING ALONE.
  NOTHING IS PROPOSED FROM THE NAME WHERE THE BOOK OFFERS SEVERAL.
  THE PROPOSAL SERVICE WRITES NOTHING AT ALL.
  THE DISPENSARY'S CORRECTION FIELD IS STILL THERE, because it is what a
  pharmacist uses when the book is wrong or silent, and the whole of this is
  worth less than that one field.

WHAT IT RUNS AGAINST

Its own empty database, built here and thrown away, and a workbook written
here in each of the layouts their real files use.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

_SCRATCH = Path(__file__).resolve().parent / "__pycache__" / "drugcode-guard.db"
_SCRATCH.parent.mkdir(exist_ok=True)
_SCRATCH.unlink(missing_ok=True)
os.environ["DATABASE_URL"] = f"sqlite:///{_SCRATCH.as_posix()}"

from openpyxl import Workbook                                  # noqa: E402

from app import branch_scope, tenancy                          # noqa: E402
from app.database import Base, engine, job_session             # noqa: E402
from app.importers import drug_code_book                       # noqa: E402
from app.models import DrugCode, Pharmacy, Product             # noqa: E402
from app.services import code_proposals, scheme_codes          # noqa: E402

passed = failed = 0


def check(said: str, ok: bool, detail: str = "") -> bool:
    global passed, failed
    if ok:
        passed += 1
        print(f"  ok   {said}")
    else:
        failed += 1
        print(f"  X    {said}")
        if detail:
            print(f"       {detail}")
    return ok


# --- a workbook in every layout their real files arrive in -----------------
BOOK = Path(__file__).resolve().parent / "__pycache__" / "guard-codes.xlsx"
wb = Workbook()

# 1. The ordinary sheet: code first, description second, headed.
s1 = wb.active
s1.title = "BONVIE"
s1.append(["Drug Code", "Drug Description"])
s1.append([37135, "ABACAVIR 300MG/LAMI 150MG/ZIDOVU 300MG T"])
s1.append([7313, "ACCUMAX CO ( QUINAPRIL/ HCT 10/12.5 MG"])
s1.append([21186, "ACTRAPHANE 3ML HM PENFILLS"])

# 2. Padded six-digit codes and a third column, as Alliance sends them.
s2 = wb.create_sheet("ALLIANCE")
s2.append(["H263 Code", "Description", "Strength", "Alliance Health Code"])
s2.append(["000127", "INDAPAMIDE 1.5MG TABLETS", "1.5MG", 127])
s2.append(["007313", "ACCUMAX CO QUINAPRIL HCT TABS 10/12.5", "10/12.5MG", 7313])

# 3. THE CELL WITH THREE CODES IN IT, which Cimas does 272 times.
s3 = wb.create_sheet("CIMAS")
s3.append(["F", "Drug Description"])
s3.append(["015223   015085   015087", "ACETAZOLAMIDE TABLETS  250MG"])
s3.append(["a note somebody typed", "NOT A CODE AT ALL"])

# 4. THE FILE WHOSE HEADER IS ON THE SECOND ROW, under a title carrying the
#    word "CODES", and whose NAME column comes first. Read as a header, the
#    title names column 0 the code column - and it is the name column.
s4 = wb.create_sheet("Sheet1")
s4.append(["FIRST MUTUAL HEALTH CODES", None])
s4.append(["DRUG NAME", "CODE"])
s4.append(["ABACAVIR 300MG TABLETS", 37097])
s4.append(["ABIRATERONE 250MG TABLETS (ZYTIGA)", 26651])
# TWO CODES SEPARATED BY A SLASH, which First Mutual writes against Cardio
# Aspirin. Safe to split in the code column and nowhere else: a slash in a
# DESCRIPTION is a combination strength - "10/1000MG" - and splitting that
# would turn one medicine into two.
s4.append(["CARDIO ASPIRIN 100MG", "2525/2279"])
wb.save(BOOK)
wb.close()

Base.metadata.create_all(bind=engine)
db = job_session()
with tenancy.unscoped():
    shop = Pharmacy(name="Guard Pharmacy")
    db.add(shop)
    db.commit()
tenancy.set_current_pharmacy(shop.id)

print("A drug code is loaded whole, and never guessed")

# --- reading every layout --------------------------------------------------
rows = drug_code_book.read_file(str(BOOK))
got = {(r["code"], r["description"][:28]) for r in rows}

check("an ordinary sheet is read", any(c == "037135" for c, _d in got),
      str(sorted(c for c, _ in got)))
check("a padded code is read as it stands",
      any(c == "000127" for c, _d in got))
check("the same medicine padded and unpadded becomes ONE code",
      len({c for c, _d in got if c == "007313"}) == 1
      and sum(1 for c, _d in got if c == "007313") == 2,
      "two funders, one code, two descriptions")

# THE FILE THAT READ 39 ROWS OF 1,046.
check("a header on the second row is found rather than the title above it",
      any(c == "037097" for c, _d in got),
      "First Mutual's layout loaded its names as codes")
check("and its description is the name, not the number",
      any(d.startswith("ABACAVIR 300MG TABLETS") for _c, d in got))
check("nothing from that file is loaded with a name as its code",
      not any(d.isdigit() for _c, d in got),
      str([d for _c, d in got if d.isdigit()]))

# ONE CELL, THREE CODES.
check("a cell holding three codes becomes three codes",
      {"015223", "015085", "015087"} <= {c for c, _d in got},
      str(sorted(c for c, _ in got)))
check("and a cell holding prose becomes none",
      not any(d == "NOT A CODE AT ALL" for _c, d in got))
check("two codes separated by a slash become two codes",
      {"002525", "002279"} <= {c for c, _d in got},
      str(sorted(c for c, d in got if d.startswith("CARDIO"))))
check("but a combination strength in a description is left whole",
      any("10/12.5" in r["description"] for r in rows),
      "a slash in a description was split")

# --- EVERY CODE IS THE SHAPE THE CLAIM PATH ACCEPTS -----------------------
#
# The whole point. A code this book hands out that `nappi_shaped` refuses is a
# code the funder refuses, and we would have published the fault ourselves.
bad = [r["code"] for r in rows if not scheme_codes.nappi_shaped(r["code"])]
check("every code the book holds is one the claim path accepts",
      not bad, str(bad[:8]))
check("which means six digits, zero-padded, always",
      all(len(r["code"]) == 6 and r["code"].isdigit() for r in rows))

# --- AND SIX IS A CEILING, NOT JUST A FLOOR -------------------------------
#
# `pad` zero-FILLED and never capped, so a cell already longer than six came
# through untouched. This guard did not catch it because it builds its own
# small book: the three cells that broke it are in Cimas's sheet, and the only
# thing that ever objected was Postgres - `value too long for type character
# varying(12)` - on a column SQLite had been ignoring the width of all along.
# Which is the whole argument for the portability guard beside this one: a
# green local import proved nothing about the import that matters.
check("a code longer than six digits is refused, not truncated",
      drug_code_book.pad(2173002174002470) == "",
      "sixteen digits is three codes run together, and the first one's "
      "leading zeros are already gone - there is no way back to them")
check("and it is NAMED, so somebody can open the sheet",
      drug_code_book.refused_in(2173002174002470) == ["2173002174002470"])
# The other half: a leading zero carries no meaning in a zero-padded numeric
# field, so reading "0010119" as its value is a correction and not a guess -
# and 010119 is independently Acular's code at Generation.
check("an insignificant leading zero is corrected rather than refused",
      drug_code_book.pad("0010119") == "010119"
      and drug_code_book.pad("0036017") == "036017")
check("and a correction is not a refusal",
      drug_code_book.refused_in("0010119") == [])
check("padding is still the identity on a code that is already right",
      all(drug_code_book.pad(c) == c
          for c in ("007270", "021186", "000127", "000000")))
check("and a short code still pads up",
      drug_code_book.pad("127") == "000127"
      and drug_code_book.pad("2525") == "002525")
# A COLUMN THAT CANNOT HOLD WHAT THE IMPORTER MAKES IS THE BUG, EITHER WAY
# ROUND. Whichever is changed later, this fails rather than discovering it
# against a live database again.
width = DrugCode.__table__.c.code.type.length
check("the code column is wide enough for every code the book can make",
      width is not None and width >= 6, f"code is varchar({width})")
check("and the importer cannot make one wider than the column",
      all(len(drug_code_book.pad(v)) in (0, 6) for v in
          ("1", "123456", "1234567", "99999999999999999999", "0000001")),
      "pad must answer either nothing or exactly six digits")

# --- loading it ------------------------------------------------------------
out = drug_code_book.load(db, rows, source="guard", apply=True)
check("the book loads", out["added"] > 0, str(out))
again = drug_code_book.load(db, rows, source="guard", apply=True)
check("running it again adds nothing and changes nothing",
      again["added"] == 0 and again["changed"] == 0, str(again))
# WHO PUBLISHES A CODE CANNOT BE READ OFF ONE ROW, and this is the check that
# found that out. The funders describe one code differently - 007313 is
# "ACCUMAX CO ( QUINAPRIL/ HCT" at BonVie and "ACCUMAX CO QUINAPRIL HCT TABS"
# at Alliance - so it is two rows carrying one funder each. The question has to
# be asked of the code, across its rows.
rows_for = db.query(DrugCode).filter(DrugCode.code == "007313").all()
check("one code described two ways is two rows", len(rows_for) == 2,
      str([r.description for r in rows_for]))
check("so no single row claims to name every funder",
      all(len((r.listed_by or "").split(",")) == 1 for r in rows_for),
      str([r.listed_by for r in rows_for]))
told = code_proposals.describe(db, ["007313"])
check("and asking the book about the code names both funders",
      set(told["007313"]["listed_by"]) == {"ALLIANCE", "BONVIE"},
      str(told["007313"]["listed_by"]))
check("with every description they publish it under",
      len(told["007313"]["descriptions"]) == 2,
      str(told["007313"]["descriptions"]))

# --- IT TOUCHES NO PRODUCT ------------------------------------------------
tinned = Product(name="ACTRAPHANE 3ML HM PENFILLS", nappi_code="21186")
catalogue = Product(name="DOVE COTTON BUDS PKT 100S", nappi_code="7042")
needles = Product(name="NEEDLES 21G 100S", nappi_code="4882")
indapamide = Product(name="INDAPAMIDE 1.5MG TABLETS", nappi_code="")
db.add_all([tinned, catalogue, needles, indapamide])
db.commit()
before = {p.id: p.nappi_code for p in db.query(Product).all()}
drug_code_book.load(db, rows, source="guard again", apply=True)
check("loading the book writes against no product at all",
      {p.id: p.nappi_code for p in db.query(Product).all()} == before)
src = (ROOT / "backend/app/importers/drug_code_book.py").read_text(encoding="utf-8")
check("and the importer does not know how to",
      "nappi_code" not in src,
      "the importer can reach a product's code field")

# --- WHAT IS PROPOSED, AND WHAT IS REFUSED --------------------------------
with branch_scope.every_branch():
    seen = {r["name"]: r for r in code_proposals.for_products(
        db, db.query(Product).all())}

# TWO INDEPENDENT ROUTES TO ONE CODE. The name matched, and it landed on the
# code the shelf label already carried once padded.
one = seen["ACTRAPHANE 3ML HM PENFILLS"]
check("a code the name AND the padded number agree on is confirmed",
      one["confidence"] == code_proposals.CONFIRMED, str(one))
check("and it is the padded form of what the pharmacy already held",
      one["codes"] == ["021186"], str(one["codes"]))
# THIS USED TO ASSERT THE CODE IT HOLDS IS *NOT* USABLE, because "21186" is
# five digits and the length rule refused anything under six. The rule is
# gone - measured, not argued: on the production estate five-digit codes are
# in APPROVED claims 56% of the time and four-digit ones 69%, against 45% for
# six-digit ones, so the rule marked codes this pharmacy had been PAID on.
# See `qa/a-short-code-is-not-a-wrong-code.py`.
#
# The proposal itself is untouched and is the point of this block: the book
# was reached by TWO independent routes, and the padded form is still offered
# so somebody can take the book's spelling if they want it.
check("the code it holds today is not called unusable for its length",
      one["has"] == "21186" and one["has_is_usable"] is True, str(one))

# PADDING ALONE PROPOSES NOTHING. 002181 is a real code and this is a tin of
# cotton buds; the only thing joining them is a four-digit number.
buds = seen["DOVE COTTON BUDS PKT 100S"]
check("a catalogue number that happens to be a code proposes nothing",
      buds["confidence"] == code_proposals.NOTHING, str(buds))
check("and nothing is offered for it",
      buds["codes"] == [], str(buds["codes"]))

# A NAME MATCH WITH NOTHING ELSE BEHIND IT IS STILL OFFERED, AND SAID TO BE
# ONLY THAT - this is the tier a person has to look at.
ind = seen["INDAPAMIDE 1.5MG TABLETS"]
check("a medicine the book names exactly is offered its code",
      ind["codes"] == ["000127"], str(ind))
check("at the strength the label and the book agree on",
      ind["confidence"] == code_proposals.NAME_AND_STRENGTH, ind["confidence"])
check("and the row says what the match rests on",
      "indapamide" in ind["matched_on"], ind["matched_on"])

# NOTHING IS WRITTEN BY ANY OF IT.
check("asking for proposals changed no product",
      {p.id: p.nappi_code for p in db.query(Product).all()} == before)
service = (ROOT / "backend/app/services/code_proposals.py").read_text(encoding="utf-8")
check("and the proposal service cannot write a code",
      "commit()" not in service and "nappi_code =" not in service,
      "the proposal service can write")

# --- THE CORRECTION FIELD, which matters more than all of the above -------
#
# A book is a book. The pharmacist standing at the counter with a rejection in
# front of them is the authority, and the field they type into has to survive
# every edition of every funder's list.
field = ROOT / "frontend/src/components/SchemeCode.tsx"
check("the dispensary's own correction field is still there", field.exists(),
      "SchemeCode.tsx is gone - a pharmacist can no longer correct a code")
if field.exists():
    text = field.read_text(encoding="utf-8")
    check("and it still writes through the service that remembers it",
          "scheme-codes" in text,
          "the field no longer saves to the scheme codes endpoint")
dispense = (ROOT / "frontend/src/pages/Dispense.tsx").read_text(encoding="utf-8")
check("and it is still mounted in the dispensary",
      "SchemeCode" in dispense,
      "the correction field is no longer on the dispensing screen")
remember = (ROOT / "backend/app/services/scheme_codes.py").read_text(encoding="utf-8")
check("a code typed at the counter is still recorded as typed there",
      'source: str = "typed at the counter"' in remember,
      "a counter correction is no longer distinguishable from a loaded one")

print()
print(f"  {passed} passed, {failed} failed")
db.close()
engine.dispose()
_SCRATCH.unlink(missing_ok=True)
BOOK.unlink(missing_ok=True)
sys.exit(1 if failed else 0)
