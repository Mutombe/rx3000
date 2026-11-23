# -*- coding: utf-8 -*-
"""A refused claim can be corrected and sent again, and when it cannot the
sentence says why in a way somebody can act on.

WHAT THE COUNTER REPORTED, AND WHAT WAS ACTUALLY HAPPENING

"Why are we refusing to let the user make a claim for the same medicine and
patient that they just claimed for a minute ago but was rejected... they were
coping to this by trying to reverse the rejected claim and start again, but
the reversal was rejected too."

Measured on the live estate rather than reasoned about. Of 89 rejected claims,
every one offers Send again - `STILL_THEIRS` leaves `rejected` out on purpose
and says so - and 11 are held by `already_paid_for`. In all 11 the claim
holding them is a LATER one for the same medicine that the funder went on to
PAY: 8 `partial`, 3 `approved`. Not one was held by a claim that had itself
failed.

So the retry had already worked. CLM261100078 was refused by FBC at 11:54 for
not naming the prescriber; CLM261100079 went at 11:56 and FBC paid USD 20.80
of 22.00. What the pharmacist then met, pressing Send again on the old claim,
was:

    Fbc Usd Manual already has RELESTAT EYE DROPS 5ML for this patient today,
    on CLM261100079. A funder refuses the whole claim over one repeat, so
    leave it off and send the rest.

On a one-line claim there is no rest. The advice could not be followed, so it
read as the software refusing a retry, and the way round - reversing the
rejected claim - is refused by the funder, whose memory is of the dispensing
and survives a reversal (`a-dispensing-is-single-use`).

THE THREE THINGS THIS HOLDS

  1. A rejected claim is still correctable. `how_to_correct` says "send" and
     `already_paid_for` does not hold it just for having been refused.
  2. Where every line asked for is already on a claim the funder PAID, the
     sentence says it was already sent again, names the money, and names the
     claim to work from. It does not offer advice that cannot be followed.
  3. Where only SOME lines repeat, the original advice stands, because that
     is the case it was written for and the one where it works.

    python -E qa/a-rejection-is-not-a-dead-end.py
    python -E qa/a-rejection-is-not-a-dead-end.py --plant
"""
import os
import pathlib
import subprocess
import sys
import tempfile
from datetime import datetime

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRATCH = pathlib.Path(tempfile.gettempdir()) / "rx-rejection-retry.db"
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
sys.path.insert(0, str(ROOT / "backend"))

if SCRATCH.exists():
    SCRATCH.unlink()

from app import branch_scope, models, tenancy               # noqa: E402
from app.database import Base, SessionLocal, engine         # noqa: E402
from app.services import (claim_capture, claim_switch,          # noqa: E402
                          claim_trail, claims_engine, gateway)

Base.metadata.create_all(engine)

#: A switch this build really has an adapter for. `route` refuses a fund whose
#: switch has no adapter and refuses the simulator, and `already_paid_for`
#: returns "" the moment the route is unusable - so a fixture without a real
#: switch would make every case pass by never running the rule at all.
REAL_SWITCH = next((s for s in gateway.ADAPTERS
                    if s and s.upper() != "SIMULATOR"), "")

_NTH = 0


