# -*- coding: utf-8 -*-
"""A search that finds nothing is the start of a piece of work.

WHAT THIS IS ABOUT

Somebody is halfway through a form with a customer at the counter. They type
the name of the wholesaler printed on the delivery note in their hand, and the
list says "No matches". For most of this product's life the next steps were:
abandon the form, find the screen that keeps wholesalers, add it there, come
back, start again. Nobody does that with a queue behind them. They put it
under a supplier that is nearly right, or they type it into a notes field, and
the record is wrong from the first day.

So every list a pharmacy OWNS offers to make the thing that was searched for,
in the field it was searched in. Four things have to hold, and each is a way
to get it back wrong:

  ONE WAY TO ADD, NOT NINE. `hooks/useJitAdd` is it. Two screens had this by
  hand before, and they behaved differently from each other - one asked for a
  name alone and waited for the server, the other did not exist. Which screen
  you happen to be standing on is not a reason for a different gesture.

  THE DIALOG SHUTS ON THE PRESS, not when the server answers. The field it was
  searched in reads as though the choice were made, says quietly that it is
  still being written, and the next three fields get filled in meanwhile. A
  dialog that waits is a queue that waits.

  THE NEW ROW SURVIVES THE RELOAD. A screen that refetches its suppliers after
  the write would, for the second between the two, hold an id that is not in
  its options - which draws as the placeholder. The field somebody just filled
  in appears to empty itself. `with()` is what prevents that, and a call site
  that forgets it has the bug.

  AND SOME LISTS ARE NOT THE PHARMACY'S TO EXTEND. A funder has a scheme code,
  a claim route and a card; a ledger account has a code, a type and a section;
  a user has permissions. A half-made one of those is worse than the walk to
  the screen that makes it properly - it mis-claims, or it mis-posts, in
  silence, for months. Those are listed here by name with the reason, and the
  guard fails if one of them quietly grows an add row.

  Every dropdown over a fetched list is therefore in one of the two tables
  below. A new one in neither fails this guard, which is the point: the next
  dropdown somebody writes gets the decision made ON PURPOSE rather than by
  omission.

WHAT IT RUNS AGAINST

The front-end source and the routers, read. It writes nothing and needs no
database.

    python qa/a-search-that-finds-nothing-can-make-it.py
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "frontend" / "src"
ROUTERS = ROOT / "backend" / "app" / "routers"

passed = failed = 0


def check(said: str, ok: bool, detail: str = "") -> bool:
    global passed, failed
    if ok:
        passed += 1
        print(f"  ok   {said}")
    else:
        failed += 1
        print(f"  X    {said}")
        if detail:
            print(f"       {detail}")
    return bool(ok)


def read(path: str) -> str:
    return (SRC / path).read_text(encoding="utf-8")


# --------------------------------------------------------------------------
# The lists a pharmacy owns, and which of its own words it calls them by. A
# pair here must offer to add; `noun` is checked against what the field says,
# so the offer, the dialog's heading and the sentence afterwards cannot drift.
# --------------------------------------------------------------------------
OWNED = {
    ("components/NewOrder.tsx", "suppliers"): "wholesaler",
    ("pages/Stock.tsx", "suppliers"): "wholesaler",
    ("pages/Stock.tsx", "departments"): "department",
    ("pages/ProductDetail.tsx", "departments"): "department",
    ("components/NewPriceRule.tsx", "categories"): "department",
    ("components/NewPriceRule.tsx", "groups"): "customer group",
    ("pages/Deliveries.tsx", "drivers"): "driver",
    ("pages/Dispense.tsx", "drivers"): "driver",
    ("pages/Pipeline.tsx", "companies"): "company",
    ("pages/Pipeline.tsx", "contacts"): "contact",
    ("pages/Accounts.tsx", "companies"): "account",
    ("pages/HelpDesk.tsx", "companies"): "account",
    ("pages/HelpDesk.tsx", "contacts"): "contact",
}

# --------------------------------------------------------------------------
# And the ones that are not, with the reason written where somebody wondering
# why their own dropdown has no add row will read it.
# --------------------------------------------------------------------------
NOT_OURS = {
    "schemes": "a funder is not ours to invent: a scheme code, a claim route "
               "and a card, and a half-made one mis-claims in silence",
    "aids": "the same funder list under its other name",
    "accounts": "a chart of accounts entry needs a code, a type and a "
                "section, and a careless one is not noticed for months",
    "users": "who may do what is a security decision, not a gap in a form",
    "staff": "the same, under its other name",
    "people": "the same, on the permissions screen",
    "loose": "staff not yet placed in a branch: a list to choose from, "
             "never to add to",
    "caps": "the capabilities are the software's own, not a shop's list",
    "branches": "a branch has an address, a licence and a stock position; "
                "it is opened, not typed",
    "currencies": "a currency without a rate prices nothing",
    "setup.currencies": "the same, on the cash-up",
    "others": "the currency screen's own list, where adding one IS the form",
    "codes": "the currencies a tender may be taken in",
    "kinds": "the statutory documents a pharmacy must hold. Zimbabwe decides "
             "what those are, not the pharmacy",
    "formats": "a wholesaler file format is a column mapping, not a name",
    "facts": "the columns of one such format",
    "measures": "the columns of a report",
    "labels": "the same: a report's columns, which the report decides",
    "allowed": "the sections of the chart of accounts, fixed in the code",
    "products": "a medicine needs a schedule, a pack size and a drug code: "
                "see NewMedicine, which is the form that asks for them",
    "bins": "a shelf is typed straight in wherever one is set, so there is "
            "no list to miss it from",
    "options": "whatever the caller passed; the caller owns the decision",
    "d.options": "a filter's values, which are the rows that exist",
}

# A list that IS ours, offered somewhere else, but where this particular
# dropdown is a filter over what already exists rather than a choice being
# made. Adding from a filter would file nothing anywhere.
NOT_HERE = {
    ("pages/StockTake.tsx", "departments"):
        "a filter over the departments the count found",
    ("pages/ClaimPrescriptions.tsx", "schemes"):
        "a filter over the funders that have claims",
    ("pages/ClaimRecovery.tsx", "branches"): "a filter over the branches",
    ("pages/Repeats.tsx", "aids"): "which funder a repeat is claimed from",
    ("pages/Samples.tsx", "products"): "which product the rep left",
    ("pages/Samples.tsx", "staff"): "who took it",
    ("pages/Accounts.tsx", "staff"): "who owns the account",
    ("pages/HelpDesk.tsx", "users"): "who the case is assigned to",
    ("pages/CaseDetail.tsx", "users"): "the same, on the case itself",
    ("pages/DealDetail.tsx", "staff"): "the same, on the deal",
    ("pages/Leads.tsx", "users"): "the same, on the lead",
    ("pages/Dispense.tsx", "schemes"): "which scheme the patient is on",
}


def selects():
    """Every `<Select>` in the front end, with where its options come from."""
    out = []
    for path in sorted(SRC.rglob("*.tsx")):
        rel = path.relative_to(SRC).as_posix()
        text = path.read_text(encoding="utf-8")
        for m in re.finditer(r"<Select\b", text):
            chunk = text[m.start():m.start() + 1600]
            start = re.search(r"options=\{", chunk)
            if not start:
                continue
            i, depth, expr = start.end(), 1, ""
            while i < len(chunk) and depth:
                c = chunk[i]
                if c == "{":
                    depth += 1
                elif c == "}":
                    depth -= 1
                    if not depth:
                        break
                expr += c
                i += 1
            ids = sorted(set(re.findall(
                r"([a-z][A-Za-z0-9_?.]*)\.(?:map|filter)\(", expr)))
            out.append({
                "file": rel,
                "line": text[:m.start()].count("\n") + 1,
                "ids": [x for x in ids if not x.startswith("new")],
                "offers": "onCreate" in chunk[:i],
                "expr": re.sub(r"\s+", " ", expr),
            })
    return out


print(__doc__.strip().splitlines()[0])

ALL = selects()
check(f"the front end has {len(ALL)} dropdowns to answer for",
      len(ALL) > 100, "the parser found almost none, so it is broken")

# --------------------------------------------------------------------------
print("\nEVERY LIST A PHARMACY OWNS OFFERS TO ADD TO ITSELF")

for (file, name), noun in sorted(OWNED.items()):
    here = [s for s in ALL if s["file"] == file and name in s["ids"]]
    if not check(f"{file}: the {name} list is still there", bool(here),
                 "the dropdown moved or the state was renamed; this table "
                 "has to move with it"):
        continue
    check(f"{file}: a {name[:-1] if name.endswith('s') else name} can be "
          f"made from the field it was searched in",
          all(s["offers"] for s in here),
          "; ".join(f"line {s['line']} has no onCreate" for s in here
                    if not s["offers"]))
    body = read(file)
    check(f"{file}: it is the one shared way, not a hand-rolled copy",
          "useJitAdd" in body,
          "onCreate is wired to something written on this screen alone")
    check(f'{file}: the offer calls it a "{noun}"',
          f'noun: "{noun}"' in body,
          "the word in the dialog and the word in the list have drifted")
    check(f"{file}: a row made a second ago survives the reload",
          all(".with(" in s["expr"] for s in here),
          "; ".join(f"line {s['line']} does not wrap its options in with()"
                    for s in here if ".with(" not in s["expr"]))

# --------------------------------------------------------------------------
print("\nAND THE LISTS THAT ARE NOT OURS STILL DO NOT")

undecided = []
for s in ALL:
    if not s["ids"]:
        continue                      # a fixed list written in the code
    key = {(s["file"], i) for i in s["ids"]}
    owned = [k for k in key if k in OWNED]
    if owned:
        continue
    unknown = [i for i in s["ids"]
               if i not in NOT_OURS and (s["file"], i) not in NOT_HERE]
    if unknown:
        undecided.append((s, unknown))
    elif s["offers"]:
        check(f"{s['file']}:{s['line']} does not offer to add to a list it "
              f"does not own", False,
              f"{s['ids']}: " + "; ".join(
                  NOT_OURS.get(i) or NOT_HERE.get((s['file'], i), "")
                  for i in s["ids"]))

check("no dropdown over a fetched list is undecided", not undecided,
      "; ".join(f"{s['file']}:{s['line']} {names}"
                for s, names in undecided)
      + ("  - put each in OWNED, in NOT_OURS, or in NOT_HERE with the reason"
         if undecided else ""))

for name, why in sorted(NOT_OURS.items()):
    check(f"and the reason {name} is left alone is written down",
          len(why) > 20, "a one-word reason is not a reason")

# --------------------------------------------------------------------------
print("\nTHE OTHER SEARCHABLE CONTROL IS SEARCHABLE FOR A DIFFERENT REASON")

#: `LookupInput` is a box you type into to find ONE thing in a list somebody
#: else publishes. There is no add row and there should not be: the three
#: lists it is pointed at are a drug catalogue entry, which needs a schedule
#: and a drug code before it may be dispensed at all, and the ICD-10
#: diagnoses, which the World Health Organisation decides. A fourth pointed
#: at a list the pharmacy owns belongs on a Select with the offer instead.
PUBLISHED = {
    "components/NewOrder.tsx": "the drug catalogue, searched to order from",
    "components/NewPriceRule.tsx": "the same catalogue, for a rule on one "
                                   "product",
    "pages/Authorisations.tsx": "the ICD-10 diagnoses, which the WHO decides",
}
looking = sorted(
    path.relative_to(SRC).as_posix() for path in SRC.rglob("*.tsx")
    if "search={" in path.read_text(encoding="utf-8")
    and path.name != "LookupInput.tsx")
check("every typed-in search is pointed at a list somebody else publishes",
      looking == sorted(PUBLISHED),
      f"{looking} against {sorted(PUBLISHED)}: a new one has to be decided "
      "on, like the dropdowns above")
check("and none of them pretends to be able to add to it",
      not any("onCreate" in read(f) and "LookupInput" in read(f)
              and "useJitAdd" not in read(f) for f in PUBLISHED),
      "a catalogue entry needs a schedule and a drug code; a diagnosis is "
      "not ours to invent")

# --------------------------------------------------------------------------
print("\nTHE DIALOG SHUTS ON THE PRESS, NOT WHEN THE SERVER ANSWERS")

hook = read("hooks/useJitAdd.tsx")
shut = hook.find("setOpen(false);\n\n    api.post")
check("the modal is gone before the write is even sent", shut > 0,
      "setOpen(false) no longer sits immediately before the api.post in "
      "make(): the dialog now waits for the server")
check("one promise, settled by the write and not by the dialog",
      hook.count("settle.current = resolve") == 1
      and "finish(fresh.value)" in hook,
      "two promises raced here once: the value landed before the resolver "
      "was assigned and the field sat on 'adding' for ever")
check("a write that fails lets the field go back to what it was",
      ".catch((err) =>" in hook and "finish();" in hook)
check("and says so out loud", "toast.error(errorText(" in hook,
      "a value that silently did not save is one somebody will swear they "
      "entered")
check("a second offer does not strand the first field on 'adding'",
      "settle.current?.();" in hook)
check("the caller's own list is told to catch up", "after?.();" in hook)
check("only what the record cannot be written without is asked for",
      "required" in hook and "is needed before this can be saved" in hook)

sel = read("components/Select.tsx")
make = sel[sel.find("async function make("):]
make = make[:make.find("\n  }")]
check("the list closes and the focus goes back before anything is awaited",
      make.find("setOpen(false)") < make.find("await onCreate")
      and make.find("triggerRef.current?.focus()") < make.find("await onCreate"),
      "the panel now stays open while the write runs")
check("the field reads as what was typed while it is being written",
      "setPending(text)" in make and "pending || placeholder" in sel)
check("and says, quietly, that it is still being written",
      'className="sel-making-mark"' in sel)
check("a choice made in the meantime is not overwritten when it lands",
      "valueRef.current === was" in make,
      "the closure captured the value as it was when the row was pressed, "
      "and the point is to notice that it has moved")

# --------------------------------------------------------------------------
print("\nAN ALLERGY IS ITS OWN VALUE, SO IT APPEARS AT ONCE")

terms = read("components/TermSelect.tsx")
add = terms[terms.find("  function addNew()"):]
add = add[:add.find("\n  }")]
check("the chip is on the record before the write is sent",
      0 < add.find("pick(name);") < add.find("api.post"),
      "the vocabulary stores the words themselves, so there is no id to wait "
      "for and nothing to hold the counter up for")
check("a second allergy can be typed while the first is still being filed",
      "writing.current.has(key)" in add and "disabled={adding}" not in terms,
      "a single in-flight flag disabled the add row for everybody")
check("the vocabulary's own spelling wins when it differs",
      "proper === name" in add,
      "the dispensing check matches against the catalogue's spelling")
check("and a write that fails takes the chip back off",
      "commit(now.filter(" in add,
      "an allergy that looks recorded and is not is the one outcome this "
      "field cannot have")
check("the record is read as it stands, not as it was",
      "valueRef.current" in add,
      "two allergies added quickly would have the second overwrite the first")

# --------------------------------------------------------------------------
print("\nEVERY CALL SITE RENDERS ITS OWN DIALOG")

for path in sorted(SRC.rglob("*.tsx")):
    body = path.read_text(encoding="utf-8")
    rel = path.relative_to(SRC).as_posix()
    for name in re.findall(r"const (\w+) = useJitAdd", body):
        check(f"{rel}: {name} is on screen when it is open",
              f"{{{name}.modal}}" in body,
              "the hook was called and its dialog never rendered, so the "
              "offer opens nothing")
        check(f"{rel}: {name} offers, labels, merges and renders",
              all(f"{name}.{part}" in body
                  for part in ("onCreate", "label", "with(", "modal")),
              "a call site that uses some of the four has the bug the other "
              "parts prevent")
    if "onCreate=" in body and rel not in ("components/Select.tsx",):
        check(f"{rel}: its add row is the shared one",
              "useJitAdd" in body,
              "a second way to add is how two screens come to ask for "
              "different things")

# --------------------------------------------------------------------------
print("\nAND WHAT IT WRITES CAN BE WRITTEN")

posts = set()
for path in sorted(ROUTERS.glob("*.py")):
    text = path.read_text(encoding="utf-8")
    prefix = re.search(r'APIRouter\([^)]*prefix="([^"]*)"', text, re.S)
    stem = prefix.group(1) if prefix else ""
    for route in re.findall(r'@router\.post\(\s*"([^"]*)"', text):
        posts.add((stem + route).rstrip("/") or "/")

check(f"the routers answer {len(posts)} writes", len(posts) > 100)

wanted = set(re.findall(r'path: "([^"]+)"', "".join(
    p.read_text(encoding="utf-8") for p in SRC.rglob("*.tsx"))))
wanted.add("/api/clinical-terms")        # TermSelect's own, written by hand
for path in sorted(wanted):
    if not path.startswith("/api/"):
        continue
    check(f"{path} is a write the server actually accepts",
          path.rstrip("/") in posts,
          "the offer would appear in the list and fail on the press")

# --------------------------------------------------------------------------
print("\nAND IT IS DRAWN, NOT LEFT UNSTYLED")

css = (SRC / "styles.css").read_text(encoding="utf-8")
for cls in (".sel-trigger.making", ".sel-making-mark", ".jit-modal",
            ".jit-must", ".sel-new"):
    check(f"{cls} has rules of its own", cls in css,
          "an unstyled class is a browser default in the middle of a form")
check("the mark does not pulse at somebody who asked it not to",
      "prefers-reduced-motion" in css[css.find(".sel-making-mark"):
                                      css.find(".sel-making-mark") + 900])
check("the dialog is the narrow one the product already has",
      "modal modal-narrow jit-modal" in hook)

print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
