# -*- coding: utf-8 -*-
"""Every word on the dispensary rail means one thing, and the rail loads when
there is nothing to do.

WHAT WAS WRONG

Eight words were printed down the right of the dispensary - Waiting,
Time-Critical, Overdue, Queue, Asked, Chronic, Due, Drafts - and not one of
them said what it meant. Two dispensers could read the same number differently
and both be certain, and the readings that cost the most are the plausible
ones: Time-Critical read as "the controlled drugs", Chronic read as a fact
about the medicine, Due read as excluding the overdue.

Three of the eight were the same two lists under different names. The Queue tab
and the Waiting tile ran the same filter, printed the same number and opened
the same panel. The Overdue tile and the Due tab pointed at the same panel,
unfiltered, so a tile labelled with a count of late repeats opened a list that
was not narrowed to them. And the Time-Critical tile's own highlight was
written `panel === "queue" ? "" : ""` - a ternary with one answer either way -
so it could never light up, and pressing it did nothing a dispenser could see.

Underneath all of it, `worklist.pending()` returned `[], total, []` on an empty
queue, and `total` is not a name in that function. An empty queue raised
NameError, so the whole rail - every tile, every panel - came back 500. That is
the state a new installation opens in, and the state a quiet afternoon reaches.

WHAT THIS HOLDS

  AN EMPTY QUEUE STILL LOADS THE RAIL, and reports zero rather than raising.
  A CAP IS NEVER REPORTED AS A TOTAL, on the queue or on the repeat book.
  TIME-CRITICAL IS CLINICAL, NOT LEGAL: a controlled drug ranks below a
  child's antibiotic, which is the whole reason the band is not the schedule.
  OVERDUE IS A SLICE OF DUE, so the tile's count and the panel's rows agree.
  CHRONIC IS A FACT ABOUT THE PATIENT, read off their own record.
  DRAFTS ARE WHAT WAITING EXCLUDES, so neither can count the other's rows.
  EVERY WORD DRAWN ON THE RAIL HAS A DEFINITION ON THE CONTROL THAT DRAWS IT.
  THE RAIL OFFERS FOUR TABS, AND NO TAB DUPLICATES A TILE.
  THE HEAD IS A WORKING SEARCH, NOT A LABEL.

WHAT IT RUNS AGAINST

Its own empty database, built here and thrown away, for everything the backend
decides; and the rail's own source for what the rail draws, because a
definition that exists in a docstring and not on the control is a definition
nobody reads.
"""
from __future__ import annotations

import os
import re
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
RAIL = ROOT / "frontend" / "src" / "components" / "DispensaryWorklist.tsx"
os.chdir(ROOT / "backend")

# A SCRATCH DATABASE, NAMED BEFORE THE APP IS IMPORTED. `app.config` reads it
# once at import and `app.database` builds its engine from it.
_SCRATCH = Path(__file__).resolve().parent / "__pycache__" / "worklist-guard.db"
_SCRATCH.parent.mkdir(exist_ok=True)
_SCRATCH.unlink(missing_ok=True)
os.environ["DATABASE_URL"] = f"sqlite:///{_SCRATCH.as_posix()}"

from app import tenancy                                        # noqa: E402
from app.database import Base, engine, job_session             # noqa: E402
from app.models import (                                       # noqa: E402
    Patient, Pharmacy, Prescription, PrescriptionItem, Product)
from app.services import worklist                              # noqa: E402

passed = failed = 0


def check(said: str, ok: bool, detail: str = "") -> bool:
    global passed, failed
    if ok:
        passed += 1
        print(f"  ok   {said}")
    else:
        failed += 1
        print(f"  X    {said}")
        if detail:
            print(f"       {detail}")
    return ok


Base.metadata.create_all(bind=engine)
db = job_session()
with tenancy.unscoped():
    shop = Pharmacy(name="Guard Pharmacy")
    db.add(shop)
    db.commit()
tenancy.set_current_pharmacy(shop.id)

print(__doc__.strip().splitlines()[0])

# ---------------------------------------------------------------------------
print("\nAN EMPTY QUEUE STILL LOADS THE RAIL")

