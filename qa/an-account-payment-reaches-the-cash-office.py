"""Money collected against an account is in the drawer, and the sheet says so.

WHY THIS IS THE ONE TO GUARD

A hospital hands over one amount against many bills. The obvious way to build
that is a new kind of money record with its own table and its own totals - and
it is wrong, because every balance in this product is computed from tenders.
`till.collected_on` reads tenders. The cash office groups them. The day's
takings sum them. A separate table has to be taught to each of those in turn,
and the first one anybody forgets is a payment that did not reach the drawer.

So an allocation writes a real `SaleTender`, and this guard exists to keep it
that way. The failure it is really about is silent: the counter takes the
money, the screen says thank you, the bills clear, and the cash-up is short.
Nobody finds it until somebody counts a till and cannot say why it is wrong.

AND THE HALF THAT CANNOT BE A TENDER. A payer handing over more than is owed
leaves money with no sale to hang it on. It is still in the drawer. Left off
the sheet it becomes an unexplained overage, which is the same fault wearing
the opposite sign.

    1. The money reaches the cash office, to the cent.
    2. It clears the oldest bills first.
    3. A part-cleared bill is `part_paid` and still owed, for the remainder.
    4. An overpayment is still in the drawer and still on the sheet.
    5. The split can be directed, because a payer may say which month.
    6. More against a bill than it owes is refused.
    7. No drawer, no collection - the same rule as every other payment.

Run:  python -E qa/an-account-payment-reaches-the-cash-office.py
      python -E qa/an-account-payment-reaches-the-cash-office.py --plant
"""
from __future__ import annotations

import os
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

SCRATCH = Path(tempfile.gettempdir()) / "rx-account-collect-guard.db"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"

PASSWORD = "guard-collect-7714"
bad: list[str] = []
ok: list[str] = []


def says(good: bool, said: str, otherwise: str = "") -> None:
    (ok if good else bad).append(said if good else (otherwise or said))


def build():
    from app import auth, models, tenancy
    from app.database import Base, engine, job_session
    from app.services import instruments

    Base.metadata.create_all(bind=engine)
    with tenancy.unscoped():
        with job_session() as db:
            shop = models.Pharmacy(name="Guard Pharmacy", active=True)
            db.add(shop)
            db.flush()
            tenancy.set_current_pharmacy(shop.id)
            branch = models.Branch(name="Guard Counter", code="GRD",
                                   pharmacy_id=shop.id)
            db.add(branch)
            db.flush()
            db.add(models.User(
                username="guardcoll", full_name="Guard Cashier",
                role="manager", pharmacy_id=shop.id, branch_id=branch.id,
                active=True, password_hash=auth.hash_password(PASSWORD)))
            patient = models.Patient(first_name="Guard", last_name="Patient",
                                     pharmacy_id=shop.id)
            db.add(patient)
            db.flush()
            account = models.CreditAccount(
                name="Guard General Hospital", account_number="ACC0001",
                pharmacy_id=shop.id, active=True, terms_days=30)
            db.add(account)
            db.flush()
            instruments.ensure(db, shop.id)
            made = (shop.id, branch.id, patient.id, account.id)
            db.commit()
            return made


def a_bill(shop_id, branch_id, patient_id, account_id, total, days_ago):
    """A bill already on the account, raised so many days ago."""
    from app import helpers, models, tenancy
    from app.database import job_session

    with tenancy.unscoped():
        with job_session() as db:
            tenancy.set_current_pharmacy(shop_id)
            sale = models.Sale(
                sale_number=helpers.next_number(db, models.Sale, "INV",
                                                "sale_number"),
                patient_id=patient_id, branch_id=branch_id,
                pharmacy_id=shop_id, status="pending",
                account_id=account_id, transferred_at=datetime.utcnow(),
                total=total, subtotal=total, vat_amount=0.0,
                currency_code="USD",
                created_at=datetime.utcnow() - timedelta(days=days_ago))
            db.add(sale)
            db.flush()
            made = (sale.id, sale.sale_number)
            db.commit()
            return made


def drawer_holds(shop_id):
    """What the cash office says is in the drawer, in base."""
    from app import models, tenancy
    from app.database import job_session
    from app.services import cashup

    with tenancy.unscoped():
        with job_session() as db:
            tenancy.set_current_pharmacy(shop_id)
            shift = (db.query(models.Shift)
                       .order_by(models.Shift.id.desc()).first())
            if shift is None:
                return 0.0
            return round(sum(r["in_base"]
                             for r in cashup.instrument_totals(db, shift)), 2)


def sale_state(shop_id, sale_id):
    from app import models, tenancy
    from app.database import job_session

    with tenancy.unscoped():
        with job_session() as db:
            tenancy.set_current_pharmacy(shop_id)
            sale = db.get(models.Sale, sale_id)
            return sale.status


