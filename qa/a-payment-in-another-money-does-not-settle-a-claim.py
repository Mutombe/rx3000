"""A funder's payment settles a claim only if it is in the claim's own money.

WHY THIS GUARD EXISTS

NH263 register the same scheme once per currency and their claim request
carries NO currency field: the fund code alone decides what a claim settles
in. So a funder paying a ZiG fund pays ZiG, and the figure they quote back is
OUR OWN NUMBER in THEIR money. A claim raised as USD 45.00 and settled as
ZWG 45.00 arrives on the advice as claimed 45.00, paid 45.00.

There is nothing in the arithmetic to see. No ratio, no shortfall, no
variance. `era.classify` reads the figures and says `matched` - paid in full
- for a payment worth a dollar twenty-nine against a forty-five dollar
script. Only the currencies differ, so only the currencies can say.

AND THE GUARD THAT EXISTED FOR THIS WAS DISARMED BY ITS OWN DEFAULT.

`era.import_advice` had the right instinct and the wrong test:

    same_money = (not theirs) or (not ours) or theirs == ours

An advice that stated no currency therefore MATCHED EVERY CLAIM. And five
places asserted a currency about documents nobody had read one out of -
`Remittance.currency_code` defaulted "USD", `schemas.RemittanceImport` and
`RemittanceCsvImport` defaulted "USD", the spreadsheet route passed
`sheet.currency or "USD"`, and the PDF route - the path these actually
arrive on, per `advice_pdf`'s own docstring, "a PDF on WhatsApp" - passed no
currency at all.

So the one guarded boundary in the system was crossed silently by the only
route that is really used.

WHAT A FAILURE COSTS. The claim is credited in the wrong money, so
`claim_receivables` reports a shortfall as collected and nobody chases it;
or the line reads as a refusal and the patient is billed for medicine the
scheme did settle. One loses the money, the other loses the patient too.

    python -E qa/a-payment-in-another-money-does-not-settle-a-claim.py
    python -E qa/a-payment-in-another-money-does-not-settle-a-claim.py --plant
"""
import io
import os
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")


def _the_world():
    """A scheme, a patient and the means to make claims and advices.

    Built against the local database and rolled back, because this is a
    question about a rule and not about any pharmacy's books.
    """
    from datetime import date, datetime

    from app import branch_scope, tenancy
    from app.database import SessionLocal
    from app.models import Claim, MedicalAid, Patient, Sale
    from app.services import era
    from app.tenancy import set_current_pharmacy

    set_current_pharmacy(1)
    db = SessionLocal()
    tenancy.stamp(db)
    branch_scope.stamp(db)

    stamp = int(datetime.utcnow().timestamp())
    aid = MedicalAid(name=f"GUARD MONEY {stamp}", scheme_code=f"GM{stamp}",
                     currency_code="USD", active=True)
    db.add(aid)
    db.flush()
    patient = Patient(first_name="GUARD", last_name="MONEY", pharmacy_id=1,
                      medical_aid_id=aid.id, medical_aid_number=f"GM{stamp}")
    db.add(patient)
    db.flush()

    def a_claim(code, asked):
        sale = Sale(sale_number=f"GMS{stamp}{code}{int(asked)}",
                    patient_id=patient.id, pharmacy_id=1, branch_id=1,
                    subtotal=asked, total=asked, status="pending",
                    currency_code="USD")
        db.add(sale)
        db.flush()
        claim = Claim(claim_number=f"GMC{stamp}{code}{int(asked)}",
                      sale_id=sale.id, patient_id=patient.id,
                      medical_aid_id=aid.id, amount_claimed=asked,
                      amount_approved=asked, currency_code=code,
                      status="approved", submitted_at=datetime.utcnow())
        db.add(claim)
        db.flush()
        return claim

    def an_advice(money, claim, paid):
        return era.import_advice(
            db, funder_id="NX_GUARD",
            remittance_number=f"GUARD-{money or 'NONE'}-{stamp}-{int(paid)}",
            payment_date=date.today(), currency_code=money,
            lines=[{"line_number": 1, "claim_reference": claim.claim_number,
                    "policy_number": patient.medical_aid_number,
                    "amount_claimed": claim.amount_claimed,
                    "amount_allowed": paid, "amount_paid": paid,
                    "reason_code": "PAID"}], source="upload")

    return db, era, a_claim, an_advice


