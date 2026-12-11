"""Ask the medical aid who is on a membership, with no patient record at all.

    cd backend
    python -E who_is_on_this_card.py --aid 6 --member 14305110
    python -E who_is_on_this_card.py --aid 6 --member 14305110 \
        --first VANESSA --last TOKONYAI

WHY IT EXISTS. Asked, twice, and the second time with impatience:

    "are we able to figure out the suffix of a patient only after getting the
     main name of the medical aid and the medical aid number?"

    "do you need to delete her again so that i can restart?"

No. A membership enquiry needs the MEMBERSHIP NUMBER, THE SUFFIX AND THIS
PHARMACY'S AHFoZ NUMBER - nothing else. `nexus_member` puts
`"firstName": None` on the wire; the name never leaves the building. So
there is no patient to delete and nothing to restart: the question can be
asked from here, about a card, with no record of any kind involved.

This runs exactly the service the counter's control runs -
`member_identify.who_is_on_this_card` - so a difference between this and the
screen is a difference in the SCREEN, not in the thinking behind it. That is
the point: when a till says nothing happened, this says whether the machinery
can do it at all.

IT WRITES NOTHING. Not to the patient, not to the scheme. The only trace is
the gateway transaction the enquiry itself leaves, which is the record of
having asked and is read back by `last_lookups.py`.

CREDENTIALS. `app.config` loads `~/.rx5000/secrets.env`, which is the
REHEARSAL pack - and on the rehearsal estate the membership numbers are real
while the people are generated, so a name there means nothing (see
`rehearsal-members-are-word-salad`). Production lives in `secrets.prd.env`
and is loaded here only when `--prd` is passed, before `app.config` is
imported. Nothing is printed from either file.
"""
from __future__ import annotations

import os
import pathlib
import sys

_PRD = pathlib.Path.home() / ".rx5000" / "secrets.prd.env"

if "--prd" in sys.argv:
    if not _PRD.exists():
        sys.exit(f"{_PRD} not found, so there is no production pack to use.")
    for line in _PRD.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        # Set, not setdefault: the whole point of --prd is to override the
        # rehearsal pack that app.config would otherwise have reached first.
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
from app.services import member_identify                       # noqa: E402


def _be_loud() -> None:
    """Show what the product swallows.

    Nearly every failure on this path is caught on purpose - a lookup that
    cannot be put must not stop a dispensing - so the interesting errors go
    to the log and the screen says something calm. That is right at a
    counter and useless when the question IS why something is behaving
    oddly. `--loud` puts the log on stderr.

    Found needed when six enquiries were demonstrably going out, taking
    sixty-one seconds, and NOT ONE gateway row was being written: the
    lookup answered correctly and the evidence of it vanished. Nothing on
    screen said why, because nothing is meant to.
    """
    import logging
    logging.basicConfig(
        level=logging.DEBUG, stream=sys.stderr,
        format="%(levelname)s %(name)s: %(message)s")
    # The chatty ones that are never the answer here.
    for quiet in ("urllib3", "sqlalchemy.engine", "sqlalchemy.pool",
                  "asyncio", "httpx", "httpcore"):
        logging.getLogger(quiet).setLevel(logging.WARNING)


