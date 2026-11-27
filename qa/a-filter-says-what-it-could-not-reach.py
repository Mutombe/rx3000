"""The day's band narrows every figure it can, and declares the one it cannot.

WHAT THIS IS GUARDING

`The day's work` is the band at the top of the dispensary performance screen -
takings, profit, what the aids allowed, shortfalls, customers, scripts, and the
dispensary/front-shop split. It takes an hour window and a person, and the
property worth guarding is that THE FIGURES ACTUALLY MOVE and still add up.

TWO ATTRIBUTIONS, AND NEITHER MAY LEAK INTO THE OTHER

  a sale belongs to ONE person - `coalesce(settled_by_id, cashier_id)`, which
  is set on every one of this estate's sales. So the money, the customers, the
  claims and the split all narrow, and because one sale has one owner the
  people's figures sum back to the day exactly.

  a script belongs to whoever dispensed it. `items` sum to the day too - one
  dispensing, one dispenser - but `scripts` DO NOT: a script dispensed by two
  people counts for both. On 15 October 2026, 11 of the 29 scripts were
  handled by both pharmacists, so the column comes to 40. That is a fact about
  a counter, not a fault, and the check below asserts the overlap rather than
  pretending it away.

AND ONE FIGURE GENUINELY CANNOT BE NARROWED

Operating expenses are read off the journal, and a journal entry carries a date
with no hour and no person. There is no honest share of a month's rent
belonging to the morning, or to one pharmacist. So `narrowed.cannot_reach`
holds exactly `expenses` whenever anything is narrowed, and the tile says so.

GROSS PROFIT IS NOT IN THAT LIST, and that is the other thing this guards. It
used to come from the ledger, whose cost of sales is 0.00 on every day here
because nobody posts one - so the tile reported 781.30 of turnover as 781.30 of
gross profit. It now comes off `SaleItem.unit_cost`, which is populated on all
10,292 lines, giving 328.48 on that turnover. A check below asserts gross is
strictly less than turnover on a day that sold anything, because the failure
mode is silent and reads as a very good day.

SIX CHECKS

  1. Three abutting hour windows sum to the whole day, figure for figure.
  2. Every person's figures sum to the whole day - and `scripts` is allowed to
     over-count by exactly the number of shared scripts, no more.
  3. `whose_sale` is asked DIRECTLY whether a sale has one owner, because the
     data cannot exhibit the two-owner bug: `settled_by_id` is set on 20 of
     4,479 sales and on none of the busiest day's.
  4. The money really moves: no two people have the same takings, and nobody
     is handed the whole day's.
  5. Gross profit is made of the lines, not of the ledger.
  6. Exactly `expenses` is declared unreachable, and only when something was
     narrowed; the breakdown keeps everybody so the selector stays usable.

Run: python -E qa/a-filter-says-what-it-could-not-reach.py [--plant N]
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BACKEND = os.path.join(ROOT, "backend")
sys.path.insert(0, BACKEND)
os.chdir(BACKEND)
os.environ.setdefault(
    "DATABASE_URL",
    "sqlite:///" + os.path.join(BACKEND, "rx5000.db").replace("\\", "/"))

from app.tenancy import set_current_pharmacy          # noqa: E402
import app.tenancy as tenancy                         # noqa: E402

set_current_pharmacy(1)

from sqlalchemy import func                           # noqa: E402
from fastapi.testclient import TestClient             # noqa: E402

from app import auth                                  # noqa: E402
from app.database import SessionLocal                 # noqa: E402
from app.main import app                              # noqa: E402
from app.models import (Dispensing, PrescriptionItem,  # noqa: E402
                        Sale, User)

FAULTS: list[str] = []


def fault(what: str):
    FAULTS.append(what)
    print(f"  FAULT  {what}")


def report(name: str) -> int:
    print()
    if FAULTS:
        print(f"{name}: {len(FAULTS)} fault(s)")
        return 1
    print(f"{name}: ok")
    return 0


def _client():
    """A real token for a real user, because the tenant comes from the JWT.

    Overriding `auth.get_current_user` runs the handlers with NO tenant and
    the ORM then answers nought for everything, which looks exactly like an
    empty database and passes every check that only asserts "not more than".
    """
    db = SessionLocal()
    with tenancy.unscoped():
        me = db.query(User).filter(User.active.is_(True)).first()
    if me is None:
        print("no active user in this database; nothing to check")
        raise SystemExit(0)
    set_current_pharmacy(me.pharmacy_id)
    return db, TestClient(app), {
        "Authorization": f"Bearer {auth.create_token(me, db)}"}


db, client, HEAD = _client()


def busiest_day() -> str:
    row = (db.query(func.date(Sale.created_at), func.count(Sale.id))
           .filter(Sale.status.notin_(("void", "credited")))
           .group_by(func.date(Sale.created_at))
           .order_by(func.count(Sale.id).desc()).first())
    if not row or not row[1]:
        print("no sales in this database; nothing to check")
        raise SystemExit(0)
    return str(row[0])[:10]


DAY = busiest_day()


def ask(**kw) -> dict:
    r = client.get("/api/reports/dispensary-performance/day",
                   params={"since": DAY, "until": DAY, **kw}, headers=HEAD)
    if r.status_code != 200:
        fault(f"the day's band answered {r.status_code} for {kw}")
        return {}
    return r.json()


#: Every figure that must sum back to the whole day, whichever way it is cut.
#: `scripts` is deliberately NOT here - see `shared_scripts` below.
ADDS_UP = ("collected", "invoiced", "customers", "walk_ins", "named_sales",
           "items", "aid_claims", "aid_answered", "dispensary", "front_shop",
           "shortfall", "gross_profit", "cost_of_sales")


def shared_scripts() -> int:
    """How many of the day's scripts two different people dispensed on.

    The per-person script counts over-count by exactly this, and by asserting
    the exact figure the check still catches a filter that is wrong in the
    other direction.
    """
    rows = (db.query(PrescriptionItem.prescription_id,
                     func.count(func.distinct(Dispensing.dispensed_by_id)))
            .join(Dispensing,
                  Dispensing.prescription_item_id == PrescriptionItem.id)
            .filter(func.date(Dispensing.dispensed_at) == DAY)
            .filter(Dispensing.reversed_at.is_(None))
            .group_by(PrescriptionItem.prescription_id).all())
    return sum(1 for _, n in rows if (n or 0) > 1)


def check_hours_add_up():
    """Three abutting windows must come to the whole day, figure for figure."""
    print("1. three hour windows sum to the whole day")
    whole = ask()
    if not whole:
        return
    summed = {k: 0.0 for k in ADDS_UP + ("scripts",)}
    for since, until in (("00:00", "07:59"), ("08:00", "11:59"),
                         ("12:00", "23:59")):
        got = ask(from_time=since, to_time=until)
        if not got:
            return
        for k in summed:
            summed[k] += float(got.get(k) or 0)
    for k in ADDS_UP + ("scripts",):
        want = float(whole.get(k) or 0)
        if abs(summed[k] - want) > 0.011:
            fault(f"{k}: the three hour windows came to {summed[k]:,.2f} "
                  f"against a whole day of {want:,.2f}")
    print(f"   {len(ADDS_UP) + 1} figures over {DAY}, "
          f"{whole['customers']} customers and {whole['scripts']} scripts")

    # A MIDNIGHT-CROSSING WINDOW IS NOT AN EMPTY SET.
    night = ask(from_time="22:00", to_time="02:00")
    late = ask(from_time="22:00", to_time="23:59")
    early = ask(from_time="00:00", to_time="02:00")
    if night and late and early:
        want = float(late["invoiced"]) + float(early["invoiced"])
        if abs(float(night["invoiced"]) - want) > 0.011:
            fault(f"22:00-02:00 invoiced {night['invoiced']:,.2f} against "
                  f"{want:,.2f} for its two halves")

    # A TIME THAT IS NOT A TIME IS NO FILTER, and must not claim to be one.
    junk = ask(to_time="banana")
    if junk:
        if abs(float(junk["invoiced"]) - float(whole["invoiced"])) > 0.011:
            fault("a time it could not read narrowed the day anyway")
        if (junk.get("narrowed") or {}).get("cannot_reach"):
            fault("a time it could not read still declared a narrowing")


def check_people_add_up():
    """Every person's figures must sum back to the day."""
    print("2. everybody's figures sum to the whole day")
    whole = ask()
    if not whole:
        return
    people = [r for r in (whole.get("who_dispensed") or []) if r.get("user_id")]
    if not people:
        print("   nobody worked on this day; skipping")
        return
    summed = {k: 0.0 for k in ADDS_UP + ("scripts",)}
    for person in people:
        got = ask(user_id=person["user_id"])
        if not got:
            return
        for k in summed:
            summed[k] += float(got.get(k) or 0)
    for k in ADDS_UP:
        want = float(whole.get(k) or 0)
        if abs(summed[k] - want) > 0.011:
            fault(f"{k}: the {len(people)} people came to {summed[k]:,.2f} "
                  f"against a whole day of {want:,.2f} - a sale is being "
                  f"counted twice, or not at all")
    # SCRIPTS OVER-COUNT BY THE SHARED ONES, EXACTLY.
    shared = shared_scripts()
    want = float(whole.get("scripts") or 0) + shared
    if abs(summed["scripts"] - want) > 0.011:
        fault(f"scripts: the people came to {summed['scripts']:,.0f} against "
              f"{want:,.0f} - the day's {whole['scripts']} plus the {shared} "
              f"script(s) two people dispensed on")
    print(f"   {len(people)} people, {len(ADDS_UP)} figures; scripts "
          f"over-count by exactly the {shared} shared")


