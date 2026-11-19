"""The fund the funder named is the fund the print and the claim go to.

WHAT THIS IS ABOUT, measured rather than argued. Care Xpress Chinamano, the
live NH263 production estate, 19 November 2026 - every fingerprint this
pharmacy sent, lined up against the fund the funder's own lookup said that
membership was on:

    asked under the fund they named      25 matched, 14 refused
    asked under a DIFFERENT fund         0 matched,  18 refused

Not one match, ever, under the wrong fund. Their platform answers a
wrong-fund verify with "Biometric VERIFY Failed" and three null scores, and
this product read that out as a finding about the patient - so a pharmacist
was told a patient's own print did not match their own card. One Cimas member
whose reply put them on CHINZW in US dollars had their print refused seven
times in three minutes and their claim then priced in ZWG.

WHY IT HAPPENED, AND IT IS NOT THAT NOBODY THOUGHT OF IT. `member_fund` has
asked the funder which fund a member is on since 17 November. It hangs off
`route`, and `route` reaches it only when `route_in` has FAILED - so a scheme
with any fund row linked never got there, and kept the guess: the fund whose
currency matches the sale and, where several match, the lowest row id. One
administrator runs many funds in one currency (FBC answers on FBCUZW and
FBCMZW, both US dollars), so the currency settles nothing.

The fix costs no call. `member_standing` already asks this question when a
patient is chosen at the counter and `gateway.eligibility` already returns
`fund_code`; it was read and dropped. It is kept on the membership now, and
`route_in` - which is what the FINGERPRINT asks, and what the sidebar badge
asks on a timer - reads a column rather than a network.

THE PLANT is the shape the bug actually had: `route_in` ignores what they
said and falls through to the table. Nothing errors, a fund is returned, the
badge still draws - and the print goes to the wrong vault.
"""
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRATCH = pathlib.Path(
    os.environ.get("RX_GUARD_DB")
    or pathlib.Path(tempfile.gettempdir()) / "rx-theirfund.db")
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
sys.path.insert(0, str(ROOT / "backend"))

if SCRATCH.exists():
    SCRATCH.unlink()

from app import branch_scope, models, tenancy                # noqa: E402
from app.database import Base, SessionLocal, engine          # noqa: E402
from app.services import claim_switch                        # noqa: E402

Base.metadata.create_all(engine)

_NTH = 0


def build():
    """One administrator, two US dollar funds, and a member on the second.

    This is FBC's real shape and it is the one a currency cannot settle:
    FBCUZW and FBCMZW are both US dollar funds of one administrator, so
    "match the currency" picks whichever row was created first.
    """
    global _NTH
    _NTH += 1
    n = _NTH
    db = SessionLocal()
    with tenancy.unscoped(), branch_scope.every_branch():
        shop = models.Pharmacy(name=f"Fund Pharmacy {n}")
        db.add(shop)
        db.flush()
        tenancy.stamp(db)

        # Neither MedicalAid nor Funder is tenant-scoped: a scheme and its
        # funds are the switch's register, shared by every pharmacy on it.
        scheme = models.MedicalAid(name=f"FBC Health Insurance {n}",
                                   scheme_code=f"FBC{n}")
        db.add(scheme)
        db.flush()

        # The row somebody linked first, and the row the funder actually
        # answers on. Same administrator, same currency, same switch.
        linked = models.Funder(
            funder_id=f"NX_FBCM{n}", name="FBC Holdings Self-Managed (USD)",
            switch_id="HEALTH_263", switch_funder_code="FHI",
            switch_fund_code=f"FBCM{n}", currency_code="USD",
            medical_aid_id=scheme.id, active=True)
        named = models.Funder(
            funder_id=f"NX_FBCU{n}", name="FBC Health Insurance (USD)",
            switch_id="HEALTH_263", switch_funder_code="FHI",
            switch_fund_code=f"FBCU{n}", currency_code="USD",
            medical_aid_id=scheme.id, active=True)
        db.add_all([linked, named])
        db.flush()

        who = models.Patient(first_name="Tendai", last_name="Moyo",
                             medical_aid_id=scheme.id,
                             medical_aid_number="2017790694",
                             dependent_code="01", pharmacy_id=shop.id)
        db.add(who)
        db.commit()
        for row in (linked, named, who):
            db.refresh(row)
    return db, who, linked, named


