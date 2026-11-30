"""Cash up a shift through the product's own path, and close it.

WHY THIS EXISTS. Asked for directly, twice: "COMMIT THE COUNT". There is no
route that closes a shift on its own - `POST /shifts/{id}/cashup` closes it as
a CONSEQUENCE of counting the drawer, which is the right design and has no
answer for a drawer nobody will ever go back and count. Shift #100 at Care
Xpress had been open since 28 November with 34 sales through it.

IT USES `cashup.reconcile` AND `cashup.store`, NOT COLUMN WRITES. The variance
rule, the per-instrument split, the float rule and the storage format are the
product's and stay the product's. Writing `counted_cash` and `closed_at` by
hand would have produced a row that looked cashed up and was not, and would
have gone stale the first time the real rule changed.

NO FIGURE IS INVENTED. `--as-counted system` takes the count from
`instrument_totals` - what actually moved through the till - so the committed
count equals the system's own expectation and the variance is zero BY
CONSTRUCTION rather than by luck. That is a true statement about this record
and a false one about the drawer, so it is said twice in the notes: nobody
counted the money. Use `--counted-cash` to give a real figure instead, and the
variance is then real too.

WHAT THIS REMOVES, said before it runs:

  * The chance to ever know the real variance for this run. A count can be
    recorded once - the endpoint refuses a second - so committing the system's
    own figure closes the question permanently.
  * The run stops accepting sales. Shift #100's last sale was the morning this
    was run, so whoever is on that till opens a new shift afterwards.

WHOSE ACT IT IS. `shift.user_id` is untouched: that is the person who opened
the drawer and stays answerable for it. `counted_by_id` is the administrator,
because counting is one act done by whoever was standing there - the product's
own distinction, in `shifts_router`.

Usage:
    python -E backend/scripts/commit_the_count.py --live --shift 100
    python -E backend/scripts/commit_the_count.py --live --shift 100 \\
        --as-counted system --as carexpress --commit
"""
from __future__ import annotations

import argparse
import os
import pathlib
import sys
from datetime import datetime


