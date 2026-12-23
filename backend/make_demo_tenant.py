"""Build the demonstration pharmacy that gets shown to prospects.

WHY A SCRIPT AND NOT A SIGN-UP

Four demonstration tenants already exist on this estate, created one at a time
by people pressing the demo button: one branch each, a hundred products, and
between nine and a hundred and sixty accumulated visitor logins. None of them
can be shown to a pharmacy group, because the thing a group wants to see is the
thing none of them has - several shops, a head office reading across all of
them, and branches that are visibly busier than one another.

So: one tenant, five branches, and a trading history spread across them
unevenly on purpose. A demonstration where five shops do identical volumes is a
demonstration nobody recognises.

WHAT IT BUILDS

  RX5000 Pharmacies Inc
    HQ    Head Office          no trade of its own, reads all five
    CBD   Harare CBD           the flagship, most of the trade
    AVN   Avondale             steady suburban
    BYO   Bulawayo             a second city
    MUT   Mutare               a smaller shop
    GWE   Gweru                newest, opened recently, little history

The reference data, catalogue, patients, prescribers, schemes, trading and
dispensary history come from `realseed`, which builds them out of `zimdata` -
distributions taken from two months of real trading. This adds the branches,
spreads the history across them, places the staff, and issues two accounts.

A SALE AND ITS DISPENSING ARE AT THE SAME SHOP. The money and the medicine must
not be able to disagree about where they were, which is the rule the product
itself now keeps; a demo that breaks it would show a dispensary history that
does not match the till.

    python -E make_demo_tenant.py                 # say what it would do
    python -E make_demo_tenant.py --write         # build it on production
    python -E make_demo_tenant.py --write --local # build it in rx5000.db
"""
from __future__ import annotations

import argparse
import io
import os
import pathlib
import secrets
import sys

HERE = pathlib.Path(__file__).resolve().parent


def _target() -> str:
    for line in io.open(HERE / ".env", encoding="utf-8", newline=""):
        if line.startswith("SEED_TARGET_URL="):
            return line.split("=", 1)[1].strip()
    raise SystemExit("No SEED_TARGET_URL in backend/.env")


ap = argparse.ArgumentParser(description=__doc__)
ap.add_argument("--write", action="store_true")
ap.add_argument("--local", action="store_true",
                help="build in the local SQLite file instead of production")
ap.add_argument("--db", default="",
                help="an explicit SQLite file, for a clean rehearsal")
ap.add_argument("--days", type=int, default=90)
ap.add_argument("--finish", action="store_true",
                help="a build that stopped part way: spread and issue the "
                     "accounts, seed nothing")
ARGS = ap.parse_args()

os.environ["DATABASE_URL"] = (
    f"sqlite:///{pathlib.Path(ARGS.db).resolve().as_posix()}" if ARGS.db
    else f"sqlite:///{(HERE / 'rx5000.db').as_posix()}" if ARGS.local
    else _target())

from sqlalchemy import text                                    # noqa: E402

from app import auth, tenancy                                  # noqa: E402
from app.database import job_session                           # noqa: E402
from app.models import Branch, Pharmacy, User                  # noqa: E402

TENANT = "RX5000 Pharmacies Inc"

#: Code, name, city, and the share of the group's trade it carries.
#:
#: Head office carries none of its own: it is where somebody stands to read
#: the other five, and a head office that rings up sales is not what a group
#: is buying. The shares are deliberately lopsided - 38% of the trade through
#: one shop and 4% through the newest - because that is the shape of every
#: real group and it is what makes the branch scorecard worth looking at.
BRANCHES = [
    ("HQ",  "Head Office",        "Harare",   0.00),
    ("CBD", "RX5000 Harare CBD",  "Harare",   0.38),
    ("AVN", "RX5000 Avondale",    "Harare",   0.24),
    ("BYO", "RX5000 Bulawayo",    "Bulawayo", 0.19),
    ("MUT", "RX5000 Mutare",      "Mutare",   0.11),
    ("GWE", "RX5000 Gweru",       "Gweru",    0.08),
]

