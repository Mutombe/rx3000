"""The five new trackers measure something, or say they could not.

WHY THIS GUARD EXISTS

Five things were asked for on one WhatsApp list, and four of them share a
single failure that is invisible on screen: a figure that was never measured,
drawn as a figure. A blank cell reads as nought to every pair of eyes and to
every SUM written underneath it, and a nought on a performance screen is a
claim about the business.

  THE MONTH-END SPLIT must add up. A group target of 40,000 shared across
  four shops has to come back as 40,000. The arithmetic that divides it by
  turnover share has an exception in it - the shops with no trade behind them
  take an equal slice off the top - and an exception in a sum is how a total
  stops being the total. A split that comes to 38,500 is a split head office
  will notice in March and not in November.

  A RATE IS NOT SHARED OUT. Splitting a 50% gross margin across four shops as
  12.5% each is the arithmetic working perfectly on a question nobody asked.

  A HISTORIC MONTH IS NOT A SALE. September and October have to be loaded
  from the old system, and the tempting fix is to write them into `sales`.
  That is not reversible: invented sale rows reach the VAT return, the fiscal
  day, the debtors' ledger and every audit trail, and no later reader can
  tell them from the real ones. `history_load` must never write one.

  A BLANK CELL IS NOT A NOUGHT. `_number("")` is the one place that
  distinction is made for the whole feature, and `None` has to survive all
  the way to the screen.

  AND EXPENSES COME OFF THE JOURNAL, not off the form. A pharmacy whose
  bookkeeper posts salaries as an ordinary journal entry would otherwise be
  told it spends nothing on salaries.

Run it from the repository root:

    python -E qa/a-tracker-never-invents-the-figure-it-lacks.py
    python -E qa/a-tracker-never-invents-the-figure-it-lacks.py --plant
"""

from __future__ import annotations

import io
import os
import pathlib
import subprocess
import sys
from datetime import date, datetime, timedelta

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent

SCRATCH = pathlib.Path(os.environ.get("SCRATCH", ".")) / "trackers-guard.sqlite"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = "sqlite:///%s" % SCRATCH.as_posix()

sys.path.insert(0, str(ROOT / "backend"))

from app.database import Base, engine, SessionLocal          # noqa: E402
from app import branch_scope, models, tenancy                # noqa: E402
from app.services import branch_targets, history_load        # noqa: E402

SERVICES = ROOT / "backend" / "app" / "services"
TARGETS = str(SERVICES / "branch_targets.py")
HISTORY = str(SERVICES / "history_load.py")
EXPENSES = str(SERVICES / "expenses.py")
REQUESTS = str(SERVICES / "patient_requests.py")
EXPORT = str(ROOT / "backend" / "app" / "routers"
             / "dispensing_extras_router.py")

#: The month being planned, and the one whose trade the split is weighed on.
TODAY = date.today()
PERIOD = "%04d-%02d" % (TODAY.year + 1, 1)


def session():
    db = SessionLocal()
    tenancy.stamp(db)
    branch_scope.stamp(db)
    return db


def build() -> tuple[int, list[int]]:
    """Three shops that trade 60/30/10, and a fourth that has not opened."""
    Base.metadata.create_all(engine)
    with tenancy.unscoped(), branch_scope.every_branch():
        db = session()
        group = models.Pharmacy(name="Care Xpress")
        db.add(group)
        db.commit()

        made = []
        for name, code in (("Avondale", "AVN"), ("Borrowdale", "BOR"),
                           ("Chinamano", "CHN"), ("Newlands", "NEW")):
            branch = models.Branch(name=name, code=code, active=True,
                                   pharmacy_id=group.id)
            db.add(branch)
            made.append(branch)
        db.commit()
        ids = [b.id for b in made]

        # Trade in the month before the one being planned: 6,000 / 3,000 /
        # 1,000 and nothing at all at Newlands.
        when = datetime(TODAY.year, 12, 15, 11, 0, 0)
        for branch_id, total in zip(ids, (6000.0, 3000.0, 1000.0)):
            db.add(models.Sale(
                sale_number="S%d" % branch_id, branch_id=branch_id,
                total=total, status="paid",
                created_at=when, pharmacy_id=group.id))
        # And one cancelled sale, which must not weigh on anybody's target.
        # Two statuses mean cancelled and only one of them is "void".
        db.add(models.Sale(
            sale_number="SX", branch_id=ids[2], total=99000.0,
            status="credited", created_at=when, pharmacy_id=group.id))
        db.commit()
        group_id = group.id
        db.close()
    return group_id, ids


def near(a, b) -> bool:
    return abs(float(a or 0) - float(b)) < 0.02


