"""Which money a claim was raised in, and what decided that.

    python -E what_money_is_this_claim_in.py CLM261200081
    python -E what_money_is_this_claim_in.py CLM261200081 --local

THE RULE, STATED SO THE OUTPUT CAN BE READ AGAINST IT.

NH263 register the same scheme twice, once per currency, and their claim
request carries NO currency field - the fund code alone decides what the
claim settles in. So `currency.for_a_patient` reads the currency off the
patient's medical aid's ACTIVE FUNDS, and only answers with it when all of
them agree. One ZiG fund left active on a USD aid is therefore enough to send
every patient on that aid to the ZiG vault.

This prints, for one claim: the patient, their aid, EVERY funder row on that
aid with its currency and whether it is active, what `for_a_patient` decides
today, what the claim actually carries, and what left the building on the
wire beside what came back. The last pair is the only thing that can say
whose mistake a wrong currency is.

Read-only. It opens a transaction, reads, and closes without writing. It
never calls `branches.default_branch`, which writes.
"""
from __future__ import annotations

import argparse
import json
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
parser.add_argument("number", help="a claim number (CLM…)")
parser.add_argument("--local", action="store_true",
                    help="run against the local database instead of the hosted one")
args = parser.parse_args()

if not args.local:
    os.environ["DATABASE_URL"] = _target()
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from app.database import SessionLocal                            # noqa: E402
from app import models as m                                      # noqa: E402
from app.services import currency as cur                         # noqa: E402
from app.tenancy import unscoped, set_current_pharmacy           # noqa: E402


def block(raw, *path):
    """One nested block out of a stored JSON document, or {}."""
    try:
        at = json.loads(raw or "{}")
    except ValueError:
        return {}
    for step in path:
        at = at.get(step) if isinstance(at, dict) else None
        if at is None:
            return {}
    return at if isinstance(at, dict) else {}


