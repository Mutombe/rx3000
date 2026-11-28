"""Working out what each person is paid, and what is withheld from it.

THE ORDER OF OPERATIONS IS THE WHOLE THING.

Payroll looks like arithmetic and is not. Almost every payroll error in a
small business comes from doing these five steps in the wrong order, and each
wrong order produces a plausible-looking payslip:

    1.  GROSS            basic + allowances + anything added this run.
    2.  PENSION          the employee's own contribution, off the basic.
    3.  TAXABLE          gross, LESS the pension contribution. Pension is
                         deductible; social security is not. Getting this
                         backwards overstates everybody's tax.
    4.  PAYE             from the table for THIS currency and THIS pay
                         frequency, then the AIDS levy ON THE PAYE - not on
                         income. A levy charged on income instead is out by
                         a factor of thirty.
    5.  NET              gross less PAYE, levy, social security, pension and
                         every other deduction.

And the sixth figure, which no payslip shows and every proprietor needs: what
the month COSTS, which is the gross plus the employer's own social security
and pension. A payroll reporting only the gross understates the wage bill by
a tenth or more, every month.

NO TAX FIGURE IS WRITTEN INTO THIS FILE.

ZIMRA publishes the PAYE tables annually, separately for USD and ZWG, and
separately again for monthly and annual payers. They have changed in every
recent budget. So the bands are rows in `tax_tables` / `tax_bands`, entered
from the authority's own circular and checkable against it line by line - and
this module REFUSES to compute PAYE when there is no table for the currency
and period rather than falling back on a figure somebody once typed into a
Python file. A payroll that quietly uses last year's bands is worse than one
that stops: the first is wrong and confident, and nobody finds out until a
ZIMRA audit.

The same applies to the social security rate and its earnings ceiling, which
are settings with the rate at the time of writing as their default, so a
pharmacy can correct them without a release.
"""
from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from datetime import date, datetime

from sqlalchemy import or_
from sqlalchemy.orm import Session

from . import config
from ..models import (Employee, EmployeePay, PayrollEntry, PayrollRun,
                      Payslip, TaxBand, TaxTable)

#: Social security, both halves. NSSA's pension scheme is contributed to by
#: employer and employee at the same rate, on earnings up to a ceiling that
#: is revised - so both are settings rather than constants, with the figures
#: at the time of writing as defaults.
NSSA_RATE = 4.5
NSSA_CEILING_USD = 700.0

#: Charged on the PAYE, not on income. Three per cent at the time of writing
#: and carried on the tax table itself, because it has changed and because a
#: reproducible payslip has to record which one was used.
DEFAULT_AIDS_LEVY = 3.0


class PayrollError(Exception):
    """Something that must stop the run rather than be rounded past."""


# ---------------------------------------------------------------------------
#  The tax table
# ---------------------------------------------------------------------------

def table_for(db: Session, *, currency: str, frequency: str = "monthly",
              when: date | None = None) -> TaxTable:
    """The PAYE table in force for this currency and pay period.

    REFUSES RATHER THAN GUESSES. There is no sensible default for a tax band,
    and a payroll that silently uses last year's is wrong and confident -
    which is worse than one that stops, because nobody finds out until an
    audit. The refusal says exactly what is missing so somebody can go and
    enter it off the circular.
    """
    when = when or date.today()
    code = (currency or "USD").upper()
    rows = (db.query(TaxTable)
            .filter(TaxTable.currency_code == code)
            .filter(TaxTable.frequency == frequency)
            .filter(TaxTable.effective_from <= when)
            .filter(or_(TaxTable.effective_to.is_(None),
                        TaxTable.effective_to >= when))
            .order_by(TaxTable.effective_from.desc()).all())
    if not rows:
        raise PayrollError(
            f"There is no PAYE table on file for {code} on a {frequency} "
            f"basis covering {when.isoformat()}. ZIMRA publish these every "
            f"year and they differ by currency, so there is nothing to "
            f"compute tax from and nothing sensible to assume. Enter the "
            f"bands from the authority's own circular and run this again.")
    return rows[0]