# Before a single script exists, which is the state a new installation opens
# in. This raised NameError and took the whole rail with it.
try:
    rows, total, everything = worklist.pending(db)
    check("an empty queue answers rather than raising",
          rows == [] and total == 0 and everything == [],
          f"got {rows!r}, {total!r}, {everything!r}")
except Exception as exc:                                   # noqa: BLE001
    check("an empty queue answers rather than raising", False,
          f"{type(exc).__name__}: {exc}")

check("and the count agrees with it", worklist.pending_count(db) == 0)
check("the bands of nothing are nothing", worklist.band_counts([]) == {})
due_rows, due_total = worklist.due_reminders(db)
check("an empty repeat book answers too",
      due_rows == [] and due_total == 0)
check("and no chronic patients is a list, not a failure",
      worklist.chronic_patients(db) == [])

# ---------------------------------------------------------------------------
print("\nTIME-CRITICAL IS CLINICAL, NOT LEGAL")

with tenancy.unscoped():
    antibiotic = Product(name="AMOXICILLIN 500MG CAPS", schedule=2,
                         unit_price=4.0, pharmacy_id=shop.id)
    controlled = Product(name="SOMETHING CONTROLLED 10MG", schedule=5,
                         unit_price=9.0, pharmacy_id=shop.id)
    plain = Product(name="PARACETAMOL 500MG", schedule=0,
                    unit_price=1.0, pharmacy_id=shop.id)
    db.add_all([antibiotic, controlled, plain])
    db.commit()

anti_band, anti_why = worklist._severity(antibiotic, None)
ctrl_band, ctrl_why = worklist._severity(controlled, None)
plain_band, _ = worklist._severity(plain, None)
check("an antibiotic is band 1", anti_band == 1, f"band {anti_band}: {anti_why}")
check("a schedule 5 controlled drug ranks BELOW it",
      ctrl_band > anti_band,
      f"antibiotic {anti_band} ({anti_why}) vs controlled {ctrl_band} ({ctrl_why})")
check("and the reason says which it is, not just the rank",
      "time-critical" in anti_why and "register" in ctrl_why,
      f"{anti_why!r} / {ctrl_why!r}")
check("routine medicine is the bottom band", plain_band == 5)
check("the band a tile counts is the label it counts by",
      worklist.BAND_LABELS[1] == "Time-critical")

# A chronic patient lifts a routine medicine, because the fact is about them.
chronic_patient = Patient(first_name="Chronic", last_name="Patient",
                          chronic_conditions="Type 2 diabetes",
                          pharmacy_id=shop.id)
well_patient = Patient(first_name="Well", last_name="Patient",
                       chronic_conditions="", pharmacy_id=shop.id)
with tenancy.unscoped():
    db.add_all([chronic_patient, well_patient])
    db.commit()
check("CHRONIC IS A FACT ABOUT THE PATIENT, not the medicine",
      worklist._severity(plain, chronic_patient)[0] == 2
      and worklist._severity(plain, well_patient)[0] == 5,
      "the same product, two patients, must band differently")
check("and the chronic panel reads the patient's own record",
      worklist._is_chronic(chronic_patient)
      and not worklist._is_chronic(well_patient))

# ---------------------------------------------------------------------------
print("\nDRAFTS ARE WHAT WAITING EXCLUDES")

today = date.today()


def script(patient, product, *, status="active", quantity=10,
           repeats_allowed=0, repeats_used=0, next_repeat=None):
    with tenancy.unscoped():
        rx = Prescription(patient_id=patient.id, status=status,
                          date_prescribed=today, pharmacy_id=shop.id)
        db.add(rx)
        db.commit()
        item = PrescriptionItem(prescription_id=rx.id, product_id=product.id,
                                quantity=quantity, not_dispensed=False,
                                repeats_allowed=repeats_allowed,
                                repeats_used=repeats_used,
                                next_repeat_date=next_repeat)
        db.add(item)
        db.commit()
    return rx, item


script(well_patient, antibiotic)
script(chronic_patient, plain)
draft_rx, _draft_item = script(well_patient, plain, status="draft")

rows, total, everything = worklist.pending(db)
check("two live scripts are waiting", total == 2, f"total {total}")
check("the draft is not among them",
      all(r["prescription_id"] != draft_rx.id for r in everything),
      "a draft counted as waiting would be worked by two people at once")
