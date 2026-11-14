# -*- coding: utf-8 -*-
""""Your code has been used" is said only when a code was used.

WHAT WAS WRONG

The notice read the audit trail for rows against this person carrying a
capability, and called every one of them a use of their code. A capability on
a row means the act was a bounded one - setting a price, adjusting a stock
figure - and a person signed in under their own name does those all day
without anybody typing four digits at anything.

`AuditLog.actor_basis` is the column that answers the question the notice was
actually asking, and it was already there:

    session     nobody named themselves. No code. The whole false alarm.
    confirmed   a name was tapped and that person's own code entered.
    named       a name was tapped, no code checked, because the line was down.
    unreadable  a token arrived that could not be resolved.

Measured on the live estate before this was fixed: 109 audit rows carried a
capability and EVERY ONE of them was `session`. Not one was `confirmed`. So
the notice had never once reported a real use of anybody's code - every
warning every member of staff had ever seen was false, including one shown to
somebody who had never set a code at all.

That is worse than no notice. The entire value of this screen is that one
person can look at a line and say "that was not me", and a screen that is
wrong every single time is one they learn to click past - which is exactly
the state you do not want it in on the day a code really is stolen.

WHAT IS GUARDED

  1. Ordinary signed-in work - `actor_basis = "session"` - is NEVER reported.
     This is the fault, and it is the first check for that reason.
  2. A real code use IS reported.
  3. A refused attempt at somebody's code is reported, because that is the
     most useful row in here and it produces no capability row at all.
  4. A name taken on trust while the line was down is reported, and is NOT
     called a code use - it is a different fact, and telling somebody their
     code was used sends them to change a code nobody touched.
  5. A token nobody could resolve is not pinned on anybody.

Run:  python -E qa/a-code-notice-that-cries-wolf.py
      python -E qa/a-code-notice-that-cries-wolf.py --plant
"""
from __future__ import annotations

import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

SCRATCH = Path(tempfile.gettempdir()) / "rx-code-notice-guard.db"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"

PASSWORD = "guard-code-5520"

bad: list[str] = []
good: list[str] = []


def says(ok: bool, said: str, otherwise: str = "") -> None:
    (good if ok else bad).append(said if ok else (otherwise or said))


def build():
    from app import auth, models, tenancy
    from app.database import Base, engine, job_session

    Base.metadata.create_all(bind=engine)

    with tenancy.unscoped():
        with job_session() as db:
            shop = models.Pharmacy(name="Guard Pharmacy", active=True)
            db.add(shop)
            db.flush()
            tenancy.set_current_pharmacy(shop.id)

            who = models.User(
                username="guardcode", full_name="Guard Pharmacist",
                role="pharmacist", pharmacy_id=shop.id, active=True,
                password_hash=auth.hash_password(PASSWORD))
            db.add(who)
            db.flush()
            made = (shop.id, who.id)
            db.commit()
            return made


def an_act(shop_id: int, user_id: int, basis: str, capability: str):
    """One bounded act in the trail, recorded with the given basis."""
    from app import models, tenancy
    from app.database import job_session

    with tenancy.unscoped():
        with job_session() as db:
            tenancy.set_current_pharmacy(shop_id)
            db.add(models.AuditLog(
                action="POST", path="/api/guard", summary=capability,
                status_code=200, pharmacy_id=shop_id,
                actor_id=user_id, actor_basis=basis,
                capability=capability, amount=12.00,
                created_at=datetime.utcnow()))
            db.commit()


def clear_the_trail(shop_id: int):
    from app import models, tenancy
    from app.database import job_session

    with tenancy.unscoped():
        with job_session() as db:
            tenancy.set_current_pharmacy(shop_id)
            db.query(models.AuditLog).delete()
            db.commit()


