"""A claim recorded by hand asks the patient for the right money.

    python -E qa/a-manual-claim-collects-the-right-shortfall.py
    python -E qa/a-manual-claim-collects-the-right-shortfall.py --plant <name>

WHAT A MANUAL CLAIM IS

    "there are claims where sometimes they have been done in the actual
     NH263 platform and we just want to record in the system that they have
     been done ... be able to put in the amount paid by the claim on each
     drug and the system will calculate the shortfall. they call this a
     'manual claim', it helps them make the patient pay the shortfall at the
     till."

So the funder has already answered, somewhere else. Nothing is sent. What is
built here is the consequence: a shortfall for the till, stock off the shelf,
and a row the month's reconciliation can find.

WHY THIS GUARD IS ABOUT CURRENCY MORE THAN ANYTHING ELSE

The figures a dispenser copies are on the funder's screen, so they are in the
FUND's money. The till is in the shop's. Everything else in this feature is
data entry; that one gap is the thing that can hand somebody a bill thirty-five
times what they owe, and this product has been there before - `patient_liable`
carries the note: it "would have asked a patient for 53.16 for two dollars of
amoxycillin, at the one rate where the mistake is 26 times the bill".

The fixture is therefore a ZiG fund in a dollar shop at 35:1, which is the real
shape at Care Xpress and the one where a missing conversion is unmissable.

AND THE THREE STATES OF A LINE, which are not two

    not ticked        the funder was never asked. The patient pays it, and it
                      is not on the claim at all.
    ticked, 0.00      the funder was asked and allowed nothing - a refusal.
    ticked, no entry  nobody has typed it yet. Also the patient's for now, and
                      a completely different fact from the one above it.

`never-a-dash-for-missing-data` is the house rule behind the third. A nought
in a money column reads as "they refused it", and recording "not yet entered"
that way would make a data-entry gap indistinguishable from a funder's
decision, for ever, on the row the pharmacy reconciles against.
"""
from __future__ import annotations

import os
import pathlib
import subprocess
import sys
import tempfile
from datetime import datetime

ROOT = pathlib.Path(__file__).resolve().parents[1]
# ONE FILE PER PROCESS - the plant runner is a subprocess with its own engine.
SCRATCH = (pathlib.Path(tempfile.gettempdir())
           / f"rx-manual-claim-{os.getpid()}.db")
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
sys.path.insert(0, str(ROOT / "backend"))
if SCRATCH.exists():
    SCRATCH.unlink()

from app import models, tenancy                                    # noqa: E402
from app.database import Base, engine, job_session                 # noqa: E402
from app.services import claims_engine, claim_capture              # noqa: E402

Base.metadata.create_all(engine)

#: 35 ZiG to the dollar, which is the rate the real fault was found at.
RATE = 35.0
SWITCH = "HEALTH_263"


class Shop:
    """A dollar pharmacy, a ZiG fund, and one script of three medicines."""

    def __init__(self, db):
        self.db = db
        shop = models.Pharmacy(name="Rushinga Pharmacies")
        db.add(shop)
        db.commit()
        self.gid = shop.id
        tenancy.set_current_pharmacy(self.gid)
        db.add(models.ExchangeRate(currency_code="ZWG", units_per_base=RATE,
                                   effective_from=datetime(2026, 1, 1),
                                   pharmacy_id=self.gid))
        aid = models.MedicalAid(name="MAISHA HEALTH ZWG",
                                scheme_code="MHZWA", currency_code="ZWG")
        db.add(aid)
        db.commit()
        db.add(models.Funder(funder_id="MHZW", medical_aid_id=aid.id,
                             name="MAISHA HEALTH", switch_fund_code="MHZW",
                             switch_funder_code="MHL", switch_id=SWITCH,
                             currency_code="ZWG", active=True))
        self.patient = models.Patient(
            first_name="TENDAI", last_name="MOYO", medical_aid_id=aid.id,
            medical_aid_number="14305110", dependent_code="00",
            funder_fund_code="MHZW", pharmacy_id=self.gid)
        db.add(self.patient)
        db.commit()

    def script(self, lines: list[tuple[str, float, bool]]):
        """A dispensed sale. Each line: name, price in the shop's money, on
        the aid or not."""
        db = self.db
        rx = models.Prescription(patient_id=self.patient.id,
                                 pharmacy_id=self.gid)
        db.add(rx)
        db.commit()
        sale = models.Sale(sale_number="SL260001", patient_id=self.patient.id,
                           total=round(sum(p for _, p, _ in lines), 2),
                           pharmacy_id=self.gid)
        db.add(sale)
        db.commit()
        self.products = []
        for name, price, on_aid in lines:
            product = models.Product(name=name, pharmacy_id=self.gid)
            db.add(product)
            db.commit()
            self.products.append(product)
            item = models.PrescriptionItem(prescription_id=rx.id,
                                           product_id=product.id,
                                           no_claim=not on_aid,
                                           pharmacy_id=self.gid)
            db.add(item)
            db.commit()
            db.add(models.SaleItem(sale_id=sale.id, product_id=product.id,
                                   prescription_item_id=item.id,
                                   description=name, quantity=1,
                                   line_total=price, pharmacy_id=self.gid))
            db.commit()
        db.refresh(sale)
        return sale


