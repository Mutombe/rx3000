"""A float is a figure somebody counted, or it is recorded as uncounted.

WHY THIS IS A GUARD AND NOT A PREFERENCE

The opening float is the only number in a cash-up that does not come from the
system. Everything else — what was sold, what was tendered, what change went
out — the till knows. The float is a person looking into a drawer and saying
what is in it, and the entire end-of-day variance is measured against it.

So a float nobody counted is not a small gap in the record. It is the
denominator. Get it wrong and every figure downstream is wrong by the same
amount, in a way that looks exactly like a shortage: a drawer holding $40
against a float recorded as $500 reports $460 missing, on a screen that calls
it Over/short, to a manager who has every reason to read that as theft.

WHAT WENT WRONG

The form that opens a drawer arrived pre-filled with `500` and a till number of
`1`. Nobody chose either. At a branch being onboarded — where the cashier has
never met the idea of a drawer, because the first they hear of it is a refusal
at the payment — the overwhelmingly likely action is to press the button, and
the shop then runs on a float that was a placeholder in somebody's editor.

THREE THINGS, THEREFORE

  1. No pre-filled money. A figure the system suggests is a figure somebody
     will accept, and the system has no way of knowing what is in that drawer.

  2. Not counting it is an answer that can be given. Refusing to open a drawer
     without a float does not produce counted floats; it produces invented
     ones, because there is a customer waiting and a button that needs a
     number. The honest answer has to be available or the dishonest one wins.

  3. Where it was not counted, nothing downstream may invent one. No expected
     cash, no variance, and nothing printed as 0.00 — because 0.00 is itself a
     claim, that the drawer started empty, and nobody made it.
"""
import os
import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

HERE = Path(__file__).resolve().parent.parent
BACKEND = HERE / "backend"
SRC = HERE / "frontend" / "src"
SCRATCH = Path(os.environ.get("TEMP", ".")) / "qa-float.sqlite"

if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = "sqlite:///" + str(SCRATCH)
sys.path.insert(0, str(BACKEND))

failures: list[str] = []


def nothing_is_pre_filled() -> None:
    """The form that opens a drawer suggests no money and no till."""
    form = SRC / "components" / "OpenDrawer.tsx"
    if not form.exists():
        failures.append(
            "components/OpenDrawer.tsx is gone. If the form moved, point this "
            "guard at it; a drawer form is where an invented float gets in.")
        return
    text = form.read_text(encoding="utf-8")

    #: A useState seeded with digits, which is a figure nobody chose.
    for seeded in re.finditer(r"useState(?:<[^>]*>)?\(\s*\"([^\"]*\d[^\"]*)\"\s*\)",
                              text):
        failures.append(
            f"OpenDrawer starts a field at {seeded.group(1)!r}. A money or till "
            f"figure the system suggests is one somebody will accept without "
            f"reading, and nothing here can know what is in that drawer.")

    if "defaultValue" in text:
        failures.append(
            "OpenDrawer uses defaultValue, which is the other way to pre-fill "
            "a box. Leave it empty.")

    #: Both answers must be reachable, and neither may be the default.
    for wanted, why in (
        ('"yes"', "the counted case"),
        ('"no"', "the uncounted case, without which a figure gets invented"),
    ):
        if wanted not in text:
            failures.append(f"OpenDrawer no longer offers {why}.")
    if re.search(r"useState<[^>]*>\(\s*\"(yes|no)\"\s*\)", text):
        failures.append(
            "OpenDrawer defaults to one of the two answers. Neither is the "
            "default: the cashier says which, or nothing is opened.")


def the_server_keeps_the_difference() -> None:
    """None survives the schema, the model and the arithmetic."""
    from app import models, schemas                       # noqa: E402

    if models.Shift.__table__.c.opening_float.nullable is not True:
        failures.append(
            "shifts.opening_float is NOT NULL, so 'nobody counted it' cannot "
            "be stored and will arrive as 0.00 — which says the drawer started "
            "empty, and nobody said that.")

    opened = schemas.ShiftOpen()
    if opened.opening_float is not None:
        failures.append(
            f"ShiftOpen defaults the float to {opened.opening_float!r}. A "
            f"client that says nothing must mean 'not counted', never a figure.")

    for name in ("opening_float", "expected_cash", "variance"):
        field = schemas.ShiftOut.model_fields.get(name)
        if field is None:
            failures.append(f"ShiftOut no longer carries {name!r}.")
        elif field.is_required():
            failures.append(
                f"ShiftOut requires {name!r}, so a drawer that cannot be "
                f"checked fails to serialise and the screen shows an error "
                f"instead of the plain fact that nobody counted it.")


