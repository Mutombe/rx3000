"""The quote label overhung the paper on every row, and nobody could see it.

    python -E qa/a-quote-fits-the-sticker-it-is-printed-on.py
    python -E qa/a-quote-fits-the-sticker-it-is-printed-on.py --plant 2
    python -E qa/a-quote-fits-the-sticker-it-is-printed-on.py --all-plants

WHAT THE PHOTOGRAPH SHOWED, and what was actually wrong.

A quote came off the roll clipped at BOTH edges - "CARE XPRESS" printed as
"ARE XPRESS", "QUOTE" as "UOTE", the levy cut off the right - with the shop
block on one sticker and the quote on the next, and a whole blank label
wasted between them. Three separate faults, none of which anything in the
codebase could have caught:

  THE ROW WAS A CHARACTER TOO WIDE. `nn` + ` ` + name + ` ` + qty + price is
  2 + 1 + nameW + 1 + qtyW + priceW, and nameW was width - 3 - qtyW - priceW.
  That sums to width + 1. Every row, every quote, since it was written. The
  two spaces are 2, not 3.

  THE FIGURES ROW WAS NEVER TRUNCATED AT ALL, while every other line in the
  builder was - so a four-figure gross pushed the levy off the edge.

  THE COLUMN COUNT CAME FROM THE RECEIPT ROLL. `textWidth()` is the receipt
  printer's width less the receipt's margins. A die-cut label is a different
  piece of paper. The quote was laid out for one and printed on the other,
  and a character grid has no page, so it ran across the die-cut.

WHAT IS GUARDED, AND WHY IT IS GUARDED THIS WAY.

Two of these are arithmetic and are checked as arithmetic - the row is built
and MEASURED, not read. `a-guard-on-a-proxy-is-not-a-guard`: asserting that
the source says `width - 4` would pass just as happily if the row gained a
column, so the row is assembled exactly as the builder assembles it and its
length compared with the paper.

The drawn label is checked by running `quotePages` itself through esbuild and
Node, with the canvas absent - which is the case `widthOf` already handles,
and deliberately estimates GENEROUSLY, so a layout that passes here passes on
a till with a narrower real face. Every placed string is measured against the
sticker and against the page, at four roll sizes from 38x25 to 58x42, with a
twelve-line script and names long enough to need cutting.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FRONTEND = ROOT / "frontend"
DEVICE = FRONTEND / "src" / "deviceAgent.ts"
LABELPDF = FRONTEND / "src" / "labelPdf.ts"
DISPENSE = FRONTEND / "src" / "pages" / "Dispense.tsx"

#: The rolls a Zimbabwean pharmacy actually loads, smallest first. The small
#: ones matter most: a layout tuned on 58x42 and never tried on 38x25 is a
#: layout that fits the desk it was written at.
ROLLS = [(38, 25), (50, 30), (58, 42), (58, 32)]

#: How much white a line must keep between itself and the die-cut,
#: in millimetres. Not decoration: the gap sensor has a tolerance,
#: the roll walks on the spindle, and a label loaded by hand at seven
#: in the morning is a millimetre out more often than not.
MIN_EDGE_MM = 2.0

#: Driven through esbuild rather than imported, because the layout is
#: TypeScript and the thing being checked is what it COMPUTES.
PROBE = r"""
import { quotePages } from "SRC/labelPdf.ts";
import { quoteLabelLines } from "SRC/deviceAgent.ts";

const PT = 72 / 25.4;
const name = (n) =>
  `AMOXYCILLIN/CLAVULANATE 625MG FILM COATED TABLETS ${n}`;
const quote = {
  lines: Array.from({ length: 12 }, (_, i) => ({
    name: name(i), quantity: 30 + i, price: 1234.56,
  })),
  admin: 1200.5, gross: 16600.75, levy: 16600.75,
  scheme: "PSMAS GENERAL - A VERY LONG SCHEME NAME INDEED",
  patient: "BEAULAH NYARADZO MUGONI-CHIKWANDA",
  rx_number: "RX261100295",
  quoted_by: "Vanessa Tokonyai",
  holds_days: 14,
  pharmacy_name: "CARE XPRESS PHARMACIES",
  pharmacy_address: "52 Josiah Chinamano Ave, Cnr Leopold Takawira, Harare",
  pharmacy_phone: "+263 784 354 998",
  quoted_at: "2026-11-25T16:11:00Z",
  stored: false,
};

