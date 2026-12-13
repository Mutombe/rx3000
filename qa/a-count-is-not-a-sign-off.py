"""The person who counted the drawer may commit the count.

WHY THIS GUARD EXISTS

Committing a cash-up was gated on `cash.reconcile` — admin, manager and
accountant — because "commit a cash-up and sign off a variance" had been
written as one capability. Those are two acts and they belong to two
different people.

So the till operator could not finish their own shift. They count the notes,
they type the figure into the blind count, they press the button, and the
server answers 403. The one person in the building who knows what is in that
drawer has to go and find a manager, every evening, in every shop — and what
actually happens then is that the manager's password becomes known at the
counter, which is a far worse control than the one being enforced.

Widening it is only safe if three things stay true, and all three are things
somebody could remove without any screen looking wrong:

  THE COUNT IS BLIND. The expected figure must not exist in any response
  before a count has been committed. The moment it does, a cash-up that
  always balances is the one thing it will reliably produce.

  ONE COUNT. A second count after the variance is known defeats the blind
  count entirely, so a shift that has been counted is refused.

  SOMEBODY ELSE'S DRAWER IS STILL A SIGN-OFF. "The cashier may count" must
  not become "anybody may count anybody's", or a short drawer can be closed
  by whoever is nearest.

And the one that is easy to get backwards: an accountant covering a till at
lunchtime holds `cash.reconcile` and deliberately not `cash.count`, so a
check written as "your own drawer needs cash.count" alone would refuse them
their own drawer — the same fault this fixes, wearing the other hat.

Run it from the repository root:

    python -E qa/a-count-is-not-a-sign-off.py
    python -E qa/a-count-is-not-a-sign-off.py --plant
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

# A scratch database, set BEFORE the app is imported - see
# `a-guard-gets-its-own-database`.
SCRATCH = pathlib.Path(os.environ.get("SCRATCH", ".")) / "cashup-guard.sqlite"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = "sqlite:///%s" % SCRATCH.as_posix()

sys.path.insert(0, str(ROOT / "backend"))

from app.database import Base, engine, SessionLocal          # noqa: E402
from app import branch_scope, models, tenancy                # noqa: E402
from app.services import cashup, permissions                 # noqa: E402

CASHUP = str(ROOT / "backend" / "app" / "services" / "cashup.py")
PERMS = str(ROOT / "backend" / "app" / "services" / "permissions.py")
SHIFTS = str(ROOT / "backend" / "app" / "routers" / "shifts_router.py")

AT = datetime(2026, 11, 17, 8, 0, 0)


def session():
    db = SessionLocal()
    tenancy.stamp(db)
    branch_scope.stamp(db)
    return db


def build() -> dict:
    """One shop, four people, and a drawer open in the cashier's name."""
    Base.metadata.create_all(engine)
    with tenancy.unscoped(), branch_scope.every_branch():
        db = session()
        shop = models.Pharmacy(name="Care Xpress")
        db.add(shop)
        db.commit()
        branch = models.Branch(name="Chinamano", code="CHN", pharmacy_id=shop.id)
        # A SECOND SHOP, because the line now runs between shops rather than
        # between people. Without one, "a cashier may close a drawer at their
        # own branch" and "a cashier may close anybody's drawer anywhere" are
        # the same green run.
        other = models.Branch(name="Lobengula", code="LBG", pharmacy_id=shop.id)
        db.add_all([branch, other])
        db.commit()

        people = {}
        for role, name in (("cashier", "Chipo"), ("cashier", "Rudo"),
                           ("manager", "Fungi"), ("accountant", "Brian"),
                           ("pharmacist", "Vanessa"),
                           # Works at the OTHER shop, and holds exactly what
                           # Rudo holds. The only thing that differs is where.
                           ("cashier", "Tendai")):
            who = models.User(full_name=name, username=name.lower(),
                              password_hash="x", role=role,
                              branch_id=(other.id if name == "Tendai"
                                         else branch.id),
                              pharmacy_id=shop.id)
            db.add(who)
            people[name] = who
        db.commit()

        drawers = {}
        for name in ("Chipo", "Brian"):
            shift = models.Shift(user_id=people[name].id, branch_id=branch.id,
                                 status="open", opened_at=AT,
                                 opening_float=50.0, pharmacy_id=shop.id)
            db.add(shift)
            db.commit()
            drawers[name] = shift.id

        out = {"people": {n: w.id for n, w in people.items()},
               "drawers": drawers, "branch": branch.id}
        db.close()
        return out


