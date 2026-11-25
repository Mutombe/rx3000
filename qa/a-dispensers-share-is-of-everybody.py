"""Asking about one dispenser does not make them the whole dispensary.

WHY THIS IS THE ONE TO GUARD

Asked for from the counter: "we need a time filter and user[pharmacist
filter], in the dispensary perfomance page." The panel it narrows carries a
Share column - what portion of the dispensary's work was this person's - and
there is one obvious way to build a user filter and it destroys that column.

Push the filter down into the query and every figure that is a proportion of
everybody becomes a proportion of the one person asked about. The table then
reads 100% for whoever you select. Nothing looks broken. A manager checking
whether a locum is carrying their weight is told the locum did all of it, and
the only way to notice is to add up the shares of two separate screens.

So the narrowing happens AFTER the shares are worked out, in the endpoint,
and this guard holds that:

  1. over a range, the shares of everybody add to a hundred;
  2. asking about one dispenser returns that dispenser's row UNCHANGED -
     same scripts, same value, same share - not a recomputed one;
  3. the range actually narrows: work outside it is not counted, and a
     dispenser who did nothing in the range is gone rather than drawn as a
     row of noughts;
  4. the picker still offers everybody who worked the range, so choosing
     one person does not empty the control you chose them with;
  5. and asking for the current month through the new range path gives
     the same answer as the screen's own month panel - one arithmetic, not
     two, so the filtered table and the month above it cannot disagree.

Run:  python -E qa/a-dispensers-share-is-of-everybody.py
      python -E qa/a-dispensers-share-is-of-everybody.py --plant
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from datetime import date, datetime, time, timedelta
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

SCRATCH = Path(tempfile.gettempdir()) / "rx-dispenser-filter-guard.db"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"

#: Per dispenser: one script per entry, as (days back from today, how many
#: medicines on it). Chosen so three different windows give three different
#: answers - a window ending today, one ending in the past, and the month -
#: because a range whose far end is quietly ignored is answered correctly by
#: every window that happens to end today.
#:
#: AND ONE SCRIPT WITH TWO MEDICINES ON IT, so scripts and items are
#: different numbers. They were the same number while every script had one
#: line, and a table that counted dispensings where it says scripts would
#: have agreed with every check.
WORK = {"abigail": ((1, 2), (2, 1), (20, 1)), "boniface": ((20, 1),)}
#: Three of the four scripts are Abigail's. Four of her lines against five.
ABIGAIL_SHARE = 75.0
ABIGAIL_ITEMS = 4
PRICE = 50.0
COST = 20.0


def build() -> dict:
    from app import auth, models, tenancy
    from app.database import Base, engine, job_session

    Base.metadata.create_all(bind=engine)
    today = date.today()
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
            patient = models.Patient(first_name="Guard", last_name="Patient",
                                     pharmacy_id=shop.id)
            db.add(patient)
            product = models.Product(
                name="Guard Tablets 5mg", pharmacy_id=shop.id,
                unit_price=PRICE, cost_price=COST)
            db.add(product)
            db.flush()

            who: dict[str, int] = {}
            n = 0
            for name, days in WORK.items():
                staff = models.User(
                    username=f"guard{name}", full_name=name.title(),
                    role="pharmacist", pharmacy_id=shop.id,
                    branch_id=branch.id, active=True,
                    password_hash=auth.hash_password("guard-ds-9920"))
                db.add(staff)
                db.flush()
                who[name] = staff.id
                for back, lines in days:
                    n += 1
                    when = datetime.combine(today - timedelta(days=back),
                                            time(11, 0))
                    rx = models.Prescription(
                        patient_id=patient.id, rx_number=f"RX8800{n}",
                        status="active", pharmacy_id=shop.id)
                    db.add(rx)
                    db.flush()
                    sale = models.Sale(
                        sale_number=f"INV8800{n}", patient_id=patient.id,
                        subtotal=PRICE * lines, vat_amount=0.0,
                        total=PRICE * lines,
                        status="paid", pharmacy_id=shop.id,
                        branch_id=branch.id, currency_code="USD",
                        created_at=when)
                    db.add(sale)
                    db.flush()
                    for _line in range(lines):
                        item = models.PrescriptionItem(
                            prescription_id=rx.id, product_id=product.id,
                            quantity=10)
                        db.add(item)
                        db.flush()
                        db.add(models.SaleItem(
                            sale_id=sale.id, product_id=product.id,
                            prescription_item_id=item.id, quantity=10,
                            unit_price=PRICE / 10, unit_cost=COST / 10,
                            line_total=PRICE))
                        db.add(models.Dispensing(
                            prescription_item_id=item.id, quantity=10,
                            dispensed_by_id=staff.id, sale_id=sale.id,
                            pharmacy_id=shop.id, dispensed_at=when))
                        db.flush()
            made = {"shop": shop.id, **who}
            db.commit()
            return made


def panel(shop_id: int, since: str, until: str, user_id: int = 0) -> dict:
    """The endpoint the screen calls, driven as the screen drives it.

    Through the router rather than through `dispensers_between`, because the
    whole fault this guards against is WHERE the user filter is applied, and
    a test that applied it itself would agree with wherever it applied it.
    """
    from app import tenancy
    from app.database import job_session
    from app.routers import reports_router

    with tenancy.unscoped():
        with job_session() as db:
            tenancy.set_current_pharmacy(shop_id)
            return reports_router.dispensary_dispensers(
                since=since, until=until, branch_id=0, user_id=user_id, db=db)


def the_month(shop_id: int) -> list[dict]:
    """The screen's own month panel, for the one-arithmetic check."""
    from app import tenancy
    from app.database import job_session
    from app.services import dispensary_performance as perf

    with tenancy.unscoped():
        with job_session() as db:
            tenancy.set_current_pharmacy(shop_id)
            return perf.performance(db, history=0)["dispensers"]