def check_a_sale_has_one_owner():
    """`whose_sale` must match each sale for exactly ONE person.

    TESTED BY CALLING THE RULE, NOT BY READING A REPORT THROUGH IT.

    This is the check that `check_people_add_up` cannot make on its own.
    `settled_by_id` is set on 20 of this database's 4,479 sales and on NONE of
    the busiest day's, so `coalesce(settled_by, cashier)` and
    `or_(cashier == u, settled_by == u)` give identical answers on every figure
    that day - and the second one double-counts any sale where the two columns
    differ. A whole shift settled by a supervisor would be counted once for
    them and once for each operator, and the band's parts would quietly come
    to more than its whole.

    So the predicate is asked directly, over every sale there is: the number of
    sales owned by somebody, counted person by person, must equal the number of
    sales that have an owner at all. See `a-guard-on-a-proxy-is-not-a-guard`.
    """
    print("3. a sale belongs to exactly one person")
    from app.services import dispensary_performance as perf

    live = db.query(Sale).filter(Sale.status.notin_(("void", "credited")))
    owned = live.filter(func.coalesce(Sale.settled_by_id,
                                      Sale.cashier_id).isnot(None)).count()
    if not owned:
        print("   no sale here carries a person; skipping")
        return
    staff = [u.id for u in db.query(User).all()]
    one_by_one = 0
    for user_id in staff:
        clause = perf.whose_sale(user_id)
        if clause is None:
            continue
        one_by_one += live.filter(clause).count()
    if one_by_one != owned:
        fault(f"{owned} sales carry a person, but counting them person by "
              f"person comes to {one_by_one} - a sale with a cashier AND a "
              f"settler is being credited to both")
    # AND THE PREDICATE MUST ACTUALLY SPLIT THEM. A clause matching nothing
    # would satisfy the sum above only if nothing had an owner, but one
    # matching EVERYTHING would not - this says so explicitly.
    if staff:
        widest = max(live.filter(perf.whose_sale(u)).count() for u in staff
                     if perf.whose_sale(u) is not None)
        if widest >= owned and len(staff) > 1:
            fault(f"one person owns all {owned} sales, so `whose_sale` is "
                  f"not narrowing")
    print(f"   {owned} owned sales, {one_by_one} counted person by person "
          f"across {len(staff)} staff")

    # ---- AND THE CASE THIS DATABASE CANNOT SHOW, BUILT ON PURPOSE.
    #
    # Every one of the 20 sales here that carries both columns has the SAME
    # person in each, so `coalesce(settled_by, cashier)` and
    # `or_(cashier == u, settled_by == u)` give identical answers to every
    # question that can be asked of this data - and the second double-counts
    # any sale where the two differ. The check above therefore passes under
    # the bug. A real production estate, where a supervisor settles an
    # operator's shift, would show it immediately and loudly.
    #
    # So the rule is EVALUATED against two sales made for the purpose, in a
    # scratch database of its own: one ordinary sale, and one rung up by A and
    # settled by B. Asked person by person, those two sales must come to two.
    # This is calling the rule, not reading its source - see
    # `a-guard-on-a-proxy-is-not-a-guard`.
    import tempfile
    from sqlalchemy import create_engine, func as f, select

    scratch = os.path.join(tempfile.mkdtemp(prefix="rx-owner-"), "two.db")
    bench = create_engine(f"sqlite:///{scratch.replace(chr(92), '/')}")
    table = Sale.__table__
    try:
        table.create(bench, checkfirst=True)
        with bench.begin() as run:
            run.execute(table.insert(), [
                {"id": 1, "sale_number": "A", "status": "paid",
                 "total": 10.0, "cashier_id": 101, "settled_by_id": None},
                {"id": 2, "sale_number": "B", "status": "paid",
                 "total": 20.0, "cashier_id": 101, "settled_by_id": 102},
            ])
        with bench.connect() as run:
            counted = 0
            for user_id in (101, 102):
                counted += run.execute(
                    select(f.count()).select_from(table)
                    .where(perf.whose_sale(user_id))).scalar() or 0
        if counted != 2:
            fault(f"two sales, one of them settled by somebody other than "
                  f"the cashier, counted person by person come to {counted} "
                  f"rather than 2 - a sale with both columns set is credited "
                  f"to both people")
        else:
            print("   and a sale rung up by one person and settled by "
                  "another belongs to one of them, not both")
    except Exception as why:        # noqa: BLE001 - reported, never raised
        fault(f"the one-owner rule could not be put to the test: {why}")
    finally:
        bench.dispose()


