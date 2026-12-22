"""A transfer note and its receipt are files, and they say what happened.

WHY THIS GUARD EXISTS

Asked for: "the transfer note should be downloadable not printed, goes the
same for the reciept". Both documents were rendered in the browser for a print
dialogue, which meant a branch that needed to send one printed it and scanned
it back in - and `account_statement_pdf` already says why that is not a
workflow.

So they are built on the server now, by `services/transfer_pdf`, and the rules
that used to live in `transferPaper.ts` moved with them. Each of those rules
is a sentence on a document two shops argue about weeks later, and every one
of them fails SILENTLY - the PDF still builds, still looks like a document,
and says something false:

  A MISSING PRICE MUST NOT READ AS FREE. `cost` and `retail` are null where a
  product carries no price. A nought in a money column is a claim that the
  goods cost nothing, on the document the receiving branch values its stock
  from. It has to say so in words - see `never-a-dash-for-missing-data`.

  A LINE NOBODY COUNTED IS NOT A LINE THAT AGREES. Counted as agreeing, a
  note where one line agreed, one differed and one was never looked at reads
  "2 of 3" - on the document whose whole job is keeping those three apart.

  A DIFFERENCE IS SAID IN WORDS, not left to be subtracted. A receipt that
  prints two figures and no verdict cannot be used to argue, which is the one
  thing the people holding it need it for.

  AND NO RECEIPT BEFORE THE COUNT. Asked for on a note nobody has opened, it
  would print every line as a disagreement with nothing - a document accusing
  a branch of a shortfall it has not had the chance to find.

READ BACK FROM THE BYTES, NOT ASSERTED ABOUT THE SOURCE. `pypdf` extracts the
text and the checks look for the words. A guard that read `transfer_pdf.py`
for the string "no price recorded" would pass on a document where that
paragraph was never added to the flow.

Run it from the repository root:

    python -E qa/a-transfer-note-is-a-file-somebody-can-send.py
    python -E qa/a-transfer-note-is-a-file-somebody-can-send.py --plant
"""

from __future__ import annotations

import io
import os
import pathlib
import re
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "backend"))

PDF = str(ROOT / "backend" / "app" / "services" / "transfer_pdf.py")
ROUTER = str(ROOT / "backend" / "app" / "routers" / "transfer_notes_router.py")

from pypdf import PdfReader                                   # noqa: E402

from app.services import transfer_pdf                         # noqa: E402

#: One note with one of each line that matters: a priced line that agrees, an
#: unpriced line that is short, and a line nobody counted.
NOTE = {
    "reference": "IBT-000123",
    "from_branch": "Care Xpress Central Ave",
    "to_branch": "Care Xpress Chinamano",
    "order_no": "ORD-99", "station_no": "4",
    "notes": "Fridge line travelled in a cooler box.",
    "driver_name": "T Moyo", "vehicle_registration": "ACQ 1234",
    "security_signed_by": "G Banda", "raised_by": "N Banda",
    "counted_by": "R Mhlanga", "despatched_by": "M Simon",
    "despatched_at": "2026-12-09T14:05:00Z",
    "counted_at": "2026-12-10T08:12:00Z",
    "lines": [
        {"stock_code": "AMOX500", "product": "Amoxicillin 500mg caps",
         "pack_size": 21, "sent": 4, "counted": 4, "cost": 3.2, "retail": 5.5},
        {"stock_code": "", "product": "Paracetamol 500mg tabs",
         "pack_size": 100, "sent": 10, "counted": 8,
         "cost": None, "retail": None},
        {"stock_code": "ORS200", "product": "Oral rehydration sachets",
         "pack_size": 1, "sent": 50, "counted": None,
         "cost": 0.4, "retail": 0.9},
    ],
}


def words(body: bytes) -> str:
    """Every word on the document, as one line, read back from the bytes."""
    pages = PdfReader(io.BytesIO(body)).pages
    return " ".join(" ".join(p.extract_text().split()) for p in pages)