def paye_on(db: Session, taxable: float, table: TaxTable) -> tuple[float, float]:
    """The tax on this much taxable income, and the AIDS levy on that tax.

    Worked the way the authority publishes it - find the band, apply the
    rate, subtract the band's own deduction - rather than by accumulating
    each band in turn. Both give the same answer when the table is right, and
    only this one can be checked against the printed circular line by line. A
    table nobody can check is a table nobody trusts, and then payroll gets
    done in a spreadsheet beside the system.
    """
    amount = max(0.0, round(float(taxable or 0), 2))
    bands = sorted(table.bands, key=lambda b: (b.from_amount or 0))
    if not bands:
        raise PayrollError(
            f"The PAYE table '{table.name}' has no bands on it, so it cannot "
            f"work out tax on anything. An empty table is not a zero-rated "
            f"one.")
    chosen = None
    for band in bands:
        low = band.from_amount or 0.0
        high = band.to_amount
        if amount >= low and (high is None or amount <= high):
            chosen = band
            break
    if chosen is None:
        # Above every band with a ceiling: the top band applies. Reached when
        # a table's last row has an upper bound by mistake, which is a
        # data-entry slip rather than a reason to tax somebody nothing.
        chosen = bands[-1]
    tax = (amount * (chosen.rate_pct or 0) / 100.0) - (chosen.deduct or 0)
    tax = max(0.0, round(tax, 2))
    levy = round(tax * (table.aids_levy_pct
                        if table.aids_levy_pct is not None
                        else DEFAULT_AIDS_LEVY) / 100.0, 2)
    return tax, levy


# ---------------------------------------------------------------------------
#  Social security
# ---------------------------------------------------------------------------

def nssa_on(db: Session, gross: float, *, currency: str = "USD") -> tuple[float, float]:
    """The employee's and the employer's social security, both capped.

    ON INSURABLE EARNINGS, NOT ON GROSS, and the two are the same thing only
    below the ceiling. A payroll that charges the rate on the whole gross
    over-deducts from exactly the people who notice - the senior ones - and
    the figure cannot be reconciled to the return.

    NOT DEDUCTIBLE FROM TAXABLE INCOME. Pension is; this is not. They are
    adjacent lines on a payslip and treating them alike is the commonest
    single error in a hand-built payroll.
    """
    rate = config.number(db, "payroll.nssa_rate", NSSA_RATE)
    ceiling = config.number(db, f"payroll.nssa_ceiling.{currency.upper()}",
                            config.number(db, "payroll.nssa_ceiling",
                                          NSSA_CEILING_USD))
    insurable = min(max(0.0, float(gross or 0)), ceiling) if ceiling > 0 \
        else max(0.0, float(gross or 0))
    each = round(insurable * rate / 100.0, 2)
    return each, each


# ---------------------------------------------------------------------------
#  One payslip
# ---------------------------------------------------------------------------

@dataclass
class Computed:
    """Every figure on one payslip, and the reasons behind three of them."""
    basic: float = 0.0
    housing_allowance: float = 0.0
    transport_allowance: float = 0.0
    other_allowance: float = 0.0
    overtime: float = 0.0
    bonus: float = 0.0
    commission: float = 0.0
    extra_earnings: float = 0.0
    gross: float = 0.0
    taxable: float = 0.0
    paye: float = 0.0
    aids_levy: float = 0.0
    nssa_employee: float = 0.0
    nssa_employer: float = 0.0
    pension_employee: float = 0.0
    pension_employer: float = 0.0
    union_dues: float = 0.0
    medical_aid_employee: float = 0.0
    medical_aid_employer: float = 0.0
    other_deductions: float = 0.0
    net: float = 0.0
    days_in_period: int = 0
    days_worked: int = 0
    days_unpaid_leave: int = 0
    days_paid_leave: int = 0
    #: WHY THE PAYSLIP SAYS WHAT IT SAYS, in words. A payroll clerk's job is
    #: mostly answering "why is mine less than last month", and a system that
    #: cannot answer it sends them to a spreadsheet.
    workings: list[str] = field(default_factory=list)


def pay_on(db: Session, employee_id: int, when: date) -> EmployeePay | None:
    """The salary in force for this person on this date.

    EFFECTIVE DATED, so a back-dated payroll is right by construction rather
    than by somebody remembering to put the old figure back first. The most
    recent row that had already started is the one that applies.
    """
    return (db.query(EmployeePay)
            .filter(EmployeePay.employee_id == employee_id)
            .filter(EmployeePay.effective_from <= when)
            .order_by(EmployeePay.effective_from.desc(),
                      EmployeePay.id.desc())
            .first())