def check_the_money_moves():
    """A filter that labels instead of narrowing is the bug this replaced."""
    print("4. the money actually moves")
    whole = ask()
    if not whole:
        return
    people = [r for r in (whole.get("who_dispensed") or []) if r.get("user_id")]
    if len(people) < 2:
        print("   fewer than two people worked this day; skipping")
        return
    seen = []
    for person in people:
        got = ask(user_id=person["user_id"])
        if not got:
            return
        mine = float(got.get("invoiced") or 0)
        seen.append(mine)
        if abs(mine - float(whole["invoiced"])) < 0.011 and len(people) > 1:
            fault(f"{person['who']} was handed the whole day's invoicing "
                  f"({mine:,.2f}) - the filter is a label, not a filter")
        # And the breakdown's own takings column must agree with the band.
        if person.get("takings") is not None:
            if abs(float(person["takings"]) - mine) > 0.011:
                fault(f"{person['who']}: the breakdown says "
                      f"{float(person['takings']):,.2f} of takings and the "
                      f"band says {mine:,.2f}")
    if len(set(round(v, 2) for v in seen)) == 1:
        fault("every person was given the same figure, so nothing narrowed")
    print(f"   {len(set(round(v, 2) for v in seen))} distinct figures across "
          f"{len(people)} people")


