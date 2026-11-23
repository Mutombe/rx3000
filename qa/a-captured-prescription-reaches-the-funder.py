# -*- coding: utf-8 -*-
"""The funder gets the doctor's own writing, not only our copy of it.

WHY THIS GUARD EXISTS

`claim_switch._documents` has queued NH263 a file called
`claim-copy-CLM….pdf` since the day it was written. That file is drawn by this
software: it is a faithful statement of what the pharmacy says it dispensed,
and it is not the prescription. The funder has never once received the
doctor's own writing, because uploading the paper was a separate job inside a
ONE HOUR window and at a counter nobody does a separate job.

On 21 November 2026 that cost Care Xpress Chinamano sixteen documents that can
never be filed, against USD 541.81 and ZWG 3,344.85 of claims, because NH263
reverses what it cannot see and the window had long shut on every one of them.

A script photographed at the counter is on file BEFORE the claim is raised, so
it can go up with the claim. That is the whole of the fix, and this guard is
what stops it quietly going away again - the symptom of it going away is
nothing at all: claims still file, documents still queue, and what is missing
is a file nobody looks for until a funder reverses a payment.

WHAT IT PROVES, on a scratch database

  * an accepted claim on a script that was photographed queues the PHOTOGRAPH
    as its own document, with its own bytes;
  * the generated claim copy is still queued beside it, because dropping it is
    a separate decision and NH263 have been accepting it for weeks;
  * both rows carry the funder's own transaction number, which is the one
    thing that makes an upload findable at their end - ours is
    indistinguishable from theirs and cost three sessions to tell apart;
  * a REJECTED claim queues nothing at all, so a refused claim does not send
    a patient's prescription anywhere;
  * and a claim on a script with no photograph still files normally, which is
    every claim raised before this feature existed.

Run: python qa/a-captured-prescription-reaches-the-funder.py [--plant]
"""
from __future__ import annotations

import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

SCRATCH = Path(tempfile.gettempdir()) / "a-captured-script-reaches.db"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = "sqlite:///" + str(SCRATCH).replace("\\", "/")
os.environ.setdefault("SECRET_KEY", "a-guard-key-nobody-ships")

from app import tenancy                                          # noqa: E402
from app.database import Base, engine, job_session               # noqa: E402
from app.models import (Claim, Doctor, Funder, MedicalAid,        # noqa: E402
                        Patient, Pharmacy, Prescription,
                        PrescriptionCapture, PrescriptionItem,
                        Product, Sale, SaleItem, ScannerLink,
                        ScriptDocument, SwitchDocument, User)
from app.services import (claim_switch, gateway,                  # noqa: E402
                           prescription_capture)

#: The photographed script's bytes. Distinctive, so the row that carries them
#: cannot be confused with the generated claim copy.
PICTURE = b"\xff\xd8\xff\xe0" + b"a guard's photograph of a prescription" * 4

#: Their transaction number, as it arrives on a reply. Deliberately not ours.
THEIRS = "TXN-20261121-FFFFFFFFFF"
OURS = "TXN-20261121-0000000000"


class Answer:
    """The shape `_documents` reads off a switch's reply."""
    def __init__(self, claim_number: str, reference: str):
        self.claim_number = claim_number
        self.reference = reference


