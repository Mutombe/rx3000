# -*- coding: utf-8 -*-
"""Care Xpress Chinamano's dispensing history, out of their Script Change
History export.

WHY THIS IS NOT THE IMPORTER WE ALREADY HAVE

`app/importers/carexpress_scripts.py` loaded Lobengula's and Central Avenue's
history out of a **Patient Item Detail** export: one row per dispensed line,
with a stock code on it. Chinamano's export is a different report and a
different shape, and the differences are not cosmetic.

  * **It is a CHANGE LOG.** 71,801 entries for 33,744 scripts - a script is
    logged again every time somebody altered it. Loading it as it stands would
    put thirty-eight thousand duplicate scripts into the tenant. Only the
    LATEST entry for each script number is read, which is the script as it
    finally stood.

  * **It is two rows deep.** A script header (Log ID, Script, date, patient,
    money, status) followed by its item lines (Item No, Description, Qty).
    A blank row separates the groups. Column 1 means "Log ID" on one row and
    "Item No" on the next.

  * **There is no stock code.** Medicines are matched by NAME, which is the
    weakest part of this import and is treated accordingly - see MATCHING.

WHAT CHINAMANO HAD BEFORE THIS

Nothing. Pharmacy 5 holds 145,498 scripts - 102,097 numbered LB (Lobengula)
and 40,833 numbered CA (Central Avenue). There is no Chinamano prefix at all.
Its 864 dispensings all date from go-live on 14 November 2026. A branch that
has traded since April 2025 had no clinical history in this software.

MATCHING, AND WHAT IT REFUSES TO GUESS

A medicine is looked for in three widening steps, and taken only when exactly
one product answers:

  1. the name, with case and punctuation thrown away;
  2. the same, with dose-form words dropped (TABS, CAPS, ML and the rest) -
     "OMEPRAZOLE (OMIZAC) 20MG CAPSULES" and "OMEPRAZOLE (OMIZAC) 20MG CAPS"
     are one medicine written two ways;
  3. the same again, with a PACK COUNT dropped - "100S", "30S", "1000S".

**A pack count must carry its S.** Without that rule "250" in
"AVASALF 250/50MCG INHALER" was dropped as a pack size and the line matched
AVASALF 100/50MCG - a different strength of the same inhaler. That one
character is the difference between a tidy import and a wrong medicine on a
patient's record, and it cost 1,298 lines that were being matched wrongly.

Where several products answer and they are all the same medicine written
several ways - the catalogue holds "OMEPRAZOLE 20MG 50S OMIZAC",
"OMEPRAZOLE 20MG 50SCAPS (OMIZAC)" and "OMEPRAZOLE (OMIZAC) 20MG CAPS 50S" -
the oldest row is taken rather than a fourth duplicate being created. Where
they are genuinely different medicines, nothing is taken and a product is
made from the export's own name.

WHAT IT DOES NOT DO

  * **No stock moves.** These medicines left the shelf in another system,
    months ago, and the shelf was imported as counted. Replaying the movements
    would take it down twice.
  * **No money.** The export's Gross, Nett, Levy and Claim are what that
    dispensing was priced at on the day. Sales were imported separately and
    writing these would double the takings.
  * **No repeat is scheduled.** Nothing here says a script was repeatable, and
    guessing would put thirty thousand invented reminders on the call sheet.
  * **No diagnosis is invented.** This export carries no ICD at all.

Every write is scoped to pharmacy 5 and stamped branch 6 (CX-CHI). Idempotent
on the script number, so a second run changes nothing.

    cd backend && python -E chinamano_scripts.py "<path to the xlsx>"
    cd backend && python -E chinamano_scripts.py "<path>" --write
    cd backend && python -E chinamano_scripts.py --undo
"""
from __future__ import annotations

import json
import os
import pathlib
import re
import sys
from collections import defaultdict
from datetime import datetime

PHARMACY = 5
BRANCH = 6                      # Care Xpress Chinamano, CX-CHI
PREFIX = "CH"                   # beside LB (Lobengula) and CA (Central Ave)
NOTE = "Imported from CareXpress"
BATCH = 400

#: What this run created, so `--undo` can take back exactly what it put in and
#: nothing else. A patient has no field to mark, and marking a product's stock
#: code would collide with a real one, so the record is kept beside the script
#: rather than smuggled into the data.
LEDGER = pathlib.Path(__file__).resolve().parent / "chinamano_scripts_loaded.json"


