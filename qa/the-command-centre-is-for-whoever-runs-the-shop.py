# -*- coding: utf-8 -*-
"""The Command Centre answers to whoever runs the shop, and refuses the rest.

WHAT WENT WRONG

Reported from the counter: "pharmacists and cashiers should not be able to see
the Command Centre page". They could, and it is worse than the sidebar.

  THE LINK.  `Layout.tsx` gates every Insight screen on `reports.money` -
  Claims Receivable, the Ledger, the trackers - except one. The Command
  Centre entry carries no `needs` at all, and the type's own comment says
  what that means: "Absent means everybody sees it."

  THE DATA.  `reports_router` is declared
  `dependencies=[Depends(get_current_user)]` and nothing else, and
  `/command-centre` adds no capability of its own. Being signed in was the
  whole test. So a cashier did not merely see a link - the server handed her
  the business's takings, margin, cost and profit, every branch of it, in one
  call.

`reports.money` already means exactly this and is already narrow - admin,
manager and accountant, deliberately not pharmacist, which the matrix spells
out where it grants a pharmacist `reports.read` INSTEAD. `session.tsx` even
uses `reports.money` as its stand-in for the dashboard when deciding where
somebody lands. Every piece of the answer was present except the check.

WHAT IS CHECKED, by signing each role in and asking the server

  admin, manager, accountant   are given it. It is their screen and their job.
  cashier, pharmacist          are refused it.
  assistant, supervisor, sales are refused it.
  the refusal is a refusal      403, not a 200 holding zeroes and not a 500.
  and nobody is sent there      "/" renders the Command Centre only for
                                somebody it is for; everybody else is
                                forwarded to the screen they work on, so a
                                reload at the root cannot greet a pharmacist
                                with a refusal.

Run: python qa/the-command-centre-is-for-whoever-runs-the-shop.py [--plant]
"""
from __future__ import annotations

import atexit
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
ROUTER = ROOT / "backend" / "app" / "routers" / "reports_router.py"
LAYOUT = ROOT / "frontend" / "src" / "components" / "Layout.tsx"
SHELL = ROOT / "frontend" / "src" / "Staff.tsx"

sys.path.insert(0, str(ROOT / "backend"))

SCRATCH = (pathlib.Path(tempfile.gettempdir())
           / f"command-centre-{os.getpid()}.sqlite")
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
os.environ.setdefault("SECRET_KEY", "a-guard-key-nobody-ships")


def _sweep_up() -> None:
    try:
        SCRATCH.unlink(missing_ok=True)
    except OSError:
        pass


atexit.register(_sweep_up)

PASSWORD = "Guard-Centre-9912"

#: Who runs the shop, and who works in it. Straight from the matrix entry for
#: `reports.money` - admin, manager, accountant - so a change to that grant
#: shows up here as a disagreement rather than as a silent widening.
MAY = ("admin", "manager", "accountant")
MAY_NOT = ("cashier", "pharmacist", "assistant", "supervisor", "sales")


def build() -> None:
    from app import branch_scope, models, tenancy
    from app.auth import hash_password
    from app.database import Base, SessionLocal, engine

    Base.metadata.create_all(engine)
    with tenancy.unscoped(), branch_scope.every_branch():
        db = SessionLocal()
        tenancy.stamp(db)
        branch_scope.stamp(db)
        shop = models.Pharmacy(name="Guard Pharmacies")
        db.add(shop)
        db.flush()
        branch = models.Branch(name="Counter", code="CNT",
                               pharmacy_id=shop.id)
        db.add(branch)
        db.flush()
        for role in MAY + MAY_NOT:
            db.add(models.User(
                username=f"guard{role}", password_hash=hash_password(PASSWORD),
                full_name=f"Guard {role.title()}", role=role,
                user_type="staff", active=True, branch_id=branch.id,
                pharmacy_id=shop.id))
        db.commit()
        db.close()


