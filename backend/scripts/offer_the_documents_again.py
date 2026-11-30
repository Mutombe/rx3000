"""Offer the switch the prescriptions it never took, after the hour ran out.

WHY THIS EXISTS. Between going live and the morning of 30 November 2026,
every supporting document Care Xpress owed a funder was refused - 843
attempts in two days and not one accepted, ever. The cause was the same one
that stopped member lookups that morning: NH263's sign-in was not asking for
a scope their gateway had begun to require. Once it did, lookups answered
immediately.

The documents did not, because nothing re-offers them. `claim_documents.work`
only looks at rows that are `waiting`, and the one-hour window had long since
moved these to `missed`. The files themselves are still held here in full.
`claim_documents.try_again` sends one, and the Claiming screen has a button
for one. There are 322 of them.

WHAT IS BEING SENT IS THE DOCUMENT, NOT THE CLAIM. Nothing is billed twice.
The worst answer is the switch saying there is no such claim to attach it to,
and that answer is itself worth having: their API has no call that reports a
claim's state, so until a document is offered, "did section 7 reverse this
claim" is unanswerable.

SAFE BY DEFAULT. With no `--send` it lists what it would do and sends
nothing. `--limit` is honoured in both modes, and the first real run should
be `--send --limit 1`: if the entitlement is still missing, that is one
refusal to read rather than three hundred, and three hundred futile calls are
how an account gets throttled - which is most of how this went unnoticed for
a fortnight.

SCOPED, ONE PHARMACY AT A TIME. `a-probe-must-run-scoped`: unscoped, the
upload quotes whichever AHFoZ number it finds first, and that is another
pharmacy's. `scheduler.each_pharmacy` is what `claim_documents.run` uses and
is what this uses.

Usage:
    python -E backend/scripts/offer_the_documents_again.py --live
    python -E backend/scripts/offer_the_documents_again.py --live --send --limit 1
    python -E backend/scripts/offer_the_documents_again.py --live --send

The hosted database needs `dangerouslyDisableSandbox`, and the NH263
credentials have to be in the environment - `--pack` loads them without
printing any of them.
"""
from __future__ import annotations

import argparse
import os
import pathlib
import sys
from collections import Counter


def load_pack(path: str) -> int:
    """Put a credential file into the environment, naming none of it."""
    p = pathlib.Path(path).expanduser()
    if not p.exists():
        raise SystemExit(f"no credential pack at {p}")
    seen = 0
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if key.startswith("export "):
            key = key[len("export "):].strip()
        os.environ[key] = value.strip().strip('"').strip("'")
        seen += 1
    return seen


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
    # NEVER the connection string itself: it carries the password.
    host = target.split("@")[-1].split("/")[0] if "@" in target else "?"
    return f"the hosted database at {host}"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--live", action="store_true",
                    help="against SEED_TARGET_URL rather than DATABASE_URL")
    ap.add_argument("--pack", default="",
                    help="a credentials .env to load into the environment")
    ap.add_argument("--send", action="store_true",
                    help="actually offer them. Without this, nothing is sent.")
    ap.add_argument("--limit", type=int, default=0, help="at most this many")
    ap.add_argument("--state", default="missed",
                    help="which rows to offer (default: missed)")
    ap.add_argument("--funder", default="", help="only this funder code")
    ap.add_argument("--newest", action="store_true",
                    help="youngest first. Their section 7 shuts the window "
                         "after an hour and the transaction stops existing, "
                         "so the newest are the ones with any chance - and "
                         "the oldest are the ones that prove nothing.")
    args = ap.parse_args()

    if args.pack:
        print(f"loaded {load_pack(args.pack)} setting(s) from the pack")
    where = _point_at_the_right_database(args.live)

    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
    from app.database import job_session                    # noqa: E402
    from app.models import SwitchDocument                   # noqa: E402
    from app.services import claim_documents, nexus, scheduler   # noqa: E402

    print(f"reading {where}")
    print(f"estate:  {nexus.estate()}  (rehearsal: {nexus.on_rehearsal()})")
    print(f"sending: {'YES' if args.send else 'no - this is a dry run'}\n")

    db = job_session()
    tally = Counter()
    done = 0
    try:
        for pharmacy_id in scheduler.each_pharmacy(db):
            # WITHOUT THE FILES. `SwitchDocument.content` is the prescription
            # itself, and listing three hundred of them pulls every byte
            # across the wire to print a line about each. `try_again` loads
            # the row it is actually sending, with its content, by id.
            from sqlalchemy.orm import defer               # noqa: E402
            rows = (db.query(SwitchDocument)
                    .options(defer(SwitchDocument.content))
                    .filter(SwitchDocument.state == args.state)
                    .order_by(SwitchDocument.id.desc() if args.newest
                              else SwitchDocument.id).all())
            if args.funder:
                rows = [r for r in rows
                        if (r.funder_code or "") == args.funder]
            if not rows:
                continue
            print(f"pharmacy {pharmacy_id}: {len(rows)} {args.state} "
                  f"document(s)")
            for row in rows:
                if args.limit and done >= args.limit:
                    break
                done += 1
                head = (f"  #{row.id} {row.claim_number or '-':<18} "
                        f"{row.funder_code or '-':<8} "
                        f"{row.file_name or '-':<28.28} "
                        f"{row.byte_count or 0:>7} bytes")
                if not args.send:
                    print(head + "   would be offered")
                    tally["would send"] += 1
                    continue
                said = claim_documents.try_again(db, row.id)
                took = bool(said.get("sent"))
                tally["accepted" if took else "refused"] += 1
                print(head + ("   ACCEPTED" if took
                              else f"   refused - {said.get('said', '')[:220]}"))
                # STOP ON A REFUSAL THAT IS ABOUT THE ACCOUNT, not about one
                # claim. Three hundred calls that cannot work is how an
                # account gets throttled, and the throttle is what hid this
                # for a fortnight.
                if (not took and "permission" in str(said.get("said", "")).lower()
                        and tally["accepted"] == 0 and tally["refused"] >= 3):
                    print("\nThree refused in a row on permission and none "
                          "accepted. Stopping rather than asking three "
                          "hundred times. The entitlement is still missing.")
                    return 1
            if args.limit and done >= args.limit:
                break
    finally:
        db.close()

    print("\n" + ", ".join(f"{n} {k}" for k, n in tally.most_common()))
    if args.send and tally["accepted"]:
        print(f"{tally['accepted']} prescription(s) are now with their "
              f"funder that were not before.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
