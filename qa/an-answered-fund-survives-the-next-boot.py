"""A fund the funder named is not forgotten on the next deploy.

TWO CORRECT THINGS FIGHTING.

`_a_fund_we_asked_under_is_not_a_fund_they_named` repairs a real fault:
an ordinary member lookup sends `fundCode` and NH263's reply echoes it
back, so a value written from one of those is OUR GUESS wearing their
authority - and `route_in` then trusts it for the fingerprint, the claim
and the price. Its test for an echo was "the code matches a fund on the
patient's own scheme", because at the time there was no way to tell
whether anybody had actually asked.

THERE IS NOW. `the_fund_before_we_need_it` asks with the funder code
ALONE and lets their platform name the fund, and it stamps
`funder_fund_seen_at` whether or not an answer comes back.

WHAT IT COST. That repair is scheduled on every boot, like every other
backfill. A run across this register on 11 December asked the funder
about five thousand cards and wrote down 1,916 funds; the next deploy
cleared about 1,200 of them - every one where the funder's answer
COINCIDED with the aid row, which is the commonest case. Those patients
went back to being routed on a guess and the funder calls were spent for
nothing. Nobody would have noticed except by counting twice.

So the clause only touches rows nobody has asked about: no stamp, no
question was ever put, and the old reasoning still applies to exactly the
rows it was written for.
"""
from __future__ import annotations

import os
import pathlib
import subprocess
import sys
import tempfile
from datetime import datetime

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRATCH = (pathlib.Path(tempfile.gettempdir())
           / f"rx-fund-survives-{os.getpid()}.db")
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
sys.path.insert(0, str(ROOT / "backend"))
if SCRATCH.exists():
    SCRATCH.unlink()

from sqlalchemy import inspect                                 # noqa: E402

from app import migrate, models, tenancy                       # noqa: E402
from app.database import Base, engine, job_session             # noqa: E402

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
    aid = models.MedicalAid(name="FIRST MUTUAL HEALTH ZWG", scheme_code="FMHZWG")
    db.add(aid)
    db.commit()
    db.add(models.Funder(funder_id="FMH", medical_aid_id=aid.id,
                         name="FIRST MUTUAL HEALTH", switch_fund_code="FMHZW",
                         switch_id="HEALTH_263", currency_code="ZWG",
                         active=True))
    db.commit()

    # ASKED, and their answer happens to be the fund on the aid row. This
    # is the commonest case and the one that was being thrown away.
    asked = models.Patient(first_name="ASKED", last_name="ABOUT",
                           medical_aid_id=aid.id, medical_aid_number="14305110",
                           funder_fund_code="FMHZW",
                           funder_fund_seen_at=datetime.utcnow())
    # NEVER ASKED: the same code with no stamp, which is what the repair
    # was written for.
    guessed = models.Patient(first_name="NEVER", last_name="ASKED",
                             medical_aid_id=aid.id, medical_aid_number="99887766",
                             funder_fund_code="FMHZW", funder_fund_seen_at=None)
    # ASKED, and their answer differs - always kept, before and after.
    elsewhere = models.Patient(first_name="ANOTHER", last_name="FUND",
                               medical_aid_id=aid.id, medical_aid_number="12341234",
                               funder_fund_code="FMGUZW",
                               funder_fund_seen_at=datetime.utcnow())
    db.add_all([asked, guessed, elsewhere])
    db.commit()
    ids = (asked.id, guessed.id, elsewhere.id)
    # Read before the session goes: an ORM object detached from its
    # session cannot be asked for an attribute it has not already loaded.
    shop_id = shop.id
    db.close()

    # THE BOOT, as it really happens.
    tables = set(inspect(engine).get_table_names())
    with engine.begin() as conn:
        migrate._a_fund_we_asked_under_is_not_a_fund_they_named(conn, tables)

    db = job_session()
    tenancy.set_current_pharmacy(shop_id)
    after = {p.id: p for p in db.query(models.Patient)
             .filter(models.Patient.id.in_(ids)).all()}

    say((after[ids[0]].funder_fund_code or "") == "FMHZW",
        "a fund the funder NAMED survives the next boot, even where their "
        "answer is the same fund the aid row carries - which is most of "
        "them, and is what was being thrown away")
    say((after[ids[1]].funder_fund_code or "") == "",
        "a code nobody ever asked about is still forgotten, so the repair "
        "this was written for still happens")
    say((after[ids[2]].funder_fund_code or "") == "FMGUZW",
        "and a fund that differs from the aid row is kept, as before")
    say(after[ids[0]].funder_fund_seen_at is not None,
        "the stamp survives with it - otherwise the next boot forgets it "
        "all over again")

    db.close()
    return wrong


PLANTS = {
    "eatsanswers": ("backend/app/migrate.py",
                    '            "  AND funder_fund_seen_at IS NULL "\n',
                    ""),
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
        print(f"\nFAIL a deploy forgets what the funder told us "
              f"({len(wrong)} wrong)")
        return 1
    print("\nok   an answered fund survives the next boot, and a guess is "
          "still forgotten")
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
