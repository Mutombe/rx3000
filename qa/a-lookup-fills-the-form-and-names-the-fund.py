"""What the funder sends reaches the form, and the fund is named.

WHAT WAS REPORTED, ANGRILY AND FAIRLY

    "i searched with medical aid number and selected the medical aid and i
     only got the main member instead of all the member list"

    "the usd Vanessa is still using ZWG funder and all people in her
     medical aid when i search them, which is wrong of course"

    "when add the the medical aid number nad medical aid in the patient
     adding modal i still dont see more metadata coming"

WHAT WAS ACTUALLY TRUE, CHECKED AGAINST PRODUCTION

  THE MEMBER LIST. For membership 14305110 First Mutual return exactly one
  beneficiary - ARNOLD MUNODAWASHE KUNAKA, suffix 00, principal. One name
  is their answer, not a truncation of ours. The sweep asked once and got
  a roster of one.

  THE FUND. The patient record sits on aid #7, FIRST MUTUAL HEALTH ZWG,
  whose funder row is FMHZW/ZWG. The funder places that membership on
  FMGUZW, which this register calls FMH GOLD USD. Routing has preferred
  the funder's answer for some time, so the claim went to the US dollar
  fund and was paid in US dollars - but every word on screen came off the
  picked row, so it read as the system choosing ZWG. The fund was right
  and the LABEL was wrong, which is a real fault: a dispenser cannot act
  on a fund nothing names.

  THE METADATA. The server was already returning title, gender, date of
  birth, identity number, phone, email and address. `takeWhatTheyKnow`
  offered four of them to the form and dropped the rest - the address in
  particular, two lines from the box it belonged in.

So one of the three was the funder's own answer, and two were ours.
"""
from __future__ import annotations

import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRATCH = (pathlib.Path(tempfile.gettempdir())
           / f"rx-lookup-form-{os.getpid()}.db")
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
sys.path.insert(0, str(ROOT / "backend"))
if SCRATCH.exists():
    SCRATCH.unlink()

from app import models, tenancy                                # noqa: E402
from app.database import Base, engine, job_session             # noqa: E402
from app.services import member_identify                       # noqa: E402

Base.metadata.create_all(engine)

FORM = "frontend/src/components/PatientForm.tsx"
CHOOSER = "frontend/src/components/WhichDependant.tsx"

#: The boxes on the patient form a medical aid can actually fill.
FROM_THE_FUNDER = ("date_of_birth", "id_number", "phone", "email", "address")