check("and the list and the badge cannot disagree",
      worklist.pending_count(db) == total)
check("the time-critical band is counted off the whole backlog",
      worklist.band_counts(everything).get("Time-critical") == 1)

# A cancelled script is owed to nobody.
cancelled_rx, _ = script(well_patient, antibiotic, status="cancelled")
check("a cancelled script leaves the queue",
      all(r["prescription_id"] != cancelled_rx.id
          for r in worklist.pending(db)[2]))

# ---------------------------------------------------------------------------
print("\nA CAP IS NEVER REPORTED AS A TOTAL")

for _ in range(8):
    script(well_patient, plain)
rows, total, everything = worklist.pending(db, limit=3)
check("the page is capped", len(rows) == 3, f"{len(rows)} rows")
check("the total is not", total == len(everything) and total > 3,
      f"total {total}, whole backlog {len(everything)}")
check("and the bands are taken from the backlog, not the page",
      sum(worklist.band_counts(everything).values()) == total)

# ---------------------------------------------------------------------------
print("\nOVERDUE IS A SLICE OF DUE")

late = script(chronic_patient, plain, repeats_allowed=3, repeats_used=1,
              next_repeat=today - timedelta(days=9))
soon = script(well_patient, antibiotic, repeats_allowed=3, repeats_used=1,
              next_repeat=today + timedelta(days=3))
far = script(well_patient, plain, repeats_allowed=3, repeats_used=1,
             next_repeat=today + timedelta(days=90))

due_rows, due_total = worklist.due_reminders(db)
overdue = [r for r in due_rows if r["overdue"]]
check("the late repeat is in Due", any(r["item_id"] == late[1].id for r in due_rows))
check("the one due in three days is in Due too",
      any(r["item_id"] == soon[1].id for r in due_rows))
check("so Overdue is a SUBSET of Due, never a list beside it",
      len(overdue) == 1 and overdue[0]["item_id"] == late[1].id,
      f"{len(overdue)} overdue of {len(due_rows)} due")
check("a repeat ninety days out is in neither",
      all(r["item_id"] != far[1].id for r in due_rows),
      f"the horizon is {worklist.REPEAT_HORIZON_DAYS} days")
check("the horizon is defined once, not per panel",
      worklist.REPEAT_HORIZON_DAYS == 14)
check("the overdue one says how late in days, not as a date",
      overdue[0]["days"] == -9, f"days {overdue[0]['days']}")

# The repeat book is capped like the queue, and says so.
rows_page, book_total = worklist.due_reminders(db, limit=1)
check("the repeat book caps its page and keeps its total",
      len(rows_page) == 1 and book_total == due_total and book_total > 1,
      f"page {len(rows_page)}, total {book_total}")

# ---------------------------------------------------------------------------
print("\nEVERY WORD ON THE RAIL HAS A DEFINITION ON THE CONTROL")

rail = RAIL.read_text(encoding="utf-8")

# The words drawn on the three tiles, as the rail draws them.
tiles = re.findall(r"<span>(Waiting|Time-Critical|Overdue)</span>", rail)
check("the three tiles are drawn", sorted(tiles) == sorted(
    ["Waiting", "Time-Critical", "Overdue"]), f"found {tiles}")
check("and each one carries its meaning as a title",
      rail.count("title={MEANS.") == 3,
      f'{rail.count("title={MEANS.")} tiles titled from MEANS')

means = set(re.findall(r"^  (\w+):$", rail, re.M))
for word in ("waiting", "critical", "overdue", "asked", "chronics", "due",
             "drafts"):
    check(f"'{word}' is defined", word in means)
check("a definition says where the number comes from, not just that it is big",
      "not a draft" in rail and "legal classification" in rail
      and "late slice of Due" in rail)
# Wrapped across source lines where it is written, so matched in halves.
check("and Time-critical says what it is NOT",
      "Not the drug " in rail
      and "schedule, which is a legal classification" in rail
      and "Explicitly NOT the drug schedule" in rail,
      "the costly misreading is 'the controlled drugs'")

# ---------------------------------------------------------------------------
print("\nFOUR TABS, AND NO TAB DUPLICATES A TILE")

