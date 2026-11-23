# -*- coding: utf-8 -*-
"""Give the catalogue its medicine names, forms and departments, from the
8th Essential Medicines List for Zimbabwe.

WHAT THIS IS FOR

The pharmacy's own classification stays exactly as it is - HR, P, PIM, PP,
PP10, N, SR, and `category` of medicine / front_shop / airtime. What was
missing was not a scheme but the FACTS to apply it to: `active_ingredient` is
blank on every one of the 17,577 Care Xpress lines, so nothing in the
database knows that AVAGABA is gabapentin, and a classification can only ever
have been somebody's memory of the trade name.

So this fills in what the NEML can prove, and nothing else:

  active_ingredient   the NEML's own generic name
  dosage_form         its route column, in words
  category            'medicine', where the NEML lists it as one

WHAT IT DELIBERATELY DOES NOT DO

It does not set `schedule`. The NEML carries no scheduling at all - the words
"dangerous drug", "tenth schedule", "PP10" and "controlled" appear nowhere in
it, and the online categorisation page has none either. A schedule is a legal
fact with a register behind it and it comes from the Dangerous Drugs Act and
the Tenth Schedule, not from an essentiality list. `--schedules` proposes
those separately, from the active ingredient, for a pharmacist to sign.

HOW A MATCH IS MADE, AND THE THREE WAYS IT WENT WRONG FIRST

Every meaning-carrying word of the NEML name must appear in the product name
as a whole word. Getting there took three corrections, each of which had
quietly mis-classified things:

  1. Matching on the name's FIRST WORD made "Liquid paraffin" match
     DETTOL LIQUID 250ML.
  2. Stripping chemical words as though they were packaging reduced
     "Potassium chloride" to `chloride` and matched ALUMINIUM CHLORIDE POWDER.
  3. Dropping single letters reduced "Vitamin A" to `vitamin`, which matched
     every vitamin in the shop - 30-odd lines, all wrong.

A name with a short part is now required to appear in full as a phrase, and a
row whose words are all joining words is thrown out before it can match
anything. Ambiguous matches - two NEML medicines fitting equally well - are
never applied; they are listed for a person.

    python -E backend/scripts/categorise_from_neml.py <neml.pdf>
    python -E backend/scripts/categorise_from_neml.py <neml.pdf> --review r.csv
    python -E backend/scripts/categorise_from_neml.py <neml.pdf> --schedules
    python -E backend/scripts/categorise_from_neml.py <neml.pdf> --write --record w.json
    python -E backend/scripts/categorise_from_neml.py <neml.pdf> --undo w.json
"""
import argparse
import csv
import json
import os
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

PHARMACY = 5

FORMS = {"po", "inj", "top", "inh", "spray", "oint", "ear", "eye/ear", "eye",
         "id", "iv", "im", "rectal", "vag", "sub", "neb", "drops", "cream",
         "gel", "patch", "lotion", "supp", "sl", "buccal", "pr", "pv"}
FORM_RE = "|".join(sorted((re.escape(f) for f in FORMS), key=len, reverse=True))
ROW = re.compile(rf"^(?P<name>.*?)\s*(?P<form>{FORM_RE})\s+"
                 rf"(?P<level>[ABCS])\s+(?P<ven>[VEN])(?:\s|$)", re.I)

#: The route column, in words a dispenser reads.
SAYS = {"po": "oral", "inj": "injection", "top": "topical",
        "inh": "inhaler", "spray": "spray", "oint": "ointment",
        "ear": "ear drops", "eye": "eye drops", "eye/ear": "eye or ear drops",
        "id": "intradermal", "iv": "intravenous", "im": "intramuscular",
        "rectal": "rectal", "vag": "vaginal", "sub": "subcutaneous",
        "neb": "nebuliser", "drops": "drops", "cream": "cream", "gel": "gel",
        "patch": "patch", "lotion": "lotion", "supp": "suppository",
        "sl": "sublingual", "buccal": "buccal", "pr": "rectal",
        "pv": "vaginal"}

#: Packaging and dosage words. NOT chemical words - see fault 2 above.
GENERIC = {"liquid", "cream", "ointment", "solution", "tablets", "tablet",
           "tabs", "oral", "injection", "inj", "spray", "powder", "syrup",
           "suspension", "drops", "gel", "lotion", "paste", "inhaler",
           "aerosol", "nasal", "topical", "forte", "plus", "concentrate",
           "sterile", "caps", "capsules", "capsule", "vial", "ampoule",
           "sachet", "susp", "elixir", "mixture"}

