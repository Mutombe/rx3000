"""Which of this pharmacy's members NH263 have no fingerprint for.

    python -E tools/who_can_still_be_enrolled.py            # DATABASE_URL from the environment
    python -E tools/who_can_still_be_enrolled.py --ask 60   # how many memberships to put
    python -E tools/who_can_still_be_enrolled.py --want 10  # stop once this many are found

WHAT THIS IS FOR

An enrolment can only be demonstrated on somebody the funder has no prints
for, and that fact lives on their platform rather than here: `bioEnrolmentStatus`
comes back on the member lookup and nothing in this database records it until
somebody has already looked. So "find me another patient I can enrol" is a
question only their platform can answer, one membership at a time.

READ-ONLY, AND IT WRITES NOTHING AT EITHER END

It calls the member lookup, which is a read on their side - no claim, no
enrolment, no reversal, nothing that changes a record of theirs. On this side
it deliberately does NOT go through `member_standing.look_up`: that writes a
`gateway_transactions` row per call, and the pharmacy this is pointed at is
read-only. So it assembles the enquiry the same way and calls the adapter
directly, and the only thing that happens here is sixty SELECTs.

The consequence worth knowing: these lookups do not appear in the switch log.
That is correct - nobody at the counter asked them - and it means this tool is
for choosing a patient, never for evidence. The evidence is the lookup the
counter itself makes when the patient is chosen.

SCOPED, BECAUSE AN UNSCOPED PROBE ASKS AS SOMEBODY ELSE

`tenancy.set_current_pharmacy` is set before anything is read. Without it the
provider block carries whichever AHFoZ number a bare query happened to return,
and every fund answers "provider not launched" - which looks exactly like a
launch problem and is not one.

WHAT THE ANSWERS MEAN

  NOT_ENROLLED        usable. The funder holds no prints for this beneficiary.
  ENROLLED            already done. Useful for the other test - what their
                      platform says when the same member is enrolled twice.
  NO_READABLE_PRINTS  never ask this person for a print. Not a candidate for
                      anything, and the claim must not demand one.
  UNKNOWN             they did not say, which is not the same as "no".

No membership number, name, or identity number is printed in full for anybody
the pharmacy did not ask about: the list is the point, and the list is of
their own patients.
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
sys.stdout.reconfigure(encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("database_url", nargs="?", default="")
    ap.add_argument("--ask", type=int, default=60,
                    help="how many memberships to put to them")
    ap.add_argument("--want", type=int, default=10,
                    help="stop once this many un-enrolled members are found")
    ap.add_argument("--scheme", default="",
                    help="only patients on schemes whose name contains this")
    ap.add_argument("--pharmacy", default="",
                    help="which pharmacy is asking; part of its name is enough")
    ap.add_argument("--pharmacies", action="store_true",
                    help="list the pharmacies on this database and stop")
    args = ap.parse_args()

    url = args.database_url or os.environ.get("DATABASE_URL", "")
    if not url:
        print("No database. Put the connection string in DATABASE_URL.")
        return 2
    os.environ["DATABASE_URL"] = url

    from app import database, tenancy                           # noqa: E402
    from app.models import MedicalAid, Patient, Pharmacy        # noqa: E402
    from app.services import claim_switch, gateway        # noqa: E402

    with database.job_session() as db:
        # WHICH PHARMACY IS ASKING IS THE WHOLE QUESTION, NOT A DETAIL OF IT.
        #
        # The provider block carries an AHFoZ number, NH263 launch a provider
        # per fund against that number, and a number they have not launched
        # answers "provider not launched" on every fund there is. The first
        # run of this took the lowest id and asked as RX5000 Pharmacy Central:
        # twenty memberships, twenty refusals, and nothing in the output to
        # say that the provider rather than the members was the problem.
        shops = db.query(Pharmacy).order_by(Pharmacy.id).all()
        if not shops:
            print("No pharmacy on this database.")
            return 2
        if args.pharmacies:
            for one in shops:
                print(f"  {one.id:>3}  {one.name}")
            return 0
        if args.pharmacy:
            want = args.pharmacy.strip().lower()
            picked = [one for one in shops if want in (one.name or "").lower()]
            if len(picked) != 1:
                print(f"--pharmacy {args.pharmacy!r} matched {len(picked)} "
                      f"of {len(shops)}. They are:")
                for one in shops:
                    print(f"  {one.id:>3}  {one.name}")
                return 2
            shop = picked[0]
        elif len(shops) > 1:
            print(f"{len(shops)} pharmacies on this database, and the one "
                  f"asking decides which AHFoZ number is quoted. Name it "
                  f"with --pharmacy:")
            for one in shops:
                print(f"  {one.id:>3}  {one.name}")
            return 2
        else:
            shop = shops[0]
        tenancy.set_current_pharmacy(shop.id)
        print(f"asking as {shop.name}\n")

        provider = claim_switch.provider_at(db, pharmacy_id=shop.id)
        if not str(provider.get("ahfoz_number") or "").strip():
            print("This pharmacy has no AHFoZ number, so every fund will "
                  "answer 'provider not launched'. Nothing asked.")
            return 2

        people = (db.query(Patient)
                    .join(MedicalAid, Patient.medical_aid_id == MedicalAid.id)
                    .filter(Patient.medical_aid_number.isnot(None),
                            Patient.medical_aid_number != ""))
        if args.scheme:
            people = people.filter(MedicalAid.name.ilike(f"%{args.scheme}%"))
        people = people.order_by(Patient.id.desc()).limit(args.ask).all()
        print(f"{len(people)} membership(s) to put, {args.want} wanted\n")

        found: list[tuple] = []
        asked = skipped = 0

        for p in people:
            if len(found) >= args.want:
                break
            scheme = p.medical_aid
            way = claim_switch.route_in(db, p, "")
            if not way.usable:
                skipped += 1
                continue
            adapter = gateway.ADAPTERS.get((way.funder.switch_id or "").upper())
            if adapter is None or adapter.switch_id == "SIMULATOR":
                skipped += 1
                continue

            suffix = str(p.dependent_code or "").strip()
            enquiry = {
                "member": {"policy_number": str(p.medical_aid_number).strip(),
                           "dependent_code": suffix,
                           "national_id": str(p.id_number or "").strip()},
                "provider": provider,
                "expect": {"first_name": p.first_name, "last_name": p.last_name},
            }
            asked += 1
            started = time.monotonic()
            try:
                answer = adapter.eligibility(enquiry, way.funder)
            except Exception as exc:                            # noqa: BLE001
                # THEIR WORDS, NOT THE EXCEPTION'S CLASS NAME. The first
                # version printed `GatewayError` twenty times, which says only
                # that something went wrong and hides the one thing that tells
                # "this provider is not launched for that fund" apart from
                # "there are no NH263 credentials on this machine" and from a
                # refusal that is genuinely about the member. All three read
                # identically without the code.
                code = getattr(exc, "code", "") or exc.__class__.__name__
                why = getattr(exc, "detail", "") or str(exc)
                print(f"  {p.id:>5}  {scheme.name[:22]:22}  "
                      f"not answered: {code} - {why[:90]}")
                continue
            took = time.monotonic() - started

            said = (answer or {}).get("member_standing") or {}
            bio = said.get("biometric") or {}
            state = str(bio.get("state") or "UNKNOWN")
            standing = str(said.get("standing") or "UNKNOWN")
            theirs = said.get("member") or {}
            named = " ".join(x for x in (theirs.get("first_name"),
                                         theirs.get("last_name")) if x)

            mark = {"NOT_ENROLLED": "CAN BE ENROLLED",
                    "ENROLLED": "already enrolled",
                    "NO_READABLE_PRINTS": "no readable prints - never ask",
                    "UNKNOWN": "they did not say"}.get(state, state)
            print(f"  {p.id:>5}  {scheme.name[:22]:22}  {standing:10}  "
                  f"{mark:22}  {took:4.1f}s  {named or '(no name returned)'}")

            if state == "NOT_ENROLLED" and standing == "ACTIVE":
                found.append((p.id, f"{p.first_name} {p.last_name}",
                              p.medical_aid_number, suffix or "00",
                              scheme.name))

        print(f"\n{asked} asked, {skipped} on schemes with no NH263 route, "
              f"{len(found)} that can be enrolled\n")
        for pid, name, member, suffix, scheme in found:
            print(f"  patient {pid}  {name}  {member}/{suffix}  {scheme}")
        if not found:
            print("  None of the memberships asked came back active with no "
                  "prints on record. Widen it with --ask, or name a scheme "
                  "with --scheme.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