def _target() -> str:
    """The hosted database, read out of backend/.env without printing it."""
    env = pathlib.Path(__file__).resolve().parent / ".env"
    for line in env.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.strip().startswith("SEED_TARGET_URL="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("No SEED_TARGET_URL in backend/.env")


os.environ["DATABASE_URL"] = _target()

import sqlalchemy as sa                                       # noqa: E402
from sqlalchemy import insert                                 # noqa: E402

from app.database import SessionLocal, engine                 # noqa: E402
from app.models import (Dispensing, Patient, Prescription,    # noqa: E402
                        PrescriptionItem, Product)
from app.tenancy import unscoped                              # noqa: E402

# --------------------------------------------------------------------------
# Reading the export
# --------------------------------------------------------------------------

#: Dose form and units. None of these says WHICH medicine this is, and every
#: catalogue spells them differently.
NOISE = {"TABS", "TAB", "TABLETS", "TABLET", "CAPS", "CAPSULES", "CAPSULE",
         "CAP", "S", "MG", "ML", "MLS", "G", "MCG", "X", "OF", "AND"}

#: A pack count, and only a pack count. See MATCHING above for why the `S` is
#: required and a bare number is never dropped.
PACK = re.compile(r"^\d{1,4}S$")

WORDS = re.compile(r"[A-Z0-9]+")


def tight(name: str) -> str:
    return re.sub(r"[^A-Z0-9]+", "", (name or "").upper())


#: A PACK COUNT IS SOMETIMES WRITTEN 30`S AND SOMETIMES 30S, and the quote
#: broke the token in two: "30" and "S", where the other spelling gives one
#: token "30S". The pack rule then saw two different shapes for one medicine
#: and refused to choose between them - so OSTEOMIN 30`S, OSOGOLD COENZYME Q10
#: and HAEMACCEL 500ML each came back "several", 17 lines went unloaded, and a
#: duplicate product was created for a medicine already on file. One
#: punctuation mark, three wrong answers.
QUOTES = str.maketrans("", "", "`'\u2019")


def core(name: str) -> frozenset:
    return frozenset(w for w in WORDS.findall(
        (name or "").upper().translate(QUOTES)) if w not in NOISE)


def loose(name: str) -> frozenset:
    return frozenset(w for w in core(name) if not PACK.match(w))


def _when(value) -> datetime | None:
    if isinstance(value, datetime):
        return value
    text = str(value or "").strip()
    for shape in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d",
                  "%d/%m/%Y %H:%M:%S", "%d/%m/%Y"):
        try:
            return datetime.strptime(text, shape)
        except ValueError:
            continue
    return None


def _qty(value) -> int:
    """A quantity, rounded to something dispensable.

    The export divides packs - 0.15 of a 500g tub - and a prescription line is
    a count of units handed to a person. Anything above nothing is at least
    one; this never rounds a real quantity DOWN to nothing.
    """
    try:
        n = float(value)
    except (TypeError, ValueError):
        return 1
    return max(1, int(round(n))) if n > 0 else 1


def read(path: str) -> dict:
    """The export, reduced to the latest version of each script.

    Returns `{script_number: {...header..., "lines": [...]}}`.
    """
    from openpyxl import load_workbook

    wb = load_workbook(path, read_only=True, data_only=True)
    ws = wb[wb.sheetnames[0]]
    logs: dict[str, dict] = {}
    current = None
    for i, row in enumerate(ws.iter_rows(values_only=True)):
        if i < 9:
            continue
        first = row[0]
        if first in (None, ""):
            continue
        head = str(first).strip()
        if head in ("Log ID", "Item No"):
            continue
        when = row[2]
        # A HEADER CARRIES A DATE WHERE AN ITEM CARRIES A QUANTITY, and that is
        # the only thing telling the two rows apart - column 1 is "Log ID" on
        # one and "Item No" on the other, both small integers.
        if when and ("-" in str(when) or ":" in str(when)):
            current = head
            logs[head] = {
                "log": head,
                "script": str(row[1] or "").strip(),
                "at": _when(when),
                "last_name": str(row[3] or "").strip(),
                "first_name": str(row[4] or "").strip(),
                "aid": str(row[10] or "").strip(),
                "tran": str(row[9] or "").strip(),
                "doctor": str(row[11] or "").strip(),
                "dispenser": str(row[12] or "").strip(),
                "status": str(row[14] or "").strip(),
                "lines": [],
            }
        elif current:
            logs[current]["lines"].append({
                "name": str(row[1] or "").strip(),
                "quantity": _qty(row[2]),
                "no_claim": str(row[5] or "").strip().upper() == "Y",
                "not_dispensed": str(row[6] or "").strip().upper() == "Y",
            })
    wb.close()

    # ONE SCRIPT, ITS LAST WORD. A script re-logged after every alteration
    # appears many times; the entry with the latest timestamp is the script as
    # it finally stood, and the earlier ones are its drafts.
    by_script: dict[str, list] = defaultdict(list)
    for log in logs.values():
        if log["script"] and log["at"]:
            by_script[log["script"]].append(log)
    return {s: max(v, key=lambda l: l["at"]) for s, v in by_script.items()}


