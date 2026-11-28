"""Put a day's takings into the drawer of the person who actually took them.

    python move_the_takings.py --day 2026-11-28 --from 98 --to 100 \\
                               --at "2026-11-28 06:56:41" --close-from
    ...and then the same line with --apply.

Nothing is written without `--apply`. Same contract as `import_remote.py`: the
target comes from `SEED_TARGET_URL` in backend/.env, read before `app.config`
is imported.

WHY THIS EXISTS, AND WHY IT IS NOT ONE UPDATE STATEMENT.

A till attaches a sale to whichever drawer is open on that till, not to the
drawer of the person signed in. So when somebody serves a whole morning
without opening their own shift, every sale they settle counts into a
colleague's drawer - at Chinamano on 28 November, 285.50 across 32 sales, all
of it taken by one person and all of it counted to another.

Closing one shift and opening another FIXES NOTHING ON ITS OWN, which is the
trap this file exists to avoid falling into: the sales already carry the old
`shift_id` and keep carrying it. The figures only move if the rows move.

And the rows are in three places, because a sale has one drawer but a part
payment is collected twice - see `cashup._tenders_of_this_drawer`:

  * `sales.shift_id`         - what the takings total reads
  * `sale_tenders.shift_id`  - what the cash-up COLUMNS read, and it WINS
                               where it is set, so moving only the sale moves
                               the total and leaves the columns behind, and
                               the two screens about one drawer disagree
  * `account_payments.shift_id` - money taken against an account

Moving one and not the others is worse than moving none, because a drawer
that is wrong in one place is obviously wrong and a drawer that is wrong in
two places that disagree is an argument.
"""
from __future__ import annotations

import os
import pathlib
import sys


