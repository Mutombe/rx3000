"""The claim form a patient is handed carries the pharmacy's number.

ASKED FOR: "we should also have pharmacy numbes in the claim form/
[downloaded and print], when the claim form is downloaded [PHARMACY No.]".

THE BOX WAS ALWAYS THERE. `claim_form` has drawn a "PHARMACY No." caption
and reserved a box for it since the layout was written. What filled it was
`claimform.pharmacy_no` - the stationery setting - and on this
installation that has never been typed in. So the form printed with the
box blank, on every claim handed to a patient.

THE NUMBER WAS ALWAYS HELD. `company.ahfoz_number` is the pharmacy's
AHFoZ number, it has been set since October, and it is what every live
claim is filed under. Two names for one fact, and the form read the empty
one.

IT IS NOW FOUND THE WAY A CLAIM FINDS IT. `claim_switch.provider_at`
already resolves this and argues for the order at length: a branch's own
AHFoZ number beats the company's, and the company's beats one typed for
stationery, because AHFoZ issue per premises and a group holds several.
Asking the same question a second way is how two numbers come to
disagree. The stationery setting stays as the fallback, so an
installation that only has that is unchanged.

CAREXPRESS HAS AN AHFoZ NUMBER ONLY - 270822. There is no group practice
number, and a practice number is a doctor's. See
`a-practice-number-is-a-doctors`.
"""
from __future__ import annotations

import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRATCH = (pathlib.Path(tempfile.gettempdir())
           / f"rx-claimform-no-{os.getpid()}.db")
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
sys.path.insert(0, str(ROOT / "backend"))
if SCRATCH.exists():
    SCRATCH.unlink()

from app import models, tenancy                                # noqa: E402
from app.database import Base, engine, job_session             # noqa: E402
from app.routers.settings_router import forget_settings        # noqa: E402
from app.services import claim_switch, config                  # noqa: E402

Base.metadata.create_all(engine)

ROUTER = "backend/app/routers/prescriptions_router.py"


def resolved(db) -> str:
    """Exactly the expression the claim form now uses."""
    return ((claim_switch.provider_at(db) or {}).get("ahfoz_number")
            or config.text(db, "claimform.pharmacy_no", ""))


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

    # ---- 1. PRODUCTION'S OWN STATE: AHFoZ held, stationery blank -----
    db.add(models.Setting(key="company.ahfoz_number", value="270822",
                          pharmacy_id=shop.id))
    db.commit()
    forget_settings(db)
    got = resolved(db)
    say(got == "270822",
        f"the form prints the AHFoZ number where only that is held "
        f"(got {got!r}) - which is this pharmacy's exact state, and the "
        f"box was blank before")

    # ---- 2. THE STATIONERY SETTING STILL WINS WHERE IT IS ALL THERE IS
    db.query(models.Setting).filter(
        models.Setting.key == "company.ahfoz_number").delete()
    db.add(models.Setting(key="claimform.pharmacy_no", value="99881",
                          pharmacy_id=shop.id))
    db.commit()
    # `_settings_now` holds every setting on the session for the life of
    # a request. A test that edits one mid-run has to do what the next
    # request would, or it reads the answer to the previous question.
    forget_settings(db)
    got = resolved(db)
    say(got == "99881",
        f"an installation that only typed it on the stationery setting is "
        f"unchanged (got {got!r})")

    # ---- 3. NOTHING HELD IS BLANK, NOT A GUESS ----------------------
    db.query(models.Setting).delete()
    db.commit()
    # `_settings_now` holds every setting on the session for the life of
    # a request. A test that edits one mid-run has to do what the next
    # request would, or it reads the answer to the previous question.
    forget_settings(db)
    got = resolved(db)
    say(got == "",
        f"a pharmacy that has told us no number prints none, rather than "
        f"a number belonging to somebody else (got {got!r})")

    # ---- 4. ONE RESOLVER, NOT TWO -----------------------------------
    text = (ROOT / ROUTER).read_text(encoding="utf-8")
    say("claim_switch.provider_at(db) or {}).get(\"ahfoz_number\")" in text,
        "the form asks the same resolver a claim asks, so the number on "
        "the paper and the number on the wire cannot disagree")

    db.close()
    return wrong


PLANTS = {
    "stationeryonly": (ROUTER,
                       '            (claim_switch.provider_at(db) or {})'
                       '.get("ahfoz_number")\n            or ',
                       '            '),
    "guessone": ("backend/app/services/claim_switch.py",
                 '    for key in ("company.ahfoz_number", '
                 '"claimform.pharmacy_no"):',
                 '    for key in ("claimform.pharmacy_no",):'),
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
        print(f"\nFAIL the claim form is handed over without the pharmacy's "
              f"number ({len(wrong)} wrong)")
        return 1
    print("\nok   the claim form carries the number the claim itself is "
          "filed under")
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