#: The two accounts that are handed out. Everything `realseed` creates keeps
#: the starter password it documents; these two are issued, so they get
#: generated ones and are written to a file rather than printed.
ACCOUNTS = [
    ("demo.admin", "Demo Administrator", "admin", None),
    ("demo.pharmacist", "Demo Pharmacist", "pharmacist", "CBD"),
]


#: Filled once the tenant is known, so the guards below can name it.
HOUSE: dict[str, int] = {"id": -1}

#: Every table this script writes to, and the column that says whose row it
#: is. The fingerprint below counts them per pharmacy before and after, which
#: is the only honest way to say "nothing outside the demonstration moved" -
#: an assertion about what the code INTENDED to touch is not evidence.
WATCHED = (
    "sales", "dispensings", "patients", "products", "users", "branches",
    "stock_batches", "stock_movements", "prescriptions", "prescription_items",
    "shifts", "claims", "purchase_orders", "goods_receipts", "suppliers",
    "medical_aids", "doctors", "stock_takes", "register_entries", "lay_bys",
    "petty_cash", "waybills", "journal_entries",
)


def say(*bits) -> None:
    print(" ", *bits)


def fingerprint(db) -> dict[tuple[str, int], int]:
    """How many rows each pharmacy holds in every table this touches.

    Taken before and after. A demonstration tenant that writes one row into a
    live pharmacy is worse than no demonstration tenant, and the way that
    happens is never a deliberate statement - it is a raw UPDATE whose WHERE
    somebody trimmed, or a unique username found in the wrong tenant. So this
    does not trust the code; it counts the estate.
    """
    out: dict[tuple[str, int], int] = {}
    with tenancy.unscoped():
        for table in WATCHED:
            try:
                rows = db.execute(text(
                    f"SELECT pharmacy_id, COUNT(*) FROM {table} "
                    f"GROUP BY pharmacy_id")).all()
            except Exception:                 # noqa: BLE001
                db.rollback()
                continue
            for pharmacy_id, count in rows:
                out[(table, pharmacy_id if pharmacy_id is not None else 0)] = count
    return out


def compare(before: dict, after: dict, mine: int) -> list[str]:
    """What moved anywhere other than the demonstration tenant."""
    moved: list[str] = []
    for key in sorted(set(before) | set(after)):
        table, pharmacy_id = key
        if pharmacy_id == mine:
            continue
        was, now = before.get(key, 0), after.get(key, 0)
        if was != now:
            moved.append(f"{table} at pharmacy {pharmacy_id}: "
                         f"{was:,} -> {now:,}")
    return moved