const out = [];
for (const [wide, tall] of ROLLS) {
  const pages = quotePages(quote, { wide, tall });
  const seen = [];
  for (const page of pages) {
    for (const p of page.text) {
      // Estimated the same generous way `widthOf` does with no canvas.
      const em = p.font === "mono" ? 0.6 : p.font === "bold" ? 0.62 : 0.55;
      seen.push({
        text: p.text,
        right: (p.x + p.text.length * p.size * em) / PT,
        bottom: p.y / PT,
        left: p.x / PT,
      });
    }
    for (const y of page.rules) seen.push({ rule: y / PT });
  }
  out.push({ wide, tall, pages: pages.length, placed: seen,
             lines: quote.lines.length });
}
// AND THE CHARACTER FALLBACK, CALLED rather than reimplemented here.
// Mirroring its column arithmetic in the guard is a proxy: the copy agrees
// with itself however the original changes, which is how four plants in it
// went unnoticed.
//
// AND WHAT IT RETURNS IS THE ROW, NOT ITS LENGTH. The builder now clamps
// every finished row to the paper, which is right for the product and blind
// for a guard: an arithmetic fault that makes the row a character too wide
// is cut back to exactly the width, so no length check can ever see it.
//
// What the clamp EATS is the end of the row, and the end of the row is the
// PRICE. So the check is that every item row still ends with the figure the
// patient is being asked for. That is the fault stated as what it costs.
const typed = {};
for (const columns of [16, 23, 32, 38, 40]) {
  const small = { ...quote, lines: quote.lines.map((l) => ({ ...l,
    price: 8 })) };
  typed[columns] = {
    rows: quoteLabelLines(small, columns).map((l) => l.text ?? ""),
    // A four-figure price needs room the narrow rolls do not have, so it is
    // only asserted where there is room for it.
    big: columns >= 32
      ? quoteLabelLines(quote, columns).map((l) => l.text ?? "")
      : [],
  };
}
console.log(JSON.stringify({ rolls: out, typed }));
"""


def drawn() -> list[dict]:
    """Run `quotePages` for real and bring back everything it placed."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        probe = Path(tmp) / "probe.mjs"
        src = (FRONTEND / "src").as_posix()
        probe.write_text(
            PROBE.replace("SRC", src).replace("ROLLS", json.dumps(ROLLS)),
            encoding="utf-8")
        built = Path(tmp) / "built.mjs"
        # CALLED AS A BINARY, NOT THROUGH A SHELL. `import.meta.env`
        # has to be defined as a whole OBJECT - `labelPdf` imports `Said`
        # from `api`, which reads VITE_API_BASE the moment the module
        # loads - and a JSON object passed through cmd.exe comes out with
        # its quotes eaten.
        env_json = json.dumps({"DEV": False, "PROD": True,
                               "MODE": "production", "BASE_URL": "/",
                               "SSR": False, "VITE_API_BASE": ""},
                              separators=(",", ":"))
        esbuild = FRONTEND / "node_modules" / ".bin" / "esbuild.cmd"
        if not esbuild.exists():
            raise RuntimeError("esbuild is not installed under frontend/")
        make = subprocess.run(
            [str(esbuild), str(probe), "--bundle", "--format=esm",
             "--platform=node", f"--define:import.meta.env={env_json}",
             f"--outfile={built}"],
            capture_output=True, text=True, cwd=FRONTEND)
        if make.returncode != 0:
            raise RuntimeError(f"esbuild: {make.stderr[-600:]}")
        ran = subprocess.run(["node", str(built)],
                             capture_output=True, text=True, shell=True)
        if ran.returncode != 0:
            raise RuntimeError(f"node: {ran.stderr[-600:]}")
        return json.loads(ran.stdout.strip().splitlines()[-1])


