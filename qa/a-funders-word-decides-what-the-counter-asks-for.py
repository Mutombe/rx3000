# -*- coding: utf-8 -*-
"""What a funder says on the telephone reaches the counter, and only there.

THE CASE, FROM A REAL SCRIPT

RX261100295, Catherine Mtetwa, First Mutual Health. ENCICARB 500MG/10ML INJ,
two of them, USD 54.00 claimed. The claim is WITH THE FUNDER - sent, and not
answered - so `claims_engine` leaves `patient_liable` at the whole bill and
the counter is asked for 54.00.

That default is right. Nobody has promised anything, and a patient who walks
out having paid nothing against a claim that is later refused is a debt the
pharmacy cannot collect.

Then somebody telephones First Mutual and is told: we are paying 44, the
shortfall is 10. That decides what the patient hands over. It is known at the
counter, with the patient standing there - and there was nowhere to put it.

WHY NOT THROUGH THE ROUNDING, WHICH IS WHERE IT WAS ASKED FOR

The only lever on the till's figure was `sale.rounding`, and it is bounded by
`till.rounding_limit` - a dollar by default. 54 down to 10 is a move of 44,
which it refuses in words, and it is right to: `rounding.py` says a rounding
that is not bounded is "a discount with no ceiling and no second person". Put
through it anyway, a 44 rounding would sit in the rounding account in the
ledger, and the claim would still say the patient owes 54 - so the remittance
matching and the short-payment screens would compare the funder's payment
against the wrong figure.

So it is recorded as what it is: an answer about the CLAIM. `patient_liable`
becomes what the funder said, and `till.owed_on` - the one subtraction the
awaiting-payment list, the till call and the settlement all read - produces
the counter's figure by itself.

WHAT THIS HOLDS

  1. before anybody rings, the counter is asked for the whole bill
  2. after the funder's word is recorded, it is asked for the shortfall
  3. the sale's own total, and what the funder was ASKED for, do not move -
     this is not a discount and not a smaller claim
  4. the claim stays with the funder, because a telephone call is not a
     remittance and the money has not arrived
  5. it is on the trail as something a PERSON said, which is the distinction
     a dispute turns on
  6. and a shortfall larger than the bill is refused

    python -E qa/a-funders-word-decides-what-the-counter-asks-for.py
    python -E qa/a-funders-word-decides-what-the-counter-asks-for.py --plant
"""
import logging
import re
import os
import shutil
import subprocess
import sys
import warnings
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parents[1]
POS = ROOT / "backend" / "app" / "routers" / "pos_router.py"
TILL = ROOT / "backend" / "app" / "services" / "till.py"
SCRATCH = Path(os.environ.get("TEMP", ".")) / "rx5000-funder-said-guard"

findings: list[str] = []


def report(ok: bool, said: str) -> None:
    print(f"  {'ok  ' if ok else 'FAIL'}  {said}")
    if not ok:
        findings.append(said)


