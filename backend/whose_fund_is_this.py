"""Which fund a code belongs to, and what money it settles in.

    python -E whose_fund_is_this.py FMGUZW
    python -E whose_fund_is_this.py FMGUZW FMHZW --local

WHY THIS IS A SEPARATE QUESTION FROM THE CLAIM.

A claim is ROUTED by `patients.funder_fund_code` - the fund the funder's own
platform named for that membership - and `claim_switch.route_in` prefers it
above anything this side can work out. The money it is billed in comes from
`currency.for_a_patient`, which reads the currency off the ACTIVE FUNDER ROWS
ON THE PATIENT'S MEDICAL AID. Those are two different facts, and when they
disagree the claim goes to one vault denominated in another vault's money.

So: given a fund code, say every row in the register that holds it, which
pharmacy and which medical aid it hangs off, and what currency that row says.

Read-only.
"""
from __future__ import annotations

import argparse
import os
import pathlib
import sys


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
parser.add_argument("codes", nargs="+", help="fund codes to look up")
parser.add_argument("--local", action="store_true")
args = parser.parse_args()

if not args.local:
    os.environ["DATABASE_URL"] = _target()
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from app.database import SessionLocal                            # noqa: E402
from app import models as m                                      # noqa: E402
from app.tenancy import unscoped                                 # noqa: E402


def main() -> int:
    db = SessionLocal()
    with unscoped():
        for code in args.codes:
            code = code.strip().upper()
            rows = (db.query(m.Funder)
                    .filter(m.Funder.switch_fund_code.ilike(code))
                    .order_by(m.Funder.id).all())
            print(f"\n{code}: {len(rows)} funder row(s) in the register")
            if not rows:
                print("  Nothing here holds that code. It is a fund the "
                      "funder named and this register has never been told "
                      "about - so nothing on this side knows its currency.")
            for f in rows:
                aid = (db.get(m.MedicalAid, f.medical_aid_id)
                       if f.medical_aid_id else None)
                heads = (db.query(m.Patient)
                         .filter(m.Patient.funder_fund_code.ilike(code)).count())
                print(f"  funder #{f.id}  "
                      f"{'active' if f.active else 'INACTIVE'}  "
                      f"currency {(f.currency_code or '-')}  "
                      f"funder code {(f.switch_funder_code or '-')}")
                print(f"      name {(f.name or '')[:60]}")
                print(f"      on aid #{getattr(aid, 'id', '-')} "
                      f"{(getattr(aid, 'name', '') or '')[:40]} "
                      f"(aid currency {getattr(aid, 'currency_code', None) or '-'})")
                print(f"      patients whose funder NAMED this fund: {heads}")
        # And the other direction: who is pointed at a fund their own aid does
        # not hold. That is the shape of the fault, not one patient's bad luck.
        print("\nPATIENTS ROUTED TO A FUND THEIR OWN AID DOES NOT HOLD:")
        mismatched = 0
        rows = (db.query(m.Patient)
                .filter(m.Patient.funder_fund_code.isnot(None),
                        m.Patient.funder_fund_code != "").all())
        for p in rows:
            held = {(f.switch_fund_code or "").upper()
                    for f in db.query(m.Funder)
                    .filter(m.Funder.medical_aid_id == p.medical_aid_id).all()}
            named = (p.funder_fund_code or "").upper()
            if named and named not in held:
                mismatched += 1
                aid = db.get(m.MedicalAid, p.medical_aid_id) if p.medical_aid_id else None
                ours = sorted(h for h in held if h) or ["none"]
                print(f"  #{p.id:>7} {(p.first_name or '')[:12]:12} "
                      f"{(p.last_name or '')[:14]:14} pharmacy {p.pharmacy_id}  "
                      f"funder says {named:8} aid #{getattr(aid, 'id', '-')} "
                      f"{(getattr(aid, 'name', '') or '')[:28]:28} holds "
                      f"{','.join(ours)}")
        print(f"  {mismatched} of {len(rows)} patients with an answered fund "
              "are billed in a currency read off a fund they are not routed to.")

        # AND THE HALF THAT COSTS MONEY: where the two funds are in DIFFERENT
        # currencies. A claim routed to a US dollar vault and denominated in
        # ZiG asks for thirty-five times the bill; the other way round asks
        # for a thirty-fifth of it.
        #
        # THREE QUERIES, not three per patient. The first version asked per
        # patient and took minutes against the hosted database, which is the
        # same fault this product keeps finding in itself.
        print("\nWHERE THAT CROSSES A CURRENCY, WHICH IS THE HALF THAT COSTS "
              "MONEY:")
        from app.services import currency as cur
        from app.tenancy import set_current_pharmacy

        funds = db.query(m.Funder).all()
        by_code = {}
        for f in funds:
            code = (f.switch_fund_code or "").upper()
            if code and f.active and code not in by_code:
                by_code[code] = f
        by_aid = {}
        for f in funds:
            if f.active and (f.currency_code or "").strip():
                by_aid.setdefault(f.medical_aid_id, set()).add(
                    (f.currency_code or "").upper())

        base = cur.base_code()
        crossing = []
        for p in rows:
            named = (p.funder_fund_code or "").upper()
            theirs = by_code.get(named)
            if theirs is None:
                continue
            routed = (theirs.currency_code or "").upper()
            # What the OLD rule would have said: the aid's own funds, where
            # they agree on one code, else the base code.
            codes = by_aid.get(p.medical_aid_id, set())
            priced = codes.copy().pop() if len(codes) == 1 else base
            if routed and routed != priced:
                crossing.append((p, named, routed, priced))

        ids = [p.id for p, _n, _r, _pr in crossing]
        claims = (db.query(m.Claim)
                  .filter(m.Claim.patient_id.in_(ids)).all() if ids else [])
        by_patient = {}
        for c in claims:
            by_patient.setdefault(c.patient_id, []).append(c)

        print(f"  {len(crossing)} patient(s) routed to a fund in one money and "
              f"priced in another, holding {len(claims)} claim(s) between them")
        print(f"    {'patient':>8} {'name':26} {'fund':8} {'to':4} {'said':4} "
              f"claims")
        for p, named, routed, priced in crossing:
            mine = sorted(by_patient.get(p.id, []), key=lambda c: c.id)
            says = ", ".join(
                f"{c.claim_number}:{c.currency_code or '-'}/"
                f"{c.amount_claimed}/{c.status}" for c in mine) or "none"
            print(f"    {p.id:>8} "
                  f"{((p.first_name or '') + ' ' + (p.last_name or ''))[:26]:26} "
                  f"{named:8} {routed:4} {priced:4} {says}")

        # THE ONES THAT ARE STILL STANDING. A reversed claim cost nobody
        # anything; an approved one in the wrong money is money on the books.
        live = [c for c in claims
                if (c.status or "").lower() not in ("reversed", "rejected",
                                                    "cancelled", "void")]
        print(f"\n  STILL STANDING, so still money on the books: {len(live)}")
        for c in sorted(live, key=lambda c: c.id):
            who = next((p for p, _n, _r, _pr in crossing
                        if p.id == c.patient_id), None)
            print(f"    {c.claim_number}  {c.currency_code or '-'}  claimed "
                  f"{c.amount_claimed}  approved {c.amount_approved}  "
                  f"{c.status}  {str(c.created_at)[:10]}  "
                  f"{((who.first_name or '') + ' ' + (who.last_name or '')) if who else ''}")
    db.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
