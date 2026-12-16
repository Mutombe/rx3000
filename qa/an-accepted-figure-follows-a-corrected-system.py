# -*- coding: utf-8 -*-
"""An ACCEPTED drawer figure follows a corrected system. A COUNTED one does not.

WHY BOTH HALVES MATTER.

`recount_against_corrected_system` restates a committed cash-up against system
figures that have since been put right, and its one rule is that the counted
side is never re-entered - a manager must not be able to reach a friendlier
variance by typing a friendlier count.

A drawer whose figure was ACCEPTED was never entered in the first place. The
boxes arrive filled from the till's own total, somebody presses the button, and
`cash_source` is written beside the figure precisely so the two can be told
apart afterwards: "a variance of zero on a figure that was accepted rather than
counted is not the same finding as a variance of zero on a drawer somebody
emptied onto a table".

So an accepted figure was only ever a copy of the system figure, and when that
figure is corrected it has to move with it. Chinamano's run 47 is the case: the
sheet offered 334.00 because a partially claimed sale was read at its full bill
instead of the 21.00 shortfall the patient handed over, and the cash office
accepted it. Leaving 334.00 behind while the system fell to 171.00 would have
reported the cashier 163.00 OVER - the same invented variance as before,
pointing the other way.

WHAT IS CHECKED

  accepted follows      both sides land on the corrected figure, the variance
                        stays what it was, and the denomination boxes add up to
                        the figure printed above them.
  counted does not      the identical correction on a drawer somebody counted
                        leaves the counted side to the cent and lets the
                        variance move. This is the existing rule and the plant
                        for the first check is the loss of this one.
  the original is kept  what was committed on the night is still readable.

Run: python qa/an-accepted-figure-follows-a-corrected-system.py [--plant]
"""
from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta

ROOT = pathlib.Path(__file__).resolve().parents[1]
SERVICE = ROOT / "backend" / "app" / "services" / "cashup.py"

sys.path.insert(0, str(ROOT / "backend"))

SCRATCH = pathlib.Path(tempfile.gettempdir()) / "an-accepted-figure.sqlite"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
os.environ.setdefault("SECRET_KEY", "a-guard-key-nobody-ships")


