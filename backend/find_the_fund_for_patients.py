"""Ask each medical aid which fund its members are on, for the whole book.

    cd backend
    python -E find_the_fund_for_patients.py --prd --shop "Care Xpress"
    python -E find_the_fund_for_patients.py --prd --shop "Care Xpress" --write
    python -E find_the_fund_for_patients.py --prd --id 111998 --write

ASKED FOR DIRECTLY, twice, and the second time in capitals:

    "WHAT I MEAN BY AUTOMATIC LOOKUPS IS THAT EVEN IF THERE IS A PATIENT IN
     OUR DATABASE WHOSE LOOKUP IS NOT YET SUCCESSFUL, WE TRY ALL SUFFIXES AND
     ALL FUNDERS UNDER HIS MEDICAL AID ... if its rejecting because of the
     funder you find the funder that works, and if its rejecting because of
     the suffix you find the suffix that works"

    "RIGHT NOW THE USER HAS TO ASK THE PATIENT ABOUT WHAT THEIR CARD CURRENCY
     IS IN ORDER TO FIND THE RIGHT FUNDER"

WHY THE CURRENCY QUESTION WAS EVER ASKED. A society runs several funds - a
US dollar one, a ZWG one - and our scheme rows were split the same way. The
fund decides the verdict and the currency, so picking the wrong one bills the
wrong benefit, and `claim_switch.kin_funder` refuses to guess between an
administrator's funds for exactly that reason. With nothing to go on, the
counter asked the patient which card they held. That is the question this
removes: THE MEDICAL AID WILL SAY. Asked with the administrator's code and no
fund code, their platform names the fund that membership is actually on.

WHAT THIS WRITES. `patients.funder_fund_code`, and the time it was asked.
Nothing else - not the dependant code, not the name, not the scheme. That one
column is what `claim_switch.route_in` prefers above anything this side can
work out, so filling it routes the claim, the price and the fingerprint
together.

IT IS THE SAME DOOR THE COUNTER USES. `member_standing.the_fund_before_we_
need_it`, unchanged and uncopied - so a patient healed here and a patient
healed at a till end up with the same answer by the same route. It returns at
once where the fund is already known or was asked recently, so running this
twice costs almost nothing the second time.

DRY RUN UNLESS `--write`. Without it nothing is asked and nothing is written;
it only lists who would be. With it, every patient listed costs one call to
their administrator, so start with `--limit`.
"""
from __future__ import annotations

import os
import pathlib
import sys
import time

_PRD = pathlib.Path.home() / ".rx5000" / "secrets.prd.env"

if "--prd" in sys.argv:
    if not _PRD.exists():
        sys.exit(f"{_PRD} not found, so there is no production pack to use.")
    for line in _PRD.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ[key.strip()] = value.strip().strip("'\"")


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
from app.services import claim_switch, member_standing         # noqa: E402


