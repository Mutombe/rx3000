"""A week of leave over Christmas costs three days, not five.

THE BUG THIS EXISTS TO STOP COMING BACK.

Before there was a holiday calendar, `ask_for_leave` counted the span between
the two dates. The code said so, in a comment that was honest about it: which
days a pharmacy treats as working days is a local fact, and a public holiday
in Zimbabwe is sometimes declared at a week's notice, so it could not do
better. The consequence was quiet and entirely one-directional - somebody who
took the 22nd to the 28th of December off lost seven days of a thirty-day
entitlement, when the 22nd, the 25th and the 26th are public holidays and two
more are a weekend. Two working days. They were charged seven.

Nobody notices this. There is no error, no refusal, and no screen that shows
the arithmetic - just a balance that runs out in November, every year, for
every member of staff, by an amount that depends on when they took their
leave. That is why it is worth a guard of its own.

WHAT IS CHECKED

  - Easter is arithmetic and must be right, for years nobody has looked at.
    Four known dates, which is what makes the other hundred trustworthy.
  - A week spanning Christmas costs working days, not calendar days.
  - A holiday the pharmacy TRADES THROUGH is on the calendar but does not
    give anybody a day back - the two facts are deliberately separate, and
    conflating them hands out leave nobody is entitled to.
  - Saturdays follow the pharmacy's own setting, because a dispensary in a
    shopping centre opens on one and a clinic dispensary does not.
  - The count comes back with a sentence NAMING the holidays, because a bare
    number is a figure an employee argues with and an approver cannot defend.
  - Re-seeding a year ADDS and never replaces, so a date somebody corrected
    off the government notice survives next year's press of the button.
  - A typed figure still wins over the calculated one: a half day and a
    shift swap are real and are not on any calendar.

Run:   python qa/a-week-over-christmas-is-not-five-days.py [--plant]
Plant: --plant, or --plant <name> for one of: span, trades, seed
"""
from __future__ import annotations

import datetime as dt
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

SCRATCH = Path(tempfile.gettempdir()) / "holiday-guard.db"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = "sqlite:///" + str(SCRATCH).replace("\\", "/")

from app import auth, tenancy                                  # noqa: E402
from app.database import Base, engine, job_session             # noqa: E402
from app.models import Employee, Holiday, Pharmacy, User       # noqa: E402
from app.services import holidays as H                         # noqa: E402

PASSWORD = "rx5000guard"

BAD = []


def ok(msg: str) -> None:
    print(f"ok    {msg}")


def fail(msg: str) -> None:
    BAD.append(msg)
    print(f"FAIL  {msg}")


def a_shop():
    Base.metadata.create_all(bind=engine)
    db = job_session()
    with tenancy.unscoped():
        shop = Pharmacy(name="Care Xpress")
        db.add(shop)
        db.commit()
        tenancy.set_current_pharmacy(shop.id)
        boss = User(pharmacy_id=shop.id, username="tapiwa",
                    full_name="Tapiwa Zulu", role="admin", active=True,
                    all_branches=True,
                    password_hash=auth.hash_password(PASSWORD))
        db.add(boss)
        db.commit()
        person = Employee(pharmacy_id=shop.id, employee_number="EMP0001",
                          first_name="Grace", last_name="Mutasa",
                          job_title="Pharmacist", employment_type="permanent",
                          engaged_on=dt.date(2024, 3, 1), status="active")
        db.add(person)
        db.commit()
        return db, shop.id, boss.id, person.id


