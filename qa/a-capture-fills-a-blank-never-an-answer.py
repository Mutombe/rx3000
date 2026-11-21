# -*- coding: utf-8 -*-
"""A photograph may fill in what a record is missing. It may not correct it.

WHAT THIS IS ABOUT

A photographed script carries a date of birth, a membership number and a
prescriber's AHFoZ number, and a pharmacy's own records often carry none of
them. Writing those into a blank is worth real money - the AHFoZ number is
what a claim is adjudicated against - and writing them OVER something a person
typed is the one thing this must never do.

The paper is not automatically right. A surgery's letterhead carries last
year's membership number as often as a pharmacy's record does, OCR reads 1969
off a handwritten 1960, and `a wrong suffix answers as someone else` was
learned on exactly this kind of near-miss. So a disagreement is reported in
words and resolved by a person.

Run: python -E qa/a-capture-fills-a-blank-never-an-answer.py [--plant]
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

SCRATCH = Path(tempfile.gettempdir()) / "a-capture-fills-a-blank.db"
if SCRATCH.exists():
    try:
        SCRATCH.unlink()
    except OSError:
        pass
os.environ["DATABASE_URL"] = "sqlite:///" + str(SCRATCH).replace("\\", "/")

from app import tenancy                                        # noqa: E402
from app.database import Base, engine, job_session             # noqa: E402
from app.models import (Doctor, Patient, Pharmacy,             # noqa: E402
                        PrescriptionCapture, ScannerLink, User)
from app.services import capture_records                       # noqa: E402

#: What the camera read off the paper. One date of birth, one membership
#: number, one AHFoZ number, one practice number.
READING = {
    "patient": {"name_read": "Evangelista Chiukanga",
                "dob_read": "02/04/1969", "dob": "1969-04-02",
                "membership_read": "4410229", "scheme_read": "PLATINUM"},
    "prescriber": {"name_read": "Dr G. Mungwadzi", "ahfoz_read": "102100",
                   "practice_read": "PR-8891"},
    "lines": [], "trouble": "",
}


def a_counter(db):
    with tenancy.unscoped():
        shop = Pharmacy(name="Care Xpress")
        db.add(shop)
        db.commit()
        tenancy.set_current_pharmacy(shop.id)
        keeper = User(pharmacy_id=shop.id, username="kdeshe",
                      password_hash="x", full_name="K Deshe",
                      role="pharmacist", active=True)
        db.add(keeper)
        db.commit()
        link = ScannerLink(pharmacy_id=shop.id, code="A2C4EF", status="live",
                           user_id=keeper.id)
        db.add(link)
        db.commit()
        row = PrescriptionCapture(pharmacy_id=shop.id, link_id=link.id,
                                  state="read", taken_at=datetime.utcnow(),
                                  parsed_json=json.dumps(READING))
        db.add(row)
        db.commit()
        return shop.id, row


def faults() -> list[str]:
    bad: list[str] = []
    Base.metadata.create_all(bind=engine)
    db = job_session()
    shop_id, shot = a_counter(db)

    with tenancy.unscoped():
        tenancy.set_current_pharmacy(shop_id)

        # --------------------------------------------------------------
        # 1. A BLANK IS FILLED IN.
        # --------------------------------------------------------------
        empty = Patient(pharmacy_id=shop_id, first_name="Evangelista",
                        last_name="Chiukanga")
        db.add(empty)
        db.commit()
        got = capture_records.fill_patient(db, shot, empty)
        db.refresh(empty)
        if empty.date_of_birth != date(1969, 4, 2):
            bad.append("a patient with no date of birth on file was not given "
                       f"the one on the script (now {empty.date_of_birth!r}), "
                       "so the dispensary types it again every visit")
        if (empty.medical_aid_number or "") != "4410229":
            bad.append("a patient with no membership number on file was not "
                       "given the one printed on the script")
        if not got["filled"]:
            bad.append("two fields were filled in and the answer named none "
                       "of them, so the counter cannot be told what was "
                       "written onto a patient's record")

        # --------------------------------------------------------------
        # 2. A RECORDED VALUE IS NOT TOUCHED, AND THE DISAGREEMENT IS SAID.
        #    The whole guard. A camera is not evidence enough to overwrite a
        #    fact somebody typed.
        # --------------------------------------------------------------
        theirs = Patient(pharmacy_id=shop_id, first_name="Evangelista",
                         last_name="Chiukanga",
                         date_of_birth=date(1960, 4, 2),
                         medical_aid_number="9999111")
        db.add(theirs)
        db.commit()
        got = capture_records.fill_patient(db, shot, theirs)
        db.refresh(theirs)
        if theirs.date_of_birth != date(1960, 4, 2):
            bad.append("a date of birth somebody typed was overwritten from a "
                       "photograph, which is the one thing this must never do")
        if (theirs.medical_aid_number or "") != "9999111":
            bad.append("a membership number on file was overwritten by the "
                       "one read off a script, so a claim will go out on a "
                       "number nobody checked")
        if len(got["differs"]) != 2:
            bad.append("the script and the record disagreed about two fields "
                       f"and the answer reported {len(got['differs'])}, so a "
                       "dispenser is not told which to correct")
        if got["filled"]:
            bad.append("nothing could be filled in and the answer claimed "
                       f"{got['filled']!r} was")
        if "9999111" not in capture_records.said(got["filled"], got["differs"]):
            bad.append("the sentence for the counter does not quote what the "
                       "record actually says, so the dispenser cannot tell "
                       "which of the two is wrong")

        # --------------------------------------------------------------
        # 3. THE NAME IS NEVER WRITTEN. It is what the record was matched ON,
        #    and a reading one letter out would rename the right person.
        # --------------------------------------------------------------
        misread = Patient(pharmacy_id=shop_id, first_name="Evangelista",
                          last_name="Chintanga")
        db.add(misread)
        db.commit()
        capture_records.fill_patient(db, shot, misread)
        db.refresh(misread)
        if (misread.last_name or "") != "Chintanga":
            bad.append("a patient's name was rewritten from a photograph, so "
                       "an OCR misread becomes the name on their record")

        # --------------------------------------------------------------
        # 4. THE SCHEME IS NEVER WRITTEN AT ALL, even into a blank: routing a
        #    claim by a guessed society billed the wrong one twice.
        # --------------------------------------------------------------
        if (empty.medical_aid_id or None) is not None:
            bad.append("a medical aid was set from a scheme name read off a "
                       "photograph, and the fund decides the verdict - it is "
                       "never guessed")

        # --------------------------------------------------------------
        # 5. THE PRESCRIBER'S NUMBERS, same rule. The AHFoZ number is what
        #    the claim is adjudicated against.
        # --------------------------------------------------------------
        blank_doc = Doctor(pharmacy_id=shop_id, name="Dr G. Mungwadzi")
        db.add(blank_doc)
        db.commit()
        capture_records.fill_prescriber(db, shot, blank_doc)
        db.refresh(blank_doc)
        if (blank_doc.ahfoz_number or "") != "102100":
            bad.append("a prescriber with no AHFoZ number was not given the "
                       "one printed on the script, which is the number the "
                       "claim is adjudicated against")
        if (blank_doc.practice_number or "") != "PR-8891":
            bad.append("a prescriber's practice number was not filled in from "
                       "the script")

        held = Doctor(pharmacy_id=shop_id, name="Dr G. Mungwadzi",
                      ahfoz_number="700001")
        db.add(held)
        db.commit()
        got = capture_records.fill_prescriber(db, shot, held)
        db.refresh(held)
        if (held.ahfoz_number or "") != "700001":
            bad.append("an AHFoZ number on file was overwritten from a "
                       "photograph, so claims for that prescriber go out "
                       "under a number read off a camera")
        if not got["differs"]:
            bad.append("the AHFoZ number on file differed from the script's "
                       "and nobody was told")

        # --------------------------------------------------------------
        # 6. A CAPTURE THAT READ NOTHING WRITES NOTHING, and says why rather
        #    than claiming success.
        # --------------------------------------------------------------
        nothing = PrescriptionCapture(pharmacy_id=shop_id,
                                      link_id=shot.link_id, state="read",
                                      taken_at=datetime.utcnow(),
                                      parsed_json="")
        db.add(nothing)
        db.commit()
        fresh = Patient(pharmacy_id=shop_id, first_name="Tendai",
                        last_name="Moyo")
        db.add(fresh)
        db.commit()
        got = capture_records.fill_patient(db, nothing, fresh)
        db.refresh(fresh)
        if fresh.date_of_birth is not None or got["filled"]:
            bad.append("a capture with no reading on it still wrote something "
                       "onto a patient")
        if "missing" not in capture_records.said([], []).lower():
            bad.append("filling in nothing is reported with no reason, which "
                       "reads as a feature that did not work")

        # --------------------------------------------------------------
        # 7. A DATE THE CAMERA MANGLED IS NOT GUESSED AT.
        # --------------------------------------------------------------
        junk = PrescriptionCapture(
            pharmacy_id=shop_id, link_id=shot.link_id, state="read",
            taken_at=datetime.utcnow(),
            parsed_json=json.dumps({"patient": {"name_read": "Tendai Moyo",
                                                "dob_read": "0Z/O4/19b9"}}))
        db.add(junk)
        db.commit()
        capture_records.fill_patient(db, junk, fresh)
        db.refresh(fresh)
        if fresh.date_of_birth is not None:
            bad.append(f"a date of birth was invented out of unreadable "
                       f"writing: {fresh.date_of_birth!r}")

    db.close()
    return bad


def report() -> int:
    bad = faults()
    if not bad:
        print("ok  a photograph fills a blank date of birth, membership "
              "number, AHFoZ number and practice number; it never overwrites "
              "one that is on file, never writes a name or a scheme at all, "
              "reports every disagreement in words quoting both sides, and "
              "invents nothing out of writing it could not read")
        return 0
    print(f"\nFAIL  {len(bad)} thing(s) about what a photograph writes\n")
    for line in bad:
        print("  " + line)
    return 1


def plant() -> int:
    """Fill the field whether it is blank or not.

    Which is what "correct the details from the script" means if nobody
    thinks about it, and it looks like the feature working: records fill up,
    screens agree with the paper, and the day it matters a claim goes out on a
    membership number a camera read off a letterhead printed last year.
    """
    target = ROOT / "backend" / "app" / "services" / "capture_records.py"
    src = target.read_text(encoding="utf-8")
    anchor = "    if _blank(has):"
    if anchor not in src:
        print("FAIL  could not plant: `_put` no longer decides on a blank "
              "where this guard expects, so plant mode is testing nothing")
        return 1
    broken = src.replace(anchor, "    if True:", 1)
    target.write_text(broken, encoding="utf-8")
    try:
        import subprocess
        done = subprocess.run(
            [sys.executable, "-E", str(Path(__file__).resolve())],
            capture_output=True, text=True, cwd=str(ROOT / "backend"),
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        caught = done.returncode != 0
        said = (done.stdout or "") + (done.stderr or "")
    finally:
        target.write_text(src, encoding="utf-8")
    if caught:
        print("ok  planted fault caught: a photograph overwrote details "
              "somebody had typed")
        return 0
    print("FAIL  the planted fault went unreported")
    print(said[-1500:])
    return 1


if __name__ == "__main__":
    raise SystemExit(plant() if "--plant" in sys.argv else report())
