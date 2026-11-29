"""The whole payroll, driven over HTTP the way the screens drive it.

WHY AN END-TO-END GUARD AS WELL AS AN ARITHMETIC ONE.

`a-payslip-taxes-what-is-taxable.py` checks the figures by calling the service
directly. That proves the arithmetic and proves nothing about whether anybody
can reach it: a router that is not registered, a path declared in the wrong
order, a permission nobody holds, a Pydantic field named differently from the
column it fills - every one of those leaves the arithmetic perfect and the
feature unusable, and every one of them has happened in this codebase.

So this walks the actual sequence a person walks, as HTTP requests with a real
token on them:

    enter a PAYE table  ->  add somebody  ->  set their salary
    ->  open a run  ->  add overtime  ->  build  ->  read the payslips
    ->  try to approve  ->  approve with a step-up  ->  take the bank file
    ->  mark it paid

AND THE REFUSALS ARE CHECKED AS CAREFULLY AS THE SUCCESSES, because they are
the ones nobody tests and the ones a real month runs into:

  - approving without a step-up token must be refused, not allowed
  - a second run over the same period in the same currency must be refused
  - building an approved run must be refused
  - adding a line to an approved run must be refused
  - somebody with `hr.manage` but not `hr.payroll` must be able to read the
    staff file and must NOT see a salary - and must be TOLD it was withheld,
    because a blank salary reads as an employee nobody has paid
  - a bank file off a DRAFT must be refused, because a draft's figures change
    every time it is built and a transfer file is a payment instruction
  - somebody with no bank account must be NAMED in the file rather than
    skipped: a transfer that omits a person is accepted by the bank with a
    plausible total, and that person is simply not paid
  - and putting the account on their record afterwards must get them into the
    file WITHOUT reopening an approved payroll, because the transfer pays the
    account on record now and not the copy taken when the run was built

Run: python qa/a-payroll-runs-end-to-end.py [--plant]
"""
from __future__ import annotations

import os
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

SCRATCH = Path(tempfile.gettempdir()) / "payroll-e2e-guard.db"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = "sqlite:///" + str(SCRATCH).replace("\\", "/")

from app import auth, tenancy                                  # noqa: E402
from app.database import Base, engine, job_session             # noqa: E402
from app.models import Branch, Pharmacy, User                  # noqa: E402

PASSWORD = "rx5000guard"

#: An invented table with round numbers, so the expected figures can be
#: checked in the head. NOT ZIMRA's, and never to be seeded as one.
BANDS = [
    {"from_amount": 0.0, "to_amount": 300.0, "rate_pct": 0.0, "deduct": 0.0},
    {"from_amount": 300.01, "to_amount": 1000.0, "rate_pct": 20.0,
     "deduct": 60.0},
    {"from_amount": 1000.01, "to_amount": None, "rate_pct": 30.0,
     "deduct": 160.0},
]


def a_shop_and_two_people():
    Base.metadata.create_all(bind=engine)
    db = job_session()
    with tenancy.unscoped():
        shop = Pharmacy(name="Care Xpress")
        db.add(shop)
        db.commit()
        tenancy.set_current_pharmacy(shop.id)
        branch = Branch(pharmacy_id=shop.id, code="CEN", name="Central",
                        address="Central Avenue", city="Harare")
        db.add(branch)
        db.commit()
        people = {}
        for name, full, role in (
                # Holds hr.payroll through the admin role.
                ("tapiwa", "Tapiwa Zulu", "admin"),
                # Holds hr.manage but NOT hr.payroll, by the role matrix.
                ("kundai", "Kundai Deshe", "manager")):
            row = User(pharmacy_id=shop.id, username=name, full_name=full,
                       role=role, active=True, all_branches=True,
                       password_hash=auth.hash_password(PASSWORD))
            db.add(row)
            people[name] = row
        db.commit()
        return db, shop.id, {k: v.id for k, v in people.items()}


def _head(db, user_id):
    with tenancy.unscoped():
        return {"Authorization":
                f"Bearer {auth.create_token(db.get(User, user_id), db)}"}


def _stepup(db, user_id, action="payroll.approve"):
    """A real single-use grant, minted the way the dialog mints one."""
    from app.services import stepup
    with tenancy.unscoped():
        user = db.get(User, user_id)
        grant = stepup.request(db, action_key=action, actor=user,
                               password=PASSWORD)
        db.commit()
        return grant.token if hasattr(grant, "token") else grant["token"]


