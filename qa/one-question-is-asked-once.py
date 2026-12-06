"""The same enquiry, twice in a breath, costs one round trip - not two.

    "still taking long to load, dont you have backgound tasks, queues and
     all kinds of machanisms to make the loading instant"

WHAT THIS ANSWERS AND WHAT IT CANNOT. The floor is one round trip to
NH263: 0.9s when they answer, 2.6-2.8s when they refuse, and occasionally
a timeout. No cache makes a card nobody has ever asked about instant.

What was above that floor was ours. `who_is_on_this_card` sweeps six
dependant codes and calls `member_standing.look_up` once per code; that
function then tries the filed code AND 01 AND 00 on each of them. Measured
on a membership number with a typo in it: TWELVE enquiries where two would
do, seventeen seconds, the same failing question put six times - and the
repeated one is the slow refusal, not the fast answer.

PRUNING THE WALK WAS TRIED FIRST AND BROKE THE LOOKUP OUTRIGHT: with the
inner guesses removed, a card that resolves perfectly returned nobody. The
walk is load-bearing in ways its shape does not show. So the duplication is
answered where it is unambiguous instead - an identical question inside
`ASK_AGAIN_AFTER` gets the identical answer, and the walk is untouched.

THE THREE RULES THIS GUARDS, each of which is a real failure if broken:

  * the same question twice is one call, or the sweep pays six times for
    one refusal;
  * a REFUSAL is held, because that is the expensive one - holding only
    successes would have left the whole fault in place;
  * a TIMEOUT is never held, because it is about the minute and not about
    the membership, and holding one turns a blip into forty-five seconds
    of a counter being told the same lie.

No network and no database.
"""
from __future__ import annotations

import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "backend"))

MEMBER = HERE.parent / "backend" / "app" / "services" / "nexus_member.py"


def _body(number="14305110", suffix="01", funder="FMH", fund=""):
    return {"operation": "MEMBER_LOOKUP", "funderCode": funder,
            "fundCode": fund, "lookupBy": "MEMBER_NUMBER",
            "practiceNumber": "270822", "testIndicator": "N",
            "authKey": "secret-and-not-part-of-the-question",
            "member": {"memberNumber": number, "memberSuffix": suffix,
                       "nationalId": None}}


class _Refusal(Exception):
    """Shaped like a GatewayError the funder actually answered with."""
    answered = True
    code = "MEMBER_NOT_COVERED"


class _Dropped(Exception):
    """Shaped like a transport failure: nobody answered anything."""
    answered = False


def _with(nm, monkey):
    """Swap the one call that reaches the network."""
    from app.services import nexus
    was = nexus.call
    nexus.call = monkey
    return was


def the_same_question_is_asked_once(nm) -> list[str]:
    nm.forget_what_was_asked()
    calls = []
    from app.services import nexus
    was = _with(nm, lambda path, body, timeout=0: (calls.append(1), {"ok": 1})[1])
    try:
        nm.ask(_body()); nm.ask(_body()); nm.ask(_body())
    finally:
        nexus.call = was
    if len(calls) != 1:
        return [f"three identical enquiries made {len(calls)} round trips. "
                f"The sweep puts the same question six times over."]
    return []


def a_refusal_is_held_because_it_is_the_slow_one(nm) -> list[str]:
    nm.forget_what_was_asked()
    calls = []
    from app.services import nexus

    def refuse(path, body, timeout=0):
        calls.append(1)
        raise _Refusal("not covered")

    was = _with(nm, refuse)
    try:
        for _ in range(4):
            try:
                nm.ask(_body())
            except _Refusal:
                pass
    finally:
        nexus.call = was
    if len(calls) != 1:
        return [f"four identical refusals cost {len(calls)} round trips. "
                f"Their refusal takes 2.6-2.8s against 0.9s for an answer, "
                f"so holding only the successes would have left the whole "
                f"fault in place."]
    return []


def a_dropped_call_is_never_held(nm) -> list[str]:
    nm.forget_what_was_asked()
    calls = []
    from app.services import nexus

    def drop(path, body, timeout=0):
        calls.append(1)
        raise _Dropped("connection reset")

    was = _with(nm, drop)
    try:
        for _ in range(3):
            try:
                nm.ask(_body())
            except _Dropped:
                pass
    finally:
        nexus.call = was
    if len(calls) != 3:
        return [f"a dropped call was held: {len(calls)} round trips for "
                f"three attempts. A blip would become forty-five seconds "
                f"of a counter being told the same lie."]
    return []