def build(*, second_status="partial", second_approved=20.80,
          second_lines=1, first_lines=1):
    """One patient, two claims on two sales, the second raised after the first.

    THE SECOND CLAIM IS THE PHARMACIST'S RETRY. That is what the live data
    is: a refusal at 11:54 and a fresh dispensing at 11:56, each on its own
    sale, because that is how somebody gets past a rejection today.

    `first_lines` / `second_lines` let the caller make the overlap total or
    partial, which is the whole difference between the two sentences.
    """
    global _NTH
    _NTH += 1
    n = _NTH
    db = SessionLocal()
    with tenancy.unscoped(), branch_scope.every_branch():
        # EACH CASE GETS THE DATABASE TO ITSELF, or the previous case's claims
        # answer for this one - `_same_lines_today` looks at every claim this
        # patient has today and a leftover would hold a claim that is fine.
        for table in (models.Claim, models.SaleItem, models.Sale,
                      models.Funder, models.Patient, models.MedicalAid,
                      models.Product):
            db.query(table).delete(synchronize_session=False)
        db.flush()

        shop = models.Pharmacy(name=f"Guard Pharmacy {n}")
        db.add(shop)
        db.flush()
        tenancy.stamp(db)
        branch = models.Branch(name="Main", code=f"MAIN{n}",
                               pharmacy_id=shop.id)
        db.add(branch)
        db.flush()
        branch_scope.stamp(db)

        scheme = models.MedicalAid(name="FBC Health Insurance (USD)",
                                   scheme_code=f"FBC{n}",
                                   currency_code="USD", active=True)
        db.add(scheme)
        db.flush()
        db.add(models.Funder(
            funder_id=f"FBC{n}", medical_aid_id=scheme.id,
            name="FBC Health Insurance", switch_id=REAL_SWITCH,
            switch_funder_code="FBC", switch_fund_code=f"FBC-USD-{n}",
            currency_code="USD", active=True))

        patient = models.Patient(
            first_name="Tatenda", last_name="Mwanza",
            medical_aid_id=scheme.id, medical_aid_number="90210441",
            dependent_code="00", pharmacy_id=shop.id)
        db.add(patient)

        drops = models.Product(name="RELESTAT EYE DROPS 5ML",
                               sep_price=22.0, pharmacy_id=shop.id)
        other = models.Product(name="AMLODIPINE 10MG TABS 100S",
                               sep_price=9.0, pharmacy_id=shop.id)
        db.add_all([drops, other])
        db.flush()

        when = datetime.utcnow()

        def a_sale(number, products):
            sale = models.Sale(sale_number=number, pharmacy_id=shop.id,
                               branch_id=branch.id, created_at=when,
                               total=22.0, status="completed")
            db.add(sale)
            db.flush()
            for product in products:
                db.add(models.SaleItem(
                    sale_id=sale.id, product_id=product.id, quantity=1,
                    unit_price=product.sep_price,
                    line_total=product.sep_price,
                    description=product.name))
            db.flush()
            return sale

        first_set = [drops] if first_lines == 1 else [drops, other]
        second_set = [drops] if second_lines == 1 else [drops, other]
        sale_one = a_sale(f"S{n}A", first_set)
        sale_two = a_sale(f"S{n}B", second_set)

        # THE ONE THAT WAS REFUSED.
        refused = models.Claim(
            claim_number=f"CLM{n}0078", sale_id=sale_one.id,
            patient_id=patient.id, medical_aid_id=scheme.id,
            status="rejected", amount_claimed=22.0, amount_approved=0.0,
            currency_code="USD", submitted_at=when, pharmacy_id=shop.id,
            response_message="REJECTED: The claim did not name the "
                             "practitioner who prescribed the medicine.")
        db.add(refused)
        db.flush()
        # THE RETRY, raised after it, which is why its id is higher.
        retry = models.Claim(
            claim_number=f"CLM{n}0079", sale_id=sale_two.id,
            patient_id=patient.id, medical_aid_id=scheme.id,
            status=second_status, amount_claimed=22.0,
            amount_approved=second_approved, currency_code="USD",
            submitted_at=when, pharmacy_id=shop.id)
        db.add(retry)
        db.commit()
        tenancy.set_current_pharmacy(shop.id)
        return db, refused, retry, patient


