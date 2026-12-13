# -*- coding: utf-8 -*-
"""Load Chinamano's inter-branch transfer history from their old system.

WHAT THE FILE IS

A goods-received report exported from the pharmacy's previous system, headed
CARE EXPRESS CHINAMANO, covering 23 April 2025 to 13 December 2026. It is one
row per LINE, with the document's own fields repeated on every row, and it
holds everything that ever came in - supplier invoices included.

Only the inter-branch documents are loaded. The report's `Tran Cd` column says
which is which:

    IBT  an inter-branch transfer in     IBC  an inter-branch credit
    INV  a supplier invoice              CRN  a supplier credit note
    PMT  a payment

and no document in the file mixes two, which is what makes the split safe.

TWO THINGS THE FILE MEANS THAT IT DOES NOT SAY

  * `Qty` IS IN PACKS, not units. A line reading 0.17 against a pack size of
    30 is five tablets, not a sixth of a tablet, and loading it as 0 would
    have quietly dropped 103 lines - every part-pack movement in twenty
    months. Units are `Qty x PackSize`, which lands on a whole number for
    7,794 of 7,813 lines; the remaining 19 are the export's own rounding and
    go to the nearest unit.
  * `Supplier` ON AN INTER-BRANCH DOCUMENT IS THE OTHER BRANCH. "CARE XPRESS"
    is Central Avenue and "CARE XPRESS LOBENGULA" is Lobengula. Some IBT
    documents name an outside shop instead - BESCO SHOP, DOWN TOWN - which is
    a buy-in from a neighbouring pharmacy and not an inter-branch transfer at
    all. Those CANNOT be loaded: a transfer note's `from_branch_id` is NOT
    NULL and there is no branch to put there. They are counted and named in
    the report rather than dropped silently.

EVERY LINE CARRIES ITS OWN REFERENCE, AND HAS TO

`branch_transfers` has a unique index on (pharmacy_id, reference) - and the
MODEL does not declare it. `BranchTransfer.__table_args__` is None, so reading
the model says a reference may repeat, and the database says it may not. The
first load of this file wrote the document's own number onto all 39 lines of
INV0000055 and was refused on line two.

The house convention is in the references already on file -
`IBT-20261208-0001/1` - so a line is the document's number with its line
position after a slash. That makes each line findable by the number the
pharmacy knows, which is the point of carrying their references at all rather
than issuing new ones.

WHAT IT DOES NOT DO

It does not move a single unit of stock. `services/transfer_notes` is what
moves stock, through `raise_note`, `agree` and `count_in`; this writes the
rows those functions would have left behind, and nothing else. The stock is
already where this history says it ended up - that is what makes it history -
and a load that also moved it would count every movement twice.

DIRECTION, WHICH IS AN ASSUMPTION AND IS MARKED AS ONE

This is CHINAMANO's received-goods report, so an IBT came IN: the other branch
despatched and Chinamano counted. An IBC is a credit, and is loaded as the
reverse - Chinamano back to the other branch. If that is backwards for this
pharmacy it is 632 lines of 7,813, every one of them carrying its original
`Tran Cd` in the note, so it can be found and turned round without reading the
spreadsheet again.

    python -E chinamano_ibt_history.py "<file.xlsx>"           # say what it would do
    python -E chinamano_ibt_history.py "<file.xlsx>" --write
    python -E chinamano_ibt_history.py "<file.xlsx>" --undo
"""
from __future__ import annotations

import argparse
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
PHARMACY = 5
HOME_CODE = "CX-CHI"                     # the branch whose report this is
#: Written into every note this script creates, and the only way back out.
MARK = "IBT-HISTORY-CHINAMANO"
#: What the old system's supplier name means on an inter-branch document.
BRANCH_OF = {
    "CARE XPRESS": "CX-CEN",
    "CARE XPRESS LOBENGULA": "CX-LOB",
}
INTER_BRANCH = ("IBT", "IBC")