def nothing_downstream_invents_one() -> None:
    """`or 0` on the float is how the fiction gets back in."""
    watched = {
        "backend/app/services/reports/definitions.py": "the cash-up history",
        "backend/app/routers/detail_router.py": "the drawer's own page",
        "backend/app/routers/shifts_router.py": "the till's figures",
        "backend/app/services/till_report.py": "the X and Z read",
    }
    pattern = re.compile(r"(opening_float|expected_cash|\bvariance)\s+or\s+0")
    for rel, what in watched.items():
        path = HERE / rel
        if not path.exists():
            failures.append(f"{rel} is gone; this guard needs rewriting.")
            continue
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if pattern.search(line):
                failures.append(
                    f"{rel}:{n} reads the float as `opening_float or 0`, so "
                    f"{what} prints 0.00 for a drawer nobody counted. Say it "
                    f"in words instead.")

    #: And the browser must not do it either.
    api = (SRC / "api.ts").read_text(encoding="utf-8")
    if "export function floatSaid" not in api:
        failures.append(
            "api.ts has no floatSaid, which is the one place that turns an "
            "uncounted float into words. Without it every screen falls back to "
            "money(null), and money(null) is '$0.00'.")

    for rel in ("pages/Shifts.tsx", "pages/ShiftDetail.tsx"):
        text = (SRC / rel).read_text(encoding="utf-8")
        for n, line in enumerate(text.splitlines(), 1):
            if re.search(r"money\(\s*\w+(\.\w+)*\.opening_float\s*\)", line):
                failures.append(
                    f"frontend/src/{rel}:{n} prints the float with money(), "
                    f"which renders an uncounted one as 0.00. Use floatSaid.")


def the_cash_up_says_it_cannot_check() -> None:
    """A drawer with no float counted gets a count and no variance."""
    from app import tenancy                               # noqa: E402
    from app import models as m                           # noqa: E402
    from app.database import Base, job_session            # noqa: E402
    from app.services import cashup as cashup_svc         # noqa: E402

    with job_session() as db:
        Base.metadata.create_all(bind=db.get_bind())
        pharmacy = m.Pharmacy(name="Guard Pharmacy")
        db.add(pharmacy)
        db.commit()
        token = tenancy.set_current_pharmacy(pharmacy.id)
        try:
            who = m.User(username="till", full_name="Till Person",
                         password_hash="x", role="cashier")
            branch = m.Branch(code="ONE", name="Only shop", is_default=True,
                              active=True)
            db.add_all([who, branch])
            db.commit()

            blind = m.Shift(user_id=who.id, status="open", opening_float=None,
                            till_no="1", branch_id=branch.id)
            db.add(blind)
            db.commit()

            if blind.opening_float is not None:
                failures.append(
                    f"a shift opened with no float came back as "
                    f"{blind.opening_float!r}; a column default is filling it in.")

            result = cashup_svc.reconcile(db, blind, {"cash": 40.0})
            if result.get("float_counted") is not False:
                failures.append(
                    "the reconciliation does not report that the float was "
                    "uncounted, so every screen reading it will show a "
                    "variance it has no basis for.")
            if result.get("opening_float") is not None:
                failures.append(
                    f"the reconciliation reports an opening float of "
                    f"{result.get('opening_float')!r} for a drawer nobody "
                    f"counted.")

            cashup_svc.store(blind, result, None, "")
            if blind.variance is not None or blind.expected_cash is not None:
                failures.append(
                    f"the count stored expected={blind.expected_cash!r} and "
                    f"variance={blind.variance!r} against an uncounted float. "
                    f"That figure is the difference from an assumption nobody "
                    f"made, and it is read as a shortage.")
            if not blind.counted_cash:
                failures.append(
                    "the counted cash was not kept. What was in the drawer is "
                    "a real observation and is the one thing that survives "
                    "whatever the float was.")

            # And a drawer that WAS counted still reconciles as it always did.
            seen = m.Shift(user_id=who.id, status="open", opening_float=50.0,
                           till_no="2", branch_id=branch.id)
            db.add(seen)
            db.commit()
            ok = cashup_svc.reconcile(db, seen, {"cash": 90.0})
            cashup_svc.store(seen, ok, None, "")
            if seen.variance is None or seen.expected_cash is None:
                failures.append(
                    "a drawer whose float WAS counted came back without a "
                    "variance, so the honest case has broken the ordinary one.")
        finally:
            tenancy.reset_current_pharmacy(token)