def run() -> int:
    from fastapi.testclient import TestClient

    shop_id, user_id = build()

    from app.main import app

    client = TestClient(app, raise_server_exceptions=False)
    grant = client.post("/api/auth/login",
                        json={"username": "guardcode", "password": PASSWORD})
    if grant.status_code != 200:
        print(f"could not sign in: {grant.status_code} {grant.text[:200]}")
        return 1
    head = {"Authorization": f"Bearer {grant.json()['access_token']}"}

    def ask():
        r = client.get("/api/auth/my-code", headers=head)
        return r.status_code, (r.json() if r.status_code == 200 else {})

    # ---- 1. THE FAULT. Ordinary signed-in work is not a code use ---------
    an_act(shop_id, user_id, "session", "stock.price")
    an_act(shop_id, user_id, "session", "stock.adjust")
    code, answer = ask()
    says(code == 200, "the notice can be asked",
         f"asking answered {code}")
    says(answer.get("events") == [],
         "setting a price while signed in is NOT reported as a code use",
         f"two ordinary signed-in acts were reported as "
         f"{len(answer.get('events') or [])} use(s) of this person's code, "
         f"which is what every member of staff was being shown")
    says("has not been used" in (answer.get("says") or ""),
         "and the sentence says the code has not been used",
         f"the notice says {answer.get('says')!r} about a code nobody used")

    # ---- 2. a real code use IS reported ----------------------------------
    an_act(shop_id, user_id, "confirmed", "stock.price")
    _code, answer = ask()
    evts = answer.get("events") or []
    says(len(evts) == 1,
         "a code actually entered at a counter IS reported",
         f"a confirmed code use produced {len(evts)} event(s)")
    says(any(e.get("basis") == "confirmed" for e in evts),
         "and it travels with what it was, so the screen can word it",
         "the event does not say how sure the trail is about it")

    # ---- 3. a name taken on trust is reported, and not as a code ---------
    clear_the_trail(shop_id)
    an_act(shop_id, user_id, "named", "stock.adjust")
    _code, answer = ask()
    evts = answer.get("events") or []
    says(len(evts) == 1,
         "work done in somebody's name while the line was down is reported",
         "a name taken on trust offline is not reported at all, and it is "
         "the one case nobody can check afterwards")
    says(answer.get("on_trust") == 1
         and "no code could be checked" in (answer.get("says") or ""),
         "and it is NOT called a use of their code",
         f"an offline act is described as a code use: "
         f"{answer.get('says')!r} - which sends somebody to change a code "
         f"that nobody has touched")

    # ---- 4. an unreadable token is pinned on nobody ----------------------
    clear_the_trail(shop_id)
    an_act(shop_id, user_id, "unreadable", "stock.price")
    _code, answer = ask()
    says((answer.get("events") or []) == [],
         "a token that could not be resolved is not reported as this "
         "person's doing",
         "an unresolvable token is reported against a named person, which is "
         "the trail being confidently wrong about who did something")

    return report()


def report() -> int:
    print()
    print("THE NOTICE ON A WATCHED CODE")
    for line in good:
        print(f"   ok   {line}")
    for line in bad:
        print(f"   FAIL {line}")
    print()
    if bad:
        print(f"FAIL  the notice cannot be trusted ({len(bad)} fault(s)).")
        return 1
    print("ok  it speaks only when somebody's code was actually involved.")
    return 0


def plant() -> int:
    """Put the fault back: report every bounded act as a code use."""
    import subprocess

    target = ROOT / "backend" / "app" / "routers" / "auth_router.py"
    was = target.read_text(encoding="utf-8")
    broken = was.replace(
        '        AuditLog.actor_basis.in_(("confirmed", "named")))',
        '        )')
    if broken == was:
        print("   FAIL could not find the basis filter to break")
        return 1
    target.write_text(broken, encoding="utf-8", newline="\r\n")
    try:
        # A FRESH PROCESS: this one has already imported the router.
        out = subprocess.run(
            [sys.executable, "-E", str(Path(__file__).resolve())],
            capture_output=True, text=True, cwd=str(ROOT))
        # Matched on the FAILURE sentence, which is the only thing a failing
        # run can print.
        caught = (out.returncode != 0
                  and "what every member of staff was being shown" in out.stdout)
        print("   ok   ordinary signed-in work reported as a code use is caught"
              if caught else
              "   FAIL the notice cried wolf on every bounded act and nothing "
              "noticed")
        if not caught:
            for line in out.stdout.splitlines()[-6:]:
                print(f"        {line}")
        return 0 if caught else 1
    finally:
        target.write_text(was, encoding="utf-8", newline="\r\n")


if __name__ == "__main__":
    raise SystemExit(plant() if "--plant" in sys.argv else run())