# --------------------------------------------------------------------------
# What the tenant already holds
# --------------------------------------------------------------------------

class Catalogue:
    """The pharmacy's products, indexed three ways for the three match steps."""

    def __init__(self, rows):
        self.by_tight: dict[str, list] = {}
        self.by_core: dict[frozenset, list] = {}
        self.by_loose: dict[frozenset, list] = {}
        for r in rows:
            self.by_tight.setdefault(tight(r.name), []).append(r)
            self.by_core.setdefault(core(r.name), []).append(r)
            self.by_loose.setdefault(loose(r.name), []).append(r)

    def find(self, name: str):
        """The one product this name means, or None.

        Returns `(product_id, how)` where `how` is the step that found it, so
        the probe can say how much of the load rests on the loosest rule.
        """
        for how, table, key in (("name", self.by_tight, tight(name)),
                                ("words", self.by_core, core(name)),
                                ("pack", self.by_loose, loose(name))):
            hits = table.get(key, [])
            if len(hits) == 1:
                return hits[0].id, how
            if len(hits) > 1:
                # SEVERAL ANSWERS: the same medicine written several ways, or
                # genuinely different medicines.
                #
                # AT THE FIRST STEP THEY ARE ALWAYS THE SAME MEDICINE, because
                # the key IS the name with its punctuation and spacing thrown
                # away - "HAEMACCEL 500ML" and "HAEMACCEL500ML" are one
                # product entered twice. Testing those against each other a
                # second time, by their words, called them different and
                # loaded neither: three medicines, seventeen lines, and a
                # duplicate created for a product already on file.
                if how == "name":
                    return min(h.id for h in hits), how + "/duplicate"
                # Further out the key is looser than the name, so the question
                # is real: they are one medicine when they still agree once
                # the pack count is off, and otherwise nothing is taken.
                if len({loose(h.name) for h in hits}) == 1:
                    return min(h.id for h in hits), how + "/duplicate"
                return None, how + "/several"
        return None, "none"


def load_catalogue(db) -> Catalogue:
    return Catalogue(db.execute(sa.text(
        "select id, name from products where pharmacy_id = :p"),
        {"p": PHARMACY}).fetchall())


def load_people(db) -> dict:
    rows = db.execute(sa.text(
        "select id, lower(trim(last_name)) ln, lower(trim(first_name)) fn "
        "from patients where pharmacy_id = :p order by id"),
        {"p": PHARMACY}).fetchall()
    # The lowest id wins a shared name: 129 of these names are held by more
    # than one record, and picking the oldest is at least consistent between
    # runs. A script on the wrong twin is a filing error; a script on nobody
    # is a lost record.
    out: dict[tuple, int] = {}
    for r in rows:
        out.setdefault((r.ln, r.fn), r.id)
    return out


def load_doctors(db) -> dict:
    rows = db.execute(sa.text(
        "select id, upper(trim(name)) n from doctors where pharmacy_id = :p "
        "order by id"), {"p": PHARMACY}).fetchall()
    out: dict[str, int] = {}
    for r in rows:
        out.setdefault(r.n, r.id)
    return out


def actor(db) -> int:
    """Whose name the imported dispensings carry.

    The same admin the Lobengula and Central Avenue history was attributed to,
    so all three branches' imported history reads the same way.
    """
    row = db.execute(sa.text(
        "select id from users where pharmacy_id = :p and username = 'carexpress'"
    ), {"p": PHARMACY}).first()
    if row:
        return row.id
    row = db.execute(sa.text(
        "select id from users where pharmacy_id = :p order by id limit 1"),
        {"p": PHARMACY}).first()
    if not row:
        sys.exit("No user on pharmacy 5 to attribute the history to.")
    return row.id


# --------------------------------------------------------------------------
# The run
# --------------------------------------------------------------------------

