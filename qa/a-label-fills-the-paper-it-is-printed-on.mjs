/** A label is set as large as the sticker allows, and carries no barcode.
 *
 * ASKED FOR: "Lets remove the barcode and the label and make sure our text
 * is very visible and fit the square label paper ... Goes the same for the
 * free label and the quote label the free type and the quote label should
 * be beautiful as well. The dispensary label is small texted but it looks
 * good."
 *
 * THREE LABELS, ONE FAULT. Each sized itself by starting at a number
 * somebody chose and walking DOWN until it fitted:
 *
 *   dispensing   fitScale returned 1 the moment the label fitted
 *   free type    started at 9pt
 *   quote        capped the start at 8pt whatever the paper was
 *
 * All three are correct on the sticker they were written for and all three
 * leave a bigger one a third empty, which is what "small texted" means. The
 * walk down is unchanged in every case; only where it begins has moved, so
 * a crowded label still lands exactly where it did.
 *
 * AND THE PAPER WAS WRONG. The default was 58x42; the roll on the counter
 * is 56x49 - both too wide and 7mm too short, so every label was laid out
 * for paper nobody had.
 *
 * THE BARCODE IS GONE from the dispensing label, by instruction. `layout`
 * stopped reserving room for it and `labelBarcode` draws it - two separate
 * functions, and changing one without the other would print bars over the
 * words that moved up into their space. The note it replaced recorded that
 * MCAZ expect a dispensed script to carry one; the Script barcode sticker
 * is still its own document, which is how it worked before the bars were
 * put on this one.
 */