def a_dispensing(db, shop_id: int, *, photographed: bool, status: str,
                 prelinked: bool = True):
    made_shot = None
    """One claim, on one script, with or without a photograph behind it.

    `prelinked` is the state the capture starts in. True is a photograph
    already filed against the script; False is the state EVERY REAL
    DISPENSING IS IN when the claim goes out, because the phone took the
    picture minutes before anybody chose which script it was for. Returns the
    capture and the script too, so a test can do the filing itself and prove
    the order it happens in matters.
    """
    with tenancy.unscoped():
        tenancy.set_current_pharmacy(shop_id)
        aid = MedicalAid(name="Generation Health", scheme_code="GH")
        db.add(aid)
        db.commit()
        patient = Patient(pharmacy_id=shop_id, first_name="Nomsa",
                          last_name="Khumalo", medical_aid_id=aid.id,
                          medical_aid_number="9988776", dependent_code="00")
        product = Product(pharmacy_id=shop_id, name="Amlodipine",
                          strength="5mg", category="medicine")
        db.add_all([patient, product])
        db.commit()
        script = Prescription(pharmacy_id=shop_id, patient_id=patient.id)
        db.add(script)
        db.commit()
        item = PrescriptionItem(pharmacy_id=shop_id, prescription_id=script.id,
                                product_id=product.id, quantity=30)
        db.add(item)
        db.commit()
        sale = Sale(pharmacy_id=shop_id,
                    sale_number=f"INV-{status}-{int(photographed)}"
                                f"-{int(prelinked)}",
                    total=15.0, patient_id=patient.id)
        db.add(sale)
        db.commit()
        line = SaleItem(pharmacy_id=shop_id, sale_id=sale.id,
                        product_id=product.id, quantity=30,
                        unit_price=0.5, line_total=15.0,
                        prescription_item_id=item.id)
        db.add(line)
        db.commit()
        claim = Claim(pharmacy_id=shop_id,
                      claim_number=f"CLM-{status}-{int(photographed)}"
                                   f"-{int(prelinked)}",
                      sale_id=sale.id, patient_id=patient.id,
                      medical_aid_id=aid.id, amount_claimed=15.0,
                      status=status)
        db.add(claim)
        db.commit()

        if photographed:
            document = ScriptDocument(
                pharmacy_id=shop_id, prescription_id=script.id,
                patient_id=patient.id, kind="prescription",
                file_name="script-20261121-101500.jpg",
                mime_type="image/jpeg", byte_count=len(PICTURE),
                content=PICTURE,
                note="Photographed at the counter with the paired phone.")
            db.add(document)
            db.commit()
            keeper = User(pharmacy_id=shop_id,
                          username=f"kdeshe-{status}"
                                   f"-{int(photographed)}-{int(prelinked)}",
                          password_hash="x", full_name="K Deshe",
                          role="pharmacist", active=True)
            db.add(keeper)
            db.commit()
            link = ScannerLink(pharmacy_id=shop_id,
                               code=f"A{status[:2].upper()}1"
                                    f"{int(photographed)}{int(prelinked)}",
                               status="live", user_id=keeper.id)
            db.add(link)
            db.commit()
            # UNLINKED UNLESS ASKED FOR, because that is the state a real
            # dispensing starts in: the phone took the photograph minutes
            # before anybody chose which script it was for.
            shot = PrescriptionCapture(
                pharmacy_id=shop_id, link_id=link.id,
                document_id=document.id,
                state="used" if prelinked else "read",
                prescription_id=script.id if prelinked else None,
                patient_id=patient.id, taken_at=datetime.utcnow())
            if not prelinked:
                document.prescription_id = None
            db.add(shot)
            db.commit()
            made_shot = shot
        # Refreshed so `sale.items` is populated: `_script_of` walks the
        # lines, and a sale whose lines have not been loaded has no script.
        db.refresh(sale)
        return sale, claim, made_shot, script


