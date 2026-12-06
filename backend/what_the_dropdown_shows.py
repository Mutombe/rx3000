"""Exactly what the medical aid dropdown offers, and what it ought to.

    cd backend
    python -E what_the_dropdown_shows.py            # the local register
    python -E what_the_dropdown_shows.py --prd      # production

WHY IT EXISTS. Twice now a medical aid picker has been reported as showing
funder rows - "FMH ZWL MANUAL", "CIMAS USD BIOMETRIC" - when the code that
builds it groups by society and the local register groups perfectly. The
difference is data, not code, and there was no way to see one estate's
grouping without a screenshot of it.

    "I DONT THINK WE EVEN BE SEEING THE USD, ZIG bla bla in the drop down,
     we just want to see ALLIANCE, FIRST MUTUAL, etc fullstop, everything
     else gets abstracted"

WHAT IT COMPARES AGAINST. NH263's own funder list groups all 61 funds under
16 ADMINISTRATORS, and an administrator is precisely "the main medical aid":
every fund they run shares their funder code, and that code is what answers
a membership enquiry. So the register is the authority on this grouping and
our `society` column is a copy of it that can drift. This prints both.

READS ONLY. It writes nothing anywhere.
"""
from __future__ import annotations

import os
import pathlib
import sys

_PRD = pathlib.Path.home() / ".rx5000" / "secrets.prd.env"

if "--prd" in sys.argv:
    if not _PRD.exists():
        sys.exit(f"{_PRD} not found.")
    for line in _PRD.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ[key.strip()] = value.strip().strip("'\"")


def _target() -> str:
    env = pathlib.Path(__file__).resolve().parent / ".env"
    for line in env.read_text(encoding="utf-8").splitlines():
        if line.startswith("SEED_TARGET_URL="):
            url = line.split("=", 1)[1].strip()
            if url:
                return url
    sys.exit("SEED_TARGET_URL is not set in backend/.env.")


if "--prd" in sys.argv:
    os.environ["DATABASE_URL"] = _target()

from app import models as m                                   # noqa: E402
from app.database import SessionLocal                         # noqa: E402


def main(argv: list[str]) -> int:
    db = SessionLocal()
    try:
        aids = db.query(m.MedicalAid).order_by(m.MedicalAid.id).all()
        if not aids:
            print("No medical aid rows at all.")
            return 1

        # THE SAME RULE `societyOptions` USES ON THE SCREEN: the society
        # where there is one, and the row's own name where there is not. A
        # blank society is why a picker shows funder rows - the fallback is
        # working exactly as written, on data that never arrived.
        # WHAT THE NEXT BOOT WOULD MAKE OF THE UNGROUPED ROWS, so the fix can
        # be read before it is deployed rather than afterwards on a till.
        # Exactly the rungs `migrate._a_scheme_row_belongs_to_a_society`
        # uses, called rather than copied.
        propose = "--as-it-would-be" in argv
        answers: dict[int, str] = {}
        if propose:
            for row in db.query(m.Funder).all():
                if not row.medical_aid_id or not row.switch_funder_code:
                    continue
                if not bool(row.active):
                    continue
                answers.setdefault(int(row.medical_aid_id),
                                   str(row.switch_funder_code).strip())

        groups: dict[str, list] = {}
        blank = 0
        for aid in aids:
            society = str(getattr(aid, "society", "") or "").strip()
            if not society:
                blank += 1
                if propose:
                    from app.services import aid_societies
                    society, _why = aid_societies.the_main_medical_aid(
                        aid.name, getattr(aid, "scheme_code", "") or "",
                        answers.get(int(aid.id), ""))
                    society = society or aid_societies.society_of(
                        aid.name, getattr(aid, "scheme_code", "") or "")
            elif propose:
                # The spelling pass: one administrator under two labels is
                # still two entries in the list.
                from app.services import aid_societies
                theirs, _why = aid_societies.the_main_medical_aid(
                    aid.name, getattr(aid, "scheme_code", "") or "",
                    answers.get(int(aid.id), ""))
                held, _why2 = aid_societies.the_main_medical_aid(society)
                if theirs and held == theirs:
                    society = theirs
            groups.setdefault(society or aid.name, []).append(aid)

        print(f"{len(aids)} medical aid row(s) -> "
              f"{len(groups)} entries in the dropdown.")
        if blank:
            print(f"\n*** {blank} row(s) have NO society, so each one appears "
                  f"in the list under its own name. That is what puts "
                  f"'USD MANUAL' and 'BIOMETRIC' in front of a counter. ***")
        print()
        for label in sorted(groups):
            rows = groups[label]
            noisy = any(w in label.upper() for w in
                        ("USD", "ZWL", "ZWG", "ZIG", "MANUAL", "BIOMETRIC"))
            print(f"  {'!!' if noisy else '  '} {label:<38} "
                  f"{len(rows):>2} row(s)")
            if len(rows) > 1 or noisy:
                for aid in rows:
                    print(f"         {aid.id:>4}  {aid.name}")

        print("\nNH263's own list groups 61 funds under 16 administrators, "
              "and an administrator IS the main medical aid: every fund they "
              "run shares their funder code, and that code is what answers "
              "an enquiry. Anything above marked !! is a funder row standing "
              "in for a medical aid.")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
