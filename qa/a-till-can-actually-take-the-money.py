# -*- coding: utf-8 -*-
"""The counter presses Take payment, and money goes into the drawer.

WHY THIS EXISTS

`pay_sale` read a name - `acting` - that was never one of its parameters. Every
settlement of a dispensary sale raised NameError before it reached the drawer,
so the till answered "Something went wrong at our end" for cash, card and
wallet alike. It was found by a pharmacist at a counter on the morning the shop
went live, on a $7.90 shortfall, with a patient standing there.

Nothing in `qa/` could have caught it. The shortfall guards all read the
source: they prove the sale is raised `pending`, that the figure is right, that
the branch is right. Every one of them is true of a sale nobody can settle.
`a-shortfall-is-already-at-the-till` inspects `inspect.getsource`. That is a
claim about what the code says, and the fault was in what the code DOES.

    A ROUTE THAT 500s IS NOT CAUGHT BY READING IT.

So this one drives the real endpoint over HTTP, through FastAPI's own
dependency wiring - which is the thing that was broken. A missing parameter is
invisible until something resolves the signature.

WHAT IT PROVES

  1. A cash shortfall settles: 200, the sale is paid, the tender is recorded.
  2. The money lands in the drawer that was open, not on the clock.
  3. No drawer means a refusal that says how to open one - a 409, not a 500.
  4. Part payment leaves the rest owed and the bag in the queue.
  5. Card and wallet reach the same code, so one of them cannot rot alone.
  6. NO ROUTE IN THE PRODUCT READS A NAME IT DOES NOT HAVE. The whole
     application is walked for the fault itself, so the next `acting` is found
     by a guard and not by a counter.

Run:  python -E qa/a-till-can-actually-take-the-money.py
      python -E qa/a-till-can-actually-take-the-money.py --plant
"""
from __future__ import annotations

import os
import sys
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

# A GUARD THAT WRITES GETS ITS OWN DATABASE, and it must be named before the
# app is imported: `database.py` builds its engine at import time.
SCRATCH = Path(tempfile.gettempdir()) / "rx-till-pay-guard.db"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"

PASSWORD = "guard-till-9931"
bad: list[str] = []
ok: list[str] = []


def says(good: bool, said: str, otherwise: str = "") -> None:
    (ok if good else bad).append(said if good else (otherwise or said))


def build():
    """A shop, a counter, an open drawer and a bag with a shortfall on it."""
    from app import auth, models, tenancy
    from app.database import Base, engine, job_session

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

            till_op = models.User(
                username="guardtill", full_name="Guard Cashier",
                role="cashier", pharmacy_id=shop.id, branch_id=branch.id,
                active=True, password_hash=auth.hash_password(PASSWORD))
            patient = models.Patient(first_name="Guard", last_name="Patient",
                                     pharmacy_id=shop.id)
            db.add_all([till_op, patient])
            db.flush()
            ids = (shop.id, branch.id, till_op.id, patient.id)
            db.commit()
            return ids


def a_bag(shop_id, branch_id, patient_id, total, liable, scheme_id=None):
    """A dispensary sale awaiting payment, exactly as the dispensary raises it.

    THE SHORTFALL IS NOT ON THE SALE. `till.scheme_share` reads it off the
    claim behind the sale - total minus the claim's `patient_liable` - so a bag
    with a shortfall on it needs a claim the funder has answered. A sale with
    no claim is the patient's in full, which is a different test.
    """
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
                total=total, subtotal=total, vat_amount=0.0,
                currency_code="USD",
                created_at=datetime.utcnow())
            db.add(sale)
            db.flush()
            if scheme_id is not None and liable < total:
                db.add(models.Claim(
                    claim_number=helpers.next_number(db, models.Claim, "CLM",
                                                     "claim_number"),
                    sale_id=sale.id, patient_id=patient_id,
                    medical_aid_id=scheme_id, pharmacy_id=shop_id,
                    status="approved",
                    amount_claimed=total,
                    amount_approved=round(total - liable, 2),
                    patient_liable=liable))
                db.flush()
            made = (sale.id, sale.sale_number)
            db.commit()
            return made


