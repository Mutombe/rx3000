# -*- coding: utf-8 -*-
"""A sale taken back at the till records why.

A claim reversal has demanded a reason since the day it existed, and the
reason goes to the funder, onto the claim's trail and onto the claim row -
"reversed with no reason beside it is the state a pharmacy argues with a
funder from six months later".

A TILL VOID ASKED FOR A SECOND PERSON'S PASSWORD AND THEN RECORDED NOTHING.
The step-up said who authorised it and when; the one thing only the person
standing there could supply was not asked for and had nowhere to go. "Why is
this invoice void" was answered by finding whoever was on that morning.

NOT REQUIRED, AND THAT IS NOT THE SAME AS NOT WANTED. The dispensary's own
reversal makes it compulsory because it is argued about with a funder; a till
void is this pharmacy's own record and a cashier holding a queue should not
be stopped by a text box. The screen offering the six answers people actually
give is what makes typing rare - not making it optional.

AND AN EMPTY REASON IS NOT A DASH. A sale voided before there was anywhere to
record one, and a sale voided for no reason, are different facts; the screen
has to say which in words.

Run: python qa/a-void-says-why-it-happened.py [--plant]
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ROUTER = ROOT / "backend" / "app" / "routers" / "pos_router.py"
MODELS = ROOT / "backend" / "app" / "models.py"
MIGRATE = ROOT / "backend" / "app" / "migrate.py"
SCHEMAS = ROOT / "backend" / "app" / "schemas.py"

sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

SCRATCH = Path(tempfile.gettempdir()) / "a-void-says-why.db"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = "sqlite:///" + str(SCRATCH).replace("\\", "/")
os.environ.setdefault("SECRET_KEY", "a-guard-key-nobody-ships")


def _read(path: Path) -> str:
    return path.open(encoding="utf-8", newline="").read()


def faults() -> list[str]:
    out: list[str] = []
    from app.models import Sale                                  # noqa: E402

    cols = {c.name for c in Sale.__table__.columns}
    if "void_reason" not in cols:
        out.append("a sale has nowhere to record why it was taken back, so "
                   "'why is this invoice void' is answered by asking whoever "
                   "was on that morning")
        return out

    # IT HAS TO SURVIVE A FRESH DATABASE, not just this model. A column the
    # ORM knows about and the migration does not is a 500 on the live estate
    # and nothing at all on a developer's SQLite - see
    # `sqlite-local-postgres-live`.
    if '"void_reason"' not in _read(MIGRATE):
        out.append("`migrate.py` does not create `void_reason`, so the column "
                   "exists in the model and not in the database the pharmacy "
                   "actually runs on")

    if "void_reason: str = \"\"" not in _read(SCHEMAS):
        out.append("the till is never told the reason, so it is recorded and "
                   "unreadable")

    router = _read(ROUTER)
    if 'reason: str = Body(default="", embed=True),' not in router:
        out.append("the void endpoint takes no reason, so the screen can ask "
                   "for one and nothing receives it")
    if 'sale.void_reason = (reason or "").strip()[:200]' not in router:
        out.append("the void endpoint takes a reason and does not record it")

    # AND IT STILL TAKES A SECOND PERSON. The reason is an addition to that
    # control and must never read as a replacement for it.
    if 'require_step_up("sale.void")' not in router:
        out.append("voiding a sale no longer needs a second person's "
                   "authorisation - a reason box is not a control")

    # The length cap is not decoration: `void_reason` is TEXT here and the
    # column it mirrors on a claim is bounded, and an unbounded paste from a
    # till is how a row stops fitting a report.
    if "[:200]" not in router:
        out.append("the reason is stored unbounded, so a paste at the till "
                   "goes into the database whole")
    return out


PLANTS = [
    (ROUTER, 'sale.void_reason = (reason or "").strip()[:200]',
     "pass  # reason dropped",
     "the reason is taken and thrown away",
     "takes a reason and does not record it"),
    (ROUTER, 'reason: str = Body(default="", embed=True),', "",
     "the endpoint stops accepting a reason",
     "takes no reason"),
    (ROUTER, 'grant=Depends(require_step_up("sale.void"))',
     "grant=None",
     "the second person's authorisation goes",
     "a reason box is not a control"),
    (MIGRATE, '"void_reason": "TEXT DEFAULT \'\'",', "",
     "the column never reaches a real database",
     "exists in the model and not in the database"),
    (SCHEMAS, 'void_reason: str = ""', 'void_reason_: str = ""',
     "the till is never told the reason",
     "recorded and unreadable"),
]


def plant() -> int:
    bad = 0
    for path, find, hurt_with, label, must_say in PLANTS:
        original = _read(path)
        needle, hurt = find, hurt_with
        if needle not in original and "\r\n" in original:
            needle, hurt = needle.replace("\n", "\r\n"), hurt.replace("\n", "\r\n")
        if needle not in original:
            print(f"  CANNOT PLANT {label}: the source has moved on")
            bad += 1
            continue
        try:
            path.open("w", encoding="utf-8", newline="").write(
                original.replace(needle, hurt, 1))
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            env.pop("DATABASE_URL", None)
            done = subprocess.run([sys.executable, "-E", str(Path(__file__))],
                                  capture_output=True, text=True, env=env)
            said = done.stdout + done.stderr
            if done.returncode == 0:
                print(f"  MISSED  {label}")
                bad += 1
            elif must_say not in said:
                print(f"  CAUGHT BUT SAID THE WRONG THING  {label}")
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
        print("PASS: a sale taken back at the till records why, in the words "
              "of whoever took it back, and still needs a second person.")
    raise SystemExit(1 if problems else 0)
