"""The order of operations on a payslip, checked against hand-worked figures.

WHY THIS GUARD AND NOT A UNIT TEST PER FUNCTION.

Every figure below is arithmetic, and arithmetic is exactly the kind of wrong
that looks right. A payslip with the AIDS levy charged on income instead of on
the tax still adds up, still balances, still prints, and is out by a factor of
thirty on one line that nobody reads twice. Nobody finds it. The employee does
not know what their PAYE should be and the clerk trusts the system, which is
the whole reason they bought it.

So this does not test `paye_on` in isolation. It builds a real payroll run
against real salaries and a real tax table, and checks the FIVE STEPS AGAINST
FIGURES WORKED OUT BY HAND BELOW, in the order that matters:

    gross -> pension -> taxable -> PAYE -> levy on the PAYE -> net

THREE PLANTS, BECAUSE THERE ARE THREE DISTINCT WAYS TO GET THIS WRONG and each
one produces a plausible payslip:

  --plant levy      the AIDS levy charged on income, not on the tax.
  --plant nssa      social security deducted before tax, as if it were
                    pension. Over-taxes nobody and UNDER-taxes everybody.
  --plant ceiling   social security on the whole gross instead of on capped
                    insurable earnings. Over-deducts from the senior staff.

THE TABLE HERE IS INVENTED AND SAYS SO. Round numbers, chosen so the expected
figures can be checked in your head rather than taken on trust from the thing
being tested. It is not ZIMRA's table and must never be seeded as one.
"""
from __future__ import annotations

import os
import sys
import tempfile
from datetime import date

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "backend"))

os.environ["DATABASE_URL"] = ("sqlite:///" + os.path.join(
    tempfile.gettempdir(), "payslip-guard.db"))

from sqlalchemy import create_engine                       # noqa: E402
from sqlalchemy.orm import sessionmaker                    # noqa: E402

from app.database import Base                              # noqa: E402
from app.models import (Employee, EmployeePay, PayrollEntry,  # noqa: E402
                        PayrollRun, Payslip, TaxBand, TaxTable)
from app.services import payroll as pr                     # noqa: E402

#: The invented table. 0-300 free, 300-1,000 at 20% less 60, above at 30%
#: less 160 - so the deduction is what makes each band continuous with the
#: one below it, which is how ZIMRA publish theirs and the reason the figures
#: can be checked against a printed circular line by line.
BANDS = [(0.0, 300.0, 0.0, 0.0),
         (300.01, 1000.0, 20.0, 60.0),
         (1000.01, None, 30.0, 160.0)]

RATE = 4.5          # social security, each side
CEILING = 700.0     # insurable earnings cap
LEVY = 3.0          # on the tax


def _world(db):
    """Two people, chosen so the ceiling and the top band both bite.

    GRACE is on 1,200 with a 5% pension - over the ceiling and in the top
    band, so she is the one a ceiling bug or a levy bug shows up on.
    TENDAI is on 450 with no pension - inside the ceiling and the middle
    band, so she is the one an order-of-operations bug shows up on.
    """
    table = TaxTable(name="INVENTED - not ZIMRA", currency_code="USD",
                     frequency="monthly", effective_from=date(2026, 1, 1),
                     aids_levy_pct=LEVY,
                     note="A guard's table. Round numbers on purpose.")
    db.add(table)
    db.flush()
    for low, high, rate, deduct in BANDS:
        db.add(TaxBand(table_id=table.id, from_amount=low, to_amount=high,
                       rate_pct=rate, deduct=deduct))

    grace = Employee(employee_number="EMP00001", first_name="Grace",
                     last_name="Mutasa", job_title="Pharmacist",
                     employment_type="permanent",
                     engaged_on=date(2024, 3, 1), status="active",
                     paye_applies=True, nssa_applies=True)
    tendai = Employee(employee_number="EMP00002", first_name="Tendai",
                      last_name="Chikwava", job_title="Dispensary assistant",
                      employment_type="permanent",
                      engaged_on=date(2025, 7, 15), status="active",
                      paye_applies=True, nssa_applies=True)
    # SOMEBODY WITH NO SALARY ON RECORD, because being left off a payroll
    # silently is the single likeliest way for a person not to be paid, and
    # they find out on pay day.
    rudo = Employee(employee_number="EMP00003", first_name="Rudo",
                    last_name="Nyoni", job_title="Cleaner",
                    employment_type="casual", engaged_on=date(2026, 2, 1),
                    status="active", paye_applies=True, nssa_applies=True)
    db.add_all([grace, tendai, rudo])
    db.flush()

    db.add(EmployeePay(employee_id=grace.id, effective_from=date(2026, 1, 1),
                       currency_code="USD", frequency="monthly",
                       basic=1000.0, housing_allowance=150.0,
                       transport_allowance=50.0,
                       pension_employee_pct=5.0, pension_employer_pct=5.0))
    # AN EARLIER, SUPERSEDED SALARY, to prove the effective-dated lookup
    # takes the one in force rather than the most recently entered.
    db.add(EmployeePay(employee_id=grace.id, effective_from=date(2025, 1, 1),
                       currency_code="USD", frequency="monthly",
                       basic=600.0, pension_employee_pct=5.0))
    db.add(EmployeePay(employee_id=tendai.id, effective_from=date(2026, 1, 1),
                       currency_code="USD", frequency="monthly",
                       basic=450.0))

    run = PayrollRun(reference="PAY2611001",
                     period_start=date(2026, 11, 1),
                     period_end=date(2026, 11, 30),
                     pay_date=date(2026, 11, 28),
                     currency_code="USD", frequency="monthly",
                     status="draft")
    db.add(run)
    db.flush()
    # A NON-TAXABLE ADDITION. Reimbursing somebody's own money is not income,
    # and a payroll that taxes it charges people for being out of pocket.
    db.add(PayrollEntry(run_id=run.id, employee_id=tendai.id, kind="earning",
                        code="reimbursement", label="Bus fare advanced",
                        amount=20.0, taxable=False))
    db.commit()
    return {"run": run.id, "grace": grace.id, "tendai": tendai.id,
            "rudo": rudo.id}


