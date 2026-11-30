"""What the switch has actually refused, and whose refusal it was.

WHY THIS EXISTS. A counter sees one sentence - "Nexus accepted the sign-in but
not the permission to do that. NH263 has to widen what this account may do" -
and that sentence is this system's reading of a bare HTTP 403. It does not say
which call, which funder, which member, how many, or since when, and every one
of those decides whether the answer is a phone call to NH263, a setting on our
side, or a single bad fund code.

`GatewayTransaction` has all of it: the kind of call, the funder, their HTTP
status, our error code, and both bodies. Nothing could read it back.

READ ONLY, BY CONSTRUCTION, like `why.py` beside it. It opens a session,
selects, and prints. There is no write path in this file, because the live
client's pharmacy is read-only and a support lookup is the likeliest reason
anybody points a script at production in a hurry.

UNSCOPED, for the reason `why.py` records: `GatewayTransaction` carries
`TenantMixin`, a script has no current pharmacy, and the scoped answer is
"there are none" against a table holding thousands - a confident wrong answer
that sends the next hour to the wrong place. See `a-probe-must-run-scoped`
for the opposite case: asking the FUNDER anything must be scoped, because an
unscoped ask quotes another pharmacy's AHFoZ number. This asks the database.

NOTHING SECRET IS PRINTED. Not the connection string, not a token, not a
request body in full - the bodies are searched for their own words and only
the funder's sentence is shown. Member numbers are shown because they are the
thing being diagnosed, and they are already on the screen the operator is
looking at.

Usage:
    python -E backend/scripts/switch_refusals.py --live
    python -E backend/scripts/switch_refusals.py --live --days 1
    python -E backend/scripts/switch_refusals.py --live --status 403
    python -E backend/scripts/switch_refusals.py --live --kind eligibility
    python -E backend/scripts/switch_refusals.py --live --show 3   # whole bodies

The hosted database needs `dangerouslyDisableSandbox` - a refused connection
there looks exactly like broken DNS (`the-sandbox-blocks-the-hosted-database`).
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import sys
from collections import Counter
from datetime import datetime, timedelta


def _point_at_the_right_database(live: bool) -> str:
    """Set DATABASE_URL *before* the app is imported, and say which one.

    The app reads DATABASE_URL at import time and builds its engine there, so
    setting it afterwards is a no-op that silently uses the wrong database.
    """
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
    # NEVER the connection string itself: it carries the password, and this
    # output gets pasted into chat. The host says which database answered.
    host = target.split("@")[-1].split("/")[0] if "@" in target else "?"
    return f"the hosted database at {host}"


def _their_words(blob: str) -> str:
    """The funder's own sentence out of a response body, and nothing else.

    Their shape is `{"data": ..., "messages": [{"type","code","description"}]}`
    and the description is the only part worth reading at a glance. A body
    that is not theirs is reported as its first line, truncated, rather than
    dumped - an HTML error page is 4KB of nothing.
    """
    if not blob:
        return ""
    try:
        body = json.loads(blob)
    except (json.JSONDecodeError, TypeError):
        flat = " ".join(str(blob).split())
        return flat[:160]
    if isinstance(body, dict):
        said = []
        for m in (body.get("messages") or []):
            if not isinstance(m, dict):
                continue
            bit = str(m.get("description") or "").strip()
            code = str(m.get("code") or "").strip()
            kind = str(m.get("type") or "").strip()
            if bit:
                said.append(f"[{kind}{'/' + code if code else ''}] {bit}")
        if said:
            return " | ".join(said)[:300]
        for key in ("message", "error", "detail", "error_description"):
            if body.get(key):
                return str(body[key])[:200]
    return " ".join(str(blob).split())[:160]


def _asked_for(blob: str) -> str:
    """The member and fund a request was about, where the body says."""
    try:
        body = json.loads(blob or "")
    except (json.JSONDecodeError, TypeError):
        return ""
    if not isinstance(body, dict):
        return ""
    # Their field names vary by call; take whichever are present.
    bits = []
    for key, label in (("membershipNumber", "member"), ("memberNumber", "member"),
                       ("dependantCode", "suffix"), ("suffix", "suffix"),
                       ("funderCode", "funder"), ("fundCode", "fund"),
                       ("practiceNumber", "practice"), ("ahfozNumber", "ahfoz"),
                       ("testIndicator", "test")):
        got = body.get(key)
        if got not in (None, ""):
            bits.append(f"{label}={got}")
    return " ".join(bits)[:160]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--live", action="store_true",
                    help="against SEED_TARGET_URL rather than DATABASE_URL")
    ap.add_argument("--days", type=int, default=3,
                    help="how far back to look (default 3)")
    ap.add_argument("--status", type=int, default=0,
                    help="only this HTTP status")
    ap.add_argument("--kind", default="", help="eligibility | claim | …")
    ap.add_argument("--limit", type=int, default=40)
    ap.add_argument("--show", type=int, default=0,
                    help="print the whole request and response for the first N")
    ap.add_argument("--queue", action="store_true",
                    help="instead: the document queue itself - how many rows "
                         "are in each state, how often each has been tried, "
                         "and whether any of them is still inside its hour. A "
                         "thousand calls a day can come from a thousand rows "
                         "tried once or from three rows tried all day, and "
                         "those are different faults.")
    ap.add_argument("--answered", type=int, default=0,
                    help="instead: print the first N calls that WORKED. The "
                         "only way to tell a refusal that is about the call "
                         "from one that is about the account is to put it "
                         "beside a call that went through.")
    args = ap.parse_args()

    where = _point_at_the_right_database(args.live)

    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
    from app import tenancy                              # noqa: E402
    from app.database import SessionLocal                # noqa: E402
    from app.models import GatewayTransaction            # noqa: E402

    if args.queue:
        from app.models import SwitchDocument                # noqa: E402
        print(f"reading {where}\n")
        db = SessionLocal()
        try:
            with tenancy.unscoped():
                rows = db.query(SwitchDocument).all()
                if not rows:
                    print("The document queue is empty.")
                    return 0
                states = Counter(str(r.state or "?") for r in rows)
                print(f"{len(rows):,} row(s): "
                      + ", ".join(f"{n} {s}" for s, n in states.most_common()))
                now = datetime.utcnow()
                waiting = [r for r in rows if str(r.state or "") == "waiting"]
                print(f"\n{len(waiting):,} still waiting, "
                      f"{sum(r.attempts or 0 for r in waiting):,} attempt(s) "
                      f"between them:\n")
                for r in sorted(waiting,
                                key=lambda x: -(x.attempts or 0))[:20]:
                    # INSIDE THE HOUR OR PAST IT. The sweep is supposed to
                    # stop at `due_at`; a row past it that is still `waiting`
                    # means the stop did not happen, and that is the whole
                    # difference between a busy queue and a runaway one.
                    if r.due_at:
                        mins = (r.due_at - now).total_seconds() / 60.0
                        when = (f"{mins:,.0f} min left" if mins > 0
                                else f"OUT OF TIME {abs(mins):,.0f} min ago")
                    else:
                        when = "NO due_at AT ALL - nothing will ever stop it"
                    print(f"  #{r.id} {r.claim_number or '-':<20} "
                          f"{r.funder_code or '-':<10} "
                          f"{r.attempts or 0:>5} attempt(s)  {when}")
                    if r.last_error:
                        print(f"        {r.last_error[:150]}")
        finally:
            db.close()
        return 0

    since = datetime.utcnow() - timedelta(days=args.days)
    print(f"reading {where}")
    print(f"gateway calls since {since:%d %b %Y %H:%M} UTC\n")

    db = SessionLocal()
    try:
        with tenancy.unscoped():
            everything = db.query(GatewayTransaction).filter(
                GatewayTransaction.created_at >= since)
            if args.kind:
                everything = everything.filter(
                    GatewayTransaction.kind == args.kind)
            rows = everything.order_by(
                GatewayTransaction.created_at.desc()).all()

            if not rows:
                # SAY WHICH ABSENCE IT IS - `why.py`'s own rule. "Nothing in
                # the window" and "nothing ever" are different answers and
                # send the next hour to different places.
                ever = db.query(GatewayTransaction).count()
                if ever:
                    last = db.query(GatewayTransaction).order_by(
                        GatewayTransaction.created_at.desc()).first()
                    print(f"No gateway calls in the last {args.days} day(s). "
                          f"There are {ever:,} in all, the most recent at "
                          f"{last.created_at:%d %b %Y %H:%M} UTC.")
                else:
                    print("There are no gateway calls recorded here at all, "
                          "so either nothing has been sent or this is not the "
                          "database the counter is working against.")
                return 0

            # WHAT THE WINDOW LOOKS LIKE BEFORE ANY REFUSAL IS READ. A 403 on
            # one call in four hundred is a fund code; a 403 on all of them is
            # the account. The counter cannot tell those apart and this is the
            # first thing that should be on the screen.
            by_status = Counter(int(r.http_status or 0) for r in rows)
            by_kind = Counter(str(r.kind or "?") for r in rows)
            print(f"{len(rows):,} call(s): "
                  + ", ".join(f"{n} {k}" for k, n in by_kind.most_common()))
            print("  by status: "
                  + ", ".join(f"{s or 'none'} × {n}"
                              for s, n in sorted(by_status.items())))
            ok = sum(n for s, n in by_status.items() if 200 <= s < 300)
            print(f"  {ok:,} answered, {len(rows) - ok:,} did not\n")

            # WHICH FUNDERS, ANSWERED AGAINST REFUSED, SIDE BY SIDE.
            #
            # This is the question the counter's sentence cannot answer and
            # the one that decides who to telephone. A funder that answers
            # some calls and refuses others is not an entitlement problem; a
            # funder that has never once answered is. `the-fund-decides-the-
            # verdict-never-guess-it` applies to the verdict, not to this -
            # here the funder is only a label on our own call.
            good_by, bad_by = Counter(), Counter()
            for r in rows:
                who = str(r.funder_id or "(none)")
                if 200 <= int(r.http_status or 0) < 300:
                    good_by[who] += 1
                else:
                    bad_by[who] += 1
            everyone = sorted(set(good_by) | set(bad_by),
                              key=lambda w: -(good_by[w] + bad_by[w]))
            print("  by funder (answered / refused):")
            for who in everyone[:25]:
                never = " - never once answered" if not good_by[who] else ""
                print(f"    {who:<14} {good_by[who]:>4} / {bad_by[who]:<4}{never}")
            print()

            if args.answered:
                good = [r for r in rows if 200 <= int(r.http_status or 0) < 300]
                print(f"{len(good):,} answered. The first {args.answered}:\n")
                for r in good[:args.answered]:
                    print(f"  {r.created_at:%d %b %H:%M:%S}  {r.kind}  "
                          f"funder {r.funder_id or '-'}  {r.duration_ms}ms")
                    print(f"  request:  {(r.request_json or '(empty)')[:900]}")
                    print(f"  response: {(r.response_json or '(empty)')[:600]}")
                    print()
                return 0

            bad = [r for r in rows
                   if not (200 <= int(r.http_status or 0) < 300)]
            if args.status:
                bad = [r for r in bad if int(r.http_status or 0) == args.status]
            if not bad:
                print("Every call in the window was answered. Whatever the "
                      "counter saw is older than this window or was never "
                      "recorded as a gateway call.")
                return 0

            print(f"{len(bad):,} refusal(s), newest first:\n")
            for r in bad[:args.limit]:
                print(f"  {r.created_at:%d %b %H:%M:%S}  HTTP {r.http_status}  "
                      f"{r.kind}  {r.status or '-'}  {r.error_code or '-'}")
                asked = _asked_for(r.request_json or "")
                if asked:
                    print(f"      asked: {asked}")
                words = _their_words(r.response_json or "")
                print(f"      said:  {words or '(no words in the body)'}")
                where_to = (f"funder {r.funder_id}" if r.funder_id else "")
                marks = " ".join(x for x in (
                    where_to,
                    f"switch {r.switch_reference}" if r.switch_reference else "",
                    f"theirs {r.funder_reference}" if r.funder_reference else "",
                    f"{r.duration_ms}ms" if r.duration_ms else "",
                    "FILED AS TEST" if r.filed_as_test else "",
                ) if x)
                if marks:
                    print(f"      {marks}")
                print()

            # THE WHOLE BODY, ONLY WHEN ASKED FOR. A 403 whose body is empty
            # is itself the finding - their gateway refusing before the
            # application ever saw the call - and that is invisible in a
            # summary line.
            for r in bad[:args.show]:
                print("  " + "-" * 66)
                print(f"  {r.created_at:%d %b %H:%M:%S} {r.transaction_id}")
                print(f"  request:  {(r.request_json or '(empty)')[:1200]}")
                print(f"  response: {(r.response_json or '(empty)')[:1200]}")
                print()

            # AND WHETHER IT IS EVERYTHING OR ONE THING. The counter's
            # sentence cannot say; this can.
            if args.status or len({int(r.http_status or 0) for r in bad}) == 1:
                code = args.status or int(bad[0].http_status or 0)
                same = [r for r in rows if int(r.http_status or 0) == code]
                kinds = Counter(str(r.kind or "?") for r in same)
                good_kinds = Counter(str(r.kind or "?") for r in rows
                                     if 200 <= int(r.http_status or 0) < 300)
                print(f"  HTTP {code} hit: "
                      + ", ".join(f"{n} {k}" for k, n in kinds.most_common()))
                print(f"  answered fine: "
                      + (", ".join(f"{n} {k}" for k, n in good_kinds.most_common())
                         or "nothing"))
                only = set(kinds) - set(good_kinds)
                if only and good_kinds:
                    print(f"  Only {', '.join(sorted(only))} is being refused, "
                          f"and other calls on the same credentials are being "
                          f"answered - so the sign-in works and the "
                          f"entitlement for that one call does not.")
                elif not good_kinds:
                    print("  NOTHING is getting through on these credentials "
                          "in this window, which points at the account or the "
                          "environment rather than at any one call.")
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