def faults() -> list[str]:
    bad: list[str] = []

    # ---- everything, RUN -----------------------------------------------
    try:
        got = drawn()
    except RuntimeError as e:
        bad.append(f"the quote layout could not be run at all: {e}")
        return bad
    rolls, typed = got["rolls"], got["typed"]

    # ---- the character fallback, MEASURED ------------------------------
    #
    # Every line the builder produces, at every width a Zimbabwean pharmacy
    # might set, compared with that width. This is the fault the photograph
    # showed and it was arithmetic all along: `nn` + ` ` + name + ` ` + qty
    # + price is width + 1 when nameW is width - 3 - qtyW - priceW.
    for columns, got in sorted(typed.items(), key=lambda kv: int(kv[0])):
        width = int(columns)
        # 16 columns cannot carry a price at all: the floors alone - four
        # for a quantity, six for a figure, four for a name, four of
        # furniture - come to eighteen. It is kept here for the length
        # check, which it must still pass, but nothing is asserted about a
        # price that has nowhere to go. The narrowest roll anybody loads is
        # 38mm, which is 23.
        for rows, price in ((got["rows"], "8.00" if width >= 23 else ""),
                            (got["big"], "1234.56")):
            over = [r for r in rows if len(r) > width]
            if over:
                bad.append(
                    f"at {columns} columns the quote produces {len(over)} "
                    f"line(s) longer than the paper - the longest is "
                    f"{max(len(r) for r in over)} - so the thermal head clips "
                    f"them and says nothing")
            # An item row is one that starts with its two-digit number. Its
            # last characters are the price, and the clamp eats the END, so a
            # row whose arithmetic overhangs loses exactly the figure the
            # patient is being charged.
            # MATCHED ON THE MEDICINE, not on "two digits and a space":
            # the shop address is "52 Josiah Chinamano Ave...", which is two
            # digits and a space, and it was being asked to end with a price.
            # Every medicine in the fixture is an AMOXYCILLIN, cut short on a
            # narrow roll but never past the first four letters.
            items = [r for r in rows
                     if r[:2].isdigit() and r[2:3] == " "
                     and r[3:7].upper() == "AMOX"]
            lost = ([r for r in items if not r.rstrip().endswith(price)]
                    if price else [])
            if lost:
                bad.append(
                    f"at {columns} columns {len(lost)} of {len(items)} item "
                    f"row(s) no longer end with the price - e.g. "
                    f"{lost[0][-14:]!r}. The row overhangs the paper and the "
                    f"clamp cuts the one number the patient is being asked "
                    f"for")
            if rows and not items:
                bad.append(f"at {columns} columns the quote has no item rows "
                           f"at all, so this check proves nothing")

    # ---- the drawn label, MEASURED -------------------------------------
    for roll in rolls:
        wide, tall = roll["wide"], roll["tall"]
        where = f"on a {wide}x{tall} roll"
        if not roll["pages"]:
            bad.append(f"{where} the quote produced NO label at all. A quote "
                       f"that cannot be printed is a patient told to come "
                       f"back")
            continue
        for item in roll["placed"]:
            if "rule" in item:
                if item["rule"] > tall:
                    bad.append(f"{where} a rule is drawn {item['rule']:.1f}mm "
                               f"down a {tall}mm sticker")
                continue
            short = item["text"][:28]
            # ON THE PAPER IS NOT ENOUGH; IT HAS TO BE CLEAR OF THE EDGE.
            #
            # "make sure our data fits perfectly no matter how misaligned the
            # label might be" - a die-cut roll is never exactly where the
            # printer thinks it is, so a layout that ends exactly at the edge
            # loses its first character the moment the roll walks a
            # millimetre on the spindle. Asserting the MARGIN rather than the
            # overflow is what makes that a property.
            if item["left"] < MIN_EDGE_MM:
                bad.append(f"{where} {short!r} starts {item['left']:.1f}mm "
                           f"from the edge, inside the {MIN_EDGE_MM}mm the "
                           f"label needs to survive being loaded by hand")
            if item["right"] > wide - MIN_EDGE_MM:
                bad.append(f"{where} {short!r} reaches {item['right']:.1f}mm "
                           f"across a {wide}mm sticker - this is the clipping "
                           f"on the photograph")
            if item["bottom"] > tall - MIN_EDGE_MM:
                bad.append(
                    f"{where} {short!r} sits {item['bottom']:.1f}mm down a "
                    f"{tall}mm sticker, so it prints on the NEXT label - "
                    f"which is what put the shop block on its own")
        # Nothing may be silently dropped: twelve medicines must all appear.
        numbered = sum(1 for i in roll["placed"]
                       if i.get("text", "").isdigit()
                       and len(i.get("text", "")) == 2)
        if numbered < roll["lines"]:
            bad.append(f"{where} only {numbered} of {roll['lines']} medicines "
                       f"were placed. A quote that drops lines is a quote "
                       f"somebody is overcharged against")

    # ---- and that the till actually uses it ------------------------------
    disp = DISPENSE.read_text(encoding="utf-8")
    if "roll.printQuote(" not in disp:
        bad.append("Dispense does not call `printQuote`, so the drawn label "
                   "is never the one that comes off the roll")
    if "quoteLabelLines" in disp:
        bad.append("Dispense still builds the character-grid quote, which is "
                   "the layout that was clipped")
    return bad


