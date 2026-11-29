"""The staff file, the payroll, and the dates that have consequences.

TWO CAPABILITIES, NOT ONE, and the split is the point: `hr.manage` is the
staff file - contracts, certificates, leave, next of kin - and `hr.payroll`
is what people are paid. A practice manager who records a sick note and
renews a certificate does not need to know the wage bill, and granting one in
order to do the other is how everybody's salary becomes common knowledge.

So every salary and payslip endpoint below is gated on `hr.payroll`, and
every employee record endpoint on `hr.manage`. The employee LIST is readable
with either, because a leave approver has to be able to find a person - and
it does not carry a figure.
"""
from datetime import date, datetime

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from .. import auth as _auth
from .. import helpers
from ..auth import get_current_user
from ..database import get_db
from ..models import (Employee, EmployeePay, Holiday, LeaveRequest,
                      LeaveType, PayrollEntry, PayrollRun, Payslip,
                      TaxBand, TaxTable, User)
from ..services import (config, holidays as holiday_svc, hr_diary,
                        paging, payroll as payroll_svc, permissions,
                        stepup)

router = APIRouter(prefix="/api/hr", tags=["people"],
                   dependencies=[Depends(get_current_user)])


# ---------------------------------------------------------------------------
#  Shapes
# ---------------------------------------------------------------------------

class EmployeeIn(BaseModel):
    first_name: str
    last_name: str
    other_names: str = ""
    known_as: str = ""
    national_id: str = ""
    date_of_birth: date | None = None
    gender: str = ""
    marital_status: str = ""
    phone: str = ""
    email: str = ""
    address: str = ""
    town: str = ""
    next_of_kin: str = ""
    next_of_kin_phone: str = ""
    next_of_kin_relationship: str = ""
    job_title: str = ""
    department: str = ""
    branch_id: int | None = None
    reports_to_id: int | None = None
    employment_type: str = "permanent"
    engaged_on: date | None = None
    probation_ends_on: date | None = None
    contract_ends_on: date | None = None
    status: str = "active"
    registration_body: str = ""
    registration_number: str = ""
    registration_expires_on: date | None = None
    qualifications: str = ""
    bank_name: str = ""
    bank_branch: str = ""
    account_name: str = ""
    account_number: str = ""
    nssa_number: str = ""
    tax_number: str = ""
    pension_number: str = ""
    medical_aid_number: str = ""
    paye_applies: bool = True
    nssa_applies: bool = True
    tax_note: str = ""
    user_id: int | None = None
    notes: str = ""


class PayIn(BaseModel):
    effective_from: date
    currency_code: str = "USD"
    frequency: str = "monthly"
    basic: float = Field(0, ge=0)
    housing_allowance: float = Field(0, ge=0)
    transport_allowance: float = Field(0, ge=0)
    other_allowance: float = Field(0, ge=0)
    other_allowance_label: str = ""
    pension_employee_pct: float = Field(0, ge=0, le=100)
    pension_employer_pct: float = Field(0, ge=0, le=100)
    union_dues: float = Field(0, ge=0)
    medical_aid_employee: float = Field(0, ge=0)
    medical_aid_employer: float = Field(0, ge=0)
    reason: str = ""


class RunIn(BaseModel):
    period_start: date
    period_end: date
    pay_date: date | None = None
    currency_code: str = "USD"
    frequency: str = "monthly"
    branch_id: int | None = None
    notes: str = ""


class EntryIn(BaseModel):
    employee_id: int
    kind: str = "earning"
    code: str = ""
    label: str = ""
    amount: float
    taxable: bool = True
    note: str = ""


class BandIn(BaseModel):
    from_amount: float = 0.0
    to_amount: float | None = None
    rate_pct: float = 0.0
    deduct: float = 0.0


class TableIn(BaseModel):
    name: str
    currency_code: str = "USD"
    frequency: str = "monthly"
    effective_from: date
    effective_to: date | None = None
    aids_levy_pct: float = 3.0
    note: str = ""
    bands: list[BandIn] = []


class LeaveTypeIn(BaseModel):
    name: str
    code: str = ""
    days_per_year: float = 0.0
    paid: bool = True
    half_pay_days: float = 0.0
    accrues_monthly: bool = True
    carry_over_days: float = 0.0
    needs_evidence: bool = False
    note: str = ""


class LeaveIn(BaseModel):
    employee_id: int
    leave_type_id: int | None = None
    from_date: date
    to_date: date
    days: float = Field(0, ge=0)
    reason: str = ""


class HolidayIn(BaseModel):
    name: str
    on_date: date
    kind: str = "public"
    closed: bool = True
    recurring: bool = False
    note: str = ""


class DecisionIn(BaseModel):
    decision: str
    note: str = ""


# ---------------------------------------------------------------------------
#  Employees
# ---------------------------------------------------------------------------

def _person(db: Session, row: Employee, *, with_pay: bool = False) -> dict:
    """One employee, said in words wherever a date would be a riddle."""
    today = date.today()
    cert = row.registration_expires_on
    cert_days = (cert - today).days if cert else None
    contract_days = ((row.contract_ends_on - today).days
                     if row.contract_ends_on else None)
    out = {
        "id": row.id,
        "employee_number": row.employee_number,
        "name": row.name,
        "legal_name": row.legal_name,
        "first_name": row.first_name, "last_name": row.last_name,
        "other_names": row.other_names or "", "known_as": row.known_as or "",
        "national_id": row.national_id or "",
        "date_of_birth": row.date_of_birth.isoformat()
                         if row.date_of_birth else "",
        "gender": row.gender or "", "marital_status": row.marital_status or "",
        "phone": row.phone or "", "email": row.email or "",
        "address": row.address or "", "town": row.town or "",
        "next_of_kin": row.next_of_kin or "",
        "next_of_kin_phone": row.next_of_kin_phone or "",
        "next_of_kin_relationship": row.next_of_kin_relationship or "",
        "job_title": row.job_title or "",
        "department": row.department or "",
        "branch_id": row.branch_id,
        "branch": row.branch.name if row.branch else "",
        "reports_to_id": row.reports_to_id,
        "reports_to": row.reports_to.name if row.reports_to else "",
        "employment_type": row.employment_type or "",
        "engaged_on": row.engaged_on.isoformat() if row.engaged_on else "",
        "probation_ends_on": (row.probation_ends_on.isoformat()
                              if row.probation_ends_on else ""),
        "contract_ends_on": (row.contract_ends_on.isoformat()
                             if row.contract_ends_on else ""),
        "status": row.status or "",
        "left_on": row.left_on.isoformat() if row.left_on else "",
        "leaving_reason": row.leaving_reason or "",
        "registration_body": row.registration_body or "",
        "registration_number": row.registration_number or "",
        "registration_expires_on": cert.isoformat() if cert else "",
        "qualifications": row.qualifications or "",
        "nssa_number": row.nssa_number or "",
        "tax_number": row.tax_number or "",
        "pension_number": row.pension_number or "",
        "medical_aid_number": row.medical_aid_number or "",
        "paye_applies": bool(row.paye_applies),
        "nssa_applies": bool(row.nssa_applies),
        "tax_note": row.tax_note or "",
        "user_id": row.user_id,
        "username": row.user.username if row.user else "",
        "notes": row.notes or "",
        # NEVER A DASH. Each of these says what is missing rather than
        # drawing a line where a fact should be - "no certificate recorded"
        # and "expires in 40 days" are different situations and a dash is
        # both of them.
        "how_long": (
            f"{(today - row.engaged_on).days // 365} year(s) here"
            if row.engaged_on and (today - row.engaged_on).days >= 365
            else f"{(today - row.engaged_on).days} day(s) here"
            if row.engaged_on else "no engagement date on record"),
        "certificate_says": (
            "no practising certificate recorded" if not cert
            else f"LAPSED {abs(cert_days)} day(s) ago" if cert_days < 0
            else f"expires in {cert_days} day(s)" if cert_days <= 60
            else f"valid until {cert.isoformat()}"),
        "certificate_state": (
            "none" if not cert else "lapsed" if cert_days < 0
            else "expiring" if cert_days <= 60 else "valid"),
        "contract_says": (
            "no end date, so permanent" if not row.contract_ends_on
            else f"RAN OUT {abs(contract_days)} day(s) ago"
            if contract_days < 0
            else f"ends in {contract_days} day(s)"),
    }
    if with_pay:
        current = payroll_svc.pay_on(db, row.id, today)
        out["pay"] = _pay(current) if current else None
        out["pay_history"] = [
            _pay(p) for p in sorted(row.pay,
                                    key=lambda p: p.effective_from,
                                    reverse=True)]
    return out


