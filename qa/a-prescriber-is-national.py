# -*- coding: utf-8 -*-
"""A prescriber is findable in every pharmacy, and claimable in none of them
until somebody records the number.

WHAT WAS WRONG

`Doctor` is per-pharmacy, so every pharmacy typed its prescribers in by hand at
the moment a script arrived. The dispensary's own picker said it out loud - "No
prescriber on file matches ... Add them" - to somebody holding a script with a
queue behind them, and what follows is a record made under pressure: a second
spelling of a prescriber the shop already has, no speciality at all, and a
practice number somebody guessed.

A prescriber is not a fact about a pharmacy. Dr Moyo at Parirenyatwa is the
same Dr Moyo whichever counter her script is carried into. So the register is
national and global, like the ICD-10 codes and NH263's fund register, and the
pharmacy's own row is made from it the first time a script is actually captured
against somebody.

AND THE HALF IT CANNOT DO

The published register is titles, names, emails and specialities. It carries no
practice number, and a funder adjudicates a claim on that number. So loading it
makes every prescriber in the country FINDABLE and not one of them CLAIMABLE.
That limit is the thing most likely to be forgotten by a later edit - a
`practice_number` filled with the HPA number, or with the register's id,
because a blank looked unfinished - and it is the one that would be discovered
months later as rejected claims.

WHAT THIS HOLDS

  THE REGISTER IS GLOBAL. One pharmacy's copy is every pharmacy's copy, and
  loading it does not write into anybody's own list.
  A PHARMACY'S OWN ROW IS MADE ON FIRST USE, carrying the name and speciality.
  NO NUMBER IS EVER GUESSED - not from the register, not from the id.
  TAKING THE SAME PRESCRIBER TWICE MAKES ONE ROW, including where the pharmacy
  had already typed them in under the same name.
  A RE-RUN OF THE IMPORT CHANGES NOTHING, which is what makes next year's
  edition a re-run rather than a migration.
  A PHARMACY'S RETIREMENT DECISION SURVIVES the next edition.
  ONE REGISTER PER COUNTRY.

WHAT IT RUNS AGAINST

Its own empty database, built here and thrown away.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

# A SCRATCH DATABASE, NAMED BEFORE THE APP IS IMPORTED. `app.config` reads it
# once at import and `app.database` builds its engine from it.
_SCRATCH = Path(__file__).resolve().parent / "__pycache__" / "prescriber-guard.db"
_SCRATCH.parent.mkdir(exist_ok=True)
_SCRATCH.unlink(missing_ok=True)
os.environ["DATABASE_URL"] = f"sqlite:///{_SCRATCH.as_posix()}"

from fastapi import HTTPException                              # noqa: E402

from app import tenancy                                        # noqa: E402
from app.database import Base, engine, job_session             # noqa: E402
from app.importers import zim_practitioners                    # noqa: E402
from app.models import Doctor, Pharmacy, Prescriber            # noqa: E402
from app.routers.patients_router import (                      # noqa: E402
    search_the_register, take_one_onto_the_list)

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


def refusal(fn, *args, **kwargs) -> str:
    """The sentence a refusal carries, or "" where it did not refuse."""
    try:
        fn(*args, **kwargs)
    except HTTPException as exc:
        return str(exc.detail)
    return ""


Base.metadata.create_all(bind=engine)

db = job_session()
with tenancy.unscoped():
    one = Pharmacy(name="First Pharmacy")
    two = Pharmacy(name="Second Pharmacy")
    db.add_all([one, two])
    db.commit()

# The published register, as it really arrives: names, titles, specialities,
# some emails, no telephone numbers and NO PRACTICE NUMBERS. Two rows share a
# name and are told apart by speciality, which the real file does seven times.
FILE = [
    {"title": "Dr", "name": "Moyo Nomaqhawe", "match_name": "MOYONOMAQHAWE",
     "email": "n.moyo@example.org", "phone": "", "speciality": "Medical Practitioner"},
    {"title": "Dr", "name": "Moyo Nomaqhawe", "match_name": "MOYONOMAQHAWE",
     "email": "", "phone": "", "speciality": "Specialist Paediatrician"},
    {"title": "Dr", "name": "Chikafu Tendai", "match_name": "CHIKAFUTENDAI",
     "email": "t.chikafu@example.org", "phone": "", "speciality": "Medical Practitioner"},
    {"title": "Miss", "name": "Aaron Rumbidzayi", "match_name": "AARONRUMBIDZAYI",
     "email": "", "phone": "", "speciality": "Dental Therapist"},
    # The file's own duplicate: same name, same speciality, a second email.
    {"title": "Dr", "name": "Chikafu Tendai", "match_name": "CHIKAFUTENDAI",
     "email": "other@example.org", "phone": "", "speciality": "Medical Practitioner"},
]

print("A prescriber is national, and claimable only when the number is recorded")

# --- loading it ------------------------------------------------------------
out = zim_practitioners.load(db, FILE, source="guard register", apply=True)
check("the register loads", out["added"] == 4, str(out))
check("two people with one name are kept apart by speciality",
      db.query(Prescriber).filter(
          Prescriber.match_name == "MOYONOMAQHAWE").count() == 2)
check("a row the file repeats is loaded once, and said",
      out["repeated"] == 1, str(out))

# A RE-RUN IS A NO-OP. This is what makes next year's edition a command rather
# than a migration, and it is the first thing a careless edit breaks.
again = zim_practitioners.load(db, FILE, source="guard register", apply=True)
check("running it again adds nothing and changes nothing",
      again["added"] == 0 and again["changed"] == 0, str(again))

# --- the register is nobody's own list -------------------------------------
tenancy.set_current_pharmacy(one.id)
check("loading the register put nobody on a pharmacy's own list",
      db.query(Doctor).count() == 0, f"{db.query(Doctor).count()} on file")

# --- found by name, in either pharmacy -------------------------------------
seen = search_the_register(q="moyo", db=db)
check("a pharmacy can find a registered prescriber by name",
      len(seen["found"]) == 2, str(seen["said"]))
check("and is told the number is not in the register",
      "practice number" in seen["said"].lower(), seen["said"])
check("the speciality comes with them, which is what tells two apart",
      {f["speciality"] for f in seen["found"]}
      == {"Medical Practitioner", "Specialist Paediatrician"},
      str([f["speciality"] for f in seen["found"]]))
check("a title is not part of the name search",
      len(search_the_register(q="dr moyo", db=db)["found"]) == 2)
check("one letter is not a search",
      search_the_register(q="m", db=db)["found"] == [])
check("nobody matching says so rather than returning the register",
      search_the_register(q="zzzznobody", db=db)["found"] == [])

# --- taken onto one pharmacy's list ---------------------------------------
entry = next(p for p in db.query(Prescriber).all()
             if p.match_name == "CHIKAFUTENDAI")
made = take_one_onto_the_list(entry.id, db=db)
check("taking one makes this pharmacy's own record", made.id > 0)
check("with the register's spelling of the name",
      made.name == "Chikafu Tendai", made.name)
check("and the speciality, which nobody types at a counter",
      made.speciality == "Medical Practitioner", made.speciality)
check("tied back to the register entry it came from",
      made.prescriber_id == entry.id, str(made.prescriber_id))

# THE NUMBER IS NEVER GUESSED. Not from the register, not from the HPA number,
# and not from the id - a filled-in-looking number is rejected by the funder
# months later, and a blank one is noticed at the counter today.
check("no practice number is invented",
      (made.practice_number or "") == "", repr(made.practice_number))
check("and no AHFoZ number is invented",
      (made.ahfoz_number or "") == "", repr(made.ahfoz_number))

# --- twice is once ---------------------------------------------------------
again_doc = take_one_onto_the_list(entry.id, db=db)
check("taking the same prescriber twice makes one record",
      again_doc.id == made.id and db.query(Doctor).count() == 1,
      f"{db.query(Doctor).count()} on file")

# --- somebody the pharmacy had already typed in ---------------------------
#
# The case that produces two records for one prescriber: the shop typed the
# name before the register existed, then somebody searches and takes the
# register entry. Matched on the squashed name, so the row they already have
# is used and tied to the register rather than duplicated.
typed = Doctor(name="DR MOYO NOMAQHAWE", practice_number="PRAC-7788",
               ahfoz_number="AH-7788", active=True)
db.add(typed)
db.commit()
paediatrician = next(p for p in db.query(Prescriber).all()
                     if p.speciality == "Specialist Paediatrician")
joined = take_one_onto_the_list(paediatrician.id, db=db)
check("a prescriber already typed in is not duplicated",
      joined.id == typed.id and db.query(Doctor).count() == 2,
      f"{db.query(Doctor).count()} on file")
check("and the number the pharmacy already held is untouched",
      joined.practice_number == "PRAC-7788", joined.practice_number)
check("the speciality the pharmacy never had is filled in",
      joined.speciality == "Specialist Paediatrician", joined.speciality)
check("a search now says this pharmacy has them",
      all(f["on_file"] for f in search_the_register(q="moyo", db=db)["found"]),
      str(search_the_register(q="moyo", db=db)["found"]))

# --- THE OTHER PHARMACY IS UNAFFECTED -------------------------------------
#
# The whole point of the register being global: the second shop finds the same
# prescriber and holds none of the first shop's records.
tenancy.set_current_pharmacy(two.id)
check("the second pharmacy finds the same registered prescriber",
      len(search_the_register(q="chikafu", db=db)["found"]) == 1)
check("and holds none of the first pharmacy's own prescribers",
      db.query(Doctor).count() == 0, f"{db.query(Doctor).count()} on file")
check("the register does not say the second pharmacy has them",
      not search_the_register(q="chikafu", db=db)["found"][0]["on_file"])
second = take_one_onto_the_list(entry.id, db=db)
check("taking them here makes the second pharmacy's own record",
      second.id != made.id and db.query(Doctor).count() == 1)
check("and the first pharmacy's number did not come with it",
      (second.practice_number or "") == "", repr(second.practice_number))

# --- a retirement survives next year's edition ----------------------------
retired = db.query(Prescriber).filter(
    Prescriber.match_name == "AARONRUMBIDZAYI").first()
retired.active = False
db.commit()
zim_practitioners.load(db, FILE, source="guard register 2027", apply=True)
check("somebody retired from the register stays retired after a re-load",
      db.query(Prescriber).filter(
          Prescriber.match_name == "AARONRUMBIDZAYI").first().active is False)
check("and is not offered in a search",
      search_the_register(q="aaron", db=db)["found"] == [])
said = refusal(take_one_onto_the_list, retired.id, db=db)
check("nor can a retired one be taken onto a list", bool(said), said)

# --- one register per country ---------------------------------------------
zim_practitioners.load(db, [
    {"title": "Dr", "name": "Chikafu Tendai", "match_name": "CHIKAFUTENDAI",
     "email": "", "phone": "", "speciality": "Medical Practitioner"}],
    source="HPCSA", country="ZA", apply=True)
check("the same name in another country's register is another row",
      db.query(Prescriber).filter(
          Prescriber.match_name == "CHIKAFUTENDAI").count() == 2)
check("and a Zimbabwean counter finds only the Zimbabwean one",
      len(search_the_register(q="chikafu", db=db)["found"]) == 1,
      str(search_the_register(q="chikafu", db=db)["found"]))
foreign = next(p for p in db.query(Prescriber).all() if p.country == "ZA")
said = refusal(take_one_onto_the_list, foreign.id, db=db)
check("and refuses to take one off another country's register", bool(said), said)
check("saying which register they are on and which one applies here",
      "ZA" in said and "ZW" in said, said)

# --- THE SOURCE, read for the thing a guard cannot run ---------------------
#
# The importer must never put a number where a funder expects a practice
# number, and the register has none to put.
src = (ROOT / "backend/app/importers/zim_practitioners.py").read_text(encoding="utf-8")
check("the importer never writes a practice number",
      "practice_number" not in src,
      "the register has no practice number, so writing one is inventing it")
check("and it says so every time it runs",
      "No practice numbers in this file" in src)

print()
print(f"  {passed} passed, {failed} failed")
db.close()
engine.dispose()
_SCRATCH.unlink(missing_ok=True)
sys.exit(1 if failed else 0)