def sweep() -> None:
    print("A funder's word decides what the counter asks for")
    logging.disable(logging.WARNING)
    warnings.filterwarnings("ignore")

    # ---- 0. the panel is offered on the STATUS, not on the figure -------
    #
    # Read off the till's source because it is a rendering decision, and it
    # is the one that locked somebody out of their own correction.
    page = (ROOT / "frontend" / "src" / "pages" / "POS.tsx").read_text(
        encoding="utf-8", errors="replace")
    gate = re.search(r"unanswered=\{([^}]*)\}", page)
    on = gate.group(1) if gate else ""
    report('status === "submitted"' in on,
           "the dialog offers the panel while the claim is `submitted`, "
           "which is what still-with-the-funder means")
    # THE TWO SIDES ADD UP TO THE BILL, NOT TO WHAT IS LEFT OF IT.
    #
    # `exact` is the remainder - what the till is still owed - and it equals
    # the bill only until somebody records an answer. Working the funder's
    # side out from it meant that reopening a 54.00 sale which had been
    # recorded wrongly as 44.00 to the patient offered to put the funder on
    # 34.00: the mistake made itself worse every time somebody corrected it,
    # and the server, which uses `sale.total`, would then have disagreed
    # with what the screen said it was sending.
    # ---- the two dead controls -----------------------------------------
    #
    # Both were the same failure: a control refusing without saying so. A
    # counter cannot tell a disabled button from a broken product.
    dlg = (ROOT / "frontend" / "src" / "components"
           / "RoundToTill.tsx").read_text(encoding="utf-8")
    report('typed.trim() === ""' in dlg,
           "an empty rounding box means the exact figure and not zero, so "
           "clearing it does not kill the button it sits above")
    report("const unsent = canRecord" in dlg
           and "{unsent ? (" in dlg,
           "figures typed into the funder panel and not yet sent are "
           "recorded by the button underneath them, not discarded by it")

    report("billTotal={roundingSale.total}" in page,
           "the dialog is given the whole bill, so the funder's side is "
           "worked out from the sale and not from whatever is left on it")
    report("amount_approved" not in on,
           "and not on whether a figure has been recorded - recording one "
           "sets that figure, so keying on it hides the panel from the "
           "person correcting a mistake")

    SCRATCH.mkdir(parents=True, exist_ok=True)
    db_file = SCRATCH / "funder.db"
    shutil.copyfile(ROOT / "backend" / "rx5000.db", db_file)
    os.environ["DATABASE_URL"] = f"sqlite:///{db_file.as_posix()}"
    sys.path.insert(0, str(ROOT / "backend"))

    from fastapi.testclient import TestClient
    from app import auth, branch_scope, models, tenancy
    from app.database import SessionLocal
    from app.main import app
    from app.services import claim_trail, till

    password = "profile-only-not-a-real-password"
    db = SessionLocal()
    with tenancy.unscoped(), branch_scope.every_branch():
        user = db.query(models.User).filter(
            models.User.username == "admin").first()
        user.password_hash = auth.hash_password(password)

        # A SALE STILL OWED, WITH A CLAIM NOBODY HAS ANSWERED - the shape in
        # the photograph. Built rather than hunted for, because the fixture
        # must be this exact state and the dev data may not hold one.
        sale = (db.query(models.Sale)
                  .filter(models.Sale.status.in_(till.STILL_OWED),
                          models.Sale.total > 20)
                  .order_by(models.Sale.id.desc()).first())
        if sale is None:
            report(False, "no sale is still owed in this data: cannot run")
            return
        claim = getattr(sale, "claim", None)
        if claim is None:
            patient = db.get(models.Patient, sale.patient_id) \
                if sale.patient_id else None
            aid = db.query(models.MedicalAid).first()
            if patient is None or aid is None:
                report(False, "no patient or scheme to build a claim on")
                return
            claim = models.Claim(
                claim_number="CLM-GUARD-1", sale_id=sale.id,
                patient_id=patient.id, medical_aid_id=aid.id,
                amount_claimed=sale.total, amount_approved=0.0,
                patient_liable=sale.total, status="submitted")
            db.add(claim)
        claim.status = "submitted"
        claim.amount_approved = 0.0
        claim.patient_liable = round(float(sale.total), 2)
        sale.rounding = 0.0
        db.commit()
        db.refresh(sale)

        whole = round(float(sale.total), 2)
        asked_before = round(float(claim.amount_claimed or 0.0), 2)
        sale_id = sale.id

        # ---- 1. unanswered: the counter is asked for all of it ---------
        report(abs(till.owed_on(sale, 0.0) - whole) < 0.011,
               f"with the claim unanswered the counter is asked for the "
               f"whole {whole:.2f}, because nobody has promised anything")
    db.close()

    client = TestClient(app)
    token = client.post("/api/auth/login", json={
        "username": "admin", "password": password}).json()["access_token"]
    head = {"Authorization": f"Bearer {token}"}

    shortfall = round(min(10.0, whole / 2), 2)
    done = client.post(f"/api/pos/sales/{sale_id}/funder-said", headers=head,
                       json={"shortfall": shortfall,
                             "note": "Spoke to their call centre."})
    report(done.status_code == 200,
           f"the funder's word is accepted (HTTP {done.status_code})")

    db = SessionLocal()
    with tenancy.unscoped(), branch_scope.every_branch():
        sale = db.get(models.Sale, sale_id)
        claim = sale.claim

        # ---- 2. the counter is now asked for the shortfall -------------
        now = till.owed_on(sale, 0.0)
        report(abs(now - shortfall) < 0.011,
               f"and the counter is now asked for {now:.2f}, the shortfall "
               f"the funder named - not {whole:.2f}")

        # ---- 3. nothing else moved -------------------------------------
        report(abs(round(float(sale.total), 2) - whole) < 0.011,
               f"the sale is still worth {whole:.2f}: this is an answer "
               f"about the claim, not a discount on the medicine")
        report(abs(round(float(claim.amount_claimed or 0), 2)
                   - asked_before) < 0.011,
               f"and the funder is still asked for {asked_before:.2f}, "
               f"because what they were asked for is not what they said")
        # AND THE FUNDER'S OWN SIDE SAYS WHAT THEY SAID. Left at nothing it
        # would read as a funder who approved nothing, while the counter
        # collected as though they had approved the rest - and the remittance
        # would then be matched against a zero.
        approved = round(float(claim.amount_approved or 0.0), 2)
        report(abs(approved - round(whole - shortfall, 2)) < 0.011,
               f"the claim says the funder is paying {approved:.2f}, which "
               f"is the rest of the bill and what the advice will be matched "
               f"against")
        report(abs(float(sale.rounding or 0.0)) < 0.005,
               "and it did not go through the rounding, which is bounded by "
               "the pharmacy's limit and would have refused it")

        # ---- 4. still with the funder ----------------------------------
        report(claim.status == "submitted",
               f"the claim is still with the funder ({claim.status}): a "
               f"telephone call is not a remittance and no money has arrived")

        # ---- 5. and the trail says a person said it --------------------
        events = [e for e in claim_trail.trail(db, claim.id)
                  if e.get("what") == "funder_said"]
        report(bool(events), "it is on the claim's trail")
        report(bool(events) and events[-1].get("source") == "person",
               "recorded as something a PERSON was told, not as the switch "
               "answering - which is the distinction a dispute turns on")

        # ---- 6a. AND IT CAN BE PUT RIGHT ------------------------------
        #
        # The two figures were got the wrong way round on the first day this
        # shipped - 44 typed as the patient's share and 10 as the funder's -
        # and the correction has to be the same action again. It was not: the
        # dialog only offered this while `amount_approved` was nothing, and
        # recording an answer SETS `amount_approved`, so the one person who
        # needed to correct it was the one person who could no longer see the
        # panel. The claim's STATUS is what means "still with the funder",
        # and it does not move when somebody records what they were told.
        report(claim.status == "submitted",
               "after an answer is recorded the claim is still `submitted`, "
               "so the panel that records it is still offered and a figure "
               "put in the wrong way round can be put right")
        swapped = round(whole - shortfall, 2)
        client.post(f"/api/pos/sales/{sale_id}/funder-said", headers=head,
                    json={"shortfall": swapped, "note": "the wrong way round"})
        client.post(f"/api/pos/sales/{sale_id}/funder-said", headers=head,
                    json={"shortfall": shortfall, "note": "corrected"})
        db.expire_all()
        sale = db.get(models.Sale, sale_id)
        fixed = till.owed_on(sale, 0.0)
        report(abs(fixed - shortfall) < 0.011,
               f"and recording it again replaces the wrong figure outright: "
               f"the counter is asked for {fixed:.2f}, not {swapped:.2f}")

        # ---- 6. and a shortfall over the bill is refused ---------------
        refused = client.post(f"/api/pos/sales/{sale_id}/funder-said",
                              headers=head,
                              json={"shortfall": round(whole + 25, 2)})
        report(refused.status_code == 400,
               f"a shortfall larger than the bill is refused "
               f"(HTTP {refused.status_code})")
        db.rollback()
    db.close()