def _pay(row: EmployeePay) -> dict:
    return {
        "id": row.id,
        "effective_from": row.effective_from.isoformat(),
        "currency_code": row.currency_code or "USD",
        "frequency": row.frequency or "monthly",
        "basic": round(row.basic or 0, 2),
        "housing_allowance": round(row.housing_allowance or 0, 2),
        "transport_allowance": round(row.transport_allowance or 0, 2),
        "other_allowance": round(row.other_allowance or 0, 2),
        "other_allowance_label": row.other_allowance_label or "",
        "pension_employee_pct": row.pension_employee_pct or 0,
        "pension_employer_pct": row.pension_employer_pct or 0,
        "union_dues": round(row.union_dues or 0, 2),
        "medical_aid_employee": round(row.medical_aid_employee or 0, 2),
        "medical_aid_employer": round(row.medical_aid_employer or 0, 2),
        "gross": row.gross,
        "reason": row.reason or "",
        "set_by": row.created_by.full_name if row.created_by else "",
        "set_at": row.created_at.isoformat() if row.created_at else "",
    }


@router.get("/employees")
def list_employees(q: str = "", status: str = "", branch_id: int | None = None,
                   department: str = "", employment_type: str = "",
                   page: int = 1, per_page: int = 50,
                   db: Session = Depends(get_db),
                   _may=Depends(_auth.requires("hr.manage"))):
    """The staff file.

    NO SALARY ON THIS ENDPOINT, deliberately. A leave approver has to be able
    to find a person, and this is the screen they find them on - so it is
    gated on keeping the staff file rather than on seeing the payroll, and it
    carries nothing that would make that distinction pointless.
    """
    query = db.query(Employee)
    if q.strip():
        like = f"%{q.strip().lower()}%"
        query = query.filter(or_(
            func.lower(Employee.first_name).like(like),
            func.lower(Employee.last_name).like(like),
            func.lower(Employee.known_as).like(like),
            func.lower(Employee.employee_number).like(like),
            func.lower(Employee.job_title).like(like),
            func.lower(Employee.national_id).like(like)))
    if status:
        query = query.filter(Employee.status == status)
    else:
        # The default is the people who work here. Somebody who left in 2023
        # is kept and findable, and putting them in front of everybody every
        # day would make the list useless within a year.
        query = query.filter(Employee.status.in_(
            ("active", "on_leave", "suspended")))
    if branch_id:
        query = query.filter(Employee.branch_id == branch_id)
    if department:
        query = query.filter(func.lower(Employee.department)
                             == department.strip().lower())
    if employment_type:
        # ON THE SERVER, BECAUSE THE LIST IS PAGED. The screen used to narrow
        # by employment type in the browser, which was right while it held
        # every employee: a round trip to filter forty rows is slower than
        # the eye. The moment a pager arrived it became wrong in a way nobody
        # would see - "Locum" would hide the permanent staff on page one and
        # the count beside it would still say 250, so a pharmacy with four
        # locums on page three would be told it had none.
        query = query.filter(func.lower(Employee.employment_type)
                             == employment_type.strip().lower())
    result = paging.page(
        query.order_by(Employee.last_name, Employee.first_name),
        page=page, per_page=per_page)
    return result.envelope(lambda e: _person(db, e))


@router.post("/employees")
def add_employee(body: EmployeeIn, db: Session = Depends(get_db),
                 user: User = Depends(get_current_user),
                 _may=Depends(_auth.requires("hr.manage"))):
    row = Employee(
        employee_number=helpers.next_number(db, Employee, "EMP",
                                            "employee_number"),
        created_by_id=user.id, **body.model_dump())
    db.add(row)
    db.commit()
    db.refresh(row)
    return {**_person(db, row),
            "says": (f"{row.name} added as {row.employee_number}. They have "
                     f"no salary on record yet, so they will not appear on a "
                     f"payroll until one is set - and the payroll will say so "
                     f"rather than leaving them off quietly.")}


@router.get("/employees/{employee_id}")
def one_employee(employee_id: int, db: Session = Depends(get_db),
                 user: User = Depends(get_current_user),
                 _may=Depends(_auth.requires("hr.manage"))):
    row = db.get(Employee, employee_id)
    if not row:
        raise HTTPException(status_code=404,
                            detail="Nobody on file with that number.")
    # THE SALARY IS WITHHELD UNLESS THEY MAY SEE IT. One screen, two
    # audiences: a manager renewing a certificate gets the record without the
    # figures, and the absence is stated rather than looking like an employee
    # nobody has got round to paying.
    may_see = permissions.check(db, user, "hr.payroll").get("allowed")
    out = _person(db, row, with_pay=may_see)
    if not may_see:
        out["pay"] = None
        out["pay_withheld"] = (
            "Salaries are not shown with this permission. That is not an "
            "employee with no pay recorded - it is a figure you have not "
            "been given sight of.")
    return out