def faults() -> list[str]:
    bad: list[str] = []
    made = build()
    shop_id = made["shop"]
    abigail = made["abigail"]
    today = date.today()
    wide = ((today - timedelta(days=25)).isoformat(), today.isoformat())
    narrow = ((today - timedelta(days=5)).isoformat(), today.isoformat())

    all_of_it = panel(shop_id, *wide)
    rows = {r["name"]: r for r in all_of_it["rows"]}

    # ------------------------------------------------------------------
    # 0. THE FIXTURE DID WHAT IT CLAIMS.
    # ------------------------------------------------------------------
    if set(rows) != {"Abigail", "Boniface"}:
        bad.append(f"over the whole range the panel names {sorted(rows)} and "
                   "not Abigail and Boniface, so nothing below is measuring "
                   "what it says")
        return bad
    if rows["Abigail"]["scripts"] != 3 or rows["Boniface"]["scripts"] != 1:
        bad.append(f"Abigail dispensed {rows['Abigail']['scripts']} scripts "
                   f"and Boniface {rows['Boniface']['scripts']} where the "
                   "fixture gave them 3 and 1")
    # SCRIPTS ARE NOT LINES, and the column says scripts. One of Abigail's
    # three carries two medicines, so a table counting dispensings here
    # would read four and nobody would be able to tell from the screen.
    if rows["Abigail"]["items"] != ABIGAIL_ITEMS:
        bad.append(f"Abigail shows {rows['Abigail']['items']} items against "
                   f"{ABIGAIL_ITEMS} dispensed, so scripts and lines are "
                   "not being counted separately")

    # ------------------------------------------------------------------
    # 1. THE SHARES ADD TO A HUNDRED.
    # ------------------------------------------------------------------
    total = round(sum(r["share"] or 0 for r in all_of_it["rows"]), 1)
    if abs(total - 100.0) > 0.11:
        bad.append(f"the shares of everybody add to {total}%, not 100% - the "
                   "column is not a share of anything")

    # ------------------------------------------------------------------
    # 2. ONE DISPENSER IS STILL A SHARE OF EVERYBODY. The headline.
    # ------------------------------------------------------------------
    one = panel(shop_id, *wide, user_id=abigail)
    if len(one["rows"]) != 1:
        bad.append(f"asking about one dispenser returned {len(one['rows'])} "
                   "rows")
    elif abs((one["rows"][0]["share"] or 0) - ABIGAIL_SHARE) > 0.11:
        bad.append(
            f"asking about Abigail alone says she did "
            f"{one['rows'][0]['share']}% of the dispensary's work where she "
            f"did {ABIGAIL_SHARE}% of it - the filter was pushed into the "
            "sums, so whoever is selected reads as having done all of it")
    if one["rows"] and one["rows"][0] != rows["Abigail"]:
        differ = sorted(k for k in rows["Abigail"]
                        if one["rows"][0].get(k) != rows["Abigail"][k])
        bad.append(f"Abigail's row changes when she is the one asked about: "
                   f"{differ} differ, so the same fortnight gives two "
                   "different answers about the same person")

    # ------------------------------------------------------------------
    # 3. THE RANGE NARROWS.
    # ------------------------------------------------------------------
    # A WINDOW THAT ENDS IN THE PAST. Everything else here ends today, and
    # a range whose far end is ignored answers all of those correctly.
    middle = panel(shop_id, (today - timedelta(days=21)).isoformat(),
                   (today - timedelta(days=19)).isoformat())
    back_then = {r["name"]: r for r in middle["rows"]}
    if sorted(back_then) != ["Abigail", "Boniface"]:
        bad.append(f"a three-day window around the oldest work names "
                   f"{sorted(back_then)} and not both of them")
    if back_then.get("Abigail", {}).get("scripts") != 1:
        bad.append(f"a window ending twenty days ago gives Abigail "
                   f"{back_then.get('Abigail', {}).get('scripts')} scripts "
                   "where only one of hers falls inside it - the far end of "
                   "the range is not being applied, so every question is "
                   "answered up to today")

    recent = panel(shop_id, *narrow)
    near = {r["name"]: r for r in recent["rows"]}
    if "Boniface" in near:
        bad.append("a five-day window still carries Boniface, whose only "
                   "script was twenty days ago - the dates are not being "
                   "applied at all")
    if near.get("Abigail", {}).get("scripts") != 2:
        bad.append(f"over five days Abigail shows "
                   f"{near.get('Abigail', {}).get('scripts')} scripts where "
                   "two of her three fall inside it")
    if recent["days"] != 6:
        bad.append(f"the panel says the window is {recent['days']} days "
                   "where it is six, both ends inclusive")

    # ------------------------------------------------------------------
    # 4. THE PICKER STILL OFFERS EVERYBODY.
    # ------------------------------------------------------------------
    offered = sorted(w["name"] for w in one["who"])
    if offered != ["Abigail", "Boniface"]:
        bad.append(f"with Abigail selected the dispenser picker offers "
                   f"{offered} - choosing somebody emptied the control they "
                   "were chosen with, so nobody can get back to everybody")
    if one["of"] != 2 or one["shown"] != 1:
        bad.append(f"the panel says {one['shown']} of {one['of']} where it "
                   "is showing one of two")

    # ------------------------------------------------------------------
    # 5. ONE ARITHMETIC, NOT TWO. The month, asked both ways.
    # ------------------------------------------------------------------
    first = today.replace(day=1)
    by_range = panel(shop_id, first.isoformat(), today.isoformat())["rows"]
    by_month = the_month(shop_id)
    if ([(r["name"], r["scripts"], r["gross"]) for r in by_range]
            != [(r["name"], r["scripts"], r["gross"]) for r in by_month]):
        bad.append("the month asked through the new range path and the "
                   "month panel on the screen give different answers, so "
                   "the filtered table and the month above it will "
                   "contradict each other")
    return bad