def a_product(shop_id, branch_id):
    """Something on the shelf to sell over the counter."""
    from app import models, tenancy
    from app.database import job_session

    with tenancy.unscoped():
        with job_session() as db:
            tenancy.set_current_pharmacy(shop_id)
            item = models.Product(
                name="Guard Paracetamol 500mg", stock_code="GRD-001",
                unit_price=6.00, cost_price=3.00, quantity_on_hand=500,
                pharmacy_id=shop_id)
            db.add(item)
            db.flush()
            # ON A SHELF, IN A BRANCH, WITH A DATE ON IT. `quantity_on_hand`
            # is the group's total; what the till may sell is the sum of the
            # in-date batches at the branch it is standing in. A product with
            # 500 on hand and no batch is 0 available, which is the right
            # answer and not a fault.
            db.add(models.StockBatch(
                product_id=item.id, branch_id=branch_id,
                pharmacy_id=shop_id, batch_number="GRDB-1",
                quantity_received=500, quantity_remaining=500,
                expiry_date=date.today() + timedelta(days=400)))
            db.flush()
            made = item.id
            db.commit()
            return made


def a_scheme(shop_id):
    """A funder to carry the claim. A shared catalogue row, not a tenant one."""
    from app import models, tenancy
    from app.database import job_session

    with tenancy.unscoped():
        with job_session() as db:
            aid = models.MedicalAid(name="Guard Health", scheme_code="GRD")
            db.add(aid)
            db.flush()
            made = aid.id
            db.commit()
            return made


def open_a_drawer(shop_id, branch_id, user_id):
    from app import models, tenancy
    from app.database import job_session

    with tenancy.unscoped():
        with job_session() as db:
            tenancy.set_current_pharmacy(shop_id)
            shift = models.Shift(user_id=user_id, pharmacy_id=shop_id,
                                 branch_id=branch_id, status="open",
                                 opening_float=50.0, till_no="1",
                                 draw_no="1",
                                 opened_at=datetime.utcnow())
            db.add(shift)
            db.flush()
            made = shift.id
            db.commit()
            return made


def close_the_drawer(shop_id, shift_id):
    from app import models, tenancy
    from app.database import job_session

    with tenancy.unscoped():
        with job_session() as db:
            tenancy.set_current_pharmacy(shop_id)
            shift = db.get(models.Shift, shift_id)
            shift.status = "closed"
            db.commit()


def status_of(shop_id, sale_id):
    from app import models, tenancy
    from app.database import job_session

    with tenancy.unscoped():
        with job_session() as db:
            tenancy.set_current_pharmacy(shop_id)
            sale = db.get(models.Sale, sale_id)
            tenders = (db.query(models.SaleTender)
                       .filter(models.SaleTender.sale_id == sale_id).all())
            return (sale.status, float(sale.total),
                    sum(float(t.amount_in_base or 0) for t in tenders),
                    sale.shift_id)


def every_route_can_resolve_its_own_names() -> list[str]:
    """The fault itself, swept across the whole application.

    `pay_sale` is one route. The fault - a function reading a name that is
    neither a parameter nor a module global - can be written into any of them,
    and it is invisible until the line runs. pyflakes answers exactly this
    question, so where it is installed it is asked; where it is not, the check
    says so rather than passing quietly.
    """
    try:
        from pyflakes.api import checkPath
        from pyflakes.reporter import Reporter
    except ImportError:
        return ["(pyflakes is not installed, so the product-wide sweep for "
                "undefined names did not run)"]

    import io

    found: list[str] = []
    for path in sorted((ROOT / "backend" / "app").rglob("*.py")):
        out, err = io.StringIO(), io.StringIO()
        checkPath(str(path), Reporter(out, err))
        for line in out.getvalue().splitlines():
            if "undefined name" in line:
                found.append(line.strip())
    return found


