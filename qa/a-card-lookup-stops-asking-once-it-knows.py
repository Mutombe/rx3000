"""The card sweep stops when the funder has answered, and tries the number
   the card may really carry.

WHAT WAS REPORTED

    "why are we getting these responses sometimes when we put the medical
     aid and medical aid number ... i thought we had a perfect/sick lookup
     system, then why is it only working 'sometimes' ... is it funder
     mismatching?"

Two screenshots, two DIFFERENT failures, and only one of them intermittent.

  "FLIMAS MANUAL are answering slowly, so the search stopped before it had
   asked every dependant code."

    A TIMEOUT, and an architectural one. The sweep asks 00..05 one after
    another inside a single `gateway.LOOKUP_BUDGET_SECONDS` budget of
    twelve. At roughly two seconds a call, six calls IS twelve seconds, so
    whether it finished came down to the funder's latency that minute.

    It already stopped early when it found the person it was looking for -
    but only `looking_for_a_name`, and the New Patient form asks for the
    aid and the number before anybody types a name. The commonest case was
    the one with no early exit at all.

  "FIRST MUTUAL HEALTH ZWG have nobody on this membership number under 00,
   01, 02, 03, 04, 05."

    NOT the same thing: a completed sweep that found nobody. And not funder
    mismatching either - `_a_row_that_can_ask` states the premise this rests
    on, that "an enquiry is answered by the administrator and every fund of
    a society shares one".

WHAT WAS CHANGED, AND WHY NOT THREADS

The obvious fix for a budget spent on six sequential calls is to make them
concurrent. It was not taken: `_ask_the_funder` reads through the
SQLAlchemy session - `db.query(Funder)` and `claim_switch.route_in` - and a
session is not thread safe, while giving each thread its own would put the
tenant and branch context into exactly the trap
`a-dependency-cannot-set-the-handlers-tenant` is about.

The cheaper answer was already in the reply. `nexus_member` describes a
roster as listing "every beneficiary on the membership - suffix, name and
date of birth", so ONE answer carrying it makes the other five redundant.
The sweep used that roster only after the loop; it now stops on it.

And the second change: a dependant code glued on with no separator.
`split_membership` needs a hyphen or a slash and says why - a space is
formatting, and splitting "123 456 789" would make 789 a dependant code.
A card written 2312900102 for 23129001/02 is therefore asked six times at
two digits too long, and the counter is told to re-read a good card.
"""
from __future__ import annotations

import os
import pathlib
import subprocess
import sys
import tempfile
from types import SimpleNamespace

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRATCH = (pathlib.Path(tempfile.gettempdir())
           / f"rx-card-sweep-{os.getpid()}.db")
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
sys.path.insert(0, str(ROOT / "backend"))
if SCRATCH.exists():
    SCRATCH.unlink()

from app import models, tenancy                                # noqa: E402
from app.database import Base, engine, job_session             # noqa: E402
from app.services import member_identify, member_standing      # noqa: E402

Base.metadata.create_all(engine)

SWITCH = "HEALTH_263"

FAMILY = [
    {"suffix": "00", "first_name": "TENDAI", "last_name": "MOYO"},
    {"suffix": "01", "first_name": "RUMBI", "last_name": "MOYO"},
    {"suffix": "02", "first_name": "FARAI", "last_name": "MOYO"},
]


def a_scheme(db):
    """One medical aid with a routable fund, which is all the sweep needs."""
    # An AHFoZ number, because the enquiry carries one and the service
    # refuses outright without it - see .
    shop = models.Pharmacy(name="Rushinga Pharmacies")
    db.add(shop)
    db.commit()
    tenancy.set_current_pharmacy(shop.id)
    aid = models.MedicalAid(name="FIRST MUTUAL HEALTH", scheme_code="FMHZWA",
                            currency_code="ZWG")
    db.add(aid)
    db.commit()
    db.add(models.Funder(funder_id="FMHZW", medical_aid_id=aid.id,
                         name="FIRST MUTUAL HEALTH", switch_fund_code="FMHZW",
                         switch_funder_code="FMH", switch_id=SWITCH,
                         currency_code="ZWG", active=True))
    db.commit()
    return aid.id