def faults() -> list[str]:
    said: list[str] = []
    group_id, ids = build()
    token = tenancy.set_current_pharmacy(group_id)
    try:
        with branch_scope.every_branch():
            db = session()
            try:
                said += targets(db, ids)
                said += history(db)
            finally:
                db.close()
    finally:
        tenancy.reset_current_pharmacy(token)
    said += sources()
    return said


# ------------------------------------------------------------- the month end

def targets(db, ids: list[int]) -> list[str]:
    said: list[str] = []

    # ---- a money target is shared out, and the shares add up ------------
    split = branch_targets.propose(db, period=PERIOD, key="turnover_month",
                                   total=40000.0)
    figures = {r["branch_id"]: r["proposed"] for r in split["branches"]}
    if not near(sum(figures.values()), 40000.0):
        said.append(
            "The month's target was shared out and the shops' figures come "
            "to %.2f against the group's 40000.00. A split that does not add "
            "up is a group target nobody is actually carrying - and the "
            "shortfall only shows up at the end of the month."
            % sum(figures.values()))
    if not split["divides"]:
        said.append("A money target is no longer divided between the shops.")

    # Weighed on trade, not shared equally: 6,000 of the 10,000 traded is
    # the largest share and 1,000 the smallest.
    if not (figures[ids[0]] > figures[ids[1]] > figures[ids[2]]):
        said.append(
            "The shops' targets do not follow what they took (%s). Four "
            "shops taking 60/30/10 given a quarter each is four targets "
            "nobody believes." % figures)

    # ---- a shop with no trade is asked for something --------------------
    if not figures[ids[3]]:
        said.append(
            "A shop with no trade behind it is given a target of nought, "
            "which is a shop nobody is asking anything of.")

    # ---- a cancelled sale weighs on nobody ------------------------------
    #
    # 99,000 was credited at Chinamano. If it counted, Chinamano would carry
    # almost the whole group target.
    if figures[ids[2]] > figures[ids[0]]:
        said.append(
            "A cancelled sale is still weighing on the split, so the shop "
            "that reversed a large sale is handed the group's target. A sale "
            "is void OR credited and both mean cancelled.")

    # ---- a rate is repeated, not divided --------------------------------
    rate = branch_targets.propose(db, period=PERIOD, key="gp_pct", total=50.0)
    if rate["divides"]:
        said.append(
            "A percentage target is shared out between the shops, so a 50% "
            "gross margin becomes 12.5% each. A rate is the same promise at "
            "every counter.")
    for row in rate["branches"]:
        if not near(row["proposed"], 50.0):
            said.append(
                "%s is asked for a margin of %s rather than the 50%% every "
                "counter carries." % (row["branch"], row["proposed"]))
            break

    # ---- and a ceiling is not divided either ----------------------------
    if branch_targets.propose(db, period=PERIOD, key="purchases_day",
                              total=2000.0)["divides"]:
        said.append(
            "A purchases BUDGET is shared out by turnover, so the busiest "
            "shop is given the largest ceiling and told to spend up to it.")

    # ---- nothing is overwritten -----------------------------------------
    branch_targets.save(db, period=PERIOD, key="turnover_month",
                        values={ids[0]: 24000.0}, group=40000.0)
    later = branch_targets.next_month(PERIOD)
    branch_targets.save(db, period=later, key="turnover_month",
                        values={ids[0]: 9999.0}, group=40000.0)
    kept, basis = branch_targets.effective(db, "turnover_month",
                                           branch_id=ids[0], period=PERIOD)
    if not near(kept, 24000.0):
        said.append(
            "Setting next month's target changed this month's, so a month "
            "closed at 94%% of target quietly becomes a month closed at 94%% "
            "of whatever the number happens to be now. (%s)" % kept)
    if basis == "group":
        said.append("A branch with its own row is still graded against the "
                    "pharmacy-wide figure.")

    # ---- and a branch without a row is TOLD it fell back ----------------
    _, fell = branch_targets.effective(db, "turnover_month",
                                       branch_id=ids[1], period=PERIOD)
    if fell != "group":
        said.append(
            "A branch with no figure of its own is not told it is being "
            "graded against the group's. 'Every shop is being graded against "
            "the same number' is usually a sign that nobody has done the "
            "month-end split, and the screen has to be able to say so.")
    return said


# ---------------------------------------------------- the months before this