def faults() -> list[str]:
    said: list[str] = []
    made = build()
    db = session()

    def person(name: str):
        return db.get(models.User, made["people"][name])

    def drawer(name: str):
        return db.get(models.Shift, made["drawers"][name])

    with tenancy.unscoped(), branch_scope.every_branch():
        # ---- the two capabilities are two capabilities -------------------
        if "cash.count" not in permissions.BY_KEY:
            said.append(
                "There is no `cash.count` capability, so counting a drawer "
                "and signing off somebody else's variance are one question "
                "again — and the answer to that question is a manager, which "
                "means no till operator can close their own shift.")
            return said
        if not permissions.role_has("cashier", "cash.count"):
            said.append(
                "A cashier may not commit a count. They are the person who "
                "counted it; refusing them sends somebody to find a manager "
                "at the end of every shift, and what gets found is the "
                "manager's password.")
        if permissions.role_has("cashier", "cash.reconcile"):
            said.append(
                "A cashier may sign off a variance. Then a short drawer can "
                "be closed by the person it was short in, and the second pair "
                "of eyes this whole mechanism rests on is one pair.")
        if "cash.count" not in permissions.ACCOUNTANT_WITHHELD:
            said.append(
                "An accountant is given `cash.count`. They review a counter "
                "rather than stand at one, and an audit trail that cannot "
                "tell those apart is what the role exists to fix.")

        # ---- your own drawer --------------------------------------------
        for name in ("Chipo",):
            verdict = cashup.may_count(db, person(name), drawer("Chipo"))
            if not verdict["allowed"]:
                said.append(
                    "The cashier who opened a drawer may not count it: %s"
                    % verdict["why"])
            if not verdict["mine"]:
                said.append(
                    "A drawer opened in this person's own name is not "
                    "recognised as theirs, so every cash-up is treated as a "
                    "sign-off on somebody else's money.")

        # AND THE ACCOUNTANT'S OWN DRAWER. They hold `cash.reconcile` and
        # deliberately not `cash.count`, so a check that asks only for the
        # narrower one refuses them the drawer they are standing at.
        verdict = cashup.may_count(db, person("Brian"), drawer("Brian"))
        if not verdict["allowed"]:
            said.append(
                "An accountant covering a till may not count the drawer they "
                "opened themselves, although they may sign off anybody "
                "else's. Your own drawer takes either capability: somebody "
                "trusted to rule on another person's count can count their "
                "own. Said: %s" % verdict["why"])

        # ---- somebody else's drawer -------------------------------------
        # A COLLEAGUE'S DRAWER AT YOUR OWN SHOP IS YOURS TO CLOSE.
        #
        # It was not, and that rule produced five open drawers on one physical
        # till at Chinamano - the operator on duty could not close the one in
        # front of her, so she opened another, and one of them had stood open
        # since 24 November. A shop does not hand over by who opened what.
        verdict = cashup.may_count(db, person("Rudo"), drawer("Chipo"))
        if not verdict["allowed"]:
            said.append(
                "A cashier may not close a colleague's drawer at the shop "
                "they both work in. That is how a till ends up with five "
                "drawers open on it: the person on duty opens another rather "
                "than closing the one that is there. Said: %s"
                % verdict["why"])
        elif not verdict.get("signing_off"):
            said.append(
                "Closing a colleague's drawer is not reported as a sign-off, "
                "so nothing tells the person pressing the button that their "
                "name goes on somebody else's drawer.")

        # BUT NOT ANOTHER SHOP'S. Tendai is a cashier holding exactly what
        # Rudo holds; the only difference is which branch he works at.
        verdict = cashup.may_count(db, person("Tendai"), drawer("Chipo"))
        if verdict["allowed"]:
            said.append(
                "A cashier at another branch may close this shop's drawer. "
                "The widening is to the shop somebody actually stands in, "
                "not to everybody holding `cash.count` in the group.")
        elif "another branch" not in (verdict["why"] or ""):
            said.append(
                "A cashier refused another branch's drawer is not told why. "
                "Said: %s" % verdict["why"])
        for name in ("Fungi", "Brian"):
            verdict = cashup.may_count(db, person(name), drawer("Chipo"))
            if not verdict["allowed"]:
                said.append(
                    "%s may not sign off the cashier's drawer, which is the "
                    "act `cash.reconcile` exists for: %s"
                    % (name, verdict["why"]))
        # A PHARMACIST AT THE SAME SHOP MAY NOW CLOSE IT, and that is the
        # change rather than a hole in it: they cover the till, and at nine at
        # night they are frequently the only person in the building.
        #
        # WHAT MUST NOT FOLLOW is that counting became ruling. This check used
        # to read "a pharmacist may not sign off the cashier's drawer" and it
        # was carrying two claims at once - who may count, and who may rule on
        # what the count turns out to be. The first has moved. The second has
        # not, and it is the one worth guarding: `cash.reconcile` is still
        # theirs to not have.
        verdict = cashup.may_count(db, person("Vanessa"), drawer("Chipo"))
        if not verdict["allowed"]:
            said.append(
                "A pharmacist may not close a drawer at their own shop. They "
                "cover the till, and late in the evening they are often the "
                "only person there: %s" % verdict["why"])
        if permissions.check(db, person("Vanessa"), "cash.reconcile",
                             branch_id=made["branch"])["allowed"]:
            said.append(
                "A pharmacist holds `cash.reconcile`. Counting a drawer and "
                "ruling on what the count turns out to be are two acts, and "
                "widening the first must not have widened the second.")

        # ---- and the pharmacy's own answer still wins --------------------
        #
        # The role matrix is the floor, and a pharmacy that wants its till
        # staff kept out of the cash-up has to be able to say so. A gate that
        # read the built-in default rather than `permissions.check` would
        # ignore them.
        permissions.set_role_capability(db, "cashier", "cash.count", False,
                                        actor=person("Fungi"))
        verdict = cashup.may_count(db, person("Chipo"), drawer("Chipo"))
        if verdict["allowed"]:
            said.append(
                "A pharmacy that has switched `cash.count` off for the "
                "cashier on its own role matrix is ignored. A setting that "
                "does not bind is worse than no setting.")
        permissions.set_role_capability(db, "cashier", "cash.count", True,
                                        actor=person("Fungi"))

    # ---- the blind count, and the one count -----------------------------
    #
    # Read from the source because they are refusals rather than figures: the
    # expected total must not be in the sheet before a count exists, and a
    # second count must be refused.
    router = io.open(SHIFTS, encoding="utf-8", newline="").read().replace(
        "\r\n", "\n")
    if 'auth.requires("cash.reconcile")' in router:
        said.append(
            "Committing a cash-up is gated on `cash.reconcile` again, so the "
            "till operator cannot close their own shift.")
    if "may_count" not in router:
        said.append(
            "The cash-up route no longer asks `cashup.may_count` whose drawer "
            "this is, so the rule that decides it is somewhere else and "
            "nothing tests it.")
    if "has already been cashed up" not in router:
        said.append(
            "A shift can be counted twice. A second count taken after the "
            "variance is known is exactly what a blind count exists to "
            "prevent, and re-counting is how a drawer is made to balance.")

    db.close()
    return said


