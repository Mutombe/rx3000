# -*- coding: utf-8 -*-
"""Care Xpress Chinamano's repeat prescriptions, from Propharm.

WHAT THE EXPORT IS

"Drug Usage", 4,195 rows: one row per medicine per script, carrying the
patient, their mobile and address, their medical aid and membership number,
the script number and date, the NAPPI code, and how many repeats are left.
1,966 scripts across 1,453 people and 468 medicines, April 2025 to November
2026.

THREE THINGS IT MEANS THAT IT DOES NOT SAY

  * `Member Number` IS NOT A PATIENT. It is their account, and an account is a
    HOUSEHOLD: number 4988 names three Kamusokos. 46 of the 1,421 numbers name
    more than one person, and 18 people hold two numbers because their system
    has duplicates. Identity therefore comes from the name, which also
    collapses those duplicates - and `Medical Aid No` is the membership
    number, a different column entirely.

  * IT CARRIES NO QUANTITY AND NO DIRECTIONS. A repeat here is a patient, a
    medicine, a script and a count. `quantity` and `dosage_instructions` are
    nullable and stay empty rather than being invented: a dose nobody wrote is
    the one field on a prescription that must never be guessed.

  * `Rpts` IS WHAT IS LEFT, not what was granted. Loaded as `repeats_allowed`
    with `repeats_used` at nought, so "3 left" reads as three left.

AND ONE THING ABOUT WHERE IT LANDS

`repeats_call_sheet` requires `next_repeat_date IS NOT NULL`. A repeat loaded
without one is on the patient's record and invisible to the screen that works
them - the same shape as the transfer notice that fired perfectly onto a page
with no button. But 1,063 of these 1,966 scripts are over a year old, and
dating them all would bury three live repeats under a thousand dead ones.
See `--probe` output and the decision recorded below.

Read-only by default. --probe reports; --write loads; --undo removes.
"""
from __future__ import annotations

import re
import sys
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
PHARMACY = 5
BRANCH_CODE = "CX-CHI"
SHEET = r"C:/Users/PC/Downloads/Drug Usage 13 Dec 2026.xlsx"
#: Their script numbers are theirs, so ours carry a prefix that cannot collide
#: with an rx_number this system issued, and --undo knows its own work.
RX_PREFIX = "PP-"
#: The house default, from `PrescriptionItem.repeat_interval_days`.
INTERVAL_DAYS = 30

#: Their medical aid code to ours, written out rather than worked out.
#:
#: WHY A TABLE AND NOT A MATCHER. We hold 98 medical aids and the catalogue
#: carries a MANUAL and a BIOMETRIC row for the same funder in the same
#: currency - nine CELLMEDs, sixteen rows matching "FMH". A matcher that
#: dropped the currency and took the first hit is exactly how a claim gets
#: routed to the wrong society, which has happened on this data twice. So
#: every line is a decision somebody can read and argue with, and the line
#: counts say what each one is worth.
#:
#: The currency is KEPT where the catalogue distinguishes it, because the
#: catalogue does: CELLMED USD MANUAL and CELLMED ZWL MANUAL are two rows.
#: Where it does not - CIMAS is one row for both - both map to it.
#:
#: MANUAL over BIOMETRIC wherever both exist, because whether a member gives
#: a fingerprint is the funder's own bioEnrolmentStatus per member and not a
#: property of the scheme. A scheme row claiming it would be a guess about a
#: person.
#:
#: And none of this routes a claim. The fund is settled at the counter by
#: asking the funder, which is why a lookup that echoes the fund we sent is
#: no evidence at all. This only puts a patient with the right administrator.
AID_MAP: dict[str, int | None] = {
    "PR": None,                       # 1,391 lines - cash, no aid
    "CIMAS USD": 5,                   # 1,009 -> CIMAS MEDICAL AID
    "CIMAS ZWL": 5,                   #     3 -> the same single CIMAS row
    "FMH USD": 6,                     #   655 -> FIRST MUTUAL HEALTH
    "FMH ZWL": 7,                     #    21 -> FIRST MUTUAL HEALTH ZWG
    "ALLIANCE USD": 8,                #   431 -> ALLIANCE HEALTH
    "FLIMAS": 11,                     #   193 -> FIDELITY LIFE MEDICAL AID
    "CELLMED USD": 20,                #   156 -> CELLMED USD MANUAL
    "CELLMED ZWL": 29,                #    76 -> CELLMED ZWL MANUAL
    "FBC USD": 10,                    #   120 -> FBC HEALTH
    "FBCUZWA": 24,                    #     1 -> FBC USD MANUAL
    "BONVIE USD": 9,                  #    30 -> BONVIE MEDICAL AID
    # Written exactly as the file holds it: Propharm truncates this column
    # at twenty characters, so the code arrives as "GENERATION HEALTH US".
    "GENERATION HEALTH US": 38,       #    30 -> GENERATION HEALTH USD MANUAL
    "GENERATIONHEALTH ZWG": 48,       #     2 -> GENERATION HEALTH ZWG MANUAL
    "GENHZWA": 60,                    #    47 -> GENERATION HEALTH USD
    "MAISHA HEALTH": 23,              #    22 -> MAISHA HEALTH MANUAL
    "PSMSZWA": 104,                   #     8 -> PSMAS BIOMETRIC, by its code
}


