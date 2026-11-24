# -*- coding: utf-8 -*-
"""Dispensing a script must not drift back to a hundred round trips.

WHAT THIS IS HOLDING ON TO

On 24 November 2026 a claimed dispensing cost 131 round trips and a cash one
58. Nothing was slow in itself; there were simply a great many journeys, and at
95ms each - measured from inside the server with `GET /api/health?db_probe=N`,
not inferred from outside - that is twelve seconds of a pharmacist standing at
a counter. By the end of that day the claimed path was 74 and the cash path 41.

None of it was one clever change. It was: the funder's route worked out once
instead of four times; the per-line reads batched; every medicine's lock taken
in one go instead of three round trips a line; the settings read once a request
instead of once a setting; the reply read back in one statement instead of ten
lazy loads; and a claim no longer looked for on a cash sale where none can
exist.

EVERY ONE OF THOSE IS A DUPLICATE THAT COULD COME BACK, and one of them came
back once already. A lazy load reintroduced by a new field on `SaleOut`, a
helper called inside the line loop instead of before it, a second `route()`
added by somebody who did not know the first was passed down - each is
invisible locally, where a statement costs microseconds, and each is a second
of somebody's afternoon on the hosted estate. So this is a budget, not a golden
number: generous enough that a legitimate addition passes, tight enough that a
duplicate fails here rather than in a pharmacy three weeks later.

AND A SLOPE, WHICH A BUDGET ALONE MISSES. A one-line script and a six-line
script are different products: the per-medicine cost is what makes a family's
repeat script slow, and a budget on the total would let it double while a
one-line test stayed green. The development database has only single-line
scripts to offer, so the three-line one is built here, on the copy.

IT WORKS ON A COPY, AND NEVER ON THE REAL THING. Dispensing consumes stock and
spends a repeat; run against the development database directly this would eat a
script every time and the second run would measure something different from
the first.

    python -E qa/a-dispensing-query-budget.py
    python -E qa/a-dispensing-query-budget.py --plant
"""
import collections
import logging
import os
import pathlib
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import warnings

logging.disable(logging.WARNING)
warnings.filterwarnings("ignore")

ROOT = pathlib.Path(__file__).resolve().parents[1]

#: Measured on 24 November 2026, cash, on a copy of the development database:
#: 41 round trips for one medicine, and 9.5 for each extra one. The budgets
#: leave room for a legitimate addition and fail on a reintroduced duplicate.
BUDGET_ONE = 48
PER_EXTRA = 11

#: Stock a product needs for a line to be dispensable here. Low on purpose:
#: the development database carries very little stock, and this guard is
#: counting round trips, not testing the shelf.
ENOUGH = 50

#: The most times each table may be READ while dispensing, whatever the number
#: of medicines. Each figure is the measured count plus one, and each of these
#: tables was read more often than this at some point that day.
AT_MOST = {
    "products": 4,            # the catalogue, and every locked row in one go
    "sales": 4,
    "patients": 3,
    "prescriptions": 3,
    "prescription_items": 3,
    "settings": 1,            # read once a request and held on the session
    "users": 2,
    # A CASH SALE CANNOT HAVE A CLAIM. The sale is created in the same
    # transaction as the dispensing, so the only claim that could be on it is
    # one this request raised - and a cash dispensing raises none. The read
    # went out on every cash dispensing in the product and came back empty
    # every time.
    "claims": 0,
}


def newest_copy() -> tuple[pathlib.Path | None, str]:
    """A throwaway copy of the most recent development database."""
    found = [p for p in (ROOT / "backend").glob("*.db")
             if p.stat().st_size > 1_000_000
             and "before-" not in p.name and p.name != "profile.db"]
    if not found:
        return None, "no development database to copy"
    src = max(found, key=lambda p: p.stat().st_mtime)
    dst = pathlib.Path(tempfile.gettempdir()) / "rx-dispense-budget.db"
    shutil.copyfile(src, dst)
    return dst, src.name


COPY, WHICH = newest_copy()
if COPY is None:
    print(f"  --   {WHICH}; dispensing not budgeted")
    sys.exit(0)

os.environ["DATABASE_URL"] = f"sqlite:///{COPY.as_posix()}"
sys.path.insert(0, str(ROOT / "backend"))

# Repeats, on the copy. Without this every candidate is refused with "no
# repeats remaining (0/0)" and the guard would measure a 400.
raw = sqlite3.connect(COPY)
raw.execute("UPDATE prescription_items SET repeats_allowed=9, repeats_used=0, "
            "next_repeat_date=NULL")