tabs = re.findall(r'\["(\w+)", (?:"([^"]*)"|DRAFT_SCRIPT_PLURAL)', rail)
keys = [t[0] for t in tabs]
check("there are four", len(keys) == 4, f"{len(keys)}: {keys}")
check("and they are the four lists that differ from each other",
      keys == ["asked", "chronics", "due", "drafts"], f"{keys}")
check("no Queue tab, because Queue was Waiting under a second name",
      '"queue", "Queue"' not in rail)
check("the Waiting tile is the way into the queue",
      'onClick={() => show("queue")}' in rail)
check("Time-critical narrows the queue rather than repeating it",
      'show("queue", "critical")' in rail)
check("Overdue narrows the repeat book",
      'show("due", "overdue")' in rail)

# The dead ternary that could never highlight anything.
#
# Searched with the comments stripped out, because the rail now QUOTES the old
# broken expression where it explains what went wrong - and a guard that
# cannot tell code from prose about code fails the moment somebody documents
# the bug it exists to catch.
code = re.sub(r"/\*.*?\*/", "", rail, flags=re.S)
code = re.sub(r"^\s*//.*$", "", code, flags=re.M)
check("no tile highlight is a ternary with one answer",
      not re.search(r'\?\s*""\s*:\s*""', code),
      'Time-Critical carried `panel === "queue" ? "" : ""`')
check("each tile highlights on its own state",
      rail.count('only !== "critical" ? " is-on"') == 1
      and rail.count('only === "critical" ? " is-on"') == 1
      and rail.count('only === "overdue" ? " is-on"') == 1)

# ---------------------------------------------------------------------------
print("\nTHE HEAD IS A WORKING SEARCH, NOT A LABEL")

check("the word Worklist is not drawn on the rail",
      "<span>Worklist</span>" not in rail)
check("a search field is",
      'className="wl-find"' in rail and 'type="search"' in rail)
check("it is bound to state, so it can be typed in",
      "value={find}" in rail and "onChange={(e) => setFind(" in rail)
check("it is labelled for somebody who cannot see the placeholder",
      "aria-label=\"Search the worklist panel showing\"" in rail)
check("the refresh button is still beside it",
      "Refresh the worklist" in rail)
check("and the field is styled, so it is not an unstyled box",
      ".wl-find {" in (ROOT / "frontend" / "src" / "styles.css")
      .read_text(encoding="utf-8"))

# EVERY PANEL IS SEARCHED, not just the queue. A search box in a shared head
# that filters one of five panels is worse than none: it reads as broken on the
# four it does nothing to.
for rows_name in ("queueRows", "askedRows", "saidRows", "chronicRows",
                  "dueRows", "draftRows"):
    check(f"{rows_name} is filtered and drawn",
          f"const {rows_name} = " in rail and f"{{{rows_name}.map(" in rail)

searched = len(re.findall(r"hits\(\s*find,", rail))
check("searching searches what the row shows", searched == 6,
      f"{searched} panels call it")
check("an empty box matches everything, so panels filter unconditionally",
      "if (!want) return true;" in rail)

# A SEARCH THAT FOUND NOTHING IS NOT AN EMPTY LIST. Said in words, per the
# house rule that nothing missing is ever reported as a dash or a silence.
check("every panel distinguishes 'nothing here' from 'nothing matched'",
      rail.count("matches “${find}”") == 5,
      f'{rail.count("matches “${find}”")} of 5 panels say which')
check("and a narrowed tile says so rather than reading as empty",
      "Nothing waiting is time-critical." in rail
      and "No repeat is overdue." in rail)
check("where the rail holds only part of the list, the search says so",
      rail.count("which is what this rail holds") == 2,
      "the queue and the repeat book are both capped at sixty")

# Cancelling takes every line of a script, so it must count the WHOLE queue -
# not the rows a search happens to be showing.
check("cancelling still counts every line of the script, not the shown ones",
      "data!.queue.filter(" in rail,
      "a count taken off the filtered rows would under-report what is cancelled")

print(f"\n{passed} passed, {failed} failed")
db.close()
# The engine keeps the file open on Windows until it is disposed, and a guard
# that cannot clean up after itself leaves the next run reading stale rows.
engine.dispose()
_SCRATCH.unlink(missing_ok=True)
sys.exit(1 if failed else 0)
