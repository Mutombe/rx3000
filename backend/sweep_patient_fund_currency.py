"""Point patients at the fund their own scheme row links.

    python -E sweep_patient_fund_currency.py [--write]

THE FAULT. `patients.funder_fund_code` is the fund the funder's platform
named for a membership, and `claim_switch.route_in` and
`currency.for_a_patient` both prefer it above the scheme row's own links.
Where it names a fund in a DIFFERENT CURRENCY from the scheme the patient
is on, every claim for them is denominated in the wrong money - which is
how a 770 ZiG allowance came to be read as 770 US dollars against a 30.00
sale, flooring the patient's shortfall to nothing.

WHAT IT CHANGES, AND ONLY THIS. A patient whose scheme row links EXACTLY
ONE fund, where that patient currently points at a fund in another
currency, is pointed at their scheme's fund instead. Nothing else.

WHAT IT REFUSES TO TOUCH:
  * a scheme linking no fund - there is nothing to point at, and guessing
    one is the fault this is cleaning up;
  * a scheme linking more than one - there is a real choice and this is not
    the thing that can make it;
  * a patient whose fund already agrees with their scheme's currency.

Nothing is written without --write.
"""
from __future__ import annotations

import io
import os
import sys
from collections import defaultdict


def _target() -> str:
    here = os.path.dirname(os.path.abspath(__file__))
    for line in io.open(os.path.join(here, ".env"), encoding="utf-8",
                        newline=""):
        if line.startswith("SEED_TARGET_URL="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("SEED_TARGET_URL is not in backend/.env")


def main() -> int:
    write = "--write" in sys.argv
    pharmacy = int(next((a.split("=")[1] for a in sys.argv
                         if a.startswith("--pharmacy=")), "5"))
    os.environ["DATABASE_URL"] = _target()
    os.environ.setdefault("DB_CONNECT_TIMEOUT", "45")

    import sqlalchemy as sa
    from app import tenancy
    from app.database import SessionLocal

    db = SessionLocal()
    #: STAMPED. A bare session writes rows with no pharmacy on them, which
    #: are then invisible to every scoped query - that mistake cost an
    #: afternoon on 16 December 2026 and is not repeated here.
    tenancy.stamp(db)
    tenancy.set_current_pharmacy(pharmacy)

    rows = db.execute(sa.text("""
        select p.id, p.funder_fund_code, a.id aid_id, a.name aid,
               a.currency_code row_ccy, f.currency_code fund_ccy
          from patients p
          join medical_aids a on a.id = p.medical_aid_id
          join funders f on f.switch_fund_code = p.funder_fund_code
         where p.pharmacy_id = :ph
           and coalesce(p.funder_fund_code,'') <> ''
           and upper(coalesce(f.currency_code,''))
               <> upper(coalesce(a.currency_code,''))
        """), {"ph": pharmacy}).mappings().all()
    print(f"{len(rows)} patient(s) point at a fund in another currency "
          f"from their scheme row.\n")

    # The funds each scheme links, counted once rather than per patient.
    links: dict[int, list[tuple[str, str]]] = defaultdict(list)
    for r in db.execute(sa.text("""
            select medical_aid_id, switch_fund_code, currency_code
              from funders
             where active and coalesce(switch_fund_code,'') <> ''
            """)).all():
        links[r.medical_aid_id].append((r.switch_fund_code, r.currency_code))

    moves: list[tuple[int, str, str]] = []
    skipped: dict[str, list[str]] = defaultdict(list)
    for r in rows:
        theirs = links.get(r["aid_id"], [])
        if len(theirs) == 1:
            code, ccy = theirs[0]
            if code == r["funder_fund_code"]:
                skipped["already their scheme's fund"].append(r["aid"])
                continue
            moves.append((r["id"], r["funder_fund_code"], code))
        elif not theirs:
            skipped["the scheme links no fund at all"].append(r["aid"])
        else:
            skipped[f"the scheme links {len(theirs)} funds - a real choice"
                    ].append(r["aid"])

    by_scheme: dict[str, int] = defaultdict(int)
    for r in rows:
        theirs = links.get(r["aid_id"], [])
        if len(theirs) == 1 and theirs[0][0] != r["funder_fund_code"]:
            by_scheme[f"{r['aid']} ({r['row_ccy']}): "
                      f"{r['funder_fund_code']} ({r['fund_ccy']}) "
                      f"-> {theirs[0][0]} ({theirs[0][1]})"] += 1
    print("TO MOVE")
    for said, n in sorted(by_scheme.items(), key=lambda x: -x[1]):
        print(f"   {n:>4}  {said}")
    print(f"\n   {len(moves)} patient(s) in all")

    if skipped:
        print("\nLEFT ALONE")
        for why, who in skipped.items():
            names = sorted(set(who))
            print(f"   {len(who):>4}  {why}")
            for name in names[:4]:
                print(f"         {name}")
            if len(names) > 4:
                print(f"         and {len(names) - 4} more scheme(s)")

    if not write:
        print("\nNothing written. Pass --write to do it.")
        return 0

    # WRITTEN DOWN BEFORE IT IS WRITTEN. 155 patient records is not a
    # change anybody reconstructs from memory, and the undo is this file
    # read back - so it is saved first and the commit only happens if it
    # saved.
    import csv
    from datetime import datetime
    undo = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        f"fund-sweep-{datetime.now():%Y%m%d-%H%M%S}.csv")
    with io.open(undo, "w", encoding="utf-8", newline="") as handle:
        out = csv.writer(handle)
        out.writerow(["patient_id", "was", "now"])
        out.writerows(moves)
    print(f"\nbefore/after written to {undo}")

    for patient_id, _was, now in moves:
        db.execute(sa.text(
            "update patients set funder_fund_code = :c where id = :i"),
            {"c": now, "i": patient_id})
    db.commit()
    print(f"moved {len(moves)} patient(s) onto their scheme's own fund.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