def faults() -> list[str]:
    bad: list[str] = []
    Base.metadata.create_all(bind=engine)
    db = job_session()
    with tenancy.unscoped():
        shop = Pharmacy(name="Care Xpress Chinamano")
        db.add(shop)
        db.commit()
        shop_id = shop.id
        tenancy.set_current_pharmacy(shop_id)

    adapter = gateway.ADAPTERS.get("HEALTH_263")
    if adapter is None or not adapter.DOCUMENT_WINDOW:
        names = ", ".join(sorted(gateway.ADAPTERS)) or "none"
        return ["no switch in this build asks for documents at all "
                f"(adapters: {names}), so this guard cannot test the thing it "
                "is about"]

    funder = Funder(name="Generation Health",
                    switch_id=adapter.switch_id,
                    switch_funder_code="GENH")

    def queued(sale, claim, *, status: str) -> list[SwitchDocument]:
        before = {r.id for r in db.query(SwitchDocument).all()}
        claim.status = status
        with tenancy.unscoped():
            tenancy.set_current_pharmacy(shop_id)
            claim_switch._documents(db, sale, claim, funder, adapter,
                                    Answer(claim.claim_number, THEIRS), OURS)
            db.commit()
            return [r for r in db.query(SwitchDocument).all()
                    if r.id not in before]

    # ------------------------------------------------------------------
    # 1. AN ACCEPTED CLAIM ON A PHOTOGRAPHED SCRIPT SENDS THE PHOTOGRAPH.
    # ------------------------------------------------------------------
    sale, claim, _, _ = a_dispensing(db, shop_id, photographed=True,
                                     status="approved")
    rows = queued(sale, claim, status="approved")
    picture = [r for r in rows if (r.content or b"") == PICTURE]
    copies = [r for r in rows if (r.content or b"") != PICTURE]
    if not picture:
        bad.append("an accepted claim on a script that was photographed "
                   "queued no photograph, so the funder still only ever gets "
                   "our own copy of what was prescribed")
    if not copies:
        bad.append("the generated claim copy stopped being queued, which is a "
                   "second change to a live claim path and was not the one "
                   "asked for")
    for row in rows:
        if (row.transaction_id or "") != THEIRS:
            bad.append(f"a queued document carries {row.transaction_id!r} "
                       "rather than the funder's own transaction number, so "
                       "their platform will answer 'no claim found'")
        if row.claim_id != claim.id:
            bad.append("a queued document is not tied to the claim it is for")
        if row.state == "unsendable":
            bad.append(f"a queued document was refused on the way in: "
                       f"{row.last_error}")
    if picture and not (picture[0].file_name or "").strip():
        bad.append("the photograph was queued with no file name")

    # ------------------------------------------------------------------
    # 2. A REJECTED CLAIM SENDS NOTHING AT ALL. A refused claim must not put
    #    a patient's prescription on somebody else's platform.
    # ------------------------------------------------------------------
    sale2, claim2, _, _ = a_dispensing(db, shop_id, photographed=True,
                                       status="rejected")
    refused = queued(sale2, claim2, status="rejected")
    if refused:
        bad.append(f"a rejected claim queued {len(refused)} document(s), "
                   "including a patient's photographed prescription")

    # ------------------------------------------------------------------
    # 3. AND A SCRIPT WITH NO PHOTOGRAPH STILL FILES EXACTLY AS IT DID.
    #    Every claim raised before this feature existed is this case.
    # ------------------------------------------------------------------
    sale3, claim3, _, _ = a_dispensing(db, shop_id, photographed=False,
                                       status="approved")
    plain = queued(sale3, claim3, status="approved")
    if len(plain) != 1:
        bad.append(f"a claim on a script with no photograph queued "
                   f"{len(plain)} document(s) rather than just the claim copy")
    if any((r.content or b"") == PICTURE for r in plain):
        bad.append("a claim on a script with no photograph queued another "
                   "script's photograph")

    # ------------------------------------------------------------------
    # 4. THE ORDER, WHICH IS THE WHOLE OF WHETHER THIS FEATURE WORKS.
    #
    # Everything above handed `_documents` a capture that was ALREADY filed
    # against the script, and on that fixture the feature passed from the day
    # it was written. The running product never did that: the console filed
    # the photograph in a POST of its own AFTER the dispensing came back, and
    # the claim is raised inside the dispensing. So the lookup ran against an
    # unfiled capture every single time and the funder kept receiving nothing
    # but the claim copy - the exact gap this was built to close, with four
    # green guards over it.
    #
    # This section runs the two orders against each other on the state a real
    # dispensing is in, so a regression to the old one fails here rather than
    # in a funder's reversal months later.
    # ------------------------------------------------------------------
    sale4, claim4, shot4, script4 = a_dispensing(
        db, shop_id, photographed=True, status="approved", prelinked=False)
    before_filing = queued(sale4, claim4, status="approved")
    if any((r.content or b"") == PICTURE for r in before_filing):
        bad.append("a claim raised before the photograph was filed against "
                   "the script queued the photograph anyway, so this guard "
                   "can no longer tell the two orders apart and proves "
                   "nothing about either")
    with tenancy.unscoped():
        tenancy.set_current_pharmacy(shop_id)
        prescription_capture.used_on(db, shot4, script4.id)
    after_filing = queued(sale4, claim4, status="approved")
    if not any((r.content or b"") == PICTURE for r in after_filing):
        bad.append("filing the photograph against the script did not make it "
                   "reachable from the claim, so no ordering in the "
                   "dispensing can send it")

    # And the dispensing has to carry the capture, which is the only way the
    # filing can happen before the claim: the console cannot be early enough
    # from outside the request.
    body = (ROOT / "backend" / "app" / "schemas.py").read_text(encoding="utf-8")
    opens = body.find("class DispenseRequest")
    ends = body.find(chr(10) + "class ", opens + 10)
    request = body[opens:ends] if opens != -1 else ""
    if "capture_id:" not in request:
        bad.append("the dispense request no longer carries `capture_id`, so "
                   "the photograph can only be filed after the claim has "
                   "already been answered")
    handler = (ROOT / "backend" / "app" / "routers"
               / "prescriptions_router.py").read_text(encoding="utf-8")
    files_it = handler.find("prescription_capture.used_on")
    # NOT `submit_claim(db`: the first argument is formatting, and this
    # guard went red for a call that had only been wrapped onto two lines.
    # What it is checking is the ORDER of two statements, so it anchors on
    # the call and not on how its arguments are laid out.
    claims_it = handler.find("claims_engine.submit_claim(")
    if files_it == -1:
        bad.append("the dispensing no longer files the photograph against "
                   "the script at all")
    elif claims_it == -1:
        bad.append("the dispensing no longer raises a claim where this guard "
                   "can see it, so the order cannot be checked")
    elif files_it > claims_it:
        bad.append("the dispensing files the photograph AFTER it raises the "
                   "claim, which is the fault this section exists for: the "
                   "funder gets the claim copy and never the script")
    console = (ROOT / "frontend" / "src" / "pages"
               / "Dispense.tsx").read_text(encoding="utf-8")
    if "capture_id:" not in console:
        bad.append("the console does not send the photograph with the "
                   "dispensing, so the server has nothing to file before it "
                   "raises the claim")

    # ------------------------------------------------------------------
    # PUTTING THE PICTURE AWAY IS NOT CHANGING YOUR MIND ABOUT THE PAPER.
    #
    # The strip's button meant two different things under one label. On a
    # reading nobody accepted it is "Ignore it" and the capture is thrown
    # away, which is right. On a reading whose lines are ALREADY ON THE
    # SCRIPT it reads "Put it away", and it used to clear `shot` - after
    # which the dispensing sent `capture_id: null`, the server filed
    # nothing, and the funder received the generated claim copy alone. One
    # tap, no warning, and the only sign of it is a refused claim weeks
    # later with no prescription behind it.
    sent = console[console.find("capture_id:"):][:320]
    if "shotTaken" not in sent:
        bad.append("the dispensing takes the photograph from the strip that "
                   "is on screen rather than from the reading that was "
                   "accepted, so putting the picture away drops the "
                   "prescription from the claim")
    away = console.find("discardTheShot(")
    if away == -1:
        bad.append("the strip no longer has a way to put the photograph "
                   "away, so this section cannot check what it does")
    elif "discardTheShot(keep: boolean)" not in console:
        bad.append("putting the photograph away and throwing it away are "
                   "the same call again: a reading whose lines are on the "
                   "script must be hidden, never discarded")

    return bad