def checks() -> list[str]:
    wrong: list[str] = []
    db = job_session()
    shop = Shop(db)

    def say(ok: bool, what: str) -> None:
        print(("  OK   " if ok else "   X   ") + what)
        if not ok:
            wrong.append(what)

    # USD 10 + USD 20 on the aid, USD 5 paid cash by choice. Sale: USD 35.
    sale = shop.script([("AMOXICILLIN 500MG", 10.0, True),
                        ("METFORMIN 850MG", 20.0, True),
                        ("PARACETAMOL 500MG", 5.0, False)])
    amox, metf, para = shop.products

    # The funder's screen is in ZiG. They allowed 350 on the first (its whole
    # ZiG price, 10 x 35) and 175 on the second (half of 700). Nothing was
    # typed against the cash line, which is not on the claim at all.
    claim = claims_engine.record_by_hand(
        db, sale, shop.patient,
        paid_by_line={str(amox.id): 350.0, str(metf.id): 175.0},
        funder_reference="NX-778812", reason="Switch was down.", by="kdeshe")
    db.commit()

    # ----- 1. THE MONEY ------------------------------------------------
    say(claim.currency_code == "ZWG",
        f"the claim is denominated in the fund's money (got "
        f"{claim.currency_code or 'nothing'})")
    # 30 dollars of medicine on the aid, at 35, is ZWG 1,050.
    say(abs(claim.amount_claimed - 1050.0) < 0.01,
        f"it asks the fund for ZWG 1,050.00, not the dollar figure (got "
        f"{claim.amount_claimed:.2f})")
    say(abs(claim.amount_approved - 525.0) < 0.01,
        f"and records ZWG 525.00 allowed (got {claim.amount_approved:.2f})")

    # ----- 2. THE SHORTFALL, WHICH IS THE WHOLE POINT -------------------
    #
    # ZWG 525 is USD 15. The sale is USD 35. So the patient owes USD 20: the
    # ten dollars the fund did not cover plus the five-dollar cash line.
    #
    # Without the conversion this reads 35 - 525 = 0, and the counter asks a
    # patient for nothing on a 35 dollar script.
    say(abs(claim.patient_liable - 20.0) < 0.01,
        f"the till is asked for USD 20.00 - the shop's money, not the fund's "
        f"(got {claim.patient_liable:.2f})")
    say(claim.patient_liable <= float(sale.total),
        "and never more than the sale itself")

    # ----- 3. THE CASH LINE IS NOT ON THE CLAIM -------------------------
    kept = claim_capture.result(db, claim) if hasattr(claim_capture, "result") \
        else None
    lines = _lines_of(db, claim)
    say(len(lines) == 2,
        f"the line the patient chose to pay cash for is not on the claim "
        f"(got {len(lines)} line(s) of 3)")
    say(all(para.id != (ln.get("product_id") or 0) for ln in lines),
        "and specifically it is the paracetamol that is absent")

    # ----- 4. A LINE WITH NO AMOUNT IS NOT A LINE PAID NOUGHT -----------
    second = shop.script([("INSULIN GLARGINE", 40.0, True),
                          ("GLICLAZIDE 80MG", 12.0, True)])
    ins, glic = shop.products[-2:]
    partial = claims_engine.record_by_hand(
        db, second, shop.patient,
        # The funder refused the insulin outright - a real 0.00 - and nobody
        # has typed anything for the gliclazide yet.
        paid_by_line={str(ins.id): 0.0}, by="kdeshe")
    db.commit()
    rows = {ln.get("product_id"): ln for ln in _lines_of(db, partial)}
    refused, untyped = rows.get(ins.id, {}), rows.get(glic.id, {})
    say(refused.get("nett") == 0.0 and refused.get("answered") is True,
        f"a medicine the funder refused records 0.00 and says it was "
        f"answered (got nett={refused.get('nett')!r} "
        f"answered={refused.get('answered')!r})")
    say(untyped.get("nett") is None and untyped.get("answered") is False,
        f"a medicine nobody has priced yet records NOTHING, not nought (got "
        f"nett={untyped.get('nett')!r} answered={untyped.get('answered')!r})")
    say(bool(untyped.get("said")),
        "and says in words that no amount has been recorded for it")
    # Both fall to the patient, and the whole 52 dollars is owed.
    say(abs(partial.patient_liable - 52.0) < 0.01,
        f"both fall to the patient, so the till asks for the whole USD 52.00 "
        f"(got {partial.patient_liable:.2f})")

    # ----- 5. IT IS MARKED AS OURS, AND NOTHING WAS SENT ----------------
    say(claim.recorded_by_hand is True,
        "the claim says it was recorded by hand")
    say(claim.filed_as_test is False,
        "and is not filed as a rehearsal - the pharmacy expects to be paid")
    say((claim.submit_attempts or 0) == 0,
        f"nothing was ever submitted (attempts={claim.submit_attempts})")
    say(not (claim.capture_transaction_id or ""),
        "and there is no gateway transaction behind it, because there was "
        "no gateway call")

    # ----- 6. THE FUNDER'S OWN NUMBER, WHICH IS WHAT RECONCILES ---------
    say(claim.authorisation == "NX-778812",
        f"the funder's own reference is kept (got "
        f"{claim.authorisation or 'nothing'})")
    from app.services import claim_matching
    advice = models.Remittance(remittance_number="MH-REM-001",
                               pharmacy_id=shop.gid)
    db.add(advice)
    db.commit()
    line = models.RemittanceLine(remittance_id=advice.id,
                                 claim_reference="NX-778812",
                                 policy_number="14305110",
                                 amount_paid=525.0, amount_claimed=1050.0,
                                 pharmacy_id=shop.gid)
    db.add(line)
    db.commit()
    say(_reference_agrees(db, claim_matching, line, claim),
        "and an advice quoting it matches this claim, which is the only way "
        "a manual claim can ever be reconciled automatically")

    # ----- 7. THE STATUS IS THE ORDINARY VOCABULARY ---------------------
    say(claim.status == "partial",
        f"a part-paid manual claim is `partial`, a word every report already "
        f"knows (got {claim.status})")
    say(partial.status == "rejected",
        f"and one the funder allowed nothing on is `rejected` (got "
        f"{partial.status})")

    db.close()
    return wrong