raw.commit()
raw.close()

from fastapi.testclient import TestClient                      # noqa: E402
from sqlalchemy import event, text as sa_text                  # noqa: E402

from app import auth, branch_scope, models, tenancy            # noqa: E402
from app.database import SessionLocal, engine                  # noqa: E402
from app.main import app                                       # noqa: E402

TOTAL = {"n": 0}
READS: collections.Counter = collections.Counter()
ON = {"v": False}


@event.listens_for(engine, "before_cursor_execute")
def _tick(conn, cur, statement, params, context, many):
    if not ON["v"]:
        return
    TOTAL["n"] += 1
    one = " ".join(statement.split())
    if one[:6].upper() == "SELECT" and " FROM " in one:
        READS[one.split(" FROM ", 1)[1].split(" ")[0]] += 1


# A COMMIT and a BEGIN are each their own journey to a hosted database, and
# psycopg sends BEGIN as a statement of its own. Counting only
# `before_cursor_execute` misses both and flatters the figure.
event.listens_for(engine, "commit")(
    lambda conn: TOTAL.__setitem__("n", TOTAL["n"] + ON["v"]))
event.listens_for(engine, "begin")(
    lambda conn: TOTAL.__setitem__("n", TOTAL["n"] + ON["v"]))

#: Set on the throwaway copy only, and gone with the temporary file. No real
#: password is used or needed.
PASSWORD = "budget-guard-on-a-throwaway-copy"


def prepare():
    """A signed-in client, a one-line script and a three-line one.

    Raises rather than returns on a schema mismatch, because a guard that
    cannot run must say so loudly. A development database left behind by a
    migration would otherwise make this print nothing and pass.
    """
    db = SessionLocal()
    tenancy.stamp(db)
    branch_scope.stamp(db)
    scripts: dict[int, tuple[int, list[int]]] = {}
    with tenancy.unscoped(), branch_scope.every_branch():
        user = (db.query(models.User)
                .filter(models.User.username == "admin").first())
        if user is None:
            raise RuntimeError(f"no 'admin' user in {WHICH}")
        user.password_hash = auth.hash_password(PASSWORD)
        db.commit()
        shop = user.pharmacy_id

        # THE SCRIPTS OF THIS USER'S OWN PHARMACY. A candidate chosen across
        # the whole file is answered "Prescription not found" by the tenancy
        # filter, and the guard would then measure a 404.
        stocked = [r[0] for r in db.execute(sa_text(
            "SELECT id FROM products WHERE pharmacy_id = :shop "
            "  AND quantity_on_hand > :enough AND active = 1 LIMIT 8"),
            {"shop": shop, "enough": ENOUGH}).fetchall()]
        rows = db.execute(sa_text(
            "SELECT p.id, count(i.id) FROM prescriptions p "
            "JOIN prescription_items i ON i.prescription_id = p.id "
            "JOIN products pr ON pr.id = i.product_id "
            "WHERE p.status = 'active' AND p.pharmacy_id = :shop "
            "  AND pr.quantity_on_hand > :enough "
            "GROUP BY p.id ORDER BY count(i.id) DESC LIMIT 60"),
            {"shop": shop, "enough": ENOUGH}).fetchall()
        if not rows:
            raise RuntimeError(
                f"nothing dispensable in {WHICH}: no active script whose "
                f"medicines have more than {ENOUGH} units in stock")

        def items_of(rx):
            return [r[0] for r in db.execute(sa_text(
                "SELECT i.id FROM prescription_items i "
                "JOIN products pr ON pr.id = i.product_id "
                "WHERE i.prescription_id = :r "
                "  AND pr.quantity_on_hand > :enough"),
                {"r": rx, "enough": ENOUGH}).fetchall()]

        for rx, _ in rows:
            got = items_of(rx)
            if got and len(got) not in scripts:
                scripts[len(got)] = (rx, got)


        # A THREE-LINE SCRIPT, BUILT HERE, because the development database
        # offers only one-line ones and the slope is the half of this that a
        # one-line measurement cannot see. Input data on a throwaway copy, not
        # a pre-built end state: the dispensing still has to do all its own
        # work on these lines.
        if 3 not in scripts and len(stocked) >= 3 and rows:
            spare = next((rx for rx, _ in rows if rx != scripts.get(
                min(scripts), (None,))[0]), rows[0][0])
            have = {r[0] for r in db.execute(sa_text(
                "SELECT product_id FROM prescription_items "
                "WHERE prescription_id = :r"), {"r": spare}).fetchall()}
            for pid in stocked:
                if len(items_of(spare)) >= 3:
                    break
                if pid in have:
                    continue
                # `pharmacy_id` EXPLICITLY. `PrescriptionItem` is
                # tenanted, and a row written without it is invisible to the
                # tenancy filter - `_dispense` then sees one line where three
                # were asked for, the measurement comes back identical to the
                # one-line one, and the slope reads 0.0 and passes. That is
                # exactly what this fixture did on its first run.
                db.execute(sa_text(
                    "INSERT INTO prescription_items "
                    "(prescription_id, product_id, quantity, "
                    " repeats_allowed, repeats_used, repeat_interval_days, "
                    " pharmacy_id) "
                    "VALUES (:r, :p, 1, 9, 0, 30, :shop)"),
                    {"r": spare, "p": pid, "shop": shop})
                have.add(pid)
            db.commit()
            got = items_of(spare)
            if len(got) >= 2:
                scripts[len(got)] = (spare, got)
    db.close()

    client = TestClient(app)
    got = client.post("/api/auth/login",
                      json={"username": "admin", "password": PASSWORD})
    if got.status_code != 200:
        raise RuntimeError(f"could not sign in to the copy of {WHICH}: "
                           f"{got.text[:160]}")
    return client, scripts, {"Authorization": f"Bearer {got.json()['access_token']}"}


