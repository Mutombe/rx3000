# -*- coding: utf-8 -*-
"""A transfer history reads newest-first by its own dates, and still pages.

TWO PROPERTIES, BOTH LEARNED THE HARD WAY

1. ORDERED BY THE DATE ON THE NOTE, NOT BY ITS ID.

   `id desc` is only "newest" for as long as ids are issued in time order,
   and they stopped being the moment Chinamano's history was loaded from
   their old system: 1,671 notes dated 2025 hold the HIGHEST ids in the
   table. Ordered by id, last year sorts above a transfer raised this
   morning, the whole screen becomes history, and the note somebody opened it
   to find is pages down.

   The same mistake as the cash-up list, which filed a drawer under the day
   it was OPENED rather than the day it was counted, and lost a count that
   had been committed correctly.

2. AN OLD TILL IS STILL HANDED A LIST.

   A till updates when somebody restarts it and the API redeploys on a push,
   so an old app talks to a new API for days at a time. The last route to
   change the shape of its answer by default left every un-updated till doing
   `.map` on an object and showing a white screen where the Cash Office is.
   So `page` and `per_page` are opt-in, and asking without them has to go on
   returning `{"notes": [...]}` for as long as any till might ask.

Run: python qa/a-transfer-history-is-ordered-by-the-date-on-the-note.py [--plant]
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

SCRATCH = Path(tempfile.gettempdir()) / "a-transfer-history-order.db"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = "sqlite:///" + str(SCRATCH).replace("\\", "/")
os.environ.setdefault("SECRET_KEY", "a-guard-key-nobody-ships")

from app import tenancy                                              # noqa: E402
from app.database import Base, engine, job_session                   # noqa: E402
from app.models import Branch, Pharmacy, TransferNote, User          # noqa: E402
from app.routers import transfer_notes_router as router              # noqa: E402

NOW = datetime(2026, 12, 13, 9, 0, 0)


def a_history_loaded_out_of_order():
    """Two shops, and a history whose ids disagree with its dates."""
    Base.metadata.create_all(bind=engine)
    db = job_session()
    with tenancy.unscoped():
        shop = Pharmacy(name="Care Xpress (guard)")
        db.add(shop)
        db.commit()
    tenancy.set_current_pharmacy(shop.id)

    here = Branch(pharmacy_id=shop.id, name="Chinamano", code="G-CHI")
    there = Branch(pharmacy_id=shop.id, name="Central", code="G-CEN")
    db.add_all([here, there])
    db.commit()

    def note(ref, when, closed=True):
        n = TransferNote(pharmacy_id=shop.id, reference=ref,
                         from_branch_id=there.id, to_branch_id=here.id,
                         status="closed" if closed else "despatched",
                         created_at=when, despatched_at=when,
                         counted_at=when if closed else None,
                         closed_at=when if closed else None)
        db.add(n)
        db.commit()
        return n

    # Written in the order a LOAD writes them: this morning's note first, so
    # it holds the LOWEST id, then last year's history behind it.
    today = note("TODAY", NOW)
    old = [note(f"OLD-{i}", NOW - timedelta(days=400 + i)) for i in range(4)]
    # The thing the fault needs: the oldest note has the newest id.
    if not old[-1].id > today.id:
        sys.exit("fixture is wrong: the history must hold the higher ids")

    # Reaches every branch, so direction does not narrow this.
    who = User(pharmacy_id=shop.id, username="guard", password_hash="x",
               full_name="A Guard", role="admin", all_branches=True)
    db.add(who)
    db.commit()
    return db, who, today


def faults() -> list[str]:
    bad: list[str] = []
    db, who, today = a_history_loaded_out_of_order()

    # ---- 1. an old till still gets a list ------------------------------
    plain = router.list_notes(direction="all", open_only=False, db=db, user=who)
    if not isinstance(plain, dict) or "notes" not in plain:
        bad.append("asking without a page no longer answers with `notes`")
    elif not isinstance(plain["notes"], list):
        bad.append("`notes` is no longer a list for a caller that named no page")
    if isinstance(plain, dict) and "total" in plain:
        bad.append("a caller that named no page was handed an envelope - "
                   "every till built before this route learned to page does "
                   "`.map` on it and shows a white screen")

    # ---- 2. newest by the date ON the note -----------------------------
    rows = plain.get("notes", []) if isinstance(plain, dict) else []
    if not rows:
        bad.append("the history came back empty")
    elif rows[0].get("reference") != "TODAY":
        bad.append(
            f"the newest note is {rows[0].get('reference')!r}, not this "
            f"morning's. A history loaded in one go holds the highest ids, so "
            f"ordering by id puts last year at the top of the screen.")

    # ---- 3. and it pages -----------------------------------------------
    first = router.list_notes(direction="all", open_only=False,
                              page=1, per_page=2, db=db, user=who)
    if "total" not in first:
        bad.append("naming a page did not return the count, which is the "
                   "whole reason for paging a list that was silently capped")
    else:
        if first["total"] != 5:
            bad.append(f"the count says {first['total']} of 5")
        if len(first["notes"]) != 2:
            bad.append(f"a page of 2 returned {len(first['notes'])}")
        if first["notes"][0].get("reference") != "TODAY":
            bad.append("page 1 does not start at the newest note")
        last = router.list_notes(direction="all", open_only=False,
                                 page=99, per_page=2, db=db, user=who)
        if last["page"] != first["pages"]:
            bad.append("a page past the end is not clamped to the last page, "
                       "so a stale bookmark shows nothing at all")
    return bad


def report() -> int:
    bad = faults()
    if bad:
        print(f"FAIL  {len(bad)} fault(s):")
        for b in bad:
            print("   -", b)
        return 1
    print("ok  the history is newest-first by the date on the note, it pages, "
          "and a till that names no page is still handed a list")
    return 0


def plant() -> int:
    """Order by id again - which looked right for as long as ids and dates
    agreed, and stopped the day a history was loaded in one go."""
    target = ROOT / "backend" / "app" / "routers" / "transfer_notes_router.py"
    src = target.read_text(encoding="utf-8")
    anchor = "        q = q.order_by(last_moved.desc(), TransferNote.id.desc())"
    if anchor not in src:
        print("FAIL  could not plant: the history is no longer ordered here, "
              "so plant mode is testing nothing")
        return 1
    target.write_text(
        src.replace(anchor, "        q = q.order_by(TransferNote.id.desc())", 1),
        encoding="utf-8")
    try:
        done = subprocess.run(
            [sys.executable, "-E", str(Path(__file__).resolve())],
            capture_output=True, text=True, cwd=str(ROOT / "backend"),
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        caught = done.returncode != 0
        said = (done.stdout or "") + (done.stderr or "")
    finally:
        target.write_text(src, encoding="utf-8")
    if caught:
        print("ok  planted fault caught: last year sorted above this morning")
        for l in said.splitlines():
            if l.strip().startswith("-"):
                print("     ", l.strip()[:150])
        return 0
    print("FAIL  planted fault NOT caught. It said:\n" + said[:600])
    return 1


if __name__ == "__main__":
    raise SystemExit(plant() if "--plant" in sys.argv else report())
