"""The labels the product ships are offered, never kept, and never a clash.

WHERE THEY CAME FROM

CareXpress sent twenty-six photographs of the incumbent's "Free Type Labels"
window. Every pharmacy on this system should be able to use them, and no
pharmacy should have to.

WHAT THIS GUARDS

  offered, not kept            A pharmacy that has kept nothing has a list to
                               pick from, and still has nothing kept. If a
                               starter were written in as a row, every
                               pharmacy would own twenty-five labels it never
                               asked for, each of them deletable, editable and
                               thereafter different from everybody else's.

  a name is used once          A pharmacy that has kept PARACETAMOL 500MG
                               (VARIPAN) is not offered a second thing called
                               that. Two identical names in one picker is a
                               coin toss, and the pharmacy's own must win.

  a search reaches both        Typing in the finder narrows the ready-made
                               list too. A search that returns half a list is
                               worse than one that does not search: it reads
                               as "there is no such label".

  the name is the medicine     Eleven of the twenty-six were filed under a
                               name that is not what they print - LORAZEPAM
                               2MG prints DIAZEPAM, CENVITAN prints
                               FLUCYTOSINE. Every starter's name must match
                               the first line it prints, because a labelling
                               error on a shelf is the one fault this feature
                               can cause.

  no box, no shop, no patient  A batch number, an expiry, a pharmacy's
                               address or somebody's name baked into a shared
                               template is wrong for everybody but the one
                               counter it was typed on, and a wrong expiry on
                               a bottle is not cosmetic.

  it fits the roll             Sixteen lines of sixty characters. A starter
                               that overran would print short and lose the
                               bottom of itself silently.

    python qa/a-new-pharmacy-starts-with-labels.py
    python qa/a-new-pharmacy-starts-with-labels.py --plant
"""
import os
import pathlib
import re
import sys

SCRATCH = pathlib.Path(os.environ.get("SCRATCH", "."))/"starter-labels.sqlite"
if SCRATCH.exists():
    SCRATCH.unlink()
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"

BACKEND = pathlib.Path(__file__).resolve().parents[1]/"backend"
sys.path.insert(0, str(BACKEND))

from app.database import Base, engine, SessionLocal          # noqa: E402
from app import branch_scope, models, tenancy                # noqa: E402
from app.routers import freetype_router as ft                # noqa: E402
from app.services import starter_labels                      # noqa: E402

PLANT = "--plant" in sys.argv

Base.metadata.create_all(engine)
failures = []


def check(condition, message):
    print(f"  {'ok  ' if condition else 'FAIL'} {message}")
    if not condition:
        failures.append(message)


if PLANT:
    # THE FAULT THIS WAS WRITTEN AGAINST: offer everything, whatever the
    # pharmacy already holds. It looks perfect on an empty list, which is the
    # only list anybody tests it on.
    starter_labels.offered = (
        lambda held, needle="", lines=16: [
            {"description": name,
             "lines": (list(body) + [""] * lines)[:lines]}
            for name, body in starter_labels.STARTERS
            if not needle or needle.upper() in name.upper()])
    print("planted: the starters ignore what the pharmacy has kept\n")


with tenancy.unscoped(), branch_scope.every_branch():
    db = SessionLocal()
    shop = models.Pharmacy(name="A new chemist")
    db.add(shop)
    db.commit()
    gid = shop.id
    db.close()


def session():
    db = SessionLocal()
    tenancy.stamp(db)
    branch_scope.stamp(db)
    return db


token = tenancy.set_current_pharmacy(gid)

print("offered, not kept")
db = session()
first = ft.saved_labels(q="", db=db)
check(len(first["starters"]) == len(starter_labels.STARTERS),
      f"a pharmacy that has kept nothing is offered all "
      f"{len(starter_labels.STARTERS)} (got {len(first['starters'])})")
check(first["labels"] == [],
      "and has kept none of them: nothing was written into its list")
check(str(len(first["starters"])) in first["says"],
      f"the sentence says how many are ready to use ({first['says']})")
db.close()

print("\na name is used once")
db = session()
mine = models.FreetypeLabel(
    description="PARACETAMOL 500MG (VARIPAN)",
    lines="PARACETAMOL 500MG\nTAKE ONE AT NIGHT", pharmacy_id=gid)
db.add(mine)
db.commit()
again = ft.saved_labels(q="", db=db)
names = [s["description"] for s in again["starters"]]
check("PARACETAMOL 500MG (VARIPAN)" not in names,
      "the pharmacy's own PARACETAMOL is not shadowed by a ready-made one "
      "of the same name")
check(len(again["labels"]) == 1
      and again["labels"][0]["lines"][1] == "TAKE ONE AT NIGHT",
      "and the pharmacy's own is what comes back, with its own directions")
db.close()

print("\na search reaches both")
db = session()
found = ft.saved_labels(q="SPIRON", db=db)
check([s["description"] for s in found["starters"]]
      == ["SPIRONOLACTONE 3.125MG/5ML SUSPENSION"],
      f"searching SPIRON finds the ready-made spironolactone "
      f"(got {[s['description'] for s in found['starters']]})")
narrowed = ft.saved_labels(q="PARACETAMOL", db=db)
check("PARACETAMOL 500MG (VARIPAN)"
      not in [s["description"] for s in narrowed["starters"]],
      "and a search does not reintroduce one the pharmacy already holds")
db.close()

tenancy.reset_current_pharmacy(token) if hasattr(
    tenancy, "reset_current_pharmacy") else None

print("\nthe name is the medicine")
for name, body in starter_labels.STARTERS:
    said = (body[0] if body else "").upper()
    # The printed first line and the name must name the same medicine: the
    # first word of each, which is the only part a dispenser reads at a
    # glance down a list.
    check(said.split()[:1] == name.upper().split()[:1],
          f"{name} prints a label that starts with the same medicine "
          f"(prints {said[:44]!r})")

print("\nno box, no shop, no patient")
FORBIDDEN = re.compile(
    r"\b(BATCH|EXP|EXPIRY|EXPIRES|LOT|MFD|PACKED|PREPARED|USE BY|"
    r"MANUFACTURER|MANUFACTURED|CAREXPRESS|CARE XPRESS|HARARE|SOUTHERTON|"
    r"LOBENGULA|\+263)\b")
dirty = [(name, line) for name, body in starter_labels.STARTERS
         for line in body if FORBIDDEN.search(line.upper())]
check(not dirty,
      f"no starter carries a batch, an expiry, a shop or a person "
      f"({dirty[:2] if dirty else 'none'})")

print("\nit fits the roll")
long_lines = [(n, line) for n, body in starter_labels.STARTERS
              for line in body if len(line) > 60]
check(not long_lines, f"every line fits sixty characters ({long_lines[:1]})")
check(all(len(body) <= ft.LINES for _, body in starter_labels.STARTERS),
      f"and no starter is longer than the roll's {ft.LINES} lines")
check(all(len(s["lines"]) == ft.LINES for s in first["starters"]),
      "and what the endpoint hands over is always the roll's full height")

print()
if failures:
    print(f"{len(failures)} failure(s):")
    for f in failures:
        print(f"  - {f}")
    sys.exit(1)
print("A new pharmacy starts with labels, and owns none of them.")