def main(argv: list[str]) -> int:
    def after(flag: str, fallback: str = "") -> str:
        if flag in argv:
            try:
                return argv[argv.index(flag) + 1]
            except IndexError:
                pass
        return fallback

    write = "--write" in argv
    shop_wanted = after("--shop")
    try:
        only_id = int(after("--id", "0"))
    except ValueError:
        only_id = 0
    try:
        only_aid = int(after("--aid", "0"))
    except ValueError:
        only_aid = 0
    try:
        limit = int(after("--limit", "0"))
    except ValueError:
        limit = 0

    db = SessionLocal()
    try:
        shops = [(s.id, s.name) for s in
                 db.query(m.Pharmacy).order_by(m.Pharmacy.id).all()]
        chosen = [(i, n) for i, n in shops
                  if not shop_wanted or shop_wanted.lower() in n.lower()]
        if not chosen:
            print(f"No pharmacy matches {shop_wanted!r}. On file: "
                  + ", ".join(n for _i, n in shops))
            return 1

        asked = filled = unplaced = already = 0
        for shop_id, shop_name in chosen:
            # SCOPED, OR THE QUESTION QUOTES ANOTHER PHARMACY'S AHFoZ NUMBER
            # and every fund answers "provider not launched". See
            # `a-probe-must-run-scoped`.
            tenancy.set_current_pharmacy(shop_id)
            # THE PRODUCT'S OWN READING OF "WHICH PHARMACY IS THIS", NOT A
            # SECOND ONE. The number lives in a Setting, per pharmacy, and
            # reading it unscoped once quoted pharmacy 1's number against
            # CareXpress's patients - twelve funds and 3,385 people looked
            # unlaunched and none of them was. `provider_at` is what the
            # claim itself quotes, so asking through anything else could
            # file the question under another pharmacy's provider number.
            provider = claim_switch.provider_at(db, pharmacy_id=shop_id)
            if not provider["ahfoz_number"]:
                print(f"{shop_name}: no AHFoZ number on file, so nothing can "
                      f"be asked here. Skipped.")
                continue

            q = db.query(m.Patient).filter(
                m.Patient.medical_aid_id.isnot(None),
                m.Patient.medical_aid_number != "")
            if only_id:
                q = q.filter(m.Patient.id == only_id)
            if only_aid:
                q = q.filter(m.Patient.medical_aid_id == only_aid)
            people = q.order_by(m.Patient.id).all()

            # WHO IS WORTH ASKING ABOUT. Somebody whose fund is already the
            # funder's own word needs nothing, and a scheme that routes on
            # its own was never the problem this is for.
            waiting = []
            for her in people:
                if str(getattr(her, "funder_fund_code", "") or "").strip():
                    already += 1
                    continue
                waiting.append(her)

            print(f"\n{shop_name}: {len(waiting)} patient(s) with a card and "
                  f"no fund from their medical aid"
                  + (f", {already} already answered" if already else "")
                  + ("." if write else " - DRY RUN, nothing will be asked."))

            if not write:
                # BY MEDICAL AID, NOT BY PATIENT. Whether a claim is held is
                # a property of the SCHEME, so asking it once per patient
                # would be five thousand identical answers - and the number
                # worth knowing is how many people sit behind each held
                # scheme, which is the queue this is for.
                groups: dict = {}
                for her in waiting:
                    key = (her.medical_aid_id,
                           str(getattr(her.medical_aid, "name", "") or "?"))
                    groups.setdefault(key, []).append(her)
                held_people = held_schemes = 0
                for (_aid_id, name), people in sorted(
                        groups.items(), key=lambda kv: -len(kv[1])):
                    way = claim_switch.route_in(db, people[0], "")
                    if way.usable:
                        continue
                    held_schemes += 1
                    held_people += len(people)
                    print(f"  {len(people):>5} patient(s)  {name[:34]:<34}"
                          f"  HELD: no fund")
                print()
                print(f"  {held_people} patient(s) behind "
                      f"{held_schemes} medical aid(s) whose claims are held "
                      f"for want of a fund code. Each is one question to "
                      f"their administrator.")
                continue

            for her in waiting[:limit or None]:
                scheme = her.medical_aid
                label = (f"  #{her.id:<7} {str(getattr(scheme, 'name', '') or '?')[:28]:<28}"
                         f" {str(her.medical_aid_number or '')[:14]:<14}"
                         f" dep {str(her.dependent_code or '--'):<3}")

                started = time.monotonic()
                said = None
                try:
                    said = member_standing.the_fund_before_we_need_it(
                        db, her, provider)
                except Exception as could_not:                 # noqa: BLE001
                    print(label + f"  could not ask: {could_not}")
                    continue
                asked += 1
                took = int((time.monotonic() - started) * 1000)
                if said and said.get("fund_code"):
                    filled += 1
                    print(label + f"  -> {said['fund_code']}"
                                  f"  ({said.get('administrator') or '?'})"
                                  f"  {took}ms")
                else:
                    unplaced += 1
                    print(label + f"  they did not place this membership"
                                  f"  {took}ms")

        print()
        if write:
            print(f"asked {asked}, fund named for {filled}, "
                  f"not placed for {unplaced}, already known {already}.")
            print("The named funds are written. `route_in` prefers them over "
                  "anything worked out here, so claims, prices and "
                  "fingerprints now all go to the same fund.")
        else:
            print("DRY RUN. Nothing was asked and nothing was written. "
                  "Add --write to put the question to each medical aid.")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
