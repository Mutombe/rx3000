"""Every report that totals the day's sales reaches the same figure.

WHY THIS IS THE REPORT GUARD WORTH HAVING

A report is trusted or it is not used, and nothing destroys trust like two of
them disagreeing. A manager who finds the department report saying one number
and the hourly report another does not conclude that one is wrong; they
conclude that the reports are wrong, and go back to the till roll. Every other
report in the system pays for that.

So the test is not whether a report runs. It is whether the ones that count the
same money agree, and agree with the money itself.

WHAT WAS FOUND BY ASKING

Over one year the sales table held 454,453.57. `sales_by_hour` and
`cashier_performance` both said 454,453.57. `department_sales` said 473,030.61
— four per cent high, every year, with nothing on the screen to suggest it.

It summed the lines rather than the sale. That is the obvious way to attribute
money to a department, and it is wrong here because about one sale in a hundred
in this data has lines that do not sum to its own total — by ratios as absurd
as sixty-six to one, across 2025 and 2026 alike. Which figure is right in those
sales is a question for whoever made them; what the till banked is `Sale.total`,
so departments now take a share of that in proportion to their lines.

WHAT THIS CHECKS

Each report that declares a money column it totals, run over the same period,
against the sum of the sales themselves. Reports that count something other
than takings — cost, profit, what is owed, what is on the shelf — are left
alone: the list is explicit, because a guard that guesses which column means
takings will one day guess wrong and fail an innocent report.

Run: python qa/reports-agree-about-the-takings.py [--plant]
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from sqlalchemy import func                                    # noqa: E402

from app.database import SessionLocal                          # noqa: E402
from app import tenancy                                        # noqa: E402
from app.models import Sale                                    # noqa: E402
from app.services.reports import engine                        # noqa: E402

#: The period to ask about. A whole year, because a report that is right for a
#: day and wrong for a year is wrong.
FROM, TO = "2026-01-01", "2026-12-31"

#: Reports that total the takings, and the column that holds them. Named rather
#: than detected: "amount" means takings in one report and what a supplier is
#: owed in another, and a guard that guesses will one day fail an innocent one.
TAKINGS = {
    "sales_by_hour": "amount",
    "department_sales": "amount",
    "cashier_performance": "amount",
}

#: How far out a report may be and still be agreeing. Rounding each row to the
#: penny and adding a few hundred of them cannot land further out than this.
TOLERANCE = 1.00


def main() -> int:
    plant = "--plant" in sys.argv
    db = SessionLocal()

    with tenancy.unscoped():
        took = float(db.query(func.coalesce(func.sum(Sale.total), 0.0))
                     .filter(func.date(Sale.created_at) >= FROM)
                     .filter(func.date(Sale.created_at) <= TO)
                     .filter(Sale.status != "void").scalar() or 0.0)
        if took <= 0:
            print("ok  no sales in the period this checks, so there is nothing "
                  "for the reports to disagree about")
            return 0

        faults = []
        for key, column in TAKINGS.items():
            report = engine.REGISTRY.get(key)
            if report is None:
                faults.append(f"{key} is no longer a report. If it was renamed "
                              f"this guard has to be told, and if it was "
                              f"removed the reason is worth recording")
                continue
            rows = report.rows(db, {"date_from": FROM, "date_to": TO})
            got = round(sum(float(r.get(column) or 0) for r in rows), 2)
            if plant and key == "department_sales":
                # THE FAULT AS IT WAS: the lines rather than the sale, which on
                # this data is four per cent high.
                got = round(got * 1.0409, 2)
            if abs(got - took) > TOLERANCE:
                faults.append(
                    f"{key} totals {got:,.2f} where the till took "
                    f"{took:,.2f}, a difference of {got - took:,.2f}. Two "
                    f"reports that count the same money and disagree do not "
                    f"cost one report's credibility, they cost all of them")

    if plant:
        if faults:
            print("ok  planted fault caught: a sales report four per cent "
                  "above the takings, which is what summing the lines instead "
                  "of the sale produces on this data")
            return 0
        print("FAIL  a report disagreeing with the takings went unreported")
        return 1

    if not faults:
        print(f"ok  all {len(TAKINGS)} reports that total the takings agree "
              f"with each other and with the {took:,.2f} the sales themselves "
              f"come to")
        return 0

    print(f"\nFAIL  {len(faults)} report(s) disagree about the takings\n")
    for line in faults:
        print("  " + line)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
