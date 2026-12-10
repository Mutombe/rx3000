"""An accountant reads the numbers, across every branch, and removes nothing.

WHY THIS GUARD EXISTS

Asked for by the client about two named members of their staff: "they need
access to the admnistration layer as well but they can[not] delete things they
are accountants so a lot of things they just see/read, especially the numbers
aspect of things", and "they can have access to HR as well".

Three of the four parts of that were not things a pharmacy could configure,
and each of them fails silently if it is undone:

  THEY COULD NOT READ HR AT ALL. Every HR screen - the staff file, leave,
  holidays, the diary, the payroll figures - asked for `hr.manage`, which is
  "Add staff, change roles, stop a login". So the only way to let somebody
  READ the staff file was to let them hire from it. `hr.view` and
  `hr.pay_view` are the read halves, and they are IMPLIED by the write
  capabilities they replace so that nothing an administrator or a manager
  could open yesterday closes today.

  PAYROLL IS A SEPARATE WORD ON PURPOSE, and this is the check that matters
  most in this file. Payroll reads were gated on `hr.payroll`, the
  administrator's alone - a manager cannot see what anybody earns. Gating
  them on plain `hr.view` would have handed every manager in the group sight
  of every salary as a side effect of giving an accountant the staff file,
  and it would have shipped looking like a tidy-up.

  "THEY CANNOT DELETE" WAS NOT ENFORCEABLE. There are thirty-five DELETE
  routes in this product and five of them carried a capability. A CRM
  template, an automation rule, a deal line, a driver, a doctor, a payment
  instrument, a supplier and a loaded month could be removed by any
  signed-in account at all. So `record.delete` is asked once, in
  `middleware_delete`, for every DELETE that reaches the application - the
  same argument `branch_scope` and `middleware_freeze` make in their own
  words.

AND THE ONE THAT IS EASY TO GET BACKWARDS: an accountant must keep
`claims.write_off`, which REVERSES a claim. The request was not "they may not
change anything" - they reconcile for a living. It was that they may not make
a record disappear. A write-off writes a row; a delete leaves a gap.

WHAT IS CHECKED HERE THAT NOTHING ELSE CHECKS

The middleware is exercised over real HTTP, not asked politely. A capability
that is correct in `permissions.py` and a middleware that is not registered
in `main.py` look identical from everywhere except a request.

Run it from the repository root:

    python -E qa/an-accountant-reads-the-numbers-and-removes-nothing.py
    python -E qa/an-accountant-reads-the-numbers-and-removes-nothing.py --plant
"""

from __future__ import annotations

import io
import os
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent

# A scratch database, set BEFORE the app is imported - see
# `a-guard-gets-its-own-database`.
SCRATCH = pathlib.Path(os.environ.get("SCRATCH", ".")) / "accountant-guard.sqlite"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = "sqlite:///%s" % SCRATCH.as_posix()

sys.path.insert(0, str(ROOT / "backend"))

from fastapi.testclient import TestClient                     # noqa: E402

from app.database import Base, engine, SessionLocal           # noqa: E402
from app import auth, branch_scope, models, tenancy           # noqa: E402
from app.main import app                                      # noqa: E402
from app.services import permissions                          # noqa: E402

PERMS = str(ROOT / "backend" / "app" / "services" / "permissions.py")
MAIN = str(ROOT / "backend" / "app" / "main.py")
MIDDLEWARE = str(ROOT / "backend" / "app" / "middleware_delete.py")
HR = str(ROOT / "backend" / "app" / "routers" / "hr_router.py")

WORD = "rx5000staff"

#: What the role is FOR. Each of these is a screen the client's accountants
#: were asked to work on, so a missing one is the job not being doable.
THEIRS = ("reports.money", "cash.reconcile", "supplier.view", "supplier.pay",
          "claims.submit", "claims.write_off", "hr.view", "hr.pay_view")

#: What it is NOT for. `ACCOUNTANT_WITHHELD` in `permissions.py` is the full
#: list with a reason each; these are the ones this change could break.
NOT_THEIRS = ("record.delete", "hr.manage", "staff.manage", "sale.void",
              "dispense.prescription", "stock.adjust", "cash.count")


def session():
    db = SessionLocal()
    tenancy.stamp(db)
    branch_scope.stamp(db)
    return db