def walk() -> None:
    db, shop_id, boss_id, person_id = a_shop()
    from fastapi.testclient import TestClient

    from app.main import app
    client = TestClient(app)
    with tenancy.unscoped():
        head = {"Authorization":
                f"Bearer {auth.create_token(db.get(User, boss_id), db)}"}

    # ---- 1. Easter is arithmetic, and must be right ----------------------
    #
    # Four years nobody in this project has looked at. If these are right the
    # algorithm is right, and every other year follows for free.
    known = {2024: "2024-03-31", 2025: "2025-04-20",
             2026: "2026-04-05", 2027: "2027-03-28"}
    wrong = {y: H.easter(y).isoformat() for y, w in known.items()
             if H.easter(y).isoformat() != w}
    if wrong:
        fail(f"Easter is computed wrongly for {wrong}. Good Friday and Easter "
             f"Monday hang off it, so three public holidays a year move.")
    else:
        ok("Easter is right for four years nobody checked by hand")

    # ---- 2. seed the year ------------------------------------------------
    r = client.post("/api/hr/holidays/seed?year=2026", headers=head)
    if r.status_code != 200 or r.json().get("added", 0) < 10:
        fail(f"seeding 2026 answered {r.status_code}: {r.text[:120]}")
        return
    ok(f"the 2026 calendar seeded: {r.json()['added']} day(s)")
    if "check" not in r.json().get("says", "").lower():
        fail("the seed does not say that some of those dates move from year "
             "to year. Heroes' Day is a convention a government notice "
             "overrides, and presenting it as settled is how a pharmacy "
             "closes on the wrong day.")
    else:
        ok("the seed names the dates that a notice can move")

    # ---- 3. the headline: a week over Christmas --------------------------
    #
    # Tue 22 Dec to Mon 28 Dec 2026. Unity Day (22nd), Christmas (Fri 25th),
    # Boxing Day (Sat 26th), then Sunday the 27th. Working days: Wed 23rd,
    # Thu 24th and Mon 28th = three.
    r = client.get("/api/hr/leave/working-days"
                   "?from_date=2026-12-22&to_date=2026-12-28", headers=head)
    if r.status_code != 200:
        fail(f"the working-day count answered {r.status_code}")
    else:
        got = r.json()
        if abs(got["days"] - 3) > 0.001:
            fail(f"22 to 28 December 2026 counted as {got['days']} working "
                 f"day(s), not 3. Unity Day, Christmas and Boxing Day are on "
                 f"the calendar and the weekend is a weekend - charging "
                 f"somebody seven days for that week is a month of leave "
                 f"gone by November, every year, silently.")
        else:
            ok("a week over Christmas costs three days, not seven")
        if "Christmas Day" not in got.get("says", ""):
            fail("the count does not NAME the holidays it took off. A bare "
                 "number is a figure an employee argues with and an approver "
                 "cannot defend.")
        else:
            ok("the count names each holiday it took off, in a sentence")

    # ---- 4. a holiday the pharmacy trades through ------------------------
    #
    # Two separate facts on purpose: a day can be a public holiday AND a day
    # the dispensary opens. Treating the first as the second hands out leave
    # nobody is entitled to.
    with tenancy.unscoped():
        tenancy.set_current_pharmacy(shop_id)
        trades = Holiday(pharmacy_id=shop_id, name="Africa Day (we open)",
                         on_date=dt.date(2026, 5, 25), kind="public",
                         closed=False)
        # The seeded Africa Day is closed; replace it so the case is clean.
        for old in db.query(Holiday).filter(
                Holiday.on_date == dt.date(2026, 5, 25)).all():
            db.delete(old)
        db.add(trades)
        db.commit()
    # Mon 25 May to Fri 29 May 2026 - five weekdays, none of them off.
    r = client.get("/api/hr/leave/working-days"
                   "?from_date=2026-05-25&to_date=2026-05-29", headers=head)
    if r.status_code == 200 and abs(r.json()["days"] - 5) > 0.001:
        fail(f"a public holiday the pharmacy TRADES THROUGH gave a day back: "
             f"that week counted as {r.json()['days']} days, not 5. On the "
             f"calendar and open for business are different facts.")
    elif r.status_code == 200:
        ok("a holiday the pharmacy trades through costs a working day")

    # ---- 5. Saturdays follow the setting ---------------------------------
    from app.services import config
    with tenancy.unscoped():
        tenancy.set_current_pharmacy(shop_id)
        config.put(db, "hr.works_saturdays", "true")
        db.commit()
    # Mon 1 to Sat 6 June 2026: six working days when Saturday is worked.
    r = client.get("/api/hr/leave/working-days"
                   "?from_date=2026-06-01&to_date=2026-06-06", headers=head)
    sat_on = r.json()["days"] if r.status_code == 200 else None
    with tenancy.unscoped():
        tenancy.set_current_pharmacy(shop_id)
        config.put(db, "hr.works_saturdays", "false")
        db.commit()
    r = client.get("/api/hr/leave/working-days"
                   "?from_date=2026-06-01&to_date=2026-06-06", headers=head)
    sat_off = r.json()["days"] if r.status_code == 200 else None
    if sat_on != 6 or sat_off != 5:
        fail(f"Saturdays ignore the pharmacy's own setting: {sat_on} with "
             f"them worked and {sat_off} without, where 6 and 5 are right. "
             f"A shopping-centre dispensary opens on Saturday and a clinic "
             f"one does not, and the difference is a day of leave a week.")
    else:
        ok("a Saturday costs a day only where the pharmacy works Saturdays")

    # ---- 6. a leave request uses the calendar ----------------------------
    r = client.post("/api/hr/leave", headers=head, json={
        "employee_id": person_id,
        "from_date": "2026-12-22", "to_date": "2026-12-28"})
    if r.status_code != 200:
        fail(f"asking for leave answered {r.status_code}: {r.text[:120]}")
    elif abs(r.json().get("days", 0) - 3) > 0.001:
        fail(f"the leave request was stored as {r.json().get('days')} days, "
             f"not 3. The calculation exists and the thing that records the "
             f"leave is not using it, which is the whole of the bug.")
    else:
        ok("a leave request is stored in working days off the calendar")

    # ---- 7. a typed figure still wins ------------------------------------
    #
    # A half day and a shift swap are real and are not on any calendar.
    r = client.post("/api/hr/leave", headers=head, json={
        "employee_id": person_id, "days": 2.5,
        "from_date": "2026-12-22", "to_date": "2026-12-28"})
    if r.status_code == 200 and abs(r.json().get("days", 0) - 2.5) > 0.001:
        fail("a figure the approver typed was overwritten by the calculated "
             "one. A half day is real and is not on any calendar.")
    elif r.status_code == 200:
        ok("a figure the approver types still wins over the calculated one")

    # ---- 8. re-seeding does not undo a correction ------------------------
    with tenancy.unscoped():
        tenancy.set_current_pharmacy(shop_id)
        heroes = (db.query(Holiday)
                  .filter(Holiday.name == "Heroes' Day").first())
        if heroes:
            heroes.on_date = dt.date(2026, 8, 17)   # as a notice moved it
            heroes.note = "Moved by notice"
            db.commit()
    r = client.post("/api/hr/holidays/seed?year=2026", headers=head)
    with tenancy.unscoped():
        tenancy.set_current_pharmacy(shop_id)
        # ALL of them, not the first. A re-seed that overwrites the date
        # and a re-seed that adds a SECOND Heroes' Day on the original date
        # are different faults with the same cause, and asking for one row
        # quietly passes the second - the pharmacy then has two Heroes' Days
        # and closes on the wrong one.
        still = (db.query(Holiday)
                 .filter(Holiday.name.like("Heroes%")).all())
    dates = sorted(h.on_date.isoformat() for h in still)
    if dates != ["2026-08-17"]:
        fail(f"re-seeding the year left Heroes' Day on {dates or 'no date'} "
             f"where a person had corrected it to 2026-08-17 off the "
             f"government notice. The button is pressed every January and "
             f"must not cost the pharmacy last year's correction, nor leave "
             f"two of the same day on the calendar.")
    else:
        ok("re-seeding adds and never replaces, so a correction survives")


