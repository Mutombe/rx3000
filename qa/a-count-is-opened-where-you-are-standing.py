# -*- coding: utf-8 -*-
"""A stock take is opened over the shelves somebody is standing at.

WHAT WENT WRONG

Reported from Chinamano: "am I not supposed to see a stock take instance when
I click Open stock take? I'm only seeing the toast and nothing else."

Opening a count and asking for the open one both did

    branch_id = branch_id or branches.default_branch(db).id

and `default_branch` is the row flagged `is_default` - at this group, Central
Avenue. The screen sends no branch. So a dispenser standing in Chinamano
opened a count over CENTRAL AVENUE's shelves, and then could not see it,
because the page reads back through her own branch scope and the count was
not in it. The toast was the only thing that happened.

Pressed again, as anybody would.

Measured on production when this was written: SEVEN counts open at CareXpress,
all seven on Central Avenue, and every one opened by somebody placed at
Chinamano - jmachoko, aishemusekiwa, vtokonyai. Two of them twenty-nine
seconds apart, which is the sound of a button that does nothing.

AND THE GUARD THAT SHOULD HAVE STOPPED IT COULD NOT SEE THEM. `open_take`
refuses a second open count per branch, but it looks for the first one
through the same scoped session - so from a branch-6 request the branch-5
rows are invisible, it finds nothing to refuse, and writes another. The
existing docstring on `/open` had already noticed the symptom ("three were
open on branch 5 at once - two of them raised in the same second, which the
guard cannot see") and fixed the ordering rather than the cause.

WHAT IS CHECKED, by calling the handlers

  opened where you are   somebody placed in one shop opens the count on that
                         shop, not on the default one.
  found again            the same person reads their own count back.
  one per branch         a second attempt in the same shop is refused, even
                         though the first is invisible to a naive scoped read.
  another shop is free   a different branch may still open its own.
  nobody is guessed for  somebody who can see several shops and names none is
                         asked which, rather than having one chosen.
  an untouched one goes  a count nobody has worked on is deleted outright,
                         because keeping it files a record of a button press
                         and they pile up in front of the real one.
  a worked one stays     one with a line counted on it is refused and sent to
                         `abandon`: somebody walked those shelves.
  not somebody else's    naming a shop outside your reach is refused. It
                         would be invisible to you the moment it existed,
                         which is the whole fault this guard is about.

Run: python qa/a-count-is-opened-where-you-are-standing.py [--plant]
"""
from __future__ import annotations

import atexit
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
ROUTER = ROOT / "backend" / "app" / "routers" / "stocktake_router.py"

sys.path.insert(0, str(ROOT / "backend"))

SCRATCH = (pathlib.Path(tempfile.gettempdir())
           / f"count-where-standing-{os.getpid()}.sqlite")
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

PASSWORD = "Guard-Count-7781"


def build() -> tuple[int, int, int, int]:
    from app import branch_scope, models, tenancy
    from app.auth import hash_password
    from app.database import Base, SessionLocal, engine

    Base.metadata.create_all(engine)
    with tenancy.unscoped(), branch_scope.every_branch():
        db = SessionLocal()
        tenancy.stamp(db)
        branch_scope.stamp(db)
        shop = models.Pharmacy(name="Guard Group")
        db.add(shop)
        db.flush()
        #: THE DEFAULT IS THE WRONG SHOP, on purpose: that is the whole bug.
        head = models.Branch(name="Guard Central", code="G-CEN",
                             pharmacy_id=shop.id, is_default=True, active=True)
        here = models.Branch(name="Guard Chinamano", code="G-CHI",
                             pharmacy_id=shop.id, is_default=False, active=True)
        db.add_all([head, here])
        db.flush()
        for who, where in (("guardhere", here), ("guardthere", head)):
            db.add(models.User(
                username=who, password_hash=hash_password(PASSWORD),
                full_name=who, role="pharmacist", user_type="staff",
                active=True, branch_id=where.id, pharmacy_id=shop.id))
        #: Sees both shops and is placed in neither.
        db.add(models.User(
            username="guardroving", password_hash=hash_password(PASSWORD),
            full_name="Roving", role="manager", user_type="staff",
            active=True, branch_id=None, all_branches=True,
            pharmacy_id=shop.id))
        #: Something to have counted, so the "somebody walked those shelves"
        #: refusal can be exercised against a real line.
        thing = models.Product(name="Guard Paracetamol 500mg",
                               pharmacy_id=shop.id, active=True)
        db.add(thing)
        db.commit()
        out = (shop.id, here.id, head.id, thing.id)
        db.close()
    return out