def build() -> dict:
    """One group, two shops, and one person in each role that matters."""
    Base.metadata.create_all(engine)
    with tenancy.unscoped(), branch_scope.every_branch():
        db = session()
        shop = models.Pharmacy(name="Care Xpress")
        db.add(shop)
        db.commit()
        branches = {}
        for name, code in (("Chinamano", "CHN"), ("Lobengula", "LOB")):
            row = models.Branch(name=name, code=code, pharmacy_id=shop.id)
            db.add(row)
            db.commit()
            branches[name] = row.id

        people = {}
        for role, name in (("accountant", "Nyasha"), ("manager", "Fungi"),
                           ("admin", "Boss"), ("cashier", "Chipo"),
                           ("supervisor", "Tendai")):
            who = models.User(
                full_name=name, username=name.lower(),
                password_hash=auth.hash_password(WORD), role=role,
                # THE ACCOUNTANT SEES THE GROUP and is placed in no branch -
                # `models.py` wrote the case down: "a bookkeeper who must
                # reconcile all four branches needs the second without the
                # first."
                all_branches=(role in ("accountant", "admin")),
                branch_id=None if role in ("accountant", "admin")
                else branches["Chinamano"],
                pharmacy_id=shop.id)
            db.add(who)
            people[name] = who
        db.commit()

        # Something to try to delete that is nobody's own housekeeping. A
        # payment instrument, because `instruments_router`'s delete carries no
        # capability of its own at all and is therefore exactly the kind of
        # route this change exists to cover.
        kit = models.PaymentInstrument(name="Ecocash", code="ECO",
                                       method="mobile_money",
                                       pharmacy_id=shop.id)
        db.add(kit)
        db.commit()

        out = {"people": {n: w.id for n, w in people.items()},
               "branches": branches, "instrument": kit.id, "shop": shop.id}
        db.close()
        return out