def faults() -> list[str]:
    said: list[str] = []
    shop = "Care Xpress Pharmacies"

    # ---- it is a PDF at all ---------------------------------------------
    note = transfer_pdf.note_bytes(NOTE, pharmacy=shop)
    receipt = transfer_pdf.receipt_bytes(NOTE, pharmacy=shop)
    for name, body in (("note", note), ("receipt", receipt)):
        if not body.startswith(b"%PDF-"):
            said.append(f"the {name} is not a PDF, so nothing can open it")
            return said

    on_note = words(note)
    on_receipt = words(receipt)

    # ---- the note: what left, and what it is worth ----------------------
    for want in ("IBT-000123", "Care Xpress Chinamano", "Amoxicillin 500mg",
                 "ORD-99", "ACQ 1234", "N Banda", "cooler box"):
        if want not in on_note:
            said.append(f"the note does not carry {want!r}, which the branch "
                        f"receiving it needs to match the van to the paper")

    # A MISSING PRICE, IN WORDS.
    if "no price recorded" not in on_note:
        said.append(
            "a line with no cost recorded does not say so on the note. A "
            "nought in a money column reads as free, on the document the "
            "receiving branch values its stock from.")
    # NOT A BARE SUBSTRING. `"0.00" in text` matches the "0.00" inside
    # "20.00", so the first version of this check failed on a correct
    # document - which is as bad as passing on a wrong one, because the next
    # person to see it assumes the guard is noise.
    if re.search(r"(?<![\d.])0\.00", on_note):
        said.append(
            "the note prints 0.00 in a money column. Nothing on this "
            "document costs nothing; that is an unpriced line wearing a "
            "figure.")

    # The totals, which are the only arithmetic in the builder: 64 units, and
    # 12.80 + 20.00 with the unpriced line left out of the money.
    if "64" not in on_note:
        said.append("the note does not total the quantities (expected 64)")
    # 20.61, NOT 32.80, AND THE OLD FIGURE WAS THE BUG.
    #
    # `cost` is `Product.cost_price`, which is what a PACK costs, and `sent`
    # is in UNITS. Measured on the live estate two independent ways:
    # `cost_price / StockBatch.unit_cost` is the pack size across 5,090
    # batches and `cost_price / SaleItem.unit_cost` is the pack size again.
    # So 4 units of a 21-pack costing 3.20 is 0.61, not 12.80, and the note
    # had been overstating every multi-unit line by its pack size - 1,216
    # times on a 1,000-tablet product. See `transfer_pdf._per_unit`.
    #
    # The unpriced line is still left out rather than counted as nought,
    # which is what this check was written for and still tests: 0.61 + 20.00.
    if "20.61" not in on_note:
        said.append(
            "the note's nett total is not 20.61. It must add the lines it "
            "has a cost for and leave out the one it does not - a total that "
            "silently counts an unpriced line as nought understates the van.")

    # ---- A NOTE WITH NO PRICES AT ALL -----------------------------------
    #
    # A branch can transfer stock the catalogue carries no cost for, and the
    # quantity total is still wanted. The MONEY total is not: "Total 0.00" on
    # a van of unpriced goods reads as a van valued at nothing, which is a
    # different claim from a van nobody has priced.
    blind = dict(NOTE)
    blind["lines"] = [dict(line, cost=None, retail=None)
                      for line in NOTE["lines"]]
    on_blind = words(transfer_pdf.note_bytes(blind, pharmacy=shop))
    if re.search(r"Total\s+64\s+0\.00", on_blind):
        said.append(
            "a note with no prices on it carries a money total of 0.00, so "
            "the van is valued at nothing rather than left unpriced.")
    if "64" not in on_blind:
        said.append(
            "a note with no prices loses its quantity total as well. The "
            "count of what travelled is wanted whether or not anything has "
            "a price.")

    # ---- the receipt: sent against counted ------------------------------
    if "agrees" not in on_receipt:
        said.append("the receipt does not say which lines agree")
    if "2 short" not in on_receipt:
        said.append(
            "the receipt does not say a line was 2 short. Two figures with "
            "no verdict cannot be used to argue, which is the one thing the "
            "people holding it need it for.")
    if "not counted yet" not in on_receipt:
        said.append(
            "the receipt does not say a line was never counted. Nought is a "
            "count: somebody looked and found none.")
    # ONE agrees, one differs, one was not counted.
    if "1 of 3" not in on_receipt:
        said.append(
            "the receipt does not summarise 1 of 3 agreeing. A line nobody "
            "counted is not a line that agrees, and counting it as one is "
            "the fault this document exists to prevent.")

    # ---- an over-count reads as over, not as a negative shortfall -------
    over = dict(NOTE)
    over["lines"] = [dict(NOTE["lines"][0], sent=4, counted=6)]
    if "2 over" not in words(transfer_pdf.receipt_bytes(over, pharmacy=shop)):
        said.append(
            "a line counted HIGHER than it was sent does not read as over. "
            "A receiving branch that finds more than the note says has found "
            "a different fault from a shortfall, and the sheet has to tell "
            "the two apart.")

    # ---- an empty note still builds -------------------------------------
    #
    # A request with no lines on it yet is a real state - `documentsFor` says
    # the note is offered "from the moment there are lines", and a nil note
    # must fail by saying nothing rather than by raising inside a download.
    try:
        bare = transfer_pdf.note_bytes(
            {"reference": "IBT-0", "lines": []}, pharmacy=shop)
        if not bare.startswith(b"%PDF-"):
            said.append("a note with no lines does not produce a document")
    except Exception as exc:  # noqa: BLE001
        said.append(f"a note with no lines raises rather than building: "
                    f"{type(exc).__name__}")

    # ---- and the endpoints exist, refusing a receipt before the count ---
    router = io.open(ROUTER, encoding="utf-8", newline="").read()
    for route in ("/notes/{note_id}/note.pdf", "/notes/{note_id}/received.pdf"):
        if route not in router:
            said.append(f"{route} is not served, so the screen has nothing "
                        f"to download")
    # THE REFUSAL BEFORE A COUNT IS TESTED BY CALLING IT, ELSEWHERE.
    #
    # Two checks stood here and both quoted the source: the exact text of the
    # `if`, and the exact words of the sentence. They were written that way
    # because an earlier version looked only for the sentence, which survives
    # the `if` being disabled - but quoting the condition only moved the
    # problem. Renaming `receipt` to `which` and building the sentence from
    # an f-string changed neither the rule nor the wording a branch reads,
    # and both checks failed against correct source: a guard crying wolf,
    # which is worse than one that is quiet, because the next person turns it
    # off.
    #
    # `a-received-transfer-has-a-goods-received-voucher` now drives the route
    # through a TestClient and asserts the 409 and what it says, for the
    # receipt AND the voucher. A rule tested by calling it does not care what
    # the variable is called. See `a-guard-on-a-proxy-is-not-a-guard`.
    if "application/pdf" not in router or "attachment; filename=" not in router:
        said.append(
            "the documents are not served as an attachment with a filename. "
            "They land in a downloads folder beside forty other things and "
            "are sent on an hour later.")
    # THE STATEMENT, NOT THE WORD. `_as_a_file`'s own docstring explains why
    # it runs unscoped, so a check for "every_branch" in that window matched
    # the explanation and passed with the `with` taken out - the same trap as
    # looking for a middleware's class name and finding its import line.
    body_of = router.split("def _as_a_file", 1)[1][:2000]
    if "with branch_scope.every_branch():" not in body_of:
        said.append(
            "the download is branch-scoped, so only the shop that raised a "
            "transfer can take its paperwork - which is the fault the feed "
            "already had to fix once.")

    return said


