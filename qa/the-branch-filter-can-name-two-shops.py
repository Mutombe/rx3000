"""A branch filter that can name two shops, and can never name one it may not.

WHY THIS GUARD EXISTS

Asked for by the client's accountants: "for debtors page or debtors in
accounting, they should be able to filter by the branch, or use two of them or
all of them. flexibility is very very important".

Two of them was the case the product could not express, and it had nothing to
do with the debtors page. `branch_scope.py` has taken a SET of branches since
the day it was written - its own docstring names "the relief pharmacist
covering two shops, the area manager" as one of three true situations - and
every screen in the product obeys one chip in the top bar. The only thing
standing between the two was this, in `middleware_tenancy.dispatch`:

    if picked.strip().isdigit():

`"3,7".isdigit()` is False, so a list was not narrowed to two branches; it was
silently treated as no filter at all, which shows the whole group. **A filter
that quietly stops filtering is worse than one that refuses**, because the
figures that come back are real and belong to somebody else.

AND THE HALF THAT MUST NOT MOVE

The header NARROWS. It is intersected with what the token already allows, so
asking for a branch you may not see gets you nothing rather than a refusal and
nothing rather than the branch. That is written as an intersection rather than
a validate-then-assign precisely so that a later edit cannot forget to keep
the check - but an edit can still replace the intersection, and nothing on any
screen would look wrong. A cashier at Chinamano would simply start seeing
Lobengula's takings.

So this is checked over real HTTP with two real shops and a till receipt in
each. The parse is asked directly as well, because "does `3,7` mean two shops"
should be answerable without standing up a request - and reading it was how
the single-id version survived as long as it did.

Run it from the repository root:

    python -E qa/the-branch-filter-can-name-two-shops.py
    python -E qa/the-branch-filter-can-name-two-shops.py --plant
"""

from __future__ import annotations

import io
import os
import pathlib
import subprocess
import sys
from datetime import datetime

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent

SCRATCH = pathlib.Path(os.environ.get("SCRATCH", ".")) / "branch-filter-guard.sqlite"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = "sqlite:///%s" % SCRATCH.as_posix()

sys.path.insert(0, str(ROOT / "backend"))

from fastapi.testclient import TestClient                     # noqa: E402

from app.database import Base, engine, SessionLocal           # noqa: E402
from app import auth, branch_scope, models, tenancy           # noqa: E402
from app.main import app                                      # noqa: E402
from app.middleware_tenancy import branches_asked_for         # noqa: E402

TENANCY = str(ROOT / "backend" / "app" / "middleware_tenancy.py")
API = str(ROOT / "frontend" / "src" / "api.ts")
PICKER = str(ROOT / "frontend" / "src" / "components" / "BranchPicker.tsx")

WORD = "rx5000staff"
AT = datetime(2026, 12, 10, 9, 0, 0)

#: Three shops, so that "two of them" is distinguishable from "all of them".
#: With two branches a filter naming both and a filter naming none return the
#: same rows, and the bug this guard is about would pass.
SHOPS = (("Chinamano", "CHN"), ("Lobengula", "LOB"), ("Avondale", "AVO"))

#: How many receipts each shop gets. Different on purpose: equal counts make a
#: filter that returns the wrong branch indistinguishable from one that
#: returns the right one.
TAKINGS = {"Chinamano": 2, "Lobengula": 3, "Avondale": 4}


def session():
    db = SessionLocal()
    tenancy.stamp(db)
    branch_scope.stamp(db)
    return db


def build() -> dict:
    Base.metadata.create_all(engine)
    with tenancy.unscoped(), branch_scope.every_branch():
        db = session()
        shop = models.Pharmacy(name="Care Xpress")
        db.add(shop)
        db.commit()

        branches = {}
        for name, code in SHOPS:
            row = models.Branch(name=name, code=code, pharmacy_id=shop.id)
            db.add(row)
            db.commit()
            branches[name] = row.id

        people = {}
        # The accountant sees the group and narrows it herself. The cashier is
        # placed in one shop, which is what makes the intersection testable.
        for name, role, placed, every in (
                ("Nyasha", "accountant", None, True),
                ("Chipo", "cashier", "Chinamano", False)):
            who = models.User(
                full_name=name, username=name.lower(),
                password_hash=auth.hash_password(WORD), role=role,
                all_branches=every,
                branch_id=branches[placed] if placed else None,
                pharmacy_id=shop.id)
            db.add(who)
            people[name] = who
        db.commit()

        made = 0
        for name, how_many in TAKINGS.items():
            for n in range(how_many):
                made += 1
                db.add(models.Sale(
                    sale_number="INV%05d" % made, status="paid",
                    total=10.0 + made, created_at=AT,
                    branch_id=branches[name], pharmacy_id=shop.id))
        db.commit()

        out = {"branches": branches, "shop": shop.id,
               "people": {n: w.id for n, w in people.items()}}
        db.close()
        return out