def history(db) -> list[str]:
    said: list[str] = []

    # ---- a blank cell is not a nought -----------------------------------
    for blank in ("", "   ", "-", "n/a"):
        if history_load._number(blank) is not None:
            said.append(
                "A blank cell reads as %r rather than as nothing. A pharmacy "
                "whose old system did not export purchases would be reported "
                "as having bought nothing in September."
                % history_load._number(blank))
            break
    if history_load._number("(1,234.50)") != -1234.5:
        said.append("An accounting negative is read as a positive: %s"
                    % history_load._number("(1,234.50)"))
    if history_load._number("$12,345.67") != 12345.67:
        said.append("A cell with a currency mark in it cannot be read.")

    # ---- every way a month is written -----------------------------------
    for written, want in (("September 2026", "2026-09"),
                          ("2026-09", "2026-09"),
                          ("30/09/2026", "2026-09"),
                          ("Oct-26", "2026-10")):
        got = history_load._period(written)
        if got != want:
            said.append("%r is read as %r rather than %r, so a month from "
                        "the old system is refused or filed in the wrong "
                        "place." % (written, got, want))

    # ---- a file is read, then loaded, and loading it twice is one month --
    csv = (b"Month,Turnover,Dispensary,Front shop,Scripts\n"
           b"September 2026,18000,11000,7000,1240\n"
           b"October 2026,19500,12000,7500,\n")
    heard = history_load.read(csv, "propharm.csv")
    if len(heard["rows"]) != 2:
        said.append("A two-month export is read as %d rows."
                    % len(heard["rows"]))
    if heard["rows"][1].get("scripts") is not None:
        said.append(
            "A blank scripts cell survives the reader as a figure, so a "
            "month whose script count was not exported reports nought "
            "scripts dispensed.")

    first = history_load.load(db, heard, source="propharm.csv")
    again = history_load.load(db, heard, source="propharm.csv")
    if first["written"] != 2:
        said.append("Two months were read and %d were written."
                    % first["written"])
    if again["written"] or again["replaced"] != 2:
        said.append(
            "Loading the same file twice doubles the months. People load a "
            "file again when they are not sure it worked, and a tracker that "
            "added September to itself is worse than one that refused.")
    rows = history_load.months(db)
    if len(rows) != 2:
        said.append("After loading the same export twice there are %d "
                    "historic months, not 2." % len(rows))

    # ---- the figure the file did not give stays missing ------------------
    october = [r for r in rows if r["period"] == "2026-10"]
    if october and october[0].get("scripts") is not None:
        said.append(
            "A month whose scripts were never exported reports a script "
            "count. See `never-a-dash-for-missing-data`: the words go in the "
            "cell, not a nought.")

    # ---- and nothing of this ever became a sale --------------------------
    if db.query(models.Sale).filter(models.Sale.sale_number.like("%2026-09%")).count():
        said.append("Loading a historic month wrote a sale.")
    return said


# ------------------------------------------------------- read off the source

def sources() -> list[str]:
    said: list[str] = []

    def text(path: str) -> str:
        return io.open(path, encoding="utf-8", newline="").read().replace(
            "\r\n", "\n")

    # ---- a historic month is never written as a sale ---------------------
    #
    # Checked on the source rather than only on behaviour, because the fault
    # is not reversible: by the time a VAT return is wrong the rows are
    # indistinguishable from real ones.
    loader = text(HISTORY)
    for written in ("Sale(", "SaleItem(", "StockMovement(", "Dispensing("):
        if written in loader:
            said.append(
                "`history_load` constructs a %s. A month from the old system "
                "must never be imported as trade: invented rows reach the "
                "VAT return, the fiscal day, the debtors' ledger and every "
                "audit trail, and no later reader can tell them apart."
                % written.rstrip("("))

    # ---- expenses are read off the journal, not off the form -------------
    spent = text(EXPENSES)
    body = spent[spent.find("def against_sales"):spent.find("def _said")]
    if "JournalLine" not in body:
        said.append(
            "`against_sales` no longer reads the journal. A bookkeeper who "
            "posts salaries as an ordinary entry would be told this pharmacy "
            "spends nothing on salaries.")
    if "db.query(Expense" in body or "query(Expense)" in body:
        said.append(
            "`against_sales` counts the rows typed into its own form, so an "
            "expense posted any other way is invisible - and one posted both "
            "ways is counted twice.")
    if "JournalEntry.branch_id == int(branch_id)" not in body:
        said.append(
            "A branch's expenses are not narrowed to that branch, or are "
            "narrowed in a way that sweeps the group's own costs in. A bank "
            "charge belongs to nobody's shop.")

    # ---- the three reasons a request went unfilled stay apart ------------
    asked = text(REQUESTS)
    if '{"declined": 0, "cancelled": 0, "stale": 0}' not in asked:
        said.append(
            "The reasons a patient's request did not become a supply are no "
            "longer counted separately. Only one of the three - nobody "
            "answered - is anybody's to fix, and rolling a declined request "
            "in with it is an accusation the figure cannot support.")

    # ---- and the exports say what they could not measure -----------------
    # The words live wherever the cell is filled: two of these are built in
    # the router that flattens the dataset and two in the service that
    # measures it.
    export = text(EXPORT) + text(REQUESTS) + text(EXPENSES)
    for sentence, why in (
        ("Not set for this shop", "a shop with no target of its own"),
        ("No drawer counted", "a till nobody has cashed up"),
        ("Nothing to measure", "a turnaround with nothing behind it"),
        ("Nothing recorded", "a window with no expense posted in it"),
    ):
        if sentence not in export:
            said.append(
                "The export has no words for %s, so the cell goes out blank "
                "- and a blank cell reads as nought to every pair of eyes "
                "and to every SUM written under it." % why)
    return said


