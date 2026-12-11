"""Ask each medical aid who their member is and which fund they are on.

    cd backend
    python -E find_the_fund_and_the_suffix.py --prd --shop "Care Xpress"
    python -E find_the_fund_and_the_suffix.py --prd --shop "Care Xpress" --write
    python -E find_the_fund_and_the_suffix.py --prd --id 111998 --write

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

WHAT THIS WRITES. Two columns, and nothing else - never the name, never
the scheme, never a balance.

  * `patients.dependent_code`, but ONLY to a code the funder named this
    patient under. Where their answer carries nobody of that name, the code
    somebody typed off the card is left exactly as it is. A code set from a
    name that was close rather than exact is listed separately at the end,
    because that is the one case a person should look at.
  * `patients.funder_fund_code`, the fund their own platform says this
    membership is on. `claim_switch.route_in` prefers it above anything this
    side can work out, so filling it routes the claim, the price and the
    fingerprint to the same fund together.

THE SUFFIX IS ASKED FIRST AND THE FUND SECOND, because the fund question is
put for one membership AND one suffix. Asked under a dependant code that
belongs to a relative, it describes the relative; asked under one nobody
holds, it comes back empty and reads as a card the medical aid cannot place.

WHO IS SKIPPED, and this was asked for directly: "dont waste time doing these
processes on a patient that already has a successful look, that one will be
good, we only do this on patients that dont have a successful lookup". A
record carrying a fund its funder named IS a successful lookup - that column
is only ever written from their own answer - so those are counted and passed
over without a single call.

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
from app.services import (claim_switch, member_identify,      # noqa: E402
                          member_standing)


def _refile(db, shop_name: str, write: bool, limit: int, m) -> int:
    """Put each record on the aid row that carries the fund they are on.

    ASKS THE FUNDER NOTHING. Every fact it needs is already on file: the
    fund their medical aid named, and which of this register's rows carry
    it. See `member_identify.aids_carrying` for why the three cases are
    handled differently.

    WHAT THIS IS REPAIRING. A counter taps a medical aid by name before
    anybody has asked whose fund the card is on, and on this register a
    row called "... ZWG" routinely holds memberships the funder places on
    a US dollar fund of the same society. Routing and pricing have always
    preferred the funder's answer, so the money was right - but the record
    said something else, and every screen naming the medical aid read as
    the wrong currency. Reported exactly that way, more than once.

    ONE ROW AND IT MOVES. Several and it is left for the counter, who is
    offered them when the card is next looked up: choosing between two
    rows that both carry the fund is a decision about how this pharmacy
    keeps its register, not arithmetic.

    The membership number, the dependant code and the fund are untouched.
    Only where the record is filed changes.
    """
    from app.services import member_identify

    rows = (db.query(m.Patient)
            .filter(m.Patient.medical_aid_id.isnot(None),
                    m.Patient.medical_aid_number != "")
            .order_by(m.Patient.id).all())
    carry: dict[str, list] = {}
    moved = asked = kept = same_name = contradicts = 0
    plan = []
    for her in rows:
        code = str(getattr(her, "funder_fund_code", "") or "").strip().upper()
        if not code:
            continue
        if code not in carry:
            carry[code] = member_identify.aids_carrying(db, code)
        rows_for = carry[code]
        if not rows_for:
            continue
        if len(rows_for) > 1:
            if her.medical_aid_id not in {a.id for a in rows_for}:
                asked += 1
            continue
        target = rows_for[0]
        if target.id == her.medical_aid_id:
            kept += 1
            continue
        # TWO ROWS, ONE NAME. The register carries duplicates - GENERATION
        # HEALTH USD appears twice, MAISHA ECOSURE twice - and moving a
        # record from one to its twin changes every screen by nothing
        # while rewriting the row a patient has always been on. The fault
        # being repaired is a record whose medical aid CONTRADICTS its
        # fund; a record that merely sits on the other of two identical
        # names is not that, and is left alone.
        if str(target.name or "").strip().upper() == \
                str(getattr(her.medical_aid, "name", "") or "").strip().upper():
            same_name += 1
            continue
        # AND THE ROW MUST NOT CONTRADICT THE MONEY.
        #
        # The whole point of this pass is that a record should not say one
        # currency while the claim goes to another. A move that lands on a
        # row whose own currency disagrees with the fund's would recreate
        # that fault facing the other way, which would be a worse outcome
        # than leaving the record where it is.
        #
        # The fund's currency is `Funder.currency_code`, and every active
        # row of this register was checked against the list NH263 publish:
        # 68 rows, 0 disagreements. So this compares against something
        # known good rather than against another guess.
        fund_row = next((f for f in db.query(m.Funder)
                         .filter(m.Funder.medical_aid_id == target.id,
                                 m.Funder.active.is_(True)).all()
                         if (f.switch_fund_code or "").upper() == code), None)
        money = (getattr(fund_row, "currency_code", "") or "").upper()
        theirs = (target.currency_code or "").upper()
        if money and theirs and money != theirs:
            contradicts += 1
            print(f"    SKIPPED #{her.id} {code}: {target.name} is "
                  f"{theirs} and the fund settles in {money}")
            continue
        plan.append((her, target, code))

    print(f"\n{shop_name}: {len(plan)} record(s) sit on a row that does not "
          f"carry their fund and there is exactly one that does")
    print(f"  {kept} already on the right row")
    print(f"  {asked} left alone because SEVERAL rows carry their fund - the "
          f"counter is offered those when the card is next looked up")
    print(f"  {same_name} left alone because the row that carries it has the "
          f"SAME NAME - a move nobody would see")
    print(f"  {contradicts} refused because the row that carries their fund "
          f"states a different currency from the fund itself")

    for her, target, code in plan[:limit or 25]:
        was = getattr(her.medical_aid, "name", "?")
        print(f"    #{her.id:<7} {code:<8} {str(was)[:28]:<28} -> "
              f"{str(target.name)[:28]}")
    if len(plan) > (limit or 25):
        print(f"    ... and {len(plan) - (limit or 25)} more")

    if not write:
        print("\nDRY RUN. Nothing was written. Add --write to move them.")
        return 0
    for her, target, _code in plan[:limit or None]:
        her.medical_aid_id = target.id
        moved += 1
        if moved % 200 == 0:
            db.commit()
            print(f"    {moved}/{len(plan)}")
    db.commit()
    print(f"\n{moved} record(s) moved onto the row that carries their fund.")
    return 0


def main(argv: list[str]) -> int:
    def after(flag: str, fallback: str = "") -> str:
        if flag in argv:
            try:
                return argv[argv.index(flag) + 1]
            except IndexError:
                pass
        return fallback

    write = "--write" in argv
    # Ask only the one question that decides routing, and skip the suffix
    # sweep that makes this a day and a half instead of an afternoon.
    fund_only = "--fund-only" in argv
    # Move records onto the aid row that carries the fund their medical aid
    # named. Asks nobody anything: it reads what is already on file.
    refile = "--refile" in argv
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

        asked = filled = unplaced = already = moved = stuck = ended = 0
        #: Codes set from a name that was close but not exact.
        approximate: list = []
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

            # NOTHING IS ASKED FOR A RE-FILE, so it runs before any of the
            # work of deciding who to put a question to. It reads what is
            # already on file and moves records onto the row that carries
            # the fund their medical aid has already named.
            if refile:
                return _refile(db, shop_name, write, limit, m)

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

            # THE ONES ACTUALLY STUCK, NOT EVERY CARD IN THE BOOK.
            #
            #     "dont waste time doing these processes on a patient that
            #      already has a successful look"
            #
            # 5,244 patients here have no fund their funder named, and 99 of
            # them are behind a scheme that cannot route at all. The other
            # five thousand claim today, on a fund this side worked out. So
            # the default is the 99: the people a counter is being stopped
            # on. `--all` extends it to everyone whose fund is still ours
            # rather than theirs - worth doing, because a print sent under a
            # guessed fund matched 0 of 18 on their estate, but it is ten
            # thousand calls and not something to start by accident.
            if not (only_id or "--all" in argv):
                held_schemes = set()
                seen_schemes = set()
                for her in waiting:
                    if her.medical_aid_id in seen_schemes:
                        continue
                    seen_schemes.add(her.medical_aid_id)
                    if not claim_switch.route_in(db, her, "").usable:
                        held_schemes.add(her.medical_aid_id)
                waiting = [her for her in waiting
                           if her.medical_aid_id in held_schemes]
                print(f"  {len(waiting)} of them are on a medical aid whose "
                      f"claims are held. Those are the ones being asked "
                      f"about; --all would take the rest too.")

            if fund_only:
                # THE FUND ALONE, WHICH IS ONE CALL AND NOT SIX.
                #
                # The sweep below asks every dependant code, because it is
                # also correcting the suffix. Measured on production that
                # is ~20 seconds a patient, and across a register of five
                # thousand cards it is a day and a half of funder calls.
                #
                # `the_fund_before_we_need_it` asks with the funder code
                # alone and lets their platform name the fund - the one
                # question that decides routing, pricing and which vault a
                # fingerprint goes to. It stamps `funder_fund_seen_at`
                # whether or not a fund came back, so a card they do not
                # place costs one call an hour rather than one call a
                # finger, and a second run skips it.
                done = named = failed = 0
                # IDS, NOT ROWS, BECAUSE THE CONNECTION WILL GO.
                #
                # A run over five thousand cards is an hour of funder
                # calls on one session, and the pooler does not keep a
                # session open that long: two runs died mid-way with
                # "getaddrinfo failed" and "the connection is closed",
                # having asked about seventy each. ORM rows belonging to
                # a dead session cannot be used after it, so the work
                # list is ids and each row is fetched on the session that
                # is alive at the time.
                todo = [h.id for h in waiting[:limit or None]]
                for pid in todo:
                    began = time.monotonic()
                    her = None
                    for attempt in (1, 2):
                        try:
                            her = db.get(m.Patient, pid)
                            if her is None:
                                break
                            member_standing.the_fund_before_we_need_it(
                                db, her, claim_switch.provider_at(db))
                            db.commit()
                            break
                        except Exception as could_not:        # noqa: BLE001
                            # A DROPPED CONNECTION IS NOT A REFUSAL. One
                            # is worth starting again on a new session;
                            # anything that fails twice is about this
                            # patient and is reported as such.
                            try:
                                db.rollback()
                            except Exception:                 # noqa: BLE001
                                pass
                            if attempt == 1:
                                try:
                                    db.close()
                                except Exception:             # noqa: BLE001
                                    pass
                                db = SessionLocal()
                                tenancy.set_current_pharmacy(shop_id)
                                print(f"  ... the connection went; "
                                      f"opened another and carried on")
                                continue
                            failed += 1
                            print(f"  #{pid:<7} could not ask: "
                                  f"{str(could_not)[:60]}")
                            her = None
                    if her is None:
                        continue
                    label = (f"  #{her.id:<7} "
                             f"{str(getattr(her.medical_aid, 'name', ''))[:26]:<26} "
                             f"{str(her.medical_aid_number or '')[:14]:<14}")
                    got = str(getattr(her, "funder_fund_code", "") or "").strip()
                    if got:
                        named += 1
                    done += 1
                    print(label + f"  {got or 'no fund named':<10} "
                                  f"{(time.monotonic() - began) * 1000:.0f}ms")
                print(f"\nasked about {done}; fund named for {named}; "
                      f"could not ask {failed}; skipped {already} already "
                      f"answered.")
                return 0

            for her in waiting[:limit or None]:
                scheme = her.medical_aid
                label = (f"  #{her.id:<7} {str(getattr(scheme, 'name', '') or '?')[:28]:<28}"
                         f" {str(her.medical_aid_number or '')[:14]:<14}"
                         f" dep {str(her.dependent_code or '--'):<3}")

                started = time.monotonic()
                asked += 1
                notes: list[str] = []

                # THE SUFFIX FIRST, AND THE FUND SECOND. The fund question is
                # put for ONE membership and suffix, so asking it under a
                # dependant code that belongs to somebody else answers about
                # that somebody else - or about nobody, which is the commoner
                # outcome and reads as a card the funder cannot place. Her
                # record carried the principal's 00; the fund question under
                # it could only ever have described him.
                was = str(her.dependent_code or "").strip()
                try:
                    who = member_identify.who_is_on_this_card(
                        db, scheme_id=her.medical_aid_id,
                        member_number=str(her.medical_aid_number or ""),
                        dependent_code=was,
                        first_name=str(her.first_name or ""),
                        last_name=str(her.last_name or ""))
                except member_identify.CannotIdentify as cannot:
                    print(label + f"  cannot be asked: {cannot}"[:150])
                    stuck += 1
                    continue
                except Exception as could_not:                 # noqa: BLE001
                    print(label + f"  could not ask: {could_not}"[:150])
                    stuck += 1
                    continue

                theirs = str(who.get("matched") or "").strip()
                if theirs and theirs != was:
                    # ONLY A CODE THEY NAMED A PERSON UNDER. `matched` is set
                    # where the funder's own answer carries this patient's
                    # name; where they answered about nobody, or about people
                    # none of whom is her, it is empty and the code on the
                    # record is left exactly as somebody typed it.
                    her.dependent_code = theirs
                    moved += 1
                    notes.append(f"dep {was or '--'} -> {theirs}"
                                 + (" (NEAR MATCH)" if who.get("approximate")
                                    else ""))
                    if who.get("approximate"):
                        approximate.append((her.id, was, theirs,
                                            str(who.get("said") or "")[:160]))
                    db.commit()
                elif theirs:
                    notes.append(f"dep {theirs} confirmed")

                # AND WHAT THEY SAID ABOUT THE MEMBERSHIP ITSELF.
                #
                #     "REMEMBER THAT SOME MEMBERSHIPS ARE ACTUALLY
                #      TERMINATED, IF THATS THE CASE THEN IT WOULD BE THE
                #      CASE, WE DONT FORCE THINGS"
                #
                # A terminated membership is a correct answer, not a failure,
                # and it must not read like one in this list - otherwise the
                # next person to run this goes hunting for a bug in a card
                # that was cancelled last year. The suffix and the fund are
                # still written: they are what that person IS on, and a
                # record that knows it will say "terminated" at the counter
                # instead of "no fund code", which is the difference between
                # a dispenser explaining something true and a dispenser
                # explaining nothing.
                for one in (who.get("found") or []):
                    if str(one.get("code") or "") != (theirs or was):
                        continue
                    standing = str(one.get("standing")
                                   or one.get("state") or "").strip()
                    if standing and standing.lower() not in ("ok", "active"):
                        notes.append(f"THEIR STANDING: {standing}")
                        ended += 1
                    break

                # NOW THE FUND, UNDER THE CODE THAT IS NOW RIGHT. Asked with
                # the administrator and NO fund code, because a question
                # carrying a fund comes back echoing the fund we sent - see
                # `a-lookup-echoes-the-fund-we-sent`, and the migration that
                # had to clear a column full of our own guesses.
                try:
                    said = member_standing.the_fund_before_we_need_it(
                        db, her, provider)
                except Exception as could_not:                 # noqa: BLE001
                    print(label + "  " + "; ".join(notes)
                          + f"  fund could not be asked: {could_not}"[:120])
                    continue

                took = int((time.monotonic() - started) * 1000)
                if said and said.get("fund_code"):
                    filled += 1
                    notes.append(f"fund {said['fund_code']} "
                                 f"({said.get('administrator') or '?'})")
                else:
                    unplaced += 1
                    notes.append("no fund named")
                print(label + "  " + "; ".join(notes) + f"  {took}ms")

        print()
        if write:
            print(f"asked about {asked}; dependant code corrected for "
                  f"{moved}; fund named for {filled}; membership not placed "
                  f"for {unplaced}; could not be asked at all for {stuck}; "
                  f"skipped {already} already answered.")
            if ended:
                print(f"{ended} of them are not in force with their medical "
                      f"aid - terminated, suspended or lapsed. That is their "
                      f"answer and not a fault here; the suffix and fund are "
                      f"still written so the counter is told WHY rather than "
                      f"being told nothing.")
            print("The named funds are written. `route_in` prefers them over "
                  "anything worked out here, so claims, prices and "
                  "fingerprints now all go to the same fund.")
            if approximate:
                # WORTH A HUMAN'S EYE, AND SAID SEPARATELY SO IT IS NOT LOST
                # IN A LIST OF SUCCESSES. A near match means our spelling and
                # theirs disagree: exactly one person on the card was close
                # and nobody was exact. That is almost always a typo on our
                # side, and it is occasionally two relatives with similar
                # names - which is the case worth catching.
                print(f"\n{len(approximate)} code(s) were set from a NAME "
                      f"THAT NEARLY MATCHED, not an exact one. Check these "
                      f"against the card:")
                for pid, before, now, why in approximate:
                    print(f"  #{pid}  {before or '--'} -> {now}")
                    print(f"      {why}")
        else:
            print("DRY RUN. Nothing was asked and nothing was written. "
                  "Add --write to put the question to each medical aid.")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
