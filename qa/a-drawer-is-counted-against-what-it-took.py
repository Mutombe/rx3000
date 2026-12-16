# -*- coding: utf-8 -*-
"""A drawer is counted against what it took, not what the bill said.

WHAT WENT WRONG

A sale settled through the single-amount path - one cash figure or one card
swipe, which is most of them - writes no `SaleTender` row, so the cash-up reads
the sale itself. It read `Sale.total`, which is right for exactly as long as a
till only ever takes the whole bill.

A claim answered at the counter ends that. INV261200763 at Chinamano totalled
$154.00; CELLMED ZESA GROUP answered PARTIAL, the patient handed over $21.00
for the shortfall and the scheme owes the other $133.00 by bank transfer weeks
later. The cash-up sheet asked Charmaine for $154.00 against a drawer holding
$21.00 and reported her $133.00 short.

Seventeen claimed sales over three weeks, $814.36 of invented shortage, all at
the one branch that answers claims at the till. A cash-up that accuses people
of what the software got wrong is worse than no cash-up: the real shortfalls
get lost in the noise.

WHAT IS CHECKED

  a claimed sale          counted at the shortfall the patient handed over,
                          not at the bill the scheme is paying most of.
  change comes back out   a $20 note against a $7 sale leaves $7 behind.
  an ordinary sale        is unchanged, which is most of the day.
  a part payment          counted at what was found, as it already was.
  nothing recorded        falls back to the total - an imported sale and every
                          seeded sale in the demonstration tenant has no
                          tendered figure at all, and must not read as an
                          empty drawer.
  tenders still win       a sale with a breakdown is read from the breakdown.

Run: python qa/a-drawer-is-counted-against-what-it-took.py [--plant]
"""
from __future__ import annotations

import os
import pathlib
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta

ROOT = pathlib.Path(__file__).resolve().parents[1]
SERVICE = ROOT / "backend" / "app" / "services" / "cashup.py"

sys.path.insert(0, str(ROOT / "backend"))

SCRATCH = pathlib.Path(tempfile.gettempdir()) / "a-drawer-counted.sqlite"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
os.environ.setdefault("SECRET_KEY", "a-guard-key-nobody-ships")


