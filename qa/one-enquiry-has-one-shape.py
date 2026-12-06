"""The warm-up and the walk must ask the identical question.

WHY THIS TEST EXISTS BEFORE THE FEATURE DOES. `nexus_member.ask` holds an
answer for a few seconds, keyed on the question. That is what lets a
dependant-code sweep be fired CONCURRENTLY and then read back for free by
the ordinary serial walk - six questions in about two seconds instead of
six. It works only if both produce the SAME BODY.

A hand-written copy of the call site was tried first. The bodies did not
match, so every memo lookup missed, the walk asked everything again, and
the warm-up had already eaten the budget: the sweep stopped after one code
and MISSED THE PATIENT IT WAS LOOKING FOR. Not slow - wrong.

So the body is built in one function now, `gateway.the_member_enquiry`,
and this asserts the property that makes the whole scheme safe:

    one question -> one memo key, no matter who asks it

If somebody later adds a second way to build an enquiry, this fails, and
it fails here rather than on a counter with a patient waiting.

No network, no database.
"""
from __future__ import annotations

import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "backend"))

GATEWAY = HERE.parent / "backend" / "app" / "services" / "gateway.py"


class _Funder:
    def __init__(self, funder="FMH", fund="FMGUZW"):
        self.switch_funder_code = funder
        self.switch_fund_code = fund
        self.name = "First Mutual Health ZWG"


class _Creds:
    nexus_system_identifier = "RX5000"
    nexus_auth_key = "secret-not-part-of-the-question"


def _member(number="14305110", code="01"):
    return {"policy_number": number, "dependent_code": code,
            "national_id": ""}


def the_body_has_one_builder(g) -> list[str]:
    """Nobody else may call `nexus_member.request` for a member lookup."""
    text = GATEWAY.read_text(encoding="utf-8")
    calls = text.count("nexus_member.request(")
    if calls != 1:
        return [f"`nexus_member.request(` is called {calls} times in "
                f"gateway.py. Two builders cannot be kept identical, which "
                f"is the entire reason this was made a function."]
    return []


def the_same_question_makes_the_same_key(g, nm) -> list[str]:
    """The property the concurrency rests on."""
    wrong = []
    funder, creds = _Funder(), _Creds()
    one = g.the_member_enquiry(_member(), funder, "270822", creds)
    two = g.the_member_enquiry(_member(), funder, "270822", creds)
    if nm._the_question(one) != nm._the_question(two):
        wrong.append("the same inputs produced two different memo keys, so "
                     "nothing can ever be cached.")
    # A warm-up asks about every code; the walk asks about one at a time.
    # Each code must line up with itself and with nothing else.
    keys = {code: nm._the_question(
        g.the_member_enquiry(_member(code=code), funder, "270822", creds))
        for code in ("00", "01", "02", "03", "04", "05")}
    if len(set(keys.values())) != 6:
        wrong.append(f"six dependant codes produced {len(set(keys.values()))} "
                     f"distinct keys. One beneficiary would answer for "
                     f"another, which is the worst outcome this product has.")
    return wrong