#: Joining words. A row left with only these is not a medicine name.
JOINING = {"with", "and", "or", "for", "the", "per", "in", "of", "a", "an",
           "plus", "co", "bp", "usp", "ph", "eur", "mg", "ml", "mcg", "iu",
           "g", "kg", "l", "w", "v"}

#: Schedule 6, code N. UN Single Convention opioids.
NARCOTIC = ["morphine", "pethidine", "meperidine", "fentanyl", "alfentanil",
            "remifentanil", "sufentanil", "methadone", "oxycodone",
            "hydromorphone", "diamorphine", "papaveretum", "dipipanone",
            "cocaine", "tilidine", "tapentadol", "buprenorphine",
            "hydrocodone", "nalbuphine"]
#: Schedule 5, code PP10. Tenth Schedule psychotropics and held-down opioids.
TENTH = ["diazepam", "lorazepam", "alprazolam", "clonazepam", "midazolam",
         "bromazepam", "nitrazepam", "temazepam", "oxazepam",
         "chlordiazepoxide", "flurazepam", "flunitrazepam", "phenobarb",
         "amylobarbitone", "butalbital", "secobarbital", "methylphenidate",
         "amphetamine", "dexamphetamine", "methaqualone", "ketamine",
         "pentazocine", "dextropropoxyphene", "propoxyphene", "zolpidem",
         "zopiclone", "tramadol", "codeine", "dihydrocodeine"]


