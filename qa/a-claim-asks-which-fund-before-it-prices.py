# -*- coding: utf-8 -*-
"""A claim asks the funder which fund the member is on before it prices.

WHAT WENT WRONG

A claim is DENOMINATED by `currency.for_a_claim`, which prefers
`patients.funder_fund_code` - the fund the funder's own platform named for
that membership - and falls back to what this side can work out only when
nobody has asked yet.

That column is filled by `member_standing.the_fund_before_we_need_it`. Until
21 December 2026 the only things that called it were the two fingerprint
paths in `claiming_router` and, from that morning, a claim recorded by hand.
A SWITCH CLAIM NEVER ASKED. So a patient who had not been fingerprinted
reached the funder denominated by our own record of their scheme, and the
two disagree across a currency.

MEASURED at Care Xpress on 21 December 2026: of 207 claims whose patient the
funder has since named a fund for, 36 carry a currency that fund disagrees
with. The four most recent - 17, 19 and 21 December, two of them sent to the
switch - are exactly this fault: the column was empty when the claim was
written and filled afterwards. CLM261200517 asked a ZiG vault for a
membership First Mutual place on FMGUZW, their US dollar fund.

WHAT IS CHECKED

  it really asks     the guard CALLS `the_money_this_claim_is_in` with the
                     lookup stubbed, and fails if the lookup was not made.
                     A guard that only read the source would pass on a
                     function that imports the right module and never
                     calls it - which is the shape this very bug had.
  before, not after  the ask has to land BEFORE `for_a_claim` reads the
                     column, or the answer arrives too late to decide
                     anything. The stub records the order.
  one door           all three claim-writing paths in `claims_engine` go
                     through the helper rather than calling
                     `currency.for_a_claim` themselves. Three callers
                     remembering the same thing is how one of them forgot.
  never raises       a funder who cannot be reached must leave the claim
                     exactly where it would have been without the call. A
                     counter is waiting on every one of these paths.

Run: python qa/a-claim-asks-which-fund-before-it-prices.py [--plant]
"""
from __future__ import annotations

import os
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
ENGINE = ROOT / "backend" / "app" / "services" / "claims_engine.py"
sys.path.insert(0, str(ROOT / "backend"))


def body_of(src: str, name: str) -> str:
    """One function's text, up to the next top-level `def`."""
    at = src.find(f"\ndef {name}(")
    if at < 0:
        return ""
    end = src.find("\ndef ", at + 1)
    return src[at:end if end > 0 else len(src)]


def without_comments(block: str) -> str:
    """Comments go before any search.

    These functions explain at length WHY they no longer call
    `currency.for_a_claim` directly, naming it to say so. An un-stripped
    search reads the explanation as the code and fails correct source - the
    mistake `an-adjustment-is-refused-against-the-shelf-it-shows` records
    making twice.
    """
    out = []
    for line in block.splitlines():
        if line.lstrip().startswith("#"):
            continue
        out.append(line.split("  # ")[0] if "  # " in line else line)
    return "\n".join(out)


def asked_in_order() -> tuple[list[str], str]:
    """Call the thing. Returns (what happened, in order), and any crash.

    `the_money_this_claim_is_in` imports `claim_switch` and `member_standing`
    inside its own body, so replacing the attribute on those modules is what
    it will reach.
    """
    from app.services import claims_engine, claim_switch, currency, member_standing

    order: list[str] = []
    keep = (member_standing.the_fund_before_we_need_it,
            claim_switch.provider_at,
            currency.for_a_claim)

    class Patient:
        id = 1
        funder_fund_code = ""

    patient = Patient()

    def asked(db, who, provider):
        order.append("asked the funder")
        # The answer lands on the column, which is the only way it can reach
        # the pricing below - exactly as the real lookup writes it.
        who.funder_fund_code = "FMGUZW"
        return {"fundCode": "FMGUZW"}

    def priced(db, who):
        order.append(f"priced off {who.funder_fund_code or '(nothing asked)'}")
        return ("USD" if who.funder_fund_code else "ZWG"), 1.0

    crash = ""
    try:
        member_standing.the_fund_before_we_need_it = asked
        claim_switch.provider_at = lambda db: {"ahfoz": "270822"}
        currency.for_a_claim = priced
        code, _rate = claims_engine.the_money_this_claim_is_in(None, patient)
        order.append(f"answered {code}")
    except Exception as exc:                                   # noqa: BLE001
        crash = f"{type(exc).__name__}: {exc}"
    finally:
        (member_standing.the_fund_before_we_need_it,
         claim_switch.provider_at,
         currency.for_a_claim) = keep
    return order, crash