def check_gross_is_off_the_lines():
    """Gross profit must be sales less cost, not sales.

    THE FAILURE THIS CATCHES IS SILENT AND FLATTERING. Read off the ledger,
    whose cost of sales nobody posts, gross profit equalled turnover - 781.30
    of sales reported as 781.30 of gross profit. Nothing errors and nobody
    questions a good day.
    """
    print("5. gross profit is made of the sale lines")
    whole = ask()
    if not whole:
        return
    turnover = float(whole.get("dispensary") or 0) + float(
        whole.get("front_shop") or 0)
    gross = float(whole.get("gross_profit") or 0)
    cost = float(whole.get("cost_of_sales") or 0)
    if turnover <= 0:
        print("   nothing was sold on this day; skipping")
        return
    if gross >= turnover - 0.011:
        fault(f"gross profit {gross:,.2f} is the whole of turnover "
              f"{turnover:,.2f} - the cost of sales is not being counted")
    if abs((turnover - cost) - gross) > 0.011:
        fault(f"gross profit {gross:,.2f} is not turnover {turnover:,.2f} "
              f"less cost {cost:,.2f}")
    # And it narrows, which the ledger's own figure could never do.
    morning = ask(from_time="00:00", to_time="11:59")
    if morning and float(morning.get("gross_profit") or 0) >= gross - 0.011 \
            and float(morning.get("invoiced") or 0) < float(
                whole.get("invoiced") or 0) - 0.011:
        fault("gross profit did not narrow with the hours although the "
              "invoicing did, so it is not made of the same lines")
    print(f"   {turnover:,.2f} turnover less {cost:,.2f} cost = "
          f"{gross:,.2f} gross ({whole.get('gross_margin')}%)")