# ---------------------------------------------------------------------------
#  The figures, worked out by hand
# ---------------------------------------------------------------------------
#
#  GRACE
#    gross     1000 + 150 + 50                      = 1200.00
#    pension   5% of the BASIC (not the gross)       =   50.00
#    taxable   1200 - 50                             = 1150.00
#    PAYE      top band: 30% of 1150 less 160        =  185.00
#    levy      3% of the TAX, not of income          =    5.55
#    NSSA      4.5% of 700, the ceiling, not of 1200 =   31.50
#    net       1200 - 185 - 5.55 - 31.50 - 50        =  927.95
#    cost      1200 + 31.50 employer + 50 employer   = 1281.50
#
#  TENDAI
#    gross     450 + 20 reimbursement                =  470.00
#    pension   none                                  =    0.00
#    taxable   470 - 20 not taxable                  =  450.00
#    PAYE      middle band: 20% of 450 less 60       =   30.00
#    levy      3% of 30                              =    0.90
#    NSSA      4.5% of 470, inside the ceiling       =   21.15
#    net       470 - 30 - 0.90 - 21.15               =  417.95

EXPECTED = {
    "Grace": dict(gross=1200.0, taxable=1150.0, paye=185.0, aids_levy=5.55,
                  nssa_employee=31.50, pension_employee=50.0, net=927.95),
    "Tendai": dict(gross=470.0, taxable=450.0, paye=30.0, aids_levy=0.90,
                   nssa_employee=21.15, pension_employee=0.0, net=417.95),
}


