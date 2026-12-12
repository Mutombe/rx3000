"""Write every product name the same way, without changing what it says.

    python -E tidy_the_product_names.py            # dry run
    python -E tidy_the_product_names.py --write
    python -E tidy_the_product_names.py --undo <file.json>

WHAT IT CHANGES, AND WHY EACH IS SAFE

Presentation only. Not one of these makes a name mean something it did not
mean before, which is the whole licence for doing it in bulk: the
stock-totals importer already applies differences of spacing and case
silently, for exactly this reason, and refuses anything more.

  case            the catalogue is uppercase; 964 names are not. ilike
                  already ignores case, so this buys consistency on screen
                  and on a label, not findability.
  a pack suffix   100s -> 100S, which is the same fact written twice.
  bracket spacing AXCEL(KOTRA) -> AXCEL (KOTRA), and (5/40)TELMISATAN ->
                  (5/40) TELMISATAN. THIS ONE IS FINDABILITY: the search
                  is a plain substring match, so somebody typing
                  "AXCEL (KOTRA)" does not find "AXCEL(KOTRA)".
  the strength    "10 ML" -> "10ML", "500 MG" -> "500MG". Also findability,
                  and the commoner way round: a strength is typed without
                  the space far more often than with it.
  MGS, MLS        a unit has no plural.
  trailing . , ;  a name is not a sentence.

WHAT IT REFUSES TO TOUCH

  THE WORDS, THEIR ORDER, AND THE BRACKETS THEMSELVES. Moving a brand into
  brackets, or deciding that LOCKIT is a brand at all, is a rename - and a
  rename carries one product's sales history onto another name. Stock codes
  get reused here: 10405 is an eye shadow in one export and tea tree oil in
  a newer one. That is why the importer lists substantive renames and will
  not apply them without being told to, and nothing here is cleverer.

  AN UNCLOSED BRACKET. 18 names have one. "VITAMIN B6(PYRIDOXINE 10S" is
  missing its ")" and only a person knows whether it belongs after
  PYRIDOXINE or at the end. Guessing puts a bracket in the wrong place and
  makes the name worse while looking tidier.
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import os
import pathlib
import re
import sys

parser = argparse.ArgumentParser()
parser.add_argument("--pharmacy", type=int, default=5)
parser.add_argument("--write", action="store_true")
parser.add_argument("--undo", default="")
parser.add_argument("--show", type=int, default=12)
args = parser.parse_args()


def _target() -> str:
    for line in pathlib.Path(__file__).with_name(".env").read_text(
            encoding="utf-8").splitlines():
        if line.startswith("SEED_TARGET_URL="):
            url = line.split("=", 1)[1].strip()
            if url:
                return url
    sys.exit("SEED_TARGET_URL is not set in backend/.env.")


os.environ["DATABASE_URL"] = _target()
os.environ.setdefault("DB_CONNECT_TIMEOUT", "45")

from app.database import SessionLocal                           # noqa: E402
from app import models as m                                     # noqa: E402
from app.tenancy import unscoped                                # noqa: E402

UNITS = "MG|MCG|ML|G|KG|L|IU|MEGA|%"


def tidy(name: str) -> tuple[str, list[str]]:
    """The same name, written the house way. Returns it and what changed."""
    was = name or ""
    out, did = was, []

    if out != out.strip():
        out = out.strip()
        did.append("trimmed")
    if "  " in out:
        out = re.sub(r" {2,}", " ", out)
        did.append("spaces")
    if out != out.upper():
        out = out.upper()
        did.append("case")
    # A unit has no plural, and a strength has no space in it. Done before
    # the bracket rules so "100 MLS)" lands as "100ML)".
    fixed = re.sub(rf"\b(\d+(?:\.\d+)?)\s*({UNITS})S\b", r"\1\2", out)
    fixed = re.sub(rf"\b(\d+(?:\.\d+)?)\s+({UNITS})\b", r"\1\2", fixed)
    if fixed != out:
        out = fixed
        did.append("strength")
    # Breathing room around brackets, but only where a bracket is closed:
    # an unterminated one is somebody else's decision.
    if out.count("(") == out.count(")"):
        spaced = re.sub(r"(?<=[A-Z0-9])\(", " (", out)
        spaced = re.sub(r"\)(?=[A-Z0-9])", ") ", spaced)
        if spaced != out:
            out = spaced
            did.append("brackets")
    trimmed = out.rstrip(" .,;")
    if trimmed != out:
        out = trimmed
        did.append("full stop")
    out = re.sub(r" {2,}", " ", out).strip()
    return out, did


if args.undo:
    done = json.loads(pathlib.Path(args.undo).read_text(encoding="utf-8"))
    db = SessionLocal()
    with unscoped():
        back = 0
        for row in done["changed"]:
            p = db.get(m.Product, row["id"])
            if p is not None and (p.name or "") == row["now"]:
                p.name = row["was"]
                back += 1
        db.commit()
    print(f"put back {back:,} name(s)")
    db.close()
    raise SystemExit(0)

db = SessionLocal()
with unscoped():
    products = (db.query(m.Product)
                .filter(m.Product.pharmacy_id == args.pharmacy).all())

change, why = [], collections.Counter()
for p in products:
    now, did = tidy(p.name or "")
    if did and now and now != (p.name or ""):
        change.append((p, p.name or "", now, did))
        for d in did:
            why[d] += 1

unclosed = [p for p in products
            if (p.name or "").count("(") != (p.name or "").count(")")]

print(f"\n{len(products):,} products; "
      f"{'would tidy' if not args.write else 'tidying'} {len(change):,}\n")
for k, v in why.most_common():
    print(f"   {k:<12} {v:>6,}")
print(f"\n   {'left alone':<12} {len(unclosed):>6,} with an unclosed bracket - "
      f"a person decides where it closes")
for p in unclosed[:5]:
    print(f"        {p.name[:58]!r}")
print(f"\n  the first {min(args.show, len(change))} changes:")
for p, was, now, did in change[:args.show]:
    print(f"    {was[:52]!r}")
    print(f"      -> {now[:52]!r}   [{', '.join(did)}]")

if not args.write:
    print("\nDRY RUN. Nothing written. Add --write to do it.")
    db.close()
    raise SystemExit(0)

stamp = dt.datetime.now().strftime("%Y-%m-%d-%H%M%S")
done = {"when": stamp, "changed": []}
with unscoped():
    for p, was, now, _ in change:
        done["changed"].append({"id": p.id, "was": was, "now": now})
        p.name = now
    db.commit()
out = pathlib.Path(__file__).with_name(f"names-tidied-{stamp}.json")
out.write_text(json.dumps(done), encoding="utf-8")
print(f"\ntidied {len(done['changed']):,}; undo with")
print(f"  python -E tidy_the_product_names.py --undo \"{out}\"")
db.close()
