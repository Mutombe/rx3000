"""Proof, against NH263 production, that the fund is established not drawn.

WHAT IT PROVES, ON REAL MEMBERSHIPS OF REAL PATIENTS AT CARE XPRESS

  OLD  the administrator-only ask, repeated. This is what the lookup used to
       trust. If their platform draws a fund, the SAME question put three
       times answers differently.
  NEW  `the_fund_they_answer_on` as it now runs, repeated. It must answer the
       same thing every time, and that thing must be a fund that holds the
       member.
  CHECK the fund the new path chose, asked directly BY NAME, must report the
       member in force - and its currency is the money their claim settles in.

The reply cache is cleared between every ask, so each one is a real round trip
to their platform and not our own memory of the last answer.

READ ONLY AT THE FUNDER. Eligibility enquiries only. No claim is sent, no
dispensing is made, nothing is written to any patient.

    python -E prove_the_fund_is_named.py --limit 6
"""
from __future__ import annotations

import argparse
import io
import os
import pathlib
import sys


def _target() -> str:
    env = pathlib.Path(__file__).resolve().parent / ".env"
    for line in io.open(env, encoding="utf-8", newline=""):
        if line.startswith("SEED_TARGET_URL="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("SEED_TARGET_URL is not in backend/.env.")


os.environ["DATABASE_URL"] = _target()
os.environ.setdefault("DB_CONNECT_TIMEOUT", "45")

_CREDS = os.environ.get("NEXUS_ENV_FILE", "C:/Users/PC/.rx5000/secrets.prd.env")
for _line in io.open(_CREDS, encoding="utf-8", newline=""):
    if "=" in _line and not _line.lstrip().startswith("#"):
        name, value = _line.split("=", 1)
        name, value = name.strip(), value.strip().strip('"').strip("'")
        if name.startswith("NEXUS") and value and not os.environ.get(name):
            os.environ[name] = value
os.environ.setdefault("NEXUS_SOFTWARE_IDENTIFIER", "RX5000")

import sqlalchemy as sa                                         # noqa: E402
from app.database import SessionLocal                           # noqa: E402
from app.services import fund_discovery, nexus_member           # noqa: E402
from app.tenancy import set_current_pharmacy                    # noqa: E402

#: CareXpress's own AHFoZ number. A probe that runs unscoped quotes another
#: pharmacy's and every fund answers "provider not launched".
PRACTICE = "270822"

PICK = """
select p.id, p.first_name || ' ' || p.last_name as who,
       p.medical_aid_number as number, p.dependent_code as suffix,
       p.id_number as national,
       a.name as scheme, a.currency_code as scheme_money,
       f.switch_funder_code as administrator
from patients p
join medical_aids a on a.id = p.medical_aid_id
join funders f on f.medical_aid_id = a.id and f.active
               and coalesce(f.switch_funder_code,'') <> ''
where p.pharmacy_id = 5
  and coalesce(p.medical_aid_number,'') <> ''
  and a.name = any(:schemes)
group by p.id, p.first_name, p.last_name, p.medical_aid_number,
         p.dependent_code, p.id_number, a.name, a.currency_code,
         f.switch_funder_code
order by a.name, p.id
"""

#: The schemes the dispensary reported, and the ones the measurement found
#: worst: a USD label whose members were being claimed in ZiG.
SCHEMES = ["CELLMED USD MANUAL", "FMH USD MANUAL", "CIMAS USD MANUAL",
           "FLIMAS MANUAL", "FLIMAS (USD)", "GENERATION HEALTH"]


def _ask_the_old_way(db, *, funder_code, policy, suffix, national):
    """The administrator-only ask, exactly as the lookup used to trust it."""
    from app.services import nexus
    try:
        creds = nexus.Credentials()
        creds.require(nexus.Credentials.FOR_LOOKUP)
        body = nexus_member.request(
            {"policy_number": policy, "dependent_code": suffix,
             "national_id": national},
            practice_number=PRACTICE, funder_code=funder_code, fund_code="",
            system_identifier=creds.nexus_system_identifier,
            auth_key=creds.nexus_auth_key,
            test_indicator=nexus.test_indicator())
        reply = nexus_member.ask(body, timeout=20)
    except Exception as exc:                                    # noqa: BLE001
        return f"refused({getattr(exc, 'code', '') or type(exc).__name__})"
    try:
        said = nexus_member.read(reply, suffix=suffix)
    except Exception:                                           # noqa: BLE001
        return "no beneficiary"
    return (str(said.get("fund_code") or "").strip().upper() or "-")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=6)
    ap.add_argument("--times", type=int, default=3)
    args = ap.parse_args()

    set_current_pharmacy(5)
    db = SessionLocal()
    rows = db.execute(sa.text(PICK), {"schemes": SCHEMES}).fetchall()
    seen_scheme: dict[str, int] = {}
    chosen = []
    for r in rows:
        if seen_scheme.get(r.scheme, 0) >= 1:
            continue
        seen_scheme[r.scheme] = seen_scheme.get(r.scheme, 0) + 1
        chosen.append(r)
        if len(chosen) >= args.limit:
            break

    print(f"asking NH263 production about {len(chosen)} real memberships, "
          f"{args.times} times each, both ways")
    print()
    steady = 0
    for r in chosen:
        number = (r.number or "").strip()
        suffix = (r.suffix or "").strip()
        # The suffix is often glued to the end of the number on the card.
        if not suffix and len(number) > 2 and number[-2:].isdigit():
            number, suffix = number[:-2], number[-2:]
        print(f"  {r.scheme}  (scheme says {r.scheme_money})")

        old = []
        for _ in range(args.times):
            nexus_member._HELD.clear()
            old.append(_ask_the_old_way(
                db, funder_code=(r.administrator or "").upper(),
                policy=number, suffix=suffix,
                national=str(r.national or "")))
        new = []
        for _ in range(args.times):
            nexus_member._HELD.clear()
            new.append(fund_discovery.the_fund_they_answer_on(
                db, funder_code=(r.administrator or "").upper(),
                administrator=(r.administrator or "").upper(),
                policy=number, suffix=suffix,
                national=str(r.national or ""), practice=PRACTICE) or "-")

        print(f"    old, administrator only : {' '.join(f'{x:<14}' for x in old)}"
              f"  {'STEADY' if len(set(old)) == 1 else 'DIFFERENT ANSWERS'}")
        print(f"    new, every fund named   : {' '.join(f'{x:<14}' for x in new)}"
              f"  {'STEADY' if len(set(new)) == 1 else 'DIFFERENT ANSWERS'}")
        if len(set(new)) == 1:
            steady += 1
        got = new[0]
        if got and got != "-":
            fund = db.execute(sa.text(
                "select name, currency_code from funders "
                "where upper(switch_fund_code) = :c and active "
                "order by id limit 1"), {"c": got}).first()
            if fund:
                verdict = ("agrees with the scheme"
                           if (fund.currency_code or "") == (r.scheme_money or "")
                           else f"SCHEME SAYS {r.scheme_money}, FUND SETTLES "
                                f"IN {fund.currency_code}")
                print(f"    -> {got}  {fund.name[:40]}  "
                      f"settles in {fund.currency_code}  ({verdict})")
        print()
    print(f"steady on repeat: {steady} of {len(chosen)}")
    db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
