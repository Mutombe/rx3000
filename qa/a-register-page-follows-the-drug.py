"""The book a drug is in is the drug's, and an empty page says why it is empty.

TWO WAYS THIS SCREEN LIES, BOTH FOUND FROM ONE REPORT: "I'm still not
seeing anything in the controlled register's Dangerous drugs".

1. THE SCHEDULE ON THE LINE, NOT THE DRUG. Every register entry stores a
   copy of the schedule as it stood when the line was written, and the
   register filtered on that copy. The moment a substance is reclassified
   the copy is stale: Ritalin and the codeine combinations moved from the
   PP10 book to the DD book, and their earlier lines went on claiming
   schedule 5 - so the DD page showed a drug whose page was empty while
   its movements sat in the register it had left. A drug is in ONE book
   and it is the one its schedule names now.

2. A SWALLOWED REFUSAL LOOKS LIKE AN EMPTY SHELF. The page caught every
   failure and set the drug list to [], under the words "Nothing on this
   register is stocked here". `register.view` is behind a step-up code, so
   being refused is the likeliest reason of all for this screen to be
   blank - and it was the one reason the screen could not say.

Run: python -E qa/a-register-page-follows-the-drug.py
"""
from __future__ import annotations

import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
ROUTER = (ROOT / "backend/app/routers/register_router.py").read_text(encoding="utf-8")
PAGE = (ROOT / "frontend/src/pages/Register.tsx").read_text(encoding="utf-8")

wrong = []


def ok(s: str) -> None:
    print(f"  OK   {s}")


def no(s: str) -> None:
    print(f"   X   {s}")
    wrong.append(s)


# 1. Neither endpoint filters on the entry's own copy of the schedule.
stale = re.findall(r"filter\(RegisterEntry\.schedule\s*==\s*schedule\)", ROUTER)
if stale:
    no(f"{len(stale)} endpoint(s) still filter on the schedule stored ON THE "
       f"LINE, so a reclassified drug loses its history")
else:
    ok("no endpoint filters on the schedule stored on the line")

joins = re.findall(r"filter\(Product\.schedule\s*==\s*schedule\)", ROUTER)
if len(joins) >= 2:
    ok(f"{len(joins)} endpoint(s) take the schedule from the DRUG")
else:
    no(f"only {len(joins)} endpoint(s) take the schedule from the drug; both "
       f"the list and the paged view must")

# And the join that makes it possible is actually there.
if ROUTER.count("join(Product, Product.id == RegisterEntry.product_id)") >= 2:
    ok("and each joins the product to do it")
else:
    no("the Product join is missing, so the filter cannot resolve")

# 2. The page does not turn a refusal into an empty shelf.
if re.search(r"\.catch\(\(\)\s*=>\s*setDrugs\(\[\]\)\)", PAGE):
    no("the drug list still swallows every failure into an empty list")
else:
    ok("the drug list no longer swallows the failure")

if "whyEmpty" in PAGE and "could not be opened" in PAGE:
    ok("and an empty register says whether it was read or refused")
else:
    no("nothing distinguishes an empty register from one that would not open")

# The claim itself must be conditional on having actually read it.
if re.search(r"drugs\.length === 0 && !whyEmpty", PAGE):
    ok('"nothing is stocked here" is only claimed when the register WAS read')
else:
    no('"nothing is stocked here" is still asserted unconditionally')

if wrong:
    print(f"\nFAIL the register page can show an empty book that is not empty "
          f"({len(wrong)} wrong)")
    sys.exit(1)
print("\nok   a register page follows its drug, and an empty one says why")