def faults() -> list[str]:
    from app import branch_scope, models, tenancy              # noqa: E402
    from app.database import Base, SessionLocal, engine        # noqa: E402
    from app.services import cashup                            # noqa: E402

    Base.metadata.create_all(engine)
    opened = datetime.utcnow() - timedelta(hours=5)
    out: list[str] = []

    def a_shift(db, gid, bid, uid, source: str):
        """One closed drawer, counted or accepted, over the same trade.

        The sale is settled with no tender breakdown, an amount_tendered of
        21.00 against a total of 154.00 - a claimed sale, the shape the
        correction is for. The sheet is first stored against the OLD belief
        that a settled sale took its total, so the correction has something to
        put right.
        """
        shift = models.Shift(status="closed", opening_float=0.0, user_id=uid,
                             branch_id=bid, pharmacy_id=gid, opened_at=opened,
                             till_no="1", run_number=47)
        db.add(shift)
        db.flush()
        sale = models.Sale(sale_number=f"INV-{source.upper()}", pharmacy_id=gid,
                           branch_id=bid, shift_id=shift.id, cashier_id=uid,
                           total=154.0, amount_tendered=21.0, change_due=0.0,
                           status="paid", payment_method="cash",
                           currency_code="USD",
                           created_at=opened + timedelta(minutes=5))
        db.add(sale)
        db.flush()
        #: WHAT THE SHEET SAID ON THE NIGHT. Written straight in rather than
        #: computed, because the belief it came from is the one being
        #: corrected and the product no longer holds it.
        stale = {
            "shift_id": shift.id, "till_no": "1", "run_number": 47,
            "opening_float": 0, "float_counted": True, "petty_cash": 0.0,
            "currency": "USD",
            "lines": [{"method": "cash", "instrument": "cash_usd",
                       "label": "Cash (USD)", "currency": "USD",
                       "counted": 154.0, "counted_in_drawer": True,
                       "is_delivery": False, "unnamed": False,
                       "system": 154.0, "difference": 0.0}],
            "expected_cash": 154.0, "counted_cash": 154.0,
            "cash_variance": 0.0, "total_counted": 154.0,
            "total_system": 154.0, "variance": 0.0,
        }
        shift.counted_at = datetime.utcnow()
        cashup.store(shift, stale, cashup.faces_for(154.0, "USD"),
                     f"drawer figure {source}", source)
        db.flush()
        return shift

    with tenancy.unscoped(), branch_scope.every_branch():
        db = SessionLocal()
        tenancy.stamp(db)
        branch_scope.stamp(db)
        group = models.Pharmacy(name="Guard Pharmacies")
        db.add(group)
        db.flush()
        gid = group.id
        branch = models.Branch(name="Counter", code="CNT", pharmacy_id=gid)
        db.add(branch)
        db.flush()
        bid = branch.id
        who = models.User(username="guard-counter", full_name="Guard",
                          password_hash="x", role="cashier",
                          branch_id=bid, pharmacy_id=gid)
        db.add(who)
        db.flush()
        uid = who.id
        accepted_shift = a_shift(db, gid, bid, uid, "accepted")
        counted_shift = a_shift(db, gid, bid, uid, "counted")
        db.commit()
        accepted_id, counted_id = accepted_shift.id, counted_shift.id
        db.close()

    token = tenancy.set_current_pharmacy(gid)
    try:
        with branch_scope.every_branch():
            db = SessionLocal()
            tenancy.stamp(db)
            branch_scope.stamp(db)
            why = "The claimed sale put 21.00 in the drawer, not 154.00"

            shift = db.get(models.Shift, accepted_id)
            after = cashup.recount_against_corrected_system(
                db, shift, why=why, actor_id=uid)
            kept = json.loads(shift.cashup_json or "{}")

            other = db.get(models.Shift, counted_id)
            counted_after = cashup.recount_against_corrected_system(
                db, other, why=why, actor_id=uid)
            db.rollback()
            db.close()
    finally:
        tenancy.reset_current_pharmacy(token)

    # ---- an accepted figure follows ------------------------------------
    got = round(float(after.get("counted_cash") or 0), 2)
    expect = round(float(after.get("expected_cash") or 0), 2)
    if expect != 21.0:
        out.append(f"the corrected system reads {expect:.2f}, not 21.00 - the "
                   f"fixture is no longer testing the thing it was built for")
    if got != 21.0:
        out.append(
            f"an ACCEPTED drawer figure stayed at {got:.2f} while the system "
            f"it was copied from fell to {expect:.2f}. Nobody counted that "
            f"drawer; the number came off the till and was agreed with. "
            f"Leaving it behind reports the cashier "
            f"{got - expect:+.2f} and is the same invented variance the "
            f"correction exists to undo")
    if abs(round(float(after.get("variance") or 0), 2)) > 0.01:
        out.append(f"the variance on an accepted drawer became "
                   f"{after.get('variance')} - following the correction must "
                   f"not create a finding, it must preserve the one there was")
    faces = kept.get("coinage") or {}
    adds_to = round(sum(float(k) * int(v) for k, v in faces.items()), 2)
    if abs(adds_to - got) > 0.01:
        out.append(
            f"the denomination boxes add up to {adds_to:.2f} under a figure "
            f"of {got:.2f}. The sheet prints both and a cash office reads them "
            f"against the tray")

    # ---- a counted figure does not -------------------------------------
    still = round(float(counted_after.get("counted_cash") or 0), 2)
    if still != 154.0:
        out.append(
            f"a drawer somebody COUNTED moved from 154.00 to {still:.2f}. That "
            f"is a second count, which is the one thing this path must never "
            f"be: a manager would reach a friendlier variance by correcting "
            f"the system instead of by counting again")
    if abs(round(float(counted_after.get("variance") or 0), 2) - 133.0) > 0.01:
        out.append(
            f"a counted drawer of 154.00 against a corrected 21.00 reads a "
            f"variance of {counted_after.get('variance')}, not 133.00 over - "
            f"that over is the real finding and the whole point of keeping the "
            f"count")

    # ---- and the night's figures survive -------------------------------
    first = (kept.get("corrections") or [{}])[0].get("was") or {}
    if round(float(first.get("counted_cash") or 0), 2) != 154.0:
        out.append("what was committed on the night is no longer on the "
                   "record, so the correction replaced the document instead "
                   "of appending to it")
    return out


PLANTS = [
    (SERVICE,
     '    accepted = (kept.get("cash_source") or "").strip().lower() == "accepted"',
     '    accepted = False',
     "an accepted figure is treated as a count and left behind",
     "stayed at 154.00"),
    (SERVICE,
     '    accepted = (kept.get("cash_source") or "").strip().lower() == "accepted"',
     '    accepted = True',
     "every drawer follows, so a real count is silently re-entered",
     "is a second count"),
    (SERVICE,
     '            coinage = faces_for(fresh_cash, previous.get("currency")\n'
     '                                or _base_code())',
     '            coinage = dict(coinage)',
     "the boxes keep the old faces under the new figure",
     "denomination boxes add up to"),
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
        print("PASS: an accepted figure follows a corrected system; a counted "
              "one stands, and its over is still reported.")
    raise SystemExit(1 if problems else 0)