def report() -> int:
    walk()
    if BAD:
        print(f"\n{len(BAD)} check(s) failed.")
        return 1
    print("\nAll checks passed: the calendar is counted, not the span.")
    return 0


# Each plant is a real way this breaks, written as the shortest edit that
# would plausibly be made. A fresh subprocess with bytecode writing off, per
# the house rule: the planted module is cached otherwise and outlives the
# restore, so the next honest run fails on correct source.
PLANTS = {
    "span": (
        "app/routers/hr_router.py",
        '        row.days = worked["days"]',
        "        row.days = (body.to_date - body.from_date).days + 1",
        "a leave request counted the span again, so a week over Christmas "
        "costs seven days of a thirty-day entitlement"),
    "trades": (
        "app/services/holidays.py",
        "    return {h.on_date for h in between(db, start, end) if h.closed}",
        "    return {h.on_date for h in between(db, start, end)}",
        "a public holiday the pharmacy trades through gave everybody a day "
        "of leave back"),
    "seed": (
        "app/routers/hr_router.py",
        "        if prop.on_date in have or prop.name.strip().lower() "
        "in named:\n            continue",
        "        pass",
        "re-seeding a year overwrote a date somebody had corrected off the "
        "government notice"),
}


def plant(which: str | None = None) -> int:
    import subprocess

    names = [which] if which else list(PLANTS)
    worst = 0
    for name in names:
        rel, find, replace, why = PLANTS[name]
        target = ROOT / "backend" / rel
        src = target.read_text(encoding="utf-8")
        if src.count(find) != 1:
            print(f"FAIL  could not plant {name!r}: its anchor appears "
                  f"{src.count(find)} time(s) in {rel}, so plant mode tests "
                  f"nothing")
            worst = 1
            continue
        target.write_text(src.replace(find, replace, 1), encoding="utf-8")
        try:
            done = subprocess.run(
                [sys.executable, "-E", str(Path(__file__).resolve())],
                capture_output=True, text=True, cwd=str(ROOT / "backend"),
                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
            caught = done.returncode != 0
        finally:
            target.write_text(src, encoding="utf-8")
        if caught:
            print(f"ok  plant {name!r} caught: {why}")
        else:
            print(f"FAIL  plant {name!r} went unreported: {why}")
            worst = 1
    return worst


if __name__ == "__main__":
    if "--plant" in sys.argv:
        at = sys.argv.index("--plant")
        named = sys.argv[at + 1] if len(sys.argv) > at + 1 else None
        raise SystemExit(plant(named if named in PLANTS else None))
    raise SystemExit(report())