def report(said: list[str]) -> int:
    if not said:
        print("ok  the person who counted the drawer may commit the count")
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
                print("%-46s COULD NOT PLANT" % what)
                return False
            broken = broken.replace(old, new, 1)
        io.open(path, "w", encoding="utf-8", newline="").write(broken)
        try:
            run = subprocess.run([sys.executable, "-E", os.path.abspath(__file__)],
                                 capture_output=True, text=True, cwd=str(ROOT))
            caught = word in (run.stdout + run.stderr)
        finally:
            io.open(path, "w", encoding="utf-8", newline="").write(body)
        print("%-46s %s" % (what, "seen" if caught else "MISSED"))
        return caught

    # The cashier, back outside their own cash-up.
    ok = planted(PERMS, [(
        '    ("cash.count", "Count a drawer and commit the count",\n'
        '     ("admin", "manager", "supervisor", "pharmacist", "cashier")),',
        '    ("cash.count", "Count a drawer and commit the count",\n'
        '     ("admin", "manager")),')],
        "sends somebody to find a manager",
        "a cashier shut out of their own count") and ok

    # The cashier, handed the sign-off as well.
    ok = planted(PERMS, [(
        '    ("cash.reconcile",\n'
        '     "Count somebody else\'s drawer, and sign off a variance",\n'
        '     ("admin", "manager", "accountant")),',
        '    ("cash.reconcile",\n'
        '     "Count somebody else\'s drawer, and sign off a variance",\n'
        '     ("admin", "manager", "accountant", "cashier")),')],
        "second pair of eyes",
        "a cashier signing off their own variance") and ok

    # Anybody's drawer, counted by anybody.
    ok = planted(CASHUP, [(
        '    wanted = ("cash.count", "cash.reconcile") if ours else ("cash.reconcile",)',
        '    wanted = ("cash.count", "cash.reconcile")')],
        # The words the guard now refuses in. The old ones were "did not open
        # is a sign-off", which stopped being what it says when the line moved
        # from between PEOPLE to between SHOPS - and a plant matching on a
        # sentence nobody prints any more reports MISSED on a fault the guard
        # is in fact catching.
        "at another branch may close",
        "any shop's drawer, counted by anybody") and ok

    # Your own drawer narrowed to the one capability, which locks the
    # accountant out of the till they are standing at.
    ok = planted(CASHUP, [(
        '    wanted = ("cash.count", "cash.reconcile") if ours else ("cash.reconcile",)',
        '    wanted = ("cash.count",) if ours else ("cash.reconcile",)')],
        "covering a till may not count the drawer",
        "your own drawer narrowed to one capability") and ok

    # The pharmacy's own answer, ignored.
    ok = planted(CASHUP, [(
        "    verdicts = [permissions.check(db, acting, cap,\n"
        "                                  branch_id=getattr(shift, \"branch_id\", None))\n"
        "                for cap in wanted]",
        "    verdicts = [{\"allowed\": permissions.role_has(acting.role, cap),\n"
        "                 \"why\": \"\"} for cap in wanted]")],
        "role matrix is ignored",
        "the role matrix read past") and ok

    # And the second count, allowed again.
    ok = planted(SHIFTS, [(
        '                "This till has already been cashed up. Counting again after the "',
        '                "This till has been counted before. Counting again after the "')],
        "can be counted twice",
        "a drawer that can be counted twice") and ok

    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report(faults()))