import { execFileSync } from "node:child_process";
import { writeFileSync, unlinkSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const FE = join(ROOT, "frontend");
const PROBE = join(FE, "__label_probe.mts");

const SCRIPT = `
const { labelPlan, labelPlacement, labelBarcode, typedPlacement, quotePages,
        labelHeightMm, DEFAULT_STICKER } = await import("./src/labelPdf") as any;
const { charsAcross } = await import("./src/shellPrinter") as any;
const { widthOf } = await import("./src/labelPdf") as any;
const light: any = {
  rx_number: "RX261200184", product_name: "DORZOLAMIDE/TIMOLOL 2% EYE DROPS 5ML",
  directions: "Instil one drop into the affected eye twice daily.",
  patient_name: "VANESSA TOKONYAI", quantity: 1, dispensed_on: "12 Dec 2026",
  pharmacist: "N. Sandalamu", pharmacy_name: "Care Xpress Pharmacies",
  pharmacy_address: "Chinamano Ave, Harare", pharmacy_phone: "+263242700111",
  warnings: [],
};
const heavy: any = { ...light,
  product_name: "CO-AMOXICLAV 625MG FILM-COATED TABLETS 21S (AUGMENTIN)",
  directions: "Take ONE tablet by mouth THREE times a day with food for seven "
            + "days. Complete the course even if you feel better.",
  warnings: ["Keep out of reach of children.", "May cause drowsiness.",
             "Complete the course.", "Store below 25C."],
};
const pt = (rows: any[]) => rows.map((r) => r.size);
// The directions are the one part set in the typewriter face, and they
// live on dosage_instructions - a label without them never shows it.
// (No backticks in here: this whole probe is a template literal, and one
// closes it early. The error reads as a syntax error in the generated
// file, which is nowhere near where the backtick was typed.)
// The label in the photograph: a medicine, a direction, a warning, and
// nothing else - no patient, no shop block, so no section has anything
// under it.
const bare: any = { product_name: "CHLORPHENIRAMINE 4MG X 20 TABLETS",
  dosage_instructions: "TAKE 1 TABLET THREE TIMES A DAY",
  warnings: ["MAY CAUSE DROWSINESS"] };
const withSig: any = { ...light,
  dosage_instructions: "Instil one drop into the affected eye twice daily." };
const short = typedPlacement(["SPECIAL ORDER", "Collect Friday"], DEFAULT_STICKER);
const long = typedPlacement(
  ["STOCK NOTE", ...Array.from({ length: 13 }, (_, i) => "line " + (i + 1))],
  DEFAULT_STICKER);
const quote = quotePages({ lines: [{ name: "PARACETAMOL 500MG", quantity: 20, price: 3.5 }],
  currency: "USD", pharmacy_name: "Care Xpress", for_whom: "Walk-in",
  priced_by: "N.S.", holds_for: "7 days" } as any, DEFAULT_STICKER);
console.log(JSON.stringify({
  sticker: DEFAULT_STICKER,
  lightScale: labelPlan(light, DEFAULT_STICKER).scale,
  heavyScale: labelPlan(heavy, DEFAULT_STICKER).scale,
  lightMaxPt: Math.max(...pt(labelPlacement(light, DEFAULT_STICKER))),
  heavyMaxPt: Math.max(...pt(labelPlacement(heavy, DEFAULT_STICKER))),
  bars: !!labelBarcode(light, DEFAULT_STICKER),
  typedShortPt: Math.max(...pt(short)),
  typedLongPt: Math.max(...pt(long)),
  typedLongRows: long.length,
  quoteMaxPt: Math.max(...pt(quote[0].text)),
  // AND WHETHER IT FILLS THE STICKER, which is a different question from
  // how big its type is. Reported from the counter with a photograph:
  // "the info is crumbled in the top left corner" - laid out for a 58x42
  // sheet on 56x49 paper, at a size capped at 8pt.
  quoteDeepMm: Math.max(...quote[0].text.map((r: any) => r.y)) / (72 / 25.4),
  quoteWideMm: Math.max(...quote[0].text.map(
    (r: any) => r.x + widthOf(r.text, r.font, r.size))) / (72 / 25.4),
  quotePages: quote.length,
  // DOES IT ACTUALLY FILL THE PAPER, or merely fit on it? The first
  // ceiling tried here was 1.5 and left 17.5mm of a 49mm sticker blank -
  // "not utilizing space at the bottom and shrinking text that even a
  // grandmother with glasses would struggle to read".
  // WHERE THE TEXT ACTUALLY LANDS, not how tall the layout was before it
  // was positioned. The two parted company the moment the slack started
  // being shared out: labelHeightMm still says 33mm for a label whose
  // words run from 16mm to 34mm.
  balance: Object.fromEntries(["light", "heavy", "bare"].map((k) => {
    const l = { light, heavy, bare }[k];
    const ys = labelPlacement(l, DEFAULT_STICKER).map((r: any) => r.y / (72 / 25.4));
    return [k, { above: Math.min(...ys),
                 below: DEFAULT_STICKER.tall - Math.max(...ys) }];
  })),
  lightMinPt: Math.min(...pt(labelPlacement(light, DEFAULT_STICKER))),
  fonts: {
    dispensing: [...new Set(labelPlacement(withSig, DEFAULT_STICKER).map((r: any) => r.font))].sort(),
    typed: [...new Set(short.map((r: any) => r.font))].sort(),
    quote: [...new Set(quote[0].text.map((r: any) => r.font))].sort(),
  },
  // The ESC/POS half: a roll sticker has no type size, it has columns.
  cols56: charsAcross(56),
  cols38: charsAcross(38),
  cols80: charsAcross(80),
}));
`;

function measure() {
  writeFileSync(PROBE, SCRIPT);
  try {
    const out = execFileSync("npx", ["tsx", "__label_probe.mts"],
                             { cwd: FE, encoding: "utf8", shell: true });
    const line = out.trim().split("\n").filter((l) => l.startsWith("{")).pop();
    return JSON.parse(line);
  } finally {
    try { unlinkSync(PROBE); } catch { /* already gone */ }
  }
}

function checks() {
  const wrong = [];
  const say = (ok, what) => {
    console.log((ok ? "  OK   " : "   X   ") + what);
    if (!ok) wrong.push(what);
  };

  const m = measure();

  say(m.sticker.wide === 56 && m.sticker.tall === 49,
      `the label is drawn to the roll that is loaded `
      + `(${m.sticker.wide}x${m.sticker.tall}, was 58x42)`);

  say(m.bars === false,
      "the dispensing label carries no barcode");

  // THE POINT OF THE WHOLE CHANGE: it grows, it does not merely stop
  // shrinking. A scale of exactly 1 would mean the old behaviour.
  say(m.lightScale > 1.2,
      `a short label is enlarged to fill the paper `
      + `(scale ${m.lightScale.toFixed(2)}, was capped at 1.00)`);
  say(m.heavyScale > 1.0,
      `and a crowded one still gains what room there is `
      + `(scale ${m.heavyScale.toFixed(2)})`);
  say(m.heavyScale <= m.lightScale,
      "a crowded label is never set larger than a sparse one");

  say(m.typedShortPt >= 14,
      `a short free-typed note fills its sticker `
      + `(${m.typedShortPt.toFixed(1)}pt, was a flat 9)`);
  say(m.typedLongPt < m.typedShortPt && m.typedLongRows === 14,
      `and a long one still comes down to fit `
      + `(${m.typedLongPt.toFixed(1)}pt across ${m.typedLongRows} rows)`);

  say(m.quoteMaxPt > 8,
      `the quote label is no longer capped at 8pt on a taller sticker `
      + `(${m.quoteMaxPt.toFixed(1)}pt)`);
  say(m.quotePages >= 1, "and it still pages");
  say(m.sticker.tall - m.quoteDeepMm < 4,
      `the quote reaches the bottom of the sticker rather than sitting in `
      + `the corner (${(m.sticker.tall - m.quoteDeepMm).toFixed(1)}mm spare `
      + `below)`);
  say(m.sticker.wide - m.quoteWideMm < 5,
      `and across it (${(m.sticker.wide - m.quoteWideMm).toFixed(1)}mm spare `
      + `to the right)`);

  // ---- AND THE ROLL LABELS, WHICH COUNT COLUMNS NOT MILLIMETRES ----
  //
  // The delivery and quote stickers are ESC/POS text. They had no size to
  // choose, only a column count, and it was a flat 32 whatever paper was
  // loaded - five characters of blank margin on the 56mm roll here, and
  // an overrun on anything narrower.
  say(m.cols56 === 36,
      `a 56mm roll is 36 columns, not a hard-coded 32 (got ${m.cols56})`);
  say(m.cols38 >= 24 && m.cols38 < m.cols56,
      `a narrower roll gets fewer (38mm -> ${m.cols38})`);
  say(m.cols80 > m.cols56,
      `and a wider one more (80mm -> ${m.cols80})`);

  // ---- IT FILLS THE PAPER, NOT MERELY FITS ON IT ------------------
  // NOT JAMMED AT THE TOP. This is the whole complaint, in a photograph
  // of three stickers: "the info is crumbled in the top left corner".
  // A label either fills its paper or sits balanced on it - what it must
  // never do is stack everything under the top edge and leave a third of
  // the sticker blank underneath.
  for (const [name, b] of Object.entries(m.balance)) {
    const jammed = b.below > b.above + 8;
    say(!jammed,
        `the ${name} label is not stacked against the top edge `
        + `(${b.above.toFixed(1)}mm above, ${b.below.toFixed(1)}mm below)`);
  }
  say(m.lightMinPt >= 8,
      `nothing on it is set smaller than 8pt `
      + `(smallest ${m.lightMinPt.toFixed(1)}pt; at the old scale it was 4.4)`);

  // ---- ONE SET OF FACES ACROSS EVERY LABEL ------------------------
  //
  // "the font that is in the dispensary label should be used across all
  // lables". They draw from one set - bold, plain and the typewriter face
  // for directions and columns - rather than each picking its own.
  // Plain JS in here: this file is a .mjs the guard runner executes
  // directly, and a TypeScript cast is a syntax error in it. Only the
  // probe above is TypeScript, because tsx runs that one.
  const known = ["bold", "mono", "plain"];
  for (const [name, used] of Object.entries(m.fonts)) {
    say(used.every((f) => known.includes(f)),
        `the ${name} label uses the shared faces and no others `
        + `(${used.join(", ")})`);
  }

  return wrong;
}

const wrong = checks();
if (wrong.length) {
  console.log(`\nFAIL a label is set smaller than its paper allows (${wrong.length} wrong)`);
  process.exit(1);
}
console.log("\nok   every label fills the paper it is printed on, and the "
            + "dispensing one carries no bars");
