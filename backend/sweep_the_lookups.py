"""Every lookup surface, on real CareXpress cards, against NH263 production.

  SEARCH  member_identify.who_is_on_this_card - the member-number search, and
          the same call the "Add" button in the patient modal makes. This is
          where "no beneficiary matched, but found {X}" came from.
  COUNTER member_standing.look_up - the lookup when a patient is chosen.

Each is run TWICE per card. The fault being tested is not "does it work
once" - it is that the same card answered differently from one ask to the
next, so a search would list somebody the Add button then refused.

READ ONLY AT THE FUNDER. Eligibility enquiries. No claim, no dispensing.
Nothing is written to any patient: the session is rolled back at the end.
"""
from __future__ import annotations
import argparse, io, os, pathlib, sys


def _t():
    for l in io.open(pathlib.Path(__file__).resolve().parent / ".env",
                     encoding="utf-8", newline=""):
        if l.startswith("SEED_TARGET_URL="):
            return l.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("no SEED_TARGET_URL")


os.environ["DATABASE_URL"] = _t()
os.environ.setdefault("DB_CONNECT_TIMEOUT", "45")
for _l in io.open("C:/Users/PC/.rx5000/secrets.prd.env", encoding="utf-8",
                  newline=""):
    if "=" in _l and not _l.lstrip().startswith("#"):
        n, v = _l.split("=", 1); n, v = n.strip(), v.strip().strip('"').strip("'")
        if n.startswith("NEXUS") and v and not os.environ.get(n):
            os.environ[n] = v
os.environ.setdefault("NEXUS_SOFTWARE_IDENTIFIER", "RX5000")

import sqlalchemy as sa                                          # noqa: E402
from app.database import SessionLocal                            # noqa: E402
from app.services import member_identify, member_standing        # noqa: E402
from app.services import nexus_member                            # noqa: E402
from app.tenancy import set_current_pharmacy                     # noqa: E402

PROVIDER = {"ahfoz_number": "270822"}

PICK = """
select p.id, p.medical_aid_id, p.medical_aid_number as number,
       p.dependent_code as suffix, a.name as scheme,
       a.currency_code as scheme_money
from patients p join medical_aids a on a.id = p.medical_aid_id
where p.pharmacy_id = 5 and coalesce(p.medical_aid_number,'') <> ''
  and p.medical_aid_id is not null
order by a.name, p.id
"""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--per-scheme", type=int, default=2)
    ap.add_argument("--max", type=int, default=16)
    args = ap.parse_args()

    set_current_pharmacy(5)
    db = SessionLocal()
    rows = db.execute(sa.text(PICK)).fetchall()
    per: dict[str, int] = {}
    cards = []
    for r in rows:
        if per.get(r.scheme, 0) >= args.per_scheme:
            continue
        per[r.scheme] = per.get(r.scheme, 0) + 1
        cards.append(r)
        if len(cards) >= args.max:
            break

    print(f"{len(cards)} real cards, {len(per)} schemes, each asked twice\n")
    steady_search = steady_counter = 0
    listed_then_refused = 0

    for r in cards:
        def search():
            nexus_member._HELD.clear()
            try:
                said = member_identify.who_is_on_this_card(
                    db, scheme_id=r.medical_aid_id,
                    member_number=(r.number or "").strip(),
                    dependent_code=(r.suffix or "").strip())
                names = [str((o.get("they_know") or {}).get("last_name") or "?")
                         for o in (said.get("found") or [])]
                return (f"{len(names)} found" if names else "nobody named")
            except member_identify.CannotIdentify as no:
                return f"refused: {str(no)[:46]}"
            except Exception as exc:                             # noqa: BLE001
                return f"error: {type(exc).__name__}"

        def counter():
            nexus_member._HELD.clear()
            p = db.get(type(db.query(member_standing.__dict__.get('Patient',
                        object)).first() or object), r.id) if False else None
            pat = db.execute(sa.text(
                "select * from patients where id = :i"), {"i": r.id})
            del p, pat
            from app.models import Patient
            who = db.get(Patient, r.id)
            try:
                said = member_standing.look_up(db, who, PROVIDER, fresh=True)
                return (str(said.get("standing") or said.get("said") or "?")
                        [:40])
            except Exception as exc:                             # noqa: BLE001
                return f"error: {type(exc).__name__}"

        s1, s2 = search(), search()
        c1, c2 = counter(), counter()
        ok_s, ok_c = (s1 == s2), (c1 == c2)
        steady_search += ok_s
        steady_counter += ok_c
        if "found" in s1 and ("nobody" in s2 or "refused" in s2):
            listed_then_refused += 1

        print(f"  {r.scheme[:30]:<31} {r.scheme_money or '?':<4}")
        print(f"     search  : {s1[:44]:<45} | {s2[:44]:<45} "
              f"{'' if ok_s else '<< DIFFERS'}")
        print(f"     counter : {c1[:44]:<45} | {c2[:44]:<45} "
              f"{'' if ok_c else '<< DIFFERS'}")

    db.rollback()
    db.close()
    print()
    print(f"search  steady on repeat : {steady_search} of {len(cards)}")
    print(f"counter steady on repeat : {steady_counter} of {len(cards)}")
    print(f"listed by search then refused on the second ask : "
          f"{listed_then_refused}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