def no_column_fills_it_in_for_us() -> None:
    """The two figures that make a verdict have no default.

    This is where the whole thing nearly got away. `opening_float` was made
    nullable, the cash-up was taught to write None, the screens were taught to
    say it in words - and a freshly opened drawer still read "expected $0.00,
    out by $0.00", because `expected_cash` and `variance` carried
    `default=0.0` at the column. The row said the drawer had been counted and
    found exactly right before a single sale had gone through it.

    A default on these two is not a convenience; it is a verdict nobody
    reached, written by the database.
    """
    from app import models                                    # noqa: E402

    for name in ("expected_cash", "variance"):
        column = models.Shift.__table__.c[name]
        if column.nullable is not True:
            failures.append(
                f"shifts.{name} is NOT NULL, so a drawer that has not been "
                f"counted has to carry a figure, and any figure there reads as "
                f"a verdict somebody reached.")
        if column.default is not None or column.server_default is not None:
            failures.append(
                f"shifts.{name} has a column default. A drawer gets that "
                f"figure the moment it opens, before anybody has counted "
                f"anything, and 0.00 in both of these is exactly what a "
                f"drawer counted and found correct looks like.")


def the_sheet_in_the_book_does_not_claim_it_balanced() -> None:
    """The Z read's own sentence, on a drawer with no float counted.

    The X and Z read is the sheet that goes in the book and the thing a
    dispute is argued from months later. Its one-line summary fell through to
    an `else` and printed "The drawer counted to exactly what was expected"
    for a drawer whose opening balance nobody had ever established.
    """
    from app.services import till_report                      # noqa: E402

    says = till_report._says({
        "kind": "z", "status": "closed",
        "books": [{"currency": "USD", "tendered": 180.0, "sales": 9, "owed": 0.0}],
        "counted": 220.0, "expected": None, "variance": None,
        "voided": {"count": 0, "value": 0.0},
    })
    if "exactly what was expected" in says:
        failures.append(
            "the Z read says the drawer counted to exactly what was expected, "
            "for a run whose float was never counted. That sheet goes in the "
            "book and is what a dispute is argued from; it has to say it "
            "cannot be checked.")
    if "cannot be checked" not in says:
        failures.append(
            f"the Z read does not say the drawer cannot be checked where the "
            f"float was never counted. It said: {says!r}")

    # And the same drawer, counted, still gets its verdict.
    ok = till_report._says({
        "kind": "z", "status": "closed",
        "books": [{"currency": "USD", "tendered": 180.0, "sales": 9, "owed": 0.0}],
        "counted": 220.0, "expected": 230.0, "variance": -10.0,
        "voided": {"count": 0, "value": 0.0},
    })
    if "short by" not in ok:
        failures.append(
            f"a drawer that WAS counted no longer reports its shortage. The "
            f"honest case has broken the ordinary one. It said: {ok!r}")


def main() -> int:
    nothing_is_pre_filled()
    the_server_keeps_the_difference()
    no_column_fills_it_in_for_us()
    nothing_downstream_invents_one()
    try:
        the_sheet_in_the_book_does_not_claim_it_balanced()
    except Exception as exc:           # noqa: BLE001 - reported, not raised
        failures.append(
            f"the Z read's sentence could not be exercised: "
            f"{type(exc).__name__}: {exc}")
    try:
        the_cash_up_says_it_cannot_check()
    except Exception as exc:           # noqa: BLE001 - reported, not raised
        failures.append(
            f"the cash-up could not be exercised: {type(exc).__name__}: {exc}")

    if failures:
        print("\n".join(f"  - {f}" for f in failures))
        print(f"\n{len(failures)} problem(s).")
        return 1

    print("A float is counted or admitted: nothing is pre-filled, both answers "
          "are offered, and a drawer nobody counted gets its count and no "
          "variance.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