def check_only_the_expenses_are_excused():
    """Exactly `expenses` is declared, and only when something narrowed."""
    print("6. only the running costs are declared unreachable")
    whole = ask()
    if not whole:
        return
    if (whole.get("narrowed") or {}).get("cannot_reach"):
        fault("an unfiltered band declared something unreachable")
    people = [r for r in (whole.get("who_dispensed") or []) if r.get("user_id")]
    for kw in ({"from_time": "08:00", "to_time": "11:59"},
               {"user_id": people[0]["user_id"]} if people else None):
        if kw is None:
            continue
        got = ask(**kw)
        if not got:
            continue
        said = set((got.get("narrowed") or {}).get("cannot_reach") or [])
        if said != {"expenses"}:
            fault(f"narrowing by {kw} declared {sorted(said)} rather than "
                  f"just the running costs")
        # The expenses figure really is the window's whole.
        a, b = whole.get("expenses"), got.get("expenses")
        if (a is None) != (b is None) or (
                a is not None and abs(float(a) - float(b)) > 0.011):
            fault(f"running costs moved with {kw} ({a} to {b}) while being "
                  f"declared unreachable")
        if len(got.get("who_dispensed") or []) != len(
                whole.get("who_dispensed") or []):
            fault(f"narrowing by {kw} cut the breakdown from "
                  f"{len(whole.get('who_dispensed') or [])} rows to "
                  f"{len(got.get('who_dispensed') or [])}, which empties the "
                  f"selector that chose them")
    if people:
        got = ask(user_id=people[0]["user_id"])
        n = got.get("narrowed") or {}
        if not n.get("who"):
            fault("the chosen person's name was not echoed back")
        if not n.get("money_is") or not n.get("work_is"):
            fault("the answer did not say which attribution each half of a "
                  "person's figures uses")
    print(f"   {len(whole.get('who_dispensed') or [])} people kept under "
          f"every filter")


