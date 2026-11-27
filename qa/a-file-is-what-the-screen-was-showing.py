"""The journal's file is what the journal's screen was showing.

THE BUG THIS EXISTS FOR.

`/api/export/journal` was `db.query(JournalEntry).limit(5000)`. No filters, so
a journal narrowed to October exported every period. No ordering, so on a
ledger with more than five thousand entries the file was an arbitrary five
thousand in insertion order rather than the most recent ones.

Both faults are invisible in the result. A spreadsheet of rows looks like a
spreadsheet of rows: there is no gap, no error, no empty cell. The only way to
notice is to add up a column and find it disagrees with the figure on the
screen the button was pressed from - and by then it is in somebody's
reconciliation.

So the screen and the file go through ONE narrowing function,
`ledger.narrow_journal`, and this guard asserts they agree by calling both.

WHAT IS CHECKED, against the database that is actually there:

1. THE HEADLINE. For four different narrowings - nothing, a source, a period,
   a date window - the file holds exactly as many rows as the screen says
   there are. Asserted through both real routes rather than by reading the
   source, because a guard on a reimplementation is a guard on nothing.
2. The file is in date order, newest first.
3. The narrowing partitions: one source at a time sums to the whole, so the
   clause neither drops rows nor counts them twice.
4. One account, windowed: the running balance column ends on the WINDOW's
   closing balance, in the file and on the screen alike. This is the subtler
   one - the column is worked backwards from the closing figure, so a closing
   figure taken as at today while the window ends in October shifts every
   balance in the column by everything posted since.
"""
from __future__ import annotations

import csv
import io
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))


def _client():
    """A TestClient and a real Bearer header.

    A REAL TOKEN, NOT AN OVERRIDDEN DEPENDENCY. Overriding
    `auth.get_current_user` runs the handlers with no tenant at all, so every
    query answers nought and every comparison below holds trivially.
    """
    from fastapi.testclient import TestClient

    from app import auth, tenancy
    from app.database import SessionLocal
    from app.main import app
    from app.models import User

    db = SessionLocal()
    with tenancy.unscoped():
        me = db.query(User).order_by(User.id).first()
    if me is None:
        return None, None, None
    tenancy.set_current_pharmacy(me.pharmacy_id)
    token = auth.create_token(me, db)
    return (TestClient(app), {"Authorization": f"Bearer {token}"}, db)


def _rows(text: str, marker: str = "reference") -> list[list[str]]:
    """The data rows of an exported CSV.

    The sheet carries a provenance preamble above its column heads - what the
    file is, which branch, which period - so the header row is FOUND rather
    than assumed to be the first line.
    """
    read = list(csv.reader(io.StringIO(text)))
    where = next((i for i, row in enumerate(read)
                  if marker in [c.strip().lower() for c in row]), None)
    if where is None:
        return []
    width = len(read[where])
    return [r for r in read[where + 1:] if len(r) == width and r[0].strip()]


