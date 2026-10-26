# -*- coding: utf-8 -*-
"""A fingerprint taken at the dispensary reaches the claim, and is kept nowhere.

WHAT WAS WRONG

Health 263's claim specification gives three ways a claim can prove who it was
for (their section 6.3): a print on the claim, their documented bypass, or a
verification they already hold. Everything under the counter was built for the
first one and nothing could reach it:

  * `device-agent` has `/biometric/capture` and a quality floor
  * `gateway.validate_biometric` refuses a biometric funder without a capture
  * `nexus_claim._biometric` sends the FPI block their samples use
  * `gateway.redact` strips the template before anything is recorded

  ...and no screen in the product asked anybody for a finger. So
  `claim_switch._attempt` called the validator with a hard `None`, which means
  a funder that verifies by fingerprint could not be claimed to at all, and
  every other claim went out on the bypass.

This guard checks the path a print now takes from the counter to the wire, and
checks the other half of it: that a template is in transit and never at rest.
A fingerprint is biometric personal data under the Cyber and Data Protection
Act, and there is deliberately no column for one anywhere in this product.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from types import SimpleNamespace                            # noqa: E402

import inspect                                             # noqa: E402

from app import models, schemas                              # noqa: E402
from app.routers import claiming_router                      # noqa: E402
from app.services import (claim_capture, claim_switch,       # noqa: E402
                          gateway, nexus_claim)

passed = failed = 0


def check(said: str, ok: bool, detail: str = "") -> bool:
    global passed, failed
    if ok:
        passed += 1
        print(f"  ok   {said}")
    else:
        failed += 1
        print(f"  X    {said}")
        if detail:
            print(f"       {detail}")
    return ok


GOOD = {"template": "QkFTRTY0", "format": "SIM-TEMPLATE-1", "quality": 91,
        "finger": "right_index", "device_id": "RDR-1"}

print("A print taken at the counter")

# --- what the counter is allowed to send ----------------------------------
claim = schemas.DispenseClaim(medical_aid_id=1, member_number="MEM-1",
                              biometric=GOOD)
taken = schemas.BiometricCapture(**claim.biometric)
check("the dispensing request carries one, validated through its own model",
      taken.template == GOOD["template"] and taken.quality == 91)

block = claim_switch._print_block(taken)
check("and the switch normalises it whatever shape it arrives in",
      block == claim_switch._print_block(GOOD) and block["template"] == GOOD["template"],
      f"{block} vs {claim_switch._print_block(GOOD)}")
check("no capture is no block, rather than an empty one",
      claim_switch._print_block(None) == {}
      and claim_switch._print_block({"template": "  "}) == {},
      "a reader that timed out has not verified anybody, and an empty block "
      "would assert that it had")

# --- the funder's own rule -------------------------------------------------
asks = SimpleNamespace(name="Fingerprint Health", biometric_required=True,
                       switch_id="NH263")
relaxed = SimpleNamespace(name="Ordinary Health", biometric_required=False,
                          switch_id="NH263")

try:
    gateway.validate_biometric(None, asks)
    refused = ""
except gateway.GatewayError as exc:
    refused = exc.code
check("a funder that verifies by fingerprint refuses a claim with none",
      refused == "BIOMETRIC_REQUIRED", f"code was {refused!r}")

try:
    gateway.validate_biometric(
        SimpleNamespace(template=GOOD["template"], quality=91), asks)
    ok_now = True
except gateway.GatewayError as exc:
    ok_now = False
    print("      ", exc.detail)
check("and accepts the claim once the print is there",
      ok_now,
      "this is the dead end that was there before: the validator was called "
      "with a hard None, so this funder could never be claimed to")

try:
    gateway.validate_biometric(
        SimpleNamespace(template=GOOD["template"], quality=31), relaxed)
    poor = ""
except gateway.GatewayError as exc:
    poor = exc.code
check("a poor image is sent back to the sensor, not to the switch",
      poor == "BIOMETRIC_QUALITY", f"code was {poor!r}")

# --- which of their three modes the claim says it is -----------------------
with_print = nexus_claim._biometric({"biometric": block,
                                     "bypass_reason": "No fingerprint reader"})
check("a claim carrying a print says so, in the code their samples use",
      with_print and with_print.get("type") == "FPI"
      and with_print.get("data") == GOOD["template"],
      str(with_print))
check("and the print wins over the bypass, which is their section 6.3 order",
      with_print.get("type") == "FPI",
      "a claim with both is not ambiguous: they read the print first")

bypassed = nexus_claim._biometric({"biometric": {},
                                   "bypass_reason": "No fingerprint reader"})
check("with no print it is the bypass, unchanged, for the counters with no "
      "reader",
      bypassed and bypassed.get("type") == "BR", str(bypassed))

neither = nexus_claim._biometric({})
check("and with neither it is their linking rule, which is no block at all",
      neither is None, str(neither))

# --- and the correction carries it too -------------------------------------
#
# A CORRECTION IS A CLAIM EVENT AND THEY VERIFY EVERY ONE OF THEM. Recapture
# sent no print at all, so a claim corrected for a funder that verifies by
# fingerprint was refused for want of one however carefully the counter had
# taken it. CLM261000058, 26 October 2026: First Mutual answered the
# dispensing "Biometric matched to beneficiary" and the recapture forty-six
# seconds later NX1233, "no biometric data ... and no matching biometric
# verification on record".
print("\nAnd the correction carries it")

check("sending a claim again takes a print",
      "biometric" in inspect.signature(claim_capture.correct).parameters,
      "claim_capture.correct has no way to be handed one")

source = inspect.getsource(claim_capture.correct)
check("and hands it to the switch rather than dropping it",
      "biometric=biometric" in source,
      "the parameter exists and nothing passes it on")

check("and the endpoint behind Recapture accepts one from the counter",
      "biometric" in inspect.signature(
          claiming_router.correct_capture).parameters,
      "the screen has nowhere to put the print it holds")

# --- in transit only -------------------------------------------------------
print("\nAnd kept nowhere")

recorded = gateway.redact({"patient": {}, "biometric": dict(GOOD)})
check("the template is stripped before anything is written down",
      recorded["biometric"]["template"] == "[redacted]"
      and recorded["biometric"]["quality"] == 91,
      str(recorded["biometric"]))

# WHAT THE PATIENT IS ALLOWED TO CARRY, AND WHAT IT IS NOT.
#
# `biometric_enrolment` holds one of the funder's own state words - ENROLLED,
# NOT_ENROLLED, NO_READABLE_PRINTS - written from their member lookup and read
# by `claim_switch` to decide which of their three claim modes applies. It is a
# fact about what the FUNDER holds, in a column eighteen characters wide, and
# this guard used to fail on the name alone. A template is what must never be
# here, so a template is what is looked for.
columns = {c.name for c in models.Patient.__table__.columns}
check("and there is no column on the patient for a template",
      not {c for c in columns
           if "fingerprint" in c or "template" in c or "print_data" in c},
      f"found {sorted(c for c in columns if 'bio' in c or 'print' in c)}")
check("the one biometric column on the patient holds a state word, not a "
      "print",
      getattr(models.Patient.biometric_enrolment.type, "length", 0) <= 20,
      "a column wide enough for a template is a column somebody will put one "
      "in")

attempts = {c.name for c in models.DispenseAttempt.__table__.columns}
check("nor on the trail of refused dispensings, which keeps the words only",
      not {c for c in attempts if "biometric" in c or "template" in c},
      str(sorted(attempts)))

print(f"\n  {passed} passed, {failed} failed")
if failed:
    print("\nA print taken at the counter is not reaching the claim, or a "
          "template is being kept.")
    sys.exit(1)
print("\nA print reaches the claim as their FPI block, the bypass still "
      "carries the counters with no reader, and no template is stored.")
sys.exit(0)