PLANTS = (
    # The clock on some components and not others.
    ("the hours miss the dispensings",
     "backend/app/services/dispensary_performance.py",
     """    clock = _in_the_working_day(Dispensing.dispensed_at, from_minute, to_minute)
    if clock is not None:
        query = query.filter(clock)
    # THE ONE FIGURE A PHARMACIST CAN BE HELD TO.""",
     """    clock = None
    if clock is not None:
        query = query.filter(clock)
    # THE ONE FIGURE A PHARMACIST CAN BE HELD TO."""),

    # A sale credited to both the cashier and the settler, so it is counted
    # twice and the people no longer sum to the day.
    ("a sale has two owners",
     "backend/app/services/dispensary_performance.py",
     """    return func.coalesce(Sale.settled_by_id,
                         Sale.cashier_id) == int(user_id)""",
     """    return or_(Sale.cashier_id == int(user_id),
               Sale.settled_by_id == int(user_id))"""),

    # The money stops narrowing and the band goes back to labelling.
    ("the money does not narrow",
     "backend/app/services/dispensary_performance.py",
     """    mine = whose_sale(user_id)
    if mine is not None:
        query = query.filter(mine)
    if branch_id:
        query = query.filter(Sale.branch_id == int(branch_id))

    out = {}""",
     """    mine = None
    if mine is not None:
        query = query.filter(mine)
    if branch_id:
        query = query.filter(Sale.branch_id == int(branch_id))

    out = {}"""),

    # Gross profit back off the ledger, which reports turnover as profit.
    ("gross profit comes off the ledger again",
     "backend/app/services/dispensary_performance.py",
     '    gross = round(sold - cost_of_goods, 2)',
     '    gross = sold'),

    # Narrowed and declaring nothing.
    ("nothing is declared",
     "backend/app/services/dispensary_performance.py",
     'CANNOT_REACH = ("expenses",)',
     'CANNOT_REACH = ()'),

    # The breakdown narrowed with the band, emptying its own selector.
    ("the breakdown narrows too",
     "backend/app/services/dispensary_performance.py",
     """    dispensers = who_worked(db, start, end, branch_id,
                            from_minute=from_minute, to_minute=to_minute)""",
     """    dispensers = who_worked(db, start, end, branch_id,
                            from_minute=from_minute, to_minute=to_minute)
    if who:
        dispensers = [r for r in dispensers if r["user_id"] == who]"""),
)


def _planted(which: int) -> int:
    """Put one fault in, run the checks in a fresh process, take it out."""
    import pathlib
    import subprocess

    name, rel, old, new = PLANTS[which - 1]
    path = pathlib.Path(ROOT) / rel
    was = path.read_text(encoding="utf-8")
    if was.count(old) != 1:
        print(f"plant {which} ({name}): anchor matched {was.count(old)} "
              f"times, cannot plant")
        return 1
    print(f"--- plant {which}: {name}")
    path.write_text(was.replace(old, new, 1), encoding="utf-8")
    try:
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        done = subprocess.run([sys.executable, "-E", os.path.abspath(__file__)],
                              capture_output=True, text=True, env=env,
                              cwd=ROOT)
    finally:
        path.write_text(was, encoding="utf-8")
    caught = done.returncode != 0
    shown = 0
    for line in (done.stdout or "").splitlines():
        if "FAULT" in line and shown < 4:
            print("   " + line.strip())
            shown += 1
    if not caught and (done.stderr or "").strip():
        print("   (stderr) " + (done.stderr or "").strip().splitlines()[-1])
    print(f"--- plant {which}: {'CAUGHT' if caught else 'MISSED'}")
    return 0 if caught else 1


if __name__ == "__main__":
    if "--plant" in sys.argv:
        at = sys.argv.index("--plant")
        if at + 1 < len(sys.argv) and sys.argv[at + 1].isdigit():
            raise SystemExit(_planted(int(sys.argv[at + 1])))
        bad = 0
        for i in range(1, len(PLANTS) + 1):
            bad += _planted(i)
        print(f"\n{len(PLANTS) - bad} of {len(PLANTS)} plants caught")
        raise SystemExit(1 if bad else 0)

    # THE CHECKS, IN A BLOCK AT THE END, AND NOTHING AFTER IT.
    # See `a-test-after-the-runner-never-runs`: appending a check below this
    # block leaves it silently never executed.
    print(f"The day's band on {DAY}\n")
    check_hours_add_up()
    print()
    check_people_add_up()
    print()
    check_a_sale_has_one_owner()
    print()
    check_the_money_moves()
    print()
    check_gross_is_off_the_lines()
    print()
    check_only_the_expenses_are_excused()
    raise SystemExit(report("a-filter-says-what-it-could-not-reach"))