def checks() -> list[str]:
    wrong: list[str] = []

    def say(ok: bool, what: str) -> None:
        print(("  OK   " if ok else "   X   ") + what)
        if not ok:
            wrong.append(what)

    db = job_session()
    shop = models.Pharmacy(name="Rushinga Pharmacies")
    db.add(shop)
    db.commit()
    tenancy.set_current_pharmacy(shop.id)

    # ---- 1. A FUND CODE HAS A NAME -----------------------------------
    aid = models.MedicalAid(name="FIRST MUTUAL HEALTH ZWG",
                            scheme_code="FMHZWG", currency_code="ZWG")
    db.add(aid)
    db.commit()
    db.add(models.Funder(funder_id="FMGU", medical_aid_id=aid.id,
                         name="FMH GOLD USD", switch_fund_code="FMGUZW",
                         switch_funder_code="FMH", switch_id="HEALTH_263",
                         currency_code="USD", active=True))
    db.commit()

    say(member_identify._fund_called(db, "FMGUZW") == "FMH GOLD USD",
        f"the fund the funder named has a name, not just a code "
        f"(got {member_identify._fund_called(db, 'FMGUZW')!r})")
    say(member_identify._fund_called(db, "fmguzw") == "FMH GOLD USD",
        "and the code is matched however it is cased")
    say(member_identify._fund_called(db, "NOPE99") == "",
        "a fund this register does not hold is left unnamed rather than "
        "invented, because that is the case worth seeing")

    # ---- 2. THE FORM TAKES EVERY BOX A FUNDER CAN FILL ---------------
    form = (ROOT / FORM).read_text(encoding="utf-8")
    at = form.index("function takeWhatTheyKnow")
    body = form[at:form.index("const give", at)]
    missed = [f for f in FROM_THE_FUNDER if f'"{f}"' not in body]
    say(not missed,
        f"the patient form accepts every field the funder sends "
        f"(dropped: {missed or 'none'})")

    chooser = (ROOT / CHOOSER).read_text(encoding="utf-8")
    say("address?: string;" in chooser,
        "and the type carrying them to it has the address, which came "
        "back in every reply and was never read")

    # ---- 3. THE ANSWER SAYS WHICH FUND IT CAME FROM ------------------
    # EVERY SCREEN THAT ASKS, NOT ONE OF THEM.
    #
    # This was wired into the patient form and nowhere else, and reported
    # back as not working - correctly, because the two screens a counter
    # actually searches from are the card chooser in the dispensary and
    # the dependant picker beside it. A fix on one screen out of three
    # reads exactly like no fix at all, and the guard said it was done.
    # A screen either DRAWS the line or PASSES what the line needs, and
    # the two obligations are checked separately. An `or` across both let
    # a plant that gutted the type pass, because another mention of the
    # same word survived further down the file - which is the same shape
    # of mistake as the fix itself.
    DRAWS = {
        "the dependant picker": (CHOOSER, "aidName"),
        "the card chooser":
            ("frontend/src/components/WhoHoldsThisCard.tsx", "aidLabel"),
    }
    for what, (path, against) in DRAWS.items():
        text = (ROOT / path).read_text(encoding="utf-8")
        knows = "fund_name?: string;" in text
        compares = (f"{against}.toUpperCase()" in text
                    and "fund_name.toUpperCase()" in text)
        say(knows and compares,
            f"{what} carries the fund's name and compares it with the row "
            f"that was picked (knows: {knows}, compares: {compares})")

    PASSES = {"the patient form": FORM,
              "the dispensary console": "frontend/src/pages/Dispense.tsx"}
    for what, path in PASSES.items():
        text = (ROOT / path).read_text(encoding="utf-8")
        say("aidName={" in text,
            f"{what} tells the picker which row was chosen, or the line "
            f"can never be drawn there")
    # THE WIRING, NOT THE WORD. A check for "fund_name" anywhere in the
    # file passes just as happily when the key is returned as "" - which
    # is exactly the regression worth catching, because the screen then
    # silently stops naming the fund and nothing looks broken.
    service = (ROOT / "backend/app/services/member_identify.py").read_text(
        encoding="utf-8")
    say('"fund_name": _fund_called(db, fund_code)' in service,
        "the server resolves the fund's name into its answer, rather than "
        "carrying the key with nothing in it")

    db.close()
    return wrong


PLANTS = {
    "nofundname": ("backend/app/services/member_identify.py",
                   '        "fund_name": _fund_called(db, fund_code),',
                   '        "fund_name": "",'),
    "dropaddress": ("frontend/src/components/PatientForm.tsx",
                    '      ["address", theirs.address, "address"],',
                    ""),
    "onescreenonly": ("frontend/src/components/WhoHoldsThisCard.tsx",
                      "  fund_name?: string;",
                      "  fund_name_removed?: string;"),
    "guessafund": ("backend/app/services/member_identify.py",
                   '    return str(getattr(row, "name", "") or "") '
                   'if row is not None else ""',
                   '    return (str(getattr(row, "name", "") or "")\n'
                   '            if row is not None else wanted)'),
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
        print(f"\nFAIL the counter is retyping what the funder sent, or "
              f"reading a fund that is not theirs ({len(wrong)} wrong)")
        return 1
    print("\nok   the funder's answer fills the form, and the fund it came "
          "from is named rather than guessed from the row")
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
