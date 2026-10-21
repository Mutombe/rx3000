# -*- coding: utf-8 -*-
"""A document carries the address of the shop that printed it.

WHAT WAS WRONG

`pharmacy_identity.of` opens by stating the rule: "the pharmacy's own record is
the authority, THEN THE BRANCH THAT IS MORE SPECIFIC THAN IT, and the
environment only where there is no record at all." It then read the pharmacy row
and nothing else. There was no branch in it anywhere.

So every till in a group printed head office's street. A customer served at
Care Xpress Chinamano - 52 Josiah Chinamano Ave - took away a slip saying 57
Central Avenue, which is a different shop three streets away, and "telephone
the pharmacy that served you" reached the wrong counter. The printed documents
had the same fault from the other direction: `/company/letterhead` assembled
its address out of the company settings, so a statement, a remittance and every
report headed itself with head office wherever it was run.

The same overlay was already written, correctly, in ONE place - the dispensing
label, which takes the branch's street, city, telephone and council number and
falls back to the business's. It was never anywhere else, and a rule implemented
once in fourteen print paths is a rule the other thirteen break.

And it read as a leak rather than as a missing overlay. An administrator looking
at a dispenser's profile saw head office's address beside her name and concluded
the branches were not being kept apart - which is the worst kind of defect in a
multi-branch product, because the suspicion it creates is about every other
number on the screen.

WHAT THIS HOLDS

  THE BRANCH IN FORCE IS THE ONE THE TOKEN ALREADY ESTABLISHED, so nothing has
  to be threaded down through a printer to reach it.
  ITS STREET, TOWN, TELEPHONE AND REGISTRATION print instead of the business's.
  A BLANK ON THE BRANCH FALLS THROUGH to the business's, because a field nobody
  filled in is not a decision.
  STREET AND TOWN MOVE TOGETHER, so a branch never prints its own street under
  head office's town.
  THE VAT AND TAXPAYER NUMBERS ARE NEVER OVERLAID - a group holds one of each
  and a branch has none of its own.
  SOMEBODY WHO COVERS SEVERAL SHOPS GETS THE BUSINESS'S, because naming one of
  two would be a guess.
  THE SLIP AND THE DOCUMENT SAY WHICH SHOP, by name.

WHAT IT RUNS AGAINST

Its own empty database, built here and thrown away, plus the two print paths
read as source.
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

# A SCRATCH DATABASE, NAMED BEFORE THE APP IS IMPORTED. `app.config` reads it
# once at import and `app.database` builds its engine from it.
_SCRATCH = Path(__file__).resolve().parent / "__pycache__" / "address-guard.db"
_SCRATCH.parent.mkdir(exist_ok=True)
_SCRATCH.unlink(missing_ok=True)
os.environ["DATABASE_URL"] = f"sqlite:///{_SCRATCH.as_posix()}"

from app import branch_scope, tenancy                        # noqa: E402
from app.database import Base, engine, job_session           # noqa: E402
from app.models import Branch, Pharmacy, Setting, User       # noqa: E402
from app.routers.profile_router import letterhead            # noqa: E402
from app.services import pharmacy_identity, placement        # noqa: E402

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


class standing_in:
    """Work the way a request from one till does.

    The branch scope is what the tenancy middleware sets from the token, and it
    is the only thing that tells a printer which counter is asking.
    """

    def __init__(self, *branch_ids: int):
        self.ids = frozenset(branch_ids) if branch_ids else None

    def __enter__(self):
        self._token = branch_scope.set_visible_branches(self.ids)
        return self

    def __exit__(self, *exc):
        branch_scope.reset_visible_branches(self._token)


Base.metadata.create_all(bind=engine)

db = job_session()
with tenancy.unscoped():
    # The business, as a real group has it: head office's street on the
    # company record, which is what every slip was printing.
    shop = Pharmacy(name="Care Xpress Pharmacy (Pvt) Ltd",
                    trading_name="Care Xpress",
                    registration_no="MCAZ-RP-HEAD",
                    address="57 Central Avenue, Whitecroft Building, Harare",
                    city="Harare", phone="+263 719 242 805",
                    vat_number="VAT-2200", tin="TIN-9900")
    db.add(shop)
    db.commit()
tenancy.set_current_pharmacy(shop.id)

# Three shops. The second has its own everything; the third has a street and
# nothing else, which is the ordinary state of a branch somebody added in a
# hurry; the fourth has nothing at all.
central = Branch(code="CX-CEN", name="Care Xpress Central Ave",
                 address="57 Central Avenue, Whitecroft Building, Harare",
                 city="Harare", phone="+263 719 242 805", is_default=True)
chinamano = Branch(code="CX-CHI", name="Care Xpress Chinamano",
                   address="52 Josiah Chinamano Ave, Cnr Leopold Takawira, Harare",
                   city="Harare", phone="+263 784 354 998",
                   registration_no="MCAZ-RP-CHI")
bulawayo = Branch(code="CX-BYO", name="Care Xpress Bulawayo",
                  address="9 Fife Street", city="", phone="")
bare = Branch(code="CX-NEW", name="Care Xpress Westgate")
db.add_all([central, chinamano, bulawayo, bare])
db.commit()

vanessa = User(username="vtokonyai", full_name="Vanessa Tokonyai",
               password_hash="x", role="pharmacist", branch_id=chinamano.id)
db.add(vanessa)
db.commit()

# The company profile, which is the OTHER store of the same facts and the one
# the printed documents read.
for key, value in {
        "trading_name": "Care Xpress", "legal_name": "Care Xpress (Pvt) Ltd",
        "registration_no": "MCAZ-RP-HEAD", "vat_no": "VAT-2200",
        "tax_no": "TIN-9900", "phone": "+263 719 242 805",
        "address_line1": "57 Central Avenue", "address_line2": "Whitecroft Building",
        "city": "Harare", "country": "Zimbabwe"}.items():
    db.add(Setting(key=f"company.{key}", value=value))
db.commit()

print("A document carries the address of the shop that printed it")

# --- head office, which is nobody in particular -----------------------------
with standing_in():
    me = pharmacy_identity.of(db)
check("somebody who sees the whole group gets the business's street",
      me["address"].startswith("57 Central Avenue"), me["address"])
check("and no shop is named, because naming one of three would be a guess",
      me["branch"] == "", me["branch"])

# --- THE FAULT, from the till that reported it ------------------------------
with standing_in(chinamano.id):
    at_chi = pharmacy_identity.of(db)
check("a till at Chinamano prints Chinamano's street",
      at_chi["address"].startswith("52 Josiah Chinamano"), at_chi["address"])
check("not head office's, which is what it printed before",
      "57 Central" not in at_chi["address"], at_chi["address"])
check("it prints that shop's telephone, so a patient reaches that counter",
      at_chi["phone"] == "+263 784 354 998", at_chi["phone"])
check("and that shop's council registration, which it holds in its own right",
      at_chi["reg_no"] == "MCAZ-RP-CHI", at_chi["reg_no"])
check("the slip says which shop it was",
      at_chi["branch"] == "Care Xpress Chinamano", at_chi["branch"])
check("the name over the door stays the group's",
      at_chi["name"] == "Care Xpress", at_chi["name"])

# --- the numbers that belong to the business and to nothing else ------------
check("the VAT number is the group's at every counter",
      at_chi["vat_number"] == "VAT-2200", at_chi["vat_number"])
check("and so is the taxpayer number - a branch has none of its own",
      at_chi["tin"] == "TIN-9900", at_chi["tin"])

# --- a blank on the branch is a gap, not a decision -------------------------
with standing_in(central.id):
    at_cen = pharmacy_identity.of(db)
check("a shop with no registration of its own claims under the business's",
      at_cen["reg_no"] == "MCAZ-RP-HEAD", at_cen["reg_no"])
with standing_in(bare.id):
    at_bare = pharmacy_identity.of(db)
check("a shop with nothing recorded prints the business's details entire",
      at_bare["address"].startswith("57 Central Avenue")
      and at_bare["phone"] == "+263 719 242 805",
      f"{at_bare['address']} / {at_bare['phone']}")
check("and still says which shop it was, which is the part it does know",
      at_bare["branch"] == "Care Xpress Westgate", at_bare["branch"])

# --- STREET AND TOWN MOVE TOGETHER -----------------------------------------
#
# Overlaid field by field, a Bulawayo shop with no town recorded prints "9 Fife
# Street, Harare" - a real street in the wrong city, which reads as deliberate
# and sends a customer across the country.
with standing_in(bulawayo.id):
    at_byo = pharmacy_identity.of(db)
check("a shop with a street and no town does not borrow head office's town",
      at_byo["city"] == "", f"city came out as {at_byo['city']!r}")
check("and keeps its own street",
      at_byo["address"] == "9 Fife Street", at_byo["address"])

# --- somebody who covers two shops -----------------------------------------
with standing_in(central.id, chinamano.id):
    relief = pharmacy_identity.of(db)
check("a relief pharmacist covering two shops gets the business's address",
      relief["address"].startswith("57 Central Avenue"), relief["address"])
check("and neither shop is named at the head of her slip",
      relief["branch"] == "", relief["branch"])

# --- A SHOP THAT IS NOT THIS BUSINESS'S ------------------------------------
#
# `x-branch` is intersected with what the token allows, which bounds anybody
# placed in a branch. The token of somebody who sees the whole group carries no
# branch list, so for them the intersection is whatever number they sent.
# Everywhere else that is harmless - the queries it narrows are tenancy-scoped
# and a foreign id matches nothing - but an address is read by primary key, and
# another pharmacy's street at the head of this pharmacy's receipt is the leak
# this product cannot afford to have anybody find.
with tenancy.unscoped():
    other = Pharmacy(name="Somebody Else Pharmacy", trading_name="Somebody Else",
                     address="1 Nowhere Road, Mutare", city="Mutare")
    db.add(other)
    db.commit()
    theirs = Branch(code="SE-MAIN", name="Somebody Else Main",
                    address="1 Nowhere Road, Mutare", city="Mutare",
                    phone="+263 000 000 000", pharmacy_id=other.id)
    db.add(theirs)
    db.commit()

with standing_in(theirs.id):
    foreign = pharmacy_identity.of(db)
    found = pharmacy_identity.branch_in_force(db)
check("a branch id from another pharmacy is not read at all",
      found is None, f"read {getattr(found, 'name', found)!r}")
check("so no shop is named on the slip",
      foreign["branch"] == "", f"named {foreign['branch']!r}")
check("and nothing of theirs reaches this pharmacy's slip",
      "Nowhere Road" not in foreign["address"]
      and foreign["phone"] != "+263 000 000 000",
      f"{foreign['address']} / {foreign['phone']}")
check("what prints instead is this business's own, as for anybody unplaced",
      foreign["address"].startswith("57 Central Avenue"), foreign["address"])

# Our own branches still work after that, which is the half a tenancy check
# most easily breaks.
with standing_in(chinamano.id):
    again = pharmacy_identity.of(db)
check("and this pharmacy's own shop is still found",
      again["branch"] == "Care Xpress Chinamano", again["branch"])

# --- THE PRINTED DOCUMENTS, which read the other store entirely ------------
with standing_in(chinamano.id):
    head = letterhead(db=db, _=vanessa)
check("a statement printed at Chinamano is headed with Chinamano's street",
      any("Josiah Chinamano" in line for line in head["address"]),
      str(head["address"]))
check("and not with head office's",
      not any("57 Central" in line for line in head["address"]),
      str(head["address"]))
check("the document names the shop",
      head["branch"] == "Care Xpress Chinamano", head["branch"])
check("the document carries that shop's telephone and registration",
      head["phone"] == "+263 784 354 998"
      and head["registration_no"] == "MCAZ-RP-CHI",
      f"{head['phone']} / {head['registration_no']}")
check("the country still comes from the business, which is where it lives",
      "Zimbabwe" in head["address"], str(head["address"]))
check("and the town is not printed twice, having been typed into the street",
      sum(line.lower().count("harare") for line in head["address"]) == 1,
      str(head["address"]))
check("the legal entity is unchanged - a branch is not a company",
      head["legal_name"] == "Care Xpress (Pvt) Ltd", head["legal_name"])

with standing_in():
    head = letterhead(db=db, _=vanessa)
check("printed from head office it is the business's address as before",
      any("57 Central Avenue" in line for line in head["address"]),
      str(head["address"]))
check("and the suburb line the company profile carries is kept",
      any("Whitecroft" in line for line in head["address"]),
      str(head["address"]))

# --- THE STAFF SCREEN, which is where it was read as a leak ----------------
seen = placement.describe(db, vanessa)
check("a dispenser's placement says where her shop is",
      (seen["branch"] or {}).get("address", "").startswith("52 Josiah Chinamano"),
      str(seen["branch"]))
check("without saying the town twice",
      (seen["branch"] or {}).get("address", "").lower().count("harare") == 1,
      str((seen["branch"] or {}).get("address")))
check("and carries that shop's telephone beside it",
      (seen["branch"] or {}).get("phone") == "+263 784 354 998",
      str(seen["branch"]))

# --- THE TWO PRINT PATHS, read as source ------------------------------------
#
# The overlay above is worth nothing if the slip never prints the line. These
# are the two places a reader looks for the shop's name.
slip = (ROOT / "frontend/src/deviceAgent.ts").read_text(encoding="utf-8")
check("the till slip prints which shop served the customer",
      "shop.branch" in slip,
      "deviceAgent.ts never reads the branch, so the roll cannot name the shop")
check("and prints it above the address, where a reader looks for it",
      slip.find("shop.branch") < slip.find("shopAddress(shop)"),
      "the shop's name comes after its street on the roll")

doc = (ROOT / "frontend/src/document.ts").read_text(encoding="utf-8")
check("a printed document names the shop too",
      "head.branch" in doc,
      "document.ts never reads the branch")
check("and does not repeat it where it is already the name at the top",
      re.search(r"head\.branch\s*!==\s*head\.display_name", doc) is not None,
      "a single-shop pharmacy would print its own name twice")

print()
print(f"  {passed} passed, {failed} failed")
db.close()
engine.dispose()
_SCRATCH.unlink(missing_ok=True)
sys.exit(1 if failed else 0)