@router.patch("/employees/{employee_id}")
def edit_employee(employee_id: int, body: EmployeeIn,
                  db: Session = Depends(get_db),
                  _may=Depends(_auth.requires("hr.manage"))):
    """Change a record, touching only the fields that were sent.

    GENUINELY PARTIAL, AND IT WAS NOT. This wrote every field of the model
    over the row whether the caller sent it or not, so a request that set a
    bank account blanked the practising certificate, the next of kin and the
    thirty other fields it said nothing about. The end-to-end guard caught it
    by adding an account and then finding the certificate gone from the
    diary.

    `exclude_unset` is the whole fix. The product's own api.ts already says
    what this verb is for - "used where sending a whole object back would let
    a stale screen overwrite a field it was not editing" - and the field most
    likely to be left out of a request is the one nobody was thinking about,
    which is exactly the one that closes a pharmacy when it lapses.

    The staff form still sends the whole record, so nothing about it changes;
    what changes is that a caller sending three fields now means three.
    """
    row = db.get(Employee, employee_id)
    if not row:
        raise HTTPException(status_code=404,
                            detail="Nobody on file with that number.")
    sent = body.model_dump(exclude_unset=True)
    for key, value in sent.items():
        setattr(row, key, value)
    db.commit()
    db.refresh(row)
    return {**_person(db, row),
            "says": (f"{row.name} updated: "
                     f"{len(sent)} field(s) changed, the rest left as they "
                     f"were.")}


@router.post("/employees/{employee_id}/pay")
def set_pay(employee_id: int, body: PayIn, db: Session = Depends(get_db),
            user: User = Depends(get_current_user),
            _may=Depends(_auth.requires("hr.payroll"))):
    """Set what somebody is paid, from a date.

    A NEW ROW, NEVER AN EDIT. A payroll has to be reproducible: asked in
    March why February's payslip said what it said, "the salary field
    currently reads 900" is not an answer. It also makes a back-dated payroll
    right by construction instead of by somebody remembering to put the old
    figure back first.
    """
    row = db.get(Employee, employee_id)
    if not row:
        raise HTTPException(status_code=404,
                            detail="Nobody on file with that number.")
    before = payroll_svc.pay_on(db, employee_id, body.effective_from)
    pay = EmployeePay(employee_id=employee_id, created_by_id=user.id,
                      **body.model_dump())
    db.add(pay)
    db.commit()
    db.refresh(pay)
    moved = (round(pay.gross - before.gross, 2) if before else None)
    return {
        **_pay(pay),
        "says": (
            f"{row.name} on {pay.currency_code} {pay.gross:,.2f} a "
            f"{pay.frequency.rstrip('ly')} from "
            f"{pay.effective_from.isoformat()}."
            + (f" That is {abs(moved):,.2f} "
               f"{'more' if moved > 0 else 'less'} than before."
               if moved else "")
            + " The earlier figure is kept, so payslips already issued still"
              " say what they said."),
    }


# ---------------------------------------------------------------------------
#  Payroll
# ---------------------------------------------------------------------------

def _run(db: Session, row: PayrollRun) -> dict:
    return {
        "id": row.id, "reference": row.reference,
        "period_start": row.period_start.isoformat(),
        "period_end": row.period_end.isoformat(),
        "pay_date": row.pay_date.isoformat() if row.pay_date else "",
        "currency_code": row.currency_code, "frequency": row.frequency,
        "branch_id": row.branch_id,
        "branch": row.branch.name if row.branch else "every branch",
        "status": row.status,
        "tax_table": row.tax_table.name if row.tax_table else "",
        "employees": row.employees or 0,
        "gross": round(row.gross or 0, 2),
        "paye": round(row.paye or 0, 2),
        "aids_levy": round(row.aids_levy or 0, 2),
        "nssa_employee": round(row.nssa_employee or 0, 2),
        "nssa_employer": round(row.nssa_employer or 0, 2),
        "pension_employee": round(row.pension_employee or 0, 2),
        "pension_employer": round(row.pension_employer or 0, 2),
        "other_deductions": round(row.other_deductions or 0, 2),
        "net": round(row.net or 0, 2),
        # WHAT THE MONTH ACTUALLY COSTS, which is not the gross. A payroll
        # reporting only the gross understates the wage bill by a tenth or
        # more, every month, and it is the figure a proprietor plans around.
        "cost_to_employer": row.cost_to_employer,
        "to_zimra": round((row.paye or 0) + (row.aids_levy or 0), 2),
        "to_nssa": round((row.nssa_employee or 0)
                         + (row.nssa_employer or 0), 2),
        "notes": row.notes or "",
        "created_at": row.created_at.isoformat() if row.created_at else "",
        "created_by": row.created_by.full_name if row.created_by else "",
        "approved_at": row.approved_at.isoformat() if row.approved_at else "",
        "approved_by": row.approved_by.full_name if row.approved_by else "",
        "paid_at": row.paid_at.isoformat() if row.paid_at else "",
    }


@router.get("/payroll")
def list_runs(status: str = "", page: int = 1, per_page: int = 25,
              db: Session = Depends(get_db),
              _may=Depends(_auth.requires("hr.payroll"))):
    query = db.query(PayrollRun)
    if status:
        query = query.filter(PayrollRun.status == status)
    result = paging.page(query.order_by(PayrollRun.period_end.desc()),
                         page=page, per_page=per_page)
    return result.envelope(lambda r: _run(db, r))


@router.post("/payroll")
def open_run(body: RunIn, db: Session = Depends(get_db),
             user: User = Depends(get_current_user),
             _may=Depends(_auth.requires("hr.payroll"))):
    """Open a draft run. Nothing is computed and nothing is paid."""
    if body.period_end < body.period_start:
        raise HTTPException(
            status_code=400,
            detail="The period ends before it starts.")
    clash = (db.query(PayrollRun)
             .filter(PayrollRun.period_end == body.period_end)
             .filter(PayrollRun.currency_code == body.currency_code)
             .filter(PayrollRun.branch_id == body.branch_id)
             .filter(PayrollRun.status != "cancelled").first())
    if clash:
        # Two runs over one period in one currency would pay everybody twice
        # and report two different figures to ZIMRA for the same month.
        raise HTTPException(
            status_code=409,
            detail=(f"{clash.reference} already covers that period in "
                    f"{body.currency_code} and is {clash.status}. Two runs "
                    f"over one period would pay everybody twice and file two "
                    f"different figures for the same month."))
    row = PayrollRun(
        reference=helpers.next_number(db, PayrollRun, "PAY", "reference"),
        created_by_id=user.id, **body.model_dump())
    db.add(row)
    db.commit()
    db.refresh(row)
    return {**_run(db, row),
            "says": (f"{row.reference} open as a draft for "
                     f"{row.period_start.isoformat()} to "
                     f"{row.period_end.isoformat()} in {row.currency_code}. "
                     f"Nothing is computed until it is built, and nothing "
                     f"leaves the building until it is approved.")}


@router.post("/payroll/{run_id}/build")
def build_run(run_id: int, db: Session = Depends(get_db),
              user: User = Depends(get_current_user),
              _may=Depends(_auth.requires("hr.payroll"))):
    """Compute every payslip, replacing whatever was there.

    REBUILDING IS THE NORMAL CASE - somebody's overtime was missed, an
    advance was recovered twice. So it is idempotent and refuses once the run
    has been approved, because a payslip somebody has been handed has to stay
    what it said.
    """
    row = db.get(PayrollRun, run_id)
    if not row:
        raise HTTPException(status_code=404, detail="No such payroll run.")
    try:
        return payroll_svc.build(db, row, actor_id=user.id)
    except payroll_svc.PayrollError as refusal:
        # The service refuses in sentences and they are the product - a
        # missing tax table has to say which currency and period is missing,
        # not "could not compute".
        raise HTTPException(status_code=409, detail=str(refusal))