def sweep(db, scheme_id, answers, *, number="14305110", first="", last=""):
    """THE REAL ENTRY POINT, over a scripted funder, counting the calls.

    `member_standing.look_up` is the one door every enquiry goes through -
    see the `ask` closure inside `who_is_on_this_card` - so replacing it
    scripts the funder and leaves every line of the sweep itself running
    for real, including the two being tested.
    """
    asked: list[tuple[str, str]] = []
    was = member_standing.look_up
    # The pharmacy's own AHFoZ number, which the enquiry carries and the
    # service refuses outright without. It is read through
    # `claim_switch.provider_at`, and where it comes from is not what is
    # being tested here.
    was_provider = member_identify.claim_switch.provider_at
    member_identify.claim_switch.provider_at = lambda *a, **k: {
        "ahfoz_number": "270822", "name": "Rushinga Pharmacies"}

    def fake(_db, patient, _provider, *, fresh=False):
        num = str(getattr(patient, "medical_aid_number", "") or "")
        code = str(getattr(patient, "dependent_code", "") or "")
        asked.append((num, code))
        return answers(num, code)

    member_standing.look_up = fake
    try:
        got = member_identify.who_is_on_this_card(
            db, scheme_id=scheme_id, member_number=number,
            first_name=first, last_name=last)
    finally:
        member_standing.look_up = was
        member_identify.claim_switch.provider_at = was_provider
    return got, asked


def checks() -> list[str]:
    wrong: list[str] = []
    db = job_session()
    scheme_id = a_scheme(db)

    def say(ok: bool, what: str) -> None:
        print(("  OK   " if ok else "   X   ") + what)
        if not ok:
            wrong.append(what)

    # ---- 1. A ROSTER ENDS THE SWEEP ----------------------------------
    #
    # No name typed, which is the New Patient form's own order and the case
    # that had no early exit at all.
    def with_roster(num, code):
        return {"member": {"first_name": "TENDAI", "last_name": "MOYO"},
                "standing": "ACTIVE", "asked_under": code,
                "policy": FAMILY}

    got, asked = sweep(db, scheme_id, with_roster)
    say(len(asked) == 1,
        f"one answer carrying the whole family ends the sweep "
        f"(asked {len(asked)} time(s), was six)")
    say(got.get("complete") is True,
        "and the sweep reports itself complete, so nobody is told the "
        "funder was slow")
    codes = sorted(p["code"] for p in got.get("found") or [])
    say(codes == ["00", "01", "02"],
        f"and every beneficiary on the roster is offered, not just the one "
        f"asked about (got {codes})")

    # ---- 1b. A ROSTER OF ONE IS NOT A FAMILY -------------------------
    #
    # THE FAULT THIS GUARD MISSED, and shipped. Their reply carries a
    # `dependants` list that echoes the beneficiary ASKED ABOUT, not the
    # policy. Read off the wire for membership 14305110: asked under 00 it
    # holds one person, the principal; asked under 01 it holds one person,
    # a dependant. Treating that as "they named the family" stopped the
    # sweep at the first code that answered, and the counter saw one
    # member where there are three.
    #
    # The scripted funder above returns a roster of THREE on every call,
    # so it could never have caught this. A guard whose fixture is more
    # generous than the real service proves only that the fixture agrees.
    def echoes_the_one_asked(num, code):
        if code not in ("00", "01", "02"):
            return {"member": {}, "standing": "", "asked_under": code}
        who = FAMILY[int(code)]
        return {"member": who, "standing": "ACTIVE", "asked_under": code,
                # ONE ENTRY: themselves. This is what NH263 really sends.
                "policy": [who]}

    got, asked = sweep(db, scheme_id, echoes_the_one_asked)
    codes = sorted(p["code"] for p in got.get("found") or [])
    say(codes == ["00", "01", "02"],
        f"a reply naming only the beneficiary asked about does NOT end the "
        f"sweep, so the rest of the family is still found (got {codes})")
    say(len(asked) >= 3,
        f"and the codes after the first answer are actually put "
        f"(asked {len(asked)})")

    # ---- 2. WITHOUT A ROSTER IT STILL SWEEPS -------------------------
    def no_roster(num, code):
        if code != "02":
            return {"member": {}, "standing": "", "asked_under": code}
        return {"member": {"first_name": "FARAI", "last_name": "MOYO"},
                "standing": "ACTIVE", "asked_under": code}

    got, asked = sweep(db, scheme_id, no_roster)
    say(len(asked) >= 6,
        f"a funder that answers one code at a time is still asked every "
        f"one (asked {len(asked)})")
    say(any(p["code"] == "02" for p in got.get("found") or []),
        "and the one who answered is found")

    # ---- 2b. THE SAME CARD TWICE IS NOT TWO ROUNDS OF CALLS ---------
    #
    # The sweep sent `fresh=True`, which walks past the held answer. That
    # cost a full second round for the commonest pair of actions there is:
    # search a card, then press Add - because the server re-asks rather
    # than trust the browser with a name and a birth date.
    #
    # Measured at the counter it is the difference between ~4s and 471ms.
    say(member_identify.who_is_on_this_card.__defaults__ is not None
        or "fresh" in member_identify.who_is_on_this_card.__kwdefaults__,
        "the search takes a `fresh` flag at all")
    say(member_identify.who_is_on_this_card.__kwdefaults__.get("fresh")
        is False,
        "and asks out of the held answer by default, so searching a card "
        "and then adding them is one round of calls, not two")
    import inspect
    body = inspect.getsource(member_identify.who_is_on_this_card)
    say("fresh=fresh" in body,
        "the flag reaches the funder call rather than being accepted and "
        "ignored")

    # ---- 3. THE GLUED SUFFIX, WITH NO SEPARATOR ----------------------
    #
    # 2312900102 is 23129001 under dependant 02. Nothing answers on the
    # long number; the short one does.
    def only_the_short_one(num, code):
        if num == "23129001" and code == "02":
            return {"member": {"first_name": "TENDAI", "last_name": "MOYO"},
                    "standing": "ACTIVE", "asked_under": "02"}
        return {"member": {}, "standing": "", "asked_under": code}

    got, asked = sweep(db, scheme_id, only_the_short_one,
                       number="2312900102")
    people = got.get("found") or []
    say(len(people) == 1,
        f"a code glued to the number with no separator is still found "
        f"(got {len(people)} person/people)")
    if people:
        say(people[0]["number"] == "23129001",
            f"and the SHORTER number is what comes back, because it is the "
            f"one the funder answered on (got {people[0]['number']!r})")
    say(("23129001", "02") in asked,
        "the shortened number was actually asked")

    # AND ONLY WHERE THE TAIL COULD BE A CODE. "...54" is not a dependant
    # code, so nothing extra is asked and no budget is spent guessing.
    def nobody(num, code):
        return {"member": {}, "standing": "", "asked_under": code}

    got, asked = sweep(db, scheme_id, nobody, number="13156354")
    say(all(num == "13156354" for num, _ in asked),
        f"a tail that is not a dependant code is not guessed at "
        f"(asked {sorted({n for n, _ in asked})})")

    db.close()
    return wrong


