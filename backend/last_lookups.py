"""What the switch was actually asked, and what it actually answered.

    cd backend
    python -E last_lookups.py                      # the last 20, every shop
    python -E last_lookups.py --member 14305110    # one card's enquiries
    python -E last_lookups.py --kind eligibility --count 40

ASKED FOR DIRECTLY: "check the latest lookup in Chinamano". There was no way
to do that. Everything this product knows about a lookup is in
`gateway_transactions`, and nothing read it back except the screens that
raised it - so "did a lookup even happen for this patient" was a question
answerable only by guessing from the patient's record.

WHAT IT IS FOR. A member enquiry fails in two quite different ways and the
patient's record looks identical afterwards:

  * OURS. Nothing was sent - no administrator could be worked out, no AHFoZ
    number on file, no fund code. There is no transaction at all, or one
    marked NOT_SENT. Nobody at NH263 has heard of the problem.
  * THEIRS. It was sent and refused, and their reason is in the reply.

Telling those apart is the whole of knowing what to fix, and it is recorded
in `a-refusal-is-theirs-or-ours-and-the-log-says-which`: NOT_SENT/NOT_ROUTED
is ours, an http_status with their transaction number is theirs.

READS ONLY.
"""
from __future__ import annotations

import datetime as _dt
import json
import os
import pathlib
import sys


def _target() -> str:
    env = pathlib.Path(__file__).resolve().parent / ".env"
    if not env.exists():
        sys.exit("backend/.env not found; nothing to read the target from.")
    for line in env.read_text(encoding="utf-8").splitlines():
        if line.startswith("SEED_TARGET_URL="):
            url = line.split("=", 1)[1].strip()
            if url:
                return url
    sys.exit("SEED_TARGET_URL is not set in backend/.env.")


os.environ["DATABASE_URL"] = _target()

from app import models as m, tenancy                           # noqa: E402
from app.database import SessionLocal                          # noqa: E402


def _short(value, width: int = 110) -> str:
    text = " ".join(str(value or "").split())
    return text[:width] + ("…" if len(text) > width else "")


def _find(blob, *keys):
    """Pull a key out of a request or reply however it was stored."""
    if blob is None:
        return ""
    if isinstance(blob, (str, bytes)):
        try:
            blob = json.loads(blob)
        except Exception:                                      # noqa: BLE001
            return ""
    found = []

    def walk(node):
        if isinstance(node, dict):
            for k, v in node.items():
                if k in keys and v not in (None, "", []):
                    found.append(v)
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)
    walk(blob)
    return found[0] if found else ""