def run(path: str, *, write: bool, limit: int = 0) -> None:
    scripts = read(path)
    print(f"export: {len(scripts):,} scripts, "
          f"{sum(len(s['lines']) for s in scripts.values()):,} lines "
          f"(latest version of each)")

    with unscoped():
        db = SessionLocal()
        try:
            catalogue = load_catalogue(db)
            people = load_people(db)
            doctors = load_doctors(db)
            by_id = actor(db)
            already = {r[0] for r in db.execute(sa.text(
                "select rx_number from prescriptions where pharmacy_id = :p "
                "and rx_number like :k"),
                {"p": PHARMACY, "k": PREFIX + "%"})}
            print(f"tenant: {len(catalogue.by_tight):,} catalogue names, "
                  f"{len(people):,} patients, {len(doctors):,} prescribers, "
                  f"{len(already):,} Chinamano scripts already loaded")

            # Keyed by the lower-cased name so it matches what is on file,
            # holding the spelling the export actually used.
            new_people: dict[tuple, tuple[str, str]] = {}
            new_products: dict[str, str] = {}
            how_counts: dict[str, int] = defaultdict(int)
            skipped_existing = no_lines = 0
            plan: list[tuple] = []

            for number, s in sorted(scripts.items(),
                                    key=lambda kv: kv[1]["at"]):
                rx = f"{PREFIX}{number}"
                if rx in already:
                    skipped_existing += 1
                    continue
                if not s["lines"]:
                    no_lines += 1
                    continue
                who = (s["last_name"].lower().strip(),
                       s["first_name"].lower().strip())
                if not who[0] and not who[1]:
                    no_lines += 1
                    continue
                if who not in people:
                    new_people.setdefault(
                        who, (s["last_name"], s["first_name"]))
                for line in s["lines"]:
                    pid, how = catalogue.find(line["name"])
                    how_counts[how] += 1
                    if pid is None:
                        new_products.setdefault(line["name"], line["name"])
                plan.append((rx, s, who))
                if limit and len(plan) >= limit:
                    break

            print(f"\nhow each line found its medicine:")
            for how, n in sorted(how_counts.items(), key=lambda kv: -kv[1]):
                print(f"  {n:>7,}  {how}")
            print(f"\n  {len(plan):>7,} scripts to write")
            print(f"  {skipped_existing:>7,} already loaded, left alone")
            print(f"  {no_lines:>7,} with no line or no name, left out")
            print(f"  {len(new_people):>7,} patients to create (name only)")
            print(f"  {len(new_products):>7,} medicines to add to the catalogue")

            if not write:
                print("\nNothing written. Add --write to load it.")
                return

            # CARRIED FORWARD FROM ANY EARLIER RUN, not started afresh.
            # A limited run followed by the rest is the ordinary way to do
            # this safely, and a ledger that forgot the first run would leave
            # `--undo` unable to take back what it had already written.
            ledger = {"patients": [], "products": [], "scripts": []}
            if LEDGER.exists():
                was = json.loads(LEDGER.read_text(encoding="utf-8"))
                for k in ledger:
                    ledger[k] = list(was.get(k) or [])
                print(f"  ledger carries {len(ledger['scripts']):,} scripts, "
                      f"{len(ledger['products']):,} medicines and "
                      f"{len(ledger['patients']):,} patients from an "
                      f"earlier run")

            # PEOPLE FIRST, then medicines, then the scripts that need them.
            if new_people:
                rows = [{"last_name": last, "first_name": first,
                         "pharmacy_id": PHARMACY}
                        for (last, first) in new_people.values()]
                ids = db.execute(insert(Patient).returning(Patient.id),
                                 rows).scalars().all()
                db.commit()
                for key, pid in zip(new_people, ids):
                    people[key] = pid
                    ledger["patients"].append(pid)
                print(f"  created {len(ids):,} patients")

            if new_products:
                # NOT ACTIVE. These are here so a line of history has a
                # medicine to point at - they carry no price, no cost and no
                # pack size, because the export states none. An ACTIVE product
                # with no price is one a dispenser can put on a script and
                # sell for nothing, and 8,143 lines' worth of them would sit
                # in the search beside the real catalogue. 205 products on
                # this tenant are already inactive, so this is a state the
                # software knows. Pricing one is what makes it sellable.
                rows = [{"name": n, "pharmacy_id": PHARMACY, "active": False}
                        for n in new_products]
                ids = db.execute(insert(Product).returning(Product.id),
                                 rows).scalars().all()
                db.commit()
                ledger["products"].extend(ids)
                print(f"  created {len(ids):,} medicines")
                catalogue = load_catalogue(db)

            done = 0
            for start in range(0, len(plan), BATCH):
                chunk = plan[start:start + BATCH]
                heads = [{
                    "rx_number": rx,
                    "patient_id": people[who],
                    "doctor_id": doctors.get(s["doctor"].upper().strip()),
                    "date_prescribed": s["at"].date(),
                    "created_at": s["at"],
                    "status": "active",
                    "notes": NOTE,
                    "pharmacy_id": PHARMACY,
                } for rx, s, who in chunk]
                rx_ids = db.execute(
                    insert(Prescription).returning(Prescription.id),
                    heads).scalars().all()
                ledger["scripts"].extend(rx_ids)

                items, owners = [], []
                for rx_id, (rx, s, who) in zip(rx_ids, chunk):
                    for line in s["lines"]:
                        pid, _ = catalogue.find(line["name"])
                        if pid is None:
                            continue
                        items.append({
                            "prescription_id": rx_id,
                            "product_id": pid,
                            "quantity": line["quantity"],
                            "no_claim": line["no_claim"],
                            "not_dispensed": line["not_dispensed"],
                            "pharmacy_id": PHARMACY,
                        })
                        owners.append((s, line))
                if items:
                    item_ids = db.execute(
                        insert(PrescriptionItem).returning(PrescriptionItem.id),
                        items).scalars().all()
                    made = db.execute(
                        insert(Dispensing).returning(Dispensing.id), [{
                        "prescription_item_id": iid,
                        "quantity": line["quantity"],
                        "dispensed_at": s["at"],
                        "dispensed_by_id": by_id,
                        # Eight characters, because that is what the column is.
                        # SQLite takes more without a word and Postgres does
                        # not - see the same note in carexpress_scripts.
                        "pharmacist_initial": s["dispenser"][:8].upper(),
                        "is_repeat": False,
                        "script_sighted": True,
                        # Handed over on the day. Left unset, every imported
                        # dispensing becomes a will-call bag and the shelf a
                        # dispenser works from fills with history.
                        "collected_at": s["at"],
                        "compliance_notes": NOTE,
                        "pharmacy_id": PHARMACY,
                    } for iid, (s, line) in zip(item_ids, owners)]).scalars().all()
                    # THE BRANCH, IN RAW SQL, AND THIS IS NOT FUSSINESS.
                    #
                    # `dispensings.branch_id` EXISTS IN THE DATABASE AND NOT ON
                    # THE MODEL. A `branch_id` passed to `insert(Dispensing)`
                    # therefore maps to no column and is dropped in silence -
                    # the rows wrote cleanly, reported success, and came back
                    # with no branch on them. Caught by reading fifty rows
                    # back rather than by trusting the run.
                    #
                    # A prescription carries no branch at all, so this column
                    # is the ONLY thing that makes this history Chinamano's.
                    # Left NULL it is history belonging to no shop.
                    db.execute(sa.text(
                        "update dispensings set branch_id = :b "
                        "where id = any(:ids)"),
                        {"b": BRANCH, "ids": list(made)})
                db.commit()
                done += len(chunk)
                LEDGER.write_text(json.dumps(ledger), encoding="utf-8")
                print(f"  {done:,} of {len(plan):,} scripts", flush=True)

            print(f"\nloaded {done:,} scripts. Ledger: {LEDGER}")
        finally:
            db.close()