def report(said: list[str]) -> int:
    if not said:
        print("ok  every new tracker measures something or says it could not")
        return 0
    for one in said:
        print(" -", one)
    return 1


def plant() -> int:
    """Each fault put back, in a fresh process - `a-plant-needs-a-fresh-process`."""
    ok = True

    def planted(path: str, old: str, new: str, word: str, what: str) -> bool:
        body = io.open(path, encoding="utf-8", newline="").read()
        nl = "\r\n" if "\r\n" in body else "\n"
        old, new = old.replace("\n", nl), new.replace("\n", nl)
        if old not in body:
            print("%-46s COULD NOT PLANT" % what)
            return False
        io.open(path, "w", encoding="utf-8", newline="").write(
            body.replace(old, new, 1))
        try:
            run = subprocess.run([sys.executable, "-E", os.path.abspath(__file__)],
                                 capture_output=True, text=True, cwd=str(ROOT))
            caught = word in (run.stdout + run.stderr)
        finally:
            io.open(path, "w", encoding="utf-8", newline="").write(body)
        print("%-46s %s" % (what, "seen" if caught else "MISSED"))
        return caught

    # The split that quietly loses the untraded shops' slice.
    ok = planted(
        TARGETS,
        "            figure = (group - spare * len(untraded)) * share",
        "            figure = group * share",
        "does not add up",
        "a share-out that overcommits the total") and ok

    # A margin divided four ways.
    ok = planted(
        TARGETS,
        '    divides = spec["kind"] in ("money", "number") and not spec.get("ceiling")',
        "    divides = True",
        "becomes 12.5% each",
        "a rate shared out between shops") and ok

    # A credited sale weighing on next month's target.
    ok = planted(
        TARGETS,
        '            .filter(Sale.status.notin_(("void", "credited")))',
        '            .filter(Sale.status != "void")',
        "A sale is void OR credited",
        "a credited sale weighing on a target") and ok

    # This month's promise, overwritten by next month's planning.
    ok = planted(
        TARGETS,
        "               .filter(BranchTarget.branch_id == branch_id,\n"
        "                       BranchTarget.period_code == period,\n"
        "                       BranchTarget.key == key).first())\n"
        "        if row is None:\n"
        "            row = BranchTarget(branch_id=branch_id, period_code=period, key=key)",
        "               .filter(BranchTarget.branch_id == branch_id,\n"
        "                       BranchTarget.key == key).first())\n"
        "        if row is None:\n"
        "            row = BranchTarget(branch_id=branch_id, period_code=period, key=key)",
        "quietly becomes a month closed",
        "a month's target overwritten by the next") and ok

    # A blank cell, read as a nought.
    ok = planted(
        HISTORY,
        '    if not text or text in ("-", "--", "n/a", "N/A", "NA"):\n        return None',
        '    if not text or text in ("-", "--", "n/a", "N/A", "NA"):\n        return 0.0',
        "reads as 0.0 rather than as nothing",
        "a blank cell read as a nought") and ok

    # The same file loaded twice, doubling September.
    ok = planted(
        HISTORY,
        "        held = (db.query(HistoricMonth)\n"
        "                .filter(HistoricMonth.period_code == row[\"period_code\"],\n"
        "                        HistoricMonth.branch_id == branch_id).first())",
        "        held = None",
        "doubles the months",
        "a month loaded twice") and ok

    # And the expense tracker reading its own form instead of the books.
    ok = planted(
        EXPENSES,
        "    from ..models import JournalEntry\n"
        "    query = (db.query(JournalLine.account_code,",
        "    from ..models import JournalEntry\n"
        "    _ = db.query(Expense)\n"
        "    query = (db.query(JournalLine.account_code,",
        "counts the rows typed into its own form",
        "expenses read off the form") and ok

    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report(faults()))
