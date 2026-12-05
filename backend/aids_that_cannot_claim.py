"""Which patients sit on a medical aid row that cannot reach NH263.

    cd backend
    python -E aids_that_cannot_claim.py            # the whole estate
    python -E aids_that_cannot_claim.py --since 2026-12-05

WHY. 1.8.153 collapsed the medical aid picker to one entry per society and
made each entry stand for the society's OLDEST row. On this register the
oldest row is usually the one that PREDATES the switch and carries no funder
at all - First Mutual Health, CIMAS Medical Aid, FBC Health, Alliance Health
and Generation Health all have none. So a patient added while that build was
running could land on a row from which no membership lookup is possible, and
the console says so:

    "FIRST MUTUAL HEALTH has no NH263 fund code."

1.8.154 fixes the picker. This says who was already put there, so the
question "how many did that cost" has a number rather than a guess.

READS ONLY, AND MOVES NOBODY. That is not caution for its own sake: MOST
patients on an unroutable row are there ON PURPOSE. A manual scheme is a real
arrangement - the pharmacy bills it on paper - and sweeping every patient
onto a switched row would change how they are billed, which is a far worse
fault than the one being fixed. So this lists them, and whoever knows the
arrangement decides.

WHAT "CANNOT CLAIM" MEANS HERE. The row has no ACTIVE funder carrying a
`switch_fund_code`. That is the same test `/medical-aids` uses to fill
`fund_code`, and the same one the picker now uses to choose which row a
society stands for - one definition, three readers.
"""
from __future__ import annotations

import os
import pathlib
import sys
from datetime import datetime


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


def main(argv: list[str]) -> int:
    since = None
    if "--since" in argv:
        try:
            since = datetime.fromisoformat(argv[argv.index("--since") + 1])
        except (IndexError, ValueError):
            print("--since needs a date like 2026-12-05.")
            return 2

    db = SessionLocal()
    try:
        shops = [(s.id, s.name) for s in
                 db.query(m.Pharmacy).order_by(m.Pharmacy.id).all()]

        # Which rows can reach the switch. Unscoped on purpose: the register
        # is shared, and a scheme is not a tenant's private record.
        routes: dict[int, str] = {}
        for funder in (db.query(m.Funder)
                         .filter(m.Funder.medical_aid_id.isnot(None),
                                 m.Funder.active.is_(True)).all()):
            code = str(funder.switch_fund_code or "").strip()
            if code:
                routes.setdefault(funder.medical_aid_id, code)

        aids = {a.id: a for a in db.query(m.MedicalAid).all()}
        stranded = {i: a for i, a in aids.items() if i not in routes}
        print(f"{len(stranded)} of {len(aids)} medical aid rows cannot reach "
              f"NH263.\n")

        # Does the society they belong to have a row that CAN? That is the
        # difference between "manual on purpose" and "put there by mistake".
        rescuable = set()
        for i, a in stranded.items():
            society = (a.society or "").strip() or a.name
            for other_id, other in aids.items():
                if other_id in routes and (
                        ((other.society or "").strip() or other.name)
                        == society):
                    rescuable.add(i)
                    break

        total = 0
        worrying = 0
        for shop_id, shop_name in shops:
            tenancy.set_current_pharmacy(shop_id)
            q = db.query(m.Patient).filter(
                m.Patient.medical_aid_id.in_(list(stranded)))
            if since is not None and hasattr(m.Patient, "created_at"):
                q = q.filter(m.Patient.created_at >= since)
            rows = q.all()
            if not rows:
                continue
            counts: dict[int, int] = {}
            for p in rows:
                counts[p.medical_aid_id] = counts.get(p.medical_aid_id, 0) + 1
            print(f"{shop_name}: {len(rows)} patient(s)")
            for aid_id, n in sorted(counts.items(), key=lambda kv: -kv[1]):
                a = stranded[aid_id]
                # THE ONES THAT MATTER. A society with no routable row at all
                # is a wholly manual aid and this is simply how it is. A
                # society that HAS one, with patients on the row that has
                # not, is the mistake.
                mark = ("  <- this society HAS a row that can claim"
                        if aid_id in rescuable else
                        "     (nothing in this society routes; manual)")
                if aid_id in rescuable:
                    worrying += n
                print(f"   {n:>5}  {a.name:<34}{mark}")
            total += len(rows)
            print()

        print(f"{total} patient(s) on a row that cannot claim.")
        print(f"{worrying} of those are on a society that DOES have a row "
              f"which can - those are the ones worth re-picking.")
        if since is None:
            print("\nNarrow it to the window a build was running with "
                  "--since 2026-12-05.")
        print("\nNOTHING WAS CHANGED.")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