def mend(path: str, *, write: bool) -> None:
    """Put back any line a run left off a script it did load.

    A script is written once and skipped on every later run, so a medicine the
    catalogue could not name at the time stays missing even after the matching
    improves. That is how seventeen lines sat outside three scripts' records
    while the import reported success.

    Compares what the export says each loaded script holds against what is on
    it, as a MULTISET of (medicine, quantity) - a script can carry the same
    medicine twice, two strengths through a taper or a split supply, and a set
    would quietly call the second one already there.
    """
    from collections import Counter

    scripts = read(path)
    with unscoped():
        db = SessionLocal()
        try:
            catalogue = load_catalogue(db)
            by_id = actor(db)
            rows = db.execute(sa.text(
                "select p.id, p.rx_number, p.created_at, i.product_id, "
                "       i.quantity "
                "  from prescriptions p "
                "  left join prescription_items i on i.prescription_id = p.id "
                " where p.pharmacy_id = :p and p.rx_number like :k"),
                {"p": PHARMACY, "k": PREFIX + "%"}).fetchall()
            held: dict[str, Counter] = {}
            rx_id: dict[str, int] = {}
            when: dict[str, object] = {}
            for r in rows:
                rx_id[r.rx_number] = r.id
                when[r.rx_number] = r.created_at
                held.setdefault(r.rx_number, Counter())
                if r.product_id is not None:
                    held[r.rx_number][(r.product_id, r.quantity)] += 1

            owed: list[tuple] = []
            for number, s in scripts.items():
                rx = f"{PREFIX}{number}"
                if rx not in rx_id:
                    continue
                want = Counter()
                for line in s["lines"]:
                    pid, _ = catalogue.find(line["name"])
                    if pid is not None:
                        want[(pid, line["quantity"])] += 1
                missing = want - held[rx]
                for (pid, qty), n in missing.items():
                    for _ in range(n):
                        owed.append((rx, rx_id[rx], pid, qty, s))

            print(f"{len(owed):,} line(s) missing from "
                  f"{len({o[0] for o in owed}):,} loaded script(s)")
            for rx, _, pid, qty, _s in owed[:20]:
                print(f"  {rx}: product {pid} x{qty}")
            if not owed or not write:
                print("Nothing written." if not write else "Nothing to mend.")
                return

            items = [{"prescription_id": rid, "product_id": pid,
                      "quantity": qty, "pharmacy_id": PHARMACY}
                     for _rx, rid, pid, qty, _s in owed]
            ids = db.execute(
                insert(PrescriptionItem).returning(PrescriptionItem.id),
                items).scalars().all()
            made = db.execute(insert(Dispensing).returning(Dispensing.id), [{
                "prescription_item_id": iid,
                "quantity": qty,
                "dispensed_at": s["at"],
                "dispensed_by_id": by_id,
                "pharmacist_initial": s["dispenser"][:8].upper(),
                "is_repeat": False,
                "script_sighted": True,
                "collected_at": s["at"],
                "compliance_notes": NOTE,
                "pharmacy_id": PHARMACY,
            } for iid, (_rx, _rid, _pid, qty, s) in zip(ids, owed)]).scalars().all()
            db.execute(sa.text("update dispensings set branch_id = :b "
                               "where id = any(:ids)"),
                       {"b": BRANCH, "ids": list(made)})
            db.commit()
            print(f"mended {len(ids):,} lines")
        finally:
            db.close()


