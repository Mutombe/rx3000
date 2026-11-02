"""Every row that belongs to a place records which place, or says why not.

WHY THIS GUARD EXISTS AND WHY IT IS STRICT

A pharmacy group reads its figures per shop or it does not read them at all.
A sale with no branch on it is not untidy - it is unattributable: it lands in
every branch's takings and reconciles against none of them, and nothing on any
screen looks wrong. One such table is a discrepancy somebody chases for a
quarter. A hundred pharmacies of twenty branches is two thousand places for
that to be true at once.

Two tables were written that way for the whole life of the product. The till
built its `Sale` without a branch, although the column's own comment says it
drives the branch takings and the branch VAT return. `open_shift` built its
`Shift` without one, which is the failure `branches.ensure_backfilled` already
records having repaired for a hundred and two shifts without the cause ever
being fixed. In both cases the next boot swept the nulls to the DEFAULT
branch, so the shop that sold it could not afterwards be told from the shop
that did not.

WHAT IT CHECKS, AND WHY EACH

  1. Nothing carries `branch_id` without a decision. Every model with the
     column is either governed by the filter or named here as deliberately
     outside it, with the reason. A new table cannot join quietly - which is
     the whole point at twenty branches, because the table that leaks looks
     exactly like the table that does not.

  2. The scoped list names real models. A typo in `branch_scoped_models` is
     silent: the name simply does not resolve and the table is unscoped.

  3. The screens that create a row where the branch is knowable pass it. The
     session's stamp is the net, not the plan.

  4. The stamp itself, exercised: one branch, several branches, and a request
     scoped to exactly one.
"""
import os
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

HERE = Path(__file__).resolve().parent.parent
BACKEND = HERE / "backend"
SCRATCH = Path(os.environ.get("TEMP", ".")) / "qa-branch-stamp.sqlite"

# BEFORE the app is imported, or it binds the real database.
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = "sqlite:///" + str(SCRATCH)
sys.path.insert(0, str(BACKEND))

from app import branch_scope                      # noqa: E402
from app import tenancy                           # noqa: E402
from app.database import Base, job_session        # noqa: E402
from app import models as m                       # noqa: E402

#: Tables that carry `branch_id` and are deliberately NOT governed by the
#: filter. Each needs a reason, because "it was never added" and "it must not
#: be added" look identical from outside.
OUTSIDE_THE_FILTER: dict[str, str] = {
    "User": "scoping it would filter the query that finds somebody by "
            "username, and a login that returns nothing is a login that fails",
    "UserBranch": "this is the table the scope is computed FROM, so filtering "
                  "it by the scope it produces would be circular",
    "UserPermission": "its branch_id means 'this grant applies at that shop', "
                      "a different meaning of the same column name",
    "BranchStockLevel": "a per-branch override of a group reorder level; head "
                        "office sets these for shops it is not standing in",
    "GoodsReceipt": "records the branch the goods arrived at; a buyer at head "
                    "office receipts against a shop they are not in",
    "SupplierReturn": "the same, outwards: raised centrally against the shop "
                      "the stock is leaving",
    "StockAlert": "written by the overnight sweep, which runs in no branch and "
                  "must be able to write one for every shop",
    "ScanEvent": "a scanner's own trail, read by the pairing screen while it "
                 "is being set up and before a branch is settled",
    "ScannerLink": "the pairing itself, for the same reason",
    "DosageAbbreviationOverride": "a wording preference, not a thing that "
                                  "happened in a place",
}

#: Screens that create a row whose branch is knowable at the moment of
#: writing, and the call that must appear there.
MUST_STAMP = {
    "backend/app/routers/pos_router.py": ("Sale(", "branch_id=_till_branch"),
    "backend/app/routers/shifts_router.py": ("Shift(", "branch_id=branch_id"),
    "backend/app/routers/dispensing_extras_router.py":
        ("PriceOverride(", "branch_id=branches.standing_branch"),
    # Written in a worker thread where the session's stamp deliberately does
    # not reach: see branch_scope.SCOPED_NOT_STAMPED. If this line goes, every
    # audit row loses its shop and the only sign is a report that is quietly
    # group-wide.
    "backend/app/audit.py": ("AuditLog(", "branch_id=branch_id"),
}

failures: list[str] = []