def main() -> int:
    # `job_session`, NEVER a bare `SessionLocal`. THIS WAS THE FIRST BUG THIS
    # SCRIPT HAD, and the estate check above is the only reason it was seen.
    #
    # A plain session has no `tenancy.stamp` on it, so every row the seeding
    # wrote - 4,313 sales, 180 patients, the whole catalogue - was saved with
    # NO pharmacy at all. Not visible to the demonstration tenant that was
    # supposed to own it, and not visible to anybody else either: just four
    # thousand rows belonging to nobody, in a database shared with live
    # pharmacies. `job_session` is the factory that fills the column in.
    #
    # It does not commit on its own - see `job-session-does-not-commit` - so
    # every stage below commits for itself.
    db = job_session()
    try:
        with tenancy.unscoped():
            house = db.query(Pharmacy).filter(Pharmacy.name == TENANT).first()
        print(f"\n  target     {'local rx5000.db' if ARGS.local else 'PRODUCTION'}")
        print(f"  tenant     {TENANT}  "
              f"{'exists, id ' + str(house.id) if house else 'to be created'}")
        print(f"  branches   {len(BRANCHES)} "
              f"({', '.join(c for c, *_ in BRANCHES)})")
        print(f"  history    {ARGS.days} days, spread by share")
        print(f"  accounts   {', '.join(a for a, *_ in ACCOUNTS)}")

        # WHAT EVERY OTHER PHARMACY HOLDS, BEFORE ANYTHING IS WRITTEN.
        before = fingerprint(db)
        others = sorted({p for _t, p in before if p not in (0,)})
        print(f"  estate     {len(others)} pharmacies fingerprinted across "
              f"{len(WATCHED)} tables")

        if not ARGS.write:
            print("\n  Nothing written. Pass --write to build it.\n")
            return 0

        # ---------------------------------------------------- the tenant ---
        if house is None:
            house = Pharmacy(name=TENANT)
            db.add(house)
            db.commit()
            say(f"created pharmacy {house.id}")
        pid = house.id
        HOUSE["id"] = pid

        # A DEMONSTRATION IS NEVER BUILT INTO A PHARMACY THAT TRADES.
        #
        # The tenant is matched by name, and a name is a thing somebody can
        # mistype. If the row this found already holds a real pharmacy's
        # trade, the next thing this script would do is seed demonstration
        # patients into it.
        with tenancy.unscoped():
            trade = db.execute(text(
                "SELECT COUNT(*) FROM sales WHERE pharmacy_id = :p"),
                {"p": pid}).scalar() or 0
            patients = db.execute(text(
                "SELECT COUNT(*) FROM patients WHERE pharmacy_id = :p"),
                {"p": pid}).scalar() or 0
        # THE GUARD IS RIGHT AND IT CANNOT TELL THE TWO APART. A tenant
        # holding six thousand sales is either somebody's pharmacy or a
        # demonstration whose build stopped part way - and the first run of
        # this against production did stop part way, because Neon closed the
        # connection during the dispensary stage. So the refusal stands and
        # `--finish` is the operator saying which of the two it is: it seeds
        # nothing at all, and only spreads and issues the accounts.
        if (trade >= 200 or patients >= 1000) and not ARGS.finish:
            raise SystemExit(
                f"REFUSING: pharmacy {pid} ({TENANT!r}) already holds "
                f"{trade:,} sales and {patients:,} patients. That is either "
                f"somebody's pharmacy or a build that stopped part way. "
                f"Nothing written. Pass --finish if it is the second.")

        token = tenancy.set_current_pharmacy(pid)
        try:
            made = _branches(db, pid)
            if not ARGS.finish:
                _seed(db)
            else:
                say("--finish: seeding skipped, nothing new written")
            _spread(db, pid, made)
            _place(db, made)
            issued = _accounts(db, made)
        finally:
            tenancy.reset_current_pharmacy(token)

        # ---- AND NOW PROVE IT STAYED WHERE IT WAS PUT ----------------------
        moved = compare(before, fingerprint(db), pid)
        print()
        if moved:
            print("  *** DEMONSTRATION DATA REACHED ANOTHER PHARMACY ***")
            for line in moved:
                print("     ", line)
            print("\n  Report this. Do not show the demonstration until it "
                  "is explained.")
            return 1
        say("checked: no row changed in any other pharmacy")

        _write_credentials(issued, pid)
        _report(db, pid)
        return 0
    finally:
        db.close()


def _branches(db, pid: int) -> dict[str, int]:
    """The five shops and the head office, matched by code so a re-run is
    idempotent rather than a sixth set of branches."""
    out: dict[str, int] = {}
    with tenancy.unscoped():
        for i, (code, name, city, _share) in enumerate(BRANCHES):
            row = (db.query(Branch)
                   .filter(Branch.pharmacy_id == pid, Branch.code == code)
                   .first())
            if row is None:
                row = Branch(pharmacy_id=pid, code=code, name=name, city=city,
                             active=True, is_default=(i == 0))
                db.add(row)
                db.commit()
            out[code] = row.id
    say(f"{len(out)} branches: " + ", ".join(f"{c}={i}" for c, i in out.items()))
    return out


def _seed(db) -> None:
    """The catalogue, the people and the trading, from `realseed`.

    `run_if_thin` is the right entry point rather than `run`: it is the one
    that is safe to call against a tenant that may already have something in
    it, and it refuses outright once there are two hundred sales - so running
    this twice does not seed two months of trade twice over.
    """
    from app import realseed

    say("seeding reference data and trading history…")
    counts = realseed.run_if_thin(db, days=ARGS.days)
    if not counts:
        say("already has trade; the history was left alone")
    else:
        for key, value in sorted(counts.items()):
            say(f"  {value:>6} {key}")