def read_neml(path: str) -> dict:
    import pdfplumber

    found: dict[str, dict] = {}
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            lines = [l.strip() for l in
                     (page.extract_text() or "").splitlines()]
            for n, line in enumerate(lines):
                got = ROW.match(line)
                if not got:
                    continue
                name = (got.group("name") or "").strip()
                if not name:
                    above = lines[n - 1] if n else ""
                    below = lines[n + 1] if n + 1 < len(lines) else ""
                    name = above.strip()
                    if below and below[:1].islower():
                        name = f"{name} {below}".strip()
                name = re.sub(r"\s+", " ", name).strip(" ,;:")
                words = name.split()
                # THE NAME IS PRINTED TWICE ON EVERY ROW.
                #
                # The table repeats the medicine in a second column, so
                # joining the wrapped lines produces "Zinc oxide Zinc oxide
                # ointment ointment". Stored as the active ingredient that is
                # simply wrong text in a field a dispenser reads, so the
                # doubling is undone: the longest leading run that repeats
                # itself is halved, then any word repeated back to back goes.
                # Compared WITHOUT punctuation: the second column is often
                # separated by a comma, so "Chloramphenicol," and
                # "Chloramphenicol" are the same word printed twice and a
                # literal comparison keeps both.
                def bare(w):
                    return re.sub(r"[^a-z0-9]", "", w.lower())

                for k in range(len(words) // 2, 0, -1):
                    if ([bare(w) for w in words[:k]]
                            == [bare(w) for w in words[k:2 * k]]):
                        words = words[:k] + words[2 * k:]
                        break
                tidy = []
                for w in words:
                    if not tidy or bare(tidy[-1]) != bare(w):
                        tidy.append(w)
                words = [w.strip(" ,;:") for w in tidy if w.strip(" ,;:")]
                while words and words[-1].lower() in FORMS:
                    words.pop()
                name = " ".join(words)
                if len(name) < 3:
                    continue
                raw = [w for w in re.findall(r"[a-z]+", name.lower())
                       if w not in GENERIC]
                core = [w for w in raw if w not in JOINING]
                if not core or not any(len(w) >= 5 for w in core):
                    continue
                found.setdefault(name.lower(), {
                    "name": name,
                    "form": SAYS.get(got.group("form").lower(),
                                     got.group("form").lower()),
                    "level": got.group("level").upper(),
                    "ven": got.group("ven").upper(),
                    "tokens": raw,
                    "phrase": (" ".join(raw)
                               if any(len(w) < 4 for w in raw) else ""),
                })
    return found


def match(products, neml):
    """(sure, unsure) - unsure is never applied to anything."""
    sure, unsure = [], []
    for p in products:
        name = (p.name or "").lower()
        words = set(re.findall(r"[a-z]+", name))
        hits = [m for m in neml.values()
                if (re.search(rf"\b{re.escape(m['phrase'])}\b", name)
                    if m["phrase"] else all(t in words for t in m["tokens"]))]
        if not hits:
            continue
        hits.sort(key=lambda m: -len(m["tokens"]))
        if len(hits) > 1 and len(hits[0]["tokens"]) == len(hits[1]["tokens"]):
            unsure.append((p, hits))
        else:
            sure.append((p, hits[0]))
    return sure, unsure


def schedule_proposals(products, code_for):
    """Controlled lines whose schedule disagrees with their ingredient."""
    out = []
    for p in products:
        blob = f"{p.name or ''} {p.active_ingredient or ''}".lower()
        for term in NARCOTIC:
            if term in blob:
                if (p.schedule or 0) != 6:
                    out.append((p, term, 6))
                break
        else:
            for term in TENTH:
                if term in blob:
                    if (p.schedule or 0) != 5:
                        out.append((p, term, 5))
                    break
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("neml", nargs="?", default="")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--record", default="")
    ap.add_argument("--undo", default="")
    ap.add_argument("--review", default="",
                    help="write a CSV of every proposed change for checking")
    ap.add_argument("--only", default="",
                    help="comma-separated fields to apply, e.g. "
                         "active_ingredient,dosage_form. Everything else is "
                         "proposed and held.")
    ap.add_argument("--departments", action="store_true",
                    help="file a scheduled medicine as a medicine. Reads the "
                         "product's own schedule, not the NEML.")
    ap.add_argument("--schedules", action="store_true",
                    help="also propose schedules from the active ingredient")
    args = ap.parse_args()

    if args.write and not args.record:
        raise SystemExit("--write needs --record.")
    if not args.undo and not args.neml:
        raise SystemExit("Give the NEML pdf, or --undo a record.")

    if not os.environ.get("DATABASE_URL"):
        env = (BACKEND / ".env").read_text(encoding="utf-8")
        got = re.search(r"^SEED_TARGET_URL=(.+)$", env, re.M)
        if not got:
            raise SystemExit("SEED_TARGET_URL is not in backend/.env")
        os.environ["DATABASE_URL"] = re.sub(
            r"^postgresql(\+\w+)?://", "postgresql+psycopg2://",
            got.group(1).strip())

    from app import branch_scope, schedule_policy, tenancy
    from app.database import job_session
    from app.models import Product

    if args.undo:
        record = json.loads(Path(args.undo).read_text(encoding="utf-8"))
        with tenancy.unscoped(), branch_scope.every_branch():
            with job_session() as db:
                tenancy.set_current_pharmacy(PHARMACY)
                for row in record["products"] + record.get("schedules", []):
                    p = db.get(Product, row["id"])
                    if p is None:
                        continue
                    for field, was in row["was"].items():
                        setattr(p, field, was)
                db.commit()
                print(f"{len(record['products'])} product(s) put back")
        return 0

    neml = read_neml(args.neml)
    print(f"{len(neml)} medicines read from the NEML")
    print(f"  level of care: "
          f"{dict(Counter(m['level'] for m in neml.values()))}")
    print(f"  VEN:           "
          f"{dict(Counter(m['ven'] for m in neml.values()))}")

    with tenancy.unscoped(), branch_scope.every_branch():
        with job_session() as db:
            tenancy.set_current_pharmacy(PHARMACY)
            products = (db.query(Product)
                        .filter(Product.pharmacy_id == PHARMACY).all())
            sure, unsure = match(products, neml)
            print(f"\n{len(products)} lines in the catalogue")
            print(f"  {len(sure)} matched one NEML medicine")
            print(f"  {len(unsure)} matched two equally - left alone, "
                  f"listed for a person")
            print(f"  {len(products) - len(sure) - len(unsure)} no match - "
                  f"left alone")

            only = {f.strip() for f in args.only.split(",") if f.strip()}
            changes, proposed = [], []
            for p, m in sure:
                was, now = {}, {}
                if not (p.active_ingredient or "").strip():
                    was["active_ingredient"] = p.active_ingredient
                    now["active_ingredient"] = m["name"][:160]
                if not (p.dosage_form or "").strip():
                    was["dosage_form"] = p.dosage_form
                    now["dosage_form"] = m["form"][:60]
                if (p.category or "") != "medicine":
                    was["category"] = p.category
                    now["category"] = "medicine"
                if now:
                    # EVERYTHING PROPOSED GOES IN `proposed`, which the review
                    # sheet is written from. `changes` is only what will
                    # actually be written, so a field held back by --only
                    # still reaches the person reviewing it.
                    proposed.append((p, m, dict(was), dict(now)))
                    if only:
                        was = {k: v for k, v in was.items() if k in only}
                        now = {k: v for k, v in now.items() if k in only}
                    if now:
                        changes.append((p, m, was, now))

            print(f"\n{len(proposed)} line(s) have something to change:")
            for field in ("active_ingredient", "dosage_form", "category"):
                n = sum(1 for _, _, _, now in proposed if field in now)
                held = "" if (not only or field in only) else "   HELD"
                print(f"   {n:>5}  {field}{held}")
            if only:
                print(f"   --only {','.join(sorted(only))}: "
                      f"{len(changes)} line(s) will be written")

            # THE ROW CONTRADICTS ITSELF, so no outside list is needed.
            # A line the law will not let go out without a prescription is a
            # medicine, whatever department somebody filed it under. This
            # catches what the NEML cannot: STOPAYNE, PARACODIN and PREGABALIN
            # are real controlled medicines and none of them is an NEML name.
            #
            # Safe because `category` is the OLDER, COARSER field. The
            # dispensing search at dispensing_router.py:237 already reads
            # `coalesce(schedule, 0) > 0` first and only falls back to
            # `category` when `category_id` is null - so this corrects
            # reporting and the department filter, and changes nothing about
            # what may be dispensed.
            departments = []
            if args.departments:
                for p in products:
                    pol = schedule_policy.policy_for(p.schedule or 0)
                    if (p.category or "") == "front_shop" and (
                            pol.requires_prescription
                            or pol.requires_pharmacist):
                        departments.append((p, pol))
                print(f"\n{len(departments)} front_shop line(s) that cannot "
                      f"be sold over the counter:")
                for code, n in sorted(Counter(
                        schedule_policy.code_for(p.schedule or 0)
                        for p, _ in departments).items()):
                    print(f"   {n:>5}  {code}")

            proposals = []
            if args.schedules:
                proposals = schedule_proposals(products,
                                               schedule_policy.code_for)
                print(f"\n{len(proposals)} controlled line(s) whose schedule "
                      f"disagrees with the ingredient:")
                for p, term, want in proposals:
                    print(f"   [{schedule_policy.code_for(p.schedule or 0):<4}"
                          f" -> {schedule_policy.code_for(want):<4}] "
                          f"{term:<14} {(p.name or '')[:46]}")
                if not args.write:
                    print("\n   Not applied. Add --write --record <file>.")

            if args.review:
                with open(args.review, "w", newline="",
                          encoding="utf-8-sig") as fh:
                    out = csv.writer(fh)
                    out.writerow(["product_id", "stock_code", "product_name",
                                  "neml_medicine", "neml_form", "level",
                                  "ven", "field", "from", "to", "agreed?"])
                    for p, m, was, now in proposed:
                        for field, value in now.items():
                            out.writerow([
                                p.id, getattr(p, "stock_code", ""), p.name,
                                m["name"], m["form"], m["level"], m["ven"],
                                field, was.get(field, ""), value, ""])
                    for p, hits in unsure:
                        out.writerow([
                            p.id, getattr(p, "stock_code", ""), p.name,
                            " OR ".join(h["name"] for h in hits[:3]),
                            "", "", "", "AMBIGUOUS - pick one", "", "", ""])
                    for p, term, want in proposals:
                        out.writerow([
                            p.id, getattr(p, "stock_code", ""), p.name,
                            f"contains {term}", "", "", "", "schedule",
                            schedule_policy.code_for(p.schedule or 0),
                            schedule_policy.code_for(want), ""])
                    for p, pol in departments:
                        out.writerow([
                            p.id, getattr(p, "stock_code", ""), p.name,
                            f"{pol.code} needs a prescription", "", "", "",
                            "category", "front_shop", "medicine", ""])
                print(f"\nReview sheet: {args.review}")

            if not args.write:
                print("\nNothing written. Add --write --record <file>.")
                return 0

            before = {"at": datetime.utcnow().isoformat(), "products": [],
                      "schedules": []}
            for p, m, was, now in changes:
                before["products"].append({"id": p.id, "was": was})
                for field, value in now.items():
                    setattr(p, field, value)
            # THE SCHEDULE. Written only when --schedules was asked for, and
            # recorded separately so it can be put back on its own: it is the
            # one field here that decides whether the till will hand the
            # medicine over at all.
            for p, pol in departments:
                before["products"].append(
                    {"id": p.id, "was": {"category": p.category}})
                p.category = "medicine"
            for p, term, want in proposals:
                before["schedules"].append(
                    {"id": p.id, "was": {"schedule": p.schedule},
                     "why": term, "name": p.name})
                p.schedule = want
            # job_session returns a plain Session: its __exit__ closes and
            # does NOT commit, so this line is the whole difference between
            # a run that worked and a run that printed that it did.
            db.commit()
            Path(args.record).write_text(
                json.dumps(before, indent=1, default=str), encoding="utf-8")
            print(f"\nWritten and committed. {len(changes)} line(s)"
                  + (f", {len(departments)} department(s)"
                     if departments else "")
                  + (f" and {len(proposals)} schedule(s)" if proposals else "")
                  + f". Before-state in {args.record}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