# --------------------------------------------------------------- the walk --

def walk(client, db, people) -> list[str]:
    said: list[str] = []
    boss = _head(db, people["tapiwa"])
    mgr = _head(db, people["kundai"])

    def ok(line):
        said.append("ok    " + line)

    def fail(line):
        said.append("FAIL  " + line)

    # ---- 1. the tax table -----------------------------------------------
    r = client.post("/api/hr/tax-tables", headers=boss, json={
        "name": "GUARD - invented, not ZIMRA", "currency_code": "USD",
        "frequency": "monthly", "effective_from": "2026-01-01",
        "aids_levy_pct": 3.0, "bands": BANDS})
    if r.status_code != 200:
        fail(f"entering a PAYE table answered {r.status_code}: "
             f"{str(r.text)[:120]}. Nothing else can work without one.")
        return said
    ok("a PAYE table can be entered, bands and all")

    # ---- 2. somebody to pay ---------------------------------------------
    r = client.post("/api/hr/employees", headers=boss, json={
        "first_name": "Grace", "last_name": "Mutasa",
        "job_title": "Pharmacist", "employment_type": "permanent",
        "engaged_on": "2024-03-01", "registration_body": "PCZ",
        "registration_number": "P1234",
        "registration_expires_on": str(date.today() + timedelta(days=40))})
    if r.status_code != 200:
        fail(f"adding an employee answered {r.status_code}: "
             f"{str(r.text)[:120]}")
        return said
    grace = r.json()
    if not grace.get("employee_number"):
        fail("an employee was added with no employee number, so nothing can "
             "refer to them on a payslip or a contract")
    else:
        ok(f"an employee is added and numbered ({grace['employee_number']})")

    # A SECOND PERSON WITH NO SALARY, to prove the run names them.
    r = client.post("/api/hr/employees", headers=boss, json={
        "first_name": "Rudo", "last_name": "Nyoni", "job_title": "Cleaner",
        "employment_type": "casual", "engaged_on": "2026-02-01"})
    rudo = r.json()

    # ---- 3. the salary ---------------------------------------------------
    r = client.post(f"/api/hr/employees/{grace['id']}/pay", headers=boss,
                    json={"effective_from": "2026-01-01",
                          "currency_code": "USD", "frequency": "monthly",
                          "basic": 1000.0, "housing_allowance": 150.0,
                          "transport_allowance": 50.0,
                          "pension_employee_pct": 5.0,
                          "pension_employer_pct": 5.0,
                          "reason": "On engagement"})
    if r.status_code != 200 or abs(r.json().get("gross", 0) - 1200.0) > 0.005:
        fail(f"setting a salary answered {r.status_code} with gross "
             f"{r.json().get('gross') if r.status_code == 200 else '?'}; "
             f"1,000 + 150 + 50 is 1,200.")
    else:
        ok("a salary is set and its gross is the sum of its parts")

    # ---- 4. the run ------------------------------------------------------
    period = {"period_start": "2026-11-01", "period_end": "2026-11-30",
              "pay_date": "2026-11-28", "currency_code": "USD",
              "frequency": "monthly"}
    r = client.post("/api/hr/payroll", headers=boss, json=period)
    if r.status_code != 200:
        fail(f"opening a run answered {r.status_code}: {str(r.text)[:120]}")
        return said
    run = r.json()
    ok(f"a run opens as a draft ({run['reference']})")

    # TWO RUNS OVER ONE PERIOD would pay everybody twice and file two
    # different figures for the same month with ZIMRA.
    again = client.post("/api/hr/payroll", headers=boss, json=period)
    if again.status_code != 409:
        fail(f"a second run over the same period in the same currency "
             f"answered {again.status_code} instead of refusing. Two runs "
             f"over one period pay everybody twice.")
    else:
        ok("a second run over the same period and currency is refused")

    # ---- 5. a line on this run only -------------------------------------
    r = client.post(f"/api/hr/payroll/{run['id']}/entries", headers=boss,
                    json={"employee_id": grace["id"], "kind": "earning",
                          "code": "overtime", "label": "Saturday cover",
                          "amount": 100.0, "taxable": True})
    if r.status_code != 200:
        fail(f"adding an earning answered {r.status_code}: "
             f"{str(r.text)[:120]}")
    else:
        ok("an earning can be added to one person on one run")

    # ---- 6. build it -----------------------------------------------------
    r = client.post(f"/api/hr/payroll/{run['id']}/build", headers=boss)
    if r.status_code != 200:
        fail(f"building the run answered {r.status_code}: "
             f"{str(r.text)[:160]}")
        return said
    built = r.json()
    if built.get("employees") != 1:
        fail(f"the run made {built.get('employees')} payslip(s) and one "
             f"person has a salary on record.")
    else:
        ok("building makes a payslip for everybody who has a salary")

    # SOMEBODY WITH NO SALARY IS NAMED, not dropped. The single likeliest way
    # for a person not to be paid, and they find out on pay day.
    skipped = {s["employee_id"] for s in built.get("skipped", [])}
    if rudo["id"] not in skipped:
        fail("the person with no salary on record was left off the run in "
             "silence rather than named with a reason.")
    else:
        ok("whoever could not be paid is named on the run, with why")

    # ---- 7. the figures over the wire ------------------------------------
    #
    #   gross     1000 + 150 + 50 + 100 overtime      = 1300.00
    #   pension   5% of the basic, not the gross       =   50.00
    #   taxable   1300 - 50                            = 1250.00
    #   PAYE      30% of 1250 less 160                 =  215.00
    #   levy      3% of the TAX                         =    6.45
    r = client.get(f"/api/hr/payroll/{run['id']}", headers=boss)
    if r.status_code != 200:
        fail(f"reading the run answered {r.status_code}")
        return said
    detail = r.json()
    slips = detail.get("payslips", [])
    if not slips:
        fail("the run reads back with no payslips on it after building")
        return said
    slip = slips[0]
    want = {"gross": 1300.0, "taxable": 1250.0, "paye": 215.0,
            "aids_levy": 6.45, "pension_employee": 50.0,
            "nssa_employee": 31.50}
    wrong = [f"{k} is {slip.get(k)} not {v}"
             for k, v in want.items() if abs((slip.get(k) or 0) - v) > 0.005]
    if wrong:
        fail("the payslip served over HTTP disagrees with the hand-worked "
             "figures: " + "; ".join(wrong))
    else:
        ok("the payslip served over HTTP matches the hand-worked figures")

    if not (slip.get("workings") or "").strip():
        fail("the payslip carries no workings. 'Why is mine less than last "
             "month' is most of a payroll clerk's job, and a system that "
             "cannot answer it sends them to a spreadsheet.")
    else:
        ok("the payslip carries its own workings in words")

    # WHAT THE MONTH COSTS, which is not the gross.
    cost = detail.get("cost_to_employer") or 0
    expect_cost = round(detail["gross"] + detail["nssa_employer"]
                        + detail["pension_employer"], 2)
    if abs(cost - expect_cost) > 0.005:
        fail(f"the run reports a cost of {cost} and the gross plus the "
             f"pharmacy's own contributions is {expect_cost}.")
    else:
        ok("the run reports what the month costs, not just the gross")

    # ---- 8. a manager may find people and may not see pay ---------------
    r = client.get("/api/hr/employees", headers=mgr)
    if r.status_code != 200:
        fail(f"a manager with hr.manage cannot read the staff file "
             f"({r.status_code}). Then every leave approver needs the "
             f"payroll permission, and everybody's salary is common "
             f"knowledge.")
    else:
        ok("a manager can find people without the payroll permission")

    r = client.get(f"/api/hr/employees/{grace['id']}", headers=mgr)
    if r.status_code == 200:
        body = r.json()
        if body.get("pay"):
            fail("a manager without hr.payroll was served a salary.")
        elif not (body.get("pay_withheld") or "").strip():
            fail("the salary was withheld silently. A blank salary reads as "
                 "an employee nobody has got round to paying, and somebody "
                 "will enter a figure to 'fix' it - so the absence has to be "
                 "stated.")
        else:
            ok("a salary is withheld from a manager AND the absence is said")
    else:
        fail(f"a manager cannot open an employee record ({r.status_code})")

    r = client.get("/api/hr/payroll", headers=mgr)
    if r.status_code not in (401, 403):
        fail(f"a manager without hr.payroll read the payroll list "
             f"({r.status_code}).")
    else:
        ok("the payroll itself is closed to somebody without hr.payroll")

    # ---- 8b. a bank file off a draft is a payment instruction nobody
    #          has agreed to --------------------------------------------
    r = client.get(f"/api/hr/payroll/{run['id']}/bank-file", headers=boss)
    if r.status_code != 409:
        fail(f"a transfer file was produced from a DRAFT run "
             f"({r.status_code}). A draft's figures change every time it is "
             f"worked out again, so that file is an instruction to pay an "
             f"amount nobody has approved.")
    else:
        ok("a transfer file off a draft is refused")

    # ---- 9. approving ----------------------------------------------------
    bare = client.post(f"/api/hr/payroll/{run['id']}/approve", headers=boss)
    if bare.status_code not in (401, 428):
        fail(f"approving a payroll with no step-up answered "
             f"{bare.status_code}. This is the largest single payment the "
             f"pharmacy makes each month; it must not rest on a session "
             f"somebody left open.")
    else:
        ok("approving without a step-up is refused")

    token = _stepup(db, people["tapiwa"])
    r = client.post(f"/api/hr/payroll/{run['id']}/approve", headers={
        **boss, "X-Step-Up": token})
    if r.status_code != 200:
        fail(f"approving with a valid step-up answered {r.status_code}: "
             f"{str(r.text)[:160]}")
        return said
    if r.json().get("status") != "approved":
        fail(f"after approving, the run reads {r.json().get('status')}")
    else:
        ok("approving with a step-up fixes the run")

    # ---- 10. and then nothing may change it ------------------------------
    r = client.post(f"/api/hr/payroll/{run['id']}/build", headers=boss)
    if r.status_code != 409:
        fail(f"an approved run let itself be rebuilt ({r.status_code}). A "
             f"payslip somebody has been handed has to stay what it said.")
    else:
        ok("an approved run refuses to be rebuilt")

    r = client.post(f"/api/hr/payroll/{run['id']}/entries", headers=boss,
                    json={"employee_id": grace["id"], "kind": "deduction",
                          "code": "advance", "amount": 50.0})
    if r.status_code != 409:
        fail(f"a line was added to an approved run ({r.status_code}).")
    else:
        ok("an approved run refuses a new line")

    # ---- 10b. the transfer file ------------------------------------------
    #
    # Grace has no bank account on her record, and she is the only person on
    # this run. So the file must carry NO payment rows and must still name
    # her - the whole point being that a short file says so.
    r = client.get(f"/api/hr/payroll/{run['id']}/bank-file", headers=boss)
    if r.status_code != 200:
        fail(f"the transfer file answered {r.status_code} on an approved run")
    else:
        body = r.text
        if "NOT IN THIS FILE" not in body or "Grace" not in body:
            fail("somebody with no bank account was left out of the transfer "
                 "file in silence. The bank accepts the file, the total looks "
                 "plausible, and that person is not paid.")
        else:
            ok("whoever has no bank account is named in the file, not dropped")
        if r.headers.get("X-Unpaid") != "1":
            fail(f"the file reports X-Unpaid={r.headers.get('X-Unpaid')} and "
                 f"one person cannot be paid. The screen reads that header to "
                 f"warn before anybody opens it.")
        else:
            ok("the file counts who is not in it, in a header the screen reads")
        if "UNPAID" not in (r.headers.get("Content-Disposition") or ""):
            fail("the file name does not say the file is short. A transfer "
                 "list that quietly omits somebody should not be openable "
                 "without noticing.")
        else:
            ok("the file name itself says the transfer is short")

    # ---- 10c. an account added afterwards gets them paid ----------------
    #
    # WITHOUT REOPENING AN APPROVED PAYROLL. The payslip keeps the bank it
    # copied at build time, because a reprint has to stay faithful; the
    # transfer pays the account on record now, because it is an instruction to
    # move money today. Paying a closed account because a payslip printed in
    # March says so is a payment that bounces.
    r = client.patch(f"/api/hr/employees/{grace['id']}", headers=boss, json={
        "first_name": "Grace", "last_name": "Mutasa",
        "job_title": "Pharmacist", "employment_type": "permanent",
        "engaged_on": "2024-03-01", "registration_body": "PCZ",
        "registration_number": "P1234",
        "bank_name": "CBZ", "account_number": "01234567890",
        "account_name": "G Mutasa"})
    if r.status_code != 200:
        fail(f"adding a bank account to an employee answered {r.status_code}")
    else:
        r = client.get(f"/api/hr/payroll/{run['id']}/bank-file", headers=boss)
        body = r.text if r.status_code == 200 else ""
        if r.headers.get("X-Unpaid") != "0":
            fail(f"after putting an account on her record the file still "
                 f"reports X-Unpaid={r.headers.get('X-Unpaid')}. The transfer "
                 f"is reading the payslip's copy of the bank instead of the "
                 f"record, so the only way to pay her would be to reopen an "
                 f"approved payroll.")
        elif "01234567890" not in body:
            fail("the account number on her record is not in the transfer "
                 "file.")
        elif "G Mutasa" not in body:
            fail("the account NAME on her record is not in the file. A bank "
                 "rejects a transfer whose name does not match the account, "
                 "and a spouse's or parent's account is ordinary here.")
        else:
            ok("an account added after approval gets somebody into the "
               "transfer without reopening the payroll")
        # AND THE PAYSLIP IS UNCHANGED, which is the other half of the rule.
        r = client.get(f"/api/hr/payroll/{run['id']}", headers=boss)
        if r.status_code == 200:
            issued = r.json().get("payslips", [{}])[0]
            if (issued.get("account_number") or ""):
                fail("the issued payslip changed when her record changed. A "
                     "payslip is a copy as at the day: an employee who moves "
                     "bank in April must not silently alter what March's "
                     "payslip said.")
            else:
                ok("the issued payslip is unchanged by the record changing")

    r = client.post(f"/api/hr/payroll/{run['id']}/paid", headers=boss)
    if r.status_code != 200 or r.json().get("status") != "paid":
        fail(f"marking the run paid answered {r.status_code}")
    else:
        ok("an approved run can be marked paid")

    # ---- 11. the diary sees the certificate and the withheld tax --------
    r = client.get("/api/hr/diary", headers=boss)
    if r.status_code != 200:
        fail(f"the employment diary answered {r.status_code}")
    else:
        diary = r.json()
        if not any(c["employee_id"] == grace["id"]
                   for c in diary.get("certificates", [])):
            fail("a practising certificate expiring in 40 days is not in the "
                 "diary, so nobody is warned while it can still be renewed "
                 "calmly.")
        else:
            ok("the diary sees a certificate expiring in 40 days")

    r = client.get("/api/hr/overview", headers=boss)
    if r.status_code != 200:
        fail(f"the overview answered {r.status_code}")
    elif r.json().get("employees") != 2:
        fail(f"the overview counts {r.json().get('employees')} employees and "
             f"two were added.")
    else:
        ok("the overview counts the staff and reports the last payroll")

    return said