def survives_a_funder_that_is_down() -> str:
    """The claim still prices when the lookup throws. Returns what went wrong."""
    from app.services import claims_engine, claim_switch, currency, member_standing

    keep = (member_standing.the_fund_before_we_need_it,
            claim_switch.provider_at,
            currency.for_a_claim)

    class Patient:
        id = 2
        funder_fund_code = ""

    def refuses(db, who, provider):
        raise RuntimeError("the switch is not answering")

    import logging
    quiet = logging.getLogger("rx5000.claims")
    was = quiet.manager.disable
    try:
        # The helper LOGS the failure it is swallowing, which is right in
        # production and reads as a crash in a passing guard. Silenced for
        # the length of the deliberate failure only.
        logging.disable(logging.CRITICAL)
        member_standing.the_fund_before_we_need_it = refuses
        claim_switch.provider_at = lambda db: {"ahfoz": "270822"}
        currency.for_a_claim = lambda db, who: ("ZWG", 35.0)
        code, rate = claims_engine.the_money_this_claim_is_in(None, Patient())
        if (code, rate) != ("ZWG", 35.0):
            return (f"a funder that could not be reached changed the answer "
                    f"to {code}/{rate}; it has to leave the claim exactly "
                    f"where it would have been without the call.")
        return ""
    except Exception as exc:                                   # noqa: BLE001
        return (f"a funder that could not be reached took the claim down "
                f"with it ({type(exc).__name__}: {exc}). A counter is "
                f"waiting on every path that calls this.")
    finally:
        logging.disable(was)
        (member_standing.the_fund_before_we_need_it,
         claim_switch.provider_at,
         currency.for_a_claim) = keep


def faults() -> list[str]:
    bad: list[str] = []
    src = ENGINE.open(encoding="utf-8", newline="").read()

    helper = body_of(src, "the_money_this_claim_is_in")
    if not helper:
        bad.append(
            "`claims_engine.the_money_this_claim_is_in` is gone, so there "
            "is no single door the three claim-writing paths go through "
            "and nothing makes them ask the funder which fund the member "
            "is on before the money is decided.")
        return bad

    # ONE DOOR. Each of these writes a Claim with a currency on it; a path
    # that reaches `currency.for_a_claim` itself is a path that has gone
    # round the ask.
    for name in ("defer_claim", "record_by_hand", "submit_claim"):
        block = without_comments(body_of(src, name))
        if not block:
            bad.append(f"`{name}` is gone from claims_engine.")
            continue
        if "the_money_this_claim_is_in" not in block:
            bad.append(
                f"`{name}` does not go through "
                f"`the_money_this_claim_is_in`, so the claim it writes is "
                f"denominated without the funder being asked which fund "
                f"the member is on. That is the fault itself: on 21 "
                f"December 2026, 36 of 207 claims carried a currency the "
                f"named fund disagrees with.")
        if "currency.for_a_claim" in block:
            bad.append(
                f"`{name}` calls `currency.for_a_claim` directly as well. "
                f"Two answers to one question is how the ask gets "
                f"remembered on one path and forgotten on the next.")

    # AND IT REALLY ASKS - CALLED, NOT READ.
    order, crash = asked_in_order()
    if crash:
        bad.append(f"`the_money_this_claim_is_in` could not be called: {crash}")
    elif not any(step == "asked the funder" for step in order):
        bad.append(
            "`the_money_this_claim_is_in` priced the claim without asking "
            "the funder which fund the member is on. The column it relies "
            "on is empty for any patient nobody has fingerprinted, and the "
            "fallback is our own record of their scheme - which is what "
            "sent CLM261200517 to a ZiG vault for a US dollar membership.")
    else:
        where_asked = order.index("asked the funder")
        where_priced = next((i for i, s in enumerate(order)
                             if s.startswith("priced off")), -1)
        if where_priced < 0:
            bad.append("the claim was never priced at all.")
        elif where_priced < where_asked:
            bad.append(
                "the funder is asked AFTER the money has been decided, so "
                "the answer arrives too late to decide anything. This is "
                "the residue pattern in the data: the column filled "
                "minutes after the claim it should have priced.")
        elif "(nothing asked)" in order[where_priced]:
            bad.append(
                "the funder was asked but the answer did not reach the "
                "pricing. `for_a_claim` reads `patient.funder_fund_code`, "
                "so the lookup has to be given the same patient object the "
                "pricing will read.")

    # NEVER RAISES.
    down = survives_a_funder_that_is_down()
    if down:
        bad.append(down)
    return bad


