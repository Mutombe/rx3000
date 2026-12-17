# -*- coding: utf-8 -*-
"""A quotation says what has been paid and what is left, and becomes a bill once.

WHAT THIS IS FOR

Asked for: "how can we implement a way to indicate what the customer has
already paid in our quotation fields, we need it - and we should be able to
convert the quotation to an invoice as well."

TWO THINGS, AND THE SECOND ONE IS WHERE THE MONEY IS.

A DEPOSIT IS A FACT ABOUT THE DOCUMENT, NOT A TENDER. Nobody's drawer moved
in this system when the customer paid it; we are repeating a receipt somebody
else issued. So it lives on the quotation as a figure and a note, it prints,
and it is subtracted - and it is NOT written in as a payment, because that
would put money in a drawer nobody opened and the cash office would be short
by exactly that much at the end of the day.

THE ARITHMETIC IS DONE ONCE. `quotation.facts` is read by the screen, the PDF
and the Word file. A balance worked out on the editor and again in the
document is two subtractions that agree until somebody changes the tax rate.

AN INVOICE IS A SALE, raised and not yet paid - the same row the counter
already makes, so it joins the awaiting-payment list and is settled at a till
like anything else. Deliberately not a second kind of document with its own
numbering: two systems that both think they are the bill is how a customer
gets chased for one they have already paid.

WHAT IS CHECKED, by calling the endpoints

  the balance        is the bill less what was paid, including the tax.
  nought is nought   a quotation with no deposit reports no balance line to
                     draw, so a document cannot print "less paid 0.00".
  an overpayment     is reported as itself and never as a negative balance,
                     which would invite a refund at a confused counter.
  a free-text line   refuses the invoice BY NAME. A sale line has to name a
                     product - `SaleItem.product_id` is NOT NULL - so without
                     the check the insert raises and the endpoint answers a
                     500 and a reference number, which tells the person
                     nothing they can act on. Measured, not assumed: the
                     plant for this produces exactly that.
  the invoice        is raised unpaid, carries the quotation's number, and
                     totals what the quotation totalled.
  the deposit        is NOT settled by the conversion - no tender is written.
  twice is refused   a second invoice for one quotation is a double bill.

Run: python qa/a-quotation-says-what-is-left-to-pay.py [--plant]
"""
from __future__ import annotations

import atexit
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
ROUTER = ROOT / "backend" / "app" / "routers" / "quotations_router.py"
FACTS = ROOT / "backend" / "app" / "services" / "quotation.py"

sys.path.insert(0, str(ROOT / "backend"))

SCRATCH = (pathlib.Path(tempfile.gettempdir())
           / f"quote-balance-{os.getpid()}.sqlite")
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
os.environ.setdefault("SECRET_KEY", "a-guard-key-nobody-ships")


def _sweep_up() -> None:
    try:
        SCRATCH.unlink(missing_ok=True)
    except OSError:
        pass


atexit.register(_sweep_up)

PASSWORD = "Guard-Quote-5512"