PLANTS = [
    (POS,
     "    claim.patient_liable = owed",
     "    sale.rounding = owed - whole",
     "the funder's word is put through the rounding instead, where it is a "
     "44 'rounding' in the ledger and leaves the claim saying the patient "
     "owes the whole bill"),
    (ROOT / "frontend" / "src" / "components" / "RoundToTill.tsx",
     'const chosen = typed.trim() === "" ? to2(exact) : Number(typed);',
     "const chosen = Number(typed);",
     "an empty rounding box reads as a zero, so clearing it asks to send "
     "nothing to the till and silently disables the button"),
    (ROOT / "frontend" / "src" / "components" / "RoundToTill.tsx",
     "  const unsent = canRecord",
     "  const unsent = false && canRecord",
     "the button under the funder's two figures goes back to discarding "
     "them and asking the patient for the whole bill"),
    (ROOT / "frontend" / "src" / "pages" / "POS.tsx",
     "billTotal={roundingSale.total}",
     "billTotal={undefined}",
     "the funder's side is worked out from what is LEFT on the bill, so a "
     "figure recorded the wrong way round gets worse every time somebody "
     "tries to correct it"),
    (ROOT / "frontend" / "src" / "pages" / "POS.tsx",
     'unanswered={roundingSale.claim?.status === "submitted"}',
     'unanswered={(roundingSale.claim?.amount_approved || 0) < 0.005}',
     "the panel hides itself the moment an answer is recorded, so the one "
     "person who needs to correct a figure cannot reach it"),
    (POS,
     "    rest = round(max(0.0, whole - owed), 2)",
     "    rest = 0.0",
     "the funder's side is left at nothing, so the claim says they approved "
     "nothing while the counter collects as though they had"),
    (POS,
     "    claim_trail.record(\n        db, claim.id, \"funder_said\"",
     "    _skip = lambda *a, **k: None\n    _skip(\n        db, claim.id, \"x\"",
     "nothing is written to the trail, so what the counter collected rests "
     "on a telephone call nobody recorded"),
]


def plant() -> int:
    bad = 0
    for path, anchor, broken, says in PLANTS:
        original = path.read_bytes()
        text = original.decode("utf-8").replace("\r\n", "\n")
        if text.count(anchor) != 1:
            print(f"  PLANT  {says}: the anchor appears "
                  f"{text.count(anchor)} times, cannot plant")
            bad += 1
            continue
        path.write_text(text.replace(anchor, broken, 1), encoding="utf-8")
        try:
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            env.pop("DATABASE_URL", None)
            done = subprocess.run(
                [sys.executable, "-E", str(Path(__file__).resolve())],
                capture_output=True, text=True, env=env, cwd=str(ROOT))
            caught = done.returncode != 0
        finally:
            path.write_bytes(original)
        print(f"  {'bites ' if caught else 'MISSED'}  {says}")
        if not caught:
            bad += 1
    return bad


if __name__ == "__main__":
    if "--plant" in sys.argv:
        print("Planting each fault and checking the guard bites")
        raise SystemExit(1 if plant() else 0)
    sweep()
    if findings:
        print(f"\n{len(findings)} finding(s)")
        raise SystemExit(1)
    print("\nclean")
