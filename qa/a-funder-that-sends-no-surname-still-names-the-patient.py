# -*- coding: utf-8 -*-
"""A funder that sends no surname can still have its beneficiary named.

WHAT WENT WRONG

A dependant code that is wrong is never refused. The funder answers
truthfully about whoever that code belongs to, and the reply is a perfectly
good answer about a different human being. `member_standing` knows this and
carries a correction for it: when the name disagrees, `_which_of_them` reads
the roster, picks the beneficiary who IS this patient, and the funder is
asked again under that code.

It could not fire. Two reasons, both proved against production on
17 December 2026.

  1. IT SEARCHED A ROSTER OF ONE. The correction reads `policy` out of the
     same reply. NH263 return exactly one beneficiary per lookup - the one
     asked about - so the roster holds the WRONG person and nobody else, and
     the right code is not in it to be found. The branch was written against
     Generation Health and Alliance, who do answer with the whole policy.

  2. IT MATCHED ON FIELDS THE FUNDER DOES NOT SEND. One beneficiary, exactly
     as First Mutual put it on the wire:

         {"suffix": "01", "firstName": "<given name>", "lastName": null,
          "initials": "X", "dateOfBirth": null, "status": "A"}

     `_which_of_them` required the SURNAME to agree and used the DATE OF
     BIRTH to break ties. Both are null on every beneficiary of every NH263
     membership, so the first condition could never hold.

WHAT IT COST

  One patient on a First Mutual membership is filed under dependant 00. 00
  is the PRINCIPAL, a different person; she is 01. Every lookup, every claim
  and every biometric demand for her was about him - including
  `bioEnrolmentStatus`, which is Y for him and A for her. First Mutual,
  asked to match a print belonging to the principal while she stood at the
  counter, refused her script: **161, claim requires a biometric link.** The
  counter read that as the software inventing a fingerprint requirement.

  1 of 60 recently-served CareXpress memberships is in this state. At ~600
  scripts a week that is about ten patients a week who cannot be served, and
  each one looks like a different fault.

WHAT IS CHECKED

  the NH263 shape        a roster with null surnames and null dates of birth
                         still names the right beneficiary.
  uniqueness still rules two siblings sharing a first name give NO answer.
                         That is the rule that makes this safe, and it is the
                         surname's job only by accident.
  a surname still counts where the funder DOES send one, a different family
                         with the same first name is not a match.
  the sweep is reached   when the roster cannot settle it, the codes are
                         asked. A correction that only reads the reply is a
                         correction for the funders that did not need it.

Run: python qa/a-funder-that-sends-no-surname-still-names-the-patient.py [--plant]
"""
from __future__ import annotations

import os
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
STANDING = ROOT / "backend" / "app" / "services" / "member_standing.py"
sys.path.insert(0, str(ROOT / "backend"))

# A FILE, NOT ":memory:". The in-memory URL lands on SingletonThreadPool,
# which refuses the pool arguments `database.py` passes, and the guard dies
# in create_engine before it has read a line of the thing it is checking.
import tempfile
SCRATCH = (pathlib.Path(tempfile.gettempdir())
           / f"a-funder-no-surname-{os.getpid()}.sqlite")
os.environ.setdefault("DATABASE_URL", f"sqlite:///{SCRATCH.as_posix()}")

import atexit


def _sweep_up() -> None:
    try:
        SCRATCH.unlink(missing_ok=True)
    except OSError:
        pass


atexit.register(_sweep_up)
os.environ.setdefault("SECRET_KEY", "a-guard-key-nobody-ships")


class Patient:
    def __init__(self, first, last, born=""):
        self.id = 1
        self.first_name = first
        self.last_name = last
        self.date_of_birth = born


def one(suffix, first, last=None, born=None):
    """A beneficiary shaped the way the funder actually sends one."""
    return {"suffix": suffix, "first_name": first,
            "last_name": last, "date_of_birth": born}