@router.get("/payroll/{run_id}")
def one_run(run_id: int, db: Session = Depends(get_db),
            _may=Depends(_auth.requires("hr.payroll"))):
    row = db.get(PayrollRun, run_id)
    if not row:
        raise HTTPException(status_code=404, detail="No such payroll run.")
    slips = sorted(row.payslips, key=lambda s: s.employee_name or "")
    entries = (db.query(PayrollEntry)
               .filter(PayrollEntry.run_id == run_id).all())
    return {
        **_run(db, row),
        "payslips": [_slip(s) for s in slips],
        "entries": [{
            "id": e.id, "employee_id": e.employee_id,
            "kind": e.kind, "code": e.code, "label": e.label,
            "amount": round(e.amount or 0, 2), "taxable": bool(e.taxable),
            "note": e.note or "",
        } for e in entries],
        "nothing": "" if slips else (
            "This run has not been built yet, so there are no payslips on "
            "it. Building reads each person's salary as it stood at the end "
            "of the period and works out the tax from the table in force "
            "then."),
    }


def _slip(row: Payslip) -> dict:
    return {
        "id": row.id, "employee_id": row.employee_id,
        "name": row.employee_name,
        "employee_number": row.employee_number_at_the_time,
        "job_title": row.job_title or "",
        "currency_code": row.currency_code,
        "basic": round(row.basic or 0, 2),
        "housing_allowance": round(row.housing_allowance or 0, 2),
        "transport_allowance": round(row.transport_allowance or 0, 2),
        "other_allowance": round(row.other_allowance or 0, 2),
        "overtime": round(row.overtime or 0, 2),
        "bonus": round(row.bonus or 0, 2),
        "commission": round(row.commission or 0, 2),
        "extra_earnings": round(row.extra_earnings or 0, 2),
        "gross": round(row.gross or 0, 2),
        "taxable": round(row.taxable or 0, 2),
        "paye": round(row.paye or 0, 2),
        "aids_levy": round(row.aids_levy or 0, 2),
        "nssa_employee": round(row.nssa_employee or 0, 2),
        "pension_employee": round(row.pension_employee or 0, 2),
        "union_dues": round(row.union_dues or 0, 2),
        "medical_aid_employee": round(row.medical_aid_employee or 0, 2),
        "other_deductions": round(row.other_deductions or 0, 2),
        "net": round(row.net or 0, 2),
        "nssa_employer": round(row.nssa_employer or 0, 2),
        "pension_employer": round(row.pension_employer or 0, 2),
        "days_in_period": row.days_in_period or 0,
        "days_worked": row.days_worked or 0,
        "days_unpaid_leave": row.days_unpaid_leave or 0,
        "bank_name": row.bank_name or "",
        "account_number": row.account_number or "",
        # THE WORKINGS. A payroll clerk's job is mostly answering "why is
        # mine less than last month", and a system that cannot answer it
        # sends them to a spreadsheet beside it.
        "workings": row.note or "",
    }


@router.post("/payroll/{run_id}/entries")
def add_entry(run_id: int, body: EntryIn, db: Session = Depends(get_db),
              user: User = Depends(get_current_user),
              _may=Depends(_auth.requires("hr.payroll"))):
    """Add an earning or a deduction to one person on this run."""
    row = db.get(PayrollRun, run_id)
    if not row:
        raise HTTPException(status_code=404, detail="No such payroll run.")
    if row.status != "draft":
        raise HTTPException(
            status_code=409,
            detail=(f"{row.reference} is {row.status}. A payslip somebody "
                    f"has been given cannot gain a line afterwards - reverse "
                    f"it or put the correction on the next run."))
    entry = PayrollEntry(run_id=run_id, created_by_id=user.id,
                         **body.model_dump())
    db.add(entry)
    db.commit()
    return {"id": entry.id,
            "says": (f"{entry.label or entry.code or 'That line'} added. "
                     f"Build the run again to take it into account - nothing "
                     f"recalculates on its own, so the figures you approve "
                     f"are the figures you looked at.")}


@router.delete("/payroll/{run_id}/entries/{entry_id}")
def drop_entry(run_id: int, entry_id: int, db: Session = Depends(get_db),
               _may=Depends(_auth.requires("hr.payroll"))):
    row = db.get(PayrollRun, run_id)
    if not row or row.status != "draft":
        raise HTTPException(
            status_code=409,
            detail="Lines can only be removed while the run is a draft.")
    entry = db.get(PayrollEntry, entry_id)
    if entry and entry.run_id == run_id:
        db.delete(entry)
        db.commit()
    return {"says": "Removed. Build the run again to take it off the figures."}


@router.post("/payroll/{run_id}/approve")
def approve_run(run_id: int, db: Session = Depends(get_db),
                acting: User = Depends(_auth.acting_user),
                x_step_up: str = Header(default=""),
                _may=Depends(_auth.requires("hr.payroll"))):
    """Fix the figures and let them leave the building.

    STEP-UP, LIKE CLOSING A STOCK TAKE. This is the largest single payment
    the pharmacy makes each month and approving it is the moment it becomes
    real, which is exactly the shape of an action that should not rest on a
    session somebody left open.
    """
    row = db.get(PayrollRun, run_id)
    if not row:
        raise HTTPException(status_code=404, detail="No such payroll run.")
    if row.status != "draft":
        raise HTTPException(status_code=409,
                            detail=f"{row.reference} is already {row.status}.")
    if not row.payslips:
        raise HTTPException(
            status_code=400,
            detail=(f"{row.reference} has no payslips on it, so there is "
                    f"nothing to approve. Build it first."))
    short = [s for s in row.payslips if (s.net or 0) < 0]
    if short:
        # A negative net means the deductions loaded against somebody exceed
        # what they earn. Real, and not something to approve past: an
        # employee cannot be paid a negative amount, and the bank file would
        # simply drop them.
        raise HTTPException(
            status_code=409,
            detail=(f"{len(short)} payslip(s) on this run come to less than "
                    f"nothing - the deductions against those people are more "
                    f"than they earn, starting with "
                    f"{short[0].employee_name}. Reduce a recovery on this "
                    f"run: nobody can be paid a negative amount, and a bank "
                    f"file would silently leave them out."))
    stepup.demand(db, action_key="payroll.approve", token=x_step_up,
                  actor=acting)
    row.status = "approved"
    row.approved_at = datetime.utcnow()
    row.approved_by_id = acting.id
    db.commit()
    db.refresh(row)
    return {**_run(db, row),
            "says": (f"{row.reference} approved: {row.currency_code} "
                     f"{row.net:,.2f} to pay {row.employees} "
                     f"{'person' if row.employees == 1 else 'people'}, and "
                     f"{row.currency_code} "
                     f"{(row.paye or 0) + (row.aids_levy or 0):,.2f} to "
                     f"remit to ZIMRA. The figures are now fixed.")}


