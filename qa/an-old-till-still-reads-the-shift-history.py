"""AN OLD TILL STILL READS THE SHIFT HISTORY.

Reported from the counter: the Cash Office page showing nothing but white.

WHAT HAPPENED. The shift history was given pagination, and `page` defaulted
to 1 - so a request with NO query string was answered with the new envelope
`{items, total, page, ...}`. The release before it asks for exactly that:

    api.get<Shift[]>("/api/shifts")

It then does `history.map(...)`, which throws on an object, inside render,
with no boundary above it. A white screen, on the page a cashier closes the
day from.

THE THING THIS IS REALLY ABOUT, and the reason it is a guard and not a patch:
THE APP AND THE API DO NOT MOVE TOGETHER. The API redeploys the moment
something is pushed; a till takes the new app when somebody restarts it,
which may be days. There is always a window where last week's app is talking
to this morning's API, and in that window the API is the one that has to be
compatible, because the app cannot be changed any more.

So a route may ADD a shape. It may not change the shape it gives to a caller
that asked for nothing.

Run:   python -E qa/an-old-till-still-reads-the-shift-history.py
Plant: --plant makes `page` default to 1 again, which is the exact state that
       whited out the counter.
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

SCRATCH = Path(tempfile.gettempdir()) / "old-till-shifts.db"
if SCRATCH.exists():
    try:
        SCRATCH.unlink()
    except OSError:
        pass
# A GUARD GETS ITS OWN DATABASE, set before the app is imported.
os.environ["DATABASE_URL"] = "sqlite:///" + str(SCRATCH).replace("\\", "/")

PLANTING = "--plant" in sys.argv
said: list[str] = []


def ok(m: str) -> None:
    said.append("ok    " + m)


def fail(m: str) -> None:
    said.append("FAIL  " + m)


def a_shop():
    """One pharmacy, one manager, and more shifts than a page holds."""
    from datetime import datetime, timedelta

    from app import auth, tenancy
    from app.database import Base, engine, job_session
    from app.models import Branch, Pharmacy, Shift, User

    Base.metadata.create_all(bind=engine)
    db = job_session()
    with tenancy.unscoped():
        shop = Pharmacy(name="Care Xpress")
        db.add(shop)
        db.flush()
        tenancy.set_current_pharmacy(shop.id)
        branch = Branch(name="Main", code="MAIN", pharmacy_id=shop.id)
        db.add(branch)
        db.flush()
        boss = User(pharmacy_id=shop.id, username="boss", role="admin",
                    full_name="The Boss", active=True, all_branches=True,
                    password_hash=auth.hash_password("rx5000guard"))
        db.add(boss)
        db.flush()
        # MORE THAN ONE PAGE, so "a page" and "the list" cannot be the same
        # answer by accident - which is how this would pass while broken.
        when = datetime.utcnow()
        for n in range(60):
            db.add(Shift(pharmacy_id=shop.id, branch_id=branch.id,
                         user_id=boss.id, opened_at=when - timedelta(hours=n),
                         opening_float=100.0, status="closed"))
        # job_session() DOES NOT COMMIT.
        db.commit()
        return db, boss.id


def report() -> int:
    from fastapi.testclient import TestClient

    from app import auth, tenancy
    import app.main as main
    from app.models import User

    db, boss_id = a_shop()
    with tenancy.unscoped():
        head = {"Authorization":
                f"Bearer {auth.create_token(db.get(User, boss_id), db)}"}
    client = TestClient(main.app)

    # ---- 1. what last week's app asks for -----------------------------
    old = client.get("/api/shifts", headers=head)
    if old.status_code != 200:
        fail(f"the bare call was refused: {old.status_code} {old.text[:160]}")
        return finish()
    body = old.json()
    if not isinstance(body, list):
        fail(f"a call with no query string answered with "
             f"{type(body).__name__}, which an older till renders as a white "
             f"screen. Keys: {sorted(body)[:6] if isinstance(body, dict) else ''}")
    else:
        ok(f"a call with no query string still answers with a list "
           f"({len(body)} shift(s))")
        if len(body) > 50:
            fail(f"and it is {len(body)} long, where the old route gave 50")
        else:
            ok("capped the way the old route capped it")

    # ---- 2. and `limit`, the other old caller -------------------------
    lim = client.get("/api/shifts?limit=5", headers=head)
    if not isinstance(lim.json(), list) or len(lim.json()) != 5:
        fail(f"?limit=5 did not give five rows in a list: {lim.text[:160]}")
    else:
        ok("?limit=5 still gives five rows in a list")

    # ---- 3. the new shape, only when asked for ------------------------
    new = client.get("/api/shifts?page=2&per_page=10", headers=head)
    got = new.json()
    if not isinstance(got, dict):
        fail("asking for a page did not give an envelope")
    elif "items" not in got or "total" not in got:
        fail(f"the envelope is missing its parts: {sorted(got)[:8]}")
    elif len(got["items"]) != 10 or got["page"] != 2:
        fail(f"page 2 of 10 gave {len(got['items'])} row(s) on page "
             f"{got.get('page')}")
    else:
        ok("asking for a page gives the envelope, with that page in it")
        if got["total"] < 60:
            fail(f"the envelope counts {got['total']} of 60 shift(s)")
        else:
            ok(f"and it counts all {got['total']} of them, so the history "
               f"goes back further than one page")

    # ---- 4. per_page alone is still asking --------------------------
    # SOMEBODY WILL SEND ONE AND NOT THE OTHER. Naming either one is naming
    # the new shape; only naming neither is the old caller.
    just = client.get("/api/shifts?per_page=10", headers=head)
    if not isinstance(just.json(), dict):
        fail("?per_page alone did not give the envelope")
    else:
        ok("?per_page on its own is enough to mean the new shape")

    return finish()


def finish() -> int:
    for line in said:
        print(line)
    bad = [l for l in said if l.startswith("FAIL")]
    print()
    if bad:
        print(f"{len(bad)} of {len(said)} checks failed.")
        return 1
    print(f"All {len(said)} checks passed: a caller that asks for nothing "
          f"gets what it always got, and the envelope is opt-in.")
    return 0


def plant() -> int:
    """Default `page` to 1 again, and re-check in a fresh process."""
    target = ROOT / "backend" / "app" / "routers" / "shifts_router.py"
    was = target.read_text(encoding="utf-8")
    good = "def list_shifts(page: int | None = None, per_page: int | None = None,"
    if good not in was:
        print("PLANT COULD NOT BE SET: `list_shifts` has changed shape.")
        return 2
    hurt = was.replace(good, "def list_shifts(page: int = 1, per_page: int = 25,", 1)
    target.write_text(hurt, encoding="utf-8")
    try:
        env = dict(os.environ)
        # The planted module is cached and would outlive the restore.
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        done = subprocess.run([sys.executable, "-E", str(Path(__file__))],
                              capture_output=True, text=True, env=env,
                              cwd=str(ROOT))
        print(((done.stdout or "") + (done.stderr or "")).strip())
        if done.returncode == 0:
            print("\nPLANT NOT NOTICED: the bare call was given the envelope "
                  "again and every check still passed.")
            return 1
        print("\nPlant noticed.")
        return 0
    finally:
        target.write_text(was, encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(plant() if PLANTING else report())