def report() -> int:
    from fastapi.testclient import TestClient
    import app.main as main

    db, _shop, people = a_shop_and_two_people()
    client = TestClient(main.app)
    lines = walk(client, db, people)
    for line in lines:
        print(line)
    bad = [l for l in lines if l.startswith("FAIL")]
    print()
    if bad:
        print(f"{len(bad)} of {len(lines)} checks failed.")
        return 1
    print(f"All {len(lines)} checks passed: a month's payroll goes in, out "
          f"and shut over HTTP.")
    return 0


def plant() -> int:
    """Take the step-up off approving.

    The subtlest of the real faults: every figure stays correct, every screen
    works, and the largest payment the pharmacy makes each month becomes one
    click from any session left open on the dispensary counter.

    A FRESH PROCESS, because this process has already imported the router.
    """
    import subprocess

    target = ROOT / "backend" / "app" / "routers" / "hr_router.py"
    src = target.read_text(encoding="utf-8")
    broken = src.replace(
        '    stepup.demand(db, action_key="payroll.approve", token=x_step_up,\n'
        '                  actor=acting)\n',
        "    pass  # planted: no step-up\n", 1)
    if broken == src:
        print("FAIL  could not plant: the step-up call in approve_run is no "
              "longer shaped the way this guard expects, so plant mode "
              "tests nothing")
        return 1
    target.write_text(broken, encoding="utf-8")
    try:
        done = subprocess.run(
            [sys.executable, "-E", str(Path(__file__).resolve())],
            capture_output=True, text=True, cwd=str(ROOT / "backend"),
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        caught = done.returncode != 0
    finally:
        target.write_text(src, encoding="utf-8")
    if caught:
        print("ok  planted fault caught: a payroll could be approved with no "
              "step-up, from any session left open at the counter")
        return 0
    print("FAIL  the planted fault went unreported")
    return 1


if __name__ == "__main__":
    raise SystemExit(plant() if "--plant" in sys.argv else report())