def run() -> int:
    from fastapi.testclient import TestClient

    shop_id, branch_id, patient_id, account_id = build()
    # Oldest first, so the order they clear in is checkable.
    old_id, old_no = a_bill(shop_id, branch_id, patient_id, account_id,
                            100.00, 95)
    mid_id, mid_no = a_bill(shop_id, branch_id, patient_id, account_id,
                            60.00, 40)
    new_id, new_no = a_bill(shop_id, branch_id, patient_id, account_id,
                            40.00, 5)

    from app.main import app

    client = TestClient(app, raise_server_exceptions=False)
    grant = client.post("/api/auth/login",
                        json={"username": "guardcoll", "password": PASSWORD})
    if grant.status_code != 200:
        print(f"could not sign in: {grant.status_code} {grant.text[:200]}")
        return 1
    head = {"Authorization": f"Bearer {grant.json()['access_token']}"}

    # ---- 7. No drawer, no collection ---------------------------------
    r = client.post(f"/api/accounts/{account_id}/payments", headers=head,
                    json={"amount": 10.0, "currency_code": "USD",
                          "method": "cash"})
    says(r.status_code == 409,
         "collecting with no drawer open is refused",
         f"money was taken against an account with no drawer open "
         f"({r.status_code}), so it lands on the count of whoever else was "
         f"trading at the time")

    opened = client.post("/api/shifts/open", headers=head,
                         json={"till_no": "1", "draw_no": "1",
                               "opening_float": 0})
    if opened.status_code != 200:
        print(f"could not open a drawer: {opened.status_code} "
              f"{opened.text[:200]}")
        return 1

    # ---- 2, 3. Oldest first, and a part-cleared bill ------------------
    r = client.post(f"/api/accounts/{account_id}/payments", headers=head,
                    json={"amount": 130.0, "currency_code": "USD",
                          "method": "cash"})
    says(r.status_code == 200,
         "a payment covering more than one bill is taken",
         f"collecting 130.00 answered {r.status_code}: {r.text[:200]}")

    says(sale_state(shop_id, old_id) == "paid",
         f"the oldest bill is cleared first ({old_no})",
         f"{old_no} is {sale_state(shop_id, old_id)!r} - paying off an "
         f"account means oldest first, and a pharmacy whose books disagree "
         f"with the payer's about which month was settled cannot reconcile "
         f"them afterwards")
    says(sale_state(shop_id, mid_id) == "part_paid",
         "the next is part paid and still owed for the remainder",
         f"{mid_no} is {sale_state(shop_id, mid_id)!r} after taking 30 of "
         f"the 60 it owes")
    says(sale_state(shop_id, new_id) == "pending",
         "and the newest is untouched",
         f"{new_no} is {sale_state(shop_id, new_id)!r} although the money "
         f"ran out before it")

    # ---- 1. THE HEADLINE -----------------------------------------------
    held = drawer_holds(shop_id)
    says(abs(held - 130.00) < 0.005,
         "the money is in the cash office, to the cent",
         f"the cashier took 130.00 and the cash office says {held:,.2f}. "
         f"The bills cleared and the drawer did not, so somebody counts a "
         f"till that is wrong and has nothing on the sheet to explain it")

    owing = client.get(f"/api/accounts/{account_id}/owing", headers=head)
    left = owing.json().get("owed") if owing.status_code == 200 else None
    says(left is not None and abs(float(left) - 70.00) < 0.005,
         "and the account now owes exactly what is left",
         f"the account says {left!r} is owed, not 70.00")

    # ---- 4. An overpayment is still in the drawer ---------------------
    r = client.post(f"/api/accounts/{account_id}/payments", headers=head,
                    json={"amount": 100.0, "currency_code": "USD",
                          "method": "cash"})
    says(r.status_code == 200, "a payer may hand over more than is owed",
         f"overpaying answered {r.status_code}: {r.text[:160]}")
    if r.status_code == 200:
        body = r.json()
        says(abs(float(body.get("unallocated") or 0) - 30.00) < 0.005,
             "what no bill needed is held as credit on the account",
             f"unallocated is {body.get('unallocated')!r}, not 30.00")

    held = drawer_holds(shop_id)
    says(abs(held - 230.00) < 0.005,
         "and every cent of it is still on the cash-up sheet",
         f"the cashier has taken 230.00 in all and the sheet says "
         f"{held:,.2f}. The 30.00 that cleared no bill is in the drawer, "
         f"and a sheet that leaves it off turns it into an unexplained "
         f"overage somebody has to account for")

    # ---- 5, 6. A directed split, and a refused one --------------------
    fresh_id, fresh_no = a_bill(shop_id, branch_id, patient_id, account_id,
                                25.00, 2)
    r = client.post(f"/api/accounts/{account_id}/payments", headers=head,
                    json={"amount": 25.0, "currency_code": "USD",
                          "method": "cash",
                          "allocations": [{"sale_id": fresh_id,
                                           "amount": 25.0}]})
    says(r.status_code == 200 and sale_state(shop_id, fresh_id) == "paid",
         "a payer can say which bill the money is for",
         f"directing 25.00 at {fresh_no} answered {r.status_code} and left "
         f"it {sale_state(shop_id, fresh_id)!r} - a payer who says 'this is "
         f"for September' has to be able to")

    r = client.post(f"/api/accounts/{account_id}/payments", headers=head,
                    json={"amount": 500.0, "currency_code": "USD",
                          "method": "cash",
                          "allocations": [{"sale_id": new_id,
                                           "amount": 500.0}]})
    says(r.status_code == 400,
         "more against a bill than it owes is refused",
         f"500.00 was put against a bill of 40.00 ({r.status_code}) - the "
         f"excess belongs on the account as credit, not on a bill that did "
         f"not need it")

    # ---- 8. Credit is spent on a later bill, and no drawer moves -----
    #
    # The worry this checks is double counting: credit arrived on an earlier
    # day and was counted in that day's drawer. Spending it moves an amount
    # from that payment's unallocated part onto a tender on the SAME shift,
    # so the shift's total must not budge. If it rises, the pharmacy has
    # counted the same money twice and the till is over for no reason.
    before = drawer_holds(shop_id)
    later_id, later_no = a_bill(shop_id, branch_id, patient_id, account_id,
                                50.00, 0)
    from app import tenancy
    from app.database import job_session
    from app.services import account_collect

    with tenancy.unscoped():
        with job_session() as db:
            tenancy.set_current_pharmacy(shop_id)
            spent = account_collect.apply_credit(db, account_id)
            db.commit()
    says(abs(spent - 30.00) < 0.005,
         "money already paid is spent on a bill raised later",
         f"{spent:,.2f} of the 30.00 held on the account went onto "
         f"{later_no}. Money the payer has already handed over should not "
         f"be asked for twice")
    after = drawer_holds(shop_id)
    says(abs(after - before) < 0.005,
         "and spending it moves no drawer, because no money came in",
         f"the cash office went from {before:,.2f} to {after:,.2f} by "
         f"spending credit. No money arrived, so a till that now reads "
         f"higher is counting the same money twice")

    for line in ok:
        print(f"   ok   {line}")
    for line in bad:
        print(f"   FAIL {line}")
    print()
    if bad:
        print(f"FAIL  money collected on account can go missing "
              f"({len(bad)} fault(s)).")
        return 1
    print("ok  an account payment reaches the cash office and clears the "
          "right bills.")
    return 0