def faults() -> list[str]:
    from app import branch_scope, models, tenancy              # noqa: E402
    from app.database import Base, SessionLocal, engine        # noqa: E402
    from app.services import cashup                            # noqa: E402

    Base.metadata.create_all(engine)
    opened = datetime.utcnow() - timedelta(hours=4)

    with tenancy.unscoped(), branch_scope.every_branch():
        db = SessionLocal()
        tenancy.stamp(db)
        branch_scope.stamp(db)
        group = models.Pharmacy(name="Guard Pharmacies")
        db.add(group)
        db.flush()
        gid = group.id
        branch = models.Branch(name="Counter", code="CNT", pharmacy_id=gid)
        db.add(branch)
        db.flush()
        bid = branch.id
        person = models.User(username="charmaine", password_hash="x",
                             full_name="Charmaine", role="cashier",
                             branch_id=bid, pharmacy_id=gid)
        db.add(person)
        db.flush()
        shift = models.Shift(user_id=person.id, branch_id=bid,
                             pharmacy_id=gid, opened_at=opened,
                             opening_float=0.0)
        db.add(shift)
        db.flush()
        sid = shift.id

        def sale(number, **how):
            row = models.Sale(sale_number=number, pharmacy_id=gid,
                              branch_id=bid, shift_id=sid, cashier_id=person.id,
                              currency_code="USD",
                              created_at=opened + timedelta(minutes=10), **how)
            db.add(row)
            db.flush()
            return row

        #: `MedicalAid` is not a TenantMixin - it has no pharmacy_id - and
        #: `claims.medical_aid_id` is NOT NULL, so the scheme has to exist
        #: before the claim can.
        aid = models.MedicalAid(name="CELLMED GUARD SCHEME",
                                scheme_code="GUARD", currency_code="USD")
        db.add(aid)
        db.flush()
        patient = models.Patient(pharmacy_id=gid, first_name="A",
                                 last_name="B")
        db.add(patient)
        db.flush()

        #: THE ONE THE REPORT WAS ABOUT. The scheme answered partial, the
        #: patient paid the shortfall, and the rest is a receivable.
        claimed = sale("INV-CLAIMED", status="paid", payment_method="cash",
                       total=154.0, amount_tendered=21.0, change_due=0.0,
                       patient_id=patient.id)
        db.add(models.Claim(sale_id=claimed.id, pharmacy_id=gid,
                            patient_id=patient.id,
                            medical_aid_id=aid.id,
                            claim_number="CLM-GUARD", status="partial",
                            amount_claimed=153.0, amount_approved=132.86,
                            currency_code="USD"))
        # A twenty against a seven: thirteen goes back over the counter.
        sale("INV-CHANGE", status="paid", payment_method="cash",
             total=7.0, amount_tendered=20.0, change_due=13.0)
        # The ordinary case, which must not move.
        sale("INV-EXACT", status="paid", payment_method="cash",
             total=10.0, amount_tendered=10.0, change_due=0.0)
        # What the patient could find today.
        sale("INV-PART", status="part_paid", payment_method="cash",
             total=60.0, amount_tendered=20.0, change_due=0.0,
             patient_id=patient.id)
        #: NOTHING RECORDED, WHICH IS NOT NOUGHT TAKEN. Imported trade and the
        #: whole demonstration tenant look like this.
        sale("INV-IMPORTED", status="paid", payment_method="cash",
             total=25.0, amount_tendered=0.0, change_due=0.0)
        # A card swipe, settled at the amount due with no change.
        sale("INV-CARD", status="paid", payment_method="card",
             total=40.0, amount_tendered=40.0, change_due=0.0)
        #: WITH A BREAKDOWN, which is the branch above this one: the tender
        #: rows are the money and the sale is not consulted at all. Written
        #: here so a change to the fallback cannot quietly swallow them.
        broken = sale("INV-TENDERED", status="paid", payment_method="cash",
                      total=33.0, amount_tendered=100.0, change_due=67.0)
        db.add(models.SaleTender(sale_id=broken.id, pharmacy_id=gid,
                                 method="cash", currency_code="USD",
                                 amount=100.0, amount_in_base=100.0,
                                 rate_used=1.0, is_change=False, shift_id=sid))
        db.add(models.SaleTender(sale_id=broken.id, pharmacy_id=gid,
                                 method="cash", currency_code="USD",
                                 amount=-67.0, amount_in_base=-67.0,
                                 rate_used=1.0, is_change=True, shift_id=sid))
        # A dispensing nobody has paid for yet. Takes nothing, either way.
        sale("INV-WAITING", status="pending", payment_method="cash",
             total=80.0, amount_tendered=0.0, change_due=0.0)
        db.commit()
        db.close()

    token = tenancy.set_current_pharmacy(gid)
    try:
        with branch_scope.every_branch():
            db = SessionLocal()
            tenancy.stamp(db)
            branch_scope.stamp(db)
            shift = db.get(models.Shift, sid)
            totals = cashup.system_totals(db, shift)
            per_instrument = cashup.instrument_totals(db, shift)
            db.close()
    finally:
        tenancy.reset_current_pharmacy(token)

    #   claimed    21   the shortfall, not the 154 bill
    #   change      7   the 20 less the 13 handed back
    #   exact      10
    #   part       20
    #   imported   25   the fallback
    #   tendered   33   read from its two tender rows
    #   waiting     0   not settled
    WANT_CASH = 21.0 + 7.0 + 10.0 + 20.0 + 25.0 + 33.0
    WANT_CARD = 40.0

    out: list[str] = []
    cash = round(float(totals.get("cash", 0.0)), 2)
    if abs(cash - WANT_CASH) > 0.01:
        over = round(cash - WANT_CASH, 2)
        out.append(
            f"the cash-up expects {cash:.2f} in a drawer that took "
            f"{WANT_CASH:.2f} - {over:+.2f}. A claimed sale puts the patient's "
            f"shortfall in the drawer and leaves the scheme's share as a "
            f"receivable; counting the whole bill accuses the cashier of a "
            f"shortage the software invented")
    card = round(float(totals.get("card", 0.0)), 2)
    if abs(card - WANT_CARD) > 0.01:
        out.append(f"the card column reads {card:.2f} against {WANT_CARD:.2f}")

    by_cash = round(sum(r["in_base"] for r in per_instrument
                        if r.get("method") == "cash"), 2)
    if abs(by_cash - WANT_CASH) > 0.01:
        out.append(
            f"the per-instrument sheet reads {by_cash:.2f} where the shift "
            f"sheet reads {cash:.2f} against {WANT_CASH:.2f} - the two sheets "
            f"are the same money and a supervisor reads them side by side")

    #: AND THE TWO FORMS OF THE RULE AGREE, ROW FOR ROW.
    #:
    #: `what_reached_the_drawer()` is SQL, for a sheet built as a query.
    #: `reached_the_drawer()` is Python, for the two readers that walk sales
    #: already loaded - including the figure on an OPEN drawer's own screen.
    #: They are two copies of one idea, and two copies of an idea do not stay
    #: equal on their own: the Python one answered `sale.total` for months
    #: after the SQL one was corrected, so a cashier watched her open drawer
    #: claim 154.00 while the committed sheet behind it said 21.00.
    #:
    #: Asked of every sale in the fixture rather than of a chosen one, because
    #: the disagreement will be in the case nobody thought of.
    token = tenancy.set_current_pharmacy(gid)
    try:
        with branch_scope.every_branch():
            db = SessionLocal()
            tenancy.stamp(db)
            branch_scope.stamp(db)
            in_sql = dict(db.query(models.Sale.sale_number,
                                   cashup.what_reached_the_drawer()).all())
            for row in db.query(models.Sale).all():
                mine = round(cashup.reached_the_drawer(row), 2)
                theirs = round(float(in_sql.get(row.sale_number) or 0.0), 2)
                if abs(mine - theirs) > 0.005:
                    out.append(
                        f"the two forms of the rule disagree on "
                        f"{row.sale_number}: the query makes it {theirs:.2f} "
                        f"and the same rule in Python makes it {mine:.2f}, so "
                        f"the sheet and the open drawer's own screen would "
                        f"show a counter two different figures")
            db.close()
    finally:
        tenancy.reset_current_pharmacy(token)
    return out