def main() -> int:
    wanted = args.number.strip().upper().rstrip("W")
    db = SessionLocal()
    with unscoped():
        claim = (db.query(m.Claim)
                 .filter(m.Claim.claim_number.ilike(f"{wanted}%")).first())
        if claim is None:
            print(f"No claim numbered {wanted}.")
            return 2
        set_current_pharmacy(claim.pharmacy_id)
        patient = db.get(m.Patient, claim.patient_id)
        aid = (db.get(m.MedicalAid, patient.medical_aid_id)
               if patient and patient.medical_aid_id else None)
        base = cur.base_code()

        print(f"{claim.claim_number}  pharmacy {claim.pharmacy_id}  "
              f"{str(claim.created_at)[:19]}  status {claim.status}"
              + (f"  REVERSED {str(claim.reversed_at)[:19]}"
                 if claim.reversed_at else ""))
        print(f"  patient      {patient.first_name} {patient.last_name} "
              f"(#{patient.id})  membership {patient.medical_aid_number or '-'}"
              f"  dependant {patient.dependent_code or '-'}")
        print(f"  medical aid  {aid.name if aid else 'none'} "
              f"(#{getattr(aid, 'id', '-')})  scheme_code "
              f"{getattr(aid, 'scheme_code', '-')}  the aid row's own "
              f"currency_code {getattr(aid, 'currency_code', None) or '-'}")
        print(f"  base         {base}")
        # THE FUND THEIR OWN PLATFORM NAMED, which beats anything this side
        # can work out: `claim_switch.route_in` prefers `funder_fund_code`
        # above the aid's fund link. Blank means nobody has asked, and the
        # routing then falls back to the single fund on the aid - which is how
        # a patient ends up correctly billed to the wrong vault.
        print(f"  funder said  fund {patient.funder_fund_code or '(never asked)'}"
              f"  seen {str(patient.funder_fund_seen_at)[:19] if patient.funder_fund_seen_at else '-'}")

        print("\n  THE FUNDS ON THAT AID - this is what decides the money:")
        funders = (db.query(m.Funder)
                   .filter(m.Funder.medical_aid_id == getattr(aid, "id", 0))
                   .order_by(m.Funder.id).all())
        if not funders:
            print("    none. With no fund the claim stays in the base currency.")
        print(f"    {'id':>5} {'active':6} {'ccy':5} {'fund code':14} "
              f"{'funder code':14} name")
        for f in funders:
            print(f"    {f.id:>5} {str(bool(f.active)):6} "
                  f"{(f.currency_code or '-'):5} "
                  f"{(f.switch_fund_code or '-'):14} "
                  f"{(f.switch_funder_code or '-'):14} {(f.name or '')[:40]}")
        live = {(f.currency_code or '').upper() for f in funders
                if f.active and (f.currency_code or '').strip()}
        print(f"\n    currencies among the ACTIVE funds: "
              f"{sorted(live) or ['none']}")
        decided = cur.for_a_patient(db, patient)
        from app.services.claim_switch import named_fund
        theirs = named_fund(db, patient)
        why = (f"off the fund the funder named, {theirs.switch_fund_code} "
               f"({theirs.currency_code})" if theirs is not None
               else "off this aid's own active funds, all agreeing"
               if len(live) == 1
               else "the base code: this aid's funds give no single answer")
        print(f"    so `currency.for_a_patient` says: {decided}  - {why}")

        print(f"\n  WHAT THE CLAIM CARRIES: currency_code "
              f"{claim.currency_code or '-'}")
        print(f"    claimed  {claim.amount_claimed}   approved "
              f"{claim.amount_approved}   patient_liable {claim.patient_liable}"
              "  (liable is in the BASE currency)")
        sale = db.get(m.Sale, claim.sale_id) if claim.sale_id else None
        if sale is not None:
            print(f"    sale     {sale.sale_number}  total {sale.total} "
                  f"{sale.currency_code or base}  status {sale.status}")
            if sale.total and claim.amount_claimed:
                print(f"    ratio    claimed / sale = "
                      f"{float(claim.amount_claimed) / float(sale.total):.4f}")

        said = block(claim.capture_json, "totals")
        if said:
            print(f"    the stored answer's totals say currency "
                  f"{said.get('currency') or '-'}")

        # THE SAME ADMINISTRATOR, REGISTERED AGAIN IN THE OTHER CURRENCY.
        #
        # This is the trap. NH263 hold one scheme per currency, so a pharmacy's
        # register holds "FIRST MUTUAL HEALTH" and "FIRST MUTUAL HEALTH ZWG" as
        # two rows - and a patient whose card is the USD one, entered against
        # the ZWG row, produces a claim that is correct in every respect and in
        # the wrong money. Nothing in the claim can show that: only the pair of
        # rows can.
        stem = (getattr(aid, "name", "") or "").upper()
        for tail in (" ZWG", " ZWL", " USD", " ZiG".upper()):
            if stem.endswith(tail):
                stem = stem[: -len(tail)]
        stem = stem.strip()
        if stem:
            print(f"\n  THE SAME ADMINISTRATOR'S OTHER ROWS - \"{stem}…\":")
            print(f"    {'aid':>5} {'ccy':5} {'scheme':10} {'patients':>8} "
                  f"{'funds (ccy/code/active)':32} name")
            for other in (db.query(m.MedicalAid)
                          .filter(m.MedicalAid.name.ilike(f"{stem}%"))
                          .order_by(m.MedicalAid.id).all()):
                heads = (db.query(m.Patient)
                         .filter(m.Patient.medical_aid_id == other.id).count())
                funds = (db.query(m.Funder)
                         .filter(m.Funder.medical_aid_id == other.id).all())
                shape = ", ".join(
                    f"{(f.currency_code or '-')}/{f.switch_fund_code or '-'}"
                    f"/{'on' if f.active else 'off'}" for f in funds) or "none"
                mark = "  <- this patient" if other.id == getattr(aid, "id", 0) else ""
                print(f"    {other.id:>5} {(other.currency_code or '-'):5} "
                      f"{(other.scheme_code or '-'):10} {heads:>8} "
                      f"{shape[:32]:32} {(other.name or '')[:30]}{mark}")

        print("\n  ON THE WIRE - the only thing that says whose mistake it is:")
        # The gateway row carries no claim id and no reference of ours; the
        # claim number is inside the request document, so it is matched there.
        rows = [t for t in (db.query(m.GatewayTransaction)
                            .filter(m.GatewayTransaction.kind == "claim")
                            .order_by(m.GatewayTransaction.id.desc())
                            .limit(400).all())
                if wanted in (t.request_json or "")]
        rows.reverse()
        if not rows:
            print("    no gateway row found for this claim.")
        for t in rows:
            req = block(t.request_json, "totals")
            head = block(t.request_json, "claim")
            res = (block(t.response_json, "totals")
                   or block(t.response_json, "claim", "totalValues")
                   or block(t.response_json, "claimResponse", "totalValues")
                   or block(t.response_json, "totalValues"))
            print(f"    {str(t.created_at)[:19]}  {t.status}  "
                  f"http {t.http_status}")
            print(f"      we sent   currency {str(req.get('currency') or '-'):5}"
                  f"  gross {req.get('gross_amount')}"
                  f"  to fund {head.get('fundCode') or head.get('funderCode') or '-'}")
            print(f"      they said currency {str(res.get('currency') or '-'):5}"
                  f"  gross {res.get('grossAmount', res.get('gross'))}")
    db.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