@router.get("/payroll/{run_id}/bank-file")
def bank_file(run_id: int, db: Session = Depends(get_db),
              _may=Depends(_auth.requires("hr.payroll"))):
    """The transfer list, as a file to hand the bank.

    THE ONE THING THIS MUST NOT DO IS QUIETLY LEAVE SOMEBODY OUT.

    A payslip with no account number on it cannot go into a transfer, and the
    obvious implementation skips it - which produces a file the bank accepts,
    a total that looks plausible, and one person who is not paid and finds out
    on pay day. So anybody without an account is written into the file as a
    commented line, counted in the trailer, and named in the download's own
    file name. A file that is short says so, in three places.

    NOT A BANK'S OWN FORMAT, and the first line of the file says so. Every
    bank here takes a different layout and several take a fixed-width file
    generated from their own portal; inventing one and labelling it with a
    bank's name would be a file rejected at the counter with no way to tell
    why. This is the six fields all of them need, as a CSV a clerk pastes into
    whichever template their bank gave them - which is what they do today out
    of a spreadsheet, except that these figures are the ones on the payslips.

    APPROVED RUNS ONLY. A draft's figures change every time it is worked out
    again, so a transfer file taken from one is a payment instruction for an
    amount nobody has agreed to.
    """
    import csv
    import io

    from fastapi import Response

    run = db.get(PayrollRun, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="No such payroll run.")
    if run.status not in ("approved", "paid"):
        raise HTTPException(
            status_code=409,
            detail=(f"{run.reference} is {run.status}. A transfer file from a "
                    f"draft is a payment instruction for figures that change "
                    f"every time it is worked out again - approve it first."))

    slips = sorted(run.payslips, key=lambda s: s.employee_name or "")

    # THE ACCOUNT ON RECORD NOW, NOT THE ONE COPIED ONTO THE PAYSLIP.
    #
    # The payslip stores the bank as at the day the run was built, which is
    # right for a payslip: an employee who changes bank in April must not
    # silently change what March's payslip says. A transfer file is the
    # opposite kind of document - an instruction to move money today - and
    # paying a closed account because that is what a payslip printed in March
    # says is a payment that bounces and a person not paid.
    #
    # It also means somebody whose account was missing when the run was built
    # can be paid by simply putting it on their record, without reopening an
    # approved payroll to do it.
    people = {
        row.id: row for row in db.query(Employee).filter(
            Employee.id.in_([s.employee_id for s in slips] or [0])).all()
    } if slips else {}

    def account_for(slip) -> tuple[str, str]:
        """The account to pay into, and the bank, preferring the record."""
        person = people.get(slip.employee_id)
        if person and (person.account_number or "").strip():
            return ((person.account_number or "").strip(),
                    person.bank_name or "")
        return ((slip.account_number or "").strip(), slip.bank_name or "")

    payable = [s for s in slips
               if account_for(s)[0] and (s.net or 0) > 0.005]
    no_account = [s for s in slips
                  if not account_for(s)[0] and (s.net or 0) > 0.005]
    nothing_owed = [s for s in slips if (s.net or 0) <= 0.005]

    month = run.period_end.strftime("%B %Y")
    buffer = io.StringIO()
    buffer.write("# " + run.reference + " - transfer list for " + month
                 + "\r\n")
    buffer.write("# " + run.currency_code + ". These are the six fields every "
                 "bank here needs. It is NOT any one bank's own format - "
                 "paste it into the template your bank gave you.\r\n")
    buffer.write("# The figures are the approved payslips and are not "
                 "recomputed here. The bank details are each person's CURRENT "
                 "record, not the copy on the payslip, because this is an "
                 "instruction to pay today.\r\n")

    writer = csv.DictWriter(
        buffer,
        fieldnames=["account_name", "account_number", "bank", "amount",
                    "currency", "reference"],
        extrasaction="ignore", lineterminator="\r\n")
    writer.writeheader()
    total = 0.0
    for slip in payable:
        total = round(total + (slip.net or 0), 2)
        number, bank = account_for(slip)
        person = people.get(slip.employee_id)
        writer.writerow({
            # THE NAME ON THE ACCOUNT, where it differs from the person's own.
            # A bank rejects a transfer whose name does not match the account,
            # and a spouse's or a parent's account is ordinary here.
            "account_name": ((person.account_name or "").strip()
                             if person and (person.account_name or "").strip()
                             else (slip.employee_name or "")),
            "account_number": number,
            "bank": bank,
            "amount": f"{slip.net:.2f}",
            "currency": slip.currency_code or run.currency_code,
            # WHAT THE EMPLOYEE SEES ON THEIR OWN STATEMENT: their number and
            # the month, not the run reference, which means nothing to them.
            "reference": (f"{slip.employee_number_at_the_time or ''} "
                          f"{run.period_end.strftime('%b %Y')} salary").strip(),
        })

    buffer.write("# TOTAL," + f"{total:.2f}" + "," + run.currency_code + ","
                 + str(len(payable)) + " payment(s)\r\n")
    if no_account:
        buffer.write("# NOT IN THIS FILE - " + str(len(no_account))
                     + " person(s) have no bank account on their record and "
                       "are NOT paid by this transfer:\r\n")
        for slip in no_account:
            buffer.write("#   " + (slip.employee_name or "") + ","
                         + f"{slip.net:.2f}" + "," + run.currency_code
                         + ",no account number on file\r\n")
    if nothing_owed:
        buffer.write("# " + str(len(nothing_owed)) + " payslip(s) come to "
                     "nothing or less and are not in this file.\r\n")

    short = "-" + str(len(no_account)) + "-UNPAID" if no_account else ""
    filename = ("transfer-" + run.reference + "-"
                + run.period_end.strftime("%Y-%m") + short + ".csv")
    return Response(
        content=buffer.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="' + filename
                                        + '"',
                 # Read by the screen, so it can say that the file is short
                 # and by how much BEFORE anybody opens it.
                 "X-Payments": str(len(payable)),
                 "X-Unpaid": str(len(no_account)),
                 "X-Total": f"{total:.2f}"},
    )


@router.post("/payroll/{run_id}/paid")
def mark_paid(run_id: int, db: Session = Depends(get_db),
              _may=Depends(_auth.requires("hr.payroll"))):
    row = db.get(PayrollRun, run_id)
    if not row:
        raise HTTPException(status_code=404, detail="No such payroll run.")
    if row.status != "approved":
        raise HTTPException(
            status_code=409,
            detail=(f"{row.reference} is {row.status}. Only an approved run "
                    f"can be marked paid."))
    row.status = "paid"
    row.paid_at = datetime.utcnow()
    db.commit()
    return {**_run(db, row),
            "says": (f"{row.reference} marked paid. What was withheld still "
                     f"has to be remitted - the employment diary will say "
                     f"when it is due.")}


