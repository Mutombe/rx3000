# -*- coding: utf-8 -*-
"""What a dispenser corrects after a reversal reaches the script.

WHAT WENT WRONG

Reversing a claim brings the script straight back to the console so the person
who got it wrong can fix it with the patient still at the counter. That is the
whole reason the reversal is offered there. The console then let them change
anything - the quantity, the directions, the diagnosis, whether the line is on
the aid - and add medicines, and drew all of it on the table.

One of those reached the server: a swapped medicine. `Dispense.tsx` filtered
for rows whose product no longer matched the line they came from, corrected
those through `/alter`, and sent nothing else. It then joined the screen to the
script BY PRODUCT and dispensed the script's own figures. So the second claim
went out carrying the first claim's lines.

An addition was worse than ignored. A row with no `item_id` is on no script, so
the join dropped it - and because the refusal that would have said so only fires
when NOTHING matches, one untouched row left on the table was enough to make the
whole thing silent. The dispenser watched a medicine they had added go to the
funder as if it were not there.

Measured on production, 16 December 2026: **250 claims reversed since 14
November, 175 scripts behind them, and `script_changes` holding 40 rows in
total - nought of them a quantity, a direction, a diagnosis or a supply day.**

WHAT HOLDS IT NOW

`POST /prescriptions/{rx_id}/revise` takes the table as the dispenser has it
and writes every difference, additions included, under ONE step-up - because
`require_step_up` issues a single-use grant and a loop over `/alter` asks for a
code per line with somebody waiting.

Run: python qa/a-correction-at-the-counter-reaches-the-claim.py [--plant]
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from datetime import UTC, date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONSOLE = ROOT / "frontend" / "src" / "pages" / "Dispense.tsx"
ROUTER = ROOT / "backend" / "app" / "routers" / "dispensing_extras_router.py"

sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")

SCRATCH = Path(tempfile.gettempdir()) / "a-correction-reaches-the-claim.db"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = "sqlite:///" + str(SCRATCH).replace("\\", "/")
os.environ.setdefault("SECRET_KEY", "a-guard-key-nobody-ships")


def _read(path: Path) -> str:
    return path.open(encoding="utf-8", newline="").read()


def _behaviour() -> list[str]:
    """Put a script through a revision and read what the script says after."""
    from app import tenancy                                       # noqa: E402
    from app.database import Base, engine, SessionLocal           # noqa: E402
    from app.models import (Branch, Dispensing, Patient, Pharmacy,  # noqa: E402
                            Prescription, PrescriptionItem, Product,
                            ScriptChange, User)
    from app.routers.dispensing_extras_router import (ReviseLine,  # noqa: E402
                                                      revise_script)
    from app.services import sig                                  # noqa: E402
    from fastapi import HTTPException                             # noqa: E402

    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    tenancy.stamp(db)
    tenancy.set_current_pharmacy(1)

    # A SHOP AND A BRANCH FIRST, or SQLite refuses the first tenanted row
    # with a foreign key error and the guard reads as a product fault.
    db.add(Pharmacy(id=1, name="Guard Pharmacy"))
    db.flush()
    db.add(Branch(id=1, pharmacy_id=1, code="GRD", name="Guard Branch"))
    # FLUSHED BEFORE THE USER, which points at it. Without this SQLite answers
    # "FOREIGN KEY constraint failed" on the user insert and the guard reads
    # as a product fault rather than as its own fixture.
    db.flush()
    user = User(id=1, pharmacy_id=1, branch_id=1, username="guard",
                full_name="Guard Dispenser", role="pharmacist",
                password_hash="x", active=True)
    db.add(user)
    was = Product(id=1, pharmacy_id=1, name="GUARD AMLODIPINE 5MG",
                  unit_price=4.0, quantity_on_hand=100, schedule=2)
    extra = Product(id=2, pharmacy_id=1, name="GUARD TELMISARTAN 40MG",
                    unit_price=6.0, quantity_on_hand=100, schedule=2)
    db.add_all([was, extra])
    patient = Patient(id=1, pharmacy_id=1, first_name="Guard",
                      last_name="Patient")
    db.add(patient)
    db.flush()
    rx = Prescription(id=1, pharmacy_id=1, patient_id=1, status="active",
                      rx_number="RXGUARD1", date_prescribed=date.today(),
                      notes="")
    db.add(rx); db.flush()
    line = PrescriptionItem(id=1, prescription_id=1, product_id=1, quantity=30,
                            dosage_instructions="ONE DAILY",
                            icd10_code="Z76.9", repeats_allowed=0,
                            repeats_used=0)
    db.add(line); db.commit()

    out: list[str] = []

    #: Exactly what a dispenser does after a reversal: correct the quantity,
    #: correct the directions, correct the diagnosis, and add the medicine
    #: they had forgotten.
    said = revise_script(
        1,
        lines=[ReviseLine(item_id=1, product_id=1, quantity=60,
                          dosage_instructions="TWO DAILY", icd10_code="I10",
                          no_claim=False),
               ReviseLine(item_id=None, product_id=2, quantity=28,
                          dosage_instructions="ONE AT NIGHT",
                          icd10_code="I10", no_claim=False)],
        reason="Guard revision", db=db, user=user, _grant=None)
    if not said.get("revised"):
        out.append(f"a revision that changed four things reported nothing: "
                   f"{said}")

    db.expire_all()
    rx = db.get(Prescription, 1)
    lines = sorted(rx.items, key=lambda i: i.id)
    if len(lines) != 2:
        out.append(f"the added medicine is not on the script: it has "
                   f"{len(lines)} line(s), not 2. A row the dispenser typed "
                   f"was shown on the table and dropped on the way to the "
                   f"claim.")
    first = db.get(PrescriptionItem, 1)
    if first.quantity != 60:
        out.append(f"the corrected quantity did not reach the script: it "
                   f"still says {first.quantity}, not 60, so the claim bills "
                   f"what was wrong.")
    # THE DIRECTIONS AS THE PRODUCT WRITES THEM, not as they were typed.
    # `sig.expand` is what turns a dispenser's shorthand into a label, and it
    # finishes the sentence - "TWO DAILY" is stored as "TWO DAILY." - so an
    # exact match here would be a guard about punctuation.
    if "TWO DAILY" not in (first.dosage_instructions or "").upper():
        out.append(f"the corrected directions did not reach the script: "
                   f"{first.dosage_instructions!r}")
    if (first.icd10_code or "") != "I10":
        out.append(f"the corrected diagnosis did not reach the script: "
                   f"{first.icd10_code!r}, so the funder adjudicates the line "
                   f"against the old one.")
    added = [i for i in lines if i.product_id == 2]
    if added and added[0].quantity != 28:
        out.append(f"the added line went on with the wrong quantity: "
                   f"{added[0].quantity}")

    # EVERY CORRECTION IS ON THE TRAIL. A silent edit to a captured script is
    # indistinguishable from a mistake, which is why `/alter` writes these and
    # why a second way in must write them too.
    fields = {c.field for c in db.query(ScriptChange).all()}
    for wanted in ("quantity", "dosage_instructions", "icd10_code",
                   "line added"):
        if wanted not in fields:
            out.append(f"the revision wrote no ScriptChange for {wanted!r}, "
                       f"so the trail cannot say what was corrected. Recorded: "
                       f"{sorted(fields)}")

    # THE DIRECTIONS ARE EXPANDED ONCE, AND THIS GUARD PASSED WHILE THEY
    # WERE NOT.
    #
    # `sig.expand` is not idempotent, and the pharmacy's own book is why:
    # `10ml` expands to "take 10ml (two medicine spoons)", so the expansion
    # CONTAINS ITS OWN TRIGGER. Run over text that has already been expanded
    # it finds `10ml` again and adds another "TAKE" and another "(TWO
    # MEDICINE SPOONS)". A label came off a roll at Chinamano reading "TAKE
    # TAKE TAKE 10ML (TWO MEDICINE SPOONS) (TWO MEDICINE SPOONS)", on a
    # bottle a patient took home. Twelve of their codes re-trigger.
    #
    # The earlier version of this check used "TWO DAILY", which happens to
    # be stable under expansion, so it agreed with a product that was
    # mangling every liquid. A guard that only tries the easy string is a
    # guard that passes while the counter is printing nonsense.
    from app.models import DosageAbbreviation
    db.add(DosageAbbreviation(code="10ml",
                              expansion="take 10ml (two medicine spoons)",
                              active=True))
    db.commit()
    # `sig.table` CACHES THE BOOK ON THE SESSION, once per request, so a row
    # added after the first expansion in this process is invisible. Dropping
    # the cached copies is what makes this guard test the book it just wrote
    # rather than the empty one it started with.
    for key in [k for k in list(db.info) if isinstance(k, tuple)
                and k and k[0] == "sig_table"]:
        db.info.pop(key, None)
    # AND THE SHIPPED BOOK IS A MODULE GLOBAL, stamped and reused across
    # sessions. Clearing the per-session cache alone left the process-wide
    # one holding the empty book it built a moment ago, and this guard
    # reported that the trap could not be reproduced - which is itself the
    # shape of mistake it exists to catch.
    sig._SHIPPED = None
    sig._SHIPPED_STAMP = None
    once = sig.expand(db, "10ml tds")
    if "10ML" not in once.upper():
        out.append(f"the guard's own abbreviation did not take effect: "
                   f"{once!r} - this check is not testing expansion at all")
    elif sig.expand(db, once) == once:
        out.append(f"this pharmacy's book no longer re-triggers, so the "
                   f"trap this checks for cannot be reproduced: {once!r}")
    else:
        first = db.get(PrescriptionItem, 1)
        first.dosage_instructions = once
        db.commit()
        # The console sends back exactly what it was given.
        revise_script(
            1,
            lines=[ReviseLine(item_id=1, product_id=1, quantity=60,
                              dosage_instructions=once, icd10_code="I10")],
            reason="Guard revision", db=db, user=user, _grant=None)
        db.expire_all()
        after = (db.get(PrescriptionItem, 1).dosage_instructions or "")
        if after != once:
            out.append(f"directions that were not edited were expanded "
                       f"again: {once!r} became {after!r}. Every save adds "
                       f"another TAKE and another bracket, and the label on "
                       f"the bottle carries them.")

    # A ROW THAT NAMES NO LINE IS NOT A NEW MEDICINE IF THE SCRIPT HAS IT.
    #
    # THIS IS THE ONE THAT REACHED A COUNTER. `adoptIds` on the console is a
    # React state update and the dispensing walk reads the snapshot it was
    # handed, so on a script it has only just created every row still has no
    # `item_id`. `/revise` trusted `item_id` alone, read all of them as
    # additions, and gave the script a second copy of every line: one
    # medicine typed became two, and a USD 1.00 script was claimed as USD
    # 2.00. Shipped in 1.8.218 and found the same morning.
    before = len(db.get(Prescription, 1).items)
    revise_script(
        1,
        lines=[ReviseLine(item_id=None, product_id=1, quantity=60,
                          dosage_instructions="TWO DAILY", icd10_code="I10")],
        reason="Guard revision", db=db, user=user, _grant=None)
    db.expire_all()
    after = db.get(Prescription, 1).items
    if len(after) != before:
        out.append(f"a row carrying no item_id was added as a NEW line even "
                   f"though the script already holds that medicine: "
                   f"{before} line(s) became {len(after)}. One medicine typed "
                   f"becomes two, and the claim is for twice the money.")

    # AND AN UNTOUCHED SCRIPT MUST NOT LOOK CORRECTED.
    #
    # The console decides whether to revise at all by comparing the table with
    # the script, and the directions it holds came FROM the script - already
    # expanded. So `sig.expand` has to leave an expanded sentence alone. If it
    # ever stopped doing that, every reopened script would read as changed and
    # every Finish would demand a step-up code for a correction nobody made.
    from app.services import sig                                  # noqa: E402
    once = sig.expand(db, "ONE DAILY")
    if sig.expand(db, once) != once:
        out.append(f"sig.expand is not idempotent - {once!r} becomes "
                   f"{sig.expand(db, once)!r} - so a script reopened and not "
                   f"touched reads as corrected, and Finish asks for a code "
                   f"every time.")

    # AND IT REFUSES WHAT IT IS NOT SAFE TO DO. With medicine already out of
    # the door there is a register to contradict and stock to put back, and
    # this endpoint knows none of that - `/alter` does.
    db.add(Dispensing(prescription_item_id=1, dispensed_by_id=1, quantity=30,
                      pharmacy_id=1,
                      # Timezone-aware on purpose: a guard that prints a
                      # deprecation warning on every run stops being read.
                      dispensed_at=datetime.now(UTC).replace(tzinfo=None),
                      is_repeat=False))
    db.commit()
    try:
        revise_script(1, lines=[ReviseLine(item_id=1, product_id=1,
                                           quantity=90)],
                      reason="Guard revision", db=db, user=user, _grant=None)
        out.append("a script with a dispensed line was revised as a whole. "
                   "Nothing here puts stock back or amends the funder's copy, "
                   "so this has to refuse and send the dispenser to /alter.")
    except HTTPException as exc:
        if "already been dispensed" not in str(exc.detail):
            out.append(f"the refusal on a dispensed script does not say what "
                       f"is in the way: {exc.detail!r}")
    db.close()
    return out


def faults() -> list[str]:
    out: list[str] = []

    # THE CONSOLE HAS TO LOOK AT MORE THAN THE MEDICINE. This is the whole
    # bug, and it is one comparison.
    console = _read(CONSOLE)
    if "/revise`" not in console:
        out.append("Dispense.tsx no longer posts to /revise, so a correction "
                   "made after a reversal reaches nothing and the next claim "
                   "repeats the last one")
    # WHAT THE COMPARISON ACTUALLY CONSUMES, not what the file mentions.
    #
    # Checking for `was.quantity` anywhere in the file passed while the test
    # itself had been cut back to the medicine alone, because `asLoaded` still
    # read all four fields and nothing used them. The four comparisons are the
    # rule; reading the columns is only how it is done.
    for field, what in (("had.quantity ===", "a corrected quantity"),
                        ("had.directions ===", "corrected directions"),
                        ("had.diagnosis ===", "a corrected diagnosis"),
                        ("had.offAid ===", "a line taken off the aid")):
        if field not in console:
            out.append(f"the console's difference test does not read {field} - "
                       f"so {what} is held on the screen and never sent")
    # AND IT MUST NOT RECONCILE A SCRIPT IT HAS ONLY JUST WRITTEN. The create
    # wrote exactly this table a moment ago and the rows do not know their ids
    # yet - `adoptIds` is a React state update and this walk reads the
    # snapshot - so every row reads as an addition.
    if "if (changed.length && !startedFresh) {" not in console:
        out.append("the console reconciles a script it has only just written, "
                   "whose rows do not know their ids yet - so every row reads "
                   "as an addition and the script gets a second copy of every "
                   "line")

    if "item_id: r.item_id ?? null" not in console:
        out.append("the revision payload does not carry item_id, so the "
                   "server cannot tell a corrected line from an added one")

    # AND IT MUST COMPARE AGAINST WHAT THE SCREEN WAS FILLED WITH.
    #
    # `openQueued` loads a diagnosis as `i.icd10_code || DEFAULT_DIAGNOSIS`.
    # A difference test that reads the raw column instead calls every
    # untouched line corrected, and on this estate 335,586 of 337,586 script
    # lines carry no diagnosis - so a step-up code would be demanded at Finish
    # on 99.4% of reopened scripts, for a correction nobody made. That is how
    # people learn to type a password without reading the dialog.
    inside = console.split("const same = (r: DraftItem)")
    if len(inside) < 2:
        out.append("the console's difference test is not where this guard "
                   "can read it - `const same = (r: DraftItem)` has gone")
    elif "was.icd10_code || DEFAULT_DIAGNOSIS" not in console:
        out.append("the difference test does not apply DEFAULT_DIAGNOSIS the "
                   "way the loader does, so a script with no diagnosis - which "
                   "is nearly all of them - reads as corrected and asks for a "
                   "code at every Finish")

    # AND THE SERVER HAS TO BE ABLE TO ADD ONE. Without this the console can
    # send an addition and the endpoint quietly ignores it, which is the same
    # bug one layer down.
    router = _read(ROUTER)
    if '"line added"' not in router:
        out.append("the revise endpoint no longer records a line added, so "
                   "either it cannot add one or it adds one without saying so")

    out.extend(_behaviour())
    return out


PLANTS = [
    #: THE ONE THAT REACHED A COUNTER, on the server's side.
    #: THE LABEL THAT CAME OFF A ROLL AT CHINAMANO.
    (ROOT / "backend" / "app" / "routers" / "dispensing_extras_router.py",
     """        elif line is not None and str(said) == (line.dosage_instructions or ""):
            directions = line.dosage_instructions""",
     """        elif False:
            directions = line.dosage_instructions""",
     "directions are put through the book on every save",
     "were expanded again"),
    (ROOT / "backend" / "app" / "routers" / "dispensing_extras_router.py",
     """        if line is None:
            line = next((l for l in held.values()
                         if l.product_id == product.id), None)""",
     "        if False:\n            pass",
     "a row with no item_id is added where the script has that medicine",
     "added as a NEW line"),
    #: And on the console's side.
    (CONSOLE,
     "      if (changed.length && !startedFresh) {",
     "      if (changed.length) {",
     "the console reconciles a script it has only just written",
     "only just written"),
    #: THE BUG ITSELF. The console goes back to comparing the medicine alone.
    (CONSOLE,
     """        const had = asLoaded(was);
        return was.product_id === r.product.id
          && had.quantity === Number(r.quantity ?? 1)
          && had.directions === String(r.dosage_instructions ?? "")
          && had.diagnosis === String(r.icd10_code || DEFAULT_DIAGNOSIS)
                                 .toUpperCase()
          && had.offAid === !!r.no_claim;""",
     "        return was.product_id === r.product.id;",
     "the console goes back to noticing only a swapped medicine",
     "does not read"),
    (CONSOLE,
     "        diagnosis: String(was.icd10_code || DEFAULT_DIAGNOSIS).toUpperCase(),",
     "        diagnosis: String(was.icd10_code ?? \"\").toUpperCase(),",
     "the difference test stops applying the default the loader applies",
     "does not apply DEFAULT_DIAGNOSIS"),
    (CONSOLE,
     "              item_id: r.item_id ?? null,",
     "              // item_id dropped",
     "the payload stops saying which line each row came from",
     "does not carry item_id"),
    (ROUTER,
     """            record(line.id, "line added", "", product.name)""",
     """            pass""",
     "an added line goes on with nothing on the trail to say so",
     "no longer records a line added"),
    #: THE OTHER HALF OF THE BUG, put back where it really lived: the rows
    #: with no line behind them are simply not looked at. This is what
    #: `Dispense.tsx` used to do one layer up, and it drops an addition
    #: without an error anywhere.
    (ROUTER,
     """    for row in lines:
        product = catalogue[row.product_id]""",
     """    for row in [_l for _l in lines if _l.item_id]:
        product = catalogue[row.product_id]""",
     "the endpoint looks only at rows that already have a line",
     "is not on the script"),
    (ROUTER,
     """    if supplied:""",
     """    if supplied and False:""",
     "a script that has already supplied medicine is revised wholesale",
     "has to refuse"),
    (ROUTER,
     """            record(line.id, "quantity", line.quantity, row.quantity)""",
     """            pass""",
     "a corrected quantity is written without a trail",
     "wrote no ScriptChange"),
]


def plant() -> int:
    bad = 0
    for path, find, hurt_with, label, must_say in PLANTS:
        original = _read(path)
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
        print("PASS: a correction made at the counter - a quantity, the "
              "directions, the diagnosis, or a medicine added - reaches the "
              "script, is on the trail, and refuses what it cannot do safely.")
    raise SystemExit(1 if problems else 0)