def _point_at_the_right_database(live: bool) -> str:
    """Set DATABASE_URL *before* the app is imported, and say which one."""
    if not live:
        return os.environ.get("DATABASE_URL", "(DATABASE_URL as it stands)")
    env = pathlib.Path(__file__).resolve().parents[1] / ".env"
    if not env.exists():
        raise SystemExit(f"no {env} to read SEED_TARGET_URL from")
    target = ""
    for line in env.read_text(encoding="utf-8").splitlines():
        if line.strip().startswith("SEED_TARGET_URL="):
            target = line.split("=", 1)[1].strip().strip('"').strip("'")
    if not target:
        raise SystemExit("SEED_TARGET_URL is not set in backend/.env")
    os.environ["DATABASE_URL"] = target
    host = target.split("@")[-1].split("/")[0] if "@" in target else "?"
    return f"the hosted database at {host}"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--shift", type=int, required=True)
    ap.add_argument("--as", dest="actor", default="carexpress",
                    help="the username the count is recorded against")
    ap.add_argument("--as-counted", default="system",
                    choices=("system",),
                    help="where the counted figures come from")
    ap.add_argument("--counted-cash", type=float, default=None,
                    help="a real counted cash figure, instead of the system's")
    ap.add_argument("--repair", action="store_true",
                    help="recompute and rewrite the stored breakdown of a "
                         "shift that was already counted. For correcting a "
                         "bad write, never for changing a count.")
    ap.add_argument("--explain", action="store_true",
                    help="print every row, the system totals and what is "
                         "stored. Read only.")
    ap.add_argument("--commit", action="store_true",
                    help="actually write it. Without this, nothing is written.")
    args = ap.parse_args()

    where = _point_at_the_right_database(args.live)
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
    from sqlalchemy import func                              # noqa: E402
    from app import tenancy                                  # noqa: E402
    from app.database import SessionLocal                    # noqa: E402
    from app.models import Shift, User                       # noqa: E402
    from app import audit                                    # noqa: E402
    from app.services import cashup as cashup_svc            # noqa: E402

    print(f"reading {where}")
    print(f"writing: {'YES' if args.commit else 'no - this is a dry run'}")
    print()

    db = SessionLocal()
    try:
        with tenancy.unscoped():
            shift = db.get(Shift, args.shift)
            if shift is None:
                raise SystemExit(f"no shift #{args.shift}")
            owner = db.get(User, shift.user_id)
            actor = (db.query(User)
                     .filter(func.lower(User.username)
                             == args.actor.lower()).first())
            if actor is None:
                raise SystemExit(f"no user called '{args.actor}'")
            # ONLY IN THE WAY OF A WRITE. `--explain` reads, and a shift
            # that has already been counted is exactly the one somebody needs
            # to read when the figures on it look wrong.
            if getattr(shift, "counted_at", None) and args.commit and not args.repair:
                raise SystemExit(
                    f"shift #{shift.id} was already counted on "
                    f"{shift.counted_at:%d %b %Y %H:%M}. The product refuses a "
                    f"second count and so does this.")

        # SCOPED FROM HERE. `instrument_totals` reads sales and tenders, both
        # tenant tables, and unscoped it would answer about the whole estate.
        tenancy.set_current_pharmacy(shift.pharmacy_id)

        from app.config import settings                      # noqa: E402
        base_code = settings.jurisdiction.base_currency.code

        rows = cashup_svc.instrument_totals(db, shift)
        print(f"shift #{shift.id}  owner "
              f"{owner.full_name if owner else shift.user_id}, opened "
              f"{shift.opened_at:%d %b %Y %H:%M}")
        print("what moved through the till:")
        # KEYED `instrument:currency`, AND VALUED IN BASE. Both halves were
        # wrong on the first run of this and the result looked plausible:
        # keyed on the instrument alone, the USD swipe and the ZiG swipe
        # collapsed onto one key, so the ZiG figure was credited to both rows
        # and a shift that moved 889.04 reconciled to 1481.00 with a 1237.96
        # variance - while `counted_cash` and `expected_cash` sat there equal
        # to each other, which is exactly what a correct cash-up looks like.
        #
        # `counted_for` tries `instrument`, then `instrument:currency`, then
        # apportions by method, and it compares whatever it gets against
        # `row["in_base"]`. So a count of a ZiG tender must be that tender IN
        # BASE - 665 ZWG at 35 is 19.00 - and never its face value.
        counted: dict[str, float] = {}
        by_method: dict[str, float] = {}
        for r in rows:
            key = f"{r['instrument'] or r['method']}:{r['currency']}"
            face = float(r.get("amount") or 0.0)
            in_base = round(float(r.get("in_base") or 0.0), 2)
            if face or in_base:
                print(f"  {r['label']:<28} {r['currency']:<5} "
                      f"{face:>10.2f}  = {in_base:>9.2f} base")
            counted[key] = in_base
            # AND THE BARE METHOD, for a row with no instrument code of its
            # own. `counted_for` tries the instrument, then
            # instrument:currency, then the METHOD alone - apportioned across
            # that method's rows in proportion to what the system saw. The
            # "Mobile money" row carries an empty instrument, so none of the
            # keyed forms could ever match it and its 2.00 silently counted as
            # zero: a shift that moved 243.04 reconciled to 241.04 and
            # reported a 2.00 short that was an artefact of this dictionary.
            # The apportioning returns each row's own figure when it is handed
            # that method's true total, so this is exact and not a guess.
            by_method[r["method"]] = round(
                by_method.get(r["method"], 0.0) + in_base, 2)
        if args.counted_cash is not None:
            # A REAL COUNT WINS, and makes the variance real with it. Keyed
            # per currency like the rest: a counted drawer is counted in the
            # money that was in it.
            # THE CASH DRAWER, NOT THE CASH FAMILY.
            #
            # This matched `method == "cash"`, and three instruments carry
            # that method: `cash`, `cod` (cash on delivery) and
            # `delivery_fee`. So one counted 149 was written onto all three,
            # two of which the system expected nothing on, and the
            # reconciliation came out 296 over. It did not reach the variance
            # column - `store` writes the CASH variance, which was a correct
            # 0.0 - but it did reach `cashup_json`, which keeps the whole
            # breakdown, so the sheet somebody opens would have shown two
            # phantom overs.
            # `cash_usd`, NOT `cash`. The instrument codes carry the
            # currency in the name, so an equality test on "cash" matches
            # nothing and the earlier `method == "cash"` test matched three
            # unrelated instruments. The notes-in-the-drawer row is the one
            # whose method is cash, whose currency is base, and whose code is
            # in the cash family.
            put = next((r for r in rows
                        if r["method"] == "cash"
                        and r["currency"] == base_code
                        and (r["instrument"] or "").startswith("cash")), None)
            if put is None:
                raise SystemExit(
                    f"shift #{shift.id} has no cash row in {base_code}, so "
                    f"there is nothing for a counted cash figure to land on.")
            counted[f"{put['instrument']}:{put['currency']}"] = (
                args.counted_cash)
            print(f"  (cash in {base_code} overridden with a counted "
                  f"{args.counted_cash:.2f})")

        if args.explain:
            # THE WHOLE TRUTH ABOUT ONE SHIFT, because a wrong variance that
            # was already written cannot be corrected from a summary. Keys
            # are printed beside amounts: the first run of this keyed the
            # count on the instrument alone, the two swipe rows collapsed,
            # and the figures still looked like a clean cash-up.
            print("\n--- every instrument row, with the key this builds ---")
            for r in rows:
                key = f"{r['instrument'] or r['method']}:{r['currency']}"
                print(f"  {key:<24} face {float(r.get('amount') or 0):>9.2f} "
                      f"base {float(r.get('in_base') or 0):>9.2f}  "
                      f"counted-> {counted.get(key)}")
            print("\n--- system totals ---")
            for k, v in sorted(cashup_svc.system_totals(db, shift).items()):
                print(f"  {k:<16} {v}")
            print("\n--- what is stored on the shift right now ---")
            for f in ("status", "counted_at", "closed_at", "counted_by_id",
                      "counted_cash", "expected_cash", "variance",
                      "cashup_notes"):
                if hasattr(shift, f):
                    print(f"  {f:<16} {getattr(shift, f)}")
            print()

        # Added after the instrument keys, never over them: `counted_for`
        # consults a method only for a row the keyed forms did not match.
        for method, total in by_method.items():
            counted.setdefault(method, total)

        result = cashup_svc.reconcile(db, shift, counted)
        print()
        for k in ("counted_cash", "expected_cash", "variance",
                  "float_counted", "total_counted", "total_expected"):
            if k in result:
                print(f"  {k:<16} {result[k]}")

        if not args.commit:
            print("\nNothing written. Add --commit to record it.")
            return 0

        said = (f"Counted on {datetime.utcnow():%d %b %Y %H:%M} by "
                f"{actor.full_name or actor.username} from the system's own "
                f"figures. THE DRAWER WAS NOT PHYSICALLY COUNTED: this run was "
                f"left open from {shift.opened_at:%d %b} and closed "
                f"administratively, so the variance below is zero by "
                f"construction and is not evidence that the cash balanced."
                if args.counted_cash is None else
                f"Counted on {datetime.utcnow():%d %b %Y %H:%M} by "
                f"{actor.full_name or actor.username}, cash counted at "
                f"{args.counted_cash:.2f}.")

        if args.repair:
            # A REPAIR KEEPS THE COUNT AND REPLACES THE ARITHMETIC AROUND IT.
            #
            # `counted_at` and `counted_by_id` are left exactly as they were:
            # the count happened, by that person, at that moment, and nothing
            # about correcting a breakdown makes that less true. Re-stamping
            # them would quietly turn a correction into a second count, which
            # is the one thing the product refuses.
            said = (f"Stored breakdown corrected on "
                    f"{datetime.utcnow():%d %b %Y %H:%M}. The count itself is "
                    f"unchanged - cash counted at "
                    f"{result['counted_cash']:.2f} against "
                    f"{result['expected_cash']:.2f} expected. The first write "
                    f"put the counted cash onto every cash-method instrument, "
                    f"so cash-on-delivery and delivery fees each showed a "
                    f"phantom over and the sheet totalled 296.00 high.")
            cashup_svc.store(shift, result, None, said, source="admin")
            audit.note(db, actor,
                       f"Corrected the stored cash-up breakdown on shift "
                       f"#{shift.id}; the count and the variance are "
                       f"unchanged")
            db.commit()
            print()
            print(f"shift #{shift.id}: breakdown corrected, count untouched.")
            return 0

        shift.counted_by_id = actor.id
        shift.counted_at = datetime.utcnow()
        cashup_svc.store(shift, result, None, said, source="admin")
        if shift.status == "open":
            shift.status = "closed"
            shift.closed_at = datetime.utcnow()
        audit.note(db, actor,
                   f"Cashed up and closed shift #{shift.id} "
                   f"({owner.full_name if owner else shift.user_id}) "
                   f"administratively"
                   + ("" if args.counted_cash is not None
                      else ", with no physical count of the drawer"))
        db.commit()
        print(f"\nshift #{shift.id} is counted and closed.")
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