def target_url() -> str:
    for line in (HERE / ".env").read_text(encoding="utf-8").splitlines():
        if line.strip().startswith("SEED_TARGET_URL="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("No SEED_TARGET_URL in backend/.env")


def norm(name: str) -> str:
    """Spelling only - punctuation and spacing, never meaning."""
    k = re.sub(r"[^A-Z0-9]", "", (name or "").upper())
    k = re.sub(r"MLS$", "ML", k)
    return re.sub(r"GS$", "G", k)


def read_rows(path: Path) -> list[dict]:
    import openpyxl

    ws = openpyxl.load_workbook(path, read_only=True, data_only=True).worksheets[0]
    out = []
    for row in list(ws.iter_rows(values_only=True))[8:]:
        c = [("" if x is None else str(x)).strip() for x in row[:20]]
        if not any(c):
            continue
        if c[0] == "Surname" and c[7] == "Firstname":
            continue
        out.append({
            "surname": c[0], "first": c[7], "aid": c[1], "mobile": c[5],
            "address": c[6], "drug": c[8], "nappi": c[9], "script": c[10],
            "rpts": c[11], "date": c[12][:10], "aid_no": c[13],
            "invoiced": c[14][:10], "account": c[19],
        })
    return out


def scripts_of(rows: list[dict]) -> dict:
    """One entry per script number, with its lines."""
    out: dict[str, dict] = {}
    for r in rows:
        if not r["script"]:
            continue
        s = out.setdefault(r["script"], {
            "script": r["script"], "date": r["date"], "surname": r["surname"],
            "first": r["first"], "aid": r["aid"], "aid_no": r["aid_no"],
            "mobile": r["mobile"], "address": r["address"],
            "account": r["account"], "lines": []})
        s["lines"].append(r)
    return out


def mobile_digits(s: str) -> str:
    """The last nine digits, which is a Zimbabwean mobile without its prefix."""
    return re.sub(r"\D", "", s or "")[-9:]


def the_same_person(surname: str, first: str, mobile: str,
                    siblings: list[tuple[int, str, str]]) -> int | None:
    """A patient we already hold, under a longer or shorter first name.

    A SHARED PHONE IS A HOUSEHOLD, NOT AN IDENTITY, and that is the whole
    difficulty here. 35 of the 83 people this file brings that we have no
    exact name for share a mobile with somebody we already hold - and almost
    all of them are real, separate patients: ISHTIAQ MARYAM and ISHTIAQ
    SHABBIR are two people on one phone, and a rule that merged them would
    put one person's repeats on another's record.

    So three signals have to agree before this says "same person": the
    surname, the phone, and one first name being a WORD-PREFIX of the other -
    ZULU "OLGA MZWAKHE" against our ZULU "OLGA", MUNEMO "ALFRED" against our
    "ALFRED T". A middle name or an initial, not a sibling. On this file that
    is 2 of 83; the other 81 are created, which is the right answer for them.
    """
    want = mobile_digits(mobile)
    if len(want) != 9:
        return None
    for pid, theirs, theirphone in siblings:
        if not theirs or theirphone != want:
            continue
        if first.startswith(theirs + " ") or theirs.startswith(first + " "):
            return pid
    return None


def match_products(c, text, rows):
    """A product id per line, by name, then spelling, then NAPPI code."""
    exact, loose, clash_e, clash_l = {}, {}, set(), set()
    nappi: dict[str, set[int]] = {}
    for pid, name, nap in c.execute(text(
            "SELECT id, name, nappi_code FROM products WHERE pharmacy_id=:p"),
            {"p": PHARMACY}):
        k = str(name).strip().upper()
        if k in exact and exact[k] != pid:
            clash_e.add(k)
        exact[k] = pid
        n = norm(str(name))
        if n in loose and loose[n] != pid:
            clash_l.add(n)
        loose[n] = pid
        if nap and str(nap).strip():
            nappi.setdefault(str(nap).strip(), set()).add(pid)
    how = {"name": 0, "spelling": 0, "nappi": 0, "none": 0}
    missing: dict[str, int] = {}
    for r in rows:
        k, n = r["drug"].strip().upper(), norm(r["drug"])
        if k in exact and k not in clash_e:
            r["product_id"], how["name"] = exact[k], how["name"] + 1
        elif n in loose and n not in clash_l:
            r["product_id"], how["spelling"] = loose[n], how["spelling"] + 1
        elif r["nappi"] and len(nappi.get(r["nappi"], ())) == 1:
            r["product_id"] = next(iter(nappi[r["nappi"]]))
            how["nappi"] += 1
        else:
            r["product_id"] = None
            how["none"] += 1
            missing[r["drug"]] = missing.get(r["drug"], 0) + 1
    return how, missing


def due_date(script: dict) -> date | None:
    """When the next repeat falls due.

    From the last time the script was actually FILLED where the export says
    so - `Invoice Date` is on 2,024 of the 4,195 lines - and from the script
    date otherwise, plus the house interval of 30 days.

    Dated even where that lands in the past, which was asked for explicitly.
    `repeats_call_sheet` wants a date and shows the most overdue first, so
    1,501 cycles last touched more than 180 days ago will sit above the 465
    live ones until somebody works through them.
    """
    last = max((l["invoiced"] or l["date"] for l in script["lines"]),
               default=script["date"])
    try:
        return date.fromisoformat(last) + timedelta(days=INTERVAL_DAYS)
    except ValueError:
        return None


def main() -> int:
    from sqlalchemy import create_engine, text

    write = "--write" in sys.argv
    undo = "--undo" in sys.argv

    path = Path(SHEET)
    if not path.exists():
        sys.exit(f"Not found: {path}")
    rows = read_rows(path)
    scripts = scripts_of(rows)
    engine = create_engine(target_url(), pool_pre_ping=True)

    if undo:
        with engine.begin() as c:
            n = c.execute(text(
                "DELETE FROM prescription_items WHERE prescription_id IN "
                "(SELECT id FROM prescriptions WHERE pharmacy_id=:p "
                " AND rx_number LIKE :k)"),
                {"p": PHARMACY, "k": RX_PREFIX + "%"}).rowcount
            m = c.execute(text("DELETE FROM prescriptions WHERE pharmacy_id=:p "
                               "AND rx_number LIKE :k"),
                          {"p": PHARMACY, "k": RX_PREFIX + "%"}).rowcount
            print(f"Removed {m} script(s) and {n} line(s). "
                  f"Patients are left alone.")
        return 0

    with engine.begin() as c:
        held: dict[tuple[str, str], list[int]] = {}
        bysurname: dict[str, list[tuple[int, str, str]]] = {}
        for pid, first, last, phone in c.execute(text(
                "SELECT id, first_name, last_name, phone FROM patients "
                "WHERE pharmacy_id=:p"), {"p": PHARMACY}):
            L = str(last or "").strip().upper()
            Fi = str(first or "").strip().upper()
            held.setdefault((L, Fi), []).append(pid)
            bysurname.setdefault(L, []).append((pid, Fi, mobile_digits(phone)))
        how, missing = match_products(c, text, rows)
        seen_rx = {str(r[0]) for r in c.execute(text(
            "SELECT rx_number FROM prescriptions WHERE pharmacy_id=:p "
            "AND rx_number IS NOT NULL"), {"p": PHARMACY})}

    people: dict[tuple[str, str], dict] = {}
    for r in rows:
        key = (r["surname"].strip().upper(), r["first"].strip().upper())
        p = people.setdefault(key, {"surname": r["surname"].strip(),
                                    "first": r["first"].strip(),
                                    "mobile": "", "address": "",
                                    "aid": r["aid"], "aid_no": ""})
        # The latest non-empty value wins; the file is newest-first.
        for src, dst in (("mobile", "mobile"), ("address", "address"),
                         ("aid_no", "aid_no")):
            if not p[dst] and r[src]:
                p[dst] = r[src]

    # Resolved before anything is counted, so the "to be created" figure is
    # the one that will actually be created.
    renamed: dict[tuple[str, str], int] = {}
    for key in list(people):
        if key in held:
            continue
        pid = the_same_person(key[0], key[1], people[key]["mobile"],
                              bysurname.get(key[0], []))
        if pid is not None:
            renamed[key] = pid

    new = [k for k in people if k not in held and k not in renamed]
    ambiguous = [k for k in people if len(held.get(k, [])) > 1]
    print(f"PATIENTS")
    print(f"  in the file               : {len(people)}")
    print(f"  already on file           : {len(people) - len(new)}")
    print(f"  to be created             : {len(new)}")
    print(f"  the same person renamed    : {len(renamed)} "
          f"(surname, phone and a middle name all agreeing)")
    print(f"  name held by more than one: {len(ambiguous)} "
          f"(their scripts are left out - the wrong patient is worse than none)")
    print()
    print(f"MEDICINES")
    print(f"  by name {how['name']}, by spelling {how['spelling']}, "
          f"by NAPPI {how['nappi']}, no match {how['none']}")
    print(f"  unmatched medicines       : {len(missing)}")
    print()

    loadable = [s for s in scripts.values()
                if (s["surname"].strip().upper(), s["first"].strip().upper())
                not in ambiguous
                and RX_PREFIX + s["script"] not in seen_rx
                and any(l["product_id"] for l in s["lines"])]
    lines_in = sum(sum(1 for l in s["lines"] if l["product_id"])
                   for s in loadable)
    dropped = sum(sum(1 for l in s["lines"] if not l["product_id"])
                  for s in loadable)
    dated = sum(1 for s in loadable if due_date(s))
    print(f"SCRIPTS")
    print(f"  in the file               : {len(scripts)}")
    print(f"  loadable                  : {len(loadable)}")
    print(f"  their repeat lines        : {lines_in}")
    print(f"  lines dropped (no product): {dropped}")
    print(f"  carrying a due date       : {dated}")

    if not write:
        print("\nDry run. Add --write to load, --undo to remove the scripts.")
        return 0

    made = {"patients": 0, "updated": 0, "scripts": 0, "lines": 0}
    with engine.begin() as c:
        ids = dict(held)
        for key, pid in renamed.items():
            ids[key] = [pid]
        for key in new:
            p = people[key]
            aid = AID_MAP.get(p["aid"].strip().upper())
            pid = c.execute(text(
                "INSERT INTO patients (pharmacy_id, first_name, last_name, "
                "  phone, address, medical_aid_id, medical_aid_number) "
                "VALUES (:p,:f,:l,:ph,:ad,:aid,:no) RETURNING id"),
                {"p": PHARMACY, "f": p["first"][:100] or p["surname"][:100],
                 "l": p["surname"][:100], "ph": p["mobile"][:40] or None,
                 "ad": p["address"][:200] or None, "aid": aid,
                 "no": p["aid_no"][:60] or None}).scalar()
            ids[key] = [pid]
            made["patients"] += 1

        # FILLED IN, NEVER OVERWRITTEN. A number somebody corrected at the
        # counter is worth more than one exported from the old system, so an
        # existing value stays and only a blank is answered.
        for key in people:
            if key in new or len(ids.get(key, [])) != 1:
                continue
            p = people[key]
            aid = AID_MAP.get(p["aid"].strip().upper())
            n = c.execute(text(
                "UPDATE patients SET "
                "  phone = COALESCE(NULLIF(phone,''), :ph), "
                "  address = COALESCE(NULLIF(address,''), :ad), "
                "  medical_aid_id = COALESCE(medical_aid_id, :aid), "
                "  medical_aid_number = COALESCE(NULLIF(medical_aid_number,''), :no) "
                "WHERE id = :i"),
                {"ph": p["mobile"][:40] or None, "ad": p["address"][:200] or None,
                 "aid": aid, "no": p["aid_no"][:60] or None,
                 "i": ids[key][0]}).rowcount
            made["updated"] += n

        for s in loadable:
            key = (s["surname"].strip().upper(), s["first"].strip().upper())
            who = ids.get(key)
            if not who or len(who) != 1:
                continue
            try:
                when = date.fromisoformat(s["date"])
            except ValueError:
                when = None
            rx = c.execute(text(
                "INSERT INTO prescriptions (pharmacy_id, rx_number, patient_id, "
                "  date_prescribed, status) "
                "VALUES (:p,:rx,:pat,:d,'active') RETURNING id"),
                {"p": PHARMACY, "rx": (RX_PREFIX + s["script"])[:50],
                 "pat": who[0], "d": when}).scalar()
            made["scripts"] += 1
            due = due_date(s)
            for l in s["lines"]:
                if not l["product_id"]:
                    continue
                try:
                    left = max(0, int(float(l["rpts"] or 0)))
                except ValueError:
                    left = 0
                c.execute(text(
                    "INSERT INTO prescription_items (pharmacy_id, "
                    "  prescription_id, product_id, repeats_allowed, "
                    "  repeats_used, repeat_interval_days, next_repeat_date) "
                    "VALUES (:p,:rx,:prod,:allow,0,:iv,:due)"),
                    {"p": PHARMACY, "rx": rx, "prod": l["product_id"],
                     "allow": left, "iv": INTERVAL_DAYS, "due": due})
                made["lines"] += 1

    print(f"\nCreated {made['patients']} patient(s), filled blanks on "
          f"{made['updated']}, loaded {made['scripts']} script(s) and "
          f"{made['lines']} repeat line(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