def undo() -> None:
    """Take back exactly what the last `--write` put in."""
    if not LEDGER.exists():
        sys.exit("No ledger: nothing recorded as loaded by this script.")
    led = json.loads(LEDGER.read_text(encoding="utf-8"))
    with unscoped():
        db = SessionLocal()
        try:
            rx = led.get("scripts") or []
            if rx:
                db.execute(sa.text(
                    "delete from dispensings where prescription_item_id in "
                    "(select id from prescription_items "
                    "  where prescription_id = any(:r))"), {"r": rx})
                db.execute(sa.text(
                    "delete from prescription_items "
                    "where prescription_id = any(:r)"), {"r": rx})
                db.execute(sa.text(
                    "delete from prescriptions where id = any(:r)"), {"r": rx})
            for table, ids in (("products", led.get("products") or []),
                               ("patients", led.get("patients") or [])):
                if ids:
                    db.execute(sa.text(
                        f"delete from {table} where id = any(:i)"), {"i": ids})
            db.commit()
            print(f"removed {len(rx):,} scripts, "
                  f"{len(led.get('products') or []):,} medicines, "
                  f"{len(led.get('patients') or []):,} patients")
            LEDGER.unlink()
        finally:
            db.close()


if __name__ == "__main__":
    args = [a for a in sys.argv[1:]]
    if "--undo" in args:
        undo()
        raise SystemExit(0)
    if "--mend" in args:
        paths = [a for a in args if not a.startswith("--")]
        if not paths:
            raise SystemExit("--mend needs the export's path.")
        mend(paths[0], write="--write" in args)
        raise SystemExit(0)
    paths = [a for a in args if not a.startswith("--")]
    if not paths:
        raise SystemExit(__doc__)
    limit = 0
    for a in args:
        if a.startswith("--limit"):
            limit = int(a.split("=", 1)[1]) if "=" in a else int(
                args[args.index(a) + 1])
    run(paths[0], write="--write" in args, limit=limit)