def faults() -> list[str]:
    said: list[str] = []
    db, era, a_claim, an_advice = _the_world()
    try:
        # ---- A ZiG PAYMENT DOES NOT SETTLE A DOLLAR CLAIM --------------
        usd = a_claim("USD", 45.0)
        zwg = an_advice("ZWG", usd, 45.0)
        db.refresh(usd)
        line = zwg.lines[0]
        if (usd.settled_amount or 0.0) != 0.0:
            said.append(
                f"A ZiG payment settled a claim held in USD: the claim now "
                f"reads {usd.settled_amount} settled against 45.00 claimed, "
                f"so a shortfall of about 43.71 is reported as collected.")
        if line.status != "wrong_money":
            said.append(
                f"A payment in another money is filed as {line.status!r}. "
                f"The figures agree because the funder quotes our own number "
                f"back in their currency, so only the currency can say, and "
                f"nothing downstream can tell this from a claim paid in full.")
        if abs((line.variance or 0.0) - 45.0) > 0.01:
            said.append(
                f"The line owes {line.variance} in the claim's own money, "
                f"but nothing has been recovered in USD at all. A variance "
                f"of nought is the sentence 'this claim is fully paid'.")
        if abs((line.amount_as_advised or 0.0) - 45.0) > 0.01:
            said.append(
                "The funder's own figure was not kept in `amount_as_advised`. "
                "They will quote it back, and a reconciliation that cannot "
                "produce it has lost the argument before it starts.")
        reason = line.reason or ""
        if "ZWG" not in reason or "USD" not in reason:
            said.append(
                f"The line does not name both monies: {reason[:80]!r}. The "
                f"figures cannot say it, so the words have to.")

        # ---- AND NEITHER DOES AN ADVICE THAT STATES NO CURRENCY --------
        #
        # THE ONE THAT WAS ACTUALLY HAPPENING. The PDF route passed no
        # currency, `import_advice` defaulted to USD, and a ZiG advice then
        # agreed with every dollar claim it touched.
        quiet = a_claim("USD", 30.0)
        blank = an_advice("", quiet, 30.0)
        db.refresh(quiet)
        blank_line = blank.lines[0]
        if (quiet.settled_amount or 0.0) != 0.0:
            said.append(
                f"An advice that states NO currency settled a dollar claim "
                f"({quiet.settled_amount}). An unstated currency is a "
                f"question, not evidence that the monies match - and it is "
                f"the usual case, because the PDF route reads no currency.")
        if blank_line.status != "wrong_money":
            said.append(
                f"An advice with no stated currency is filed as "
                f"{blank_line.status!r} rather than held for somebody to say "
                f"which money it is in.")

        # ---- THE ORDINARY DAY MUST STILL WORK --------------------------
        #
        # Without this the guard is satisfied by a rule that settles nothing
        # ever, which would be a worse product and an easier guard.
        same = a_claim("USD", 20.0)
        good = an_advice("USD", same, 20.0)
        db.refresh(same)
        if abs((same.settled_amount or 0.0) - 20.0) > 0.01:
            said.append(
                f"A dollar payment on a dollar claim did NOT settle it "
                f"({same.settled_amount}). The rule has stopped the ordinary "
                f"day, not just the dangerous one.")
        if good.lines[0].status != "matched":
            said.append(
                f"A payment in the claim's own money reads as "
                f"{good.lines[0].status!r} rather than paid in full.")

        # ---- IT IS NOT A SHORTFALL, AND NOT A PATIENT'S BILL -----------
        for action in ("bill_patient", "write_off"):
            try:
                era.resolve_line(db, line, action)
                said.append(
                    f"A claim the funder SETTLED in another money can be "
                    f"{action!r}. Billing it charges the patient for medicine "
                    f"the scheme paid for; writing it off gives away money "
                    f"already received.")
            except era.RemittanceError:
                pass

        read = era.reconcile(db, zwg)
        if read.get("shortfall"):
            said.append(
                f"A payment in another money is counted in the shortfall "
                f"({read.get('shortfall')}). The funder has not refused it.")
        if read.get("outstanding"):
            said.append(
                f"It is counted as outstanding ({read.get('outstanding')}), "
                f"which puts it in the queue a pharmacy chases patients from.")
        if any(r.get("reason_code") == "PAID" for r in read.get("by_reason") or []):
            said.append(
                "A payment in another money is listed under 'Why they held "
                "money back' as PAID, paid in full. They held nothing back, "
                "and that table's amounts are variances in the advice's "
                "currency while this line's is in the claim's - so the words "
                "and the figure are both wrong.")
        if not read.get("wrong_money_says"):
            said.append(
                "The reading says nothing about it. A line that is neither "
                "paid nor refused and that no screen mentions is money lost "
                "quietly.")
        if line.id in [l.id for l in era.outstanding_lines(db)]:
            said.append(
                "It appears in the open-shortfall queue, which is the list "
                "whose lines get billed or written off.")
    finally:
        db.rollback()
        db.close()
    return said


