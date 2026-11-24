# -*- coding: utf-8 -*-
"""A bill can be put on an account, from the counter that knows who pays.

"i selected a patient who is also also in the Credit Accounts and nothing
happened in the Pay & dispense, you once told me that there would be an option
to put into the account, which also makes me paranoid into thinking that even
the till credit functionality is not working"

WHAT WAS MEASURED, ON PRODUCTION, BEFORE ANYTHING WAS CHANGED.

  * 99 credit accounts at Care Xpress, 98 of them open.
  * 0 of 99 carried a `holder_patient_id`.
  * 0 of 12,321 sales had ever been billed to an account.

The till's own path was sound - `_billed_to` validates, `Sale.account_id`
stores, the statement reads it. Nothing could ever REACH it:

  1. The accounts screen had no control that sets `holder_patient_id`, so the
     column was null on every row and could only ever be null.
  2. The dispensary offered "On account" only when the patient on screen WAS
     the holder - so with the column null it never appeared for anybody.
  3. And a holder is the easy case. An institution cannot have one: a hospital
     has a contact, not a patient record. The model says so in as many words -
     "the account is the PAYER" - and the dispensary had no way to name one.

So the three things this holds are: the holder can be set, On account is
offered beyond the holder, and the account the dispenser chose is the one that
is sent.

    python -E qa/an-account-can-be-named-and-billed.py
    python -E qa/an-account-can-be-named-and-billed.py --plant
"""
import os
import re
import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parents[1]
DISP = ROOT / "frontend" / "src" / "pages" / "Dispense.tsx"
SCREEN = ROOT / "frontend" / "src" / "pages" / "CreditAccounts.tsx"
ROUTER = ROOT / "backend" / "app" / "routers" / "accounts_router.py"

findings: list[str] = []


def report(ok: bool, said: str) -> None:
    print(f"  {'ok  ' if ok else 'FAIL'}  {said}")
    if not ok:
        findings.append(said)


def sweep() -> None:
    print("An account can be named, and the bill reaches it")
    disp = DISP.read_text(encoding="utf-8", errors="replace")
    screen = SCREEN.read_text(encoding="utf-8", errors="replace")
    back = ROUTER.read_text(encoding="utf-8", errors="replace")

    # ---- 1. the link can be made at all -----------------------------------
    report("holder_patient_id" in screen,
           "the accounts screen knows about the holder")
    report("acct-holder" in screen and "usePatientSearch" in screen,
           "and a patient can be searched for and picked")
    report(re.search(r"const body = \{[\s\S]{0,400}?holder_patient_id",
                     screen) is not None,
           "the holder is sent when the account is saved")
    report(re.search(r"setForm\(account \? \{[\s\S]{0,200}?holder_patient_id",
                     screen) is not None,
           "and read back when an existing account is opened, so editing "
           "something else does not quietly clear it")

    # ---- 2. the dispensary offers it --------------------------------------
    report("patientAccount || anyAccounts" in disp,
           "On account is offered where the pharmacy bills anybody, not only "
           "where the patient is a holder")
    report('id="finish-account"' in disp,
           "and choosing it opens a panel that names who pays")
    report("acctSearch" in disp and "useAccountSearch" in disp,
           "an account that is nobody's holder can be found by name")

    # ---- 3. what is sent is what was chosen -------------------------------
    report("account_id: agreedPay === \"account\" && billTo ? billTo.id : null"
           in disp,
           "the account the dispenser chose is the account that is sent")
    # A PAYER LEFT BEHIND FROM THE LAST PATIENT is the one stale value on this
    # screen that bills a stranger for somebody else's medicine.
    report(re.search(r"setPatientAccount\(live\[0\] \|\| null\);"
                     r"[\s\S]{0,400}?setBillTo\(live\[0\] \|\| null\);",
                     disp) is not None,
           "and it follows the patient, so the last script's payer cannot "
           "carry over to this one")

    # ---- 4. the server still checks, on both routes ------------------------
    editor = re.search(r"def edit_account\(.*?(?=\n@router)", back, re.S)
    opener = re.search(r"def open_account\(.*?(?=\n@router)", back, re.S)
    if not editor or not opener:
        report(False, "open_account or edit_account has moved")
        return
    for what, body in (("opening", opener.group(0)), ("editing", editor.group(0))):
        report(re.search(r"if body\.holder_patient_id:\s*\n\s*holder = "
                         r"db\.get\(Patient", body) is not None,
               f"{what} an account refuses a holder who is not on file")


PLANTS = [
    (SCREEN,
     """      // Sent on every save, including as null, so clearing it clears it.
      holder_patient_id: form.holder_patient_id,""",
     "",
     "the holder is collected and then dropped on save"),
    (DISP,
     """                                 ...(patientAccount || anyAccounts""",
     """                                 ...(patientAccount""",
     "On account goes back to holders only, so a hospital's patient pays cash"),
    (DISP,
     """        account_id: agreedPay === "account" && billTo ? billTo.id : null,""",
     """        account_id: agreedPay === "account" && patientAccount
          ? patientAccount.id : null,""",
     "the bill ignores the account the dispenser chose"),
    (DISP,
     """        setBillTo(live[0] || null);""",
     """        if (live[0]) setBillTo(live[0]);""",
     "the previous patient's account survives onto this one"),
    (ROUTER,
     """    if body.holder_patient_id:
        holder = db.get(Patient, body.holder_patient_id)
        if not holder:
            raise HTTPException(
                400, "That patient is not on file, so the account has nobody "
                     "to hold it. Leave the holder empty for an institution.")
    if body.credit_limit is not None and body.credit_limit < 0:
        raise HTTPException(400, "A limit cannot be less than nothing. Leave "
                                 "it empty for an account with no limit.")
    account.name = body.name.strip() or account.name""",
     """    if body.credit_limit is not None and body.credit_limit < 0:
        raise HTTPException(400, "A limit cannot be less than nothing. Leave "
                                 "it empty for an account with no limit.")
    account.name = body.name.strip() or account.name""",
     "editing an account takes a holder who does not exist"),
]


def plant() -> int:
    bad = 0
    for path, anchor, broken, says in PLANTS:
        original = path.read_bytes()
        text = original.decode("utf-8").replace("\r\n", "\n")
        if text.count(anchor) != 1:
            print(f"  PLANT   {says}: source moved ({text.count(anchor)})")
            bad += 1
            continue
        path.write_text(text.replace(anchor, broken, 1), encoding="utf-8")
        try:
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            done = subprocess.run(
                [sys.executable, "-E", str(Path(__file__).resolve())],
                capture_output=True, text=True, env=env, cwd=str(ROOT))
            caught = done.returncode != 0
        finally:
            path.write_bytes(original)
        print(f"  {'bites ' if caught else 'MISSED'}  {says}")
        if not caught:
            bad += 1
    return bad


if __name__ == "__main__":
    if "--plant" in sys.argv:
        print("Planting each fault and checking the guard bites")
        raise SystemExit(1 if plant() else 0)
    sweep()
    if findings:
        print(f"\n{len(findings)} finding(s)")
        raise SystemExit(1)
    print("\nclean")