def _lines_of(db, claim) -> list[dict]:
    """The capture lines as the result screen will read them."""
    import json
    kept = json.loads(claim.capture_json or "{}")
    return kept.get("lines") or []


def _reference_agrees(db, claim_matching, line, claim) -> bool:
    """Whether the matcher's reference test agrees, for this claim.

    Through `candidates_for` rather than against the comparison directly:
    the question is whether a remittance line actually finds this claim when
    the importer asks, and a check on the helper underneath would pass on a
    matcher that never reached it.
    """
    for candidate in claim_matching.candidates_for(db, line):
        if candidate.claim.id != claim.id:
            continue
        for piece in candidate.evidence:
            if piece.what == "reference":
                return bool(piece.agrees)
    return False


# --------------------------------------------------------------------------
# The plants. Each one is a real way this gets built wrong.
# --------------------------------------------------------------------------
PLANTS = {
    # THE 26x BUG. Take the conversion off the funder's share and subtract a
    # ZiG figure straight from a dollar sale.
    "no_conversion": (
        "backend/app/services/claims_engine.py",
        "    theirs = (allowed if rate == 1.0\n"
        "              else currency.to_base(allowed, code, rate))",
        "    theirs = allowed"),
    # A LINE NOBODY TYPED, STORED AS NOUGHT. The commonest shortcut, and it
    # makes a data-entry gap look like a funder's refusal for ever.
    "blank_is_nought": (
        "backend/app/services/claims_engine.py",
        "        if said is None:\n"
        "            unpriced += 1\n"
        "            nett = None\n"
        "            pays = None",
        "        if said is None:\n"
        "            unpriced += 1\n"
        "            nett = 0.0\n"
        "            pays = gross"),
    # THE WHOLE SALE CLAIMED, not the lines that are actually on the aid -
    # which is overclaiming, and the fault `asked_of_the_funder` exists for.
    "claims_the_cash_line": (
        "backend/app/services/claims_engine.py",
        "    asked = in_fund(asked_of_the_funder(sale))",
        "    asked = in_fund(float(sale.total or 0.0))"),
    # THE FUNDER'S REFERENCE DROPPED, so nothing reconciles.
    "no_reference": (
        "backend/app/services/claim_matching.py",
        "            funders = carries(getattr(claim, \"authorisation\", \"\") or \"\")",
        "            funders = False"),
}