def faults() -> list[str]:
    from fastapi.testclient import TestClient
    from app import branch_scope, models, tenancy
    from app.auth import hash_password
    from app.database import Base, SessionLocal, engine

    Base.metadata.create_all(engine)
    with tenancy.unscoped(), branch_scope.every_branch():
        db = SessionLocal()
        tenancy.stamp(db)
        branch_scope.stamp(db)
        shop = models.Pharmacy(name="Guard Group")
        db.add(shop)
        db.flush()
        branch = models.Branch(name="Guard Shop", code="GS",
                               pharmacy_id=shop.id, is_default=True,
                               active=True)
        db.add(branch)
        db.flush()
        db.add(models.User(username="guardquoter",
                           password_hash=hash_password(PASSWORD),
                           full_name="Guard Quoter", role="manager",
                           user_type="staff", active=True,
                           branch_id=branch.id, pharmacy_id=shop.id))
        thing = models.Product(name="Guard Giving Set", pharmacy_id=shop.id,
                               active=True, unit_price=10.0)
        db.add(thing)
        db.commit()
        ids = (shop.id, branch.id, thing.id)
        db.close()
    shop_id, branch_id, thing_id = ids

    from app.main import app

    client = TestClient(app, raise_server_exceptions=False)
    bad: list[str] = []
    grant = client.post("/api/auth/login",
                        json={"username": "guardquoter", "password": PASSWORD})
    if grant.status_code != 200:
        return [f"could not sign in: {grant.status_code} {grant.text[:120]}"]
    head = {"Authorization": f"Bearer {grant.json()['access_token']}"}

    made = client.post("/api/quotations", headers=head,
                       json={"customer_name": "Guard Clinic"})
    if made.status_code not in (200, 201):
        return [f"a quotation could not be raised: {made.status_code} "
                f"{made.text[:200]}"]
    qid = made.json().get("id")
    if not qid:
        return ["the new quotation came back with no id"]

    # 10 x 10.00 = 100.00, plus 10% tax = 110.00 due.
    client.post(f"/api/quotations/{qid}/lines", headers=head,
                json={"product_id": thing_id, "description": "Giving set",
                      "quantity": 10, "unit_price": 10.0})
    client.patch(f"/api/quotations/{qid}", headers=head,
                 json={"tax_percent": 10})

    def facts() -> dict:
        got = client.get(f"/api/quotations/{qid}", headers=head)
        return got.json() if got.status_code == 200 else {}

    # ---- nothing paid, so nothing to subtract ---------------------------
    now = facts()
    if abs(float(now.get("due", 0)) - 110.0) > 0.01:
        bad.append(f"the bill is {now.get('due')}, not 110.00 - the rest of "
                   f"this guard is measuring the wrong thing")
        return bad
    if float(now.get("paid", -1)) != 0.0:
        bad.append(f"a quotation with no deposit reports paid "
                   f"{now.get('paid')}, so a document would print "
                   f"'less paid 0.00'")
    if abs(float(now.get("balance", 0)) - 110.0) > 0.01:
        bad.append(f"with nothing paid the balance is {now.get('balance')} "
                   f"rather than the whole bill")

    # ---- a deposit comes off, tax and all -------------------------------
    client.patch(f"/api/quotations/{qid}", headers=head,
                 json={"amount_paid": 40, "paid_note": "deposit, EcoCash"})
    now = facts()
    if abs(float(now.get("paid", 0)) - 40.0) > 0.01:
        bad.append(f"the deposit reads {now.get('paid')} rather than 40.00")
    if abs(float(now.get("balance", 0)) - 70.0) > 0.01:
        bad.append(
            f"the balance is {now.get('balance')} where 110.00 was billed "
            f"and 40.00 paid. It has to come off the figure WITH tax, "
            f"because that is the figure the customer was asked for")
    if (now.get("paid_note") or "") != "deposit, EcoCash":
        bad.append("how the deposit was paid is not carried, so the document "
                   "can say an amount but not what it was")

    # ---- more than the bill is said, not negated ------------------------
    client.patch(f"/api/quotations/{qid}", headers=head,
                 json={"amount_paid": 150})
    now = facts()
    if float(now.get("balance", -1)) < 0:
        bad.append(
            f"an overpayment produced a balance of {now.get('balance')}. A "
            f"negative balance on a quotation invites a customer to ask for "
            f"money at a counter that knows nothing about it")
    if abs(float(now.get("overpaid", 0)) - 40.0) > 0.01:
        bad.append(f"the overpayment is reported as {now.get('overpaid')} "
                   f"rather than 40.00, so the screen cannot say so")
    client.patch(f"/api/quotations/{qid}", headers=head,
                 json={"amount_paid": 40})

    # ---- a line that is not a product stops the invoice, by name --------
    client.post(f"/api/quotations/{qid}/lines", headers=head,
                json={"description": "Delivery to Bulawayo", "quantity": 1,
                      "unit_price": 0.0})
    refused = client.post(f"/api/quotations/{qid}/invoice", headers=head)
    if refused.status_code == 200:
        bad.append(
            "a quotation carrying a typed-in line was invoiced anyway, so "
            "that line is dropped and the customer is billed for less than "
            "they agreed to")
    elif "Delivery to Bulawayo" not in refused.text:
        #: WHAT HAPPENS WITHOUT THE CHECK, measured rather than assumed.
        #: `SaleItem.product_id` is NOT NULL, so the insert raises and the
        #: endpoint answers 500 with a reference number. The line is not
        #: quietly dropped - it is worse than that in one way and better in
        #: another, and either way the person is told nothing they can act
        #: on. The refusal has to name the line, which is a thirty-second
        #: fix on the quotation.
        bad.append(
            f"the refusal does not name the line to fix "
            f"({refused.status_code}): {refused.text[:120]}")

    # ---- with that line gone, it becomes a bill -------------------------
    got = client.get(f"/api/quotations/{qid}", headers=head).json()
    loose = [l for l in got.get("lines", [])
             if not l.get("is_heading") and not l.get("product_id")]
    for l in loose:
        client.delete(f"/api/quotations/{qid}/lines/{l['id']}", headers=head)

    billed = client.post(f"/api/quotations/{qid}/invoice", headers=head)
    if billed.status_code != 200:
        bad.append(f"a quotation of catalogue lines could not be invoiced: "
                   f"{billed.status_code} {billed.text[:200]}")
        return bad
    out = billed.json()
    if not str(out.get("sale_number", "")).startswith("INV"):
        bad.append(f"the invoice has no sale number: {out}")

    with tenancy.unscoped(), branch_scope.every_branch():
        db = SessionLocal()
        tenancy.stamp(db)
        branch_scope.stamp(db)
        sale = db.get(models.Sale, out.get("sale_id"))
        if sale is None:
            bad.append("the invoice reported a sale that is not there")
        else:
            if sale.status == "paid":
                bad.append(
                    "the invoice was raised as PAID. Nobody has paid it - it "
                    "belongs on the awaiting-payment list until a till takes "
                    "the money")
            if abs(float(sale.total or 0) - 110.0) > 0.01:
                bad.append(f"the invoice totals {sale.total} where the "
                           f"quotation came to 110.00")
            tenders = (db.query(models.SaleTender)
                       .filter(models.SaleTender.sale_id == sale.id).count())
            if tenders:
                bad.append(
                    "converting the quotation wrote a TENDER for the "
                    "deposit. No drawer opened here; the cash office would "
                    "be short by exactly that much tonight")
            if "QT-" not in (sale.client_ref or ""):
                bad.append("the invoice does not carry the quotation it came "
                           "from, so the two cannot be put back together")
        db.close()

    # ---- and only once --------------------------------------------------
    again = client.post(f"/api/quotations/{qid}/invoice", headers=head)
    if again.status_code == 200:
        bad.append("the same quotation was invoiced twice, which is a "
                   "customer billed twice for one order")
    return bad