def compute(db: Session, employee: Employee, pay: EmployeePay,
            run: PayrollRun, entries: list[PayrollEntry],
            *, unpaid_days: float = 0.0,
            paid_leave_days: float = 0.0) -> Computed:
    """One person's figures for one period, in the order that matters.

    The five steps in the module note, and nothing is rounded until the end
    of each one - a payslip whose lines do not add up to its own net is the
    fastest way to lose an employee's trust in the whole system.
    """
    out = Computed()
    days = calendar.monthrange(run.period_end.year, run.period_end.month)[1] \
        if run.frequency == "monthly" else \
        (run.period_end - run.period_start).days + 1
    out.days_in_period = days
    out.days_unpaid_leave = int(unpaid_days)
    out.days_paid_leave = int(paid_leave_days)
    out.days_worked = max(0, days - int(unpaid_days))

    # ---- 1. gross -------------------------------------------------------
    out.basic = round(pay.basic or 0, 2)
    out.housing_allowance = round(pay.housing_allowance or 0, 2)
    out.transport_allowance = round(pay.transport_allowance or 0, 2)
    out.other_allowance = round(pay.other_allowance or 0, 2)

    # UNPAID LEAVE COMES OFF THE BASIC, NOT OFF THE GROSS. A transport
    # allowance is paid for the days somebody travels and a housing allowance
    # is monthly whatever happens; pro-rating the lot is a decision a
    # pharmacy may take but must not have taken for it.
    if unpaid_days and days:
        lost = round(out.basic * (float(unpaid_days) / days), 2)
        out.basic = round(out.basic - lost, 2)
        out.workings.append(
            f"{unpaid_days:g} day(s) unpaid leave: {lost:,.2f} off the basic "
            f"({days} day period). Allowances are untouched.")

    for entry in entries:
        if entry.kind != "earning":
            continue
        amount = round(entry.amount or 0, 2)
        code = (entry.code or "").lower()
        if code == "overtime":
            out.overtime = round(out.overtime + amount, 2)
        elif code == "bonus":
            out.bonus = round(out.bonus + amount, 2)
        elif code == "commission":
            out.commission = round(out.commission + amount, 2)
        else:
            out.extra_earnings = round(out.extra_earnings + amount, 2)

    out.gross = round(out.basic + out.housing_allowance
                      + out.transport_allowance + out.other_allowance
                      + out.overtime + out.bonus + out.commission
                      + out.extra_earnings, 2)

    # ---- 2. pension, off the basic --------------------------------------
    out.pension_employee = round(out.basic * (pay.pension_employee_pct or 0)
                                 / 100.0, 2)
    out.pension_employer = round(out.basic * (pay.pension_employer_pct or 0)
                                 / 100.0, 2)

    # ---- 3. taxable ------------------------------------------------------
    #
    # PENSION IS DEDUCTIBLE, SOCIAL SECURITY IS NOT. They sit next to each
    # other on the payslip and treating them alike is the commonest single
    # error in a hand-built payroll. Any entry marked not taxable comes out
    # here too - a reimbursement of somebody's own money is not income.
    untaxed = round(sum(e.amount or 0 for e in entries
                        if e.kind == "earning" and not e.taxable), 2)
    out.taxable = max(0.0, round(out.gross - out.pension_employee
                                 - untaxed, 2))
    if untaxed:
        out.workings.append(
            f"{untaxed:,.2f} of this month's additions is not taxable, so "
            f"PAYE is worked out on {out.taxable:,.2f} rather than the "
            f"gross.")
    out.workings.append(
        f"Taxed on {out.taxable:,.2f}: the gross of {out.gross:,.2f} less "
        f"{out.pension_employee:,.2f} pension. Social security is NOT "
        f"deductible and has not been taken off first.")

    # ---- 4. PAYE and the levy -------------------------------------------
    if employee.paye_applies:
        table = (db.get(TaxTable, run.tax_table_id) if run.tax_table_id
                 else table_for(db, currency=run.currency_code,
                                frequency=run.frequency,
                                when=run.period_end))
        out.paye, out.aids_levy = paye_on(db, out.taxable, table)
        out.workings.append(
            f"PAYE {out.paye:,.2f} from '{table.name}', plus the AIDS levy "
            f"of {out.aids_levy:,.2f} charged on the TAX at "
            f"{table.aids_levy_pct:g}% - not on income.")
    else:
        out.workings.append(
            "No PAYE withheld: this person is marked as not subject to it"
            + (f" ({employee.tax_note})" if employee.tax_note else "")
            + ".")

    # ---- social security -------------------------------------------------
    if employee.nssa_applies:
        out.nssa_employee, out.nssa_employer = nssa_on(
            db, out.gross, currency=run.currency_code)
        ceiling = config.number(
            db, f"payroll.nssa_ceiling.{run.currency_code.upper()}",
            config.number(db, "payroll.nssa_ceiling", NSSA_CEILING_USD))
        if ceiling and out.gross > ceiling:
            out.workings.append(
                f"Social security is on insurable earnings of "
                f"{ceiling:,.2f}, not on the whole {out.gross:,.2f} - the "
                f"rate above the ceiling is nought.")

    # ---- standing deductions and this run's own --------------------------
    out.union_dues = round(pay.union_dues or 0, 2)
    out.medical_aid_employee = round(pay.medical_aid_employee or 0, 2)
    out.medical_aid_employer = round(pay.medical_aid_employer or 0, 2)
    out.other_deductions = round(sum(e.amount or 0 for e in entries
                                     if e.kind == "deduction"), 2)

    # ---- 5. net ----------------------------------------------------------
    out.net = round(out.gross - out.paye - out.aids_levy
                    - out.nssa_employee - out.pension_employee
                    - out.union_dues - out.medical_aid_employee
                    - out.other_deductions, 2)

    # A NEGATIVE NET IS NOT ROUNDED TO ZERO. It means the deductions loaded
    # against this person exceed what they earn, which is a real situation -
    # an advance being recovered too fast - and a system that hides it pays
    # somebody nothing without telling anybody why.
    if out.net < 0:
        out.workings.append(
            f"The deductions come to more than the earnings, so this is "
            f"{abs(out.net):,.2f} overdrawn. Nothing is paid and nothing is "
            f"rounded away: reduce a recovery on this run, because an "
            f"employee cannot be paid a negative amount.")
    return out