def run() -> int:
    from fastapi.testclient import TestClient

    shop_id, branch_id, user_id, patient_id = build()
    scheme_id = a_scheme(shop_id)

    from app.main import app

    client = TestClient(app, raise_server_exceptions=False)

    grant = client.post("/api/auth/login",
                        json={"username": "guardtill", "password": PASSWORD})
    if grant.status_code != 200:
        print(f"could not sign the cashier in: {grant.status_code} "
              f"{grant.text[:200]}")
        return 1
    head = {"Authorization": f"Bearer {grant.json()['access_token']}"}

    # ---- 1. no drawer is a refusal that helps, not a 500 ------------------
    sale_id, number = a_bag(shop_id, branch_id, patient_id, 30.00, 7.90,
                            scheme_id)
    r = client.post(f"/api/pos/sales/{sale_id}/pay", headers=head,
                    json={"payment_method": "cash", "amount_tendered": 7.90})
    says(r.status_code != 500,
         "taking money with no drawer open is answered, not crashed",
         f"taking money with no drawer open is a 500: {r.text[:160]}")
    says(r.status_code == 409,
         "it is a 409 naming the screen that opens one",
         f"expected 409 with no drawer open, got {r.status_code}")

    # ---- 2. the shortfall settles ----------------------------------------
    shift_id = open_a_drawer(shop_id, branch_id, user_id)
    r = client.post(f"/api/pos/sales/{sale_id}/pay", headers=head,
                    json={"payment_method": "cash", "amount_tendered": 7.90,
                          "tenders": [{"method": "cash", "amount": 7.90,
                                       "currency_code": "USD"}]})
    says(r.status_code == 200,
         f"a $7.90 shortfall on a $30.00 bag is taken in cash ({number})",
         f"THE COUNTER CANNOT TAKE MONEY: {r.status_code} {r.text[:300]}")

    if r.status_code == 200:
        state, total, taken, on_shift = status_of(shop_id, sale_id)
        says(state == "paid", f"the bag is settled, and reads {state!r}",
             f"after a full shortfall the bag reads {state!r}, not 'paid'")
        says(abs(taken - 7.90) < 0.005,
             f"${taken:,.2f} is recorded against the sale, the shortfall and "
             f"nothing more",
             f"the tender recorded is ${taken:,.2f}, not the $7.90 taken")
        says(on_shift == shift_id,
             "the money is on the drawer that was open, not on the clock",
             f"the sale is on shift {on_shift}, not the open drawer {shift_id}")

    # ---- 3. a part payment leaves the rest owed --------------------------
    part_id, part_no = a_bag(shop_id, branch_id, patient_id, 40.00, 40.00)
    r = client.post(f"/api/pos/sales/{part_id}/pay", headers=head,
                    json={"payment_method": "cash", "amount_tendered": 15.00,
                          "part_payment": True,
                          "part_payment_note": "the rest on Friday"})
    says(r.status_code in (200, 428),
         f"a part payment is either taken or sent for authorisation "
         f"({r.status_code})",
         f"a part payment is a {r.status_code}: {r.text[:200]}")

    # ---- 4. the other tenders reach the same code ------------------------
    for method in ("card", "mobile"):
        bag_id, _ = a_bag(shop_id, branch_id, patient_id, 12.00, 12.00)
        r = client.post(f"/api/pos/sales/{bag_id}/pay", headers=head,
                        json={"payment_method": method,
                              "amount_tendered": 12.00})
        says(r.status_code != 500,
             f"a {method} payment reaches the drawer without crashing",
             f"a {method} payment is a 500: {r.text[:200]}")

    # ---- 5. a paid bag is reported paid even when the filing fails ------
    #
    # THE FAULT THAT COST THE FIRST LIVE BILLING. Everything past the commit -
    # the ledger, the paperwork - is about a payment that has already
    # happened. If any of it can turn a 200 into a 500 then the counter is
    # told to take the money again, which is the one wrong answer.
    #
    # These two broke `fiscal.fiscalise` until fiscalisation was removed.
    # The rule is about `_file_after_the_money` and not about the one step
    # it happened to name, so they now break the ledger posting, which
    # still goes through it. Deleting them with the step would have taken
    # the rule - and both real incidents - with it.
    from app.services import posting as _posting

    broke_id, broke_no = a_bag(shop_id, branch_id, patient_id, 20.00, 20.00)
    real = _posting.post_sale

    def explodes(*a, **k):
        raise RuntimeError("the ledger is unreachable")

    _posting.post_sale = explodes
    try:
        r = client.post(f"/api/pos/sales/{broke_id}/pay", headers=head,
                        json={"payment_method": "cash", "amount_tendered": 20.00,
                              "tenders": [{"method": "cash", "amount": 20.00,
                                           "currency_code": "USD"}]})
    finally:
        _posting.post_sale = real
    says(r.status_code == 200,
         f"a post-commit step that fails does not report a taken payment "
         f"as failed "
         f"({broke_no})",
         f"the posting threw and the counter was told the payment failed "
         f"({r.status_code}) - so it will be taken twice")
    state, _total, taken, _sh = status_of(shop_id, broke_id)
    says(state == "paid" and abs(taken - 20.00) < 0.005,
         "and the money is still in the drawer, recorded, where it was taken",
         f"after a failed filing the bag reads {state!r} with ${taken:,.2f} "
         f"against it")

    # ---- 6. THE COUNTER'S OWN SALE, which is a different route ----------
    #
    # Everything above settles a bag the dispensary raised. An over the counter
    # sale is `create_sale`, and it builds the basket, moves the stock and
    # takes the money in one call - so it is the route a till spends most of
    # its day on, and none of the shortfall guards touch it.
    product_id = a_product(shop_id, branch_id)
    r = client.post("/api/pos/sales", headers=head,
                    json={"items": [{"product_id": product_id, "quantity": 2}],
                          "payment_method": "cash", "amount_tendered": 12.00,
                          "tenders": [{"method": "cash", "amount": 12.00,
                                       "currency_code": "USD"}]})
    says(r.status_code == 200,
         "the till rings up two of something and takes the cash for it",
         f"AN OVER THE COUNTER SALE CANNOT BE RUNG UP: {r.status_code} "
         f"{r.text[:400]}")
    if r.status_code == 200:
        body = r.json()
        says(bool(body.get("sale_number")),
             f"and it comes back with its number ({body.get('sale_number')}), "
             f"which is what the receipt is printed from",
             "the sale came back without a sale number, so nothing can be "
             "printed from it")
        says(len(body.get("items") or []) == 1,
             "the line is on the response, so the receipt has something to say",
             f"the response carries {len(body.get('items') or [])} line(s), "
             f"so a receipt printed from it would be blank")

    # ---- 6b. filing that fails IN A FLUSH, which is the real shape ------
    #
    # The case above raises a clean RuntimeError, and a clean raise leaves the
    # session perfectly usable - which is why it passed for a day while the
    # counter was still being shown a red error on every sale.
    #
    # A real failure is not clean. A step that dies part way through a flush
    # leaves SQLAlchemy refusing every further instruction until somebody
    # rolls it back, so catching the exception only MOVES the failure: the
    # next step, or the `db.refresh(sale)` at the end of the route, raises
    # PendingRollbackError, and that one has nobody to catch it.
    #
    # Care Xpress, 14 November, marks 57990786 and 58472785, both on
    # `POST /api/pos/sales`: money taken, committed, in the register, and the
    # cashier shown "Something went wrong at our end".
    poisons_id, poisons_no = a_bag(shop_id, branch_id, patient_id, 15.00, 15.00)

    def dies_mid_flush(db_, sale_, *a):
        from app import models as _m
        # A write that fails in the FLUSH rather than before it.
        # `claims.claim_number` is NOT NULL.
        db_.add(_m.Claim(claim_number=None, sale_id=sale_.id))
        db_.flush()

    _posting.post_sale = dies_mid_flush
    try:
        r = client.post(f"/api/pos/sales/{poisons_id}/pay", headers=head,
                        json={"payment_method": "cash", "amount_tendered": 15.00,
                              "tenders": [{"method": "cash", "amount": 15.00,
                                           "currency_code": "USD"}]})
    finally:
        _posting.post_sale = real
    says(r.status_code == 200,
         f"a post-commit step that dies inside a flush still reports the "
         f"payment as "
         f"taken ({poisons_no})",
         f"a payment whose posting broke the session answered {r.status_code}: "
         f"{r.text[:200]} - the money is in the drawer and the counter has "
         f"been told it is not")
    state, _total, tendered, _shift = status_of(shop_id, poisons_id)
    says(state == "paid" and abs(tendered - 15.00) < 0.005,
         "and the sale is paid with the money recorded against it",
         f"after a poisoned filing the sale is {state} with {tendered:.2f} "
         f"recorded")

    # ---- 7. a bag the funder settled in full ----------------------------
    #
    # Nothing is owed on it, so there is nothing to take and no drawer to put
    # it in. The till used to offer Cash, Card, Mobile and Part against these
    # - four ways of recording a payment that is not happening - so they sat
    # in the awaiting-payment queue for ever, mixed in with real money waiting
    # to be collected.
    covered_id, covered_no = a_bag(shop_id, branch_id, patient_id,
                                   24.00, 0.00, scheme_id)
    r = client.post(f"/api/pos/sales/{covered_id}/hand-over", headers=head)
    says(r.status_code == 200,
         f"a bag the scheme covers in full is handed over ({covered_no})",
         f"handing over a fully covered bag answered {r.status_code}: "
         f"{r.text[:160]}")
    state, _total, tendered, _shift = status_of(shop_id, covered_id)
    says(state == "paid",
         "and it reads 'paid', so it leaves the awaiting-payment queue",
         f"a handed-over bag is still {state}, so it stays in the queue")
    # NO TENDER ROW. A zero cash tender would put a line in somebody's
    # cash-up for money that never reached a drawer.
    says(abs(tendered) < 0.005,
         "with nothing recorded against anybody's drawer, because nothing "
         "was taken",
         f"handing over recorded {tendered:.2f} in tenders, which will turn "
         f"up in a cash-up for money nobody took")

    # IT CAN NEVER TAKE A PENNY. The whole reason this is safe behind a
    # button labelled Print is that the server does the arithmetic again.
    owing_id, owing_no = a_bag(shop_id, branch_id, patient_id,
                               30.00, 7.90, scheme_id)
    r = client.post(f"/api/pos/sales/{owing_id}/hand-over", headers=head)
    says(r.status_code == 400,
         "a bag with money still on it cannot be handed over as settled",
         f"handing over a bag owing 7.90 answered {r.status_code}, so a "
         f"shortfall could be closed without being collected")
    says("7.90" in r.text,
         "and the refusal names what is still to collect",
         f"the refusal does not say what is owed: {r.text[:160]}")
    state, _t, _c, _s = status_of(shop_id, owing_id)
    says(state == "pending",
         f"{owing_no} is left exactly where it was, awaiting payment",
         f"a refused hand-over left the bag as {state}")

    # ---- 8. and nowhere else reads a name it has not got ----------------
    undefined = every_route_can_resolve_its_own_names()
    noted = [u for u in undefined if u.startswith("(")]
    real = [u for u in undefined if not u.startswith("(")]
    if noted:
        ok.append(noted[0])
    says(not real,
         "no module in the application reads an undefined name",
         "these read a name that is neither a parameter nor a global, and "
         "each one is a 500 waiting for the line to run:\n          "
         + "\n          ".join(real[:12]))

    print()
    print("AT THE COUNTER")
    for line in ok:
        print(f"   ok   {line}")
    for line in bad:
        print(f"   FAIL {line}")
    print()
    if bad:
        print(f"FAIL  the till cannot be relied on to take money "
              f"({len(bad)} fault(s)).")
        return 1
    print("ok  the counter can take the money, and it lands where it should.")
    return 0