def faults() -> list[str]:
    found: list[str] = []

    # ---- 1. being refused does not make a claim uncorrectable -------------
    db, refused, _retry, _patient = build(second_status="rejected",
                                          second_approved=0.0)
    with tenancy.unscoped(), branch_scope.every_branch():
        mode = claim_capture.how_to_correct(refused)
        if mode != "send":
            found.append(
                f"a rejected claim reports how_to_correct={mode!r}, so the "
                f"screen offers no way to send it again. Being refused once "
                f"is the ordinary reason a claim is corrected")
        said = claim_switch.already_paid_for(
            db, refused.sale, _patient,
            lines=list(refused.sale.items), being=refused.id)
        if said:
            found.append(
                "a rejected claim is held because an EARLIER attempt was also "
                f"rejected: {said[:90]}. A funder that refused a claim is "
                f"holding nothing, and `STILL_THEIRS` leaves `rejected` out "
                f"for exactly this reason")
    db.close()

    # ---- 2. superseded and paid: say so, do not give advice ---------------
    db, refused, retry, patient = build(second_status="partial",
                                        second_approved=20.80)
    with tenancy.unscoped(), branch_scope.every_branch():
        said = claim_switch.already_paid_for(
            db, refused.sale, patient,
            lines=list(refused.sale.items), being=refused.id)
        if not said:
            found.append(
                "a claim whose retry the funder PAID is not held at all, so "
                "pressing Send again would ask them to pay twice for the "
                "same dispensing")
        else:
            if "leave it off and send the rest" in said:
                found.append(
                    "a one-line claim that has already been superseded and "
                    "paid is told to \"leave it off and send the rest\". "
                    "There is no rest, the advice cannot be followed, and "
                    "this is the sentence the counter read as a refusal of "
                    "their retry")
            if retry.claim_number not in said:
                found.append(
                    "the refusal does not name the claim that superseded this "
                    "one, so the pharmacist is not told where the money went "
                    "or which claim to work from")
            if "20.80" not in said:
                found.append(
                    "the refusal does not say how much the funder paid on the "
                    "retry. The amount is what tells a pharmacist this is "
                    "settled rather than lost")
    db.close()

    # ---- 3. a genuine repeat on a multi-line claim keeps its advice -------
    db, refused, _retry, patient = build(
        second_status="approved", second_approved=9.0,
        first_lines=2, second_lines=1)
    with tenancy.unscoped(), branch_scope.every_branch():
        said = claim_switch.already_paid_for(
            db, refused.sale, patient,
            lines=list(refused.sale.items), being=refused.id)
        if not said:
            found.append(
                "a claim repeating ONE medicine the funder already holds is "
                "not held, which is the fault that lost ZWG 9,966.56 of "
                "MIRENA on CLM261000044")
        elif "leave it off and send the rest" not in said:
            found.append(
                "a claim with a repeated line and other lines that could "
                "still go no longer says to drop the line. That advice works "
                "in this case and is the only way through it")
    db.close()

    # ---- 4. the hold says it can be overruled, and the console hears it ---
    #
    # A hold nobody is told they can pass is a wall. These two strings live on
    # opposite sides of an HTTP boundary and nothing else ties them together,
    # so if they drift the override disappears from the screen while every
    # test of the server keeps passing.
    cue = claim_capture.SEND_ANYWAY_CUE
    if cue not in claim_capture.SEND_ANYWAY:
        found.append(
            f"the overrulable-hold sentence does not contain its own cue "
            f"{cue!r}, so the console cannot recognise the hold it is meant "
            f"to offer a way through")
    console = (ROOT / "frontend" / "src" / "pages" / "Dispense.tsx").read_text(
        encoding="utf-8")
    if f'CAN_SEND_ANYWAY = "{cue}"' not in console:
        found.append(
            f"the console's CAN_SEND_ANYWAY no longer matches the server's "
            f"SEND_ANYWAY_CUE ({cue!r}), so a hold the counter is allowed to "
            f"overrule is shown to them as a plain error with no way through")
    if "sendClaimAgain(signed, true)" not in console:
        found.append(
            "the console never re-sends with the override after somebody "
            "agrees to it, so the offer leads nowhere")

    # ---- 5. `anyway` actually gets past the hold --------------------------
    db, refused, _retry, patient = build(second_status="partial",
                                         second_approved=20.80)
    with tenancy.unscoped(), branch_scope.every_branch():
        import inspect
        taken = inspect.signature(claim_capture.correct).parameters
        if "anyway" not in taken:
            found.append(
                "`correct` takes no `anyway`, so a hold on a claim the counter "
                "can see is right cannot be overruled at all")
        raised = inspect.signature(claims_engine.submit_claim).parameters
        if "anyway" not in raised:
            found.append(
                "`submit_claim` takes no `anyway`, so a FRESH claim for a "
                "medicine claimed earlier today cannot be sent even when the "
                "earlier claim was refused and a new script has been written")
        if "repeat_overruled" not in claim_trail.EVENTS:
            found.append(
                "`repeat_overruled` is not a registered trail event, so "
                "`record` drops it with a log line and an overruled hold "
                "leaves no trace of who decided - see the `amended` note in "
                "claim_trail, which is this exact fault")
    db.close()

    # ---- 6. a rejected claim comes back whatever the funder answers -------
    #
    # THE ONE THE COUNTER KEPT HITTING. A rejected claim, a reversal the
    # funder also refuses, and a dispensing that can be taken back from
    # neither end. There is no money of theirs in a claim they refused, so
    # their answer about giving it back decides nothing here.
    reverse_src = (ROOT / "backend" / "app" / "services"
                   / "claim_capture.py").read_text(encoding="utf-8")
    if "nothing_at_stake" not in reverse_src:
        found.append(
            "`reverse` no longer distinguishes a claim the funder is PAYING "
            "from one they REFUSED, so a funder declining to reverse a claim "
            "they never accepted strands the dispensing: not sendable, not "
            "reversible, stock off the shelf")
    if "must_agree" not in reverse_src:
        found.append(
            "`_tell_the_funder` no longer has a way to inform rather than "
            "ask, so every reversal again depends on the funder agreeing to "
            "undo something they may be holding nothing of")
    return found