def run() -> list[str]:
    wrong: list[str] = []
    db, who, linked, named = build()
    try:
        # ---- BEFORE THEY HAVE SAID ANYTHING ------------------------------
        #
        # Nothing is invented from an absence. With no answer on record the
        # table is all there is, and it still has to route - a patient whose
        # funder has never been asked must not be stuck at a counter.
        first = claim_switch.route_in(db, who, "USD")
        if not first.usable:
            wrong.append(
                f"a patient the funder has never been asked about cannot be "
                f"routed at all: {first.said!r}. An absent answer is not a "
                f"reason to hold a dispensing; the table is what it falls "
                f"back to.")

        # ---- ONCE THEY HAVE NAMED A FUND ---------------------------------
        who.funder_fund_code = (named.switch_fund_code or "").upper()
        db.commit()

        after = claim_switch.route_in(db, who, "USD")
        if not after.usable:
            wrong.append(
                f"naming the fund broke the routing entirely: {after.said!r}")
        elif after.funder.id != named.id:
            wrong.append(
                f"the funder said this membership is on "
                f"{named.switch_fund_code!r} and the route still goes to "
                f"{after.funder.switch_fund_code!r}. Both funds are this "
                f"administrator's and both are in US dollars, so the "
                f"currency settles nothing and the lower row id wins - "
                f"which is a guess. The print is matched against that fund's "
                f"vault and the claim settles into its account, and NOT ONE "
                f"print sent to the wrong fund has ever matched.")

        # ---- AND THE PRINT ASKS THE SAME QUESTION THE CLAIM DOES ---------
        #
        # `route_in` IS the fingerprint's router - `claiming_router` calls it
        # before any sale exists. A verify matched against one vault and a
        # claim filed against another is the worst of both: the counter is
        # told the patient is who they say they are, by a fund that is not
        # paying.
        for money in ("USD", ""):
            said = claim_switch.route_in(db, who, money)
            if not said.usable or said.funder.id != named.id:
                where = (said.funder.switch_fund_code if said.usable
                         else f"nowhere ({said.said!r})")
                wrong.append(
                    f"asked in {money!r} the route goes to {where}, not to "
                    f"the fund they named. The print and the claim both come "
                    f"through here and must land on one vault.")

        # ---- A FUND THEY NAME THAT REACHES NOBODY IS NOT A DEAD END ------
        #
        # Their answer naming a fund with no row, or a row pointing at the
        # simulator, is a reason to fall back to the table - not a reason to
        # stop claiming. Nothing is concluded from an absence.
        who.funder_fund_code = "NOSUCHFUND"
        db.commit()
        fallen = claim_switch.route_in(db, who, "USD")
        if not fallen.usable:
            wrong.append(
                f"a fund they named that has no row here stopped the claim "
                f"altogether: {fallen.said!r}. Their answer is better than "
                f"the table, and an answer this side cannot act on is worth "
                f"exactly what it was before - the table.")
    finally:
        db.close()
    return wrong


def plant() -> int:
    """route_in ignores what they said, which is what it used to do."""
    src = ROOT / "backend/app/services/claim_switch.py"
    was = src.read_text(encoding="utf-8", newline="")
    good = ('    named = str(getattr(patient, "funder_fund_code", "") '
            'or "").strip().upper()')
    if good not in was:
        print("PLANT CANNOT BE SET - the line it edits has moved:")
        print("  " + good.strip())
        return 1
    broken = was.replace(good, '    named = ""', 1)
    mine = pathlib.Path(tempfile.gettempdir()) / "rx-theirfund-plant.db"
    if mine.exists():
        mine.unlink()
    env = {**os.environ, "RX_GUARD_DB": str(mine),
           "DATABASE_URL": f"sqlite:///{mine.as_posix()}"}
    try:
        src.write_text(broken, encoding="utf-8", newline="")
        # `-B` and PYTHONDONTWRITEBYTECODE: the child imports the PLANTED
        # module and Python caches it, and the restored source can have the
        # same size and a timestamp inside the same second - so the cache
        # outlives the plant and the next honest run reads the planted code
        # out of __pycache__. Seen on 19 Nov 2026, as a guard failing
        # immediately after passing with correct source on disk.
        done = subprocess.run([sys.executable, "-E", "-B", str(__file__)],
                              capture_output=True, text=True, cwd=str(ROOT),
                              env={**env, "PYTHONDONTWRITEBYTECODE": "1"})
        if "FAIL" not in done.stdout:
            print("PLANT NOT CAUGHT - the fund they named was ignored and it "
                  "passed, or the re-check never ran:")
            print((done.stdout or done.stderr)[-700:])
            return 1
        print("plant caught:")
        for line in done.stdout.splitlines():
            if line.startswith("  ") and line.strip():
                print(line[:170])
                break
        return 0
    finally:
        src.write_text(was, encoding="utf-8", newline="")


if __name__ == "__main__":
    if "--plant" in sys.argv:
        raise SystemExit(plant())
    complaints = run()
    if complaints:
        print(f"\nFAIL  {len(complaints)} thing(s) wrong with which fund a "
              f"print and a claim are sent to\n")
        for c in complaints:
            print("  " + c)
        print()
        raise SystemExit(1)
    print("ok   the fund the funder named is the fund the print is matched "
          "against and the claim settles into, with no call to find it out")