# ---------------------------------------------------------------------------
#  Tax tables
# ---------------------------------------------------------------------------

@router.get("/tax-tables")
def list_tables(db: Session = Depends(get_db),
                _may=Depends(_auth.requires("hr.payroll"))):
    """Every PAYE table on file, with its bands.

    Shown in full and editable, because ZIMRA publish these annually and
    differently for each currency. A table nobody can check against the
    authority's own circular is a table nobody trusts, and then payroll gets
    done in a spreadsheet beside the system.
    """
    rows = (db.query(TaxTable)
            .order_by(TaxTable.currency_code, TaxTable.effective_from.desc())
            .all())
    today = date.today()
    return {
        "tables": [{
            "id": t.id, "name": t.name,
            "currency_code": t.currency_code, "frequency": t.frequency,
            "effective_from": t.effective_from.isoformat(),
            "effective_to": t.effective_to.isoformat()
                            if t.effective_to else "",
            "aids_levy_pct": t.aids_levy_pct,
            "current": (t.effective_from <= today
                        and (t.effective_to is None
                             or t.effective_to >= today)),
            "note": t.note or "",
            "bands": [{
                "id": b.id, "from_amount": b.from_amount,
                "to_amount": b.to_amount, "rate_pct": b.rate_pct,
                "deduct": b.deduct,
                "says": (
                    f"{b.from_amount:,.2f} and above: "
                    f"{b.rate_pct:g}% less {b.deduct:,.2f}"
                    if b.to_amount is None else
                    f"{b.from_amount:,.2f} to {b.to_amount:,.2f}: "
                    f"{b.rate_pct:g}%"
                    + (f" less {b.deduct:,.2f}" if b.deduct else "")),
            } for b in sorted(t.bands, key=lambda b: b.from_amount or 0)],
        } for t in rows],
        "nothing": "" if rows else (
            "No PAYE table has been entered yet, so no payroll can work out "
            "tax. ZIMRA publish these every year and separately for each "
            "currency, and there is nothing sensible to assume - enter the "
            "bands from the authority's own circular."),
    }


@router.post("/tax-tables")
def add_table(body: TableIn, db: Session = Depends(get_db),
              _may=Depends(_auth.requires("hr.payroll"))):
    table = TaxTable(**body.model_dump(exclude={"bands"}))
    db.add(table)
    db.flush()
    for band in body.bands:
        db.add(TaxBand(table_id=table.id, **band.model_dump()))
    db.commit()
    db.refresh(table)
    return {"id": table.id,
            "says": (f"'{table.name}' saved with {len(body.bands)} band(s), "
                     f"in force for {table.currency_code} from "
                     f"{table.effective_from.isoformat()}. Check it against "
                     f"the circular line by line before a payroll is built "
                     f"on it.")}


# ---------------------------------------------------------------------------
#  Leave
# ---------------------------------------------------------------------------

@router.get("/leave-types")
def list_leave_types(db: Session = Depends(get_db),
                     _may=Depends(_auth.requires("hr.manage"))):
    rows = db.query(LeaveType).filter(LeaveType.active).order_by(
        LeaveType.name).all()
    return {
        "types": [{
            "id": t.id, "name": t.name, "code": t.code or "",
            "days_per_year": t.days_per_year or 0,
            "days_per_month": t.days_per_month,
            "paid": bool(t.paid), "half_pay_days": t.half_pay_days or 0,
            "accrues_monthly": bool(t.accrues_monthly),
            "carry_over_days": t.carry_over_days or 0,
            "needs_evidence": bool(t.needs_evidence),
            "note": t.note or "",
        } for t in rows],
        "nothing": "" if rows else (
            "No kinds of leave have been set up yet. Zimbabwe's statutory "
            "minima are a starting point rather than the answer - one "
            "month's annual leave, ninety days' sick on full pay and ninety "
            "on half, and ninety-eight days' maternity - because a "
            "pharmacy's own contracts sit on top of them."),
    }


@router.post("/leave-types")
def add_leave_type(body: LeaveTypeIn, db: Session = Depends(get_db),
                   _may=Depends(_auth.requires("hr.manage"))):
    row = LeaveType(**body.model_dump())
    db.add(row)
    db.commit()
    return {"id": row.id, "says": f"{row.name} added."}


@router.get("/leave")
def list_leave(status: str = "", employee_id: int | None = None,
               page: int = 1, per_page: int = 50,
               db: Session = Depends(get_db),
               _may=Depends(_auth.requires("hr.manage"))):
    query = db.query(LeaveRequest)
    if status:
        query = query.filter(LeaveRequest.status == status)
    if employee_id:
        query = query.filter(LeaveRequest.employee_id == employee_id)
    result = paging.page(query.order_by(LeaveRequest.from_date.desc()),
                         page=page, per_page=per_page)

    def out(row: LeaveRequest) -> dict:
        person = db.get(Employee, row.employee_id)
        kind = db.get(LeaveType, row.leave_type_id) if row.leave_type_id \
            else None
        return {
            "id": row.id, "employee_id": row.employee_id,
            "name": person.name if person else "nobody on file",
            "leave_type": kind.name if kind else "not said which kind",
            "paid": bool(kind.paid) if kind else None,
            "from_date": row.from_date.isoformat(),
            "to_date": row.to_date.isoformat(),
            "days": row.days or 0,
            "reason": row.reason or "",
            "status": row.status,
            "decided_by": row.decided_by.full_name if row.decided_by else "",
            "decided_at": row.decided_at.isoformat() if row.decided_at else "",
            "decision_note": row.decision_note or "",
        }
    return result.envelope(out)


def _works_saturdays(db: Session) -> bool:
    """Whether a Saturday costs somebody a day of leave here.

    A dispensary in a shopping centre opens on Saturday and a clinic
    dispensary does not, and the difference is a day off a person's
    entitlement every time they take a week. It is a setting rather than an
    assumption for exactly that reason, and it defaults to false because
    that is the commoner case and the safer error: counting one day too few
    is a day the employee keeps.
    """
    return config.flag(db, "hr.works_saturdays", False)


# ---------------------------------------------------------------------------
#  The holiday calendar
# ---------------------------------------------------------------------------

@router.get("/holidays")
def list_holidays(year: int | None = None, db: Session = Depends(get_db),
                  _may=Depends(_auth.requires("hr.manage"))):
    """The pharmacy's own calendar for a year.

    Not paged. A year has a dozen or so holidays and the whole point of the
    screen is to see the year at once - a pager over thirteen rows is a
    control that only ever hides something.
    """
    when = year or date.today().year
    rows = holiday_svc.between(db, date(when, 1, 1), date(when, 12, 31))
    return {
        "year": when,
        "works_saturdays": _works_saturdays(db),
        "items": [{
            "id": h.id,
            "name": h.name,
            "on_date": h.on_date.isoformat(),
            "weekday": h.on_date.strftime("%A"),
            "kind": h.kind,
            "closed": bool(h.closed),
            "note": h.note or "",
            # ALREADY GONE, said rather than left to be worked out from a
            # date. A calendar is read to plan, and half of it is usually
            # behind you.
            "past": h.on_date < date.today(),
        } for h in rows],
        "says": (f"{len(rows)} day(s) on the {when} calendar."
                 if rows else
                 (f"Nothing on the {when} calendar yet. Until there is, a "
                  f"week of leave over Christmas costs somebody five days "
                  f"instead of three.")),
    }