def classification() -> None:
    """Nothing carries a branch without somebody having decided what it means.

    THREE BUCKETS, NOT TWO, because recording where something happened and
    hiding it from another shop are different decisions. A consent given at
    one branch is stamped with that branch and must still be visible at every
    other, or the patient is asked for it twice.
    """
    scoped = {c.__name__ for c in branch_scope.branch_scoped_models()}
    stamped = {c.__name__ for c in branch_scope.branch_stamped_models()}
    stamp_only = stamped - scoped
    carries = {mp.class_.__name__ for mp in Base.registry.mappers
               if hasattr(mp.class_, "branch_id")}

    for name in sorted(set(branch_scope.STAMPED_NOT_SCOPED) - carries):
        failures.append(
            f"STAMPED_NOT_SCOPED names {name!r}, which has no branch_id, so "
            f"nothing is stamped on it and the entry reads as though "
            f"something is.")

    for name in sorted(set(branch_scope.SCOPED_NOT_STAMPED) - scoped):
        failures.append(
            f"SCOPED_NOT_STAMPED names {name!r}, which is not filtered by "
            f"shop either - so it is simply not stamped, and the entry reads "
            f"as a decision rather than an omission.")

    for name in sorted(set(branch_scope.SCOPED_NOT_STAMPED) & set(stamp_only)):
        failures.append(
            f"{name} is both stamped-not-scoped and scoped-not-stamped.")

    for name in sorted(stamp_only & set(OUTSIDE_THE_FILTER)):
        failures.append(
            f"{name} is stamped and also excused from carrying a branch at "
            f"all. Pick one.")

    # Classified means: filtered by shop, stamped by the session, or
    # stamped by its own writer. Anything else is undecided.
    classified = scoped | stamped | set(OUTSIDE_THE_FILTER)
    for name in sorted(carries - classified):
        failures.append(
            f"{name} carries branch_id and nobody has said what that means. "
            f"Either add it to branch_scope.branch_scoped_models, or name it "
            f"in OUTSIDE_THE_FILTER in this guard with the reason.")

    for name in sorted((scoped | stamped) - carries):
        failures.append(
            f"branch_scoped_models names {name!r}, which either does not exist "
            f"or has no branch_id. A name that does not resolve is silent: the "
            f"table is simply left unscoped.")

    for name in sorted(set(OUTSIDE_THE_FILTER) - carries):
        failures.append(
            f"this guard excuses {name!r}, which no longer carries branch_id. "
            f"Drop the entry so the list stays readable.")

    for name in sorted(scoped & set(OUTSIDE_THE_FILTER)):
        failures.append(
            f"{name} is both scoped and excused. One of the two is wrong and "
            f"the filter will win, quietly.")


def screens_that_stamp() -> None:
    """The net is the stamp; the plan is the screen saying which shop."""
    for relative, (builds, wants) in MUST_STAMP.items():
        path = HERE / relative
        if not path.exists():
            failures.append(f"{relative} is gone; this guard needs rewriting.")
            continue
        text = path.read_text(encoding="utf-8")
        if builds not in text:
            failures.append(
                f"{relative} no longer builds {builds[:-1]}; if it moved, point "
                f"this guard at where it went.")
            continue
        if wants not in text:
            failures.append(
                f"{relative} builds {builds[:-1]} without {wants}. A row "
                f"written there belongs to no shop unless the session's stamp "
                f"happens to be able to guess, which it cannot for anybody "
                f"covering two branches.")


def the_stamp_itself() -> None:
    """One branch, several, and a request that names one."""
    with job_session() as db:
        Base.metadata.create_all(bind=db.get_bind())
        pharmacy = m.Pharmacy(name="Guard Pharmacy")
        db.add(pharmacy)
        db.commit()
        token = tenancy.set_current_pharmacy(pharmacy.id)
        try:
            first = m.Branch(code="ONE", name="Only shop", is_default=True,
                             active=True)
            db.add(first)
            db.commit()

            # 1. One branch, nothing in force: stamped anyway. This is every
            #    single-shop pharmacy and every new tenant's first morning.
            sale = m.Sale(sale_number="GUARD-1")
            db.add(sale)
            db.commit()
            if sale.branch_id != first.id:
                failures.append(
                    f"a sale written at a pharmacy with ONE branch was left "
                    f"with branch_id={sale.branch_id!r}. A shop that never "
                    f"places anybody must still have its own takings.")

            # 2. A second shop, and now the answer is a real question.
            second = m.Branch(code="TWO", name="Second shop", active=True)
            db.add(second)
            db.commit()
            loose = m.Sale(sale_number="GUARD-2")
            db.add(loose)
            db.commit()
            if loose.branch_id is not None:
                failures.append(
                    f"a sale written with TWO branches and nothing in force "
                    f"was stamped {loose.branch_id!r}. Guessing is how a sale "
                    f"lands in the wrong shop's figures; it must be left for "
                    f"the screen to answer and named in the log.")

            # 3. A request scoped to exactly one shop stamps to that shop.
            scope = branch_scope.set_visible_branches(frozenset({second.id}))
            try:
                placed = m.Sale(sale_number="GUARD-3")
                db.add(placed)
                db.commit()
                if placed.branch_id != second.id:
                    failures.append(
                        f"a sale written while the request was scoped to shop "
                        f"{second.id} was stamped {placed.branch_id!r}.")
            finally:
                branch_scope.reset_visible_branches(scope)

            # 4. A branch the caller set is never second-guessed.
            said = m.Sale(sale_number="GUARD-4", branch_id=first.id)
            db.add(said)
            db.commit()
            if said.branch_id != first.id:
                failures.append(
                    "a branch the caller set was overwritten by the stamp.")
        finally:
            tenancy.reset_current_pharmacy(token)


def main() -> int:
    classification()
    screens_that_stamp()
    try:
        the_stamp_itself()
    except Exception as exc:           # noqa: BLE001 - reported, not raised
        failures.append(
            f"the stamp could not be exercised: {type(exc).__name__}: {exc}")

    if failures:
        print("\n".join(f"  - {f}" for f in failures))
        print(f"\n{len(failures)} problem(s).")
        return 1

    scoped = {c.__name__ for c in branch_scope.branch_scoped_models()}
    stamped = {c.__name__ for c in branch_scope.branch_stamped_models()}
    print(f"Every row that belongs to a place records which place. "
          f"{len(scoped)} table(s) filtered by shop, "
          f"{len(stamped - scoped)} stamped without being hidden, "
          f"{len(scoped - stamped)} filtered but stamped by their own writer, "
          f"{len(OUTSIDE_THE_FILTER)} deliberately outside, "
          f"{len(MUST_STAMP)} screen(s) naming the shop themselves.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