def faults() -> list[str]:
    said: list[str] = []
    made = build()
    at = made["branches"]

    # ---- the parse, asked directly ---------------------------------------
    for header, want, why in (
            ("", set(), "no header is no filter"),
            ("3", {3}, "one id is still one id"),
            ("3,7", {3, 7}, "TWO IDS ARE TWO SHOPS - the whole point"),
            (" 3 , 7 ", {3, 7}, "a client may send spaces"),
            ("3,7,3", {3, 7}, "the same shop twice is one shop"),
            ("all", set(), "a word is dropped, not refused"),
            ("3,rubbish", {3}, "one unreadable id does not lose the rest"),
    ):
        got = set(branches_asked_for(header))
        if got != want:
            said.append("X-Branch %r read as %s, not %s (%s)"
                        % (header, sorted(got) or "nothing",
                           sorted(want) or "nothing", why))

    # ---- and over real HTTP, which is the only place it is wired ---------
    client = TestClient(app)

    def sign_in(name: str) -> dict | None:
        got = client.post("/api/auth/login",
                          json={"username": name.lower(), "password": WORD})
        if got.status_code != 200:
            said.append("the guard could not sign %s in (%s)"
                        % (name, got.status_code))
            return None
        return {"Authorization": "Bearer %s" % got.json()["access_token"]}

    def receipts(head: dict, branches: str = "") -> int | None:
        """How many sales come back, which is the honest measure of the scope."""
        asked = dict(head)
        if branches:
            asked["X-Branch"] = branches
        got = client.get("/api/pos/sales?status=paid&limit=100", headers=asked)
        if got.status_code != 200:
            said.append("asking for sales with X-Branch=%r answered %s"
                        % (branches, got.status_code))
            return None
        return len(got.json())

    whole = sum(TAKINGS.values())
    head = sign_in("Nyasha")
    if head:
        if receipts(head) not in (None, whole):
            said.append(
                "An accountant with no filter does not see the group: %s of "
                "%s receipts. `all_branches` is how a bookkeeper reconciles "
                "every shop." % (receipts(head), whole))
        one = receipts(head, str(at["Lobengula"]))
        if one not in (None, TAKINGS["Lobengula"]):
            said.append("One branch returned %s receipts, not %s"
                        % (one, TAKINGS["Lobengula"]))
        # THE CASE THAT WAS ASKED FOR.
        two = receipts(head, "%d,%d" % (at["Chinamano"], at["Lobengula"]))
        want = TAKINGS["Chinamano"] + TAKINGS["Lobengula"]
        if two is not None and two != want:
            said.append(
                "TWO BRANCHES RETURNED %s RECEIPTS, NOT %s. %s is the whole "
                "group, which is what a filter that has quietly stopped "
                "filtering returns - and the figures are real, so nothing on "
                "the screen looks wrong." % (two, want, whole))
        # Spaces, as a client could reasonably send them.
        spaced = receipts(head, " %d , %d " % (at["Chinamano"], at["Lobengula"]))
        if spaced is not None and spaced != want:
            said.append("The same two branches with spaces returned %s, not %s"
                        % (spaced, want))

    # ---- AND IT MUST NOT WIDEN -------------------------------------------
    cashier = sign_in("Chipo")
    if cashier:
        mine = receipts(cashier)
        if mine not in (None, TAKINGS["Chinamano"]):
            said.append(
                "A cashier placed at Chinamano sees %s receipts rather than "
                "%s, so the placement is not biting at all."
                % (mine, TAKINGS["Chinamano"]))
        reached = receipts(cashier, str(at["Lobengula"]))
        if reached:
            said.append(
                "A cashier at Chinamano asked for Lobengula BY HEADER and got "
                "%s of its receipts. The header must be intersected with what "
                "the token allows, never assigned over it." % reached)
        both = receipts(cashier, "%d,%d" % (at["Chinamano"], at["Lobengula"]))
        if both not in (None, TAKINGS["Chinamano"]):
            said.append(
                "A cashier asking for her own shop AND one she may not see "
                "got %s receipts; only her own %s may come back. A list is "
                "how somebody would try to smuggle a branch in beside a "
                "legitimate one." % (both, TAKINGS["Chinamano"]))

    # ---- the receipt, which must not guess between two shops -------------
    #
    # `pharmacy_identity` prints the shop's own name and address at the head
    # of a receipt when exactly one branch is in scope, and the business's
    # details when there is no single shop to name. Two branches is that
    # case, and a guess between them would be the wrong address on paper.
    from app.services import pharmacy_identity
    with tenancy.unscoped():
        token = branch_scope.set_visible_branches(
            frozenset({at["Chinamano"], at["Lobengula"]}))
        try:
            db = session()
            tenancy_token = tenancy.set_current_pharmacy(made["shop"])
            try:
                named = pharmacy_identity.branch_in_force(db)
            except AttributeError:
                named = "no such function"
            finally:
                tenancy.reset_current_pharmacy(tenancy_token)
            db.close()
        finally:
            branch_scope.reset_visible_branches(token)
    if named == "no such function":
        said.append(
            "`pharmacy_identity` no longer answers which branch goes on the "
            "paper, so nothing checks that a receipt does not name one of two "
            "shops in scope.")
    elif named is not None:
        said.append(
            "With two branches in scope a receipt names one of them (%r). "
            "There is no single shop to name, and the business's own details "
            "are the right answer - a guess between two is a wrong address on "
            "a printed receipt." % getattr(named, "name", named))

    # ---- and the front end sends a list ----------------------------------
    api = io.open(API, encoding="utf-8", newline="").read()
    if "viewingBranches" not in api or "viewBranches" not in api:
        said.append(
            "`api.ts` has no list form of the branch view, so the header can "
            "only ever carry one id however the picker is drawn.")
    picker = io.open(PICKER, encoding="utf-8", newline="").read()
    if "aria-multiselectable" not in picker:
        said.append(
            "The branch picker is not a multi-select any more. The server can "
            "take two shops and nobody can ask for them.")
    if "viewing: string[]" not in picker:
        said.append(
            "The branch picker takes a single branch again, so the whole of "
            "this is unreachable from the screen.")

    return said