def report() -> int:
    bad = faults()
    if not bad:
        print("ok  the dispenser panel narrows by days and by person, a "
              "person's share stays their share of the whole dispensary, "
              "the picker still offers everybody, and the month asked "
              "through the range is the month the screen draws")
        return 0
    print(f"\nFAIL  {len(bad)} thing(s) about the dispenser filter\n")
    for line in dict.fromkeys(bad):
        print("  " + line)
    return 1


#: file, what the fault would be, the text to replace, what to put instead.
PLANTS = [
    (
        "routers/reports_router.py",
        "the user filter pushed in before the shares are worked out, so "
        "whoever is selected reads as the whole dispensary",
        """    everybody = perf.dispensers_between(db, start, end,
                                        branch_id=branch_id or None)
    rows = ([r for r in everybody if r["id"] == int(user_id)]
            if user_id else everybody)""",
        """    everybody = perf.dispensers_between(db, start, end,
                                        branch_id=branch_id or None)
    rows = ([r for r in everybody if r["id"] == int(user_id)]
            if user_id else everybody)
    _seen = sum(r["scripts"] for r in rows) or 0      # planted
    for _r in rows:
        _r["share"] = (round(_r["scripts"] / _seen * 100, 1)
                       if _seen else None)""",
    ),
    (
        "routers/reports_router.py",
        "the picker built from the filtered rows, so choosing somebody "
        "empties the control they were chosen with",
        """        "who": [{"id": r["id"], "name": r["name"]} for r in everybody],""",
        """        "who": [{"id": r["id"], "name": r["name"]} for r in rows],""",
    ),
    (
        "routers/reports_router.py",
        "the end of the range ignored, so a five-day question is answered "
        "with the whole month",
        """    end = read(until, today)""",
        """    end = today                                       # planted""",
    ),
    (
        "services/dispensary_performance.py",
        "the range answered by a second implementation that counts "
        "dispensings instead of scripts",
        """    return _dispensers(db, start, end, branch_id)""",
        """    rows = _dispensers(db, start, end, branch_id)      # planted
    for row in rows:
        row["scripts"] = row["items"]
    return rows""",
    ),
]


def plant() -> int:
    worst = 0
    for where, called, anchor, instead in PLANTS:
        target = ROOT / "backend" / "app" / where
        src = target.read_text(encoding="utf-8")
        if src.count(anchor) != 1:
            print(f"FAIL  could not plant {called[:48]}...: the code it "
                  f"replaces appears {src.count(anchor)} times in "
                  f"{target.name}, not once")
            worst = 1
            continue
        target.write_text(src.replace(anchor, instead, 1), encoding="utf-8")
        try:
            # A fresh process with bytecode off - see
            # `a-plant-needs-a-fresh-process`, `a-plant-must-not-write-bytecode`.
            done = subprocess.run(
                [sys.executable, "-E", str(Path(__file__).resolve())],
                capture_output=True, text=True, cwd=str(ROOT / "backend"),
                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
            caught = done.returncode != 0
            said = done.stdout or done.stderr or ""
        finally:
            target.write_text(src, encoding="utf-8")
        if caught:
            told = said.split("FAIL")[-1].strip().splitlines()
            print(f"ok  planted fault caught - {called}:")
            print("      " + (told[-1].strip()[:150] if told else "reported"))
        else:
            print(f"FAIL  planted {called} and nothing was reported")
            print(said[-1200:])
            worst = 1
    return worst


if __name__ == "__main__":
    raise SystemExit(plant() if "--plant" in sys.argv else report())