def report(said: list[str]) -> int:
    if not said:
        print("ok  a transfer note and its receipt are files that say what "
              "happened")
        return 0
    for one in said:
        print(" -", one)
    return 1


def plant() -> int:
    """Each fault put back, in a fresh process - `a-plant-needs-a-fresh-process`."""
    ok = True

    def planted(path: str, pairs, word: str, what: str) -> bool:
        body = io.open(path, encoding="utf-8", newline="").read()
        nl = "\r\n" if "\r\n" in body else "\n"
        broken = body
        for old, new in pairs:
            old, new = old.replace("\n", nl), new.replace("\n", nl)
            if old not in broken:
                print("%-50s COULD NOT PLANT" % what)
                return False
            broken = broken.replace(old, new, 1)
        io.open(path, "w", encoding="utf-8", newline="").write(broken)
        try:
            run = subprocess.run(
                [sys.executable, "-E", os.path.abspath(__file__)],
                capture_output=True, text=True, cwd=str(ROOT),
                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
            caught = word in (run.stdout + run.stderr)
        finally:
            io.open(path, "w", encoding="utf-8", newline="").write(body)
        print("%-50s %s" % (what, "seen" if caught else "MISSED"))
        return caught

    # A missing price printed as nought, which reads as free.
    ok = planted(PDF, [(
        '    if value is None:\n        return "no price recorded"',
        '    if value is None:\n        return "0.00"')],
        # FROM THE CHECK THAT ACTUALLY FIRES. "reads as free" belongs to the
        # other one, which still passes under this plant: the nett column
        # says "no price recorded" through its own expression rather than
        # through `_money`, so only the 0.00 check catches it.
        "wearing a figure",
        "an unpriced line printed as 0.00") and ok

    # An uncounted line counted as agreeing.
    ok = planted(PDF, [(
        "    uncounted = [l for l in lines if l.get(\"counted\") is None]\n"
        "    agreeing = len(lines) - len(differing) - len(uncounted)",
        "    uncounted = [l for l in lines if l.get(\"counted\") is None]\n"
        "    agreeing = len(lines) - len(differing)")],
        "not a line that agrees",
        "an uncounted line counted as agreeing") and ok

    # The verdict column left as two bare figures.
    ok = planted(PDF, [(
        '            if counted == sent:\n                says = "agrees"',
        '            if counted == sent:\n                says = ""')],
        "which lines agree",
        "the receipt's verdict column emptied") and ok

    # An over-count reported as a negative shortfall.
    ok = planted(PDF, [(
        '                says = (f"{short} short" if short > 0\n'
        '                        else f"{-short} over")',
        '                says = f"{short} short"')],
        "does not read as over",
        "an over-count read as a negative shortfall") and ok

    # A MONEY TOTAL ON A NOTE WITH NO PRICES AT ALL.
    #
    # The first version of this planted `float(cost or 0)` into the sum and
    # called it "the total counting a blank as nought" - which changes
    # nothing, because adding nought IS leaving the line out. It passed while
    # proving nothing, which is the one thing a plant must not do. What can
    # actually go wrong is `priced`: forced True, a note with no prices on it
    # at all prints "Total 0.00" - a van valued at nothing rather than a van
    # nobody has priced.
    # Planted on the FLAG'S INITIAL VALUE, not on the `if` that sets it.
    # Widening that `if` to `if True:` puts `float(None)` into the sum on the
    # next line, so the builder raises instead of regressing - and a plant
    # that crashes proves nothing about the document.
    ok = planted(PDF, [(
        "    priced = False", "    priced = True")],
        "valued at nothing",
        "a money total on a note with no prices") and ok

    # A RECEIPT SERVED BEFORE ANYBODY COUNTED IS PLANTED IN THE GUARD THAT
    # NOW OWNS THAT RULE. It went with the two checks above: the plant has
    # to live where the check that catches it lives, or it reports correct
    # source as a missed bug. See
    # `a-received-transfer-has-a-goods-received-voucher`, which calls the
    # route instead of reading it.

    # The download narrowed to the branch that raised it.
    ok = planted(ROUTER, [(
        "    from ..services import pharmacy_identity, transfer_pdf\n\n"
        "    with branch_scope.every_branch():",
        "    from ..services import pharmacy_identity, transfer_pdf\n\n"
        "    if True:")],
        "only the shop that raised",
        "the download narrowed to one branch") and ok

    return 0 if ok else 1


if __name__ == "__main__":
    if "--plant" in sys.argv:
        raise SystemExit(plant())
    raise SystemExit(report(faults()))