def main(argv: list[str]) -> int:
    if "--loud" in argv:
        _be_loud()

    def after(flag: str, fallback: str = "") -> str:
        if flag in argv:
            try:
                return argv[argv.index(flag) + 1]
            except IndexError:
                pass
        return fallback

    member = after("--member")
    if not member:
        print(__doc__)
        return 2
    try:
        aid_id = int(after("--aid", "0"))
    except ValueError:
        aid_id = 0
    if not aid_id:
        print("--aid needs the medical aid's id. `patient_card_out.py` "
              "prints it on a patient's card.")
        return 2

    db = SessionLocal()
    try:
        aid = db.get(m.MedicalAid, aid_id)
        if aid is None:
            print(f"No medical aid #{aid_id}.")
            return 1

        shop = after("--shop")
        shops = [(s.id, s.name) for s in
                 db.query(m.Pharmacy).order_by(m.Pharmacy.id).all()]
        chosen = None
        for shop_id, shop_name in shops:
            if shop and shop.lower() not in shop_name.lower():
                continue
            # SCOPED, OR THE PROBE QUOTES SOMEBODY ELSE'S AHFoZ NUMBER and
            # every fund answers "provider not launched". See
            # `a-probe-must-run-scoped`.
            tenancy.set_current_pharmacy(shop_id)
            chosen = (shop_id, shop_name)
            break
        if chosen is None:
            print(f"No pharmacy matches {shop!r}.")
            return 1

        print(f"Asking {aid.name} about membership {member}, as "
              f"{chosen[1]}.")
        print(f"(The name is NOT sent. It is only matched against their "
              f"answer.)\n")

        try:
            said = member_identify.who_is_on_this_card(
                db, scheme_id=aid_id, member_number=member,
                dependent_code=after("--suffix"),
                first_name=after("--first"), last_name=after("--last"))
        except member_identify.CannotIdentify as cannot:
            print(f"COULD NOT ASK: {cannot}")
            print("\nThat is OUR side. Nothing reached the medical aid.")
            return 1

        print(f"administrator   {said.get('administrator') or '(none)'}"
              f"  {said.get('administrator_name') or ''}")
        print(f"fund            {said.get('fund_code') or '(not named)'}")
        print(f"searched fully  {said.get('complete')}")
        if "--twice" in sys.argv:
            # THE SAME QUESTION AGAIN, which is what pressing Add does: the
            # server re-asks rather than trust the browser. Timed, because
            # that second round used to be a second set of funder calls.
            import time as _t
            at = _t.monotonic()
            again = member_identify.who_is_on_this_card(
                db, scheme_id=aid_id, member_number=member,
                dependent_code=after("--dep"),
                first_name=after("--first"), last_name=after("--last"))
            print(f"asked again      {again.get('calls')} time(s) in "
                  f"{(_t.monotonic() - at) * 1000:.0f}ms")
        print(f"funder asked     {said.get('calls')} time(s); "
              f"roster of {len(said.get('policy') or [])}")
        print(f"matched suffix  {said.get('matched') or '(no name match)'}")
        if "--raw" in sys.argv:
            # EXACTLY WHAT THE BROWSER IS HANDED. The patient form fills
            # itself from `found[].they_know`; if a field is missing here it
            # is missing on the screen, and no amount of front-end work puts
            # it back.
            import json as _json
            print("\n--- what the browser receives ---")
            print(_json.dumps({"calls": said.get("calls"),
                               "fund_code": said.get("fund_code"),
                               "found": said.get("found"),
                               "policy": said.get("policy"),
                               "complete": said.get("complete")},
                              indent=2, default=str)[:3000])
        print()
        found = said.get("found") or []
        if found:
            print(f"{len(found)} beneficiary(ies) answered:")
            for who in found:
                # `code`, not `suffix`, and `standing`, not `status`. Read
                # off the service rather than guessed: the first version
                # printed "suffix ??" beside every name, which reads as the
                # funder not having said - when they had, and it was the
                # one thing being asked for. The same mistake as reading
                # the gateway log with NH263's field names.
                mark = " <- this person" if who.get("is_this_person") else ""
                print(f"   code {str(who.get('code') or '??'):<4} "
                      f"{(who.get('name') or '(no name given)'):<34}"
                      f"{(who.get('standing') or who.get('state') or ''):<14}"
                      f"print:{who.get('enrolment') or 'UNKNOWN'}{mark}")
        blanks = said.get("blanks") or []
        if blanks:
            print(f"\nno answer on suffix: {', '.join(str(b) for b in blanks)}")
        print(f"\n{said.get('said') or ''}")
        print("\nNOTHING WAS WRITTEN.")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