# ---------------------------------------------------------------------------
#  A whole run
# ---------------------------------------------------------------------------

def who_is_paid(db: Session, run: PayrollRun) -> list[Employee]:
    """Everybody this run should cover.

    ON THE PAYROLL MEANS EMPLOYED ON THE LAST DAY OF THE PERIOD, or having
    left during it - somebody who resigned on the 20th is paid for twenty
    days and leaving them off is wage theft. Somebody engaged after the
    period ended is not on it, however current their record looks today.
    """
    query = db.query(Employee).filter(
        or_(Employee.engaged_on.is_(None),
            Employee.engaged_on <= run.period_end))
    query = query.filter(
        or_(Employee.left_on.is_(None),
            Employee.left_on >= run.period_start))
    # A suspended employee is usually still paid, and whether they are is a
    # decision for whoever suspended them - so they are included and can be
    # taken off the run by hand, rather than silently dropped.
    query = query.filter(~Employee.status.in_(("dismissed", "retired",
                                               "died")))
    if run.branch_id:
        query = query.filter(Employee.branch_id == run.branch_id)
    return query.order_by(Employee.last_name, Employee.first_name).all()


def build(db: Session, run: PayrollRun, *, actor_id: int | None = None) -> dict:
    """Compute every payslip on a draft run, replacing what was there.

    REBUILDING IS THE NORMAL CASE. A payroll is built, checked, corrected and
    built again - somebody's overtime was missed, an advance was recovered
    twice. So this is idempotent: it clears the run's payslips and computes
    them afresh from the salaries and entries as they now stand, which is why
    it refuses to touch a run that has been approved.
    """
    if run.status != "draft":
        raise PayrollError(
            f"{run.reference} is {run.status}, so its figures are fixed. "
            f"A payslip somebody has been given has to stay what it said.")

    # THE TABLE IS PINNED ONTO THE RUN, not looked up per payslip. Everybody
    # on one run must be taxed on one table, and a run built either side of
    # midnight on the day a new table starts would otherwise tax half the
    # staff on each.
    if run.tax_table_id is None:
        table = table_for(db, currency=run.currency_code,
                          frequency=run.frequency, when=run.period_end)
        run.tax_table_id = table.id

    # DELETED THROUGH THE SESSION, NOT AROUND IT. A bulk delete with
    # `synchronize_session=False` leaves the old payslips sitting in the
    # identity map, and the rebuild then flushes new rows onto the same
    # primary keys - SQLAlchemy warns, replaces the identity, and which
    # object a later read gets back is down to ordering. A payroll is the
    # last place to be relying on that, so the rows go out one at a time and
    # the flush is explicit. A pharmacy pays tens of people, not millions.
    for stale in db.query(Payslip).filter(Payslip.run_id == run.id).all():
        db.delete(stale)
    db.flush()

    all_entries = (db.query(PayrollEntry)
                   .filter(PayrollEntry.run_id == run.id).all())
    by_person: dict[int, list[PayrollEntry]] = {}
    for entry in all_entries:
        by_person.setdefault(entry.employee_id, []).append(entry)

    skipped: list[dict] = []
    totals = {k: 0.0 for k in ("gross", "paye", "aids_levy", "nssa_employee",
                               "nssa_employer", "pension_employee",
                               "pension_employer", "other_deductions", "net")}
    made = 0

    for employee in who_is_paid(db, run):
        pay = pay_on(db, employee.id, run.period_end)
        if pay is None:
            # SAID, NOT SKIPPED SILENTLY. Somebody with no salary on record
            # is the single likeliest way for a person to be left off a
            # payroll, and they find out on pay day.
            skipped.append({
                "employee_id": employee.id, "name": employee.name,
                "why": "no salary on record for this period, so there is "
                       "nothing to pay them from. Set one on their record "
                       "and build the run again."})
            continue
        if (pay.currency_code or "USD").upper() != \
                (run.currency_code or "USD").upper():
            skipped.append({
                "employee_id": employee.id, "name": employee.name,
                "why": f"paid in {pay.currency_code} and this run is in "
                       f"{run.currency_code}. One currency per run, because "
                       f"the tax table, the bank transfer and the ZIMRA "
                       f"return are all per currency - run a second payroll "
                       f"for {pay.currency_code}."})
            continue

        done = compute(db, employee, pay, run, by_person.get(employee.id, []))
        slip = Payslip(
            run_id=run.id, employee_id=employee.id,
            currency_code=run.currency_code,
            basic=done.basic, housing_allowance=done.housing_allowance,
            transport_allowance=done.transport_allowance,
            other_allowance=done.other_allowance, overtime=done.overtime,
            bonus=done.bonus, commission=done.commission,
            extra_earnings=done.extra_earnings, gross=done.gross,
            taxable=done.taxable, paye=done.paye, aids_levy=done.aids_levy,
            nssa_employee=done.nssa_employee,
            pension_employee=done.pension_employee,
            union_dues=done.union_dues,
            medical_aid_employee=done.medical_aid_employee,
            other_deductions=done.other_deductions, net=done.net,
            nssa_employer=done.nssa_employer,
            pension_employer=done.pension_employer,
            medical_aid_employer=done.medical_aid_employer,
            days_in_period=done.days_in_period,
            days_worked=done.days_worked,
            days_unpaid_leave=done.days_unpaid_leave,
            days_paid_leave=done.days_paid_leave,
            # COPIED, NOT JOINED. An employee who changes bank in April must
            # not silently change March's payslip, and a slip for somebody
            # who has left has to stay printable.
            employee_name=employee.legal_name,
            employee_number_at_the_time=employee.employee_number,
            job_title=employee.job_title or "",
            bank_name=employee.bank_name or "",
            account_number=employee.account_number or "",
            note=" ".join(done.workings)[:300],
        )
        db.add(slip)
        made += 1
        for key in totals:
            totals[key] = round(totals[key] + getattr(done, key, 0.0), 2)

    run.employees = made
    for key, value in totals.items():
        setattr(run, key, value)
    db.commit()

    return {
        "reference": run.reference,
        "employees": made,
        "skipped": skipped,
        **totals,
        "cost_to_employer": run.cost_to_employer,
        "says": (
            f"{run.reference} built: {made} payslip(s), "
            f"{run.currency_code} {totals['net']:,.2f} to pay out, "
            f"{totals['paye'] + totals['aids_levy']:,.2f} to ZIMRA and "
            f"{totals['nssa_employee'] + totals['nssa_employer']:,.2f} to "
            f"NSSA. It costs the pharmacy "
            f"{run.cost_to_employer:,.2f} in all."
            + (f" {len(skipped)} person(s) could not be paid and are listed "
               f"- they are not on this payroll." if skipped else "")),
    }
