"""A fingerprint is sent to the fund the lookup was answered on.

ASKED FOR DIRECTLY:

  "I HOPE YOU MAKE SURE THAT IF OUR LOOKUP IS CORRECT AND HAS SUCCEEDED,
   WHICH IT SHOULD ALWAYS BE THE CASE IF WE ENGINEER THIS PERFECTLY, THE
   FINGERPRINT DATA WILL USE THE SAME ROUTE AND PATIENT METADATA"

It should, and the mechanism is one column. `member_standing` writes
`patient.funder_fund_code` from what the funder themselves named;
`claim_switch.route_in` prefers that column over anything this pharmacy
guessed; and both biometric paths call `the_fund_before_we_need_it` before a
print goes anywhere. So the lookup and the print travel together BY
CONSTRUCTION - as long as something fills the column.

WHAT WAS STOPPING IT. `the_fund_before_we_need_it` gave up at the first gate
unless the scheme already had a fund row with a `switch_fund_code` on it. 27
of 38 schemes have no fund row at all, so for every patient on those the
column stayed empty, `route_in` fell through to the scheme's guessed funds,
and the PRINT went out under a fund the funder had never named. Of prints
sent that way on 19 November 2026, not one of eighteen matched - and their
refusal, "Biometric VERIFY Failed" with three null scores, was reported to the
pharmacist as a finding about the patient.

A second gate did the same thing for the opposite reason: "with one fund
there is nothing to discover" was true while this only ran for a ROUTED
scheme, where `ours` was already the fund and the only question was whether it
was the right one of several. With no fund at all, a single-fund administrator
is the easiest possible answer rather than a reason to stop - and it needs no
call.

WHAT IS GUARDED.

  1. `route_in` still prefers the funder's own named fund over the scheme's.
  2. Both biometric paths still ask for it before sending a print.
  3. An unrouted scheme can still reach an administrator, through the same
     ladder `member_identify` uses - so one answer, one place.
  4. A single-fund administrator is written without a funder call.
  5. And it is written as a FUND CODE. A register row is
     (name, currency, funder_code, submission_code, fund_code); index 0 is
     the fund's NAME, and writing that into `funder_fund_code` would match no
     row anywhere. This caught itself once already.

    python -E qa/a-print-goes-where-the-lookup-went.py [--plant N]
"""
from __future__ import annotations

import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
STANDING = ROOT / "backend" / "app" / "services" / "member_standing.py"
SWITCH = ROOT / "backend" / "app" / "services" / "claim_switch.py"
ROUTER = ROOT / "backend" / "app" / "routers" / "claiming_router.py"
REGISTER = ROOT / "backend" / "app" / "nexus_funders.py"

PLANTS = {
    "1": (STANDING,
          "            only = str(family[0][4] or \"\").strip().upper()",
          "            only = str(family[0][0] or \"\").strip().upper()",
          "the fund's NAME is written into funder_fund_code instead of its code"),
    "2": (STANDING,
          "            funder_code = member_identify._administrator_for(db, scheme)[0]",
          "            funder_code = \"\"",
          "an unrouted scheme can no longer reach an administrator"),
    "3": (SWITCH,
          '    named = str(getattr(patient, "funder_fund_code", "") or "").strip().upper()',
          '    named = ""',
          "routing stops preferring the fund the funder itself named"),
}


def main() -> int:
    bad: list[str] = []
    standing = STANDING.read_text(encoding="utf-8")
    switch = SWITCH.read_text(encoding="utf-8")
    router = ROUTER.read_text(encoding="utf-8")

    # ---- 1. routing prefers their answer --------------------------------
    pref = re.search(r'named = str\(getattr\(patient, "funder_fund_code"',
                     switch)
    if not pref:
        bad.append("claim_switch.route_in no longer prefers the fund the "
                   "funder named, so a print and a claim go wherever this "
                   "pharmacy guessed - which is how eighteen good prints "
                   "were refused in one day.")
    else:
        after = switch[pref.end():pref.end() + 900]
        if "switch_fund_code" not in after or "Route(" not in after:
            bad.append("the named fund is read and not resolved to a route.")

    # ---- 2. both biometric paths ask before sending ---------------------
    asks = router.count("the_fund_before_we_need_it")
    if asks < 2:
        bad.append(f"only {asks} biometric path(s) ask for the funder's own "
                   "fund before sending a print. An enrolment under the "
                   "wrong fund is the same mistake made durable, so verify "
                   "AND enrol must both ask.")

    # ---- 3. an unrouted scheme still reaches an administrator -----------
    if "_administrator_for" not in standing:
        bad.append("the_fund_before_we_need_it cannot reach an administrator "
                   "for a scheme with no fund row - 27 of 38 schemes - so "
                   "funder_fund_code stays empty for all their patients and "
                   "every print goes out on a guess.")
    gate = re.search(r'ours = str\(getattr\(_linked_fund_of.*?\n(.*?)family = ',
                     standing, re.S)
    if gate and re.search(r"if not ours:\s*\n\s*return None", gate.group(1)):
        bad.append("the first gate still returns on an unrouted scheme "
                   "before any attempt to find the administrator.")

    # ---- 4. a single-fund administrator needs no call -------------------
    solo = re.search(r"if not ours and len\(family\) == 1:(.*?)return None",
                     standing, re.S)
    if not solo:
        bad.append("a single-fund administrator on an unrouted scheme still "
                   "returns without filling the column. There is exactly one "
                   "fund it can be, and asking the funder for it is delay in "
                   "front of a fingerprint.")
    else:
        body = solo.group(1)
        if "funder_fund_code" not in body or "db.commit()" not in body:
            bad.append("the only-fund answer is worked out and not written "
                       "down, so route_in has nothing to prefer and the next "
                       "print asks all over again.")
        # ---- 5. and as a fund code, not a name ------------------------
        if "family[0][4]" not in body:
            bad.append("the only-fund answer is not taken from index 4 of the "
                       "register row. A row is (name, currency, funder_code, "
                       "submission_code, fund_code) - any other index writes "
                       "something that is not a fund code into "
                       "funder_fund_code, and it will match no row anywhere.")

    # ---- and the register really is that shape --------------------------
    shape = re.search(r"FUNDS: tuple\[tuple\[(.*?)\], \.\.\.\]",
                      REGISTER.read_text(encoding="utf-8"))
    if not shape or shape.group(1).count("str") != 5:
        bad.append("the register's row shape has changed, so index 4 may no "
                   "longer be the fund code. Re-read nexus_funders before "
                   "trusting this guard.")

    for line in bad:
        print(f"  {line}")
    if bad:
        print(f"\nFAILED: {len(bad)} problem(s).")
        return 1
    print("  routing prefers the fund the funder named, and both print paths")
    print("  fill it first - so a print goes where the lookup went.")
    print("  an unrouted scheme reaches an administrator the same way the")
    print("  counter's own control does, and one fund needs no asking.")
    print("\nok")
    return 0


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
                code = main()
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
