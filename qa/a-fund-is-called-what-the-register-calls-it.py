"""A fund is called what NH263's register calls it, and a scheme says which
fund it reaches.

WHAT THIS IS ABOUT. On 17 November 2026 fifty-seven funder rows on the live
estate were renamed into "one readable style" - "(USD)" and "(ZWG)" appended
to names that already said it or did not need it, and in one case a name
changed outright: their "Health4U" became "Bonvie Health4U (ZWG)". Reported
from the counter two days later:

    "could you have not named some funders correctly, like in terms of their
    literal display name, we dont want to mislead the pharmacists"

`nexus_funders.load()` refreshed the three codes on every boot and never the
name, so a row created once kept whatever it was created with for ever and
the register could not correct it.

THE OTHER HALF, which is what the same message was actually looking for:

    "I was looking for CellMed Zesa and i couldnt see it in the dropdown,
    all dropdown"

It was in the dropdown. The dropdown lists `medical_aids`, which carries the
PHARMACY's name for a scheme, and at Care Xpress that name is "Cellmed Zwl
Manual". Nineteen of their funds are reachable only under a name that is not
the fund's, and one pair is a trap on its own: "Generation Health Usd" is
their Generation Health LITE, two rows below "Generation Health USD" which is
the other fund entirely. So the fund travels with the scheme and the pickers
show it and search it.

WHAT IS NOT ASSERTED HERE. Not the wording of any label - `schemeHint` can be
laid out however it reads best. What is asserted is that the register wins on
the name, and that a scheme can say which fund it reaches without anybody
asking a second question.
"""
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRATCH = pathlib.Path(
    os.environ.get("RX_GUARD_DB")
    or pathlib.Path(tempfile.gettempdir()) / "rx-fundname.db")
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
sys.path.insert(0, str(ROOT / "backend"))

if SCRATCH.exists():
    SCRATCH.unlink()

from app import branch_scope, models, nexus_funders, tenancy  # noqa: E402
from app.database import Base, SessionLocal, engine           # noqa: E402

Base.metadata.create_all(engine)


def run() -> list[str]:
    wrong: list[str] = []

    # ---- 1. THEIR NAMES ARE DISTINCT ------------------------------------
    #
    # This is the precondition for the register being allowed to win. If two
    # of their funds shared a name, dropping a currency suffix we had added
    # would leave a pharmacist choosing between two identical lines - so the
    # check that the suffix is unnecessary is this one, not an opinion.
    seen: dict = {}
    for name, currency, _funder, _sub, fund in nexus_funders.FUNDS:
        if name in seen:
            wrong.append(
                f"two of their funds are both called {name!r} "
                f"({seen[name]} and {fund}), so the name alone cannot tell "
                f"them apart and dropping a currency suffix would leave a "
                f"pharmacist guessing.")
        seen[name] = fund

    # ---- 2. THE REGISTER WINS ON THE NAME --------------------------------
    db = SessionLocal()
    try:
        with tenancy.unscoped(), branch_scope.every_branch():
            shop = models.Pharmacy(name="Register Pharmacy")
            db.add(shop)
            db.flush()
            tenancy.stamp(db)

            nexus_funders.load(db)
            db.commit()

            theirs, _cur, _f, _s, code = nexus_funders.FUNDS[0]
            row = (db.query(models.Funder)
                   .filter(models.Funder.switch_fund_code == code).first())
            if row is None:
                wrong.append(
                    f"loading their register did not produce a row for "
                    f"{code}, so nothing below can be checked.")
                return wrong

            # Rename it the way the live estate was renamed, then reload.
            row.name = f"{theirs} (USD) [renamed by us]"
            db.commit()
            nexus_funders.load(db)
            db.commit()
            db.refresh(row)
            if row.name != theirs:
                wrong.append(
                    f"a fund renamed here stayed renamed through a reload of "
                    f"their register: it is {row.name!r} and their register "
                    f"calls it {theirs!r}. The register is the authority for "
                    f"the name exactly as it is for the three codes, or a "
                    f"pharmacist is reading a name only this product uses.")

            # A reload must not be destructive about anything else.
            if not row.switch_fund_code or not row.switch_funder_code:
                wrong.append(
                    "refreshing the name cleared one of the codes, which is "
                    "the one thing a reload exists to deliver.")

            # ---- 3. A SCHEME SAYS WHICH FUND IT REACHES -------------------
            #
            # Through the route a picker actually reads, because the fund is
            # useless to a dispenser if it only exists in the database.
            scheme = models.MedicalAid(name="Cellmed Zwl Manual",
                                       scheme_code="CELLZWL")
            lonely = models.MedicalAid(name="Paper Only Scheme",
                                       scheme_code="PAPER")
            db.add_all([scheme, lonely])
            db.flush()
            row.medical_aid_id = scheme.id
            db.commit()

            from app.routers import patients_router
            listed = {a.name: a for a in
                      patients_router.list_medical_aids(db=db)}

            said = listed.get("Cellmed Zwl Manual")
            if said is None:
                wrong.append("the scheme list did not return the scheme.")
            elif (said.fund_name or "") != theirs:
                wrong.append(
                    f"a scheme the pharmacy calls 'Cellmed Zwl Manual' comes "
                    f"back saying its fund is {said.fund_name!r}, not "
                    f"{theirs!r}. A dispenser choosing it cannot tell which "
                    f"of their sixty-one funds the claim will go to, and "
                    f"that is how somebody picks Generation Health Lite "
                    f"meaning Generation Health.")
            elif not said.fund_code:
                wrong.append(
                    "the scheme names its fund but not its fund code, so "
                    "nothing can be checked against their register.")

            # ---- 4. NO FUND IS AN ABSENCE, NOT A PLACEHOLDER --------------
            none = listed.get("Paper Only Scheme")
            if none is None:
                wrong.append("a scheme with no fund vanished from the list.")
            else:
                for field in ("fund_name", "fund_code", "fund_currency"):
                    value = getattr(none, field, "") or ""
                    if value:
                        wrong.append(
                            f"a scheme with no fund linked came back with "
                            f"{field}={value!r}. A scheme the pharmacy bills "
                            f"on paper is an ordinary thing and must say "
                            f"nothing rather than borrow somebody's fund.")
    finally:
        db.close()
    return wrong


