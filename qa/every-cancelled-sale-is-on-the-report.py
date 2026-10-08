"""Every cancelled sale is on the report that exists to list cancelled sales.

WHY THIS ONE AND NOT ANOTHER REPORT

"Voids and refunds" is the loss-prevention report. It demands a second person
to open — `step_up=True` — because of what it is for: somebody has a suspicion
about a till, and this is where they look. Of all ninety-six reports in the
catalogue it is the one where a silent omission does the most damage, because
the reader has no independent figure to check it against. A wrong total on a
sales report gets argued with. An empty fraud report gets believed.

THE FAULT THIS WAS WRITTEN AFTER

It filtered `status == "void"` alone. A refund is written as `credited` —
`services/returns.py` and `routers/fiscal_router.py` both do it — so every
refund was missing from a report titled "Voids and refunds" whose stated
purpose is "every cancelled sale".

On the data it was found on there were no voids at all and two hundred and
thirty-eight refunds worth fourteen and a half thousand. The report was
permanently blank, and blank is exactly what somebody checking for a dishonest
cashier would want it to say. A refund is also the easier of the two ways to
take money out of a till: a void leaves nothing in the drawer to explain, a
refund hands cash across the counter.

The rest of the system had always known both. `services/sold.py` excludes
`("void", "credited")` in six separate places and `services/cashup.py` reports
them together. One report disagreed with the other nine places that had the
same question.

WHAT THIS CHECKS

The report's own count, over a period wide enough to hold everything, against
a direct count of the sales themselves. Both states, counted separately, so
that a report which finds the right total by conflating them still fails: a
refund reported as a void is a different claim about what somebody did.

Run: python qa/every-cancelled-sale-is-on-the-report.py [--plant]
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
import app.services.reports.definitions as defs                # noqa: E402

#: Wide enough that nothing is outside it, because this is about what the
#: report includes and not about which period it defaults to.
FROM, TO = "2000-01-01", "2030-12-31"

#: The two ways a sale stops counting, and the words the report should use for
#: them. Taken from the catalogue rather than repeated here, so that renaming
#: one in the report without thinking fails this instead of passing quietly.
EXPECTED = dict(defs.CANCELLED_AS)


def main() -> int:
    plant = "--plant" in sys.argv
    db = SessionLocal()

    if plant:
        # THE FAULT AS IT WAS: voids only, so every refund disappears.
        defs.CANCELLED = ("void",)

    faults = []
    with tenancy.unscoped():
        # What the sales themselves say, per state.
        actual = {
            status: (count, round(float(total or 0), 2))
            for status, count, total in
            db.query(Sale.status, func.count(Sale.id),
                     func.sum(Sale.total))
            .filter(Sale.status.in_(tuple(EXPECTED)))
            .filter(func.date(Sale.created_at) >= FROM)
            .filter(func.date(Sale.created_at) <= TO)
            .group_by(Sale.status).all()
        }
        if not actual:
            print("ok  no cancelled sales at all in this data, so there is "
                  "nothing for the report to leave out")
            return 0

        result = engine.run(db, "voids_and_refunds",
                            {"date_from": FROM, "date_to": TO},
                            per_page=1000)
        # Every row rather than the first page, and through the same helper
        # the spreadsheet export uses, so this checks what somebody is handed
        # and not merely what the first screenful says.
        _report, _params, rows = engine._all_rows(
            db, "voids_and_refunds", {"date_from": FROM, "date_to": TO})

        # Per state, by the words the report prints for it.
        counted = {}
        for status, words in EXPECTED.items():
            counted[status] = sum(1 for r in rows if r.get("what") == words)

        for status, (want, value) in sorted(actual.items()):
            got = counted.get(status, 0)
            if got != want:
                faults.append(
                    f"{want} sale(s) are {status} and worth {value:,.2f}, and "
                    f"the report shows {got} of them. This is the report "
                    f"somebody opens when they suspect a till, and what it "
                    f"leaves out is what they conclude is not happening")

        total_wanted = sum(c for c, _v in actual.values())
        if result["total"] != total_wanted:
            faults.append(
                f"the report totals {result['total']} cancelled sale(s) where "
                f"there are {total_wanted}")

        # Every row has to say which of the two it was. A column that is blank
        # on a report about who did what is the same omission in another place.
        unnamed = [r for r in rows if not r.get("what")]
        if unnamed:
            faults.append(
                f"{len(unnamed)} row(s) do not say whether the sale was voided "
                f"or refunded. The two are different acts and reporting one as "
                f"the other is the opposite of this fix")

    if plant:
        if faults:
            print("ok  planted fault caught: a cancelled-sale report counting "
                  "voids and dropping every refund, which is the shape the "
                  "fault was found in")
            return 0
        print("FAIL  a report that omits every refund went unreported")
        return 1

    if not faults:
        shown = ", ".join(f"{n} {EXPECTED[s]}" for s, (n, _v) in sorted(actual.items()))
        print(f"ok  every cancelled sale is on the report and says which it "
              f"was: {shown}")
        return 0

    print(f"\nFAIL  {len(faults)} fault(s) in what the cancelled-sale report "
          f"shows\n")
    for line in faults:
        print("  " + line)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
