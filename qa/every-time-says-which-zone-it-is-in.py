"""Every timestamp this API sends says which zone it is in.

ASKED FOR, AND THE ANSWER WAS NO:

    "is the system's time correct, when a shortfall happens, does the till get
    it with the correct time, is our time system in the system correct, i want
    to make sure that things can be traceable in the future"

THE FAULT. This software stores UTC - 315 calls to `datetime.utcnow()` against
a handful of `datetime.now()`, and those few are filenames and printed strings.
What it SENT was bare. `jsonable_encoder` turns a naive datetime into
"2026-11-20T06:15:33" with nothing to say which zone that is, and `new Date()`
in a browser reads a string with no zone as LOCAL time.

Harare is UTC+2, so every timestamp this API has ever drawn on a screen was TWO
HOURS EARLY. A sale at 08:15 showed as 06:15. `pos_router` hands the till
`"created_at": sale.created_at` bare, so the answer to the question as asked is
that the till got the wrong time for every bag it has ever taken.

AND IT HAD BEEN FOUND TWICE ALREADY. `script_documents` and `nexus_documents`
each grew a private `_utc` helper, and the first one's docstring sets out the
whole fault in detail - "In Harare, which is UTC+2, a document filed at 19:23
was drawn as 17:23." Two modules out of forty is not a fix. It is two places
that happen to be right, while the other thirty-eight go on being wrong, and
each new module starts wrong again.

So the rule lives in the one place every response passes through:
`encoders.ENCODERS_BY_TYPE[datetime]`, set in `main`.

WHAT IS GUARDED

  1. a naive datetime goes out carrying UTC
  2. one that already knows its zone is not re-stamped
  3. a `date` is untouched - a date of birth is not an instant
  4. the hook is installed in `main`, not in a module that may not be imported
  5. nothing stores a LOCAL `datetime.now()` where it will be sent as UTC

Point 5 is the one that makes point 1 safe: stamping a local time UTC is a
two-hour error in the other direction, and it is silent.

Run: python -E qa/every-time-says-which-zone-it-is-in.py [--plant]
"""
import os
import pathlib
import re
import subprocess
import sys
import tempfile
from datetime import date, datetime, timedelta, timezone

ROOT = pathlib.Path(__file__).resolve().parents[1]
RULE = ROOT / "backend/app/main.py"
SCRATCH = pathlib.Path(
    os.environ.get("RX_GUARD_DB")
    or pathlib.Path(tempfile.gettempdir()) / "rx-zone.db")
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
sys.path.insert(0, str(ROOT / "backend"))

#: Importing `main` is what installs the hook, which is the point of check 4.
from app import main                                        # noqa: E402,F401
from fastapi.encoders import jsonable_encoder               # noqa: E402

wrong: list[str] = []

#: Files whose `datetime.now()` is a filename or a printed line rather than a
#: stored instant, named one at a time so a new one has to be looked at.
LOCAL_IS_FINE = {
    "backend/app/realseed.py",
    "backend/app/importers/carexpress_invoices.py",
    "backend/app/importers/carexpress_patients.py",
}