def faults() -> list[str]:
    said: list[str] = []
    made = build()
    db = session()

    def person(name: str):
        return db.get(models.User, made["people"][name])

    with tenancy.unscoped(), branch_scope.every_branch():
        nyasha = person("Nyasha")

        # ---- what the role is for ---------------------------------------
        for cap in THEIRS:
            verdict = permissions.check(db, nyasha, cap)
            if not verdict["allowed"]:
                said.append(
                    "An accountant may not %s, which is the job: %s"
                    % (cap, verdict["why"]))

        # ---- and what it is not ------------------------------------------
        for cap in NOT_THEIRS:
            if permissions.check(db, nyasha, cap)["allowed"]:
                said.append(
                    "An accountant holds `%s`. Whoever checks a figure must "
                    "not be able to change or remove it, which is the whole "
                    "of what the client asked for." % cap)

        # ---- NOBODY ELSE'S DAY CHANGED ------------------------------------
        #
        # `record.delete` is new, and a capability that arrives switched off
        # for everybody is a product that stopped working overnight. Every
        # role but the accountant holds it by default.
        for name in ("Boss", "Fungi", "Tendai", "Chipo"):
            if not permissions.check(db, person(name), "record.delete")["allowed"]:
                said.append(
                    "%s (%s) may no longer delete anything. `record.delete` "
                    "is meant to answer one question about accountants, not "
                    "to take deleting away from the shop."
                    % (name, person(name).role))

        # ---- THE SALARY LEAK, which is the one to watch -------------------
        boss, fungi = person("Boss"), person("Fungi")
        if not permissions.check(db, boss, "hr.pay_view")["allowed"]:
            said.append(
                "An administrator cannot read payroll any more. `hr.payroll` "
                "is supposed to imply `hr.pay_view`, so nothing an "
                "administrator could open yesterday closes today.")
        if permissions.check(db, fungi, "hr.pay_view")["allowed"]:
            said.append(
                "A MANAGER CAN NOW SEE SALARIES. Payroll reads were the "
                "administrator's alone; gating them on the same capability "
                "as the holiday list hands every manager in the group sight "
                "of what everybody earns, as a side effect of giving an "
                "accountant the staff file.")
        if not permissions.check(db, fungi, "hr.view")["allowed"]:
            said.append(
                "A manager cannot read the staff file, which they could "
                "before this change.")

        # ---- the implication, and that a denial still beats it ------------
        #
        # No role default exercises `IMPLIES`, so without this the map could
        # be deleted and every check in this file would still pass. A
        # pharmacy moving `hr.manage` onto a supervisor is the real case.
        tendai = person("Tendai")
        permissions.set_role_capability(db, "supervisor", "hr.manage", True,
                                        actor=boss)
        permissions.forget_the_permissions(db)
        if not permissions.check(db, tendai, "hr.view")["allowed"]:
            said.append(
                "A supervisor the pharmacy has given `hr.manage` cannot read "
                "the staff file they may edit. Reading is implied by acting, "
                "or every pharmacy that delegates has to be given both.")
        db.add(models.UserPermission(user_id=tendai.id, capability="hr.view",
                                     allow=False, reason="she asked not to",
                                     pharmacy_id=made["shop"]))
        db.commit()
        permissions.forget_the_permissions(db)
        if permissions.check(db, tendai, "hr.view")["allowed"]:
            said.append(
                "A DENIAL IS OVERRIDDEN BY THE IMPLICATION. A denial that a "
                "later rule can undo is a denial nobody can rely on, which "
                "is the rule stated at the top of permissions.py.")
        permissions.set_role_capability(db, "supervisor", "hr.manage", False,
                                        actor=boss)
        permissions.forget_the_permissions(db)

    db.close()

    # ---- AND NOW OVER REAL HTTP ------------------------------------------
    #
    # Everything above is true of `permissions.py` alone. A middleware that
    # is not registered in `main.py` looks exactly the same from there.
    client = TestClient(app)

    def sign_in(name: str) -> dict | None:
        got = client.post("/api/auth/login",
                          json={"username": name.lower(), "password": WORD})
        if got.status_code != 200:
            said.append("the guard could not sign %s in (%s)"
                        % (name, got.status_code))
            return None
        return {"Authorization": "Bearer %s" % got.json()["access_token"]}

    head = sign_in("Nyasha")
    if head:
        gone = client.delete("/api/payment-instruments/%d" % made["instrument"],
                             headers=head)
        if gone.status_code != 403:
            said.append(
                "An accountant's DELETE was answered %s, not 403. This route "
                "carries no capability of its own, which is the case the "
                "middleware exists for - thirty of the thirty-five were like "
                "it." % gone.status_code)
        elif "delet" not in (gone.json().get("detail") or "").lower():
            said.append(
                "The refusal does not mention deleting, so whoever reads it "
                "cannot tell which right they are missing. Said: %s"
                % gone.json().get("detail"))

        # READING IS NOT TOUCHED. A gate on the method that caught anything
        # else would be a gate that broke the screens this role is for.
        for path in ("/api/hr/employees", "/api/hr/payroll"):
            got = client.get(path, headers=head)
            if got.status_code == 403:
                said.append(
                    "An accountant is refused %s, which is one of the HR "
                    "screens they were given." % path)

    boss_head = sign_in("Boss")
    if boss_head:
        gone = client.delete("/api/payment-instruments/%d" % made["instrument"],
                             headers=boss_head)
        if gone.status_code == 403:
            said.append(
                "An administrator's DELETE is refused too (%s). A gate that "
                "stops everybody is not a permission, it is an outage."
                % (gone.json().get("detail") or "")[:80])

    # ---- the source, for the things a request cannot show ----------------
    main = io.open(MAIN, encoding="utf-8", newline="").read()
    # THE CALL, not the name. The first version of this looked for the class
    # name, which is also on the import line - so deleting the registration
    # left the check passing and the product wide open, which is precisely
    # the failure this file is here to catch.
    if "add_middleware(DeletesNeedTheRightMiddleware)" not in main:
        said.append(
            "`DeletesNeedTheRightMiddleware` is not registered in main.py, so "
            "every delete in the product is open again.")

    # THE TUPLE ITSELF, rather than its source. The first version of this cut
    # the file on the name `MINE_TO_CLEAR`, which appears three times in it,
    # and landed on the loop in `dispatch` - so it read an empty string and
    # approved of anything.
    from app.middleware_delete import MINE_TO_CLEAR
    too_wide = [p for p in MINE_TO_CLEAR if p.strip("/") in ("api", "")]
    if too_wide:
        said.append(
            "`MINE_TO_CLEAR` allows %s, a prefix broad enough to cover the "
            "whole API. That switches the gate off while leaving it in place."
            % ", ".join(too_wide))

    hr = io.open(HR, encoding="utf-8", newline="").read()
    reads = hr.count('requires("hr.view")') + hr.count('requires("hr.pay_view")')
    if reads < 13:
        said.append(
            "Only %d HR endpoints ask for a read capability; there were 13. "
            "One put back to `hr.manage` is one screen an accountant cannot "
            "open, and nothing else would say so." % reads)
    if 'requires("hr.manage")' not in hr or 'requires("hr.payroll")' not in hr:
        said.append(
            "The HR WRITES no longer ask for `hr.manage` or `hr.payroll`. "
            "Sweeping the file rather than naming the read routes is how a "
            "read capability comes to authorise hiring.")

    return said