def report(bad: list[str]) -> int:
    if not bad:
        print("ok  a refusal never makes a claim uncorrectable; a claim whose "
              "retry was paid says so and names it; a single repeated line "
              "still says to drop it; every hold the counter may overrule "
              "says so in words the console recognises; and a claim the "
              "funder refused comes back whatever they answer about "
              "reversing it")
        return 0
    for said in bad:
        print(f"FAIL  {said}")
    return 1


#: Each plant is a way this has been, or could plausibly be, got wrong.
PLANTS = [
    ("backend/app/services/claim_switch.py",
     'STILL_THEIRS = ("approved", "partial", "submitted")',
     'STILL_THEIRS = ("approved", "partial", "submitted", "rejected")',
     "a refusal counted as money at the funder, making every corrected "
     "claim unsendable"),
    ("backend/app/services/claim_switch.py",
     "    if superseded:",
     "    if False:",
     "a superseded, paid claim told to leave a line off and send the rest"),
    ("backend/app/services/claim_switch.py",
     "    superseded = (holder is not None and holder.id > being and paid > 0\n"
     "                  and nothing_left)",
     "    superseded = (holder is not None and holder.id > being\n"
     "                  and nothing_left)",
     "a retry the funder has NOT paid reported as settled"),
    ("backend/app/services/claim_capture.py",
     'NOTHING_TO_UNDO = ("rejected", "deferred")',
     'NOTHING_TO_UNDO = ("deferred",)',
     "a rejected claim offering no way to send it again"),
    ("backend/app/services/claim_capture.py",
     "    if repeat and not anyway:",
     "    if repeat:",
     "a hold the counter is allowed to overrule becoming a wall again"),
    ("backend/app/services/claim_capture.py",
     'SEND_ANYWAY_CUE = "send it anyway"',
     'SEND_ANYWAY_CUE = "force this claim through"',
     "the server's cue drifting away from the console's, which takes the "
     "override off the screen while the server still allows it"),
    ("backend/app/services/claim_capture.py",
     # Anchored on the line WITHOUT the quoted status in it, so this entry
     # needs no escapes - see `a-heredoc-eats-backslashes`, which broke this
     # very line once already.
     "                        and float(claim.amount_approved or 0.0) <= 0.0)",
     "                        and False)",
     "a funder's refusal to reverse a claim they never accepted stranding "
     "the dispensing"),
    ("backend/app/services/claim_trail.py",
     '    "repeat_overruled": "A repeated-dispensing hold was overruled here",',
     "",
     "an overruled hold leaving no record of who decided"),
    ("frontend/src/pages/Dispense.tsx",
     'const CAN_SEND_ANYWAY = "send it anyway";',
     'const CAN_SEND_ANYWAY = "zzz-not-a-real-cue";',
     "the console no longer recognising an overrulable hold"),
]


def plant() -> int:
    """Each plant in a FRESH PROCESS.

    This process has already imported `claim_switch`, so rewriting the file
    under it changes nothing - `a-plant-needs-a-fresh-process`. And bytecode
    is off, or the planted module outlives the restore and the next honest
    run fails on correct source - `a-plant-must-not-write-bytecode`.
    """
    worst = 0
    for rel, before, after, says in PLANTS:
        target = ROOT / rel
        original = target.read_bytes()
        # LINE ENDINGS NORMALISED FIRST. This repo is checked out with CRLF,
        # so a plant anchored on two source lines joined by "\n" matches
        # nothing and reports "the source has moved" when it has not. The
        # planted file goes out with LF, which Python reads happily, and the
        # original bytes go back in the `finally` either way.
        text = original.decode("utf-8").replace("\r\n", "\n")
        if before not in text:
            print(f"FAIL  could not plant \"{says}\": the source has moved, "
                  f"so this plant no longer tests anything")
            worst = 1
            continue
        try:
            target.write_bytes(text.replace(before, after, 1).encode("utf-8"))
            run = subprocess.run(
                [sys.executable, "-E", str(pathlib.Path(__file__).resolve())],
                capture_output=True, text=True,
                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
                cwd=str(ROOT))
            if run.returncode == 0:
                print(f"FAIL  planted \"{says}\" and the guard passed anyway")
                worst = 1
            else:
                print(f"ok  planted fault caught - {says}")
        finally:
            target.write_bytes(original)
    return worst


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report(faults()))