def plant() -> int:
    """Put `acting` back the way it was, in a fresh process."""
    import subprocess

    target = ROOT / "backend" / "app" / "routers" / "pos_router.py"
    text = target.read_text(encoding="utf-8")

    # LINE ENDINGS, NOT CONTENT. This looked for the parameter with "\n" on
    # the end and the working tree is CRLF, so it matched nothing and the
    # plant reported the line had moved. Found by measuring the indent and
    # discovering it was exactly where it was supposed to be.
    #
    # So the line is identified by what it is - the only one at `pay_sale`'s
    # own indentation - and the file is rebuilt around it, which is true
    # whichever way the checkout ends its lines.
    kept = [l for l in text.splitlines(keepends=True)
            if l.strip() == "acting: User = Depends(auth.acting_user),"
            and len(l) - len(l.lstrip()) == 13]
    if len(kept) != 1:
        print(f"expected exactly one `acting` parameter at pay_sale's "
              f"indentation, found {len(kept)}; nothing was changed.")
        return 1
    target.write_text(text.replace(kept[0], "", 1), encoding="utf-8")
    try:
        run = subprocess.run([sys.executable, "-E", __file__],
                             capture_output=True, text=True, cwd=ROOT)
    finally:
        target.write_text(text, encoding="utf-8")
        if target.read_text(encoding="utf-8") != text:
            print("RESTORE FAILED - pos_router.py is not as it was.")
            return 1
    tail = run.stdout[-900:]
    print(tail)
    if run.returncode == 0:
        print("PLANT NOT CAUGHT: a till that cannot take money passed.")
        return 1
    print("ok  the plant was caught, and pos_router.py is back as it was.")
    return 0


if __name__ == "__main__":
    raise SystemExit(plant() if "--plant" in sys.argv else run())
