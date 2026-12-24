"""A dispensing label names the counter that handed the medicine over.

THE THIRD TIME THIS EXACT FAULT HAS BEEN FOUND, which is why the guard
checks the RULE and not one screen.

`default_branch` is the row flagged `is_default` - at this group, Central
Avenue - and reaching for it when nobody has said otherwise has now broken
three things in turn: stock takes were opened over Central Avenue by people
standing in Chinamano; a till at Kwekwe asked Central Avenue's shelves and
told a pharmacist holding 120 capsules there were none; and a label printed
at Kwekwe came out reading "Care Xpress Central Ave", 57 Central Avenue,
Harare, with Central Avenue's telephone number and [CX-CEN] stamped on it.

The label is the worst of the three. A patient takes the box home, something
goes wrong, and they ring the number on it - reaching a shop 200km from the
one that served them, which has no record of the dispensing and no idea who
they are.

So this does not test a label. It tests that NOTHING in the codebase still
reaches for `default_branch` as its first answer to "which shop is this",
on any path that writes a record or prints a document. `standing_at` falls
back to the default itself, so a single-shop pharmacy is unaffected and the
nine-in-ten case still works.
"""
import io
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
BACKEND = HERE.parent / "backend" / "app"
PLANT = "--plant" in sys.argv

#: Where reaching for the default IS the right answer.
ALLOWED = {
    # The resolver's own last resort, which is the whole point of it.
    "services/branches.py",
    # A stock take refuses rather than guesses, and says so to the caller.
    "routers/stocktake_router.py",
    # "One branch exists from the moment anyone asks" - a single-shop
    # pharmacy seeing an empty branch list would wonder what it did wrong.
    # There is no user to stand anywhere in that answer.
    "routers/branches_router.py",
    # Seeding a tenant that has no people in it yet.
    "realseed.py",
}

#: Files that only ever READ a name for a report heading, never file a row
#: or print a document against it.
READS_ONLY = {
    "routers/reports_router.py",
    "services/export_name.py",
    "services/assistant_data.py",
    # A heading on a report, never a row and never a sticker. Worth
    # revisiting, but a wrong word above a table is not a patient ringing
    # the wrong shop.
    "services/reports/engine.py",
    "routers/dispensing_extras_router.py",
}

PATTERN = re.compile(r"default_branch\(db\)")


def offenders() -> list[tuple[str, int, str]]:
    found = []
    for path in sorted(BACKEND.rglob("*.py")):
        rel = path.relative_to(BACKEND).as_posix()
        if rel in ALLOWED or rel in READS_ONLY:
            continue
        text = io.open(path, encoding="utf-8", newline="").read()
        lines = text.splitlines()
        for n, line in enumerate(lines, 1):
            if not PATTERN.search(line) or line.lstrip().startswith("#"):
                continue
            # `standing_at(...) or default_branch(...)` is the correct shape:
            # the person is asked first. THE PREVIOUS LINE COUNTS TOO - the
            # expression is often wrapped, as in
            #     shelf = (_branches.branch_of(db, stock_user)
            #              or _branches.default_branch(db).id)
            # and reading only the line the call sits on reported four of
            # those as faults. A guard that cries wolf is one nobody runs.
            window = " ".join(lines[max(0, n - 3):n])
            before = window.split("default_branch")[0]
            if any(ok in before for ok in
                   ("standing_at", "standing_branch", "branch_of")):
                continue
            found.append((rel, n, line.strip()))
    return found


def main() -> int:
    target = BACKEND / "routers" / "prescriptions_router.py"
    restore = None
    if PLANT:
        original = io.open(target, encoding="utf-8", newline="").read()
        restore = original
        io.open(target, "w", encoding="utf-8", newline="").write(
            original.replace(
                "branch = db.get(Branch, branches.standing_at(db, user))",
                "branch = branches.default_branch(db)", 1))
    try:
        bad = offenders()
    finally:
        if restore is not None:
            io.open(target, "w", encoding="utf-8", newline="").write(restore)

    if PLANT:
        if bad:
            print("  plant caught: a label falling back to the default shop.")
            for rel, n, line in bad[:3]:
                print(f"    {rel}:{n}  {line[:66]}")
            return 0
        print("  PLANT NOT CAUGHT.")
        return 1

    if bad:
        print(f"  {len(bad)} PLACE(S) STILL ASK FOR THE DEFAULT SHOP FIRST\n")
        for rel, n, line in bad:
            print(f"    {rel}:{n}")
            print(f"      {line[:72]}")
        print("\n  Ask `branches.standing_at(db, user)` instead. It tries the")
        print("  branch the request names, the one shop the person's scope")
        print("  comes to, where they are placed, the only branch there is -")
        print("  and `default_branch` last, so a single-shop pharmacy is")
        print("  unaffected. A document naming the wrong shop sends a patient")
        print("  to a counter that has never heard of them.")
        return 1
    print("  ok: nothing reaches for the default shop as its first answer")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