def faults() -> list[str]:
    from fastapi.testclient import TestClient

    _, here_id, head_id, thing_id = build()
    from app.main import app

    client = TestClient(app, raise_server_exceptions=False)
    bad: list[str] = []

    def signed_in(who: str) -> dict:
        grant = client.post("/api/auth/login",
                            json={"username": who, "password": PASSWORD})
        if grant.status_code != 200:
            bad.append(f"could not sign {who} in: {grant.status_code} "
                       f"{grant.text[:120]}")
            return {}
        return {"Authorization": f"Bearer {grant.json()['access_token']}"}

    here = signed_in("guardhere")
    if not here:
        return bad

    # ---- opened where she is standing ---------------------------------
    made = client.post("/api/stock-takes", headers=here, json={})
    if made.status_code != 200:
        bad.append(f"a dispenser could not open a count at all: "
                   f"{made.status_code} {made.text[:160]}")
        return bad
    landed = made.json().get("branch_id")
    if landed != here_id:
        bad.append(
            f"the count opened on branch {landed}, and she is standing at "
            f"branch {here_id}. It is over another shop's shelves, and her "
            f"own screen cannot see it - which is a button that does nothing")

    # ---- and she reads it back ------------------------------------------
    got = client.get("/api/stock-takes/open", headers=here)
    if got.status_code != 200 or not got.json():
        bad.append("she opened a count and the page found nothing open. That "
                   "is the toast-and-nothing-else that was reported")
    elif got.json().get("branch_id") != here_id:
        bad.append(f"the page read back a count on branch "
                   f"{got.json().get('branch_id')}, not hers")

    # ---- a second one in the same shop is refused ------------------------
    again = client.post("/api/stock-takes", headers=here, json={})
    if again.status_code != 409:
        bad.append(
            f"a second count in the same shop was allowed ({again.status_code}). "
            f"Two counts over one set of shelves each capture their own "
            f"expected figure, and whichever closes second posts variances "
            f"against stock the first already corrected")

    # ---- and not over a shop she cannot see ------------------------------
    #: Asked while the other shop has NO count open, so a 409 here would
    #: mean the duplicate check answered and this was never tested.
    reaching = client.post("/api/stock-takes", headers=here,
                           json={"branch_id": head_id})
    if reaching.status_code == 200:
        bad.append(
            "a dispenser placed in one shop opened a count over another "
            "shop's shelves by naming it. It is invisible to her the moment "
            "it exists, which is the fault this guard is about")
    elif reaching.status_code != 403:
        bad.append(f"naming another shop gave {reaching.status_code} rather "
                   f"than a refusal that says why")

    # ---- another shop is still free --------------------------------------
    there = signed_in("guardthere")
    if there:
        other = client.post("/api/stock-takes", headers=there, json={})
        if other.status_code != 200:
            bad.append(f"the other shop could not open its own count "
                       f"({other.status_code}) - one open count per BRANCH, "
                       f"not one per pharmacy")
        elif other.json().get("branch_id") != head_id:
            bad.append("the other shop's count did not land on it either")

    # ---- an untouched count can be thrown away --------------------------
    #: Not abandoned - deleted. `abandon` keeps the row because somebody
    #: spent an afternoon on it, and that reasoning stops applying when
    #: nobody counted anything.
    mine = client.get("/api/stock-takes/open", headers=here).json() or {}
    if mine.get("id"):
        gone = client.delete(f"/api/stock-takes/{mine['id']}", headers=here)
        if gone.status_code != 200:
            bad.append(f"an untouched count could not be thrown away "
                       f"({gone.status_code} {gone.text[:120]}) - this is how "
                       f"a list of counts nobody opened on purpose builds up")
        else:
            still = client.get("/api/stock-takes/open", headers=here).json()
            if still:
                bad.append("it was discarded and the page still finds it open")

    # ---- but one somebody worked on is kept ------------------------------
    worked = client.post("/api/stock-takes", headers=here, json={})
    if worked.status_code == 200:
        wid = worked.json()["id"]
        #: A line counted on it, so there is an afternoon to keep.
        from app import branch_scope as _bs, models as _m, tenancy as _t
        from app.database import SessionLocal as _S
        with _t.unscoped(), _bs.every_branch():
            d = _S(); _t.stamp(d); _bs.stamp(d)
            take = d.get(_m.StockTake, wid)
            d.add(_m.StockTakeLine(stock_take_id=wid, product_id=thing_id,
                                   counted=1, expected=1,
                                   pharmacy_id=take.pharmacy_id,
                                   branch_id=take.branch_id))
            d.commit(); d.close()
        kept = client.delete(f"/api/stock-takes/{wid}", headers=here)
        if kept.status_code != 400:
            bad.append(
                f"a count with a line counted on it was thrown away "
                f"({kept.status_code}). Somebody walked those shelves and "
                f"deleting it is the one thing here that cannot be undone")
        client.post(f"/api/stock-takes/{wid}/abandon", headers=here, json={})

    # ---- and nobody is guessed for ---------------------------------------
    roving = signed_in("guardroving")
    if roving:
        guessed = client.post("/api/stock-takes", headers=roving, json={})
        if guessed.status_code == 200:
            bad.append(
                f"somebody who can see every shop opened a count without "
                f"saying which, and one was chosen for them (branch "
                f"{guessed.json().get('branch_id')}). Guessing is what put "
                f"seven counts on a shop nobody was standing in")
        elif guessed.status_code != 400:
            bad.append(f"an unnamed shop gave {guessed.status_code} rather "
                       f"than a question")
    return bad


PLANTS = [
    (ROUTER,
     "    branch_id = standing_in(db, body.branch_id)",
     "    branch_id = body.branch_id or branch_svc.default_branch(db).id",
     "a count goes back to opening on the default shop",
     "another shop's shelves"),
    (ROUTER,
     '''    branch_id = standing_in(db, branch_id)
    with branch_scope.every_branch():
        take = (db.query(StockTake)''',
     '''    branch_id = branch_id or branch_svc.default_branch(db).id
    with branch_scope.every_branch():
        take = (db.query(StockTake)''',
     "the page goes back to reading the default shop's count",
     "found nothing open"),
    (ROUTER,
     "        if seen is not None and int(asked) not in seen:",
     "        if False:",
     "a count can be opened over a shop you cannot see",
     #: The GUARD's sentence, not the server's. The server's refusal only
     #: exists while the check does, so quoting it here would mean the plant
     #: could never match.
     "another shop's shelves by naming it"),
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
                print("    " + said.strip().replace("\n", "\n    ")[:700])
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
        print("PASS: a count opens on the shelves somebody is standing at, is "
              "found again from the same screen, and a second one in that "
              "shop is refused.")
    raise SystemExit(1 if problems else 0)
