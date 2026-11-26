"""The figures and the list below them must describe the same period.

    python -E qa/an-expense-list-shows-the-window-it-names.py
    python -E qa/an-expense-list-shows-the-window-it-names.py --plant 3
    python -E qa/an-expense-list-shows-the-window-it-names.py --all-plants

WHAT WENT WRONG, AND WHY IT NEEDED A GUARD RATHER THAN A FIX

The Expenses page has a window control - today, 7 days, a quarter, all of it.
It drove the four figures at the top and the "Where it went" table. It did
not drive the list of recorded expenses underneath, which asked for the two
hundred newest rows whatever the window said.

So the heading read "Last 7 days", the figures were for seven days, and the
table under them showed a row from March. Every number on the screen was
correct and the screen as a whole was a lie, which is the only kind of fault
that survives being looked at.

That is worth a guard because it cannot be seen. A list that shows too much
looks exactly like a list that shows the right amount; there is no error, no
empty state, nothing slow. The only way to know is to ask what the list was
asked for and compare it with what the figures were asked for.

WHAT IT CHECKS

The server side is CALLED, against a real database with rows laid out so a
wrong filter gives a different number rather than the same number - distinct
amounts per day, two accounts, three ways of paying, one void.

  the window        a range narrows the set, and `days=0` means everything
                    while `days=1` means today. Neither was expressible
                    before: the server clamped days between 1 and 365.
  the search        reaches the reference, the note, the receipt number and
                    the journal reference - not the description alone, which
                    sends somebody holding a receipt to the ledger.
  the total         is of everything that MATCHED, not of the page returned.
                    This is the one worth reading twice: a sum of the rows
                    that happen to be on screen answers nothing at all and
                    looks exactly like an answer.
  the void          is out unless it is asked for, because a reversed expense
                    is a correction rather than a spend and counting it
                    doubles what the pharmacy appears to have spent.

The page side is read as source, because a .tsx cannot be called from here.
It is held to the one thing that broke: the list's query must take its start
date FROM THE WINDOW, and the fetch must depend on that query.
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

PAGE = ROOT / "frontend" / "src" / "pages" / "Expenses.tsx"


def _seed(db, pharmacy_id: int):
    """Rows laid out so a wrong filter gives a different number.

    Distinct amounts so any sum identifies exactly which rows were counted,
    and no two subsets can add to the same figure by accident.
    """
    from app.models import Account, Expense, Pharmacy

    # The shop the FKs point at. Without it the accounts refuse on a foreign
    # key and the guard reports a database error instead of a verdict.
    db.add(Pharmacy(id=pharmacy_id, name="Guard Pharmacy"))
    db.flush()

    today = date.today()

    # A JOURNAL ENTRY, because the figures at the top of the page are read off
    # the journal rather than off this table - deliberately, so that an
    # expense a bookkeeper posted directly still counts. `days=0` therefore
    # takes its floor from the oldest journal line, and a fixture with no
    # journal would make "all of it" mean today and look like a fault in the
    # window rather than an empty fixture.
    from app.models import JournalEntry
    db.add(JournalEntry(reference="JEGUARD01",
                        entry_date=today - timedelta(days=95),
                        description="Opening", pharmacy_id=pharmacy_id))
    db.flush()
    for code, name in (("6200", "Rent"), ("6300", "Electricity and water")):
        db.add(Account(code=code, name=name, type="expense",
                       pharmacy_id=pharmacy_id))
    rows = [
        # ref        back  account  paid          amount  note
        ("EXT0001",  0,  "6200", "cash",         100.0, "Rent for today"),
        ("EXT0002",  0,  "6300", "bank",          11.0, "ZESA token"),
        ("EXT0003",  3,  "6300", "mobile_money",  22.0, "Courier run"),
        ("EXT0004", 20,  "6200", "bank",         400.0, "Rent last month"),
        ("EXT0005", 95,  "6300", "cash",        8000.0, "Generator repair"),
        # Reversed, and out of every total unless asked for by name.
        ("EXT0006",  0,  "6200", "cash",      500000.0, "Keyed twice"),
    ]
    for ref, back, code, how, amount, note in rows:
        db.add(Expense(
            reference=ref, spent_on=today - timedelta(days=back),
            account_code=code, description=note, amount=amount,
            paid_how=how, reference_number=f"RCT{ref[-2:]}",
            journal_reference=f"JET{ref[-2:]}",
            status="void" if ref == "EXT0006" else "posted",
            notes="", pharmacy_id=pharmacy_id))
    db.commit()


def faults() -> list[str]:
    from app import tenancy
    from app.database import SessionLocal, engine
    from app.models import Base
    from app.services import expenses
    from app.tenancy import set_current_pharmacy

    Base.metadata.create_all(bind=engine)
    set_current_pharmacy(1)
    db = SessionLocal()
    tenancy.stamp(db)
    _seed(db, 1)

    bad: list[str] = []
    today = date.today()

    def check(label: str, want_matched: int, want_total: float, **kw) -> None:
        got = expenses.listing(db, **kw)
        if got["matched"] != want_matched:
            bad.append(f"{label}: {want_matched} expense(s) should match and "
                       f"{got['matched']} did")
        if abs(got["total"] - want_total) > 0.005:
            bad.append(f"{label}: the total should be {want_total:,.2f} and "
                       f"was {got['total']:,.2f}")

    # The void is out unless asked for. 100 + 11 + 22 + 400 + 8000.
    check("everything", 5, 8533.0)
    check("today", 2, 111.0, since=today, until=today)
    check("the last 7 days", 3, 133.0, since=today - timedelta(days=6))
    check("the last 30 days", 4, 533.0, since=today - timedelta(days=29))
    check("Rent only", 2, 500.0, account_code="6200")
    check("paid in cash", 2, 8100.0, paid_how="cash")
    check("paid from the bank", 2, 411.0, paid_how="bank")

    # THE SEARCH REACHES MORE THAN THE DESCRIPTION. Somebody holding a
    # receipt or a journal reference should not have to go to the ledger.
    check("a search on the note", 2, 500.0, q="rent")
    check("a search on the reference", 1, 22.0, q="EXT0003")
    check("a search on the receipt number", 1, 11.0, q="RCT02")
    check("a search on the journal reference", 1, 8000.0, q="JET05")
    check("a search is not case sensitive", 1, 11.0, q="zesa")

    # THE VOID.
    check("reversed ones asked for by name", 1, 500000.0, status="void")
    check("reversed ones included", 6, 508533.0, status="all")

    # THE TOTAL IS OF WHAT MATCHED, NOT OF THE PAGE. This is the check that
    # carries the most: a sum of the rows on screen looks like an answer.
    page = expenses.listing(db, limit=2)
    if len(page["expenses"]) != 2:
        bad.append(f"a limit of 2 should return 2 row(s) and returned "
                   f"{len(page['expenses'])}")
    if page["matched"] != 5 or abs(page["total"] - 8533.0) > 0.005:
        bad.append(f"a page of 2 still reports {page['matched']} matched and "
                   f"{page['total']:,.2f} in all; it said {page['matched']} "
                   f"and {page['total']:,.2f}. A total of the page answers "
                   f"nothing and looks like an answer.")

    # Paging reaches the rest rather than repeating the first page.
    first = {r["reference"] for r in expenses.listing(
        db, limit=2)["expenses"]}
    second = {r["reference"] for r in expenses.listing(
        db, limit=2, offset=2)["expenses"]}
    if first & second:
        bad.append(f"page one and page two share {sorted(first & second)}; "
                   f"an offset that does nothing hides rows for ever")

    # A WINDOW OF NOTHING MEANS EVERYTHING, and one day means today. Neither
    # was expressible: days was clamped between 1 and 365.
    allw = expenses.against_sales(db, days=0)
    day = expenses.against_sales(db, days=1)
    if day["from"] != today.isoformat() or day["to"] != today.isoformat():
        bad.append(f"days=1 should be today alone and was {day['from']} to "
                   f"{day['to']}")
    if allw["days"] <= 1 and day["days"] == allw["days"]:
        bad.append("days=0 should mean everything and gave the same window "
                   "as days=1")
    db.close()
    engine.dispose()

    # ------------------------------------------------- and the page itself
    if not PAGE.exists():
        bad.append(f"{PAGE} is not there")
        return bad
    src = PAGE.read_text(encoding="utf-8")

    #: THE WHOLE FAULT, in one line: the list's start date comes from the
    #: window. Without this the two halves of the screen describe different
    #: periods and neither says so.
    if not re.search(r"filters\.from\s*\|\|\s*windowStart\(days\)", src):
        bad.append('the list does not take its start date from the window: '
                   'expected `filters.from || windowStart(days)`. The figures '
                   'above it are drawn for the window, so a list that ignores '
                   'the window shows a different period and says nothing.')
    if not re.search(r'p\.set\("since"', src):
        bad.append('the list never sends `since`, so the window cannot reach '
                   'the server')
    if not re.search(r"loadList\s*=\s*useCallback\([\s\S]{0,600}?\[query\]",
                     src):
        bad.append("the list fetch does not depend on the query it built, so "
                   "changing the window or a filter would not refetch")
    for value, what in (('"1"', "Today"), ('"0"', "All of it")):
        if f'value: {value}' not in src:
            bad.append(f"the window control has no {what} option, and both "
                       f"were asked for by name")
    return bad


PLANTS = {
    1: ("the list ignores the window",
        "frontend/src/pages/Expenses.tsx",
        "const from = filters.from || windowStart(days);",
        "const from = filters.from;"),
    2: ("drop Today and All from the window",
        "frontend/src/pages/Expenses.tsx",
        '{ value: "1", label: "Today" },',
        '{ value: "7.0001", label: "Nearly a week" },'),
    3: ("total the page instead of what matched",
        "backend/app/services/expenses.py",
        """    totals = query.with_entities(func.count(Expense.id),
                                 func.coalesce(func.sum(Expense.amount),
                                               0.0)).one()
    rows = (query.order_by(Expense.spent_on.desc(), Expense.id.desc())
            .offset(max(0, int(offset or 0)))
            .limit(max(1, min(500, limit))).all())""",
        """    rows = (query.order_by(Expense.spent_on.desc(), Expense.id.desc())
            .offset(max(0, int(offset or 0)))
            .limit(max(1, min(500, limit))).all())
    totals = (len(rows), sum(float(r.amount or 0.0) for r in rows))"""),
    4: ("search the description only",
        "backend/app/services/expenses.py",
        """        query = query.filter(or_(
            Expense.reference.ilike(like),
            Expense.description.ilike(like),""",
        """        query = query.filter(or_(
            Expense.description.ilike(like),"""),
    5: ("count the reversed ones in by default",
        "backend/app/services/expenses.py",
        '    elif not status:\n        query = query.filter(Expense.status != "void")',
        '    elif not status:\n        pass'),
    6: ("ignore the date range",
        "backend/app/services/expenses.py",
        """    if since is not None:
        query = query.filter(Expense.spent_on >= since)""",
        """    if False:
        query = query.filter(Expense.spent_on >= since)"""),
    7: ("let a window of nothing mean thirty days again",
        "backend/app/services/expenses.py",
        "    if not days:\n",
        "    if False:\n"),
    8: ("make the offset do nothing",
        "backend/app/services/expenses.py",
        ".offset(max(0, int(offset or 0)))",
        ".offset(0)"),
}


def plant(n: int) -> int:
    what, rel, old, new = PLANTS[n]
    path = ROOT / rel
    before = path.read_text(encoding="utf-8")
    if before.count(old) != 1:
        print(f"plant {n} ({what}): its anchor is not in {rel} exactly once "
              f"({before.count(old)}). The guard cannot be trusted until the "
              f"anchor is fixed.")
        return 1
    path.write_text(before.replace(old, new, 1), encoding="utf-8")
    try:
        # A FRESH PROCESS. This one has already imported the module, so
        # rewriting the file here would test nothing and pass every time.
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        env.pop("EXPENSE_GUARD_DB", None)
        done = subprocess.run([sys.executable, "-E", str(Path(__file__))],
                              capture_output=True, text=True, env=env)
        noticed = done.returncode != 0
    finally:
        path.write_text(before, encoding="utf-8")
    print(f"plant {n} ({what}): "
          + ("caught" if noticed else "NOT CAUGHT - the guard is blind to it"))
    return 0 if noticed else 1


def report() -> int:
    bad = faults()
    for line in bad:
        print(f"  {line}")
    if bad:
        print(f"\n{len(bad)} fault(s)")
        return 1
    print("ok   the expense list shows the window it names, every filter "
          "narrows it, and the total is of what matched rather than of the "
          "page")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--plant", type=int)
    ap.add_argument("--all-plants", action="store_true")
    args = ap.parse_args()

    # `ignore_cleanup_errors`: on Windows the sqlite file is still open when
    # the directory goes, and a guard that reports a PermissionError from
    # tempfile instead of its own verdict is a guard nobody reads.
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        # ITS OWN DATABASE, set before the app is imported. A bare
        # SessionLocal against the real one writes unstamped rows and the
        # next boot fails - see `a-guard-gets-its-own-database`.
        os.environ["DATABASE_URL"] = f"sqlite:///{Path(tmp) / 'guard.db'}"
        if args.all_plants:
            raise SystemExit(sum(plant(n) for n in sorted(PLANTS)))
        if args.plant:
            raise SystemExit(plant(args.plant))
        raise SystemExit(report())
