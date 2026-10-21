# -*- coding: utf-8 -*-
"""The script that was dispensed can be produced, and the filing says who filed it.

WHAT WAS WRONG

A prescription arrives on paper and goes into a box. The claim built from it
reaches the funder in two seconds; the page the doctor wrote on is filed by
nothing anybody can search. A funder holding a claim back eighteen months
later asks to see the script, and the pharmacy turns over boxes for a page it
cannot prove it ever had.

WHAT THIS HOLDS

ANY FORMAT IS TAKEN IN. What NH263 accept - PDF and JPEG, and nothing else -
is narrower than what a pharmacy is handed, and enforcing their list at the
door would mean the paper is not uploaded at all. A PNG is kept, counted as
filed, and says in words that it was not sent. That sentence is the whole
feature: the document that answers the pharmacy's own query is the one in its
own hands, and what the funder holds is a separate fact.

A LINK IS THE PHARMACY'S OWN FILING. Most Zimbabwean schemes have no fund code
and no switch behind them, so linking a document to such a claim must file it
and say why nothing was sent - not refuse the thing the dispenser just did.

NOTHING IS DELETED. A document taken off a claim keeps its row, with who took
it off and when. "This was attached and then removed on Tuesday" is the answer
somebody is looking for, and a row that disappears answers with silence.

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

# A SCRATCH DATABASE, NAMED BEFORE THE APP IS IMPORTED. `app.config` reads
# this once at import and `app.database` builds its engine from it, so a guard
# that writes says where before the first import or it writes to whatever the
# developer's own `.env` points at.
_SCRATCH = Path(__file__).resolve().parent / "__pycache__" / "paper-guard.db"
_SCRATCH.parent.mkdir(exist_ok=True)
_SCRATCH.unlink(missing_ok=True)
os.environ["DATABASE_URL"] = f"sqlite:///{_SCRATCH.as_posix()}"

from app import tenancy                                       # noqa: E402
from app.database import Base, engine, job_session            # noqa: E402
from app.models import (Claim, MedicalAid, Patient, Pharmacy,  # noqa: E402
                        Sale, User)
from app.services import script_documents                     # noqa: E402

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


Base.metadata.create_all(bind=engine)

# `job_session`, because every row below is a tenant row: a bare `SessionLocal`
# writes them with no pharmacy and the service cannot then see its own work.
db = job_session()
with tenancy.unscoped():
    shop = Pharmacy(name="Guard Pharmacy")
    db.add(shop)
    db.commit()
tenancy.set_current_pharmacy(shop.id)

user = User(username="guard", full_name="Guard Pharmacist", role="pharmacist",
            password_hash="x")
scheme = MedicalAid(name="Nothing Recorded Health", scheme_code="NRH")
db.add_all([user, scheme])
db.commit()

patient = Patient(first_name="Tendai", last_name="Guard",
                  medical_aid_id=scheme.id, medical_aid_number="MEM-1")
db.add(patient)
db.commit()

sale = Sale(sale_number="INV-GUARD-1", patient_id=patient.id, total=100.0,
            status="pending", currency_code="USD")
db.add(sale)
db.commit()

claim = Claim(claim_number="CLM-GUARD-1", sale_id=sale.id,
              patient_id=patient.id, medical_aid_id=scheme.id,
              amount_claimed=100.0, status="submitted")
other_sale = Sale(sale_number="INV-GUARD-2", patient_id=patient.id, total=50.0,
                  status="pending", currency_code="USD")
db.add_all([claim, other_sale])
db.commit()
repeat = Claim(claim_number="CLM-GUARD-2", sale_id=other_sale.id,
               patient_id=patient.id, medical_aid_id=scheme.id,
               amount_claimed=50.0, status="submitted")
db.add(repeat)
db.commit()

A_PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
A_PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64

print("The paper behind the claim")

# --- anything is taken in -------------------------------------------------
pdf = script_documents.take(
    db, content=A_PDF, file_name="script.pdf", mime_type="application/pdf",
    kind="prescription", note="Page 1 of 1", patient_id=patient.id, user=user)
said = script_documents.describe(db, pdf)
check("a PDF is kept", said["bytes"] == len(A_PDF) and said["id"] == pdf.id)
check("and nothing says it cannot be sent", said["cannot_send"] == "",
      said["cannot_send"])
check("with who put it there and when",
      said["by"] == "Guard Pharmacist" and said["at"], str(said))

png = script_documents.take(
    db, content=A_PNG, file_name="photo.png", mime_type="image/png",
    patient_id=patient.id, user=user)
shot = script_documents.describe(db, png)
check("a PNG is kept too, because the alternative is that the paper is "
      "never uploaded at all", shot["bytes"] == len(A_PNG))
check("and it says in words that the switch would not take it",
      "JPEG" in shot["cannot_send"] and "PDF" in shot["cannot_send"],
      shot["cannot_send"])

# A PNG renamed .pdf is the commonest version of this, and the type recorded
# has to be what the bytes are rather than what the name claims.
liar = script_documents.take(db, content=A_PNG, file_name="scan.pdf",
                             mime_type="application/pdf",
                             patient_id=patient.id, user=user)
check("a PNG called .pdf is not recorded as a PDF",
      liar.mime_type != "application/pdf", liar.mime_type)

too_big = b"x" * (script_documents.MAX_BYTES + 1)
try:
    script_documents.take(db, content=too_big, file_name="huge.jpg",
                          mime_type="image/jpeg", user=user)
    refused = ""
except script_documents.DocumentError as exc:
    refused = exc.said
check("a file past the limit is refused in words, with the size in them",
      "MB" in refused and str(script_documents.MAX_BYTES // 1048576) in refused,
      refused or "it was accepted")

# --- the link stands even where no funder was told ------------------------
link = script_documents.link(db, pdf, claim, user=user)
check("a document links to a claim", link["claim_id"] == claim.id)
check("and a scheme with no switch behind it is still filed here, in words, "
      "rather than refused",
      "filed" in (link.get("said") or "").lower(), link.get("said"))

again = script_documents.link(db, pdf, claim, user=user)
check("linking the same document twice is one link, not two",
      again["id"] == link["id"])

on_claim = script_documents.for_claim(db, claim.id)
check("the claim can say what is filed against it", len(on_claim) == 1)
check("and names the file", on_claim[0]["file_name"] == "script.pdf")

# --- one photograph, every claim raised off it ----------------------------
script_documents.link(db, pdf, repeat, user=user)
check("the same photograph files against the repeat's claim as well",
      len(script_documents.for_claim(db, repeat.id)) == 1)

shelf = script_documents.shelf(db, patient_id=patient.id)
check("and what this patient has had photographed before is offered back",
      len(shelf) == 3, f"{len(shelf)} on file")

# --- nothing is deleted ---------------------------------------------------
from app.models import ClaimDocumentLink                       # noqa: E402

row = db.get(ClaimDocumentLink, link["id"])
script_documents.unlink(db, row, reason="Wrong claim", user=user)
after = script_documents.for_claim(db, claim.id)
check("a document taken off a claim keeps its row", len(after) == 1)
check("with who took it off and why",
      after[0]["link"]["removed_by"] == "Guard Pharmacist"
      and after[0]["link"]["removed_reason"] == "Wrong claim",
      str(after[0]["link"]))

rows = script_documents.claims_to_link(db, days=30)
by_id = {r["claim_id"]: r for r in rows}
check("a claim counts only what is filed against it NOW",
      by_id[claim.id]["documents"] == 0, str(by_id.get(claim.id)))
check("and the repeat still counts its own",
      by_id[repeat.id]["documents"] == 1, str(by_id.get(repeat.id)))

bare = script_documents.claims_to_link(db, days=30, only="none")
check("the claims with nothing attached can be asked for on their own, "
      "which is the pile that loses an argument with a funder",
      [r["claim_id"] for r in bare] == [claim.id],
      str([r["claim_id"] for r in bare]))

found = script_documents.claims_to_link(db, days=30, q="MEM-1")
check("and a member number finds their claims", len(found) == 2, str(len(found)))

# --- the funder's number, not ours ----------------------------------------
claim.capture_json = '{"claim_number": "30204 GUARD T"}'
db.commit()
check("an upload is addressed with the number the FUNDER gave the claim, "
      "because ours is the number on the shelf copy and theirs is where it "
      "is filed", script_documents._their_number(db, claim) == "30204 GUARD T",
      script_documents._their_number(db, claim))
claim.capture_json = ""
db.commit()
check("and falls back to ours when the funder never gave one",
      script_documents._their_number(db, claim) == "CLM-GUARD-1",
      script_documents._their_number(db, claim))

db.close()
print(f"\n  {passed} passed, {failed} failed")
if failed:
    print("\nThe paper behind a claim is being refused at the door, lost when "
          "it is taken off a claim, or sent to the wrong number.")
    sys.exit(1)
print("\nAny format is taken in and says whether it can be sent, a link stands "
      "where no funder was told, and nothing is deleted.")
sys.exit(0)