def plant(which: str) -> int:
    path, before, after = PLANTS[which]
    target = ROOT / path
    # RESTORED BYTE FOR BYTE.
    #
    # `read_text` translates newlines on the way in and `write_text(...,
    # newline="")` writes them back as it found them in memory - so a
    # CRLF repo came back LF and every planted file was left "modified"
    # with no content change at all. A whole-file line-ending diff is a
    # diff nobody can review, and it sits in the tree waiting to be
    # committed by the next `git add -A`. Bytes in, bytes out.
    raw = target.read_bytes()
    was = raw.decode("utf-8")
    # The repo is CRLF; the plants above are written with \n.
    flat = was.replace("\r\n", "\n")
    if before not in flat:
        print(f"PLANT NOT APPLIED - what \"{which}\" plants against has moved")
        return 1
    target.write_text(flat.replace(before, after, 1), encoding="utf-8",
                      newline="")
    try:
        env = {**os.environ}
        env.pop("DATABASE_URL", None)
        # A FRESH PROCESS. The planted module is already imported here, and
        # rewriting a module this process holds tests nothing - see
        # `a-plant-needs-a-fresh-process`. PYTHONDONTWRITEBYTECODE so the
        # planted .pyc cannot outlive the restore.
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        run = subprocess.run([sys.executable, "-E", str(pathlib.Path(__file__))],
                             capture_output=True, text=True, env=env, cwd=ROOT)
    finally:
        target.write_bytes(raw)
    if run.returncode == 0:
        print(f"PLANT NOT CAUGHT - \"{which}\" changed nothing this measures")
        print(run.stdout[-1500:])
        return 1
    first = [ln for ln in run.stdout.splitlines() if ln.startswith("   X")]
    print(f"plant \"{which}\" caught:")
    print("  " + (first[0].strip() if first else run.stdout[-400:]))
    return 0


def main() -> int:
    if "--plant" in sys.argv:
        at = sys.argv.index("--plant")
        which = sys.argv[at + 1] if len(sys.argv) > at + 1 else ""
        if which not in PLANTS:
            print(f"PLANT NOT KNOWN: {which!r}. One of {list(PLANTS)}")
            return 1
        return plant(which)
    wrong = checks()
    if wrong:
        print(f"\nFAIL {len(wrong)} thing(s) wrong with a manual claim")
        return 1
    print("\nok   a manual claim collects the right shortfall, in the right "
          "money")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    finally:
        if SCRATCH.exists():
            try:
                SCRATCH.unlink()
            except OSError:
                pass