def blocking_ids(rx: int, items: list[int]) -> list[int]:
    """The counter messages a dispenser would have to acknowledge first.

    Every patient on the development database has a recorded allergy or a
    chronic condition, and the dispensing refuses - correctly, with 409
    MESSAGE_UNACKNOWLEDGED - until somebody says they have read it. The
    refusal carries the words and not the ids, so they are asked for here. A
    guard that dodged this by picking a patient with nothing recorded would be
    measuring a path no real dispensing takes.
    """
    from app.services import messages as _messages

    db = SessionLocal()
    tenancy.stamp(db)
    branch_scope.stamp(db)
    try:
        with tenancy.unscoped(), branch_scope.every_branch():
            script = db.get(models.Prescription, rx)
            if script is None:
                return []
            products = [r[0] for r in db.execute(sa_text(
                "SELECT product_id FROM prescription_items WHERE id IN "
                "(" + ",".join(str(int(i)) for i in items) + ")")).fetchall()]
            found = _messages.for_dispensing(
                db, patient_id=script.patient_id, product_ids=products,
                medical_aid_id=(script.patient.medical_aid_id
                                if script.patient else None))
            return list(found.get("must_acknowledge") or [])
    finally:
        db.close()


def dispense(client, headers, rx, items, ack):
    """Cash, deliberately: a claim would telephone a funder from a guard."""
    return client.post(f"/api/prescriptions/{rx}/dispense", headers=headers,
                       json={"item_ids": items, "pharmacist_initial": "KD",
                             "script_sighted": True, "id_verified": True,
                             "prescriber_verified": True,
                             "acknowledged_message_ids": ack})


def faults() -> list[str]:
    bad: list[str] = []
    client, scripts, headers = prepare()
    print(f"  on a copy of {WHICH}, line counts available: "
          f"{sorted(scripts)}")

    acks = {n: blocking_ids(*scripts[n]) for n in scripts}

    # WARM EVERY SCRIPT, not just the first. The first dispensing in a process
    # seeds the chart of accounts and opens the trading period; the first
    # dispensing of a given SCRIPT also records its message acknowledgements.
    # Both are one-off, and warming only one script would put the second
    # one's acknowledgement writes inside the measurement and read as
    # per-medicine cost.
    for n in sorted(scripts):
        dispense(client, headers, *scripts[n], acks[n])

    measured: dict[int, int] = {}
    for lines in sorted(scripts):
        TOTAL["n"] = 0
        READS.clear()
        ON["v"] = True
        made = dispense(client, headers, *scripts[lines], acks[lines])
        ON["v"] = False
        if made.status_code != 200:
            bad.append(f"a {lines}-medicine dispensing was refused, so "
                       f"nothing was measured: {made.text[:200]}")
            continue
        measured[lines] = TOTAL["n"]
        budget = BUDGET_ONE + PER_EXTRA * (lines - 1)
        ok = TOTAL["n"] <= budget
        print(f"  {'ok  ' if ok else 'FAIL'} {TOTAL['n']:4d} round trips to "
              f"dispense {lines} medicine(s) (budget {budget})")
        if not ok:
            over = TOTAL["n"] - budget
            bad.append(f"{lines} medicine(s): {TOTAL['n']} round trips, "
                       f"budget {budget} - at 95ms each that is "
                       f"{over * 0.095:.1f}s more of a pharmacist's time "
                       f"than it should be")
        for table, cap in AT_MOST.items():
            seen = READS.get(table, 0)
            if seen > cap:
                bad.append(f"{lines} medicine(s): {table} was read {seen} "
                           f"times, at most {cap} is expected - each extra "
                           f"read is about 95ms for an answer already in hand")

    # ---- the slope, which a total alone would let double ---------------
    if len(measured) >= 2:
        low, high = min(measured), max(measured)
        slope = (measured[high] - measured[low]) / (high - low)
        ok = slope <= PER_EXTRA
        print(f"  {'ok  ' if ok else 'FAIL'} {slope:4.1f} round trips per "
              f"extra medicine (budget {PER_EXTRA})")
        if not ok:
            bad.append(f"{slope:.1f} round trips per extra medicine, budget "
                       f"{PER_EXTRA}. A six-medicine repeat script is where "
                       f"that is felt, and a one-line measurement would not "
                       f"see it at all")
    else:
        bad.append("only one line count could be measured, so the per-medicine "
                   "slope was not checked - and the slope is the half of this "
                   "that a one-line script cannot show")
    return bad