PLANTS = [
    (FACTS,
     "    paid = round(min(max(float(row.amount_paid or 0.0), 0.0), due), 2)",
     "    paid = 0.0",
     "the deposit stops coming off the bill",
     "where 110.00 was billed"),
    (FACTS,
     "    balance = round(due - paid, 2)",
     "    balance = round(total - paid, 2)",
     "the balance is taken off the figure before tax",
     "that is the figure the customer was asked for"),
    (ROUTER,
     "    loose = [l for l in lines if not l.product_id]",
     "    loose = []",
     "a typed-in line is no longer refused by name",
     "the refusal does not name the line to fix"),
    (ROUTER,
     '        status="pending",',
     '        status="paid",',
     "the invoice is raised as already paid",
     "raised as PAID"),
]


def plant() -> int:
    bad = 0
    for path, find, hurt_with, label, must_say in PLANTS:
        original = path.open(encoding="utf-8", newline="").read()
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
            done = subprocess.run([sys.executable, "-E", str(pathlib.Path(__file__))],
                                  capture_output=True, text=True, env=env)
            said = done.stdout + done.stderr
            if done.returncode == 0:
                print(f"  MISSED  {label}")
                bad += 1
            elif must_say not in said:
                print(f"  CAUGHT BUT SAID THE WRONG THING  {label}")
                print("    " + said.strip().replace("\n", "\n    ")[:500])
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
        print("PASS: a quotation says what was paid and what is left, and "
              "becomes an unpaid bill once, without moving any money.")
    raise SystemExit(1 if problems else 0)
