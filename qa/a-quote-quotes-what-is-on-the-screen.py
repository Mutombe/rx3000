# -*- coding: utf-8 -*-
"""A quote says what the screen says, on the roll the pharmacy already has.

Three faults, all reported from the counter in one message:

  1. "why do you change overidden prices in the downloaded quote anyway"

     Both quote printers priced every line again through `/api/quick-price`,
     which takes a product, a quantity and a scheme and nothing else. A price
     somebody had set by hand, authorised with a code and printed on the row
     was discarded, and the catalogue's price was quoted over the top of it -
     silently, and correctly as far as the paper could tell. They price
     through `/api/script-totals` with `pricedItems` now, which is the same
     question the footer under the table asks, so the sheet, the sticker and
     the screen cannot disagree.

  2. "quotes are printed as quote labels... dont pop up any silly windows"

     The Quote button opened a browser print dialog for an A4 sheet. The
     label was written, correct, and reachable only from a menu nobody opens
     mid-quote. The button prints the roll; the sheet keeps its place in the
     print menu for an email or the file.

  3. "why do you clear the whole dispensing console when i click the quote
      button, sometimes i want to use the medicine in the table for the quote"

     New quote clears, because that is what New means. What was missing was
     turning the basket in hand into a quote without retyping it. `flipQuoting`
     does both directions and touches nothing but the flag.

    python -E qa/a-quote-quotes-what-is-on-the-screen.py
    python -E qa/a-quote-quotes-what-is-on-the-screen.py --plant
"""
import os
import re
import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parents[1]
DISP = ROOT / "frontend" / "src" / "pages" / "Dispense.tsx"

findings: list[str] = []


def report(ok: bool, said: str) -> None:
    print(f"  {'ok  ' if ok else 'FAIL'}  {said}")
    if not ok:
        findings.append(said)


def sweep() -> None:
    print("A quote quotes what is on the screen")
    front = DISP.read_text(encoding="utf-8", errors="replace")

    label = re.search(r"async function printPriceQuote\(\)(.*?)\n  }\n",
                      front, re.S)
    sheet = re.search(r"async function printQuote\(\)(.*?)\n  }\n",
                      front, re.S)
    if not label or not sheet:
        report(False, "printPriceQuote or printQuote has moved")
        return
    label, sheet = label.group(1), sheet.group(1)

    # ---- 1. priced like the screen, not like the catalogue ----------------
    for what, body in (("the label", label), ("the A4 quotation", sheet)):
        report("/api/script-totals" in body,
               f"{what} asks the question the footer asks")
        # THE BASKET, not a rebuilt list. `pricedItems` is the one place
        # `unit_price` is attached to a line; a quote that assembled its own
        # items would be free to leave it out again, which is the whole bug.
        report("items: pricedItems" in body,
               f"{what} sends the basket that carries a hand-set price")
        # THE CALL, not the word. The comment above each of these explains
        # what `/api/quick-price` used to do here and names it, so a check
        # for the bare string failed on correct source.
        report('api.post<any>("/api/quick-price"' not in body,
               f"{what} no longer reprices each line from the catalogue")

    # ---- 2. the button prints the roll ------------------------------------
    button = re.search(r"\{quoting \? \(\s*<button[^>]*?onClick=\{(\w+)\}",
                       front, re.S)
    report(button is not None and button.group(1) == "printPriceQuote",
           "the Quote button prints the label roll, not a print window")
    report(re.search(r'\{ key: "q", label: "Quotation \(A4\)"[\s\S]{0,200}?'
                     r"run: printQuote", front) is not None,
           "and the sheet is still reachable, from the print menu")

    # ---- 3. the basket survives becoming a quote --------------------------
    flip = re.search(r"function flipQuoting\(\)(.*?)\n  }\n", front, re.S)
    if not flip:
        report(False, "flipQuoting has gone")
        return
    flip = flip.group(1)
    # THE WHOLE POINT. `newScript` empties the console; a flip that called it
    # would be New quote by another name and would lose the six medicines
    # this exists to keep.
    report("newScript" not in flip and "setItems" not in flip
           and "setPatient" not in flip,
           "turning a script into a quote keeps the medicines and the patient")
    report("setQuoting" in flip, "and it is the flag that moves")
    report(front.count("Make it a quote") >= 1
           and front.count("Make it a script") >= 1,
           "both directions are offered by name")
    report(re.search(r"items\.length > 0 && \(\s*\n\s*<button[^>]*"
                     r"onClick=\{flipQuoting\}", front) is not None,
           "offered only with something on the table, where New quote is the "
           "other answer")


PLANTS = [
    (DISP,
     """      const priced = await api.post<any>("/api/script-totals", {
        items: pricedItems,
        medical_aid_id: patient?.medical_aid_id ?? null,
      });
      const head = await letterhead();
      const at = (i: number) => priced?.lines?.[i] ?? {};
      const lines = quoteLabelLines({""",
     """      const priced = await api.post<any>("/api/script-totals", {
        items: items.map((i) => ({ product_id: i.product.id,
                                   quantity: i.quantity })),
        medical_aid_id: patient?.medical_aid_id ?? null,
      });
      const head = await letterhead();
      const at = (i: number) => priced?.lines?.[i] ?? {};
      const lines = quoteLabelLines({""",
     "the label drops the hand-set price again"),
    (DISP,
     """                          disabled={items.length === 0} onClick={printPriceQuote}
                          aria-label="Print the quote label\"""",
     """                          disabled={items.length === 0} onClick={printQuote}
                          aria-label="Print the quote label\"""",
     "the Quote button opens a print window again"),
    (DISP,
     """  function flipQuoting() {
    setQuoting((was) => {""",
     """  function flipQuoting() {
    newScript();
    setQuoting((was) => {""",
     "turning a script into a quote empties the console"),
    (DISP,
     """    { key: "q", label: "Quotation (A4)",""",
     """    { key: "q", label: "Quotation on paper",""",
     "the A4 quotation loses its name in the print menu"),
]


def plant() -> int:
    bad = 0
    for path, anchor, broken, says in PLANTS:
        original = path.read_bytes()
        text = original.decode("utf-8").replace("\r\n", "\n")
        if text.count(anchor) != 1:
            print(f"  PLANT   {says}: source moved ({text.count(anchor)})")
            bad += 1
            continue
        path.write_text(text.replace(anchor, broken, 1), encoding="utf-8")
        try:
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            done = subprocess.run(
                [sys.executable, "-E", str(Path(__file__).resolve())],
                capture_output=True, text=True, env=env, cwd=str(ROOT))
            caught = done.returncode != 0
        finally:
            path.write_bytes(original)
        print(f"  {'bites ' if caught else 'MISSED'}  {says}")
        if not caught:
            bad += 1
    return bad


if __name__ == "__main__":
    if "--plant" in sys.argv:
        print("Planting each fault and checking the guard bites")
        raise SystemExit(1 if plant() else 0)
    sweep()
    if findings:
        print(f"\n{len(findings)} finding(s)")
        raise SystemExit(1)
    print("\nclean")
