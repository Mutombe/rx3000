"""Put the names already on file into capitals.

From here on every write goes in in capitals, because `app/caps.py` does it
on the session's flush. This is the other half: the rows that were written
before the rule existed.

IT READS THE SAME REGISTRY THE RULE DOES. `caps.NAMES` is the single list of
which columns hold a name, so the sweep and the live rule can never drift -
adding a column to that list is all it takes for the next sweep to pick it
up.

    python -E scripts/caps_sweep.py                 # local, counts only
    python -E scripts/caps_sweep.py --write         # local, writes
    python -E scripts/caps_sweep.py --live          # production, counts only
    python -E scripts/caps_sweep.py --live --write  # production, writes

IT DEFAULTS TO COUNTING. Uppercasing cannot be undone from the result - once
"Mutare Provincial Hospital" is "MUTARE PROVINCIAL HOSPITAL" there is no
record of where the capitals were - so the run that changes thousands of
live rows has to be asked for in as many words.
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))


def _point_at_the_live_database() -> None:
    """Before the app is imported - the engine is built at import time."""
    if "--live" not in sys.argv:
        return
    env = HERE / ".env"
    if not env.exists():
        raise SystemExit(f"--live needs {env}, which is not there.")
    for line in env.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.strip().startswith("SEED_TARGET_URL="):
            os.environ["DATABASE_URL"] = (
                line.split("=", 1)[1].strip().strip('"').strip("'"))
            print("  pointing at the LIVE database.")
            return
    raise SystemExit("--live needs SEED_TARGET_URL in backend/.env.")


_point_at_the_live_database()

from app import caps, models, tenancy                      # noqa: E402
from app.database import SessionLocal                       # noqa: E402

#: How many rows are changed between commits. Large enough that a quarter of
#: a million products is not a quarter of a million round trips, small enough
#: that a connection dropped mid-sweep loses seconds of work rather than all
#: of it.
BATCH = 2_000


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--write", action="store_true",
                    help="Actually change the rows. Without it, nothing is "
                         "written and the counts are printed.")
    ap.add_argument("--live", action="store_true",
                    help="Against the production database.")
    ap.add_argument("--only", default="",
                    help="One model name from caps.NAMES, e.g. Patient.")
    ap.add_argument("--record", default="",
                    help="Write every original value to this file before "
                         "changing it, so the run can be undone. REQUIRED "
                         "with --write.")
    ap.add_argument("--undo", default="",
                    help="Put the names in a --record file back as they "
                         "were. Needs --write to actually do it.")
    args = ap.parse_args()

    if args.undo:
        return undo(args.undo, write=args.write)

    # AN UNDO RECORD IS NOT OPTIONAL ON A WRITE.
    #
    # Uppercasing cannot be reversed from its own result: "MUTARE PROVINCIAL
    # HOSPITAL" holds no trace of where the capitals were, so without the
    # originals written down first this is a one-way change to every name in
    # the business. That is a fine thing to intend and a terrible thing to
    # discover.
    if args.write and not args.record:
        raise SystemExit(
            "--write needs --record FILE. Uppercasing cannot be undone from "
            "the result, so the originals are written down first.\n"
            "  e.g. --record caps-undo.json")

    kept: list[dict] = []

    db = SessionLocal()
    # NO TENANT IN FORCE, DELIBERATELY. A name is the same name in every
    # pharmacy and this is a one-off correction of the whole estate; scoping
    # it would silently sweep one shop and leave the rest in mixed case.
    total_rows = total_fields = 0
    try:
        with tenancy.unscoped():
            for model_name, fields in caps.NAMES.items():
                if args.only and args.only != model_name:
                    continue
                model = getattr(models, model_name, None)
                if model is None:
                    print(f"  {model_name}: no such model, skipped")
                    continue

                columns = [f for f in fields
                           if f in model.__table__.columns]
                missing = [f for f in fields if f not in columns]
                if missing:
                    print(f"  {model_name}: no column {', '.join(missing)}"
                          f" - skipped")
                if not columns:
                    continue

                changed_rows = changed_fields = 0
                pending = 0
                seen = 0
                # WHAT THE SWEEP REVEALS RATHER THAN CAUSES.
                #
                # "Cotrimoxazole" and "COTRIMOXAZOLE" are one medicine
                # entered twice, and they were two rows before this ran. What
                # capitals do is make them EXACTLY identical, so a dispenser
                # scanning a list can no longer tell which is which at all -
                # and that is on the path where picking the wrong one
                # matters most.
                #
                # It is counted and said out loud rather than prevented,
                # because the answer is to merge the duplicate records, not
                # to leave half the catalogue in mixed case so the duplicates
                # stay faintly distinguishable.
                #: NOT PATIENTS. A patient is identified by an ID number,
                #: not a name, and two people called Tendai are two people -
                #: counting them as a collision would bury the finding that
                #: matters under four hundred that do not.
                watch = model_name != "Patient"
                first = columns[0]
                before: dict = {}
                after: dict = {}
                # PAGED BY PRIMARY KEY, NOT STREAMED.
                #
                # This was `db.query(model).yield_per(BATCH)` with a
                # `db.commit()` inside the loop, and on SQLite that is fine -
                # which is the whole problem, because SQLite is where it was
                # tested. On Postgres `yield_per` opens a SERVER-SIDE CURSOR,
                # the commit ends the transaction the cursor belongs to, and
                # the next fetch dies:
                #
                #     psycopg.errors.InvalidCursorName:
                #     cursor "c_18e46a6e9e0_1" does not exist
                #
                # It failed on the FIRST commit against 91,889 live rows, so
                # nothing was written and no undo record was left - the one
                # mercy in it. A green local run proved only that SQLite has
                # no server cursors.
                #
                # Asking for the next page by `id >` holds no cursor across
                # the commit, so each batch is its own self-contained
                # transaction. It also makes the sweep RESUMABLE: a
                # connection dropped at row 60,000 loses one batch, and
                # running it again picks up the rest, because a name already
                # in capitals is not a change.
                last_id = None
                while True:
                    page = db.query(model).order_by(model.id)
                    if last_id is not None:
                        page = page.filter(model.id > last_id)
                    rows = page.limit(BATCH).all()
                    if not rows:
                        break
                    last_id = rows[-1].id
                    for row in rows:
                        seen += 1
                        head = getattr(row, first, None) if watch else None
                        if isinstance(head, str) and head:
                            before[head] = before.get(head, 0) + 1
                            up = caps.upper(head)
                            after[up] = after.get(up, 0) + 1
                        touched = False
                        for field in columns:
                            was = getattr(row, field)
                            now = caps.upper(was)
                            if now is not was:
                                if args.write:
                                    kept.append({"m": model_name,
                                                 "id": row.id,
                                                 "f": field, "was": was})
                                setattr(row, field, now)
                                changed_fields += 1
                                touched = True
                        if touched:
                            changed_rows += 1
                            pending += 1
                    # ONE COMMIT PER PAGE, AFTER the page is exhausted and
                    # with no cursor open. The undo record is flushed with it,
                    # so a sweep that stops half way leaves a record of
                    # exactly what it did and no more.
                    if args.write and pending:
                        db.commit()
                        if args.record:
                            pathlib.Path(args.record).write_text(
                                json.dumps(kept), encoding="utf-8")
                        pending = 0
                    else:
                        # A COUNTING RUN MUST NOT CARRY THE PAGE FORWARD.
                        # Every row read was marked dirty by `setattr`, and
                        # 105,684 dirty patients in the identity map is both
                        # the memory and the risk that any later flush writes
                        # them. Expired here, page by page.
                        db.rollback()
                if args.write and pending:
                    db.commit()
                if not args.write:
                    # Nothing leaves this process. `expunge_all` is not
                    # enough on its own - the objects are still dirty in the
                    # identity map and a later commit anywhere would flush
                    # them - so the transaction is rolled back outright.
                    db.rollback()

                total_rows += changed_rows
                total_fields += changed_fields
                collided = sum(1 for k, n in after.items()
                               if n > 1 and before.get(k, 0) != n)
                if collided:
                    print(f"  {model_name:12s} {collided:>7,} name(s) become "
                          f"IDENTICAL to another row's. They are already the "
                          f"same record entered\n               twice; "
                          f"capitals only stop them looking different.")
                print(f"  {model_name:12s} {seen:>8,} on file  "
                      f"{changed_rows:>7,} to change  "
                      f"{changed_fields:>7,} field(s)")
    finally:
        db.close()

    if args.write and kept:
        # Written AFTER the commits rather than before, deliberately: a
        # record of changes that were never made is worse than none, because
        # undoing it would overwrite names somebody has since corrected by
        # hand. What is in this file is what actually happened.
        path = pathlib.Path(args.record)
        path.write_text(json.dumps(kept), encoding="utf-8")
        print(f"\n  {len(kept):,} original value(s) written to {path}")
        print(f"  Undo with:  python -E scripts/caps_sweep.py "
              f"{'--live ' if args.live else ''}--undo {path} --write")

    print()
    if args.write:
        print(f"  {total_fields:,} field(s) on {total_rows:,} row(s) are now "
              f"in capitals.")
    elif total_rows:
        print(f"  {total_fields:,} field(s) on {total_rows:,} row(s) would "
              f"change. NOTHING WAS WRITTEN - add --write.")
    else:
        print("  Every name on file is already in capitals.")
    return 0


def undo(record: str, *, write: bool) -> int:
    """Put the names back exactly as they were before the sweep."""
    rows = json.loads(pathlib.Path(record).read_text(encoding="utf-8"))
    print(f"  {len(rows):,} value(s) in {record}")
    if not write:
        print("  NOTHING WAS WRITTEN - add --write.")
        return 0

    db = SessionLocal()
    put_back = 0
    try:
        with tenancy.unscoped():
            for at, entry in enumerate(rows, 1):
                model = getattr(models, entry["m"], None)
                if model is None:
                    continue
                row = db.query(model).filter(model.id == entry["id"]).first()
                if row is None:
                    continue
                setattr(row, entry["f"], entry["was"])
                put_back += 1
                if at % BATCH == 0:
                    db.commit()
            db.commit()
    finally:
        db.close()
    print(f"  {put_back:,} name(s) put back.")
    # THE RULE IS STILL IN FORCE. `app/caps.py` uppercases on flush, so the
    # next ordinary save of any of these rows puts it in capitals again. An
    # undo of the sweep is not an undo of the decision; to reverse that, the
    # entry comes out of caps.NAMES first.
    print("  Note: app/caps.py still uppercases on save, so editing any of "
          "these\n  rows will capitalise it again. Remove the model from "
          "caps.NAMES first\n  if the rule itself is being reversed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
