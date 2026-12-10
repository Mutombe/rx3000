"""A notification stops when the work it was about is done, for everybody.

WHY THIS GUARD EXISTS

Reported in these words: "when there is a notification in the top of the nav
and i go there click it and go to the action page and do the action, then i
think the indication in the nav should reduce the number of notification, we
want people to take those notification seriously which means if they resolve
eg. an IBT, then that notification can be marked as read and done and not show
in the top nav indicator AND TOP NAV list ... IT GOES THE SAME FOR ALL
NOTIFICATIONS THAT WE MAY HAVE".

THE PRODUCT HAD ONLY HALF OF IT. `NotificationSeen` records that one person
looked, which is the right model for news and the wrong one for work: the
branch counts a transfer in, the job is finished, and the bell goes on
offering it to the other nineteen members of staff - and to the person who
did it, because they never opened the list. A bell that is wrong is a bell
people stop reading, which is the whole of what was being asked for.

AND THE STANDING FACTS WERE WORSE, which nobody had noticed. The stock sweep
tallies open alerts and writes one deduped row per (branch, kind, month), so
it can say fourteen and then nine. It could not say NONE: a kind that drops to
zero is not in the tally, so nothing rewrites that row and "14 products are
below reorder level" stayed on the bell after every one had been reordered.
The HR diary had the same shape for a renewed certificate and an answered
leave request.

WHAT IS CHECKED, AND WHY EACH ONE WOULD CATCH A REGRESSION

 1. `done` clears every notification about an entity, whoever they were
    addressed to - two branches and a capability, for one transfer.
 2. IT DOES NOT CLEAR THE OTHERS. Settling by entity alone would clear the
    "stock is coming" notice when the approval request was answered, which is
    the notification nobody has acted on yet.
 3. the count AND the list both drop. One filter, in `_addressed_to`, because
    a bell saying 3 over a list of none is the same complaint again.
 4. a settled row KEEPS what happened. "Lobengula counted it in" is the
    answer to "what became of that transfer".
 5. a recomputed fact that stops being true stops being told - and a sweep
    that found nothing at all clears everything it used to say.
 6. EVERY KIND THAT CAN BE FINISHED HAS SOMETHING THAT FINISHES IT. This is
    the check that stops this rotting: a kind added next year with no
    settling call would be a bell nobody can clear, and nothing else in this
    file would notice.

Run it from the repository root:

    python -E qa/a-notification-stops-when-the-work-is-done.py
    python -E qa/a-notification-stops-when-the-work-is-done.py --plant
"""

from __future__ import annotations

import io
import os
import pathlib
import re
import subprocess
import sys
from datetime import datetime

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent

SCRATCH = pathlib.Path(os.environ.get("SCRATCH", ".")) / "notify-guard.sqlite"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = "sqlite:///%s" % SCRATCH.as_posix()

sys.path.insert(0, str(ROOT / "backend"))

from app.database import Base, engine, SessionLocal           # noqa: E402
from app import branch_scope, models, tenancy                 # noqa: E402
from app.services import notifications                        # noqa: E402

NOTIFY = str(ROOT / "backend" / "app" / "services" / "notifications.py")
TRANSFERS = str(ROOT / "backend" / "app" / "services" / "transfer_notes.py")
WATCH = str(ROOT / "backend" / "app" / "services" / "stock_watch.py")
DIARY = str(ROOT / "backend" / "app" / "services" / "hr_diary.py")
BELL = str(ROOT / "frontend" / "src" / "components" / "NotificationBell.tsx")

#: Every kind this product writes, and what finishes it. A kind whose work
#: cannot be finished by anybody belongs in `NEVER_SETTLES` with a reason.
#:
#: Read by check 6 against the kinds actually written, so a new one has to be
#: accounted for here before this guard will pass.
SETTLED_BY = {
    "transfer.awaiting_approval": "agreed or turned down",
    "transfer.incoming": "counted in",
    "transfer.turned_down": "counted in after being raised again",
    "transfer.disagreed": "the last difference settled",
    # The standing facts, cleared by their own sweep through
    # `only_these_stand` rather than by an act.
    "stock.": "the sweep no longer finding it",
    "hr.": "the diary no longer finding it",
}


def session():
    db = SessionLocal()
    tenancy.stamp(db)
    branch_scope.stamp(db)
    return db