PLANTS = [
    (ENGINE,
     """    from . import claim_switch, member_standing
    try:
        member_standing.the_fund_before_we_need_it(
            db, patient, claim_switch.provider_at(db))
    except Exception:                                          # noqa: BLE001""",
     """    from . import claim_switch, member_standing
    try:
        pass
    except Exception:                                          # noqa: BLE001""",
     "the helper imports the lookup and never calls it",
     "priced the claim without asking"),
    (ENGINE,
     """    try:
        member_standing.the_fund_before_we_need_it(
            db, patient, claim_switch.provider_at(db))
    except Exception:                                          # noqa: BLE001
        # A claim at a counter is not held up because a lookup would not go.
        log.exception("could not ask which fund patient %s is on before "
                      "pricing their claim", getattr(patient, "id", None))""",
     """    member_standing.the_fund_before_we_need_it(
        db, patient, claim_switch.provider_at(db))""",
     "a funder that is down takes the claim with it",
     "took the claim down with it"),
    (ENGINE,
     """    code, rate = the_money_this_claim_is_in(db, patient)

    claim = Claim(""",
     """    code, rate = currency.for_a_claim(db, patient)

    claim = Claim(""",
     "the switch claim goes round the ask again",
     "`submit_claim` does not go through"),
    (ENGINE,
     """    code, rate = the_money_this_claim_is_in(db, patient)
    claimable = claimable_lines(sale)""",
     """    code, rate = currency.for_a_claim(db, patient)
    claimable = claimable_lines(sale)""",
     "a claim recorded by hand goes round the ask",
     "`record_by_hand` does not go through"),
]


def plant() -> int:
    bad = 0
    for path, find, hurt_with, label, must_say in PLANTS:
        original = path.open(encoding="utf-8", newline="").read()
        needle, hurt = find, hurt_with
        if needle not in original and "\r\n" in original:
            needle = needle.replace("\n", "\r\n")
            hurt = hurt.replace("\n", "\r\n")
        if needle not in original:
            print(f"  CANNOT PLANT {label}: the source has moved on")
            bad += 1
            continue
        try:
            path.open("w", encoding="utf-8", newline="").write(
                original.replace(needle, hurt, 1))
            # A FRESH PROCESS, because this guard IMPORTS the module it
            # plants into - rewriting an already-imported file tests
            # nothing. See `a-plant-needs-a-fresh-process`, and the
            # bytecode ban, or the planted module outlives the restore.
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            done = subprocess.run(
                [sys.executable, "-E", str(pathlib.Path(__file__))],
                capture_output=True, text=True, env=env)
            said = done.stdout + done.stderr
            if done.returncode == 0:
                print(f"  MISSED  {label}")
                bad += 1
            elif must_say not in said:
                print(f"  CAUGHT BUT SAID THE WRONG THING  {label}")
                print("    " + said.strip().replace("\n", "\n    ")[:600])
                bad += 1
            else:
                print(f"  seen    {label}")
        finally:
            path.open("w", encoding="utf-8", newline="").write(original)
    return bad


if __name__ == "__main__":
    if "--plant" in sys.argv:
        print("planting the mistakes this guard exists to catch:")
        missed = plant()
        print(f"\n{len(PLANTS) - missed}/{len(PLANTS)} plants seen")
        raise SystemExit(1 if missed else 0)
    problems = faults()
    for p in problems:
        print(f"FAIL: {p}")
    if not problems:
        print("A claim asks which fund the member is on before it prices.")
    raise SystemExit(1 if problems else 0)