#: The two forms of the one rule, quoted as the source now reads them, so a
#: plant that can no longer be applied is reported rather than passing. Each
#: plant names ONE clause: a comment sits between the two in the source, and a
#: needle spanning both would stop matching the day anybody explains
#: themselves - reported as "the source has moved on", not as a miss.
HEAD = "        (tendered > 0, tendered - func.coalesce(Sale.change_due, 0.0)),\n"
NEW_TAIL = ("        else_=Sale.total - func.coalesce(Sale.loyalty_points_redeemed, 0)\n"
            "        * LOYALTY_POINT_VALUE)")

PLANTS = [
    (SERVICE,
     HEAD,
     "",
     "a settled sale goes back to being counted at its total",
     "accuses the cashier"),
    (SERVICE,
     NEW_TAIL,
     "        else_=tendered - func.coalesce(Sale.change_due, 0.0))",
     "the fallback goes, so an imported sale reads as an empty drawer",
     "in a drawer that took"),
    (SERVICE,
     HEAD.rstrip("\n"),
     "        (tendered > 0, tendered),",
     "change handed back is counted as still being in the drawer",
     "in a drawer that took"),
    #: The bug the Python twin actually had, planted back. It answered
    #: `sale.total` for months after the query was corrected, so the figure on
    #: an open drawer and the figure on the committed sheet behind it were two
    #: different numbers about the same money.
    (SERVICE,
     "    tendered = float(sale.amount_tendered or 0.0)\n"
     "    if sale.status == \"part_paid\":",
     "    tendered = 0.0\n"
     "    if sale.status == \"part_paid\":",
     "the Python twin drifts back to reading the bill",
     "two forms of the rule disagree"),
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
                print("    " + said.strip().replace("\n", "\n    ")[:900])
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
        print("PASS: the drawer is counted against what it took - the "
              "shortfall on a claimed sale, the total on an ordinary one, "
              "and the tenders where there are any.")
    raise SystemExit(1 if problems else 0)