def report(said: list[str]) -> int:
    if not said:
        print("ok  the branch filter can name two shops, and only ones it may")
        return 0
    for one in said:
        print(" -", one)
    return 1


def plant() -> int:
    """Each fault put back, in a fresh process - `a-plant-needs-a-fresh-process`."""
    ok = True

    def planted(path: str, pairs, word: str, what: str) -> bool:
        body = io.open(path, encoding="utf-8", newline="").read()
        nl = "\r\n" if "\r\n" in body else "\n"
        broken = body
        for old, new in pairs:
            old, new = old.replace("\n", nl), new.replace("\n", nl)
            if old not in broken:
                print("%-52s COULD NOT PLANT" % what)
                return False
            broken = broken.replace(old, new, 1)
        io.open(path, "w", encoding="utf-8", newline="").write(broken)
        try:
            run = subprocess.run(
                [sys.executable, "-E", os.path.abspath(__file__)],
                capture_output=True, text=True, cwd=str(ROOT),
                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
            caught = word in (run.stdout + run.stderr)
        finally:
            io.open(path, "w", encoding="utf-8", newline="").write(body)
        print("%-52s %s" % (what, "seen" if caught else "MISSED"))
        return caught

    # THE BUG AS IT WAS: one id or nothing, so a list showed the whole group.
    ok = planted(TENANCY, [(
        "    return frozenset(int(part) for part in header.split(\",\")\n"
        "                     if part.strip().isdigit())",
        "    return (frozenset({int(header)}) if header.strip().isdigit()\n"
        "            else frozenset())")],
        # The word has to be one the guard actually prints. "NOT A FILTER"
        # was not: this plant trips the parse table, which says "TWO IDS ARE
        # TWO SHOPS", and the HTTP check, which says "RETURNED n RECEIPTS".
        "TWO IDS ARE TWO SHOPS",
        "a list read as no filter at all") and ok

    # The intersection replaced by an assignment, which is the one that hands
    # a cashier another shop's takings and looks like a tidy-up.
    ok = planted(TENANCY, [(
        "            branches = wanted if branches is None else (branches & wanted)",
        "            branches = wanted")],
        "never assigned over it",
        "the header allowed to widen") and ok

    # A receipt that names one of two shops.
    ok = planted(
        str(ROOT / "backend" / "app" / "services" / "pharmacy_identity.py"),
        [("    if ids is None or len(ids) != 1:",
          "    if ids is None or len(ids) < 1:")],
        "wrong address",
        "a receipt guessing between two shops") and ok

    # And the screen, back to one shop.
    ok = planted(PICKER, [(
        "  viewing: string[];", "  viewing: string;")],
        "takes a single branch again",
        "the picker back to a single branch") and ok

    return 0 if ok else 1


if __name__ == "__main__":
    if "--plant" in sys.argv:
        raise SystemExit(plant())
    raise SystemExit(report(faults()))
