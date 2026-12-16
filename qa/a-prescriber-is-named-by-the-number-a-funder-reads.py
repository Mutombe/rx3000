# -*- coding: utf-8 -*-
"""Everything that names the prescriber names them the same way.

THE TWO REGISTERS

A prescriber can carry an AHFoZ number and a practice number. They come from
two registers and are not interchangeable, and `Doctor.ahfoz_number` has said
which one matters since before the switch existed: "a claim for a script
written by a prescriber the funder cannot identify is rejected".

`claim_switch.prescriber` and `nexus_claim._referring` have sent the AHFoZ
number on the wire from the day claims first worked. The PAPER claim form -
the one handed across a counter or posted when the switch is down - was
printing the practice number into the same box, and so was the dispensing
record a funder query is answered from six months later.

Measured at CareXpress, 16 December 2026:

    1,387 prescribers on file
      197 with an AHFoZ number
      187 with a practice number
      182 where the two are the same string
       14 with an AHFoZ number and no practice number
        4 with a practice number and no AHFoZ

So this changes the paper for fourteen prescribers, leaves 182 identical, and
keeps a number on the form for the four who have only the other one - because
a number a funder can look up beats an empty box on paper somebody reads.

Run: python qa/a-prescriber-is-named-by-the-number-a-funder-reads.py [--plant]
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RX = ROOT / "backend" / "app" / "routers" / "prescriptions_router.py"
DISP = ROOT / "backend" / "app" / "routers" / "dispensing_router.py"
SWITCH = ROOT / "backend" / "app" / "services" / "claim_switch.py"
WIRE = ROOT / "backend" / "app" / "services" / "nexus_claim.py"

sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")


def _read(path: Path) -> str:
    return path.open(encoding="utf-8", newline="").read()


class Doc:
    def __init__(self, ahfoz="", practice=""):
        self.ahfoz_number = ahfoz
        self.practice_number = practice


def faults() -> list[str]:
    out: list[str] = []
    from app.routers.prescriptions_router import _prescriber_number

    # THE RULE ITSELF, CALLED. A guard that only reads the source is satisfied
    # by a helper nothing uses.
    cases = [
        (Doc("270111", "99999"), "270111", "both on file"),
        (Doc("270111", ""), "270111", "an AHFoZ number alone"),
        (Doc("", "99999"), "99999", "a practice number alone"),
        (Doc("", ""), "", "neither"),
        (Doc("  270111  ", ""), "270111", "an AHFoZ number with spaces round it"),
    ]
    for doctor, want, what in cases:
        got = _prescriber_number(doctor)
        if got != want:
            out.append(f"with {what} the prescriber is named {got!r}, not "
                       f"{want!r}")
    if _prescriber_number(None) != "":
        out.append("a script with no prescriber names somebody")

    # AND EVERY PLACE THAT NAMES ONE USES IT.
    rx = _read(RX)
    for field, what in (('"doctor_no": _prescriber_number(rx.doctor),',
                         "the paper claim form"),
                        ("doctor_practice_no=_prescriber_number(rx.doctor),",
                         "the dispensing label")):
        if field not in rx:
            out.append(f"{what} does not use the shared rule, so it can name "
                       f"a prescriber by a number the funder cannot look up")
    if '(doctor.ahfoz_number or "").strip()' not in _read(DISP):
        out.append("the dispensing record names the prescriber by their "
                   "practice number again - that record is what a funder "
                   "query six months later is answered from")

    # AND THE WIRE HAS NOT QUIETLY CHANGED UNDER THEM.
    if 'number = (doctor.ahfoz_number or "").strip()' not in _read(SWITCH):
        out.append("claim_switch no longer reads the AHFoZ number for the "
                   "prescriber, so the wire and the paper disagree again - in "
                   "the other direction")
    if 'str(prescribed_by.get("ahfoz_number") or "").strip()' not in _read(WIRE):
        out.append("nexus_claim no longer puts the AHFoZ number in their "
                   "practiceNumber field, which is the value NH263 identify a "
                   "prescriber by whatever the key is called")
    return out


PLANTS = [
    (RX, '"doctor_no": _prescriber_number(rx.doctor),',
     '"doctor_no": (rx.doctor.practice_number or "") if rx.doctor else "",',
     "the paper claim form goes back to the practice number",
     "the paper claim form does not use the shared rule"),
    (RX, "doctor_practice_no=_prescriber_number(rx.doctor),",
     'doctor_practice_no=(rx.doctor.practice_number or "") if rx.doctor else "",',
     "the label and the claim stop agreeing",
     "the dispensing label does not use the shared rule"),
    (RX, '''    return ((getattr(doctor, "ahfoz_number", "") or "").strip()
            or (getattr(doctor, "practice_number", "") or "").strip())''',
     '''    return ((getattr(doctor, "practice_number", "") or "").strip()
            or (getattr(doctor, "ahfoz_number", "") or "").strip())''',
     "the two registers are preferred the wrong way round",
     "is named"),
    (DISP, '(((doctor.ahfoz_number or "").strip()',
     '(((doctor.practice_number or "").strip()',
     "the dispensing record goes back to the practice number",
     "answered from"),
    (SWITCH, 'number = (doctor.ahfoz_number or "").strip()',
     'number = (doctor.practice_number or "").strip()',
     "the wire stops sending the AHFoZ number",
     "the wire and the paper disagree again"),
]


def plant() -> int:
    bad = 0
    for path, find, hurt_with, label, must_say in PLANTS:
        original = _read(path)
        needle, hurt = find, hurt_with
        if needle not in original and "\r\n" in original:
            needle, hurt = needle.replace("\n", "\r\n"), hurt.replace("\n", "\r\n")
        if needle not in original:
            print(f"  CANNOT PLANT {label}: the source has moved on")
            bad += 1
            continue
        try:
            path.open("w", encoding="utf-8", newline="").write(
                original.replace(needle, hurt, 1))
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
        print("PASS: the wire, the paper claim form, the label and the "
              "dispensing record all name a prescriber by the number a funder "
              "can look them up by.")
    raise SystemExit(1 if problems else 0)