def run(db, ids) -> list[str]:
    faults: list[str] = []
    payroll_run = db.get(PayrollRun, ids["run"])
    result = pr.build(db, payroll_run)

    slips = {(s.employee_name or "").split()[0]: s
             for s in db.query(Payslip).filter(
                 Payslip.run_id == ids["run"]).all()}

    for who, want in EXPECTED.items():
        slip = slips.get(who)
        if slip is None:
            faults.append(
                f"{who} is not on the payroll at all. She has a salary in "
                f"force for the period, so being absent means she is not "
                f"paid and nothing says why.")
            continue
        for field, expect in want.items():
            got = round(getattr(slip, field) or 0, 2)
            if abs(got - expect) > 0.005:
                faults.append(
                    f"{who}'s {field} is {got:,.2f} and should be "
                    f"{expect:,.2f}. The five steps are gross, pension, "
                    f"taxable, PAYE, levy-on-the-PAYE, net - and a figure "
                    f"this far out means two of them have swapped places.")

    # ---- the levy is on the tax, not on income -------------------------
    grace = slips.get("Grace")
    if grace:
        if grace.taxable and abs((grace.aids_levy or 0)
                                 - round((grace.paye or 0) * LEVY / 100, 2)) > 0.005:
            faults.append(
                f"The AIDS levy of {grace.aids_levy:,.2f} is not {LEVY:g}% of "
                f"the PAYE of {grace.paye:,.2f}. Charged on income instead it "
                f"comes to {round(grace.taxable * LEVY / 100, 2):,.2f} - a "
                f"factor of thirty out, on a line nobody reads twice.")

        # ---- pension is deductible, social security is not -------------
        if abs((grace.taxable or 0) - ((grace.gross or 0)
                                       - (grace.pension_employee or 0))) > 0.005:
            faults.append(
                f"Grace is taxed on {grace.taxable:,.2f}, which is not her "
                f"gross of {grace.gross:,.2f} less her pension of "
                f"{grace.pension_employee:,.2f}. Pension is deductible and "
                f"social security is not; they sit next to each other on the "
                f"payslip and treating them alike is the commonest single "
                f"error in a hand-built payroll.")

        # ---- the ceiling ------------------------------------------------
        capped = round(min(grace.gross or 0, CEILING) * RATE / 100, 2)
        if abs((grace.nssa_employee or 0) - capped) > 0.005:
            faults.append(
                f"Grace's social security is {grace.nssa_employee:,.2f} and "
                f"should be {capped:,.2f} - {RATE:g}% of insurable earnings "
                f"of {CEILING:,.2f}, not of her whole {grace.gross:,.2f}. "
                f"Charging the rate on the gross over-deducts from exactly "
                f"the people who notice.")

        # ---- the employer's half is equal and is NOT deducted -----------
        if abs((grace.nssa_employer or 0) - (grace.nssa_employee or 0)) > 0.005:
            faults.append(
                f"The employer's social security of "
                f"{grace.nssa_employer:,.2f} does not match the employee's "
                f"{grace.nssa_employee:,.2f}. Both halves are the same rate "
                f"on the same insurable earnings.")

        # ---- the lines add up to the net --------------------------------
        adds = round((grace.gross or 0) - (grace.paye or 0)
                     - (grace.aids_levy or 0) - (grace.nssa_employee or 0)
                     - (grace.pension_employee or 0)
                     - (grace.union_dues or 0)
                     - (grace.medical_aid_employee or 0)
                     - (grace.other_deductions or 0), 2)
        if abs(adds - (grace.net or 0)) > 0.005:
            faults.append(
                f"Grace's own lines come to {adds:,.2f} and her net says "
                f"{grace.net:,.2f}. A payslip whose lines do not add up to "
                f"its own net is the fastest way to lose an employee's trust "
                f"in the whole system.")

    # ---- the superseded salary was not used ------------------------------
    if grace and abs((grace.basic or 0) - 1000.0) > 0.005:
        faults.append(
            f"Grace's basic is {grace.basic:,.2f}. Her November salary is "
            f"1,000.00 and the 600.00 row is an earlier one that was "
            f"superseded - taking the wrong one means every back-dated "
            f"payroll is wrong and nothing says so.")

    # ---- the non-taxable addition ----------------------------------------
    tendai = slips.get("Tendai")
    if tendai and abs((tendai.gross or 0) - (tendai.taxable or 0) - 20.0) > 0.005:
        faults.append(
            f"Tendai's 20.00 reimbursement has been taxed: gross "
            f"{tendai.gross:,.2f} against taxable {tendai.taxable:,.2f}. "
            f"Paying somebody back their own bus fare is not income, and "
            f"taxing it charges them for being out of pocket.")

    # ---- the person with no salary is NAMED, not dropped -----------------
    skipped = {s.get("employee_id") for s in result.get("skipped", [])}
    if ids["rudo"] not in skipped:
        faults.append(
            "Rudo has no salary on record and the run did not say so. "
            "Somebody left off a payroll in silence finds out on pay day, "
            "and that is the single likeliest way for a person not to be "
            "paid.")

    # ---- what the month costs is not the gross ---------------------------
    want_cost = round(payroll_run.gross + (payroll_run.nssa_employer or 0)
                      + (payroll_run.pension_employer or 0), 2)
    if abs((payroll_run.cost_to_employer or 0) - want_cost) > 0.005:
        faults.append(
            f"The run reports a cost to the pharmacy of "
            f"{payroll_run.cost_to_employer:,.2f} and it should be "
            f"{want_cost:,.2f}. A payroll reporting only the gross "
            f"understates the wage bill by a tenth or more, every month, and "
            f"it is the figure a proprietor plans around.")

    # ---- rebuilding is idempotent ----------------------------------------
    before = payroll_run.net
    pr.build(db, payroll_run)
    again = db.query(Payslip).filter(Payslip.run_id == ids["run"]).count()
    if again != 2 or abs((payroll_run.net or 0) - before) > 0.005:
        faults.append(
            f"Building the run a second time left {again} payslip(s) and a "
            f"net of {payroll_run.net:,.2f} against {before:,.2f}. A payroll "
            f"is built, checked, corrected and built again - doubling it is "
            f"paying everybody twice.")

    # ---- an approved run refuses to be rebuilt ---------------------------
    payroll_run.status = "approved"
    db.commit()
    try:
        pr.build(db, payroll_run)
        faults.append(
            "An approved run let itself be rebuilt. A payslip somebody has "
            "been handed has to stay what it said.")
    except pr.PayrollError:
        pass
    payroll_run.status = "draft"
    db.commit()

    # ---- no tax table means a refusal in words, not a figure -------------
    db.query(TaxBand).delete()
    db.query(TaxTable).delete()
    db.commit()
    payroll_run.tax_table_id = None
    db.commit()
    try:
        pr.build(db, payroll_run)
        faults.append(
            "With no PAYE table on file the payroll computed anyway. There "
            "is nothing sensible to assume about a tax band, and a payroll "
            "that quietly uses a figure somebody once typed into a Python "
            "file is wrong and confident - which is worse than one that "
            "stops.")
    except pr.PayrollError as refusal:
        if "ZIMRA" not in str(refusal) and "circular" not in str(refusal):
            faults.append(
                f"The refusal does not say what is missing or where to get "
                f"it: {str(refusal)[:90]}")
    return faults