#: Each plant breaks one of the rules above in the way it was really broken,
#: and the guard must say so. Per `a-plant-needs-a-fresh-process`, the
#: re-check runs in a subprocess with bytecode writing off - a module this
#: process has already imported cannot be rewritten underneath itself.
PLANTS = [
    # THE ORIGINAL FAULT, EXACTLY: an unstated currency reads as agreement.
    # It is one plant because the rule is now in one function; while the
    # comparison was written out at each call site, breaking either left the
    # other holding the line and no single plant could show the bug.
    ("backend/app/services/era.py",
     "    return bool(theirs) and bool(ours) and theirs == ours",
     "    return (not theirs) or (not ours) or theirs == ours",
     "an unstated currency counts as agreement",
     "An advice that states NO currency settled"),
    ("backend/app/services/era.py",
     "        if claim is not None and paid > 0 and the_same_money(theirs, ours):",
     "        if claim is not None and paid > 0:",
     "any payment settles the claim",
     "settled a claim held in USD"),
    ("backend/app/services/era.py",
     '            status = "wrong_money"',
     '            status = status',
     "the line is not marked wrong_money",
     "is filed as 'matched'"),
    ("backend/app/services/era.py",
     '            variance=(round(claimed, 2) if status == "wrong_money"',
     '            variance=(round(claimed - paid, 2) if status == "wrong_money"',
     "the line reports nothing owed",
     "is the sentence 'this claim is fully paid'"),
    ("backend/app/services/era.py",
     '    if line.status == "wrong_money" and action in ("bill_patient", "write_off"):',
     '    if False:',
     "a settled claim can be billed to the patient",
     "can be 'bill_patient'"),
    ("backend/app/services/era.py",
     '        if line.status in ("matched", "overpaid", "wrong_money"):',
     '        if line.status in ("matched", "overpaid"):',
     "it is listed under money they held back",
     "as PAID, paid in full"),
    ("backend/app/routers/claiming_router.py",
     "            currency_code=advice.currency,",
     '            currency_code="USD",',
     "the PDF route asserts dollars again",
     "ok  a payment in another money"),
]


def plant() -> int:
    bad = 0
    for rel, find, hurt_with, label, must_say in PLANTS:
        path = ROOT / rel
        original = io.open(path, encoding="utf-8", newline="").read()
        if original.count(find) != 1:
            print(f"{label:<48} COULD NOT PLANT")
            bad += 1
            continue
        io.open(path, "w", encoding="utf-8", newline="").write(
            original.replace(find, hurt_with))
        try:
            out = subprocess.run(
                [sys.executable, "-E", str(pathlib.Path(__file__).resolve())],
                capture_output=True, text=True, cwd=str(ROOT),
                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
            seen = must_say in (out.stdout + out.stderr)
            print(f"{label:<48} {'seen' if seen else 'MISSED'}")
            bad += 0 if seen else 1
        finally:
            io.open(path, "w", encoding="utf-8", newline="").write(original)
    return 1 if bad else 0


if __name__ == "__main__":
    if "--plant" in sys.argv:
        raise SystemExit(plant())
    found = faults()
    for line in found:
        print(" - " + line)
    if not found:
        print("ok  a payment in another money does not settle a claim, is "
              "not a shortfall, and cannot be billed to a patient")
    raise SystemExit(1 if found else 0)
