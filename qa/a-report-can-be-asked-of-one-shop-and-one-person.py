"""Every report takes a shop, and one naming a person takes a person.

WHY THIS IS A GUARD

Of ninety-six reports, exactly one took a branch and one took a user. The
granularity a group actually asks for - this shop, this cashier, this week -
could only be had by changing the branch in the header and reading the rest
off the screen. The two filters are now INJECTED by the engine rather than
declared ninety-six times, which removes ninety-six chances to spell one
differently and adds one place for the whole thing to fall silently off.

THE INTERSECTION IS THE PART THAT MATTERS

`branch` narrows the session the rows are built in. If it ever ASSIGNED
instead of intersecting, a cashier placed at one shop could read another
shop's takings by putting a number in a query string - and the report would
look perfectly ordinary while doing it. That case is exercised here against a
real database rather than asserted about the source, because it is the one
failure nobody would see.

AND A FILTER THAT CANNOT BITE IS WORSE THAN NO FILTER

A `user` box on a report with nobody named on any row would accept a name and
silently change nothing, which reads as "this person did nothing". So it is
offered only where a column names somebody, and that correspondence is checked
in both directions.
"""
import os
import sys
from datetime import date
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

HERE = Path(__file__).resolve().parent.parent
BACKEND = HERE / "backend"
SCRATCH = Path(os.environ.get("TEMP", ".")) / "qa-report-params.sqlite"

if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = "sqlite:///" + str(SCRATCH)
sys.path.insert(0, str(BACKEND))

import app.main                                        # noqa: E402,F401
from app import branch_scope, tenancy                  # noqa: E402
from app import models as m                            # noqa: E402
from app.database import Base, job_session             # noqa: E402
from app.services.reports import engine                # noqa: E402

failures: list[str] = []


def every_report_takes_a_shop() -> None:
    for report in engine.REGISTRY.values():
        keys = [p.key for p in engine.params_of(report)]
        if "branch" not in keys:
            failures.append(
                f"{report.key!r} does not take a shop. Every report must, or a "
                f"group reads it group-wide and cannot say so.")
        for name in ("branch", "user"):
            if keys.count(name) > 1:
                failures.append(
                    f"{report.key!r} offers {name!r} twice - the engine has "
                    f"injected one over the report's own.")


def a_person_box_can_always_bite() -> None:
    for report in engine.REGISTRY.values():
        keys = {p.key for p in engine.params_of(report)}
        named = engine._person_columns(report)
        declares_own = any(p.key == "user" for p in report.params)
        if named and "user" not in keys:
            failures.append(
                f"{report.key!r} has a column naming somebody "
                f"({', '.join(named)}) and takes no person.")
        if not named and "user" in keys and not declares_own:
            failures.append(
                f"{report.key!r} takes a person and has no column naming one, "
                f"so the box accepts a name and changes nothing - which reads "
                f"as 'this person did nothing'.")


def the_intersection_holds() -> None:
    """Asking for a shop you may not see returns nothing, never that shop."""
    with job_session() as db:
        Base.metadata.create_all(bind=db.get_bind())
        pharmacy = m.Pharmacy(name="Guard Pharmacy")
        db.add(pharmacy)
        db.commit()
        token = tenancy.set_current_pharmacy(pharmacy.id)
        try:
            mine = m.Branch(code="MINE", name="My shop", is_default=True,
                            active=True)
            theirs = m.Branch(code="THEIRS", name="Their shop", active=True)
            db.add_all([mine, theirs])
            db.commit()

            who = m.User(username="guard", full_name="Guard Person",
                         password_hash="x", role="cashier")
            db.add(who)
            db.commit()

            # One no-sale in each shop.
            for branch in (mine, theirs):
                db.add(m.DrawerOpening(user_id=who.id, reason="no_sale",
                                       note=f"at {branch.code}", opened=True,
                                       branch_id=branch.id))
            db.commit()

            today = date.today().isoformat()
            window = {"date_from": today, "date_to": today}

            # Unrestricted: both shops.
            both = engine.run(db, "no_sales", dict(window))
            if both["total"] != 2:
                failures.append(
                    f"an unrestricted run saw {both['total']} opening(s), not "
                    f"the 2 that were written.")

            # Asked for one shop: that shop only.
            one = engine.run(db, "no_sales", dict(window, branch=mine.id))
            if one["total"] != 1 or "MINE" not in str(one["rows"]):
                failures.append(
                    f"asking for one shop returned {one['total']} row(s) and "
                    f"not that shop's single opening.")

            # THE ONE THAT MATTERS. Somebody who may see only their own shop
            # asks for the other one. The answer must be nothing.
            scope = branch_scope.set_visible_branches(frozenset({mine.id}))
            try:
                reach = engine.run(db, "no_sales", dict(window, branch=theirs.id))
                if reach["total"] != 0:
                    failures.append(
                        f"somebody restricted to shop {mine.id} asked for shop "
                        f"{theirs.id} and was given {reach['total']} row(s). "
                        f"The branch parameter is ASSIGNING the scope instead "
                        f"of intersecting it, so a query string reads another "
                        f"shop's figures.")
                # And their own shop still answers.
                own = engine.run(db, "no_sales", dict(window, branch=mine.id))
                if own["total"] != 1:
                    failures.append(
                        f"somebody restricted to their own shop asked for it "
                        f"and got {own['total']} row(s).")
            finally:
                branch_scope.reset_visible_branches(scope)

            # The person filter matches loosely, by either name.
            for typed, expected in (("guard", 2), ("GUARD PERSON", 2),
                                    ("somebody else", 0)):
                got = engine.run(db, "no_sales", dict(window, user=typed))
                if got["total"] != expected:
                    failures.append(
                        f"person {typed!r} matched {got['total']} row(s), "
                        f"expected {expected}.")
        finally:
            tenancy.reset_current_pharmacy(token)


def main() -> int:
    every_report_takes_a_shop()
    a_person_box_can_always_bite()
    try:
        the_intersection_holds()
    except Exception as exc:           # noqa: BLE001 - reported, not raised
        failures.append(
            f"the filters could not be exercised: {type(exc).__name__}: {exc}")

    if failures:
        print("\n".join(f"  - {f}" for f in failures))
        print(f"\n{len(failures)} problem(s).")
        return 1

    total = len(engine.REGISTRY)
    people = sum(1 for r in engine.REGISTRY.values()
                 if any(p.key == "user" for p in engine.params_of(r)))
    print(f"All {total} reports can be asked of one shop, {people} of one "
          f"person, and a shop you may not see answers nothing.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