def target_url() -> str:
    for line in (HERE / ".env").read_text(encoding="utf-8").splitlines():
        if line.strip().startswith("SEED_TARGET_URL="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("No SEED_TARGET_URL in backend/.env")


def read_documents(path: Path) -> dict:
    """The file's inter-branch documents, keyed by their own GRV number."""
    import openpyxl

    ws = openpyxl.load_workbook(path, read_only=True, data_only=True).worksheets[0]
    rows = [r for r in ws.iter_rows(values_only=True)][8:]
    rows = [r for r in rows if any(c is not None and str(c).strip() for c in r)]

    docs: dict = defaultdict(lambda: {"lines": [], "kind": "", "supplier": "",
                                      "when": None, "order_no": ""})
    for r in rows:
        kind = str(r[8] or "").strip().upper()
        if kind not in INTER_BRANCH:
            continue
        ref = str(r[1] or "").strip()
        if not ref:
            continue
        d = docs[ref]
        d["kind"] = kind
        d["supplier"] = str(r[12] or "").strip().upper()
        d["order_no"] = str(r[2] or "").strip()[:40]
        try:
            d["when"] = datetime.fromisoformat(str(r[0])[:19])
        except Exception:
            d["when"] = d["when"] or datetime.utcnow()
        # Units, not packs. See the note at the top.
        try:
            packs = float(r[18] or 0)
            size = float(r[17] or 1) or 1.0
        except (TypeError, ValueError):
            continue
        units = int(round(packs * size))
        if units < 1 and packs > 0:
            units = 1                     # a real movement, smaller than a unit
        d["lines"].append({
            "code": str(r[15] or "").strip().rstrip(",").upper(),
            "name": str(r[16] or "").strip(),
            "units": units,
            "value": float(r[24] or 0),
        })
    return dict(docs)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("workbook")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--undo", action="store_true")
    args = ap.parse_args()

    from sqlalchemy import create_engine, text
    engine = create_engine(target_url(), pool_pre_ping=True)

    if args.undo:
        with engine.begin() as c:
            notes = [r[0] for r in c.execute(text(
                "SELECT id FROM transfer_notes WHERE pharmacy_id=:p "
                "AND notes LIKE :m"), {"p": PHARMACY, "m": f"%{MARK}%"})]
            if not notes:
                print(f"Nothing carries {MARK}. Nothing to undo.")
                return 0
            lines = c.execute(text(
                "DELETE FROM branch_transfers WHERE note_id = ANY(:ids)"),
                {"ids": notes}).rowcount
            c.execute(text("DELETE FROM transfer_notes WHERE id = ANY(:ids)"),
                      {"ids": notes})
            print(f"Removed {len(notes)} note(s) and {lines} line(s).")
        return 0

    docs = read_documents(Path(args.workbook))
    print(f"{len(docs)} inter-branch document(s) in the file, "
          f"{sum(len(d['lines']) for d in docs.values())} line(s).")

    with engine.begin() as c:
        branches = {r[1]: (r[0], r[2]) for r in c.execute(text(
            "SELECT id, code, name FROM branches WHERE pharmacy_id=:p"),
            {"p": PHARMACY})}
        for code in (HOME_CODE, *BRANCH_OF.values()):
            if code not in branches:
                print(f"  No branch {code} at pharmacy {PHARMACY}.")
                return 1
        home_id, home_name = branches[HOME_CODE]
        print(f"  Home branch: {home_name} (id {home_id})")

        # THREE WAYS TO RECOGNISE A MEDICINE, TRIED IN THAT ORDER.
        #
        # The old system's "Item Code" is its stock code for most lines and
        # plainly a BARCODE for others - 35930934, 546465 - because somebody
        # scanned the box rather than typing the code. Both are real answers
        # and both are exact, so both are tried before anything inexact is.
        #
        # The name is tried last and ONLY where it names exactly one product.
        # This catalogue has 196 groups of products sharing a name, and
        # picking the first of them would file a transfer against a strength
        # nobody moved. A name that is not unique is treated as no match.
        catalogue = {str(r[1]).strip().upper(): r[0] for r in c.execute(text(
            "SELECT id, stock_code FROM products "
            "WHERE pharmacy_id=:p AND stock_code IS NOT NULL "
            "AND stock_code <> ''"), {"p": PHARMACY})}
        barcodes = {str(r[1]).strip().upper(): r[0] for r in c.execute(text(
            "SELECT id, barcode FROM products "
            "WHERE pharmacy_id=:p AND barcode IS NOT NULL "
            "AND barcode <> ''"), {"p": PHARMACY})}
        by_name: dict = {}
        for pid, nm in c.execute(text(
                "SELECT id, name FROM products WHERE pharmacy_id=:p"),
                {"p": PHARMACY}):
            key = " ".join(str(nm or "").upper().split())
            if not key:
                continue
            by_name[key] = None if key in by_name else pid
        shared = sum(1 for v in by_name.values() if v is None)
        print(f"  Catalogue: {len(catalogue)} stock code(s), "
              f"{len(barcodes)} barcode(s), "
              f"{len(by_name) - shared} name(s) that name one product "
              f"({shared} shared)")

        # Both tables, because the note's reference is NOT unique and the
        # line's is. A half-finished load cannot happen - the whole thing is
        # one transaction - but a SECOND run of the same file must not write
        # the same history twice, and the line is where the database would
        # catch it, four thousand rows in.
        already = {r[0] for r in c.execute(text(
            "SELECT reference FROM transfer_notes WHERE pharmacy_id=:p"),
            {"p": PHARMACY})}
        already |= {str(r[0]).split("/")[0] for r in c.execute(text(
            "SELECT reference FROM branch_transfers WHERE pharmacy_id=:p"),
            {"p": PHARMACY})}

    # ---- what can be loaded, and what cannot ---------------------------
    plan, outside, seen_before = [], Counter(), 0
    missing, found = Counter(), Counter()
    for ref, d in sorted(docs.items(), key=lambda kv: kv[1]["when"] or datetime.min):
        code = BRANCH_OF.get(d["supplier"])
        if code is None:
            outside[d["supplier"]] += len(d["lines"])
            continue
        if ref in already:
            seen_before += 1
            continue
        other_id = branches[code][0]
        lines = []
        for ln in d["lines"]:
            pid = catalogue.get(ln["code"])
            how = "code"
            if pid is None:
                pid = barcodes.get(ln["code"])
                how = "barcode"
            if pid is None:
                pid = by_name.get(" ".join(ln["name"].upper().split()))
                how = "name"
            if pid is None:
                missing[f'{ln["code"]} {ln["name"][:30]}'] += 1
                continue
            found[how] += 1
            lines.append((pid, ln["units"], ln["value"]))
        if not lines:
            continue
        inbound = d["kind"] == "IBT"
        plan.append({
            "reference": ref[:30],
            "from_branch_id": other_id if inbound else home_id,
            "to_branch_id": home_id if inbound else other_id,
            "order_no": d["order_no"],
            "when": d["when"],
            "kind": d["kind"],
            "supplier": d["supplier"],
            "lines": lines,
        })

    unmatched = sum(missing.values())
    matched = sum(len(p["lines"]) for p in plan)
    print()
    print(f"  loadable documents     : {len(plan)}")
    print(f"  loadable lines         : {matched}")
    print(f"     by stock code       : {found['code']}")
    print(f"     by barcode          : {found['barcode']}")
    print(f"     by name, unique     : {found['name']}")
    print(f"  value                  : "
          f"{sum(v for p in plan for _, _, v in p['lines']):,.2f}")
    print(f"  already on file        : {seen_before} document(s) with that reference")
    print()
    print(f"  lines whose stock code is not in the catalogue: {unmatched}")
    for name, n in missing.most_common(8):
        print(f"      {n:4d}x  {name}")
    if len(missing) > 8:
        print(f"      ... and {len(missing) - 8} more distinct code(s)")
    print()
    print(f"  lines naming a shop that is not a branch: {sum(outside.values())}")
    for name, n in outside.most_common(6):
        print(f"      {n:4d}x  {name}")

    which = Counter(p["kind"] for p in plan)
    print()
    print(f"  in  (IBT, other branch -> {home_name}): {which['IBT']} document(s)")
    print(f"  out (IBC, {home_name} -> other branch): {which['IBC']} document(s)")

    if not args.write:
        print("\nDry run. Add --write to load them.")
        return 0

    # ---- write ----------------------------------------------------------
    with engine.begin() as c:
        made = 0
        for p in plan:
            note = c.execute(text("""
                INSERT INTO transfer_notes
                  (reference, from_branch_id, to_branch_id, status, order_no,
                   notes, despatched_at, counted_at, closed_at, created_at,
                   pharmacy_id)
                VALUES (:ref, :frm, :to, 'closed', :ord, :notes,
                        :when, :when, :when, :when, :p)
                RETURNING id"""), {
                "ref": p["reference"], "frm": p["from_branch_id"],
                "to": p["to_branch_id"], "ord": p["order_no"],
                "notes": (f"{MARK} | {p['kind']} | {p['supplier']} | "
                          f"loaded from the old system"),
                "when": p["when"], "p": PHARMACY}).scalar()
            c.execute(text("""
                INSERT INTO branch_transfers
                  (note_id, reference, from_branch_id, to_branch_id,
                   product_id, quantity, status, quantity_received,
                   counted_quantity, despatched_at, received_at, pharmacy_id)
                VALUES (:note, :ref, :frm, :to, :pid, :qty, 'closed', :qty,
                        :qty, :when, :when, :p)"""), [{
                "note": note,
                # The document's number with the line's position after it.
                # Unique per pharmacy, which the database insists on and the
                # model does not mention - see the note at the top.
                "ref": f'{p["reference"]}/{n}'[:30],
                "frm": p["from_branch_id"], "to": p["to_branch_id"],
                "pid": pid, "qty": qty, "when": p["when"], "p": PHARMACY}
                for n, (pid, qty, _) in enumerate(p["lines"], start=1)])
            made += 1
        print(f"\nLoaded {made} document(s) and {matched} line(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
