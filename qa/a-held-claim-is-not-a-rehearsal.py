# -*- coding: utf-8 -*-
"""A claim that was never sent is not labelled a test.

`Claim.filed_as_test` defaults to True, and that default is right for the
reason its own comment gives: nothing had been filed for real when the column
was added, and a real claim mistaken for a rehearsal understates, while the
opposite has a pharmacy chasing money nobody owes.

But a HELD claim is never sent, so nothing ever corrected the default -
`defer_claim` wrote the row and left it. The result screen read it and drew
**TEST**, in production, on a live patient, beside the figure the counter was
being asked to collect.

The claim had not been filed as a test. It had not been filed at all.

It is read now from the same place `claim_switch` reads it when a claim
really goes, so a held claim and a sent one agree about which estate the
pharmacy is on.

Run: python qa/a-held-claim-is-not-a-rehearsal.py [--plant]
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENGINE = ROOT / "backend" / "app" / "services" / "claims_engine.py"
SWITCH = ROOT / "backend" / "app" / "services" / "claim_switch.py"

sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")


def _read(path: Path) -> str:
    return path.open(encoding="utf-8", newline="").read()


def faults() -> list[str]:
    out: list[str] = []
    engine = _read(ENGINE)

    held = engine.split("def defer_claim")
    if len(held) < 2:
        return ["`defer_claim` has gone, so this guard cannot read what a "
                "held claim records"]
    body = held[1].split("\ndef ")[0]
    if "filed_as_test=" not in body:
        out.append("a held claim records nothing about which estate it was "
                   "raised on, so it takes the model's default - True - and "
                   "the result screen draws TEST over a live claim that was "
                   "simply never sent")
    elif "nexus.live_claims()" not in body:
        out.append("a held claim decides for itself whether it is a "
                   "rehearsal instead of reading the deployment, so it can "
                   "disagree with a claim that really went")

    # THE ONE PLACE THAT KNOWS. A second opinion about which estate this is
    # would be two answers to a question with one.
    if "claim.filed_as_test = not nexus.live_claims()" not in _read(SWITCH):
        out.append("claim_switch no longer records which estate a sent claim "
                   "went to, so there is nothing for a held claim to agree "
                   "with")

    # AND A CLAIM TYPED IN OFF THE FUNDER'S OWN SCREEN IS NEVER A TEST: the
    # funder has it, and marking it would hide real money from every screen
    # that asks what is owed.
    byhand = engine.split("def record_by_hand")
    if len(byhand) > 1 and "filed_as_test=False" not in byhand[1].split("\ndef ")[0]:
        out.append("a claim recorded by hand is no longer marked as real, so "
                   "money a funder has already agreed to pay is hidden from "
                   "every screen that asks what is owed")
    return out


PLANTS = [
    (ENGINE, "        filed_as_test=not nexus.live_claims(),", "",
     "a held claim takes the default again",
     "draws TEST over a live claim"),
    (ENGINE, "        filed_as_test=not nexus.live_claims(),",
     "        filed_as_test=True,",
     "a held claim decides for itself",
     "decides for itself"),
    (ENGINE, "        filed_as_test=False,", "        filed_as_test=True,",
     "a manual claim is marked a rehearsal",
     "no longer marked as real"),
    (SWITCH, "claim.filed_as_test = not nexus.live_claims()",
     "pass",
     "a sent claim stops recording its estate",
     "nothing for a held claim to agree with"),
]


def plant() -> int:
    bad = 0
    for path, find, hurt_with, label, must_say in PLANTS:
        original = _read(path)
        if find not in original:
            print(f"  CANNOT PLANT {label}: the source has moved on")
            bad += 1
            continue
        try:
            path.open("w", encoding="utf-8", newline="").write(
                original.replace(find, hurt_with, 1))
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            done = subprocess.run([sys.executable, "-E", str(Path(__file__))],
                                  capture_output=True, text=True, env=env)
            said = done.stdout + done.stderr
            if done.returncode == 0:
                print(f"  MISSED  {label}")
                bad += 1
            elif must_say not in said:
                print(f"  CAUGHT BUT SAID THE WRONG THING  {label}")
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
        print("PASS: a held claim says which estate it was raised on, and "
              "agrees with a sent one.")
    raise SystemExit(1 if problems else 0)