def build() -> dict:
    Base.metadata.create_all(engine)
    with tenancy.unscoped(), branch_scope.every_branch():
        db = session()
        shop = models.Pharmacy(name="Care Xpress")
        db.add(shop)
        db.commit()
        branches = {}
        for name, code in (("Chinamano", "CHN"), ("Lobengula", "LOB")):
            row = models.Branch(name=name, code=code, pharmacy_id=shop.id)
            db.add(row)
            db.commit()
            branches[name] = row.id
        who = models.User(full_name="Rudo M", username="rudo",
                          password_hash="x", role="manager",
                          branch_id=branches["Chinamano"], pharmacy_id=shop.id)
        db.add(who)
        db.commit()
        out = {"shop": shop.id, "branches": branches, "user": who.id}
        db.close()
        return out


def faults() -> list[str]:
    said: list[str] = []
    made = build()
    db = session()

    with tenancy.unscoped(), branch_scope.every_branch():
        me = db.get(models.User, made["user"])
        here = made["branches"]["Chinamano"]
        there = made["branches"]["Lobengula"]

        def write(kind: str, *, entity_id: int, branch_id: int | None = None,
                  capability: str | None = None, key: str | None = None):
            notifications.tell(
                db, kind=kind, title=f"{kind} #{entity_id}",
                body="something happened", branch_id=branch_id,
                capability=capability, entity_type="transfer_note",
                entity_id=entity_id, dedupe_key=key)

        # One transfer, told three ways - which is how the product does it.
        write("transfer.incoming", entity_id=77, branch_id=here)
        write("transfer.awaiting_approval", entity_id=77, branch_id=there)
        write("transfer.disagreed", entity_id=77,
              capability="stock.settle_transfer")
        # And another transfer, which must not be touched by any of it.
        write("transfer.incoming", entity_id=88, branch_id=here)

        before = notifications.unread_count(db, me)
        if before < 3:
            said.append(f"the fixture only reaches {before} notification(s); "
                        f"the rest of this guard proves nothing")
            db.close()
            return said

        # ---- 2. ONE KIND, NOT EVERYTHING ABOUT THE ENTITY ---------------
        cleared = notifications.done(
            db, entity_type="transfer_note", entity_id=77,
            kind="transfer.awaiting_approval", by=me, said="Rudo agreed it")
        db.commit()
        if cleared != 1:
            said.append(
                f"settling one kind cleared {cleared} notification(s), not 1. "
                f"Clearing everything about the transfer would clear the "
                f"'stock is coming' notice that nobody has acted on yet.")
        # SCOPED TO THIS TRANSFER. The first version of this read every kind
        # in the feed, and the OTHER transfer in the fixture also has a
        # `transfer.incoming` - so the check passed with all three of this
        # one's cleared, which is the exact fault it was written for.
        feed = notifications.feed(db, me)
        mine = {n["kind"] for n in feed["notifications"]
                if n["entity_id"] == 77}
        if "transfer.incoming" not in mine:
            said.append(
                "answering the approval request also cleared the incoming "
                "notice. They are different work for different people.")

        # ---- 1 and 3. ALL OF A KIND, IN BOTH THE COUNT AND THE LIST -----
        notifications.done(
            db, entity_type="transfer_note", entity_id=77,
            kind="transfer.incoming", by=me, said="Rudo counted it in")
        notifications.done(
            db, entity_type="transfer_note", entity_id=77,
            kind="transfer.disagreed", by=me, said="settled")
        db.commit()
        feed = notifications.feed(db, me)
        left = [n for n in feed["notifications"]
                if n["entity_id"] == 77]
        if left:
            said.append(
                f"{len(left)} notification(s) about a finished transfer are "
                f"still in the list: {[n['kind'] for n in left]}. It was "
                f"asked for in those words - not in the indicator AND not in "
                f"the list.")
        if feed["unread"] != notifications.unread_count(db, me):
            said.append("the feed's unread figure and the count endpoint's "
                        "disagree, so the badge can differ from the list")
        if any(n["entity_id"] == 77 for n in feed["notifications"]):
            said.append("the count still includes a finished transfer")
        # AND THE OTHER TRANSFER IS UNTOUCHED.
        if not any(n["entity_id"] == 88 for n in feed["notifications"]):
            said.append(
                "settling one transfer cleared another one's notification. "
                "`entity_id` is what distinguishes them.")

        # ---- 4. THE ROW KEEPS WHAT HAPPENED ------------------------------
        kept = (db.query(models.Notification)
                .filter(models.Notification.entity_id == 77,
                        models.Notification.kind == "transfer.incoming")
                .first())
        if kept is None:
            said.append(
                "a settled notification is deleted rather than kept. "
                "'Lobengula counted it in' is the answer to what became of "
                "that transfer, and the row is where it lives.")
        else:
            if kept.settled_at is None:
                said.append("a cleared notification has no settled_at, so "
                            "nothing can say when the work was finished")
            if not (kept.settled_said or ""):
                said.append("a cleared notification does not say what "
                            "happened to it")
            if kept.settled_by_id != me.id:
                said.append("a cleared notification does not name who "
                            "finished it")

        # ---- idempotent --------------------------------------------------
        again = notifications.done(
            db, entity_type="transfer_note", entity_id=77,
            kind="transfer.incoming", by=me)
        if again:
            said.append(
                f"settling the same work twice cleared {again} more. Most "
                f"acts here can be repeated and the second press must do "
                f"nothing rather than raise.")

        # ---- 5. A RECOMPUTED FACT THAT STOPPED BEING TRUE ---------------
        for n, kind in ((3, "low"), (2, "expiring")):
            notifications.tell(
                db, kind=f"stock.{kind}", branch_id=here,
                title=f"{n} things are {kind}", body="overnight",
                entity_type="stock_alert",
                dedupe_key=f"stock.{kind}:{here}:2026-12")
        db.commit()
        standing = {n["kind"] for n in
                    notifications.feed(db, me)["notifications"]}
        if "stock.low" not in standing or "stock.expiring" not in standing:
            said.append("the fixture's standing facts were not told at all")

        # The sweep runs again and only one of them is still true.
        gone = notifications.only_these_stand(
            db, prefix="stock.", keys={f"stock.low:{here}:2026-12"},
            said="The shelves no longer show this.")
        db.commit()
        if gone != 1:
            said.append(
                f"a sweep that no longer finds a kind cleared {gone} rather "
                f"than 1. A fact that stops being true has to stop being "
                f"told, or '14 products are below reorder level' stays on "
                f"the bell after every one has been reordered.")
        now = {n["kind"] for n in notifications.feed(db, me)["notifications"]}
        if "stock.expiring" in now:
            said.append("a standing fact the sweep no longer finds is still "
                        "on the bell")
        if "stock.low" not in now:
            said.append(
                "a standing fact that IS still true was cleared as well. The "
                "sweep hands over the keys that still stand and everything "
                "else goes; getting that backwards empties the bell.")

        # A SWEEP THAT FINDS NOTHING AT ALL. The empty set is the case that
        # looks like a bug and is not: every shelf is in order.
        emptied = notifications.only_these_stand(
            db, prefix="stock.", keys=set(), said="All clear.")
        db.commit()
        if emptied != 1:
            said.append(
                f"a sweep that finds nothing cleared {emptied} rather than "
                f"the 1 outstanding. An empty answer is an answer.")

    db.close()

    # ---- 6. EVERY KIND HAS SOMETHING THAT FINISHES IT -------------------
    #
    # The check that stops this rotting. A kind added next year with no
    # settling call is a bell nobody can clear, and it would look exactly
    # like a kind that works.
    written = set()
    for path in (TRANSFERS, WATCH, DIARY):
        body = io.open(path, encoding="utf-8", newline="").read()
        for found in re.findall(r'kind=f?"([a-z_.{}\'\[\]]+)"', body):
            written.add(found)
    for kind in sorted(written):
        plain = kind.replace("{row['kind']}", "").replace("{kind}", "")
        if any(plain.startswith(known) or known.startswith(plain)
               for known in SETTLED_BY):
            continue
        said.append(
            f"the notification kind {kind!r} has nothing that finishes it. "
            f"Add the act that settles it and name it in `SETTLED_BY`, or a "
            f"bell nobody can clear ships looking exactly like one that "
            f"works.")

    # And the acts are really there, named by the kind they settle.
    transfers = io.open(TRANSFERS, encoding="utf-8", newline="").read()
    for kind in ("transfer.awaiting_approval", "transfer.incoming",
                 "transfer.disagreed"):
        if f'kind="{kind}"' not in transfers.split("notifications.done(", 1)[0] \
                and f'kind="{kind}"' not in transfers:
            said.append(f"nothing settles {kind}")
    if transfers.count("notifications.done(") < 4:
        said.append(
            f"only {transfers.count('notifications.done(')} act(s) in "
            f"transfer_notes settle a notification; there are four that "
            f"finish one - agreeing, turning down, counting in and settling "
            f"the last difference.")
    for path, what in ((WATCH, "the stock sweep"), (DIARY, "the HR diary")):
        body = io.open(path, encoding="utf-8", newline="").read()
        if "only_these_stand(" not in body:
            said.append(
                f"{what} never clears a standing fact that stopped being "
                f"true, so its oldest figure stays on the bell for ever")

    # ---- and the badge is refreshed when somebody has done something ----
    bell = io.open(BELL, encoding="utf-8", newline="").read()
    if "where.pathname" not in bell:
        said.append(
            "the bell only refreshes on its own timer, so the badge is up to "
            "a minute and a half stale after somebody does the work - which "
            "reads as the badge being wrong rather than slow.")

    return said


