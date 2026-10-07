"""One dispenser's wording reaches their label and nobody else's.

WHY THIS NEEDS A GUARD

A dispensary's shorthand is inherited from wherever somebody trained, so two
dispensers at one counter will disagree about what `bd` should print and both
are right about their own habit. That is the whole reason this is scoped rather
than global, and it is worth exactly nothing if the scoping leaks.

Two ways it can leak, and both have already happened here.

THE NULL TRAP, which this was first written with. The lookup asked for
`user_id IN (:me, NULL)` to mean "mine, or everybody's". SQL does not compare
anything to NULL with `=`, so `IN (1, NULL)` matches the row with 1 and never
the NULL rows — the pharmacy-wide override, which is the entire point of an
administrator being able to set one, was silently excluded from every lookup.
It looked like it worked, because the narrowest scope was the one being tested.

THE DECORATION TRAP. `/dosage-abbreviations/mine` can list a changed code
perfectly while `sig.expand` still renders the installed wording, because they
are different functions reading the same table two ways. A dispenser would
change `bd`, see it listed as changed, and watch the old sentence come out on
the label. That is worse than not having the feature.

WHAT THIS CHECKS

On a planted database, not on whatever is in the real one:

  * the narrowest scope wins, through all four levels;
  * a colleague at the same counter is unaffected by my wording;
  * the same person at another branch is unaffected by a branch wording;
  * reverting falls back one level rather than all the way to installed;
  * and the override reaches `expand`, which is the sentence that prints.

Run: python qa/a-personal-code-stays-personal.py [--plant]
"""
from __future__ import annotations

import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from sqlalchemy import create_engine                           # noqa: E402
from sqlalchemy.orm import sessionmaker                        # noqa: E402

from app.models import Base, DosageAbbreviation                # noqa: E402
from app.services import sig                                   # noqa: E402

ME, COLLEAGUE = 1, 2
HERE, OTHER_BRANCH = 7, 9


def main() -> int:
    plant = "--plant" in sys.argv
    path = os.path.join(tempfile.gettempdir(), "codes-guard.db")
    if os.path.exists(path):
        os.remove(path)
    engine = create_engine("sqlite:///" + path)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    db.add(DosageAbbreviation(code="bd", expansion="twice a day",
                              category="frequency", active=True))
    db.commit()

    original = sig.book_for
    if plant:
        # THE FAULT AS IT WAS: `IN (:me, NULL)`, which never matches the NULL
        # rows, so every override wider than the narrowest one disappears.
        from sqlalchemy import or_  # noqa: F401  (kept for symmetry)
        from app.models import DosageAbbreviationOverride as O

        def leaky(db, *, user_id=None, branch_id=None):
            book = {}
            rows = (db.query(O)
                    .filter(O.user_id.in_([user_id, None]) if user_id
                            else O.user_id.is_(None))
                    .filter(O.branch_id.in_([branch_id, None]) if branch_id
                            else O.branch_id.is_(None))
                    .all())
            order = {s: i for i, s in enumerate(reversed(sig.SCOPES))}
            for row in sorted(rows, key=lambda r: order.get(
                    sig._scope_of(r), 0)):
                book[row.code.lower()] = {
                    "code": row.code, "expansion": row.expansion,
                    "meaning": "", "category": "", "caution": "",
                    "hidden": bool(row.hidden), "scope": sig._scope_of(row)}
            return book
        sig.book_for = leaky

    def wording(user_id, branch_id):
        got = sig.book_for(db, user_id=user_id, branch_id=branch_id)
        return got.get("bd", {}).get("expansion", "twice a day")

    faults = []
    try:
        # ---- each level in turn, widest written first -------------------
        for scope, (u, b), said in [
            ("this pharmacy", (None, None), "TWICE A DAY (pharmacy)"),
            ("this branch", (None, HERE), "twice daily (branch)"),
            ("mine", (ME, None), "two times a day (mine)"),
        ]:
            sig.set_override(db, "bd", user_id=u, branch_id=b, expansion=said)
            db.commit()
            if wording(ME, HERE) != said:
                faults.append(
                    f"with an override set for {scope}, my book still says "
                    f"\"{wording(ME, HERE)}\" instead of \"{said}\". A scope "
                    f"that is written and never read is a setting that lies "
                    f"to whoever set it")

        # ---- and the narrowest wins over all of them ---------------------
        sig.set_override(db, "bd", user_id=ME, branch_id=HERE,
                         expansion="MORNING AND NIGHT")
        db.commit()
        if wording(ME, HERE) != "MORNING AND NIGHT":
            faults.append("my own wording at my own counter did not win, so "
                          "the narrowest override is not the one that answers")

        # ---- nobody else is touched -------------------------------------
        if wording(COLLEAGUE, HERE) == "MORNING AND NIGHT":
            faults.append(
                "a colleague at the same counter is seeing MY wording. Two "
                "dispensers disagreeing about `bd` is the reason this is "
                "scoped at all")
        if wording(ME, OTHER_BRANCH) == "twice daily (branch)":
            faults.append("a wording set for one branch followed me to "
                          "another one")

        # ---- reverting falls back one level, not all the way -------------
        sig.revert(db, "bd", user_id=ME, branch_id=HERE)
        db.commit()
        if wording(ME, HERE) != "two times a day (mine)":
            faults.append(
                f"after putting back just my counter's wording the book says "
                f"\"{wording(ME, HERE)}\", not my own wider one. Reverting one "
                f"level must not discard the others")

        # ---- and it reaches the sentence that actually prints ------------
        if not plant:
            printed = sig.expand(db, "t1 bd pc", user_id=ME, branch_id=HERE)
            if "two times a day" not in printed:
                faults.append(
                    f"the label renders \"{printed}\", which is not my "
                    f"wording. A code listed as changed that still prints the "
                    f"installed sentence makes the whole screen decoration")
    finally:
        sig.book_for = original

    if plant:
        if faults:
            print("ok  planted fault caught: an override wider than the "
                  "narrowest one vanished, which is what `IN (:me, NULL)` "
                  "does to a NULL row")
            return 0
        print("FAIL  the NULL-matching fault went unreported")
        return 1

    if not faults:
        print("ok  every scope is read, the narrowest wins, nobody else is "
              "affected, and the wording reaches the printed sentence")
        return 0

    print(f"\nFAIL  {len(faults)} fault(s) in the code book's scoping\n")
    for line in faults:
        print("  " + line)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