def check():
    # ---- 1. a naive datetime carries UTC ----------------------------
    said = jsonable_encoder(datetime(2026, 11, 20, 6, 15, 33))
    if "+00:00" not in said and not said.endswith("Z"):
        wrong.append(
            f"a stored timestamp goes out as {said!r}, with nothing to say "
            f"which zone it is. A browser reads that as LOCAL time, so in "
            f"Harare every time on every screen is two hours early - the "
            f"till's bags, the cash-up it is argued from, and the audit rows "
            f"that are only worth having if their clock agrees with the one "
            f"on the wall.")

    # ---- 2. one that knows its zone is left alone -------------------
    aware = datetime(2026, 11, 20, 6, 15, 33,
                     tzinfo=timezone(timedelta(hours=2)))
    said = jsonable_encoder(aware)
    if "+02:00" not in said:
        wrong.append(
            f"an aware timestamp came out as {said!r}. A value carrying its "
            f"own zone knows better than this rule does; re-stamping it is "
            f"how a correct time becomes a wrong one.")

    # ---- 3. and a date is not an instant ----------------------------
    said = jsonable_encoder(date(1985, 4, 2))
    if said != "1985-04-02":
        wrong.append(
            f"a date came out as {said!r}. A date of birth has no zone and no "
            f"time: giving it one moves it across midnight for somebody.")

    # ---- 4. installed where every response passes -------------------
    source = RULE.read_text(encoding="utf-8", errors="replace")
    if "ENCODERS_BY_TYPE[datetime]" not in source:
        wrong.append(
            "`main` no longer installs the datetime encoder. It was fixed "
            "module by module twice before - `script_documents` and "
            "`nexus_documents` each have their own `_utc` - and each new "
            "module started wrong again. One rule, in the one place every "
            "response passes through.")

    # ---- 5. AND NOTHING STORES A LOCAL TIME ------------------------
    #
    # The other direction, and silent: a `datetime.now()` that reaches a
    # response is now labelled UTC while holding Harare time, which is two
    # hours in the opposite way.
    for path in sorted((ROOT / "backend/app").rglob("*.py")):
        rel = path.relative_to(ROOT).as_posix()
        if rel in LOCAL_IS_FINE:
            continue
        lines = path.read_text(encoding="utf-8",
                               errors="replace").splitlines()
        for n, line in enumerate(lines, 1):
            if "datetime.now()" not in line or line.lstrip().startswith("#"):
                continue
            # A filename or a printed line is not a stored instant.
            if re.search(r"strftime|:%|f\"|f'|\.year|\.date\(\)", line):
                continue
            # AND AN EXCEPTION IS MARKED WHERE IT LIVES, not in a list at the
            # top of a guard nobody opens. `# local time on purpose:` followed
            # by the reason, within the three lines above it - a service date
            # is a local business day, a footer prints on a page somebody
            # reads in Harare. The marker without a reason does not count.
            near = chr(10).join(lines[max(0, n - 7):n])
            if re.search(r"#\s*local time on purpose:\s*\S", near):
                continue
            wrong.append(
                f"{rel}:{n} stores a LOCAL `datetime.now()`:\n"
                f"      {line.strip()[:100]}\n"
                f"    Everything else in this product stores UTC, and the API "
                f"now says so - a local time sent as UTC is two hours wrong "
                f"the other way. Use `datetime.utcnow()`, or add the file to "
                f"LOCAL_IS_FINE if it is a filename or a printed line.")


def plant() -> int:
    """Send bare timestamps again, as every route did until today."""
    was = RULE.read_text(encoding="utf-8", newline="")
    good = "encoders.ENCODERS_BY_TYPE[datetime] = _as_utc"
    if was.count(good) != 1:
        print("PLANT CANNOT BE SET - the line it edits has moved:")
        print("  " + good)
        return 1
    try:
        RULE.write_text(was.replace(good, "pass  # planted"),
                        encoding="utf-8", newline="")
        done = subprocess.run(
            [sys.executable, "-E", "-B", str(pathlib.Path(__file__).resolve())],
            cwd=str(ROOT), capture_output=True, text=True,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1",
                 "RX_GUARD_DB": str(SCRATCH.with_name("rx-zone-plant.db"))})
        if "FAIL" not in (done.stdout or ""):
            print("PLANT NOT CAUGHT - timestamps went out bare and this guard "
                  "passed:")
            print((done.stdout or done.stderr or "")[-700:])
            return 1
        print("plant caught:")
        for line in (done.stdout or "").splitlines():
            if line.startswith("  ") and line.strip():
                print(line[:170])
                break
        return 0
    finally:
        RULE.write_text(was, encoding="utf-8", newline="")


if __name__ == "__main__":
    if "--plant" in sys.argv:
        sys.exit(plant())
    check()
    if wrong:
        print(f"\nFAIL  {len(wrong)} thing(s) wrong with what the clock says\n")
        for w in wrong:
            print("  " + w)
        print()
        sys.exit(1)
    print("ok   every timestamp says which zone it is in, and nothing stores "
          "a local one")
