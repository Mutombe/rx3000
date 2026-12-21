# -*- coding: utf-8 -*-
"""A manual claim is read in the money the person typed it in.

WHAT WENT WRONG

`record_by_hand` has read `paid_by_line` as the FUND's currency since 10
December 2026. The console only began SENDING it in the fund's currency on
13 December, and that did not reach a till until release 1.8.214 at 20:27 on
the 15th. The backend deploys on every push; the desktop console reaches a
counter when somebody publishes a release and the till installs it.

So for four days the two halves of a currency contract disagreed, with
nothing on the wire tying them together. On a fund that settles in ZiG the
funder's share came out a thirty-fifth of what was typed, and the till asked
the patient for the difference. Measured on production, 16 December 2026:

    CLM261200213  sale 34.00   till asked 33.03  over by  33.03
    CLM261200214  sale 34.00   till asked 33.03  over by  33.03
    CLM261200278  sale 194.00  till asked 189.23 over by 162.23
                                               total USD 228.29

The dispenser's own report was the tell: the shortfall in the pay-and-dispense
modal was right, and the one on the result page was "numbers he cant really
understand". Both were correct arithmetic. They were arithmetic about two
different currencies.

WHAT HOLDS IT NOW

`paid_currency` travels with the figures. A client that says "these are
dollars" is believed whatever the fund settles in, so a version skew cannot
reproduce this. An empty value is an older console: the documented assumption
is kept, because changing it would break the tills that DO send the fund's
money, and it is written onto the claim's trail so the guess is visible.

Run: python qa/a-recorded-claim-is-read-in-the-money-it-was-typed-in.py [--plant]
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONSOLE = ROOT / "frontend" / "src" / "pages" / "Dispense.tsx"
ENGINE = ROOT / "backend" / "app" / "services" / "claims_engine.py"
SCHEMA = ROOT / "backend" / "app" / "schemas.py"
ROUTER = ROOT / "backend" / "app" / "routers" / "prescriptions_router.py"

sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

SCRATCH = Path(tempfile.gettempdir()) / "a-recorded-claim-money.db"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = "sqlite:///" + str(SCRATCH).replace("\\", "/")
os.environ.setdefault("SECRET_KEY", "a-guard-key-nobody-ships")

#: The figures from the claim this guard exists because of, to the cent.
SALE = 194.00
TYPED = 167.00
RATE = 35.0


def _read(path: Path) -> str:
    return path.open(encoding="utf-8", newline="").read()


def _shop(db, products, user, aid_currency="ZWG"):
    """One sale of SALE dollars on a scheme whose fund settles in `aid_currency`.

    The money is a parameter because of 21 December 2026. Until then a claim
    was denominated off the scheme ROW, so a ZiG scheme meant a ZiG claim and
    one fixture covered the question. A claim now asks the funder which fund
    the member is on, and First Mutual answer ELIGIBLE on their US DOLLAR
    fund for members whose row here reads ZWG - so the claim comes out in the
    TILL's own currency while the dispenser is reading ZiG off the funder's
    screen. That case cannot be built from a ZiG fixture at all.
    """
    from app.models import (ExchangeRate, MedicalAid, Patient, Prescription,
                            PrescriptionItem, Sale, SaleItem)
    # NO `pharmacy_id`: MedicalAid and Funder are the two tables in this
    # schema that are NOT tenanted, so naming one is a TypeError rather than
    # a scoping mistake. `scheme_code` is NOT NULL.
    aid = MedicalAid(name=f"GUARD {aid_currency} SCHEME",
                     scheme_code=f"GRD{aid_currency}",
                     currency_code=aid_currency, active=True)
    db.add(aid); db.flush()
    db.add(ExchangeRate(pharmacy_id=1, currency_code="ZWG",
                        units_per_base=RATE, effective_from=date.today(),
                        source="guard", created_by_id=user.id))
    patient = Patient(pharmacy_id=1, first_name="Guard", last_name="Patient",
                      medical_aid_id=aid.id, medical_aid_number="GRD1")
    db.add(patient); db.flush()
    rx = Prescription(pharmacy_id=1, patient_id=patient.id, status="active",
                      rx_number="RXGUARDM", date_prescribed=date.today(),
                      notes="")
    db.add(rx); db.flush()
    item = PrescriptionItem(prescription_id=rx.id, product_id=products[0].id,
                            quantity=1, repeats_allowed=0, repeats_used=0,
                            icd10_code="Z76.9")
    db.add(item); db.flush()
    sale = Sale(sale_number=f"GRD{datetime.now():%H%M%S%f}",
                patient_id=patient.id, pharmacy_id=1, branch_id=1,
                cashier_id=user.id, subtotal=SALE, vat_amount=0.0, total=SALE,
                status="pending", payment_method="medical_aid",
                agreed_payment="medical_aid", currency_code="USD")
    db.add(sale); db.flush()
    db.add(SaleItem(sale_id=sale.id, product_id=products[0].id,
                    prescription_item_id=item.id, quantity=1,
                    unit_price=SALE, line_total=SALE, vat_rate=0.0,
                    description=products[0].name))
    db.flush()
    return sale, patient


def _behaviour() -> list[str]:
    from app import tenancy                                       # noqa: E402
    from app.database import Base, engine, SessionLocal           # noqa: E402
    from app.models import Branch, Pharmacy, Product, User        # noqa: E402
    from app.services import claims_engine, currency              # noqa: E402

    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    tenancy.stamp(db)
    tenancy.set_current_pharmacy(1)
    db.add(Pharmacy(id=1, name="Guard Pharmacy")); db.flush()
    db.add(Branch(id=1, pharmacy_id=1, code="GRD", name="Guard Branch"))
    db.flush()
    user = User(id=1, pharmacy_id=1, branch_id=1, username="guard",
                full_name="Guard Dispenser", role="pharmacist",
                password_hash="x", active=True)
    db.add(user)
    product = Product(id=1, pharmacy_id=1, name="GUARD MEDICINE",
                      unit_price=SALE, quantity_on_hand=100, schedule=2)
    db.add(product); db.commit()

    out: list[str] = []

    code, rate = currency.for_a_claim(db, _shop(db, [product], user)[1])
    if code != "ZWG" or round(rate, 2) != RATE:
        out.append(f"the fixture's fund does not settle in ZiG at {RATE} - it "
                   f"says {code} at {rate} - so this guard is not testing two "
                   f"currencies at all")
        db.close()
        return out

    # 1. TYPED IN THE SHOP'S MONEY AND SAID SO. 167 dollars of a 194 dollar
    #    sale leaves 27 at the till. This is the case that was wrong.
    sale, patient = _shop(db, [product], user)
    db.commit()
    claim = claims_engine.record_by_hand(
        db, sale, patient, paid_by_line={"1": TYPED}, paid_currency="USD",
        by="guard")
    db.commit()
    if abs(float(claim.patient_liable) - 27.00) > 0.01:
        out.append(f"a figure typed in the shop's money was not read as the "
                   f"shop's money: {TYPED} USD against a {SALE} sale left "
                   f"{claim.patient_liable} at the till instead of 27.00. "
                   f"That is the 162.23 a patient was asked for.")

    # 2. TYPED IN THE FUND'S MONEY AND SAID SO. 167 ZiG is USD 4.77, so the
    #    till takes the rest - and this must keep working, because it is what
    #    every current console sends.
    sale, patient = _shop(db, [product], user)
    db.commit()
    claim = claims_engine.record_by_hand(
        db, sale, patient, paid_by_line={"1": TYPED}, paid_currency="ZWG",
        by="guard")
    db.commit()
    if abs(float(claim.patient_liable) - 189.23) > 0.02:
        out.append(f"a figure typed in the fund's money was not read as the "
                   f"fund's money: {TYPED} ZWG left {claim.patient_liable} at "
                   f"the till instead of 189.23")

    # 3. NOBODY SAID. The documented assumption is kept - changing it would
    #    break every till that does say - and the trail has to record that a
    #    guess was made, or the guess is invisible.
    sale, patient = _shop(db, [product], user)
    db.commit()
    claim = claims_engine.record_by_hand(
        db, sale, patient, paid_by_line={"1": TYPED}, paid_currency="",
        by="guard")
    db.commit()
    if abs(float(claim.patient_liable) - 189.23) > 0.02:
        out.append(f"an unlabelled figure stopped being read as the fund's "
                   f"money: {claim.patient_liable} instead of 189.23. Every "
                   f"till on 1.8.214 and after sends the fund's money without "
                   f"saying so, and changing the assumption breaks them.")
    from app.models import ClaimEvent
    trail = " ".join((e.said or "") for e in db.query(ClaimEvent)
                     .filter(ClaimEvent.claim_id == claim.id).all())
    if "did not say which money" not in trail:
        out.append(f"the claim's trail does not record that nobody said which "
                   f"money the figures were in, so the assumption is silent: "
                   f"{trail[:160]!r}")

    # 5. THE CASE THAT BROKE A COUNTER: THE CLAIM IS IN THE TILL'S OWN
    #    MONEY AND THE FIGURE IS NOT.
    #
    #    First Mutual answer ELIGIBLE on their US dollar fund for a
    #    membership whose row here reads ZWG, so the claim is USD and the
    #    till is USD - and the dispenser is still copying ZiG off the
    #    funder's screen. 167 ZiG is USD 4.77, so 189.23 stays at the till.
    #    Before this, the two moneys being the same code meant the statement
    #    was ignored and 167 was read as dollars - which is refused, because
    #    nobody allows 167 dollars of a 194 dollar sale... and when the
    #    figure is smaller than the line it is simply WRONG and silent.
    sale, patient = _shop(db, [product], user, aid_currency="USD")
    db.commit()
    code2, _rate2 = currency.for_a_claim(db, patient)
    if code2 != "USD":
        out.append(f"the USD fixture's claim is held in {code2}, so this "
                   f"guard is not testing the case it was written for")
    else:
        claim = claims_engine.record_by_hand(
            db, sale, patient, paid_by_line={"1": TYPED}, paid_currency="ZWG",
            by="guard")
        db.commit()
        if abs(float(claim.patient_liable) - 189.23) > 0.02:
            out.append(
                f"a ZiG figure typed against a claim held in the till's own "
                f"money was not converted: it left {claim.patient_liable} at "
                f"the till instead of 189.23. When the fund's money and the "
                f"till's are the same code there is nothing else that can "
                f"carry the dispenser's statement, and a figure read off a "
                f"ZiG screen is then taken as dollars.")

    # 6. AND THE REFUSAL SAYS WHICH MONEY IT IS ARGUING ABOUT.
    #
    #    "the funder cannot have allowed 210.00 on a line billed at 8.00" is
    #    unanswerable on its own - the dispenser is looking at 210 on the
    #    funder's screen. It has to name the claim's money and the figure's.
    sale, patient = _shop(db, [product], user, aid_currency="USD")
    db.commit()
    try:
        claims_engine.record_by_hand(
            db, sale, patient, paid_by_line={"1": SALE * 3}, paid_currency="USD",
            by="guard")
        out.append("a funder was allowed to pay three times the bill without "
                   "a word - that is the shortfall floored to nothing again")
    except ValueError as refused:
        said = str(refused)
        db.rollback()
        if "in USD" not in said or "allowed in USD" not in said:
            out.append(f"the refusal does not name the claim's money and say "
                       f"to enter the figure in it, so a dispenser copying "
                       f"another currency off the funder's portal cannot act "
                       f"on it: {said!r}")

    # 4. AND A MONEY THIS BUILD HAS NEVER HEARD OF IS NOT A THIRD RATE.
    sale, patient = _shop(db, [product], user)
    db.commit()
    claim = claims_engine.record_by_hand(
        db, sale, patient, paid_by_line={"1": TYPED}, paid_currency="XAU",
        by="guard")
    db.commit()
    if abs(float(claim.patient_liable) - 189.23) > 0.02:
        out.append(f"a currency code this build does not know was converted "
                   f"anyway, at {claim.patient_liable} - inventing a rate is "
                   f"the exact thing this field exists to stop")
    db.close()
    return out


def faults() -> list[str]:
    out: list[str] = []

    console = _read(CONSOLE)
    if "paid_currency: fundMoney.code" not in console:
        out.append("the console does not send paid_currency, so the money its "
                   "figures are in is a convention again and the next version "
                   "skew repeats the 228.29")

    #: AND THE HEAD NAMES THAT MONEY WHETHER OR NOT IT DIFFERS FROM THE
    #: TILL'S.
    #:
    #: It read "They paid" bare wherever the two agreed, which was harmless
    #: while a scheme row decided the fund. Since a claim began asking the
    #: funder, a membership on a row marked ZWG is routinely answered on a
    #: US DOLLAR fund - so the claim is in USD, the till is in USD, the head
    #: said nothing, and a dispenser copying ZiG off the funder's portal had
    #: no way to know. Four claims refused at a counter in one morning.
    if "They paid{typedMoney" not in console:
        out.append("the 'They paid' head no longer names the money the claim "
                   "is held in, so a figure copied off a funder's portal in "
                   "another currency looks right until the server refuses it")

    if "paid_currency: str = \"\"" not in _read(SCHEMA):
        out.append("the claim payload no longer accepts paid_currency, so the "
                   "console's statement is discarded by validation before any "
                   "handler sees it")

    if "paid_currency=(body.claim.paid_currency or \"\").strip()" \
            not in _read(ROUTER):
        out.append("the dispense handler does not pass paid_currency to "
                   "record_by_hand, so the field is taken and thrown away")

    engine = _read(ENGINE)
    if "as_the_fund_sees_it(said)" not in engine:
        out.append("record_by_hand no longer converts each typed figure out "
                   "of the money it was typed in")

    out.extend(_behaviour())
    return out


PLANTS = [
    #: THE BUG ITSELF: the server goes back to assuming the fund's money.
    (ENGINE,
     "            nett = round(max(as_the_fund_sees_it(said), 0.0), 2)",
     "            nett = round(max(float(said), 0.0), 2)",
     "the server assumes the fund's money again",
     "no longer converts each typed figure"),
    #: AND THE OTHER HALF: the console stops saying.
    (CONSOLE,
     '              paid_currency: fundMoney.code || "",',
     "              // paid_currency dropped",
     "the console stops saying which money it is sending",
     "does not send paid_currency"),
    #: And the head going quiet about which money that is.
    (CONSOLE,
     "                                        They paid{typedMoney",
     "                                        They paid{false && typedMoney",
     "the head stops naming the claim's money",
     "no longer names the money"),
    (SCHEMA,
     '    paid_currency: str = ""',
     '    paid_currency_: str = ""',
     "the payload stops accepting the statement",
     "discarded by validation"),
    (ROUTER,
     '                paid_currency=(body.claim.paid_currency or "").strip(),',
     "",
     "the handler takes the statement and drops it",
     "taken and thrown away"),
    #: The conversion skipped - every typed figure read as the fund's own
    #: money whatever was said, which is the direction that over-asks.
    (ENGINE,
     """        if typed_in == currency.tidy_code(code):
            return round(float(amount), 2)""",
     """        if True:
            return round(float(amount), 2)""",
     "a figure typed in another money is read as the fund's",
     "was not read as the shop's money"),
    #: And the refusal going quiet about which money it is arguing about,
    #: which is what made four of these unanswerable at a counter.
    (ENGINE,
     'f"billed at. This claim is in {code} - enter what the "\n'
     '                    f"funder allowed in {code}. Nothing has been recorded.")',
     'f"billed at. Nothing has been recorded.")',
     "the refusal stops naming the claim's money",
     "does not name the claim's money"),
    #: And the assumption going unrecorded.
    (ENGINE,
     '''              + (f" {assumed}, so they were read as {code}."''',
     '''              + (f""''',
     "an assumed currency is no longer written on the trail",
     "does not record that nobody said"),
]


def plant() -> int:
    bad = 0
    for path, find, hurt_with, label, must_say in PLANTS:
        original = _read(path)
        needle, hurt = find, hurt_with
        if needle not in original and "\r\n" in original:
            needle = needle.replace("\n", "\r\n")
            hurt = hurt.replace("\n", "\r\n")
        if needle not in original:
            print(f"  CANNOT PLANT {label}: the source has moved on")
            bad += 1
            continue
        try:
            path.open("w", encoding="utf-8", newline="").write(
                original.replace(needle, hurt, 1))
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            env.pop("DATABASE_URL", None)
            done = subprocess.run([sys.executable, "-E", str(Path(__file__))],
                                  capture_output=True, text=True, env=env)
            said = done.stdout + done.stderr
            if done.returncode == 0:
                print(f"  MISSED  {label}")
                bad += 1
            elif must_say not in said:
                print(f"  CAUGHT BUT SAID THE WRONG THING  {label}")
                bad += 1
            else:
                print(f"  seen    {label}")
        finally:
            path.open("w", encoding="utf-8", newline="").write(original)
    return bad


if __name__ == "__main__":
    if "--plant" in sys.argv:
        print("planting the mistakes this guard exists to catch:")
        missed = plant()
        print(f"\n{len(PLANTS) - missed}/{len(PLANTS)} plants seen")
        raise SystemExit(1 if missed else 0)
    problems = faults()
    for p in problems:
        print(f"FAIL: {p}")
    if not problems:
        print("PASS: a manual claim is read in the money it was typed in, and "
              "where nobody said, the record says nobody said.")
    raise SystemExit(1 if problems else 0)
