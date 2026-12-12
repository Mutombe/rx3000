"""The fund the funder names is written to the RECORD, not to a copy of it.

WHAT THIS IS FOR, and it is the reason the same complaint kept coming
back after each fix.

Both biometric paths in `claiming_router` hand
`member_standing.the_fund_before_we_need_it` the object
`claim_switch.a_member` builds - a `SimpleNamespace` derived from the
patient, carrying the facts routing reads. The function ends with

    patient.funder_fund_code = theirs
    patient.funder_fund_seen_at = datetime.utcnow()
    db.commit()

A `SimpleNamespace` accepts any attribute you give it. So that
assignment SUCCEEDED, the commit committed a session holding no
changes, and the function returned a dict announcing which fund had
been established. Nothing was written down. Every claim after it - a
new request, no stand-in - routed off the aid row again.

Measured on the live register: one membership had its principal on
FMGUZW, written by the offline backfill which holds real ORM rows, and
its dependant on nothing at all despite being asked at the counter over
and over. Her claims billed FIRST MUTUAL HEALTH ZWG; the funder's vault
holds her print under FMH GOLD USD, so it refused every finger she
offered, with three null scores and no reason.

THE SHAPE OF THE MISTAKE: a function that persists accepted an object it
could not persist, and said it had. There was no error to find.
"""
from __future__ import annotations

import os
import pathlib
import subprocess
import sys
import tempfile
from datetime import datetime
from types import SimpleNamespace

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRATCH = (pathlib.Path(tempfile.gettempdir())
           / f"rx-fund-written-{os.getpid()}.db")
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
sys.path.insert(0, str(ROOT / "backend"))
if SCRATCH.exists():
    SCRATCH.unlink()

from app import models, tenancy                                # noqa: E402
from app.database import Base, engine, job_session             # noqa: E402
from app.services import claim_switch, member_standing         # noqa: E402

Base.metadata.create_all(engine)


def checks() -> list[str]:
    wrong: list[str] = []

    def say(ok: bool, what: str) -> None:
        print(("  OK   " if ok else "   X   ") + what)
        if not ok:
            wrong.append(what)

    db = job_session()
    shop = models.Pharmacy(name="Care Xpress Pharmacies")
    db.add(shop)
    db.commit()
    tenancy.set_current_pharmacy(shop.id)
    zwg = models.MedicalAid(name="FIRST MUTUAL HEALTH ZWG", scheme_code="FMHZWG")
    usd = models.MedicalAid(name="FMH USD MANUAL", scheme_code="FMHUSD")
    db.add_all([zwg, usd])
    db.commit()
    db.add_all([
        models.Funder(funder_id="FMH", medical_aid_id=zwg.id,
                      name="FIRST MUTUAL HEALTH", switch_fund_code="FMHZW",
                      switch_id="HEALTH_263", currency_code="ZWG", active=True),
        # A DIFFERENT funder_id because the column is unique here. In the
        # live register these are two rows of one administrator; what this
        # guard needs is only that two funds exist and one of them is not
        # the one the aid row carries.
        models.Funder(funder_id="FMHGOLD", medical_aid_id=usd.id,
                      name="FMH GOLD USD", switch_fund_code="FMGUZW",
                      switch_id="HEALTH_263", currency_code="USD", active=True),
    ])
    db.commit()

    # A DEPENDANT ON THE ZWG ROW whose policy the funder places on the USD
    # fund - the live shape exactly.
    her = models.Patient(first_name="A", last_name="DEPENDANT",
                         medical_aid_id=zwg.id, medical_aid_number="14305110",
                         dependent_code="01")
    db.add(her)
    db.commit()
    her_id, zwg_id = her.id, zwg.id
    shop_id = shop.id

    # THE STAND-IN THE ROUTER REALLY BUILDS. Not a hand-made object: the
    # function under test is the one the counter calls, with the argument
    # the counter gives it. A fixture kinder than the caller is how this
    # went unnoticed in the first place.
    asking = claim_switch.a_member(
        her, medical_aid_id=zwg_id, medical_aid=db.get(models.MedicalAid, zwg_id),
        medical_aid_number="14305110", dependent_code="01", national_id="")
    say(isinstance(asking, SimpleNamespace),
        "the routers really do hand this a stand-in, not the record "
        "(a SimpleNamespace, which takes any attribute silently)")

    wrote = member_standing._write_down_the_fund(db, asking, "FMGUZW")
    say(wrote is True, "and the write reports that it landed")

    db.expire_all()
    fresh = db.get(models.Patient, her_id)
    say((fresh.funder_fund_code or "") == "FMGUZW",
        "THE RECORD carries the fund the funder named, so the next request "
        "- which has no stand-in - routes on it")
    say(fresh.funder_fund_seen_at is not None,
        "and the stamp is on the record too, so it is not asked again on "
        "every print")
    say(getattr(asking, "funder_fund_code", "") == "FMGUZW",
        "the stand-in is set as well: the fingerprint about to go up in "
        "THIS request is matched off it")

    # AND THE POINT OF ALL OF IT: the claim stops going to the wrong fund
    # even though the record still sits on the ZWG aid row, because the
    # fund the funder named beats anything this side works out.
    routed = claim_switch.route_in(db, fresh, "USD")
    got = getattr(getattr(routed, "funder", None), "switch_fund_code", "")
    say(got == "FMGUZW",
        f"a patient filed under the ZWG scheme row now bills the fund the "
        f"funder named (got {got or 'nothing'!r}, was 'FMHZW')")
    cur = getattr(getattr(routed, "funder", None), "currency_code", "")
    say(cur == "USD",
        f"in that fund's own money (got {cur or 'nothing'!r}, was 'ZWG')")

    # A STAND-IN WITH NO RECORD BEHIND IT MUST NOT CLAIM TO HAVE WRITTEN.
    orphan = SimpleNamespace(id=None, funder_fund_code="",
                             funder_fund_seen_at=None)
    say(member_standing._write_down_the_fund(db, orphan, "FMGUZW") is False,
        "an object with no record behind it is reported as NOT written "
        "down, instead of succeeding in silence")

    db.close()
    return wrong