@router.get("/holidays/proposed")
def proposed_holidays(year: int | None = None, db: Session = Depends(get_db),
                      _may=Depends(_auth.requires("hr.manage"))):
    """What Zimbabwe's calendar looks like for a year, and what is missing.

    THE DOUBT COMES BACK WITH IT. Easter is arithmetic and so are the fixed
    dates; Heroes' Day and a Sunday holiday taken on the Monday are
    conventions that a government notice overrides, and in Zimbabwe it does.
    Those arrive marked, so the screen can ask somebody to check them against
    this year's notice instead of presenting the whole list as settled.
    """
    when = year or date.today().year
    have = {(h.on_date, h.name.lower())
            for h in holiday_svc.between(db, date(when, 1, 1),
                                         date(when, 12, 31))}
    on_file = {h.on_date for h in holiday_svc.between(
        db, date(when, 1, 1), date(when, 12, 31))}
    out = []
    for prop in holiday_svc.zimbabwe(when):
        out.append({
            "name": prop.name,
            "on_date": prop.on_date.isoformat(),
            "weekday": prop.on_date.strftime("%A"),
            "certain": prop.certain,
            "note": prop.note,
            "already": (prop.on_date, prop.name.lower()) in have
                       or prop.on_date in on_file,
        })
    missing = [o for o in out if not o["already"]]
    unsure = [o for o in missing if not o["certain"]]
    return {
        "year": when,
        "items": out,
        "missing": len(missing),
        "says": (f"All {len(out)} are already on your calendar."
                 if not missing else
                 (f"{len(missing)} of {len(out)} are not on your calendar "
                  f"yet"
                  + (f", and {len(unsure)} of those move from year to year - "
                     f"check them against this year's government notice "
                     f"before you rely on them." if unsure else "."))),
    }


@router.post("/holidays/seed")
def seed_holidays(year: int | None = None, db: Session = Depends(get_db),
                  user: User = Depends(get_current_user),
                  _may=Depends(_auth.requires("hr.manage"))):
    """Write the missing Zimbabwean holidays onto this pharmacy's calendar.

    ADDS, NEVER REPLACES. Whatever is already on the calendar is left exactly
    as it is - including a date somebody has corrected, which is the one
    thing a re-seed must not undo. A pharmacy that has moved Heroes' Day to
    the date on the notice will press this again next year, and it must not
    cost them that correction.
    """
    when = year or date.today().year
    on_file = holiday_svc.between(db, date(when, 1, 1), date(when, 12, 31))
    have = {h.on_date for h in on_file}
    # BY NAME AS WELL AS BY DATE, and the guard is why.
    #
    # Keying on the date alone looks right and is not. Correct Heroes' Day
    # from the second Monday of August to the date on the government notice
    # and the original date is free again - so the next press of this button
    # adds a SECOND Heroes' Day, on the date that was wrong, and the pharmacy
    # closes on whichever one somebody reads first.
    named = {h.name.strip().lower() for h in on_file}
    added = []
    for prop in holiday_svc.zimbabwe(when):
        if prop.on_date in have or prop.name.strip().lower() in named:
            continue
        db.add(Holiday(name=prop.name, on_date=prop.on_date, kind="public",
                       closed=True, created_by_id=user.id,
                       note=prop.note or ""))
        added.append(prop)
        have.add(prop.on_date)
        named.add(prop.name.strip().lower())
    db.commit()
    unsure = [a for a in added if not a.certain]
    return {
        "added": len(added),
        "says": (f"Nothing to add - the {when} calendar already has them."
                 if not added else
                 (f"{len(added)} day(s) added to {when}."
                  + (f" {len(unsure)} of them move from year to year "
                     f"({', '.join(a.name for a in unsure)}) - check those "
                     f"against this year's notice and correct the date here."
                     if unsure else ""))),
    }


@router.post("/holidays")
def add_holiday(body: HolidayIn, db: Session = Depends(get_db),
                user: User = Depends(get_current_user),
                _may=Depends(_auth.requires("hr.manage"))):
    clash = (db.query(Holiday)
             .filter(Holiday.on_date == body.on_date).first())
    if clash:
        raise HTTPException(
            status_code=409,
            detail=(f"{body.on_date:%d %b %Y} is already on the calendar as "
                    f"{clash.name}."))
    row = Holiday(created_by_id=user.id, **body.model_dump())
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"id": row.id,
            "says": f"{row.name} added on {row.on_date:%d %b %Y}."}


@router.patch("/holidays/{holiday_id}")
def edit_holiday(holiday_id: int, body: HolidayIn,
                 db: Session = Depends(get_db),
                 _may=Depends(_auth.requires("hr.manage"))):
    row = db.get(Holiday, holiday_id)
    if not row:
        raise HTTPException(status_code=404,
                            detail="That day is not on the calendar.")
    for key, value in body.model_dump(exclude_unset=True).items():
        setattr(row, key, value)
    db.commit()
    return {"id": row.id,
            "says": f"{row.name} is now {row.on_date:%d %b %Y}."}


@router.delete("/holidays/{holiday_id}")
def remove_holiday(holiday_id: int, db: Session = Depends(get_db),
                   _may=Depends(_auth.requires("hr.manage"))):
    row = db.get(Holiday, holiday_id)
    if not row:
        raise HTTPException(status_code=404,
                            detail="That day is not on the calendar.")
    name, when = row.name, row.on_date
    db.delete(row)
    db.commit()
    # SAID, because taking a day off the calendar makes leave taken over it
    # cost more, and nothing else on the screen would show that.
    return {"says": (f"{name} removed from {when:%d %b %Y}. Leave taken "
                     f"across that date now counts it as a working day.")}


@router.get("/leave/working-days")
def leave_working_days(from_date: date, to_date: date,
                       db: Session = Depends(get_db),
                       _may=Depends(_auth.requires("hr.manage"))):
    """How many working days a span costs, and the sentence that shows it.

    Called by the leave form as the dates are chosen, so the number is on
    screen before anybody commits to it rather than appearing afterwards as
    a figure to argue with.
    """
    try:
        return holiday_svc.explain(db, from_date, to_date,
                                   saturdays=_works_saturdays(db))
    except holiday_svc.HolidayError as wrong:
        raise HTTPException(status_code=400, detail=str(wrong))