def main(argv: list[str]) -> int:
    def after(flag: str, fallback: str = "") -> str:
        if flag in argv:
            try:
                return argv[argv.index(flag) + 1]
            except IndexError:
                pass
        return fallback

    member = after("--member")
    kind = after("--kind")
    try:
        count = int(after("--count", "20"))
    except ValueError:
        count = 20

    # WHICH CREDENTIALS THIS IS RUNNING UNDER, AND HOW FRESH THE ROWS ARE.
    #
    # Not because the two packs show different rows - they do not, which
    # was tested - but because an hour went into believing they might.
    # Enquiries were demonstrably going out and taking sixty-one seconds
    # while this printed the same newest row each time, and the conclusion
    # drawn was that something was answering lookups without asking
    # anybody. The dull truth: the reads had run before those rows
    # existed. A log reader that does not say WHEN it looked lets its own
    # staleness read as a finding about the system.
    print("Reading as "
          + ("PRODUCTION" if "--prd" in argv else "REHEARSAL")
          + ", at " + _dt.datetime.now(_dt.timezone.utc).strftime("%H:%M:%S") + " UTC. "
          + "A row written after this moment is not below.")
    print()

    db = SessionLocal()
    try:
        T = m.GatewayTransaction
        shops = [(s.id, s.name) for s in
                 db.query(m.Pharmacy).order_by(m.Pharmacy.id).all()]
        names = {i: n for i, n in shops}

        seen = []
        for shop_id, shop_name in shops:
            tenancy.set_current_pharmacy(shop_id)
            q = db.query(T)
            if kind and hasattr(T, "kind"):
                q = q.filter(T.kind == kind)
            for row in q.order_by(T.id.desc()).limit(count * 2).all():
                seen.append((shop_id, row))

        seen.sort(key=lambda pair: pair[1].id, reverse=True)

        shown = 0
        for shop_id, row in seen:
            # THE KEYS THIS PRODUCT ACTUALLY STORES, read off a real row.
            # `request_json` holds OUR shape on the way in - member.
            # policy_number, provider.ahfoz_number, expect.first_name - and
            # not the wire payload, so the NH263 field names find nothing.
            # Guessing them printed "(none in request)" against every row
            # and an invented accusation underneath it: a report that reads
            # as a finding about the data when it is a fault in the reader.
            number = _find(row.request_json, "policy_number",
                           "membershipNumber", "memberNumber")
            if member and str(number).strip() != member:
                continue
            suffix = _find(row.request_json, "dependent_code", "memberSuffix")
            # `funder_code`/`fund_code` FIRST: the wire names were what
            # this looked for originally and they are never in this column -
            # the stored shape is ours, not NH263's. `gateway.eligibility`
            # now writes the pair it actually sent under `wire`.
            funder = _find(row.request_json, "funder_code", "funderCode")
            fund = _find(row.request_json, "fund_code", "fundCode")
            said = (_find(row.response_json, "message", "errorMessage",
                          "responseMessage", "statusMessage")
                    or _find(row.response_json, "status", "responseCode"))

            print(f"#{row.id}  {getattr(row, 'created_at', '')}  "
                  f"{names.get(shop_id, shop_id)}")
            print(f"    {getattr(row, 'kind', '?')}  "
                  f"status={getattr(row, 'status', '?')}  "
                  f"http={getattr(row, 'http_status', '') or '-'}  "
                  f"err={getattr(row, 'error_code', '') or '-'}  "
                  f"ref={getattr(row, 'switch_reference', '') or '-'}  "
                  f"{getattr(row, 'duration_ms', '') or '-'}ms")
            want = " ".join(str(x) for x in
                            (_find(row.request_json, "first_name"),
                             _find(row.request_json, "last_name")) if x)
            print(f"    asked: membership {number or '(not recorded)'}"
                  f"  suffix {suffix or '(none)'}"
                  f"  ahfoz {_find(row.request_json, 'ahfoz_number') or '-'}")
            # WHICH IDENTIFIER WENT, which is how two calls under one
            # dependant code are told apart: a code sweep and a hunt for
            # the right fund look identical without it.
            if funder or fund:
                print(f"    under: funder {funder or '-'}   fund {fund or '-'}")
            if want:
                # Ours, never theirs: the name is not sent to NH263 - the
                # request carries `"firstName": None` - it is what we match
                # their answer against to know which beneficiary is which.
                print(f"    expected the person to be: {want}")
            if said:
                print(f"    said:  {_short(said)}")
            # THE WHOLE REPLY, WHEN ASKED FOR. A one-line summary of a reply
            # is how "ELIGIBLE" got read as success while the screen showed a
            # failure: the verdict and the ROSTER are different parts of the
            # same answer, and only the roster says who the card belongs to.
            if "--full" in argv:
                blob = row.response_json
                if isinstance(blob, (str, bytes)):
                    try:
                        blob = json.loads(blob)
                    except Exception:                          # noqa: BLE001
                        pass
                print("    reply:")
                for piece in json.dumps(blob, indent=2,
                                        default=str).splitlines():
                    print(f"      {piece}")
            # OURS OR THEIRS, said in words rather than left to be read off a
            # status nobody remembers the meaning of.
            status = str(getattr(row, "status", "") or "").upper()
            if status in ("NOT_SENT", "NOT_ROUTED"):
                print("    -> OURS. This never left the building, so NH263 "
                      "has no record of it.")
            elif getattr(row, "switch_reference", ""):
                print("    -> THEIRS. They received it and answered.")
            print()
            shown += 1
            if shown >= count:
                break

        if not shown:
            print("No gateway transactions match"
                  + (f" membership {member}" if member else "")
                  + (f" of kind {kind}" if kind else "") + ".")
            if member:
                print("\nThat is itself the answer: NOTHING WAS EVER SENT "
                      "for that card. The fault is on our side - no "
                      "administrator worked out, or nothing asked at all - "
                      "and NH263 has never heard of it.")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