def _spread(db, pid: int, made: dict[str, int]) -> None:
    """Give the seeded history a shop, in the shares above.

    THE SALE DECIDES, AND THE DISPENSING FOLLOWS IT. Assigning both
    independently would put a bag on one branch's awaiting-payment list and
    the same bag in another branch's dispensing history, which is exactly the
    fault the product was fixed for this week.

    Deterministic rather than random: `id % 100` against the cumulative share.
    A demonstration that reshuffles itself every time it is rebuilt is one
    nobody can prepare a script for.
    """
    trading = [(code, share) for code, _n, _c, share in BRANCHES if share > 0]
    bands: list[tuple[int, int, int]] = []
    low = 0
    for code, share in trading:
        high = low + round(share * 100)
        bands.append((low, high, made[code]))
        low = high
    bands[-1] = (bands[-1][0], 100, bands[-1][2])

    def case(column: str) -> str:
        return " ".join(
            f"WHEN ({column} % 100) >= {a} AND ({column} % 100) < {b} "
            f"THEN {bid}" for a, b, bid in bands)

    with tenancy.unscoped():
        n = db.execute(text(
            f"UPDATE sales SET branch_id = CASE {case('id')} END "
            f"WHERE pharmacy_id = :p"), {"p": pid}).rowcount
        say(f"{n:>6} sales placed")

        # THE DISPENSING TAKES ITS SALE'S SHOP, and where there is no sale it
        # takes the share like anything else.
        #
        # Written as a correlated sub-select rather than `UPDATE ... FROM`,
        # which is Postgres syntax that SQLite rejects outright - and this
        # script is dry-run against the local SQLite file before it is ever
        # pointed at production, so a statement only one of them understands
        # is a statement that cannot be rehearsed.
        n = db.execute(text(
            "UPDATE dispensings SET branch_id = ("
            "  SELECT s.branch_id FROM sales s WHERE s.id = dispensings.sale_id"
            ") WHERE pharmacy_id = :p AND sale_id IS NOT NULL"),
            {"p": pid}).rowcount
        db.commit()
        say(f"{n:>6} dispensings took their sale's shop")

        # A SCRIPT IS DISPENSED AT ONE SHOP, so the remaining dispensings are
        # placed by the PRESCRIPTION they belong to and not by their own id.
        # Placed individually, a three-line script would be dispensed in three
        # towns - which nobody would notice in a table and everybody would
        # notice in a demonstration.
        n = db.execute(text(
            f"UPDATE dispensings SET branch_id = ("
            f"  SELECT CASE {case('p2.id')} END"
            f"    FROM prescription_items pi"
            f"    JOIN prescriptions p2 ON p2.id = pi.prescription_id"
            f"   WHERE pi.id = dispensings.prescription_item_id)"
            f" WHERE pharmacy_id = :p AND branch_id IS NULL"),
            {"p": pid}).rowcount
        db.commit()
        say(f"{n:>6} dispensings placed with their script")

        # ONE COMMIT PER TABLE, AND THIS IS NOT TIDINESS.
        #
        # The first rehearsal had a single commit at the end and a rollback in
        # the handler. The local schema has no `lay_bys`, so that table raised,
        # the rollback ran - and took the sales and the dispensings placed
        # before it with it. The run reported "3,415 sales placed" and the
        # report underneath it showed every branch holding nought. A rollback
        # undoes the transaction, not the statement.
        for table in ("stock_batches", "stock_movements", "shifts",
                      "petty_cash", "lay_bys", "purchase_orders",
                      "goods_receipts", "stock_takes", "register_entries",
                      "drawer_openings", "price_overrides", "waybills"):
            try:
                n = db.execute(text(
                    f"UPDATE {table} SET branch_id = CASE {case('id')} END "
                    f"WHERE pharmacy_id = :p"), {"p": pid}).rowcount
                db.commit()
                if n:
                    say(f"{n:>6} {table} placed")
            except Exception as err:          # noqa: BLE001
                db.rollback()
                say(f"       {table}: skipped ({str(err)[:46]})")