def faults() -> list[str]:
    from app.services import member_standing as ms

    bad: list[str] = []

    # 1. THE NH263 SHAPE: four given names, no surname, no date of birth.
    #    Invented people, shaped exactly like the reply that went wrong.
    hers = Patient("BUSISA", "NDLOVU")
    nh263 = [one("00", "TAKUDZWA"), one("01", "BUSISA"),
             one("02", "FARAI"), one("03", "RUMBIDZAI")]
    got = ms._which_of_them(hers, nh263)
    if got != "01":
        bad.append(
            "a roster with no surnames and no dates of birth - which is "
            f"every NH263 roster - named {got or 'nobody'} for the patient "
            "at dependant 01. A record filed under 00 would go on being "
            "looked up and claimed for as the principal.")

    # 2. UNIQUENESS IS THE RULE THAT KEEPS IT SAFE.
    twins = [one("01", "TENDAI"), one("02", "TENDAI")]
    if ms._which_of_them(Patient("TENDAI", "MOYO"), twins) != "":
        bad.append(
            "two beneficiaries share the first name TENDAI and one of them "
            "was picked. Dispensing against the wrong sibling's benefit is "
            "the thing this refusal exists to prevent.")

    # 3. A SURNAME STILL COUNTS WHERE THEY SEND ONE.
    mixed = [one("01", "TENDAI", "NCUBE"), one("02", "RUVIMBO", "MOYO")]
    if ms._which_of_them(Patient("TENDAI", "MOYO"), mixed) != "":
        bad.append(
            "the funder sent surnames and TENDAI NCUBE was accepted as "
            "TENDAI MOYO. A surname that is sent must still be honoured.")
    if ms._which_of_them(Patient("RUVIMBO", "MOYO"), mixed) != "02":
        bad.append("a roster WITH surnames stopped matching at all.")

    # 4. A PATIENT WITH NO SURNAME ON FILE IS STILL FOUND.
    if ms._which_of_them(Patient("ANNA", ""), [one("00", "ANNA")]) != "00":
        bad.append(
            "a patient imported without a surname could not be matched "
            "against a funder that sends none either.")

    # 5. THE SWEEP IS REACHED WHEN THE ROSTER CANNOT SETTLE IT.
    if not hasattr(ms, "_sweep_for_them"):
        bad.append(
            "`_sweep_for_them` is gone. A correction that only reads the "
            "roster in the reply is a correction for the funders that return "
            "a roster, which is not the ones this went wrong on.")
    else:
        src = STANDING.open(encoding="utf-8", newline="").read()
        # `instead =`, not the bare name: `def _sweep_for_them(patient, ...`
        # contains the call's own spelling, so a check for the name alone is
        # satisfied by the definition and passes with the call deleted.
        if "instead = _sweep_for_them(" not in src:
            bad.append(
                "`_sweep_for_them` is defined and never called, so a wrong "
                "dependant code is still only correctable on a funder that "
                "volunteers the whole policy.")
        if "copy_context" not in src:
            bad.append(
                "the sweep's threads do not carry this request's context, so "
                "every enquiry in it goes out unscoped and quotes another "
                "pharmacy's AHFoZ number - which every fund answers with "
                "'provider not launched'.")
    return bad


PLANTS = [
    (STANDING,
     """    def _same(p) -> bool:
        if _tidy(p.get("first_name")) != first:
            return False
        theirs = _tidy(p.get("last_name"))""",
     """    def _same(p) -> bool:
        if _tidy(p.get("first_name")) != first:
            return False
        theirs = _tidy(p.get("last_name"))
        if not theirs:
            return False""",
     "the surname is demanded again, as it was",
     "which is every NH263 roster"),
    (STANDING,
     """    if len(close) != 1:
        return ""
    return str(close[0].get("suffix") or "").strip()""",
     """    if not close:
        return ""
    return str(close[0].get("suffix") or "").strip()""",
     "the first of several matches is picked instead of refusing",
     "share the first name TENDAI"),
    (STANDING,
     """        if not instead:
            instead = _sweep_for_them(patient, enquire, adapter, way)""",
     """        if not instead:
            instead = \"\"""",
     "the sweep is never reached",
     "defined and never called"),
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
                print("    " + said.strip().replace("\n", "\n    ")[:700])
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
        print("PASS: a beneficiary is named from the fields the funder "
              "actually sends, only when exactly one of them is this "
              "patient, and the codes are swept when the reply cannot "
              "settle it.")
    raise SystemExit(1 if problems else 0)