def _target() -> str:
    env = pathlib.Path(__file__).with_name(".env")
    if not env.exists():
        sys.exit("backend/.env not found; nothing to read the target from.")
    for line in env.read_text(encoding="utf-8").splitlines():
        if line.startswith("SEED_TARGET_URL="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("SEED_TARGET_URL is not in backend/.env.")


os.environ["DATABASE_URL"] = _target()

from sqlalchemy import text                                   # noqa: E402

from app.database import SessionLocal                         # noqa: E402
from app import models as m                                   # noqa: E402,F401
from app.tenancy import unscoped                              # noqa: E402


def arg(name: str, fallback: str = "") -> str:
    for i, a in enumerate(sys.argv):
        if a == name and i + 1 < len(sys.argv):
            return sys.argv[i + 1]
    return fallback


def money(x) -> str:
    return f"{float(x or 0):,.2f}"


def main() -> int:
    day = arg("--day")
    src = arg("--from")
    dst = arg("--to")
    at = arg("--at")
    apply_it = "--apply" in sys.argv
    close_src = "--close-from" in sys.argv
    if not (day and src and dst and at):
        sys.exit(__doc__)
    src, dst = int(src), int(dst)

    with SessionLocal() as db, unscoped():
        shifts = {r["id"]: r for r in db.execute(text("""
            SELECT sh.id, sh.user_id, sh.status, sh.till_no, sh.opened_at,
                   sh.closed_at, sh.pharmacy_id, u.full_name
              FROM shifts sh LEFT JOIN users u ON u.id = sh.user_id
             WHERE sh.id IN (:a, :b)"""),
            {"a": src, "b": dst}).mappings()}
        for which in (src, dst):
            if which not in shifts:
                sys.exit(f"shift {which} does not exist.")
        if shifts[src]["pharmacy_id"] != shifts[dst]["pharmacy_id"]:
            sys.exit("those two drawers are at different branches; refusing.")

        print(f"\nfrom  #{src}  {shifts[src]['full_name']}  "
              f"till {shifts[src]['till_no'] or '-'}  "
              f"{shifts[src]['status']}  opened {shifts[src]['opened_at']}")
        print(f"to    #{dst}  {shifts[dst]['full_name']}  "
              f"till {shifts[dst]['till_no'] or '-'}  "
              f"{shifts[dst]['status']}  opened {shifts[dst]['opened_at']}")

        # ONLY what the receiving person actually settled, and only on the
        # named day. A blanket move by shift would also carry sales somebody
        # else took at that till, which is the same mistake in the other
        # direction.
        taker = shifts[dst]["user_id"]
        rows = db.execute(text("""
            SELECT s.id, s.sale_number, s.created_at, s.total, s.status,
                   s.settled_by_id, s.cashier_id
              FROM sales s
             WHERE s.shift_id = :src
               AND s.created_at::date = :day
               AND s.created_at >= :at
               AND s.settled_by_id = :taker
             ORDER BY s.created_at"""),
            {"src": src, "day": day, "at": at, "taker": taker}).mappings().all()

        if not rows:
            print(f"\nNothing on #{src} for {day} from {at} was settled by "
                  f"{shifts[dst]['full_name']}. Nothing to move.")
            return 0

        ids = [r["id"] for r in rows]
        total = sum(float(r["total"] or 0) for r in rows)
        print(f"\n{len(rows)} sale(s), {money(total)}, "
              f"{rows[0]['created_at']} to {rows[-1]['created_at']}")

        tenders = db.execute(text("""
            SELECT count(*) AS n, coalesce(sum(amount), 0) AS amt
              FROM sale_tenders
             WHERE sale_id = ANY(:ids) AND (shift_id = :src OR shift_id IS NULL)
            """), {"ids": ids, "src": src}).mappings().first()
        pays = db.execute(text("""
            SELECT count(*) AS n, coalesce(sum(amount), 0) AS amt
              FROM account_payments
             WHERE shift_id = :src AND taken_at::date = :day
               AND taken_at >= :at"""),
            {"src": src, "day": day, "at": at}).mappings().first()

        print(f"   {tenders['n']} tender row(s), {money(tenders['amt'])}")
        print(f"   {pays['n']} account payment(s), {money(pays['amt'])}")

        # What is NOT being moved, said out loud. A correction that quietly
        # leaves rows behind is how the next person finds a second problem.
        left = db.execute(text("""
            SELECT count(*) AS n, coalesce(sum(total), 0) AS amt
              FROM sales
             WHERE created_at::date = :day
               AND pharmacy_id = :ph
               AND (shift_id IS DISTINCT FROM :src OR created_at < :at
                    OR settled_by_id IS DISTINCT FROM :taker)"""),
            {"day": day, "ph": shifts[src]["pharmacy_id"], "src": src,
             "at": at, "taker": taker}).mappings().first()
        print(f"\n   staying where they are: {left['n']} sale(s), "
              f"{money(left['amt'])}")

        if not apply_it:
            print(f"\nDRY RUN. Nothing was written. Add --apply to do it.")
            return 0

        db.execute(text("UPDATE sales SET shift_id = :dst "
                        "WHERE id = ANY(:ids)"), {"dst": dst, "ids": ids})
        db.execute(text("UPDATE sale_tenders SET shift_id = :dst "
                        "WHERE sale_id = ANY(:ids) "
                        "  AND (shift_id = :src OR shift_id IS NULL)"),
                   {"dst": dst, "src": src, "ids": ids})
        db.execute(text("UPDATE account_payments SET shift_id = :dst "
                        "WHERE shift_id = :src AND taken_at::date = :day "
                        "  AND taken_at >= :at"),
                   {"dst": dst, "src": src, "day": day, "at": at})

        # The receiving drawer starts when the money started, and names the
        # till it was taken at - without a till number the next sale lands on
        # somebody else's drawer all over again.
        db.execute(text("""
            UPDATE shifts SET opened_at = :at,
                              till_no = COALESCE(NULLIF(till_no, ''), :till)
             WHERE id = :dst"""),
            {"at": at, "dst": dst,
             "till": shifts[src]["till_no"] or "1"})

        if close_src:
            db.execute(text("""
                UPDATE shifts SET status = 'closed', closed_at = :at
                 WHERE id = :src"""), {"at": at, "src": src})

        db.commit()          # job_session and friends do NOT commit for you
        print(f"\nmoved {len(rows)} sale(s), {money(total)}, "
              f"from #{src} to #{dst}.")
        if close_src:
            print(f"closed #{src} at {at}.")
        print(f"#{dst} now opens at {at}.")

        back = db.execute(text("""
            SELECT count(*) AS n, coalesce(sum(total), 0) AS amt
              FROM sales WHERE shift_id = :dst
                AND status NOT IN ('void', 'credited')"""),
            {"dst": dst}).mappings().first()
        gone = db.execute(text("""
            SELECT count(*) AS n, coalesce(sum(total), 0) AS amt
              FROM sales WHERE shift_id = :src
                AND status NOT IN ('void', 'credited')"""),
            {"src": src}).mappings().first()
        print(f"\nread back: #{dst} holds {back['n']} sale(s), "
              f"{money(back['amt'])}; #{src} holds {gone['n']}, "
              f"{money(gone['amt'])}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