PLANTS = {
    "keepasking": ("backend/app/services/member_identify.py",
                   "        if roster:\n            break",
                   "        if roster:\n            pass"),
    "dropfamily": ("backend/app/services/member_identify.py",
                   "    for one in roster:\n"
                   "        at = str(one.get(\"suffix\") or \"\").strip()\n"
                   "        if not at or at in seen:\n"
                   "            continue",
                   "    for one in roster:\n"
                   "        at = str(one.get(\"suffix\") or \"\").strip()\n"
                   "        if True:\n"
                   "            continue"),
    "oneisafamily": ("backend/app/services/member_identify.py",
                     '        if len(answer.get("policy") or []) > 1:',
                     '        if len(answer.get("policy") or []) > 0:'),
    "alwaysfresh": ("backend/app/services/member_identify.py",
                    "            provider, fresh=fresh)",
                    "            provider, fresh=True)"),
    "noshort": ("backend/app/services/member_identify.py",
                "    if not found and complete and len(number) > 2:",
                "    if False:"),
}


def plant(which: str) -> int:
    path, before, after = PLANTS[which]
    target = ROOT / path
    raw = target.read_bytes()
    flat = raw.decode("utf-8").replace("\r\n", "\n")
    if before not in flat:
        print(f"PLANT NOT APPLIED - what \"{which}\" plants against has moved")
        return 1
    target.write_text(flat.replace(before, after, 1), encoding="utf-8",
                      newline="")
    try:
        env = {**os.environ}
        env.pop("DATABASE_URL", None)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        run = subprocess.run([sys.executable, "-E", str(pathlib.Path(__file__))],
                             capture_output=True, text=True, env=env, cwd=ROOT)
    finally:
        target.write_bytes(raw)
    if run.returncode == 0:
        print(f"PLANT NOT CAUGHT - \"{which}\" changed nothing this measures")
        return 1
    said = [ln for ln in run.stdout.splitlines() if ln.startswith("   X")]
    print(f"plant \"{which}\" caught:")
    print("  " + (said[0].strip() if said else run.stdout[-300:]))
    return 0


def main() -> int:
    if "--plant" in sys.argv:
        at = sys.argv.index("--plant")
        which = sys.argv[at + 1] if len(sys.argv) > at + 1 else ""
        if which not in PLANTS:
            print(f"PLANT NOT KNOWN: {which!r}. One of {list(PLANTS)}")
            return 1
        return plant(which)
    wrong = checks()
    if wrong:
        print(f"\nFAIL the card sweep asks more than it needs to, or less "
              f"({len(wrong)} wrong)")
        return 1
    print("\nok   the sweep stops once the funder has named the family, and "
          "tries the number the card may really carry")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    finally:
        if SCRATCH.exists():
            try:
                SCRATCH.unlink()
            except OSError:
                pass