PLANTS = {
    # THE BUG ITSELF, RESTORED: treat whatever was passed in as the record.
    # The first version of this plant only disabled the isinstance test,
    # and was NOT CAUGHT - the lookup by id rescued it, which is the fix
    # working. A plant has to reproduce the fault, not nick it.
    "writestothecopy": (
        "backend/app/services/member_standing.py",
        "    row = patient if isinstance(patient, Patient) else None\n",
        "    row = patient\n"),
    # Half a fix: find the record but never commit it.
    "neverlands": (
        "backend/app/services/member_standing.py",
        "    row.funder_fund_seen_at = now\n    db.commit()\n",
        "    row.funder_fund_seen_at = now\n"),
    # The silence that hid it: say it worked whatever happened.
    "alwayssaysyes": (
        "backend/app/services/member_standing.py",
        "            \"again on the next print.\", fund or \"(none)\", type(patient).__name__)\n        return False\n",
        "            \"again on the next print.\", fund or \"(none)\", type(patient).__name__)\n        return True\n"),
}


def plant(which: str) -> int:
    path, before, after = PLANTS[which]
    target = ROOT / path
    raw = target.read_bytes()
    flat = raw.decode("utf-8").replace("\r\n", "\n")
    if before not in flat:
        print(f"PLANT NOT APPLIED - what \"{which}\" plants against has moved")
        return 1
    target.write_text(flat.replace(before, after, 1), encoding="utf-8",
                      newline="")
    try:
        env = {**os.environ}
        env.pop("DATABASE_URL", None)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        run = subprocess.run([sys.executable, "-E", str(pathlib.Path(__file__))],
                             capture_output=True, text=True, env=env, cwd=ROOT)
    finally:
        target.write_bytes(raw)
    if run.returncode == 0:
        print(f"PLANT NOT CAUGHT - \"{which}\" changed nothing this measures")
        return 1
    said = [ln for ln in run.stdout.splitlines() if ln.startswith("   X")]
    print(f"plant \"{which}\" caught:")
    if said:
        print("  " + said[0].strip())
    else:
        last = [ln for ln in (run.stderr or "").strip().splitlines() if ln]
        print(f"  the run could not finish: {last[-1] if last else '?'}")
    return 0


def main() -> int:
    if "--plant" in sys.argv:
        at = sys.argv.index("--plant")
        which = sys.argv[at + 1] if len(sys.argv) > at + 1 else ""
        if which not in PLANTS:
            print(f"PLANT NOT KNOWN: {which!r}. One of {list(PLANTS)}")
            return 1
        return plant(which)
    wrong = checks()
    if wrong:
        print(f"\nFAIL the funder's answer does not reach the record "
              f"({len(wrong)} wrong)")
        return 1
    print("\nok   an answered fund is written down, and a copy is not "
          "mistaken for the record")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    finally:
        if SCRATCH.exists():
            try:
                SCRATCH.unlink()
            except OSError:
                pass
