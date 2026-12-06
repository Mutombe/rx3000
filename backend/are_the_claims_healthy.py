"""Are claims getting through, and how long are they taking.

    cd backend
    python -E are_the_claims_healthy.py                 # the last 14 days
    python -E are_the_claims_healthy.py --days 60
    python -E are_the_claims_healthy.py --days 60 --kind eligibility

ASKED FOR DIRECTLY: "try a claim in production and make sure its working and
fast". On NH263's production estate THERE IS NO SUCH THING AS A TEST CLAIM -
`testIndicator=Y` is rejected outright - so a claim raised to prove the path
works is a real claim, against a real membership, at a real medical aid, under
CareXpress's own practice number. It bills somebody.

The claims that have ALREADY been raised answer the same question and cost
nobody anything. `last_lookups.py` prints them one at a time; this one counts
them, so "working" and "fast" become figures instead of an impression:

  * how many got through, and how many did not;
  * whose fault the ones that did not were - NOT_SENT and NOT_ROUTED are ours
    and nobody at NH263 has heard of the problem; an http_status with their
    transaction number is theirs (`a-refusal-is-theirs-or-ours`);
  * the time they took, as a median and the slow tail, because an average
    hides the one that kept a patient at the counter.

A MEMO HIT WRITES A ROW WITH NO DURATION, which shows as `-ms`. Those are
counted separately rather than averaged in as nought, which would make the
whole switch look twice as fast as it is.

READS ONLY. It raises nothing and sends nothing to NH263.
"""
from __future__ import annotations

import argparse
import os
import pathlib
import statistics
import sys
from collections import Counter
from datetime import datetime, timedelta


def _target() -> str:
    env = pathlib.Path(__file__).with_name(".env")
    if not env.exists():
        sys.exit("backend/.env not found; nothing to read the target from.")
    for line in env.read_text(encoding="utf-8").splitlines():
        if line.startswith("SEED_TARGET_URL="):
            url = line.split("=", 1)[1].strip()
            if url:
                return url
    sys.exit("SEED_TARGET_URL is not set in backend/.env.")


parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
parser.add_argument("--days", type=int, default=14)
parser.add_argument("--kind", default="claim",
                    help="claim, eligibility, reversal, biometric, document…")
parser.add_argument("--local", action="store_true",
                    help="run against backend/rx3000.db instead of the hosted database")
args = parser.parse_args()

if not args.local:
    os.environ["DATABASE_URL"] = _target()
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from app.database import SessionLocal                            # noqa: E402
from app import models as m                                      # noqa: E402
from app.tenancy import unscoped                                 # noqa: E402

SINCE = datetime.utcnow() - timedelta(days=args.days)

#: Ours, in the sense that nothing reached them. Everything else they answered.
OURS = {"NOT_SENT", "NOT_ROUTED"}


def ms(row) -> int | None:
    for field in ("duration_ms", "elapsed_ms", "took_ms", "latency_ms"):
        got = getattr(row, field, None)
        if got is not None:
            return int(got)
    return None


db = SessionLocal()
with unscoped():
    rows = (db.query(m.GatewayTransaction)
            .filter(m.GatewayTransaction.kind == args.kind,
                    m.GatewayTransaction.created_at >= SINCE)
            .order_by(m.GatewayTransaction.created_at).all())

    print(f"{args.kind}s in the last {args.days} day(s): {len(rows):,}")
    if not rows:
        print("\nNothing to read. Either none have been raised, or the window "
              "is too short.")
        db.close()
        sys.exit(0)

    first, last = rows[0].created_at, rows[-1].created_at
    print(f"from {first:%d %b %H:%M} to {last:%d %b %H:%M} UTC")
    stale = (datetime.utcnow() - last).total_seconds() / 3600
    if stale > 24:
        print(f"  the most recent is {stale / 24:.1f} day(s) old, so nothing "
              "below says anything about today")

    # WHO ANSWERED WHAT.
    theirs = [r for r in rows if (r.status or "") not in OURS]
    ours = [r for r in rows if (r.status or "") in OURS]
    print(f"\nreached NH263 and were answered   {len(theirs):,}")
    print(f"never left this building           {len(ours):,}"
          + ("   <- ours to fix" if ours else ""))

    print("\n  what they said")
    for status, n in Counter((r.status or "?") for r in rows).most_common():
        whose = "ours" if status in OURS else "theirs"
        print(f"    {status:<22} {n:>6,}   {whose}")

    # HOW LONG THEY TOOK. Memo hits carry no duration and are not nought.
    timed = [t for t in (ms(r) for r in theirs) if t is not None and t > 0]
    memo = len(theirs) - len(timed)
    if timed:
        timed.sort()
        def at(p: float) -> int:
            return timed[min(len(timed) - 1, int(len(timed) * p))]
        print(f"\n  how long they took ({len(timed):,} timed"
              + (f", {memo:,} answered from memory" if memo else "") + ")")
        print(f"    median            {statistics.median(timed):>8,.0f} ms")
        print(f"    mean              {statistics.fmean(timed):>8,.0f} ms")
        print(f"    slowest 1 in 10   {at(0.90):>8,} ms")
        print(f"    slowest 1 in 20   {at(0.95):>8,} ms")
        print(f"    worst             {timed[-1]:>8,} ms")
        over = [t for t in timed if t > 10000]
        if over:
            print(f"    {len(over):,} took over ten seconds, which is a patient "
                  "standing at a counter")

    got_through = sum(1 for r in theirs
                      if (r.status or "").upper() in
                      {"APPROVED", "PARTIAL", "PAID", "ACCEPTED", "SUCCESS"})
    print(f"\n  {got_through:,} of {len(rows):,} were settled or part-settled "
          f"by the funder ({got_through / len(rows):.0%}).")
    if ours:
        print(f"  {len(ours):,} never reached them. Those are ours, and "
              "`why_remote.py` names each one.")
db.close()
