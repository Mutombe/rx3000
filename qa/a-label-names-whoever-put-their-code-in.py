"""The sticker names the person who entered a code, not the morning's sign-in.

REPORTED FROM THE COUNTER: "in the dispensary label, Dispensed by always
shows the person logged in instead of the person that did the last auth
code, before the script post."

WHAT WAS AND WAS NOT WRONG. The dispensing ROW was right the whole time -
`_dispense` records `dispensed_by_id=acting.id`, the confirmed person. What
was wrong was everything printed BEFORE that row exists, which on this screen
is the normal case: labels are pulled from the script while the bag is being
made up, there is no dispensing yet, and `_dispenser` fell back to
`get_current_user` - the machine's session, which on a shared till is whoever
opened the shop.

`services/at_the_counter` exists for exactly this: "the password says this
SESSION belongs to this machine; the code says this PERSON is standing here
NOW." A label is a thing a patient reads and an inspector asks about, so it
has to carry the second.

THE SAME FALLBACK WAS IN TWO MORE PLACES that print the same words - the A4
claim copy that goes to the funder, and the repack sticker. A guard that held
only the dispensing label would have left both, which is the shape of fault
`a-fix-that-covers-the-fallback-path-is-not-the-fix` is about.

    python -E qa/a-label-names-whoever-put-their-code-in.py [--plant]
"""
import os
import pathlib
import re
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
RX = ROOT / "backend/app/routers/prescriptions_router.py"
REPACK = ROOT / "backend/app/routers/repack_router.py"
fails: list[str] = []


def without_comments(src: str) -> str:
    """Comments stripped: this file's prose names what is being searched for."""
    return re.sub(r"(?m)^\s*#.*$", "", re.sub(r'"""[\s\S]*?"""', "", src))


def the_fallback_is_the_person_who_confirmed() -> None:
    db_path = pathlib.Path(tempfile.mkdtemp()) / "label.db"
    os.environ["DATABASE_URL"] = f"sqlite:///{db_path}"
    sys.path.insert(0, str(ROOT / "backend"))

    from app.database import Base, SessionLocal, engine        # noqa: E402
    from app.tenancy import set_current_pharmacy               # noqa: E402
    from app.models import Pharmacy, User                      # noqa: E402
    from app.routers.prescriptions_router import _dispenser    # noqa: E402

    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        shop = Pharmacy(name="Guard Pharmacy")
        db.add(shop)
        db.flush()
        set_current_pharmacy(shop.id)
        session_user = User(pharmacy_id=shop.id, username="tilluser",
                            full_name="Morning Signin", role="cashier",
                            password_hash="x")
        confirmed = User(pharmacy_id=shop.id, username="pharm",
                         full_name="Vanessa Tokonyai", role="pharmacist",
                         password_hash="x")
        db.add_all([session_user, confirmed])
        db.commit()

        # NO DISPENSING YET, which is how a label is printed while the bag is
        # being made up. This is the case the counter reported.
        said = _dispenser(None, confirmed)
        if said != "Vanessa Tokonyai":
            fails.append(
                f"a label printed before the script is posted said {said!r}. "
                f"It must name whoever last entered a code - the session is "
                f"the machine's, not a person's")
        if said == "Morning Signin":
            fails.append("the label named the morning's sign-in, which is "
                         "the reported fault exactly")

        # ONCE THE ROW EXISTS it is the answer, and it already was.
        class _Row:
            dispensed_by = confirmed
            pharmacist_initial = ""
        if _dispenser(_Row(), session_user) != "Vanessa Tokonyai":
            fails.append("a posted dispensing stopped naming its own "
                         "recorded dispenser")
    finally:
        db.close()


def every_printed_by_line_resolves_the_actor() -> None:
    """All three places that print these words, not just the one reported."""
    rx = without_comments(RX.read_text(encoding="utf-8", errors="replace"))
    repack = without_comments(REPACK.read_text(encoding="utf-8", errors="replace"))

    if "def _dispenser(dispensing, acting)" not in rx:
        fails.append("`_dispenser` no longer takes the acting person, so its "
                     "fallback is the session again")
    # THE CALL SITE, NOT THE DEFINITION. Searching for the bare call matched
    # `def _dispenser(dispensing, acting)` itself, so a planted call site -
    # the actual bug - sailed straight past this check. The field name is
    # what makes it the call.
    if "dispensed_by=_dispenser(dispensing, acting)" not in rx:
        fails.append("the label route no longer passes the acting person to "
                     "`_dispenser`, so the sticker is built from the session")

    for name, src in (("the label route", rx), ("the repack router", repack)):
        if "auth.acting_user" not in src:
            fails.append(f"{name} never resolves `auth.acting_user`, so "
                         f"nothing on it can name who entered a code")

    if "dispensed_by=(acting.full_name or acting.username)" not in rx:
        fails.append("the A4 claim copy still names the session user, and it "
                     "goes to the funder and the inspector")
    if "row.made_by.full_name" not in repack:
        fails.append("the repack sticker does not name who made the pack, "
                     "though `Repack.made_by_id` records it")


def main() -> int:
    the_fallback_is_the_person_who_confirmed()
    every_printed_by_line_resolves_the_actor()
    if fails:
        print("a label does not name whoever put their code in:")
        for f in fails:
            print("  -", f)
        return 1
    print("ok a sticker printed before the post names whoever last entered a")
    print("   code, a posted one names its recorded dispenser, and the claim")
    print("   copy and the repack sticker agree")
    return 0


def plant() -> int:
    was = RX.read_bytes()
    text = was.decode("utf-8")
    # THE REAL FAULT, and only it: build the label from the session user.
    # An earlier version of this plant also made a harmless second edit,
    # which meant `broken != text` held even when THIS replacement missed -
    # so the plant reported itself set while changing nothing that matters.
    broken = text.replace("dispensed_by=_dispenser(dispensing, acting),",
                          "dispensed_by=_dispenser(dispensing, user),", 1)
    if broken == text:
        print("plant could not be set: the label's call to `_dispenser` was "
              "not found", file=sys.stderr)
        return 1
    try:
        RX.write_bytes(broken.encode("utf-8"))
        res = subprocess.run(
            [sys.executable, "-B", "-E", str(pathlib.Path(__file__).resolve())],
            capture_output=True, text=True, cwd=str(ROOT),
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    finally:
        RX.write_bytes(was)
    out = res.stdout + res.stderr
    if res.returncode == 0:
        print("PLANT NOT CAUGHT: the label was built from the session user "
              "and the guard passed anyway", file=sys.stderr)
        print(out, file=sys.stderr)
        return 1
    first = next((l for l in out.splitlines() if l.strip().startswith("-")), "")
    print("plant caught:", first.strip(" -") or out.strip().splitlines()[-1])
    return 0


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else main())