def faults() -> list[str]:
    from fastapi.testclient import TestClient

    build()
    from app.main import app

    client = TestClient(app, raise_server_exceptions=False)
    bad: list[str] = []

    def ask(role: str) -> int:
        grant = client.post("/api/auth/login",
                            json={"username": f"guard{role}",
                                  "password": PASSWORD})
        if grant.status_code != 200:
            bad.append(f"could not sign {role} in at all: "
                       f"{grant.status_code} {grant.text[:120]}")
            return -1
        head = {"Authorization": f"Bearer {grant.json()['access_token']}"}
        return client.get("/api/reports/command-centre?days=14",
                          headers=head).status_code

    for role in MAY:
        got = ask(role)
        if got not in (-1, 200):
            bad.append(f"a {role} is refused the Command Centre ({got}) - it "
                       f"is their screen and the first thing they open")

    for role in MAY_NOT:
        got = ask(role)
        if got == -1:
            continue
        if got == 200:
            bad.append(
                f"a {role} was handed the Command Centre (200). That is the "
                f"whole business - takings, margin, cost and profit, every "
                f"branch - and being signed in was the only test")
        elif got != 403:
            bad.append(f"a {role} got {got} rather than a clean refusal; a "
                       f"500 or a 404 here teaches nobody what the rule is")

    #: AND THE LINK IS NOT OFFERED EITHER.
    #:
    #: The server refusing is the half that matters, and it is not the whole
    #: answer: a sidebar entry that is drawn for everybody and then answers
    #: 403 teaches the staff that the software is broken rather than that the
    #: screen is not theirs. Read out of the source because that is where a
    #: nav entry's capability IS - `Layout.tsx` carries one `needs` per link
    #: and the server never sees the rail.
    rail = LAYOUT.open(encoding="utf-8", newline="").read()
    at = rail.find('label: "Command Centre"')
    if at < 0:
        bad.append("the Command Centre has no entry in the sidebar at all")
    else:
        entry = rail[at:rail.find("},", at) + 2]
        if 'needs: "reports.money"' not in entry:
            bad.append(
                "the Command Centre link carries no reports.money - the type "
                "in Layout.tsx says an absent `needs` means everybody sees "
                "it, so it is drawn for a cashier and then refused")

    #: AND THE ROOT DOES NOT DELIVER PEOPLE TO IT.
    #:
    #: Gating the endpoint is half of it. `/` rendered the Command Centre
    #: for everybody, and `landingFor` - which knows a pharmacist works in
    #: the dispensary - was consulted at sign-in and nowhere else. So a
    #: reload with the root in the address bar, a bookmark or any
    #: navigate("/") put a pharmacist on a screen that then answered "A
    #: pharmacist may not do this." Reported from the counter in those words.
    shell = SHELL.open(encoding="utf-8", newline="").read()
    if 'path="/" element={<Dashboard />}' in shell:
        bad.append(
            "the root route renders the Command Centre for everybody, so "
            "anybody who may not see it is delivered to a refusal by a "
            "reload - the sign-in knows better and nothing else asks it")
    elif 'path="/" element={<Home />}' not in shell:
        bad.append("the root route no longer goes through anything that "
                   "decides whose screen it is")
    elif "landingFor" not in shell:
        bad.append("the root decides where to send people without asking "
                   "`landingFor`, so it is a second opinion about where "
                   "somebody works and will drift from the sign-in's")
    return bad


PLANTS = [
    (ROUTER,
     'def command_centre(days: int = 14, db: Session = Depends(get_db),\n'
     '                   _: User = Depends(auth.requires("reports.money"))):',
     'def command_centre(days: int = 14, db: Session = Depends(get_db)):',
     "the capability comes off the endpoint again",
     "was handed the Command Centre"),
    (SHELL,
     '                <Route path="/" element={<Home />} />',
     '                <Route path="/" element={<Dashboard />} />',
     "the root goes back to showing everybody the Command Centre",
     "delivered to a refusal by a reload"),
    #: The sidebar half, put back the way it was found.
    (LAYOUT,
     '      { to: "/", label: "Command Centre", icon: SquaresFour,\n'
     '        needs: "reports.money" },',
     '      { to: "/", label: "Command Centre", icon: SquaresFour },',
     "the link goes back to being offered to everybody",
     "carries no reports.money"),
]


def plant() -> int:
    bad = 0
    for path, find, hurt_with, label, must_say in PLANTS:
        original = path.open(encoding="utf-8", newline="").read()
        needle, hurt = find, hurt_with
        if needle not in original and "\r\n" in original:
            needle = needle.replace("\n", "\r\n")
            hurt = hurt.replace("\n", "\r\n")
        if needle not in original:
            print(f"  CANNOT PLANT {label}: the source has moved on")
            bad += 1
            continue
        try:
            path.open("w", encoding="utf-8", newline="").write(
                original.replace(needle, hurt, 1))
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            env.pop("DATABASE_URL", None)
            done = subprocess.run([sys.executable, "-E", str(pathlib.Path(__file__))],
                                  capture_output=True, text=True, env=env)
            said = done.stdout + done.stderr
            if done.returncode == 0:
                print(f"  MISSED  {label}")
                bad += 1
            elif must_say not in said:
                print(f"  CAUGHT BUT SAID THE WRONG THING  {label}")
                print("    " + said.strip().replace("\n", "\n    ")[:900])
                bad += 1
            else:
                print(f"  seen    {label}")
        finally:
            path.open("w", encoding="utf-8", newline="").write(original)
    return bad


if __name__ == "__main__":
    if "--plant" in sys.argv:
        print("planting the mistakes this guard exists to catch:")
        missed = plant()
        print(f"\n{len(PLANTS) - missed}/{len(PLANTS)} plants seen")
        raise SystemExit(1 if missed else 0)
    problems = faults()
    for p in problems:
        print(f"FAIL: {p}")
    if not problems:
        print("PASS: the Command Centre answers admin, manager and accountant, "
              "and refuses everybody else outright.")
    raise SystemExit(1 if problems else 0)