PLANTS = {
    1: ("put the off-by-one back",
        "frontend/src/deviceAgent.ts",
        "const nameW = Math.max(4, width - 4 - qtyW - priceW);",
        "const nameW = Math.max(4, width - 3 - qtyW - priceW);"),
    7: ("let the name keep its floor and the row overhang on a 38mm roll",
        "frontend/src/deviceAgent.ts",
        "    while (width - 4 - qtyW - priceW < 8 && (qtyW > 4 "
        "|| priceW > 6)) {\n"
        "      if (priceW > 6) priceW -= 1; else qtyW -= 1;\n"
        "    }\n"
        "    const nameW = Math.max(4, width - 4 - qtyW - priceW);",
        "    const nameW = Math.max(8, width - 4 - qtyW - priceW);"),
    8: ("stop cutting the finished row to the paper",
        "frontend/src/deviceAgent.ts",
        "`${n} ${name} ${qty}${price}`.slice(0, width) });",
        "`${n} ${name} ${qty}${price}` });"),
    2: ("stop truncating the figures row",
        "frontend/src/deviceAgent.ts",
        "      text: (`Admin:${o.admin.toFixed(2)}  "
        "Gross:${o.gross.toFixed(2)}  `\n"
        "             + `Levy:${o.levy.toFixed(2)}`).slice(0, width),",
        "      text: `Admin:${o.admin.toFixed(2)}  "
        "Gross:${o.gross.toFixed(2)}  `\n"
        "            + `Levy:${o.levy.toFixed(2)}`,"),
    3: ("take the safety margin off the drawn label",
        "frontend/src/labelPdf.ts",
        "const QUOTE_SLACK_MM = 0.7;",
        "const QUOTE_SLACK_MM = -1.6;"),
    4: ("stop cutting a long medicine name to its column",
        "frontend/src/labelPdf.ts",
        "    if (widthOf(t, font, size) <= limit) return t;",
        "    if (true) return t;"),
    5: ("lay the medicines out without allowing for the shop block",
        "frontend/src/labelPdf.ts",
        "    const spare = room - tall(head) - tall(foot) - furniture;",
        "    const spare = room - tall(head);"),
    6: ("go back to printing the character grid",
        "frontend/src/pages/Dispense.tsx",
        "      await roll.printQuote(quote);",
        "      await printRoll(\"price\", quoteLabelLines(quote as any, "
        "roll.textWidth()));"),
}


def plant(n: int) -> int:
    what, rel, old, new = PLANTS[n]
    path = ROOT / rel
    before = path.read_text(encoding="utf-8")
    if before.count(old) != 1:
        print(f"plant {n} ({what}): its anchor is not in {rel} exactly once "
              f"({before.count(old)}). The guard cannot be trusted until the "
              f"anchor is fixed.")
        return 1
    path.write_text(before.replace(old, new, 1), encoding="utf-8")
    try:
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        done = subprocess.run([sys.executable, "-E", str(Path(__file__))],
                              capture_output=True, text=True, env=env)
        noticed = done.returncode != 0
    finally:
        path.write_text(before, encoding="utf-8")
    print(f"plant {n} ({what}): "
          + ("caught" if noticed else "NOT CAUGHT - the guard is blind to it"))
    return 0 if noticed else 1


def report() -> int:
    # One line per distinct fault. The same overflow repeats on every page
    # of every roll, and forty copies of one sentence hides the other three.
    seen, bad = set(), []
    for line in faults():
        if line not in seen:
            seen.add(line); bad.append(line)
    for line in bad:
        print(f"  {line}")
    if bad:
        print(f"\n{len(bad)} fault(s)")
        return 1
    print("ok   a twelve-line quote fits inside 38x25, 50x30, 58x32 and "
          "58x42 stickers, drops no medicine, and crosses no die-cut")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--plant", type=int)
    ap.add_argument("--all-plants", action="store_true")
    args = ap.parse_args()
    if args.all_plants:
        raise SystemExit(sum(plant(n) for n in sorted(PLANTS)))
    if args.plant:
        raise SystemExit(plant(args.plant))
    raise SystemExit(report())