def a_different_question_is_a_different_call(nm) -> list[str]:
    nm.forget_what_was_asked()
    wrong = []
    from app.services import nexus
    calls = []
    was = _with(nm, lambda path, body, timeout=0: (calls.append(1), {"ok": 1})[1])
    try:
        nm.ask(_body())
        nm.ask(_body(suffix="02"))          # another beneficiary
        nm.ask(_body(number="14305111"))    # another membership
        nm.ask(_body(fund="FMGUZW"))        # the same member, another fund
        nm.ask(_body(funder="CIMAS"))       # another administrator
    finally:
        nexus.call = was
    if len(calls) != 5:
        wrong.append(
            f"five different questions made {len(calls)} round trips. "
            f"Collapsing any of these answers one question with another's "
            f"reply - and the fund one is not hypothetical: the walk asks "
            f"the same member under more than one fund on purpose.")
    return wrong


def the_key_carries_nothing_secret(nm) -> list[str]:
    key = nm._the_question(_body())
    bad = [part for part in key if "secret" in str(part).lower()]
    if bad:
        return [f"the cache key carries {bad}. Keys end up in dumps and "
                f"logs; the auth key must not be one."]
    return []


def main() -> int:
    from app.services import nexus_member as nm
    checks = [the_same_question_is_asked_once,
              a_refusal_is_held_because_it_is_the_slow_one,
              a_dropped_call_is_never_held,
              a_different_question_is_a_different_call,
              the_key_carries_nothing_secret]
    bad = 0
    for check in checks:
        wrong = check(nm)
        name = check.__name__.replace("_", " ")
        if wrong:
            bad += len(wrong)
            print(f"FAIL  {name}")
            for line in wrong:
                print(f"        {line}")
        else:
            print(f"ok    {name}")
    nm.forget_what_was_asked()
    if bad:
        print(f"\n{bad} problem(s).")
        return 1
    print("\n  one question costs one round trip, their refusal is held")
    print("  because it is the slow one, and a dropped call is not.")
    print("\nok")
    return 0


PLANTS = {
    "1": (MEMBER,
          "    held = _HELD.get(key)\n"
          "    if held is not None and (now - held[0]) < ASK_AGAIN_AFTER:",
          "    held = None\n"
          "    if held is not None and (now - held[0]) < ASK_AGAIN_AFTER:",
          "never find a held answer, so the sweep pays six times again"),
    "2": (MEMBER,
          '        if getattr(refused, "answered", False):\n'
          "            _remember(key, now, True, refused)",
          "        _remember(key, now, True, refused)",
          "hold a dropped call, turning a blip into a sticky lie"),
    "3": (MEMBER,
          '            str(member.get("memberSuffix") or ""),',
          "",
          "drop the suffix from the key, so one beneficiary answers for "
          "another"),
}


if __name__ == "__main__":
    if "--plant" in sys.argv:
        named = [a for a in sys.argv[sys.argv.index("--plant") + 1:]
                 if a in PLANTS]
        failed = []
        for key in (named or list(PLANTS)):
            path, frm, to, what = PLANTS[key]
            original = path.read_text(encoding="utf-8")
            if frm not in original:
                print(f"plant {key}: anchor gone from {path.name}; "
                      "the guard cannot prove itself.")
                raise SystemExit(2)
            print(f"\n--- plant {key}: {what}")
            try:
                path.write_text(original.replace(frm, to, 1), encoding="utf-8")
                import os
                import subprocess
                env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
                done = subprocess.run(
                    [sys.executable, "-E", str(pathlib.Path(__file__))],
                    capture_output=True, text=True, env=env)
                sys.stdout.write(done.stdout)
                code = done.returncode
            finally:
                path.write_text(original, encoding="utf-8")
            if code == 0:
                failed.append(key)
        if failed:
            print(f"\nPLANT(S) {', '.join(failed)} PASSED, "
                  "so the guard proves nothing there.")
            raise SystemExit(1)
        print("\nevery plant was caught, as they must be.")
        raise SystemExit(0)
    raise SystemExit(main())