def plant() -> int:
    """Stop the allocation writing a tender, in a fresh process.

    The plant is the design mistake this guard exists to prevent, not a
    typo: the payment recorded in its own table and nowhere else. Every
    screen about the ACCOUNT still reads correctly - the bills clear, the
    balance drops - and only the drawer is wrong.
    """
    import subprocess

    target = ROOT / "backend" / "app" / "services" / "account_collect.py"
    # READ PRESERVING THE LINE ENDINGS, so the restore below puts the
    # file back byte for byte. Without `newline=""` here, `read_text`
    # translates on the way in and `write_text(..., newline="")` writes
    # back what it is holding - so a CRLF repo comes back LF and the
    # file is left rewritten end to end with no content change. A
    # whole-file line-ending diff is one nobody can review, and it sits
    # in the tree waiting for the next `git add -A` to sweep it into a
    # commit behind a real change.
    text = target.read_text(encoding="utf-8", newline="")

    needle = "        db.add(tender)\n"
    if needle not in text:
        needle = "        db.add(tender)\r\n"
    if needle not in text:
        print("plant: the tender write is not where it was. Look again "
              "before trusting this guard.")
        return 1
    broken = text.replace(needle, needle.replace("db.add(tender)",
                                                 "pass  # planted"), 1)

    target.write_text(broken, encoding="utf-8", newline="")
    try:
        env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
        done = subprocess.run(
            [sys.executable, "-B", "-E", str(Path(__file__).resolve())],
            capture_output=True, text=True, env=env, cwd=str(ROOT))
    finally:
        target.write_text(text, encoding="utf-8", newline="")

    caught = done.returncode != 0
    print(done.stdout[-1500:] if done.stdout else done.stderr[-800:])
    print()
    if caught:
        print("ok  the plant was caught: with the tender not written, the "
              "guard fails.")
        return 0
    print("FAIL  the plant was NOT caught. The guard passes whether or not "
          "the money reaches the drawer, so it is checking nothing.")
    return 1


if __name__ == "__main__":
    raise SystemExit(plant() if "--plant" in sys.argv else run())