def what_changes_the_question_changes_the_key(g, nm) -> list[str]:
    """And what does not change it, must not."""
    wrong = []
    creds = _Creds()
    base = nm._the_question(
        g.the_member_enquiry(_member(), _Funder(), "270822", creds))

    differs = {
        "another dependant": (_member(code="02"), _Funder(), "270822"),
        "another membership": (_member(number="14305111"), _Funder(), "270822"),
        "another fund": (_member(), _Funder(fund="FMHZW"), "270822"),
        "another pharmacy": (_member(), _Funder(), "124578"),
        # With no fund code the administrator IS what goes on the wire.
        "another administrator, where it is what is sent":
            (_member(), _Funder(funder="CIMAS", fund=""), "270822"),
    }
    for why, (m, f, practice) in differs.items():
        if nm._the_question(g.the_member_enquiry(m, f, practice, creds)) == base:
            wrong.append(f"{why} produced the SAME key. That answers one "
                         f"question with another's reply.")

    # AND THE ADMINISTRATOR IS *NOT* PART OF IT ONCE A FUND IS NAMED.
    #
    # Learned by measuring, after this test asserted the opposite and
    # failed. NH263 take EXACTLY ONE fund identifier - `request` sets
    # `exactlyOneFundIdentifierProvided` and drops `funderCode` the moment
    # a `fundCode` is given - so two administrators carrying the same fund
    # send a byte-identical enquiry. They are the same question, and the
    # memo is right to treat them as one. Asserted so that a future change
    # to that rule is noticed here rather than on a counter.
    with_fmh = nm._the_question(
        g.the_member_enquiry(_member(), _Funder("FMH", "FMGUZW"), "270822",
                             creds))
    with_cimas = nm._the_question(
        g.the_member_enquiry(_member(), _Funder("CIMAS", "FMGUZW"), "270822",
                             creds))
    if with_fmh != with_cimas:
        wrong.append("two administrators carrying one fund made different "
                     "keys. Their platform drops the administrator when a "
                     "fund is named, so these are one question on the wire "
                     "and caching them apart is a wasted round trip.")

    # AND WHERE NO FUND IS NAMED, THE ADMINISTRATOR IS THE WHOLE QUESTION.
    #
    # This pair is what catches a body built a second way. Every case above
    # carries a fund code, which DISPLACES the administrator on the wire -
    # so a builder that dropped the administrator entirely looked correct
    # against all of them. `fund_discovery.the_fund_they_answer_on` asks
    # with the administrator and NO fund on purpose, because a question
    # carrying a fund comes back echoing the fund we sent; for that call
    # the administrator is the only thing distinguishing one society from
    # another.
    fmh_alone = nm._the_question(
        g.the_member_enquiry(_member(), _Funder("FMH", ""), "270822", creds))
    cimas_alone = nm._the_question(
        g.the_member_enquiry(_member(), _Funder("CIMAS", ""), "270822", creds))
    if fmh_alone == cimas_alone:
        wrong.append("with no fund named, First Mutual and Cimas asked the "
                     "same question. The administrator is all that "
                     "distinguishes them there, and one society would be "
                     "answered with another's reply.")

    # THE PHARMACY IS PART OF THE QUESTION, and this is not theoretical:
    # an unscoped read once quoted pharmacy 1's provider number against
    # CareXpress's patients and made 3,385 people look unlaunched.
    class _Other(_Creds):
        nexus_auth_key = "a-different-secret"
    same = nm._the_question(
        g.the_member_enquiry(_member(), _Funder(), "270822", _Other()))
    if same != base:
        wrong.append("changing the auth key changed the key, so the secret "
                     "is part of it. Keys reach dumps and logs.")
    return wrong


def main() -> int:
    from app.services import gateway as g, nexus_member as nm
    checks = [
        ("the body has one builder", lambda: the_body_has_one_builder(g)),
        ("the same question makes the same key",
         lambda: the_same_question_makes_the_same_key(g, nm)),
        ("what changes the question changes the key",
         lambda: what_changes_the_question_changes_the_key(g, nm)),
    ]
    bad = 0
    for name, run in checks:
        wrong = run()
        if wrong:
            bad += len(wrong)
            print(f"FAIL  {name}")
            for line in wrong:
                print(f"        {line}")
        else:
            print(f"ok    {name}")
    if bad:
        print(f"\n{bad} problem(s).")
        return 1
    print("\n  one question has one shape and one key, whoever asks it.")
    print("\nok")
    return 0


PLANTS = {
    "1": (GATEWAY,
          '        funder_code=(getattr(funder, "switch_funder_code", "") or fund),',
          "        funder_code=fund,",
          "build the body a second way, so a warm-up and a walk disagree"),
    "2": (GATEWAY,
          "    fund = str(getattr(funder, \"switch_fund_code\", \"\") or \"\").strip()\n"
          "    return nexus_member.request(\n"
          "        member,\n"
          "        practice_number=practice,",
          "    fund = str(getattr(funder, \"switch_fund_code\", \"\") or \"\").strip()\n"
          "    return nexus_member.request(\n"
          "        member,\n"
          "        practice_number=\"\",",
          "drop the pharmacy from the question, so one shop's answer serves "
          "another's"),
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
