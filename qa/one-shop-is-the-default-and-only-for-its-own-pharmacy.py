# -*- coding: utf-8 -*-
"""Making a branch the default moves nobody else's default.

WHAT WENT WRONG

`make_default` cleared the flag with

    db.query(Branch).update({Branch.is_default: False})

and a bulk UPDATE does not pass through the session's tenancy filter the way
a SELECT does. So an administrator at one pharmacy pressing "Make default"
cleared `is_default` for EVERY pharmacy in the deployment.

The other tenants did not see an error. `branches.default_branch` finds
nothing flagged, falls to `order_by(Branch.id).first()`, and flags whichever
branch happens to be lowest - so their default silently moved to a shop
nobody chose. That function decides where a stock take is opened and whose
name and address head a printed document, so the damage shows up later and
somewhere else, which is the worst shape a fault can have.

Found while fixing the stock take that opened on the wrong branch, and it is
the same disease: a branch chosen by a default rather than by a person.

WHAT IS CHECKED, by doing it

  the chosen one wins    the named branch becomes the default.
  its sibling yields     the other branch of THAT pharmacy stops being it.
  everybody else is left another pharmacy's default is untouched.
  nobody is left without every pharmacy still has exactly one, because none
                         at all is how `default_branch` starts inventing.

Run: python qa/one-shop-is-the-default-and-only-for-its-own-pharmacy.py [--plant]
"""
from __future__ import annotations

import atexit
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
ROUTER = ROOT / "backend" / "app" / "routers" / "branches_router.py"

sys.path.insert(0, str(ROOT / "backend"))

SCRATCH = (pathlib.Path(tempfile.gettempdir())
           / f"one-default-{os.getpid()}.sqlite")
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

PASSWORD = "Guard-Default-4417"


def faults() -> list[str]:
    from fastapi.testclient import TestClient
    from app import branch_scope, models, tenancy
    from app.auth import hash_password
    from app.database import Base, SessionLocal, engine

    Base.metadata.create_all(engine)
    with tenancy.unscoped(), branch_scope.every_branch():
        db = SessionLocal()
        tenancy.stamp(db)
        branch_scope.stamp(db)
        ours = models.Pharmacy(name="Guard Ours")
        theirs = models.Pharmacy(name="Guard Theirs")
        db.add_all([ours, theirs])
        db.flush()
        first = models.Branch(name="Ours One", code="O1", pharmacy_id=ours.id,
                              is_default=True, active=True)
        second = models.Branch(name="Ours Two", code="O2", pharmacy_id=ours.id,
                               active=True)
        far = models.Branch(name="Theirs One", code="T1",
                            pharmacy_id=theirs.id, is_default=True,
                            active=True)
        db.add_all([first, second, far])
        db.flush()
        db.add(models.User(username="guardboss",
                           password_hash=hash_password(PASSWORD),
                           full_name="Guard Boss", role="admin",
                           user_type="staff", active=True,
                           all_branches=True, pharmacy_id=ours.id))
        db.commit()
        ids = (first.id, second.id, far.id)
        db.close()
    one_id, two_id, far_id = ids

    from app.main import app

    client = TestClient(app, raise_server_exceptions=False)
    bad: list[str] = []
    grant = client.post("/api/auth/login",
                        json={"username": "guardboss", "password": PASSWORD})
    if grant.status_code != 200:
        return [f"could not sign the administrator in: {grant.status_code}"]
    head = {"Authorization": f"Bearer {grant.json()['access_token']}"}

    said = client.post(f"/api/branches/{two_id}/make-default", headers=head)
    if said.status_code != 200:
        return [f"the default could not be moved at all: {said.status_code} "
                f"{said.text[:160]}"]

    with tenancy.unscoped(), branch_scope.every_branch():
        db = SessionLocal()
        tenancy.stamp(db)
        branch_scope.stamp(db)
        flags = {b.id: bool(b.is_default)
                 for b in db.query(models.Branch).all()}
        db.close()

    if not flags.get(two_id):
        bad.append("the branch that was chosen did not become the default")
    if flags.get(one_id):
        bad.append("its sibling is still flagged too, so one pharmacy has "
                   "two defaults and which one answers is whichever the "
                   "database hands back first")
    if not flags.get(far_id):
        bad.append(
            "ANOTHER PHARMACY LOST ITS DEFAULT BRANCH. A bulk UPDATE does "
            "not pass through the tenancy filter, so a press here cleared "
            "every tenant's flag. They get no error: `default_branch` finds "
            "none, takes the lowest id and flags that - so their stock takes "
            "and their letterhead quietly move to a shop nobody chose")
    return bad


PLANTS = [
    (ROUTER,
     """    (db.query(Branch)
       .filter(Branch.pharmacy_id == branch.pharmacy_id)
       .update({Branch.is_default: False}, synchronize_session=False))""",
     "    db.query(Branch).update({Branch.is_default: False}, synchronize_session=False)",
     "the bulk update stops naming the pharmacy",
     "ANOTHER PHARMACY LOST ITS DEFAULT"),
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
                print("    " + said.strip().replace("\n", "\n    ")[:500])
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
        print("PASS: the default moves within its own pharmacy and nobody "
              "else's moves with it.")
    raise SystemExit(1 if problems else 0)
