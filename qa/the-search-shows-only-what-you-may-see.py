# -*- coding: utf-8 -*-
"""One search box over everything, and it cannot show you somebody else's.

WHY THIS GUARD IS THE WHOLE ARGUMENT

A box at the top of every screen that searches eleven kinds of record is the
single most dangerous thing to add to a multi-tenant system, because it is the
one feature whose entire job is to reach across the database. Get it wrong and
it does not raise: it shows one pharmacy another pharmacy's patients, or one
branch another branch's takings, and it looks exactly like working software.

`tenancy.py` and `branch_scope.py` already settled how this is prevented - the
filter lives in the SQLAlchemy session, through `with_loader_criteria`, so a
query written by anybody at any time is scoped whether or not its author
remembered to think about it. `services/global_search` therefore writes no
`pharmacy_id` and no `branch_id` filter of its own, and that is a decision
this file has to be able to prove rather than a comment anybody can trust.

It is also the reason the search is Postgres and not a search index. An index
is a second copy of the data sitting outside that machinery, where every one of
these checks would have to be re-implemented as filters on the index, by hand,
per kind - and a missed one is this exact silent leak.

WHAT THIS HOLDS

  TWO PHARMACIES CANNOT SEE EACH OTHER, on any kind, including where they hold
  a patient, a product and a supplier of the same name.
  TWO BRANCHES CANNOT SEE EACH OTHER'S MONEY, which is the `Sale` case.
  A KIND IS GATED ON THE CAPABILITY ITS SCREEN IS GATED ON, so search and
  navigation cannot disagree about who may look something up.
  THE NATIONAL BOOKS ARE NATIONAL: the code book, the prescriber register and
  the scheme list are reference data and every pharmacy reads the same one.
  THE SEARCH WRITES NOTHING. Not a row, not a column, not a `loaded_at`.
  EVERY WORD HAS TO MATCH SOMEWHERE, so a two-word name is found in either
  order - the thing a name search is for and the thing it could not do.
  A WILDCARD TYPED BY A PERSON IS A CHARACTER, not a wildcard.
  A CAP IS NEVER REPORTED AS A TOTAL.
  AND THE FILTER ACTUALLY BITES: the leak is planted here and caught, because
  a guard that passes against code with the check removed is a guard that
  proves nothing.

WHAT IT RUNS AGAINST

Its own empty database, built here and thrown away. Two pharmacies, two
branches, deliberately colliding names.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

# A SCRATCH DATABASE, NAMED BEFORE THE APP IS IMPORTED.
_SCRATCH = Path(__file__).resolve().parent / "__pycache__" / "search-guard.db"
_SCRATCH.parent.mkdir(exist_ok=True)
_SCRATCH.unlink(missing_ok=True)
os.environ["DATABASE_URL"] = f"sqlite:///{_SCRATCH.as_posix()}"

from app import branch_scope, tenancy                        # noqa: E402
from app.database import Base, engine, job_session           # noqa: E402
from app.models import (                                     # noqa: E402
    Branch, DrugCode, MedicalAid, Patient, Pharmacy, Prescriber, Product,
    Sale, Supplier, User)
from app.services import global_search                       # noqa: E402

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


def titles(out: dict, key: str) -> list[str]:
    """The titles of one group, or [] where the group is absent."""
    for group in out["groups"]:
        if group["key"] == key:
            return [h["title"] for h in group["hits"]]
    return []


def groups_of(out: dict) -> set[str]:
    return {g["key"] for g in out["groups"]}


Base.metadata.create_all(bind=engine)
db = job_session()

print(__doc__.strip().splitlines()[0])

# --- two pharmacies, with names chosen to collide --------------------------
with tenancy.unscoped(), branch_scope.every_branch():
    ours = Pharmacy(name="Ours Pharmacy")
    theirs = Pharmacy(name="Theirs Pharmacy")
    db.add_all([ours, theirs])
    db.commit()

    here = Branch(pharmacy_id=ours.id, code="AV", name="Ours Avondale")
    there = Branch(pharmacy_id=ours.id, code="BD", name="Ours Borrowdale")
    db.add_all([here, there])
    db.commit()

    def person(shop, first, last, phone="", number=""):
        return Patient(pharmacy_id=shop.id, first_name=first, last_name=last,
                       phone=phone, profile_number=number)

    db.add_all([
        # THE SAME NAME IN BOTH PHARMACIES. If the scoping is wrong this guard
        # finds two of her, and the wrong one is indistinguishable on screen.
        person(ours, "Nomsa", "Moyo", "0772000111", "PT-OURS-1"),
        person(theirs, "Nomsa", "Moyo", "0772999888", "PT-THEIRS-1"),
        person(ours, "Tendai", "Chikafu", "0771222333", "PT-OURS-2"),
        Product(pharmacy_id=ours.id, name="PARACETAMOL 500MG", unit_price=1.0,
                active=True),
        Product(pharmacy_id=theirs.id, name="PARACETAMOL 500MG",
                unit_price=1.0, active=True),
        Supplier(pharmacy_id=ours.id, name="Zimpharm", active=True),
        Supplier(pharmacy_id=theirs.id, name="Zimpharm", active=True),
        # Money at two different counters of the SAME pharmacy.
        Sale(pharmacy_id=ours.id, branch_id=here.id, sale_number="S-HERE-1",
             total=10.0, status="completed"),
        Sale(pharmacy_id=ours.id, branch_id=there.id, sale_number="S-THERE-1",
             total=20.0, status="completed"),
        # The national books, which belong to nobody.
        DrugCode(country="ZW", code="021186", description="ACTRAPHANE PENFILLS",
                 match_key="actraphane", listed_by="CIMAS", active=True),
        Prescriber(country="ZW", name="Moyo Tarisai", match_name="moyo tarisai",
                   title="Dr", speciality="Medical Practitioner", active=True),
        MedicalAid(name="Cimas Medical Aid", scheme_code="CIMZWA"),
    ])
    db.commit()

    def staff(shop, username, role, branch=None, **kw):
        row = User(pharmacy_id=shop.id, username=username, password_hash="x",
                   full_name=username.title(), role=role, active=True,
                   is_demo=False, branch_id=branch.id if branch else None, **kw)
        db.add(row)
        db.commit()
        return row

    our_admin = staff(ours, "ouradmin", "admin")
    our_cashier = staff(ours, "ourcashier", "cashier", branch=here)
    their_admin = staff(theirs, "theiradmin", "admin")

# --- ONE PHARMACY CANNOT SEE THE OTHER ------------------------------------
print("\nTWO PHARMACIES CANNOT SEE EACH OTHER")

tenancy.set_current_pharmacy(ours.id)
branch_scope.set_visible_branches(None)          # sees every branch of ours

mine = global_search.look(db, our_admin, "moyo")
check("our pharmacy finds its own Nomsa Moyo",
      titles(mine, "patients") == ["Nomsa Moyo"], str(titles(mine, "patients")))
check("and exactly one of her, not the other pharmacy's as well",
      len(titles(mine, "patients")) == 1,
      "two rows here is the leak this whole file exists for")

numbers = [h["subtitle"] for g in mine["groups"] if g["key"] == "patients"
           for h in g["hits"]]
check("the one it found is OURS, by her number",
      any("PT-OURS-1" in n for n in numbers), str(numbers))
check("and never theirs",
      not any("PT-THEIRS-1" in n for n in numbers), str(numbers))

para = global_search.look(db, our_admin, "paracetamol")
check("one PARACETAMOL, not both pharmacies'",
      len(titles(para, "products")) == 1, str(titles(para, "products")))
zim = global_search.look(db, our_admin, "zimpharm")
check("one Zimpharm, not both pharmacies'",
      len(titles(zim, "suppliers")) == 1, str(titles(zim, "suppliers")))

# And from the other side, which is the half that is easy to forget.
tenancy.set_current_pharmacy(theirs.id)
yours = global_search.look(db, their_admin, "moyo")
theirs_rows = [h["subtitle"] for g in yours["groups"]
               if g["key"] == "patients" for h in g["hits"]]
check("the other pharmacy finds only its own",
      len(theirs_rows) == 1
      and "PT-THEIRS-1" in theirs_rows[0]
      and "PT-OURS-1" not in theirs_rows[0],
      str(theirs_rows))
check("and cannot see our Tendai at all",
      not titles(global_search.look(db, their_admin, "chikafu"), "patients"))

# --- TWO BRANCHES CANNOT SEE EACH OTHER'S MONEY ---------------------------
print("\nTWO BRANCHES CANNOT SEE EACH OTHER'S MONEY")

tenancy.set_current_pharmacy(ours.id)
branch_scope.set_visible_branches(None)
both = titles(global_search.look(db, our_admin, "S-"), "sales")
check("head office, seeing every branch, finds both tills",
      sorted(both) == ["S-HERE-1", "S-THERE-1"], str(both))

branch_scope.set_visible_branches(frozenset({here.id}))
only = titles(global_search.look(db, our_cashier, "S-"), "sales")
check("a cashier placed at one branch finds that branch's sale",
      only == ["S-HERE-1"], str(only))
check("and NOT the other branch's",
      "S-THERE-1" not in only,
      "a till at one shop must not find another shop's takings")

# --- A KIND IS GATED ON ITS SCREEN'S CAPABILITY ---------------------------
print("\nA KIND IS GATED ON THE CAPABILITY ITS SCREEN IS GATED ON")

branch_scope.set_visible_branches(None)
admin_kinds = {k.key for k in global_search.kinds_for(db, our_admin)}
cashier_kinds = {k.key for k in global_search.kinds_for(db, our_cashier)}
check("an administrator may search staff", "staff" in admin_kinds)
check("a cashier may not", "staff" not in cashier_kinds,
      "`staff.manage` is what the Staff screen in the rail is gated on")
check("and the cashier's search returns no staff group even for a name "
      "that would match",
      "staff" not in groups_of(global_search.look(db, our_cashier, "ouradmin")))
check("the administrator's does",
      "staff" in groups_of(global_search.look(db, our_admin, "ouradmin")))
check("a cashier can still search the daily work",
      {"patients", "products", "scripts", "sales"} <= cashier_kinds,
      str(sorted(cashier_kinds)))
# The capability named by every kind has to be a real one, or the gate is a
# typo that silently opens.
from app.services.permissions import CAPABILITIES                # noqa: E402
known = {key for key, _said, _roles in CAPABILITIES}
bad = [k.key for k in global_search.KINDS if k.needs and k.needs not in known]
check("every capability a kind names is one that exists", not bad, str(bad))

# --- THE NATIONAL BOOKS ARE NATIONAL --------------------------------------
print("\nTHE NATIONAL BOOKS BELONG TO EVERYBODY")

for shop, who, said in ((ours, our_admin, "ours"), (theirs, their_admin, "theirs")):
    tenancy.set_current_pharmacy(shop.id)
    got = global_search.look(db, who, "021186")
    check(f"{said} reads the same code book", titles(got, "codes") == ["021186"],
          str(titles(got, "codes")))
    reg = global_search.look(db, who, "tarisai")
    check(f"{said} reads the same prescriber register",
          any("Tarisai" in t for t in titles(reg, "prescribers")),
          str(titles(reg, "prescribers")))
    sch = global_search.look(db, who, "cimas")
    check(f"{said} reads the same scheme list",
          titles(sch, "schemes") == ["Cimas Medical Aid"],
          str(titles(sch, "schemes")))

# --- EVERY WORD HAS TO MATCH SOMEWHERE ------------------------------------
print("\nEVERY WORD SOMEWHERE, IN EITHER ORDER")

tenancy.set_current_pharmacy(ours.id)
check("a two-word name is found as it is written",
      titles(global_search.look(db, our_admin, "nomsa moyo"), "patients")
      == ["Nomsa Moyo"])
check("and backwards, because a counter does not agree which way a name goes",
      titles(global_search.look(db, our_admin, "moyo nomsa"), "patients")
      == ["Nomsa Moyo"],
      "this is what an ILIKE on the whole string could not do: the name is "
      "two columns and the typed string is in neither of them")
check("a name and a number together find her",
      titles(global_search.look(db, our_admin, "moyo 0772"), "patients")
      == ["Nomsa Moyo"])
check("and a word she has nothing to do with finds nothing",
      not titles(global_search.look(db, our_admin, "moyo zimpharm"), "patients"),
      "every word must match, so an AND that behaves like an OR shows up here")

# --- A WILDCARD TYPED BY A PERSON IS A CHARACTER --------------------------
print("\nA WILDCARD TYPED BY A PERSON IS A CHARACTER")

check("a percent sign does not match everything",
      not titles(global_search.look(db, our_admin, "%%"), "patients"),
      "unescaped, `%` is SQL for anything and the box would answer a stray "
      "keystroke with the entire patient list")
check("an underscore does not match any single character",
      not titles(global_search.look(db, our_admin, "nomsa_moyo"), "patients"))
check("and a real search still works beside it",
      titles(global_search.look(db, our_admin, "nomsa"), "patients")
      == ["Nomsa Moyo"])

# --- WHAT WAS TYPED DECIDES WHAT COMES FIRST ------------------------------
print("\nWHAT WAS TYPED DECIDES WHAT COMES FIRST")

check("six digits is read as a funder code",
      global_search.shape_of("021186")[0] == "code")
check("a mobile prefix is read as a telephone number, not a code",
      global_search.shape_of("0772")[0] == "phone",
      "0772 is four digits, so a code pattern matches it - and in this "
      "country nothing but a mobile number starts 077")
check("a longer number is still a telephone number",
      global_search.shape_of("0772131857")[0] == "phone")
check("an RX number is read as a script",
      global_search.shape_of("RX-10428")[0] == "script")
check("and an ordinary word is read as nothing in particular",
      global_search.shape_of("moyo")[0] == "words",
      "the standing order has to stand where the shape says nothing")
coded = global_search.look(db, our_admin, "021186")
check("so the code comes first for a code",
      coded["groups"] and coded["groups"][0]["key"] == "codes",
      str([g["key"] for g in coded["groups"]]))
check("and the box says how it read it, rather than reordering silently",
      coded["read_as"] == "code")

# --- A CAP IS NEVER REPORTED AS A TOTAL -----------------------------------
print("\nA CAP IS NEVER REPORTED AS A TOTAL")

with tenancy.unscoped(), branch_scope.every_branch():
    for n in range(global_search.SHOW + 4):
        db.add(Patient(pharmacy_id=ours.id, first_name=f"Many{n}",
                       last_name="Manyanga", profile_number=f"PT-M-{n}"))
    db.commit()
many = global_search.look(db, our_admin, "manyanga")
page = next(g for g in many["groups"] if g["key"] == "patients")
check("the page is capped", len(page["hits"]) == global_search.SHOW,
      f"{len(page['hits'])} rows")
check("and it says there are more rather than pretending that is all",
      page["more"] is True)
check("a group that fits says nothing about more",
      next(g for g in global_search.look(db, our_admin, "chikafu")["groups"]
           if g["key"] == "patients")["more"] is False)

# --- THE SEARCH WRITES NOTHING -------------------------------------------
print("\nTHE SEARCH WRITES NOTHING")

with tenancy.unscoped(), branch_scope.every_branch():
    before = {t: db.query(m).count() for t, m in (
        ("patients", Patient), ("products", Product), ("sales", Sale),
        ("drug_codes", DrugCode), ("prescribers", Prescriber),
        ("users", User), ("suppliers", Supplier))}
for q in ("moyo", "021186", "paracetamol", "S-", "0772", "%", "zimpharm"):
    global_search.look(db, our_admin, q)
with tenancy.unscoped(), branch_scope.every_branch():
    after = {t: db.query(m).count() for t, m in (
        ("patients", Patient), ("products", Product), ("sales", Sale),
        ("drug_codes", DrugCode), ("prescribers", Prescriber),
        ("users", User), ("suppliers", Supplier))}
check("no row was added, changed or removed by searching",
      before == after, f"{before} -> {after}")
source = (ROOT / "backend/app/services/global_search.py").read_text(
    encoding="utf-8")
check("and the service contains no commit, flush, add or delete",
      not any(w in source for w in (".commit(", ".flush(", ".add(",
                                    ".delete(")),
      "a search that can write is a search that can be made to write")

# --- AND THE FILTER ACTUALLY BITES ---------------------------------------
print("\nAND THE SCOPING ACTUALLY BITES")
#
# A guard that passes against code with the check taken out proves nothing.
# There is no `pharmacy_id` filter in global_search to remove - that is the
# design - so what is planted instead is the thing the design depends on:
# the session's own scoping, switched off the way trusted group-wide work
# switches it off. If the search were quietly relying on something else, this
# would still return one row.
tenancy.set_current_pharmacy(ours.id)
with tenancy.unscoped():
    leaked = titles(global_search.look(db, our_admin, "moyo"), "patients")
check("with the session's tenancy filter off, BOTH pharmacies' Nomsa appear",
      len(leaked) == 2, f"{leaked} - if this is 1, the test is not testing "
      "what it claims and the scoping above proved nothing")
with tenancy.unscoped(), branch_scope.every_branch():
    wide = titles(global_search.look(db, our_cashier, "S-"), "sales")
branch_scope.set_visible_branches(frozenset({here.id}))
check("and with the branch filter off, both tills appear",
      sorted(wide) == ["S-HERE-1", "S-THERE-1"], str(wide))
check("while with it on, the cashier is back to one",
      titles(global_search.look(db, our_cashier, "S-"), "sales") == ["S-HERE-1"])

print(f"\n{passed} passed, {failed} failed")
db.close()
engine.dispose()
_SCRATCH.unlink(missing_ok=True)
sys.exit(1 if failed else 0)