def main() -> int:
    plant = ""
    if "--plant" in sys.argv:
        at = sys.argv.index("--plant")
        plant = (sys.argv[at + 1] if len(sys.argv) > at + 1
                 and not sys.argv[at + 1].startswith("-") else "levy")

    path = os.path.join(tempfile.gettempdir(), "payslip-guard.db")
    if os.path.exists(path):
        os.remove(path)
    engine = create_engine("sqlite:///" + path)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    ids = _world(db)

    if plant == "levy":
        # The levy charged on income rather than on the tax. Still adds up,
        # still prints, out by a factor of thirty.
        def bad_paye(session, taxable, table):
            amount = max(0.0, round(float(taxable or 0), 2))
            bands = sorted(table.bands, key=lambda b: (b.from_amount or 0))
            band = next((b for b in bands
                         if amount >= (b.from_amount or 0)
                         and (b.to_amount is None or amount <= b.to_amount)),
                        bands[-1])
            tax = max(0.0, round(amount * (band.rate_pct or 0) / 100.0
                                 - (band.deduct or 0), 2))
            return tax, round(amount * (table.aids_levy_pct or 0) / 100.0, 2)
        pr.paye_on = bad_paye
    elif plant == "nssa":
        # Social security treated as if it were deductible, like pension.
        # Under-taxes everybody, and the ZIMRA return will not reconcile.
        original = pr.compute

        def bad_compute(session, employee, pay, payroll_run, entries, **kw):
            out = original(session, employee, pay, payroll_run, entries, **kw)
            if out.nssa_employee:
                out.taxable = round(out.taxable - out.nssa_employee, 2)
                table = session.get(TaxTable, payroll_run.tax_table_id)
                if table:
                    out.paye, out.aids_levy = pr.paye_on(session, out.taxable,
                                                         table)
                out.net = round(out.gross - out.paye - out.aids_levy
                                - out.nssa_employee - out.pension_employee
                                - out.union_dues - out.medical_aid_employee
                                - out.other_deductions, 2)
            return out
        pr.compute = bad_compute
    elif plant == "ceiling":
        # The rate on the whole gross instead of on capped insurable
        # earnings. Over-deducts from exactly the people who notice.
        pr.nssa_on = lambda session, gross, currency="USD": (
            round(max(0.0, float(gross or 0)) * RATE / 100.0, 2),
            round(max(0.0, float(gross or 0)) * RATE / 100.0, 2))
    elif plant:
        print(f"FAIL  unknown plant '{plant}'. "
              f"Known: levy, nssa, ceiling.")
        return 1

    faults = run(db, ids)
    db.close()

    if plant:
        if faults:
            print(f"ok  planted '{plant}' fault caught "
                  f"({len(faults)} complaint(s)): "
                  + faults[0].split(". ")[0][:92])
            return 0
        print(f"FAIL  the '{plant}' fault went unreported - a payslip that "
              f"adds up and is wrong")
        return 1

    if not faults:
        print("ok  gross, pension, taxable, PAYE, levy-on-the-PAYE and net, "
              "in that order, against hand-worked figures")
        return 0

    print(f"\nFAIL  {len(faults)} fault(s)\n")
    for fault in faults:
        print("  " + fault)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
