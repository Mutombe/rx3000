# -*- coding: utf-8 -*-
"""The drafts list starts with the one you just put down.

It was oldest first, on the reasoning that the stalest draft is the biggest
risk. That is true of a report read once a week and wrong about this list,
which is opened by the person who put a draft down ninety seconds ago because
the phone rang.

AND THE OLD ORDER HAD A TRAP IN IT. The list is capped, so oldest-first means
that once a pharmacy holds more drafts than the cap, the newest are not on the
page at all - the ones somebody is actually coming back for. CareXpress holds
twelve today, so nothing was being cut off; at a hundred and one it would have
been.

Run: python qa/a-draft-you-just-put-down-is-at-the-top.py [--plant]
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RX = ROOT / "backend" / "app" / "routers" / "prescriptions_router.py"

sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

SCRATCH = Path(tempfile.gettempdir()) / "a-draft-at-the-top.db"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = "sqlite:///" + str(SCRATCH).replace("\\", "/")
os.environ.setdefault("SECRET_KEY", "a-guard-key-nobody-ships")


def _read(path: Path) -> str:
    return path.open(encoding="utf-8", newline="").read()


def faults() -> list[str]:
    from app import tenancy                                       # noqa: E402
    from app.database import Base, engine, SessionLocal           # noqa: E402
    from app.models import (Branch, Patient, Pharmacy,            # noqa: E402
                            Prescription, User)
    from app.routers.prescriptions_router import unfinished       # noqa: E402

    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    tenancy.stamp(db)
    tenancy.set_current_pharmacy(1)
    db.add(Pharmacy(id=1, name="Guard Pharmacy")); db.flush()
    db.add(Branch(id=1, pharmacy_id=1, code="GRD", name="Guard Branch"))
    db.flush()
    user = User(id=1, pharmacy_id=1, branch_id=1, username="guard",
                full_name="Guard Pharmacist", role="pharmacist",
                password_hash="x", active=True)
    db.add(user)
    db.add(Patient(id=1, pharmacy_id=1, first_name="Guard", last_name="One"))
    db.flush()
    start = datetime(2026, 11, 20, 9, 0, 0)
    for n in range(6):
        db.add(Prescription(id=n + 1, pharmacy_id=1, patient_id=1,
                            status="draft", draft_ref=f"DRAFT{n}",
                            date_prescribed=date(2026, 11, 20),
                            started_by_id=1, notes="",
                            updated_at=start + timedelta(days=n)))
    db.commit()

    out: list[str] = []
    rows = unfinished(db=db, user=user)
    refs = [r.draft_ref for r in rows]
    if refs != ["DRAFT5", "DRAFT4", "DRAFT3", "DRAFT2", "DRAFT1", "DRAFT0"]:
        out.append(f"the drafts are not newest first: {refs}. The list is "
                   f"opened by somebody coming back to what they just put "
                   f"down, and it starts with November.")

    # AND THE CAP TAKES THE OLDEST, NOT THE NEWEST. This is the half that
    # stops being taste and starts being loss once a shop has more drafts
    # than the limit.
    top = unfinished(limit=2, db=db, user=user)
    if [r.draft_ref for r in top] != ["DRAFT5", "DRAFT4"]:
        out.append(f"a capped list drops the newest drafts: "
                   f"{[r.draft_ref for r in top]}. Those are the ones "
                   f"somebody is coming back for.")

    # A STABLE ORDER, so a row cannot swap places between two reads.
    if ".desc(),\n                           Prescription.id.desc())" \
            not in _read(RX).replace("\r\n", "\n"):
        out.append("the order has no tie-break, so two drafts saved in the "
                   "same second can swap places between two reads of the list")
    db.close()
    return out


PLANTS = [
    (RX, "query.order_by(Prescription.updated_at.desc(),",
     "query.order_by(Prescription.updated_at.asc(),",
     "the drafts go back to oldest first",
     "not newest first"),
    (RX, """    return (query.order_by(Prescription.updated_at.desc(),
                           Prescription.id.desc())
            .limit(limit).all())""",
     """    return (query.order_by(Prescription.updated_at.desc())
            .limit(limit).all())""",
     "the tie-break goes, so equal timestamps shuffle",
     "no tie-break"),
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
        print("PASS: the drafts list starts with the one just put down, and "
              "the cap takes the oldest rather than the newest.")
    raise SystemExit(1 if problems else 0)