def report(said: list[str]) -> int:
    if not said:
        print("ok  an accountant reads the numbers and removes nothing")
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

    # The middleware taken off the stack, which is the failure that leaves
    # every capability in this file correct and none of them enforced.
    ok = planted(MAIN, [(
        "app.add_middleware(DeletesNeedTheRightMiddleware)\n",
        "")],
        "not registered in main.py",
        "the gate left out of the stack") and ok

    # The accountant handed the right to delete.
    ok = planted(PERMS, [(
        '     ("admin", "manager", "supervisor", "pharmacist", "cashier", "assistant",\n'
        '      "sales")),',
        '     ("admin", "manager", "supervisor", "pharmacist", "cashier", "assistant",\n'
        '      "sales", "accountant")),')],
        "Whoever checks a figure",
        "the accountant given record.delete") and ok

    # THE SALARY LEAK. Payroll reads folded into the same capability as the
    # holiday list, which is the change that looks like a tidy-up.
    ok = planted(PERMS, [(
        '    ("hr.pay_view",\n'
        '     "Read the payroll figures and payslips without running payroll",\n'
        '     ("admin", "accountant")),',
        '    ("hr.pay_view",\n'
        '     "Read the payroll figures and payslips without running payroll",\n'
        '     ("admin", "accountant", "manager")),')],
        "MANAGER CAN NOW SEE SALARIES",
        "payroll opened to every manager") and ok

    # The implication deleted, which locks a pharmacy that has delegated out
    # of the screens it delegated.
    ok = planted(PERMS, [(
        '    "hr.view": ("hr.manage", "hr.payroll"),\n', "")],
        "cannot read the staff file they may edit",
        "the implication map emptied") and ok

    # The implication answered BEFORE the denials, which is the shape this
    # would really go wrong in: somebody answering the cheap case first.
    #
    # FLIPPING `_implied` DOES NOT DO IT, and that was the first version of
    # this plant. The deny loop returns before the implication is reached at
    # all, so the property holds however that flag reads - the plant passed
    # while proving nothing, which is the one thing a plant must not do.
    ok = planted(PERMS, [(
        "    # Denies first and always. A denial that a later grant could undo is a\n"
        "    # denial nobody can rely on.\n"
        "    for grant in mine:",
        "    for stronger in IMPLIES.get(capability, ()):\n"
        "        if not _implied and check(db, user, stronger,\n"
        "                                  branch_id=branch_id, at=at,\n"
        "                                  grants=grants, role_rows=role_rows,\n"
        "                                  _implied=True)[\"allowed\"]:\n"
        "            return _yes(capability, \"Allowed.\")\n"
        "    for grant in mine:")],
        "DENIAL IS OVERRIDDEN",
        "a denial answered after an implication") and ok

    # An allowlist wide enough to switch the gate off in place.
    ok = planted(MIDDLEWARE, [(
        '    "/api/app/",',
        '    "/api/app/", "/api/",')],
        "broad enough to cover the whole",
        "an allowlist that covers everything") and ok

    # One HR read put back to the write capability, named by its WHOLE
    # signature: `_may=Depends(_auth.requires("hr.view"))):` on its own appears
    # twice in that file at the same indentation, and an ambiguous anchor is a
    # plant that silently moves a line other than the one it names.
    ok = planted(HR, [(
        '@router.get("/holidays")\n'
        'def list_holidays(year: int | None = None, db: Session = Depends(get_db),\n'
        '                  _may=Depends(_auth.requires("hr.view"))):',
        '@router.get("/holidays")\n'
        'def list_holidays(year: int | None = None, db: Session = Depends(get_db),\n'
        '                  _may=Depends(_auth.requires("hr.manage"))):')],
        "ask for a read capability",
        "one HR read back on hr.manage") and ok

    return 0 if ok else 1


if __name__ == "__main__":
    if "--plant" in sys.argv:
        raise SystemExit(plant())
    raise SystemExit(report(faults()))
