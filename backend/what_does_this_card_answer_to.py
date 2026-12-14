"""One membership, asked in every form it could be written. READ ONLY.

WHY THIS EXISTS

A counter reported: the medical aid is found, the member appears, and adding it
says "no beneficiary on this medical aid" - while printing the patient's own
name. That is not a contradiction, it is two different questions:

  * the funder resolves the MEMBERSHIP, and names whoever is on it;
  * the lookup asks for one BENEFICIARY on it, by suffix, and a suffix that
    does not match answers "no beneficary(ies) found for lookup criteria".

So the useful question is not "is this card good" but "WHICH FORM OF IT DOES
THE FUNDER ANSWER TO". This asks all of them and prints what came back,
including the roster when the refusal carries one.

    python what_does_this_card_answer_to.py --patient <id>
    python what_does_this_card_answer_to.py --number a membership one digit out from it --scheme 123

Nothing is written. No gateway row, no claim, no patient. The pack decides
the estate; production needs the indicator N, which is what the pack sets.
"""
from __future__ import annotations

import argparse
import io
import os
import pathlib
import re
import sys


def _target() -> str:
    env = pathlib.Path(__file__).with_name(".env")
    if not env.exists():
        sys.exit("backend/.env not found; nothing to read the target from.")
    for line in env.read_text(encoding="utf-8").splitlines():
        if line.startswith("SEED_TARGET_URL="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("SEED_TARGET_URL is not in backend/.env.")


os.environ["DATABASE_URL"] = _target()
os.environ.setdefault("DB_CONNECT_TIMEOUT", "45")

_CREDS = os.environ.get("NEXUS_ENV_FILE",
                        "C:/Users/PC/.rx5000/secrets.prd.env")
if pathlib.Path(_CREDS).exists():
    raw = io.open(_CREDS, encoding="utf-8", errors="replace").read()
    for match in re.finditer(r'(?m)^\s*([A-Z0-9_]+)\s*=\s*(.*?)\s*$', raw):
        name, value = match.group(1), match.group(2).strip().strip('"').strip("'")
        if name.startswith("NEXUS") and value and not os.environ.get(name):
            os.environ[name] = value
os.environ.setdefault("NEXUS_SOFTWARE_IDENTIFIER", "RX5000")

from app import models as m                                     # noqa: E402
from app.database import SessionLocal                           # noqa: E402
from app.services import (fund_discovery, nexus,                 # noqa: E402
                          nexus_member)
from app.tenancy import set_current_pharmacy, unscoped           # noqa: E402


def forms(number: str, filed: str) -> list[tuple[str, str, str]]:
    """Every (membership, suffix, why) worth asking, best guess first.

    THE SUFFIX HIDES IN THE NUMBER. 958 of this pharmacy's 3,950 membership
    numbers end in the dependant code, because that is how it is printed on the
    card and how it was typed. Asked whole, with the code also sent in its own
    field, the funder is being told the same thing twice and one of them is
    wrong.
    """
    number = (number or "").strip()
    filed = (filed or "").strip()
    out: list[tuple[str, str, str]] = []
    seen: set[tuple[str, str]] = set()

    def add(num: str, suf: str, why: str) -> None:
        if num and (num, suf) not in seen:
            seen.add((num, suf))
            out.append((num, suf, why))

    add(number, filed, "exactly what is on the record")
    if len(filed) == 1 and filed.isdigit():
        add(number, filed.zfill(2), "their form of the same code")
    # The last two digits read as the suffix, which is how the card prints it.
    if len(number) > 2 and number[-2:].isdigit():
        add(number[:-2], number[-2:], "the suffix split off the number's end")
        add(number[:-2], filed, "the number without its last two digits")
    for blind in ("01", "00", "02"):
        add(number, blind, f"the number whole, under {blind}")
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--patient", type=int, default=0)
    ap.add_argument("--number", default="")
    ap.add_argument("--suffix", default="")
    ap.add_argument("--scheme", type=int, default=0)
    ap.add_argument("--pharmacy", type=int, default=5)
    ap.add_argument("--every-funder", action="store_true",
                    help="ask every funder the same society runs, not just "
                         "the administrator this aid resolves to")
    args = ap.parse_args()

    db = SessionLocal()
    set_current_pharmacy(args.pharmacy)
    with unscoped():
        shop = db.get(m.Pharmacy, args.pharmacy)
        practice = (getattr(shop, "ahfoz_number", "") or "270822") if shop else "270822"
        if args.patient:
            p = db.get(m.Patient, args.patient)
            if p is None:
                return int(bool(print(f"no patient {args.patient}")))
            number = args.number or (p.medical_aid_number or "")
            filed = args.suffix or (p.dependent_code or "")
            scheme_id = args.scheme or p.medical_aid_id
            who = f"{p.first_name} {p.last_name}".strip()
        else:
            number, filed, scheme_id, who = (args.number, args.suffix,
                                             args.scheme, "(not a patient)")
        # `MedicalAid` IS the scheme row `fund_discovery` wants - see
        # roster_remote, which looks it up by `patient.medical_aid_id` too.
        scheme = db.get(m.MedicalAid, scheme_id) if scheme_id else None

    print(f"  {who}   membership {number}   code on file "
          f"{filed or 'blank'}")
    print(f"  scheme {getattr(scheme, 'name', None)!r}   "
          f"fund {getattr(scheme, 'switch_fund_code', None)!r}")
    print(f"  estate {nexus.API_BASE}   indicator {nexus.test_indicator()}")
    print()

    if scheme is None:
        print("  No scheme on the record, so nobody can be asked.")
        return 1
    try:
        funder, whose = fund_discovery._administrator(scheme)
    except fund_discovery.CannotAsk as exc:
        print(f"  cannot ask: {exc}")
        return 1
    # WHO TO ASK. One administrator normally answers for all of a society's
    # funds - ask with the funder code and no fund code and their platform
    # names the fund itself. `--every-funder` stops assuming that: if one
    # society's block of numbers answers nowhere and another block answers,
    # the administrator code is the suspect and not the card.
    asks = [(funder, whose)]
    if args.every_funder:
        society = (getattr(scheme, "society", "") or "").strip()
        with unscoped():
            kin = db.query(m.Funder).filter(
                m.Funder.name.ilike(f"%{(society.split()[0] if society else whose)}%")
            ).all() if (society or whose) else []
        for f in kin:
            code = (getattr(f, "funder_code", "") or f.switch_fund_code or "").strip()
            if code and code != funder:
                asks.append((code, f.name))
    print(f"  asking {', '.join(c for c, _ in asks)} with no fund code, so "
          f"their platform names the fund itself\n")

    creds = nexus.Credentials()
    creds.require(nexus.Credentials.FOR_LOOKUP)
    answered = False
    for ask_code, ask_whose in asks:
        for num, suf, why in forms(number, filed):
            label = (f"  {ask_code:8} {num:>14} / {suf or '\u00b7\u00b7':2}  "
                     f"{why[:34]:34}")
            body = nexus_member.request(
                {"policy_number": num, "dependent_code": suf,
                 "national_id": ""},
                practice_number=practice, funder_code=ask_code, fund_code="",
                system_identifier=creds.nexus_system_identifier,
                auth_key=creds.nexus_auth_key,
                test_indicator=nexus.test_indicator())
            try:
                said = nexus_member.read(nexus_member.ask(body, timeout=45),
                                         suffix=suf)
            except nexus_member.NotFound as exc:
                # A REFUSAL CAN CARRY THE ROSTER. Where it does, the answer to
                # "which code then" is already in hand and nobody need be asked.
                policy = getattr(exc, "policy", None) or []
                if policy:
                    print(f"{label}  NO BENEFICIARY THERE - the policy holds:")
                    for d in policy:
                        print(f"{'':24}  {d.get('dependent_code', '??')}  "
                              f"{(d.get('first_name') or '').strip()} "
                              f"{(d.get('last_name') or '').strip()}  "
                              f"{d.get('standing') or ''}")
                    answered = True
                else:
                    print(f"{label}  no beneficiary, no roster")
                continue
            except Exception as exc:                            # noqa: BLE001
                print(f"{label}  refused: {type(exc).__name__}: "
                      f"{str(getattr(exc, 'detail', None) or exc)[:60]}")
                continue
            answered = True
            print(f"{label}  ANSWERED: {said.get('first_name', '')} "
                  f"{said.get('last_name', '')} \u00b7 "
                  f"{said.get('standing') or '?'} \u00b7 "
                  f"fund {said.get('fund_code') or '?'}")

    print()
    print("  Nothing answered in any form, so this is the card and not the code."
          if not answered else
          "  At least one form answers - the record is written the other way.")
    db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
