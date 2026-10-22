# -*- coding: utf-8 -*-
"""The prescription can be attached from wherever the claim is.

WHAT THIS IS ABOUT

All of it already worked. Photographing a script, filing it against a claim,
sending it on to the switch, taking it off again and keeping a record of who
did - every part of that has been in the server for a while and on one screen
out of thirteen claiming screens. What it did not have was a door.

A pharmacy does not go looking for "the prescriptions screen". It is standing
in front of a claim: the one the console has just captured with the funder's
own message saying "please link the prescription and do not submit a paper
claim", the one in the captured-claims history that a letter is asking about,
the one whose number was typed into the search box. In every one of those
places the software had nothing to say about the paper behind it.

So four things have to be true, and each is a way to get it back wrong:

  ONE DIALOG, NOT FOUR. The upload form, the kinds, the already-on-file list
  and the take-it-off button exist once. A second copy is how two screens come
  to offer different kinds and one of them stops sending to the switch.

  A COUNT ON EVERY LIST THAT SHOWS A CLAIM, worked out in one place. A screen
  that says a claim has paper behind it when it has not is worse than a screen
  that says nothing, because somebody answers the funder on it.

  AND A REMOVED DOCUMENT DOES NOT COUNT. It stays in the linking history,
  which is where "it was attached on Monday" is answered. What the count says
  is what the funder would actually be sent today.

  THE FUNDER IS A FILTER AND NOT A WORD IN THE SEARCH BOX. Their own screen
  searches on reference number, member number and funder. Matched as text, the
  funder would also catch a patient called Cimas - of whom the production
  database has two.

WHAT IT RUNS AGAINST

Its own empty database, built here and thrown away. One pharmacy, two funders,
three claims and a document that is attached and then taken off.

    python qa/the-paper-behind-a-claim-is-reachable.py
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

# A SCRATCH DATABASE, NAMED BEFORE THE APP IS IMPORTED. Importing `app` builds
# the engine off DATABASE_URL, so setting it afterwards would point this guard
# at whatever the developer's own database happens to be - and this one writes.
_SCRATCH = Path(__file__).resolve().parent / "__pycache__" / "claim-paper-guard.db"
_SCRATCH.parent.mkdir(exist_ok=True)
_SCRATCH.unlink(missing_ok=True)
os.environ["DATABASE_URL"] = f"sqlite:///{_SCRATCH.as_posix()}"

from app import branch_scope, tenancy                          # noqa: E402
from app.database import Base, engine, job_session             # noqa: E402
from app.models import (                                        # noqa: E402
    Branch, Claim, ClaimDocumentLink, MedicalAid, Patient, Pharmacy, Sale,
    ScriptDocument, User)
from app.services import script_documents                      # noqa: E402

SRC = ROOT / "frontend" / "src"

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
    return bool(ok)


def read(path: str) -> str:
    return (SRC / path).read_text(encoding="utf-8")


Base.metadata.create_all(bind=engine)
db = job_session()

print(__doc__.strip().splitlines()[0])

# --- one shop, two funders, three claims ----------------------------------
with tenancy.unscoped(), branch_scope.every_branch():
    shop = Pharmacy(name="Ours Pharmacy")
    db.add(shop)
    db.commit()

    branch = Branch(pharmacy_id=shop.id, code="AV", name="Avondale")
    db.add(branch)
    db.commit()

    # MedicalAid is not tenant-columned; it is a funder, not a shop's record.
    cimas = MedicalAid(name="Cimas", scheme_code="CIMZWA")
    fmh = MedicalAid(name="FMH Gold USD", scheme_code="FMHGLD")
    # A PATIENT NAMED AFTER A FUNDER, which is not invented: the production
    # prescriber table has two of these. It is here so a text search that
    # quietly matched the scheme name would be caught.
    nomsa = Patient(pharmacy_id=shop.id, first_name="Nomsa", last_name="Moyo",
                    medical_aid_number="14305110")
    named = Patient(pharmacy_id=shop.id, first_name="Tendai", last_name="Cimas",
                    medical_aid_number="99887766")
    db.add_all([cimas, fmh, nomsa, named])
    db.commit()

    clerk = User(pharmacy_id=shop.id, username="clerk", password_hash="x",
                 full_name="Rudo Chikafu", role="pharmacist",
                 branch_id=branch.id)
    db.add(clerk)
    db.commit()

    def claim_for(patient, aid, number, sale_number):
        sale = Sale(pharmacy_id=shop.id, branch_id=branch.id,
                    sale_number=sale_number, patient_id=patient.id,
                    subtotal=375.0, vat_amount=0.0, total=375.0, status="paid")
        db.add(sale)
        db.commit()
        row = Claim(pharmacy_id=shop.id, patient_id=patient.id,
                    sale_id=sale.id, medical_aid_id=aid.id,
                    claim_number=number, status="submitted",
                    amount_claimed=375.0, amount_approved=349.0,
                    patient_liable=26.0, currency_code="USD")
        db.add(row)
        db.commit()
        return row

    with_paper = claim_for(nomsa, fmh, "30200-DUBE", "INV0001")
    without = claim_for(nomsa, cimas, "30199-MWASHITA", "INV0002")
    other_funder = claim_for(named, cimas, "27698-CIMAS", "INV0003")

    shop_id, branch_id = shop.id, branch.id
    fmh_id, cimas_id = fmh.id, cimas.id
    clerk_id = clerk.id

tenancy.set_current_pharmacy(shop_id)
branch_scope.set_visible_branches(frozenset({branch_id}))
clerk = db.get(User, clerk_id)

# =========================================================================
print("\nA DOCUMENT IS TAKEN IN AND FILED AGAINST A CLAIM")
# =========================================================================

PAGE = b"%PDF-1.4\n% the doctor's own writing\n"

document = script_documents.take(
    db, content=PAGE, file_name="script.pdf", mime_type="application/pdf",
    kind="prescription", note="", prescription_id=None,
    patient_id=with_paper.patient_id, user=clerk)
check("a scan is taken in", document is not None and document.id > 0)
check("and what it is was read off the bytes, not off the name",
      document.mime_type == "application/pdf", document.mime_type)

said = script_documents.link(db, document, with_paper, user=clerk)
check("filing it against a claim says what happened, in words",
      bool(said.get("said")), repr(said))

# =========================================================================
print("\nTHE COUNT IS WHAT THE FUNDER WOULD BE SENT TODAY")
# =========================================================================

ids = [with_paper.id, without.id, other_funder.id]
counts = script_documents.counts_for(db, ids)
check("the claim with a script on it counts one",
      counts.get(with_paper.id) == 1, repr(counts))
check("a claim with nothing is absent rather than wrong",
      without.id not in counts, repr(counts))
check("an empty question costs no query",
      script_documents.counts_for(db, []) == {})

# The same document on a second claim: one photograph backs every claim
# raised off one script, which on a six month repeat is six claims.
script_documents.link(db, document, without, user=clerk)
check("one page can stand behind two claims",
      script_documents.counts_for(db, ids).get(without.id) == 1)

link_row = (db.query(ClaimDocumentLink)
            .filter(ClaimDocumentLink.claim_id == without.id).one())
script_documents.unlink(db, link_row, reason="wrong claim", user=clerk)
after = script_documents.counts_for(db, ids)
check("a document taken off stops counting",
      without.id not in after, repr(after))
check("but it is still in the linking history, with the reason",
      any(r["removed_reason"] == "wrong claim"
          for r in script_documents.history(db, days=1)),
      "a row that disappears answers 'who attached this' with silence")
check("and the claim it was really on is untouched",
      after.get(with_paper.id) == 1, repr(after))

# =========================================================================
print("\nTHE FUNDER IS A FILTER, NOT A WORD IN THE SEARCH BOX")
# =========================================================================

everything = script_documents.claims_to_link(db, days=400)
check("all three claims are listed when nothing is asked",
      len(everything) == 3, f"{len(everything)} rows")

by_funder = script_documents.claims_to_link(db, days=400, scheme_id=fmh_id)
check("one funder's claims are only that funder's",
      [r["claim_number"] for r in by_funder] == ["30200-DUBE"],
      repr([r["claim_number"] for r in by_funder]))

# THE PATIENT NAMED CIMAS. Filtering on the funder must not pick her up and
# searching her name must not pick up the funder's other claims.
cimas_rows = script_documents.claims_to_link(db, days=400, scheme_id=cimas_id)
check("the funder filter follows the claim's scheme, not anybody's name",
      sorted(r["claim_number"] for r in cimas_rows)
      == ["27698-CIMAS", "30199-MWASHITA"],
      repr(sorted(r["claim_number"] for r in cimas_rows)))

typed = script_documents.claims_to_link(db, days=400, q="Cimas")
check("and typing a funder's name searches the text it was always searching",
      all(r["patient"] == "Tendai Cimas" for r in typed) and len(typed) == 1,
      repr([(r["claim_number"], r["patient"]) for r in typed]))

bare = script_documents.claims_to_link(db, days=400, only="none")
check("the pile that loses an argument is still one press away",
      sorted(r["claim_number"] for r in bare)
      == ["27698-CIMAS", "30199-MWASHITA"],
      repr(sorted(r["claim_number"] for r in bare)))

rows = {r["claim_number"]: r for r in everything}
check("every row says how much paper is on it",
      all("documents" in r for r in everything))
check("and a row with nothing says so as a number, not as a blank",
      rows["30199-MWASHITA"]["documents"] == 0)

# =========================================================================
print("\nWHAT IS ON ONE CLAIM, INCLUDING WHAT CAME OFF IT")
# =========================================================================

on_claim = script_documents.for_claim(db, without.id)
check("a claim that had a document returns it rather than an empty list",
      len(on_claim) == 1, f"{len(on_claim)} rows")
check("and says it was taken off, so the screen cannot imply there was never one",
      bool(on_claim[0]["link"]["removed_at"]))
check("the claim that still has one says it is not removed",
      script_documents.for_claim(db, with_paper.id)[0]["link"]["removed_at"] is None)

# =========================================================================
print("\nTHE CAPTURED-CLAIMS HISTORY CARRIES THE COUNT")
# =========================================================================
#
# The list the user went looking on. Read from the source rather than called,
# because the endpoint takes a request session; what has to be true is that it
# asks the one place the count lives and puts it on every row.

router = (ROOT / "backend" / "app" / "routers" / "dispensing_router.py").read_text(
    encoding="utf-8")
captures = router[router.index('@router.get("/captures")'):]
captures = captures[:captures.index("# ------")]
check("the captured-claims endpoint asks for the counts",
      "script_documents.counts_for" in captures)
check("and puts one on every row rather than on the rows that have paper",
      re.search(r'"documents":\s*paper\.get\(c\.id,\s*0\)', captures) is not None,
      "a row left without the key reads as a column that failed to load")

# =========================================================================
print("\nONE DIALOG, OPENED FROM EVERYWHERE A CLAIM IS")
# =========================================================================

dialog = read("components/ClaimPaper.tsx")
check("the dialog is a component of its own",
      "export default function ClaimPaper" in dialog)
check("it fetches the claim's documents itself, so a caller needs only an id",
      "/api/claiming/claims/${claim.claimId}/documents" in dialog)
check("it uploads against the claim and lets the server work out the script",
      'form.append("claim_id"' in dialog
      and 'form.append("prescription_id"' not in dialog,
      "the screen guessing the script is how a document is filed under nothing")

# THE FOUR DOORS. Each is a place somebody is already standing in front of a
# claim, and each was a dead end before.
DOORS = {
    "pages/ClaimPrescriptions.tsx": "the claims screen",
    "pages/DispensingHistory.tsx": "the captured-claims history",
    "pages/ClaimDetail.tsx": "the claim itself",
    "pages/Dispense.tsx": "the console that has just captured it",
}
for path, what in DOORS.items():
    body = read(path)
    check(f"{what} opens it",
          re.search(r'import ClaimPaper[ ,{]', body) is not None
          and "<ClaimPaper" in body, path)
    check(f"and {what} hands it a claim id",
          re.search(r"claimId:\s*\w", body) is not None, path)

# NOT A SECOND COPY. The upload form lives in one file; a screen that grew its
# own would drift on the kinds it offers and on whether it tells the switch.
for path in DOORS:
    if path == "components/ClaimPaper.tsx":
        continue
    body = read(path)
    check(f"{path} has no upload form of its own",
          'api.post<{ said?: string }>(\n        "/api/claiming/documents"' not in body
          and "FileDrop" not in body,
          "two upload forms is two vocabularies for one document")

counted = read("components/ClaimPaper.tsx")
check("how much paper is on a claim is said in one place",
      "export function paperWords" in counted)
# ONLY THE LISTS. A list draws the same sentence on two hundred rows and is
# where two wordings would show; the claim's own page and the dispensing
# console each show one claim, with the documents themselves under a heading,
# and have no column to word.
for path in ("pages/ClaimPrescriptions.tsx", "pages/DispensingHistory.tsx"):
    check(f"{DOORS[path]} says it in those words",
          "paperWords" in read(path), path)

# =========================================================================
print("\nAND IT CAN BE FOUND BY SOMEBODY WHO HAS NOT SEEN IT BEFORE")
# =========================================================================

nav = read("components/Layout.tsx")
entry = re.search(r'\{ to: "/claim-prescriptions",(.*?)\},', nav, re.S)
check("the screen is in the rail", entry is not None)
if entry:
    check("named for the act rather than for the list",
          'label: "Link prescriptions"' in entry.group(0), entry.group(0))
    check("and gated on being allowed to claim at all",
          "needs: CLAIMS" in entry.group(0), entry.group(0))
check("and Ctrl+K finds it by the verb somebody would type",
      'title: "Link a prescription to a claim"' in nav)

# The route has to exist, or every one of those doors leads to a blank page.
check("the route is mounted",
      '"/claim-prescriptions"' in read("Staff.tsx"))

# =========================================================================
print("\nTHE SWITCH IS STILL TOLD, WHICH IS THE HALF WITH A CLOCK ON IT")
# =========================================================================
#
# NH263 reverse an undocumented claim an hour after capture. Linking that
# quietly stopped uploading would look identical on every screen above.

service = (ROOT / "backend" / "app" / "services" / "script_documents.py").read_text(
    encoding="utf-8")
link_body = service[service.index("def link("):service.index("def unlink(")]
check("filing a document against a claim tells the switch",
      "_tell_the_switch" in link_body)
check("and taking one off does not try to un-tell it",
      "_tell_the_switch" not in
      service[service.index("def unlink("):service.index("def _tell_the_switch(")],
      "a funder's store is not ours to empty, and saying otherwise is a lie")

db.close()
engine.dispose()
_SCRATCH.unlink(missing_ok=True)

print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