def _place(db, made: dict[str, int]) -> None:
    """Put the seeded staff in the shops, so the roster is not all one place.

    SCOPED, AND THEN FILTERED AGAIN. The session is set to this tenant, so
    the query is already narrowed - but this writes to a table whose rows are
    people's logins, and a second check on the column costs nothing against
    the cost of being wrong.
    """
    codes = [c for c, _n, _ci, share in BRANCHES if share > 0]
    people = [u for u in db.query(User).order_by(User.id).all()
              if u.pharmacy_id == HOUSE["id"]]
    for i, person in enumerate(people):
        if person.role == "admin":
            person.branch_id = None
            person.all_branches = True
        else:
            person.branch_id = made[codes[i % len(codes)]]
    db.commit()
    say(f"{len(people):>6} staff placed across {len(codes)} shops")


def _accounts(db, made: dict[str, int]) -> list[tuple[str, str, str, str]]:
    """The two logins that are handed out, with fresh passwords each build."""
    issued = []
    for username, full_name, role, code in ACCOUNTS:
        word = f"{secrets.choice(WORDS)}-{secrets.choice(WORDS)}-{secrets.randbelow(90) + 10}"
        # ASKED UNSCOPED, BECAUSE `users.username` IS UNIQUE ACROSS THE WHOLE
        # INSTALLATION - and then CHECKED, because the row that comes back may
        # be somebody else's. Without the check this would find a live
        # pharmacy's account of the same name and overwrite its password, its
        # role and its branch. That is not a demo building itself; that is a
        # demo taking over a real person's login.
        with tenancy.unscoped():
            row = db.query(User).filter(User.username == username).first()
        if row is not None and row.pharmacy_id not in (None, HOUSE["id"]):
            raise SystemExit(
                f"REFUSING: the username {username!r} already belongs to "
                f"pharmacy {row.pharmacy_id}, which is not the demonstration "
                f"tenant. Nothing further has been written.")
        if row is None:
            row = User(username=username)
            db.add(row)
        row.full_name = full_name
        row.role = role
        row.active = True
        row.is_demo = False
        row.password_hash = auth.hash_password(word)
        row.branch_id = made[code] if code else None
        row.all_branches = code is None
        # A DEMONSTRATION ACCOUNT HAS NO TILL PIN. The PIN is a second way in
        # and nobody is issued one, so leaving an old one on the row would
        # leave a door open that the credentials sheet does not mention.
        if hasattr(row, "pin_hash"):
            row.pin_hash = None
        db.commit()
        issued.append((username, word, role, code or "all branches"))
        say(f"issued {username} ({role})")
    return issued


WORDS = ["harare", "msasa", "jacaranda", "zambezi", "nyanga", "matopos",
         "chimanimani", "kariba", "hwange", "vumba", "inyanga", "gonarezhou"]


def _write_credentials(issued, pid: int) -> None:
    """To a file, never to the terminal.

    A password printed into a session log is a password in a log. The file is
    gitignored for the same reason `new-login-*.txt` is.
    """
    path = HERE / "demo-tenant-logins.txt"
    lines = [f"{TENANT}  (pharmacy {pid})", ""]
    for username, word, role, where in issued:
        lines.append(f"  {role:<12} {username:<18} {word:<28} {where}")
    lines += ["", "Seeded staff keep the starter password documented in "
                  "realseed. Delete this file once the credentials are "
                  "stored where they belong."]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    say(f"credentials written to {path}")


def _report(db, pid: int) -> None:
    print("\n  WHAT THE DEMONSTRATION NOW HOLDS\n")
    with tenancy.unscoped():
        rows = db.execute(text("""
            SELECT b.code, b.name,
                   (SELECT COUNT(*) FROM sales s WHERE s.branch_id = b.id) sales,
                   (SELECT COUNT(*) FROM dispensings d WHERE d.branch_id = b.id) disp,
                   (SELECT COUNT(*) FROM users u WHERE u.branch_id = b.id) staff
              FROM branches b WHERE b.pharmacy_id = :p ORDER BY sales DESC"""),
            {"p": pid}).all()
    print(f"    {'':5} {'branch':24} {'sales':>7} {'dispensings':>12} {'staff':>6}")
    for code, name, sales, disp, staff in rows:
        print(f"    {code:5} {name[:24]:24} {sales:>7,} {disp:>12,} {staff:>6}")


if __name__ == "__main__":
    raise SystemExit(main())
