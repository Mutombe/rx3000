"""How many unmatched remittance lines a rule change would actually settle.

READ ONLY. It measures a proposed matching rule against the lines that are
sitting unmatched right now, and prints what each rule WOULD catch - before
the rule is written into the matcher.

    python recon_gap_remote.py                 # CareXpress, pharmacy 5
    python recon_gap_remote.py --pharmacy 13
    python recon_gap_remote.py --show 20       # print example pairings

Same contract as `import_remote.py`: the target comes from `SEED_TARGET_URL`
in backend/.env, read before `app.config` is imported.

WHY MEASURE FIRST.

Every rung of `era._match_line` is a judgement that two records describe one
dispensing, and a wrong one marks somebody else's claim settled - which takes
real money off a real patient's balance. So a new rung has to earn its place
with a count, and the count has to come from the lines that are actually
stuck, not from a sample somebody chose.

It also prints the AMBIGUOUS count beside the settled one, because a rule
that would match 400 lines and be unable to choose on 300 of them is not a
rule that settles 400.
"""
from __future__ import annotations

import os
import pathlib
import re
import sys
from collections import defaultdict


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
from app.services.nexus_member import split_membership        # noqa: E402

SPACE = re.compile(r"\s+")


def bare(number: str) -> str:
    """A membership number with its formatting taken off, nothing else."""
    return SPACE.sub("", (number or "")).lower()


def stem(number: str) -> str:
    """The membership number with any dependant code taken off the end.

    The SAME splitter the funder lookup uses - `nexus_member.split_membership`
    - and not a second copy of the rule, because a second copy is how a
    lookup comes to find a patient whose claim is then refused.
    """
    policy, _suffix = split_membership((number or "").strip())
    return bare(policy)


def arg(name: str, fallback: str = "") -> str:
    for i, a in enumerate(sys.argv):
        if a == name and i + 1 < len(sys.argv):
            return sys.argv[i + 1]
    return fallback


def main() -> int:
    ph = int(arg("--pharmacy", "5"))
    show = int(arg("--show", "0"))

    with SessionLocal() as db, unscoped():
        if ph == 0:
            # WHERE THE DATA ACTUALLY IS, before measuring a rule against it.
            # A matcher can only be judged on lines that exist.
            for row in db.execute(text("""
                SELECT ph.id, ph.name,
                  (SELECT count(*) FROM claims c WHERE c.pharmacy_id = ph.id)
                    AS claims,
                  (SELECT count(*) FROM remittances r
                    WHERE r.pharmacy_id = ph.id) AS advices,
                  (SELECT count(*) FROM remittance_lines rl
                    WHERE rl.pharmacy_id = ph.id) AS lines,
                  (SELECT count(*) FROM remittance_lines rl
                    WHERE rl.pharmacy_id = ph.id AND rl.claim_id IS NULL)
                    AS unmatched
                  FROM pharmacies ph ORDER BY ph.id""")).mappings():
                print(f"   {row['id']:<4}{(row['name'] or '')[:28]:<30}"
                      f"{row['claims']:>8} claims{row['advices']:>6} advice(s)"
                      f"{row['lines']:>8} line(s){row['unmatched']:>8} unmatched")
            return 0
        lines = db.execute(text("""
            SELECT rl.id, rl.policy_number, rl.member_name, rl.service_date,
                   rl.amount_paid, rl.claim_reference, r.funder_id
              FROM remittance_lines rl
              JOIN remittances r ON r.id = rl.remittance_id
             WHERE rl.claim_id IS NULL AND rl.pharmacy_id = :ph"""),
            {"ph": ph}).mappings().all()
        claims = db.execute(text("""
            SELECT c.id, c.claim_number, c.status, c.amount_claimed,
                   c.created_at::date AS on_day, p.medical_aid_number,
                   p.last_name
              FROM claims c
              JOIN patients p ON p.id = c.patient_id
             WHERE c.pharmacy_id = :ph
               AND c.status NOT IN ('reversed', 'rejected')"""),
            {"ph": ph}).mappings().all()

        print(f"\npharmacy {ph}: {len(lines):,} unmatched remittance line(s) "
              f"against {len(claims):,} live claim(s)")
        if not lines or not claims:
            return 0

        # Indexed once, both ways, because asking the database per line is
        # the difference between seconds and an afternoon.
        by_raw: dict[tuple, list] = defaultdict(list)
        by_stem: dict[tuple, list] = defaultdict(list)
        for c in claims:
            num = c["medical_aid_number"] or ""
            if not num or not c["on_day"]:
                continue
            by_raw[(bare(num), c["on_day"])].append(c)
            by_stem[(stem(num), c["on_day"])].append(c)

        settles, ambiguous, examples = 0, 0, []
        already = 0
        carried = 0
        for ln in lines:
            pol, served = ln["policy_number"] or "", ln["service_date"]
            if not pol or not served:
                continue
            if bare(pol) != stem(pol):
                carried += 1
            # Would the rule as it stands today find it?
            if len(by_raw.get((bare(pol), served), ())) == 1:
                already += 1
                continue
            hits = by_stem.get((stem(pol), served), ())
            if len(hits) == 1:
                settles += 1
                if len(examples) < show:
                    examples.append((ln, hits[0]))
            elif len(hits) > 1:
                ambiguous += 1

        print(f"\n   {carried:,} of the unmatched lines quote a number with a "
              f"dependant code on it")
        print(f"   {already:,} already match on the number exactly as written")
        print(f"\n   IGNORING THE DEPENDANT CODE ON BOTH SIDES would settle "
              f"{settles:,} more,")
        print(f"   and find {ambiguous:,} where more than one claim fits - "
              f"which stay for a person.")

        for ln, c in examples:
            print(f"\n      line {ln['id']}  {ln['policy_number']!r} "
                  f"{ln['service_date']}  paid {ln['amount_paid']}")
            print(f"      claim {c['claim_number']}  "
                  f"{c['medical_aid_number']!r}  claimed {c['amount_claimed']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