def report() -> int:
    bad = faults()
    if not bad:
        print("ok  an accepted claim on a photographed script queues the "
              "photograph as well as the claim copy, both under the funder's "
              "own transaction number; a rejected claim queues nothing; a "
              "script with no photograph files exactly as it always did; and "
              "the photograph is filed against the script BEFORE the claim is "
              "raised, which is the only order in which any of it works")
        return 0
    print(f"\nFAIL  {len(bad)} thing(s) about what the funder is sent\n")
    for line in bad:
        print("  " + line)
    return 1


def plant() -> int:
    """Go back to queueing only the claim copy.

    Which is what the product did for its whole life, and the reason it looks
    harmless is the reason it was never noticed: claims file, documents queue,
    every screen is green, and the thing that is missing is a file nobody goes
    looking for until a funder reverses a payment months later.
    """
    target = ROOT / "backend" / "app" / "services" / "claim_switch.py"
    src = target.read_text(encoding="utf-8")
    anchor = ("    paper = _queue_the_real_prescription(db, sale, claim, "
              "funder, adapter,\n"
              "                                         result, transaction)")
    if anchor not in src:
        print("FAIL  could not plant: `_documents` no longer queues the "
              "photograph where this guard expects, so plant mode is testing "
              "nothing")
        return 1
    broken = src.replace(anchor, "    paper = {}", 1)
    target.write_text(broken, encoding="utf-8")
    try:
        import subprocess
        done = subprocess.run(
            [sys.executable, "-E", str(Path(__file__).resolve())],
            capture_output=True, text=True, cwd=str(ROOT / "backend"),
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        caught = done.returncode != 0
        said = (done.stdout or "") + (done.stderr or "")
    finally:
        target.write_text(src, encoding="utf-8")
    if not caught:
        print("FAIL  the planted fault went unreported")
        print(said[-1500:])
        return 1
    print("ok  planted fault caught: only the generated claim copy was "
          "queued and the doctor's own writing never left the pharmacy")
    return _plant_the_order()


def _plant_the_order() -> int:
    """And the fault that actually shipped: the right code, too late.

    `capture_id` taken back out of the dispense request puts the product
    exactly where it was - the photograph filed by the console after the
    dispensing returns, and the claim already answered by then. Nothing
    errors, nothing logs, and every screen says the paper is on the script.
    """
    target = ROOT / "backend" / "app" / "schemas.py"
    src = target.read_text(encoding="utf-8")
    anchor = "    capture_id: Optional[int] = None"
    if anchor not in src:
        print("FAIL  could not plant the ordering fault: the dispense request "
              "does not carry `capture_id` where this expects it")
        return 1
    broken = src.replace(anchor, "    # the field, removed by the plant", 1)
    target.write_text(broken, encoding="utf-8")
    try:
        import subprocess
        done = subprocess.run(
            [sys.executable, "-E", str(Path(__file__).resolve())],
            capture_output=True, text=True, cwd=str(ROOT / "backend"),
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        caught = done.returncode != 0
        said = (done.stdout or "") + (done.stderr or "")
    finally:
        target.write_text(src, encoding="utf-8")
    if caught:
        print("ok  planted fault caught: the photograph was filed against the "
              "script only after the claim had already been answered")
        return 0
    print("FAIL  the planted ordering fault went unreported, which is the "
          "fault that shipped")
    print(said[-1500:])
    return 1


if __name__ == "__main__":
    raise SystemExit(plant() if "--plant" in sys.argv else report())
