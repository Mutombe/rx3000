"""The day's band narrows what it can and declares what it cannot.

WHAT THIS IS GUARDING, AND WHY IT IS WORTH A GUARD AT ALL

`The day's work` is the band at the top of the dispensary performance screen -
takings, profit, what the aids allowed, shortfalls, customers, scripts, and the
dispensary/front-shop split. It now takes an hour window and a pharmacist, and
NEITHER OF THEM REACHES EVERY FIGURE ON IT:

  * an hour window reaches the till, the customers, the split, the claims and
    the scripts. It cannot reach the profit tile: cost of sales and expenses
    are read off journal entries, and a journal entry carries a date with no
    time of day.

  * a pharmacist reaches the scripts and the items. Nothing else. A sale
    belongs to whoever was on the till, not to whoever dispensed; a dispensed
    line carries no stored value at all.

`by_pharmacist`'s own docstring argued against having the filter here for
exactly that reason - "narrowing the figures that do while leaving those alone
gives a screen where no two numbers are about the same thing, and the screen
would not say which were which". The filter exists anyway because it was asked
for twice, and the thing that makes it honest rather than misleading is the
`narrowed.cannot_reach` list: the service says which tiles its answer did not
narrow, and the screen marks those tiles.

So there are two failures to guard, and the second is the dangerous one:

  1. a filter that does not narrow what it claims to - caught by the windows
     failing to sum to the whole day.
  2. a filter that narrows SOME figures and says nothing - which draws one
     pharmacist's 25 scripts beside the whole shop's $781 of takings, with
     nothing on screen to say they are different questions. Nobody would read
     that as an error. They would read it as a pharmacist who sells a great
     deal, and the report would be used.

FOUR CHECKS

  1. Three abutting hour windows sum to the whole day, figure for figure.
  2. An hour window declares that the books are out of its reach, and the
     profit figure really is unmoved by it.
  3. A pharmacist narrows the scripts and the items to that person's own
     count, leaves every money and customer figure at the whole shop's, and
     declares all six of them.
  4. The breakdown under the band is never narrowed to the chosen person -
     it is both the selector's list and what that person is read against.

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
from app.models import Sale, User                     # noqa: E402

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


# ----------------------------------------------------------------- a client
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
    token = auth.create_token(me, db)
    return db, TestClient(app), {"Authorization": f"Bearer {token}"}


db, client, HEAD = _client()


def busiest_day() -> str:
    """The day with the most sales on it, so the checks have something to see."""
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


#: The figures an hour window must narrow, and the slack each is allowed.
#: Money to the cent; counts exactly.
ADDS_UP = ("collected", "invoiced", "customers", "scripts", "items",
           "aid_claims", "dispensary", "front_shop", "shortfall")


def check_hours_add_up():
    """Three abutting windows must come to the whole day, figure for figure.

    THE WHOLE POINT OF THE SUM. A clock applied to some components of a day
    and not others does not error - it produces a row whose takings are a
    morning's and whose scripts are the day's, and the derived figures then
    read as a finding. Three windows that cover the day and overlap nowhere
    can only sum to the day if every component took the same clock.
    """
    print("1. three hour windows sum to the whole day")
    whole = ask()
    if not whole:
        return
    parts = [("00:00", "07:59"), ("08:00", "11:59"), ("12:00", "23:59")]
    summed = {k: 0.0 for k in ADDS_UP}
    for since, until in parts:
        got = ask(from_time=since, to_time=until)
        if not got:
            return
        for k in summed:
            summed[k] += float(got.get(k) or 0)
    for k in ADDS_UP:
        want = float(whole.get(k) or 0)
        if abs(summed[k] - want) > 0.011:
            fault(f"{k}: the three windows came to {summed[k]:,.2f} against "
                  f"a whole day of {want:,.2f}")
    print(f"   {len(ADDS_UP)} figures over {DAY}, "
          f"{whole['customers']} customers and {whole['scripts']} scripts")

    # AND A MIDNIGHT-CROSSING WINDOW IS NOT AN EMPTY SET. 22:00 to 02:00 is
    # four hours of a night pharmacy; read the wrong way round it answers
    # nothing, and a night shift with no scripts looks like a quiet night.
    night = ask(from_time="22:00", to_time="02:00")
    late = ask(from_time="22:00", to_time="23:59")
    early = ask(from_time="00:00", to_time="02:00")
    if night and late and early:
        want = float(late["invoiced"]) + float(early["invoiced"])
        if abs(float(night["invoiced"]) - want) > 0.011:
            fault(f"22:00-02:00 invoiced {night['invoiced']:,.2f}, but the "
                  f"two halves of it come to {want:,.2f}")

    # A TIME THAT IS NOT A TIME IS NO FILTER, and must not claim to be one.
    junk = ask(to_time="banana")
    if junk:
        if abs(float(junk["collected"]) - float(whole["collected"])) > 0.011:
            fault("a time it could not read narrowed the day anyway")
        if (junk.get("narrowed") or {}).get("cannot_reach"):
            fault("a time it could not read still declared a narrowing")


def check_hours_declare_the_books():
    """An hour window must say that the profit tile is out of its reach."""
    print("2. an hour window says the books have no clock")
    whole = ask()
    morning = ask(from_time="08:00", to_time="11:59")
    if not whole or not morning:
        return
    said = (morning.get("narrowed") or {}).get("cannot_reach") or []
    if "profit" not in said:
        fault("an hour window did not declare the profit tile unreachable, "
              "so the screen draws the whole day's profit under a "
              "morning's takings with nothing saying so")
    # And it really is unmoved - a declaration about a figure that DID move
    # is as wrong as no declaration.
    for key in ("gross_profit", "net_profit", "cost_of_sales", "expenses"):
        a, b = whole.get(key), morning.get(key)
        if a is None and b is None:
            continue
        if a is None or b is None or abs(float(a) - float(b)) > 0.011:
            fault(f"{key} moved with the hours ({a} to {b}) while the "
                  f"answer declared the books unreachable")
    print(f"   declared: {said}; profit {whole.get('gross_profit')} either way")


#: What a pharmacist filter must NOT move, and the tile key each belongs to.
WHOLE_SHOP = (("collected", "collected"), ("invoiced", "collected"),
              ("still_to_collect", "collected"), ("customers", "customers"),
              ("walk_ins", "customers"), ("named_sales", "customers"),
              ("aid_claims", "aids"), ("aid_answered", "aids"),
              ("shortfall", "shortfall"), ("dispensary", "split"),
              ("front_shop", "split"))


def check_a_pharmacist_narrows_only_their_work():
    """One person's scripts, the whole shop's money, and all of it declared."""
    print("3. a pharmacist narrows their work and declares the rest")
    whole = ask()
    if not whole:
        return
    everybody = whole.get("who_dispensed") or []
    named = [r for r in everybody if r.get("user_id")]
    if not named:
        print("   nobody dispensed on this day; skipping")
        return
    pick = named[0]
    mine = ask(user_id=pick["user_id"])
    if not mine:
        return

    # ---- the two figures it DOES reach
    for key in ("scripts", "items"):
        if int(mine.get(key) or 0) != int(pick.get(key) or 0):
            fault(f"{key} for {pick['who']} came back {mine.get(key)} "
                  f"against their own {pick.get(key)} in the breakdown")

    # ---- and everything it does not
    said = set((mine.get("narrowed") or {}).get("cannot_reach") or [])
    for key, tile in WHOLE_SHOP:
        a, b = float(whole.get(key) or 0), float(mine.get(key) or 0)
        if abs(a - b) > 0.011:
            fault(f"{key} moved with the pharmacist ({a:,.2f} to {b:,.2f}); "
                  f"a sale belongs to whoever was on the till")
        if tile not in said:
            fault(f"the {tile} tile holds {key}, which a pharmacist filter "
                  f"cannot narrow, and the answer did not declare it")

    # ---- the person's own name, echoed back
    if not (mine.get("narrowed") or {}).get("who"):
        fault("the chosen pharmacist's name was not echoed, so the screen "
              "can only name them from its own picker - which is what was "
              "asked for, not what was applied")
    # ---- nought scripts and never here are different answers
    if (mine.get("narrowed") or {}).get("who_worked") is not True:
        fault(f"{pick['who']} dispensed {pick['scripts']} scripts and the "
              f"answer did not say they worked")
    print(f"   {pick['who']}: {mine['scripts']} of the day's "
          f"{whole['scripts']} scripts; {len(said)} tiles declared")


def check_the_breakdown_keeps_everybody():
    """The breakdown is the selector's list, so it is never narrowed.

    Narrowed to the chosen person it answers with one row: the selector loses
    its other options, and there is nothing left on screen to read that
    person's share against. "25 of the day's 40" is the question somebody is
    actually asking and one row cannot answer it.
    """
    print("4. the breakdown still holds everybody")
    whole = ask()
    if not whole:
        return
    everybody = whole.get("who_dispensed") or []
    named = [r for r in everybody if r.get("user_id")]
    if len(named) < 1:
        print("   nobody dispensed on this day; skipping")
        return
    mine = ask(user_id=named[0]["user_id"])
    if not mine:
        return
    theirs = mine.get("who_dispensed") or []
    if len(theirs) != len(everybody):
        fault(f"choosing one dispenser cut the breakdown from "
              f"{len(everybody)} rows to {len(theirs)}, which empties the "
              f"selector that chose them")
    # And the hours DO narrow it, or the breakdown's scripts would not add up
    # to the headline it sits under.
    morning = ask(from_time="00:00", to_time="07:59")
    if morning:
        band = int(morning.get("scripts") or 0)
        rows = sum(int(r.get("scripts") or 0)
                   for r in (morning.get("who_dispensed") or []))
        if rows < band:
            fault(f"the breakdown counted {rows} scripts under a band "
                  f"showing {band}; it did not take the same hours")
    print(f"   {len(everybody)} dispensers, kept under a filter")


# --------------------------------------------------------------- the plants
#: Each is a real way this breaks, applied to the SOURCE and re-checked in a
#: fresh subprocess - per `a-plant-needs-a-fresh-process`, rewriting a module
#: this process has already imported tests nothing, and per
#: `a-plant-must-not-write-bytecode` the subprocess runs with bytecode off so
#: the planted module does not outlive the restore.
PLANTS = (
    # The clock on some components and not others. This is what a careless
    # implementation looks like: the till takes the hours, the dispensings
    # do not, and nothing errors.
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

    # The narrowing happens and nothing is declared. The dangerous one: every
    # figure is individually correct and the screen reads as one answer.
    ("nothing is declared",
     "backend/app/services/dispensary_performance.py",
     'HOURS_CANNOT_REACH = ("profit",)',
     'HOURS_CANNOT_REACH = ()'),

    ("a pharmacist declares nothing",
     "backend/app/services/dispensary_performance.py",
     '''PHARMACIST_CANNOT_REACH = ("collected", "profit", "aids", "shortfall",
                           "customers", "split")''',
     'PHARMACIST_CANNOT_REACH = ("profit",)'),

    # The breakdown narrowed with the band, emptying its own selector.
    ("the breakdown narrows too",
     "backend/app/services/dispensary_performance.py",
     """    dispensers = by_pharmacist(db, start, end, branch_id,
                               from_minute=from_minute, to_minute=to_minute)""",
     """    dispensers = by_pharmacist(db, start, end, branch_id,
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
    for line in (done.stdout or "").splitlines():
        if "FAULT" in line or line.startswith(("1.", "2.", "3.", "4.")):
            print("   " + line.strip())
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
    check_hours_declare_the_books()
    print()
    check_a_pharmacist_narrows_only_their_work()
    print()
    check_the_breakdown_keeps_everybody()
    raise SystemExit(report("a-filter-says-what-it-could-not-reach"))