def plant() -> int:
    """load() goes back to leaving the name alone, which is what it did."""
    src = ROOT / "backend/app/nexus_funders.py"
    was = src.read_text(encoding="utf-8", newline="")
    # No trailing newline in the needle: this file is CRLF on disk and is read
    # verbatim, so a bare "\n" here would match nothing at all.
    good = "        row.name = name"
    if was.count(good) != 1:
        print("PLANT CANNOT BE SET - the line it edits has moved:")
        print("  " + good.strip())
        return 1
    broken = was.replace(good, "        pass  # the register is ignored", 1)
    mine = pathlib.Path(tempfile.gettempdir()) / "rx-fundname-plant.db"
    if mine.exists():
        mine.unlink()
    env = {**os.environ, "RX_GUARD_DB": str(mine),
           "DATABASE_URL": f"sqlite:///{mine.as_posix()}"}
    try:
        src.write_text(broken, encoding="utf-8", newline="")
        # A fresh process, because this one has already imported the module
        # and rewriting an imported file proves nothing.
        # `-B` and PYTHONDONTWRITEBYTECODE: the child imports the PLANTED
        # module and Python caches it, and the restored source can have the
        # same size and a timestamp inside the same second - so the cache
        # outlives the plant and the next honest run reads the planted code
        # out of __pycache__. Seen on 19 Nov 2026, as a guard failing
        # immediately after passing with correct source on disk.
        done = subprocess.run([sys.executable, "-E", "-B",
                               str(pathlib.Path(__file__))],
                              capture_output=True, text=True, cwd=str(ROOT),
                              env={**env,
                                   "PYTHONDONTWRITEBYTECODE": "1"})
        if "FAIL" not in done.stdout:
            print("PLANT NOT CAUGHT - a fund kept a name this product "
                  "invented and it passed, or the re-check never ran:")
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
        print(f"\nFAIL  {len(complaints)} thing(s) wrong with what a fund is "
              f"called and what a scheme says it reaches\n")
        for c in complaints:
            print("  " + c)
        print()
        raise SystemExit(1)
    print("ok   a fund is called what their register calls it, and a scheme "
          "says which fund it reaches without anybody asking twice")