def faults() -> list[str]:
    client, head, db = _client()
    if client is None:
        return ["No users in this database, so no token could be minted and "
                "this guard proved nothing."]

    bad: list[str] = []
    try:
        def screen(query: str = "") -> dict:
            got = client.get(f"/api/ledger/entries/paged?page=1&per_page=1"
                             f"{query}", headers=head)
            if got.status_code != 200:
                raise AssertionError(f"the journal screen answered "
                                     f"{got.status_code}: {got.text[:200]}")
            return got.json()

        def file_rows(query: str = "") -> list[list[str]]:
            got = client.get(f"/api/export/journal?format=csv{query}",
                             headers=head)
            if got.status_code != 200:
                raise AssertionError(f"the journal export answered "
                                     f"{got.status_code}: {got.text[:200]}")
            return _rows(got.text)

        whole = screen()["total"]
        if not whole:
            return ["This ledger has no journal entries, so the guard proved "
                    "nothing. Point it at a database with books in it."]

        facets = client.get("/api/ledger/entries/facets", headers=head).json()
        sources = [f["value"] for f in facets["sources"]]
        periods = [f["value"] for f in facets["periods"]]

        # ---- 1. THE HEADLINE: four narrowings, screen against file ----
        #
        # The export endpoint spells the two days `since`/`until` and the
        # ledger spells them `date_from`/`date_to`, which is why each case
        # carries both spellings of the same question.
        cases = [("the whole journal", "", "")]
        if sources:
            cases.append((f"source {sources[0]}",
                          f"&source={sources[0]}", f"&source={sources[0]}"))
        if periods:
            cases.append((f"period {periods[0]}",
                          f"&period_code={periods[0]}",
                          f"&period_code={periods[0]}"))
        days = sorted({i["entry_date"] for i in
                       screen("&per_page=2000").get("items", [])}) or []
        if len(days) > 2:
            cut = days[len(days) // 2]
            cases.append((f"from {cut}", f"&date_from={cut}", f"&since={cut}"))

        for what, on_screen, in_file in cases:
            says = screen(on_screen)["total"]
            got = len(file_rows(in_file))
            if got != says:
                bad.append(
                    f"Narrowed to {what}, the screen says {says} entries and "
                    f"the file holds {got} rows. A file that answers a "
                    f"different question from the screen it was taken from is "
                    f"worse than no file - the rows look like rows, and the "
                    f"only way to notice is to add up a column.")

        # ---- 2. the file is in an order, and it is the screen's ----
        rows = file_rows()
        if rows:
            read = list(csv.reader(io.StringIO(
                client.get("/api/export/journal?format=csv",
                           headers=head).text)))
            where = next(i for i, r in enumerate(read)
                         if "reference" in [c.strip().lower() for c in r])
            cols = [c.strip().lower() for c in read[where]]
            if "date" not in cols:
                bad.append("The journal file has no date column, so this "
                           "check could not run. Has the export changed?")
            else:
                at = cols.index("date")
                dates = [r[at] for r in rows]
                if dates != sorted(dates, reverse=True):
                    bad.append(
                        "The journal file is not in date order, newest first. "
                        "Unordered, the five thousand rows a file is capped at "
                        "are an arbitrary five thousand rather than the most "
                        "recent - so on a real set of books the file silently "
                        "omits whichever entries the database happened to "
                        "hand over last.")

        # ---- 3. the narrowing partitions the set ----
        if len(sources) > 1:
            parts = {s: screen(f"&source={s}")["total"] for s in sources}
            if sum(parts.values()) != whole:
                bad.append(
                    f"One source at a time sums to {sum(parts.values())} "
                    f"against {whole} for the whole journal, so the source "
                    f"filter drops entries or counts them twice: {parts}.")

        # ---- 4. a windowed account ends on the window's own balance ----
        chart = client.get("/api/ledger/trial-balance", headers=head).json()
        moved = [l for l in chart.get("lines", []) if l.get("code")]
        if not moved:
            bad.append("No account has moved, so the balance-column check "
                       "proved nothing.")
        else:
            code = moved[0]["code"]
            full = client.get(f"/api/ledger/accounts/{code}",
                              headers=head).json()
            when = sorted({l["entry_date"] for l in full["lines"]})
            if len(when) > 2:
                cut = when[len(when) // 2]
                win = client.get(
                    f"/api/ledger/accounts/{code}?date_to={cut}",
                    headers=head).json()
                if win["lines"]:
                    # WORKED OUT A SECOND, INDEPENDENT WAY.
                    #
                    # Comparing the windowed column's last row against the
                    # windowed closing figure proves nothing: the column is
                    # BUILT from that figure, so it ends on it whatever the
                    # figure is. The first version of this check did exactly
                    # that and walked straight past the plant.
                    #
                    # So the window's closing balance is compared against the
                    # running balance that the WHOLE account's own column
                    # carries at the same row. Two different routes to one
                    # number: if the window takes its closing figure as at
                    # today rather than as at `date_to`, they part company by
                    # everything posted since.
                    upto = [l for l in full["lines"]
                            if l["entry_date"] <= cut]
                    if upto:
                        truth = upto[-1]["balance"]
                        if abs(win["balance"] - truth) > 0.015:
                            bad.append(
                                f"Account {code} windowed to {cut} closes at "
                                f"{win['balance']}, but the account's own "
                                f"running balance at that same movement is "
                                f"{truth}. The window's closing figure is "
                                f"being taken as at TODAY, so every balance "
                                f"in the column is shifted by everything "
                                f"posted after the window - and the figures "
                                f"still read as figures.")
                    ends = win["lines"][-1]["balance"]
                    if abs(ends - win["balance"]) > 0.015:
                        bad.append(
                            f"Account {code} windowed to {cut}: the running "
                            f"balance column ends on {ends} and the window's "
                            f"own closing figure is {win['balance']}. A "
                            f"balance column that does not end where its "
                            f"account ends is worse than no column.")
                    got = client.get(
                        f"/api/export/account-ledger?format=csv&code={code}"
                        f"&until={cut}", headers=head)
                    if got.status_code != 200:
                        bad.append(f"The account's own file answered "
                                   f"{got.status_code}.")
                    else:
                        in_file = _rows(got.text)
                        if len(in_file) != win["line_count"]:
                            bad.append(
                                f"Account {code} windowed to {cut}: the screen "
                                f"shows {win['line_count']} movements and the "
                                f"file holds {len(in_file)} rows.")
    except AssertionError as exc:
        bad.append(str(exc))
    finally:
        if db is not None:
            db.close()
    return bad


def report() -> int:
    bad = faults()
    for line in bad:
        print(f"  {line}")
    if bad:
        print(f"\n{len(bad)} fault(s): the file and the screen disagree.")
        return 1
    print("ok   the journal's file carries the screen's narrowing and its "
          "order,\n     the source filter partitions the journal, and a "
          "windowed account's balance\n     column ends where that window ends "
          "- on the screen and in the file")
    return 0


# ---------------------------------------------------------------- the plants
PLANTS = ("the journal export stops honouring the filters",
          "the journal export loses its ordering",
          "a windowed account keeps today's closing balance")

EXPORT = ROOT / "backend" / "app" / "routers" / "dispensing_extras_router.py"
LEDGER = ROOT / "backend" / "app" / "services" / "ledger.py"


def _planted() -> int:
    import os
    import subprocess

    missed = []
    for which in PLANTS:
        target = LEDGER if which.startswith("a windowed") else EXPORT
        original = target.read_text(encoding="utf-8")
        if which == "the journal export stops honouring the filters":
            broken = original.replace(
                """        journal_q = _ledger.narrow_journal(
            db.query(JournalEntry), period_code=period_code, source=source,
            status=status, date_from=since, date_to=until, q=q)""",
                "        journal_q = db.query(JournalEntry)", 1)
        elif which == "the journal export loses its ordering":
            broken = original.replace(
                """                for e in journal_q.order_by(JournalEntry.entry_date.desc(),
                                            JournalEntry.id.desc())
                                  .limit(5000).all()]""",
                "                for e in journal_q.limit(5000).all()]", 1)
        else:
            broken = original.replace(
                """    closing = balance(db, code, period_code=period_code,
                      upto=as_day(date_to))""",
                "    closing = balance(db, code, period_code=period_code)", 1)
        if broken == original:
            print(f"  MISS  {which}: the plant changed nothing, so its anchor "
                  f"no longer matches the source.")
            missed.append(which)
            continue
        try:
            target.write_text(broken, encoding="utf-8")
            # A FRESH PROCESS, AND NO BYTECODE. This process has already
            # imported the modules being planted, and a cached .pyc of the
            # broken source would outlive the restore and fail the next
            # honest run.
            run = subprocess.run(
                [sys.executable, "-E", str(pathlib.Path(__file__).resolve())],
                capture_output=True, text=True,
                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
            caught = run.returncode != 0
            print(f"  {'caught' if caught else 'MISSED'}  {which}")
            if not caught:
                missed.append(which)
                print("        " + (run.stdout or run.stderr).strip()[:300])
        finally:
            target.write_text(original, encoding="utf-8")
    return 1 if missed else 0


if __name__ == "__main__":
    if "--plant" in sys.argv:
        raise SystemExit(_planted())
    raise SystemExit(report())
