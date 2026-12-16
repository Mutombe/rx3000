"""Ask NH263 which of an administrator's funds a membership is really on.

Read-only against our database unless --write is given. One call, with the
administrator and NO fund - their platform resolves the fund itself, which is
the only ask that NAMES a fund rather than echoing back the one we sent.
"""
from __future__ import annotations
import io, os, sys

def _t() -> str:
    here = os.path.dirname(os.path.abspath(__file__))
    for l in io.open(os.path.join(here, ".env"), encoding="utf-8", newline=""):
        if l.startswith("SEED_TARGET_URL="):
            return l.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("no SEED_TARGET_URL")

def main() -> int:
    sale_id = int(sys.argv[1])
    write = "--write" in sys.argv
    os.environ["DATABASE_URL"] = _t()
    os.environ.setdefault("DB_CONNECT_TIMEOUT", "45")
    from app.database import SessionLocal
    from app.models import Claim, Funder, Patient
    from app.services import fund_discovery
    from app.tenancy import set_current_pharmacy
    set_current_pharmacy(5)
    db = SessionLocal()
    claim = (db.query(Claim).filter(Claim.sale_id == sale_id)
             .order_by(Claim.id.desc()).first())
    p = db.get(Patient, claim.patient_id)
    scheme = p.medical_aid
    who, pretty = fund_discovery._administrator(scheme)
    print(f"scheme:       {scheme.name}  (row currency {scheme.currency_code})")
    print(f"administrator:{who}  {pretty}")
    print(f"we hold:      funder_fund_code={getattr(p,'funder_fund_code',None)!r}")
    held = db.query(Funder).filter(
        Funder.switch_fund_code == getattr(p, "funder_fund_code", "")).first()
    print(f"              that fund settles in "
          f"{getattr(held,'currency_code',None)!r}")
    print()
    said = fund_discovery.the_fund_they_answer_on(
        db, funder_code=who, administrator=who,
        policy=(p.medical_aid_number or ""),
        suffix=(p.dependent_code or ""))
    print(f"NH263 answer: fund = {said!r}")
    if not said:
        print("They named no fund. Nothing is changed.")
        return 0
    real = db.query(Funder).filter(Funder.switch_fund_code == said).first()
    print(f"              that fund settles in "
          f"{getattr(real,'currency_code',None)!r}")
    if not write:
        print("\nNothing written. Pass --write to store it.")
        return 0
    before = getattr(p, "funder_fund_code", None)
    p.funder_fund_code = said
    db.commit()
    print(f"\nstored: {before!r} -> {said!r}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