@router.post("/leave")
def ask_for_leave(body: LeaveIn, db: Session = Depends(get_db),
                  user: User = Depends(get_current_user),
                  _may=Depends(_auth.requires("hr.manage"))):
    if body.to_date < body.from_date:
        raise HTTPException(status_code=400,
                            detail="The leave ends before it starts.")
    row = LeaveRequest(created_by_id=user.id, **body.model_dump())
    worked = holiday_svc.explain(db, body.from_date, body.to_date,
                                 saturdays=_works_saturdays(db))
    if not row.days:
        # THE CALENDAR, NOT THE SPAN. This counted every day between the two
        # dates, weekends included, and said in a comment that it could not
        # do better because a public holiday here is sometimes declared at a
        # week's notice. That was true until there was a calendar to declare
        # it on. A week off over Christmas cost five days of somebody's
        # entitlement where it should have cost three.
        #
        # Still overridable: a figure the approver types wins, because a
        # half day and a shift swap are real and are not on any calendar.
        row.days = worked["days"]
    db.add(row)
    db.commit()
    person = db.get(Employee, row.employee_id)
    return {"id": row.id,
            "days": row.days,
            "working": worked,
            "says": (f"{row.days:g} day(s) requested for "
                     f"{person.name if person else 'that employee'} from "
                     f"{row.from_date.isoformat()}. It is waiting on a "
                     f"decision, and an unanswered request is a refusal "
                     f"nobody took responsibility for - the diary will keep "
                     f"saying so.")}


@router.post("/leave/{request_id}/decide")
def decide_leave(request_id: int, body: DecisionIn,
                 db: Session = Depends(get_db),
                 user: User = Depends(get_current_user),
                 _may=Depends(_auth.requires("hr.manage"))):
    """Approve or decline, with who decided it written down.

    Leave is the commonest source of a labour dispute in a small business,
    and "she said I could" against "I never agreed to that" is unanswerable
    unless the system wrote it down at the time.
    """
    row = db.get(LeaveRequest, request_id)
    if not row:
        raise HTTPException(status_code=404, detail="No such leave request.")
    wanted = (body.decision or "").lower()
    if wanted not in ("approved", "declined", "cancelled", "taken"):
        raise HTTPException(
            status_code=400,
            detail="A decision is approved, declined, cancelled or taken.")
    row.status = wanted
    row.decided_at = datetime.utcnow()
    row.decided_by_id = user.id
    row.decision_note = body.note.strip()[:300]
    db.commit()
    person = db.get(Employee, row.employee_id)
    return {"id": row.id, "status": row.status,
            "says": (f"{person.name if person else 'That request'}: leave "
                     f"{wanted} by {user.full_name or user.username}, "
                     f"recorded against this request.")}


@router.get("/employees/{employee_id}/leave-balance")
def leave_balance(employee_id: int, db: Session = Depends(get_db),
                  _may=Depends(_auth.requires("hr.manage"))):
    """What is left, per kind of leave.

    ACCRUED FROM THE ENGAGEMENT DATE, not granted in full on the first of
    January: somebody who started in October has not earned a month off by
    Christmas, and a system that says they have will be quoted back at the
    pharmacy.
    """
    person = db.get(Employee, employee_id)
    if not person:
        raise HTTPException(status_code=404,
                            detail="Nobody on file with that number.")
    today = date.today()
    start = person.engaged_on
    months = (((today.year - start.year) * 12 + today.month - start.month)
              if start else 0)
    out = []
    for kind in db.query(LeaveType).filter(LeaveType.active).all():
        taken = (db.query(func.coalesce(func.sum(LeaveRequest.days), 0.0))
                 .filter(LeaveRequest.employee_id == employee_id)
                 .filter(LeaveRequest.leave_type_id == kind.id)
                 .filter(LeaveRequest.status.in_(("approved", "taken")))
                 .scalar() or 0.0)
        if kind.accrues_monthly:
            earned = round(kind.days_per_month * max(0, months), 2)
            how = (f"{kind.days_per_month:g} day(s) a month since "
                   f"{start.isoformat()}" if start
                   else "no engagement date on record, so nothing has been "
                        "accrued")
        else:
            earned = round(kind.days_per_year or 0, 2)
            how = f"{earned:g} day(s) a year, granted in full"
        out.append({
            "leave_type_id": kind.id, "leave_type": kind.name,
            "paid": bool(kind.paid),
            "earned": earned, "taken": round(float(taken), 2),
            "left": round(earned - float(taken), 2),
            "how": how,
        })
    return {"employee_id": employee_id, "name": person.name,
            "months_of_service": months, "balances": out}


# ---------------------------------------------------------------------------
#  The diary
# ---------------------------------------------------------------------------

@router.get("/diary")
def diary(db: Session = Depends(get_db),
          _may=Depends(_auth.requires("hr.manage"))):
    """The dates in employing people that have consequences if they pass."""
    return hr_diary.everything(db)


@router.post("/diary/notify")
def notify(db: Session = Depends(get_db),
           _may=Depends(_auth.requires("hr.manage"))):
    """Push the diary to whoever can act on it.

    Addressed by capability rather than to a person: a pharmacy's payroll is
    done by whoever is in on Friday, and naming one user means the notice
    stops when that person is on leave - which is exactly when it matters.
    """
    sent = hr_diary.tell_everyone(db)
    return {"sent": sent,
            "says": (f"{sent} notice(s) sent to whoever holds the "
                     f"permission to act on them."
                     if sent else
                     "Nothing in the diary needs anybody's attention, so no "
                     "notice was sent.")}


@router.get("/overview")
def overview(db: Session = Depends(get_db),
             user: User = Depends(get_current_user),
             _may=Depends(_auth.requires("hr.manage"))):
    """The headline figures, and the wage bill if they may see it."""
    active = (db.query(func.count(Employee.id))
              .filter(Employee.status.in_(("active", "on_leave"))).scalar() or 0)
    by_type = dict(db.query(Employee.employment_type, func.count(Employee.id))
                   .filter(Employee.status.in_(("active", "on_leave")))
                   .group_by(Employee.employment_type).all())
    waiting = (db.query(func.count(LeaveRequest.id))
               .filter(LeaveRequest.status == "requested").scalar() or 0)
    diary_now = hr_diary.everything(db)

    out = {
        "employees": int(active),
        "by_employment_type": {k or "not said": int(v)
                               for k, v in by_type.items()},
        "leave_waiting": int(waiting),
        "diary_urgent": diary_now["urgent"],
        "diary_total": diary_now["total"],
        "certificates_lapsed": sum(1 for c in diary_now["certificates"]
                                   if c["lapsed"]),
    }

    if permissions.check(db, user, "hr.payroll").get("allowed"):
        last = (db.query(PayrollRun)
                .filter(PayrollRun.status.in_(("approved", "paid")))
                .order_by(PayrollRun.period_end.desc()).first())
        out["last_payroll"] = _run(db, last) if last else None
        out["payroll_says"] = (
            f"{last.reference} for {last.period_end.strftime('%B %Y')}: "
            f"{last.currency_code} {last.net:,.2f} paid out and "
            f"{last.cost_to_employer:,.2f} in all to the pharmacy."
            if last else
            "No payroll has been approved yet, so there is no wage bill to "
            "report. That is not a wage bill of nought.")
    else:
        out["payroll_withheld"] = (
            "The wage bill is not shown with this permission.")
    return out