def report(bad: list[str]) -> int:
    print()
    if bad:
        print("FAIL a dispensing is over budget")
        for line in bad:
            print("       " + line)
        return 1
    print("ok   dispensing stays inside its budget, and so does each extra "
          "medicine")
    return 0


PLANTS = {
    "the medicines locked one at a time again": (
        "backend/app/routers/prescriptions_router.py",
        "                already_locked=True,",
        "                already_locked=False,"),
    "the settings read once per setting again": (
        "backend/app/routers/settings_router.py",
        "    held = _settings_now(db)\n    if held is not None:\n"
        "        raw = held.get(key, \"\")",
        "    held = None\n    if held is not None:\n"
        "        raw = held.get(key, \"\")"),
    "a claim looked for on a cash sale that cannot have one": (
        "backend/app/routers/prescriptions_router.py",
        "    raised = None\n    if a_claim_was_attempted:",
        "    raised = None\n    if True:"),
}

# WHAT THIS GUARD DOES NOT HOLD, SAID RATHER THAN QUIETLY TUNED FOR.
#
# The reply's eager loading - `sale_reading.one_sale_fully` and the
# `populate_existing` that makes its loaders apply at all - is worth nine
# round trips on a CLAIMED dispensing of a well-stocked script, where there
# are tenders, allocations, batches and a claim hanging off the sale to walk.
# On the cash dispensings this guard can run against the development database
# there is very little on the sale, so turning that eager loading off costs a
# round trip or two - less than the slack the budget deliberately leaves for a
# legitimate addition.
#
# A plant for it was written and then taken out. Tightening BUDGET_ONE from 48
# to 45 would have caught it, and would also have failed this guard the next
# time somebody adds one honest query, which is the opposite of what a budget
# is for. Better a guard that says what it covers than one tuned until every
# plant goes green.


def plant() -> int:
    missed = []
    for name, (rel, old, new) in PLANTS.items():
        path = ROOT / rel
        original = path.read_bytes()
        text = original.decode("utf-8").replace("\r\n", "\n")
        if text.count(old) != 1:
            print("  ?? %s: the line to break was not found once (%d)"
                  % (name, text.count(old)))
            missed.append(name)
            continue
        try:
            path.write_text(text.replace(old, new, 1), encoding="utf-8")
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            env.pop("DATABASE_URL", None)     # the child makes its own copy
            done = subprocess.run([sys.executable, "-E", __file__],
                                  capture_output=True, text=True,
                                  env=env, cwd=str(ROOT))
            if done.returncode == 0:
                print("  MISSED " + name)
                missed.append(name)
            else:
                print("  caught " + name)
        finally:
            path.write_bytes(original)
    print("%d/%d plants caught" % (len(PLANTS) - len(missed), len(PLANTS)))
    return 1 if missed else 0


if __name__ == "__main__":
    if "--plant" in sys.argv:
        sys.exit(plant())
    try:
        sys.exit(report(faults()))
    except RuntimeError as exc:
        # Loudly, not quietly. A guard that cannot run is not a guard that
        # passed, and the one that sat green for weeks on the shelf path is
        # the reason this says so.
        print(f"FAIL the dispensing budget could not be measured: {exc}")
        sys.exit(1)