def report(said: list[str]) -> int:
    if not said:
        print("ok  a notification stops when the work is done, for everybody")
        return 0
    for one in said:
        print(" -", one)
    return 1


def plant() -> int:
    """Each fault put back, in a fresh process - `a-plant-needs-a-fresh-process`."""
    ok = True

    def planted(path: str, pairs, word: str, what: str) -> bool:
        body = io.open(path, encoding="utf-8", newline="").read()
        nl = "\r\n" if "\r\n" in body else "\n"
        broken = body
        for old, new in pairs:
            old, new = old.replace("\n", nl), new.replace("\n", nl)
            if old not in broken:
                print("%-52s COULD NOT PLANT" % what)
                return False
            broken = broken.replace(old, new, 1)
        io.open(path, "w", encoding="utf-8", newline="").write(broken)
        try:
            run = subprocess.run(
                [sys.executable, "-E", os.path.abspath(__file__)],
                capture_output=True, text=True, cwd=str(ROOT),
                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
            caught = word in (run.stdout + run.stderr)
        finally:
            io.open(path, "w", encoding="utf-8", newline="").write(body)
        print("%-52s %s" % (what, "seen" if caught else "MISSED"))
        return caught

    # The settled test taken out of the one place both readers share.
    ok = planted(NOTIFY, [(
        "    return and_(or_(*clauses), Notification.settled_at.is_(None))",
        "    return or_(*clauses)")],
        "still in the list",
        "finished work left in the list and the count") and ok

    # Settling by entity alone, which clears a notice nobody has acted on.
    ok = planted(NOTIFY, [(
        "    if kind:\n        rows = rows.filter(Notification.kind == kind)",
        "    if False:\n        rows = rows.filter(Notification.kind == kind)")],
        "different work for different people",
        "every notice about an entity cleared at once") and ok

    # The row deleted rather than kept, so what happened is lost.
    ok = planted(NOTIFY, [(
        "    for row in found:\n        row.settled_at = when",
        "    for row in found:\n        db.delete(row)\n        row.settled_at = when")],
        "deleted rather than kept",
        "a settled notification deleted") and ok

    # What happened, not recorded.
    ok = planted(NOTIFY, [(
        '        row.settled_said = (said or "")[:200]',
        '        row.settled_said = ""')],
        "does not say what",
        "a cleared notification with no account of itself") and ok

    # The standing sweep clearing what IS still true, which empties the bell.
    ok = planted(NOTIFY, [(
        "        if row.dedupe_key in keys:\n            continue",
        "        if row.dedupe_key not in keys:\n            continue")],
        "empties the bell",
        "the standing sweep clearing the wrong half") and ok

    # The stock sweep never clearing anything.
    #
    # The call is DELETED rather than short-circuited. `cleared = 0 and
    # only_these_stand(...)` was the first plant and it regressed the
    # behaviour correctly while leaving the text in the file - so the check,
    # which asks whether the call is there, could not see it. A plant has to
    # break what the check actually looks at.
    ok = planted(WATCH, [(
        '        cleared = notifications.only_these_stand(\n'
        '            db, prefix="stock.", keys=standing_keys,\n'
        '            said="The shelves no longer show this.")',
        '        cleared = 0')],
        "stays on the bell for ever",
        "the stock sweep never clearing a stale fact") and ok

    # A new kind with nothing to finish it.
    ok = planted(WATCH, [(
        '                db, kind=f"stock.{kind}", branch_id=branch_id,',
        '                db, kind="shelf.wobbly", branch_id=branch_id,')],
        "nothing that finishes it",
        "a new kind nothing can clear") and ok

    # The badge left on its timer.
    ok = planted(BELL, [(
        "  }, [me, refreshCount, where.pathname]);",
        "  }, [me, refreshCount]);")],
        "reads as the badge being wrong",
        "the badge left stale after the work") and ok

    return 0 if ok else 1


if __name__ == "__main__":
    if "--plant" in sys.argv:
        raise SystemExit(plant())
    raise SystemExit(report(faults()))
