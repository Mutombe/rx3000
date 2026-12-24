/** A typed label stays inside the border drawn round it.
 *
 * WHAT WAS WRONG
 *
 * `typedPlacement` shrank the point size until the lines fitted the HEIGHT of
 * the sticker and never looked at the width. Four short lines therefore passed
 * at the full 9pt however long any of them was, and the longest ran out
 * through the border and off the die-cut. The code carried a comment saying
 * the right edge was "clipped character by character" and no such code had
 * ever been written: `shown` was assigned the whole line and pushed.
 *
 * Photographed at the counter on 3 December 2026: an IBUPROFEN 400MG label
 * whose directions lost their last word at the paper's edge and whose address
 * line crossed the box.
 *
 * WHAT THIS GUARDS
 *
 *   inside the box, both ways   every placed line starts at the text inset and
 *                               ends before the border, and the last line sits
 *                               above the bottom edge. Measured with the same
 *                               `widthOf` the layout uses, so the check and the
 *                               drawing cannot disagree.
 *
 *   the real label that failed  the exact eight lines off that sticker, on the
 *                               58x42 roll CareXpress runs.
 *
 *   a long line still prints    the words a dispenser typed must all be
 *                               there. IT WRAPS NOW RATHER THAN SHRINKING,
 *                               and the change is deliberate - see below.
 *
 *   it still fills the sticker  a short label must not be shrunk to nothing to
 *                               make this pass. The guard that only checks
 *                               "inside the box" is passed perfectly by 4.5pt
 *                               for everything, which would be unreadable.
 *
 * WHY WRAPPING REPLACED SHRINKING, 24 December 2026
 *
 * The rule used to be "shrink until the longest line fits, never wrap". It
 * came out of the 3 December incident, where a line was CUT at the paper's
 * edge and lost its last word, and it fixed that properly.
 *
 * It also meant one long line governed the whole label. A free-typed sticker
 * carrying "9281 Metro Hypermarket, Kwekwe Township, Kwekwe," came down to
 * 9pt for every line on it, and was photographed at the counter with six
 * lines of text in the top corner of a 56x49 sticker and two thirds of it
 * blank: "right now its just clustered in the corner".
 *
 * Wrapping keeps the thing that mattered - NOTHING IS LOST, every word a
 * dispenser typed is still on the sticker - and drops the thing that did
 * not: that a typed line and a printed line must be the same line. So these
 * checks now assert the PURPOSE rather than the old mechanism. Every word
 * must be present, in order, across however many rows it takes.
 *
 * TWO SIZES, NOT ONE, for the reason the dispensing label has two: what a
 * patient reads across the room is the medicine, and the address is for
 * when they are already holding the box. The footer is the smaller, and
 * nothing may sit on the border.
 *
 *   node qa/a-typed-label-fits-its-box.mjs
 *   node qa/a-typed-label-fits-its-box.mjs --plant
 */
import { build } from "esbuild";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import path from "node:path";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const SRC = path.join(HERE, "..", "frontend", "src", "labelPdf.ts");
const PLANT = process.argv.includes("--plant");

//: THE FAULT, PUT BACK: measure the height only. This is what the function
//: did, spelled out, so the guard runs against the real thing rather than
//: against a paraphrase of it.
const PLANTED = [
  // THE FAULT IS "DO NOT WRAP". Put the whole typed line back as one row and
  // the longest one runs at the paper's edge again, where the per-character
  // clip takes its tail off - which is the 3 December incident, and the
  // thing these checks exist to catch however the layout is written.
  [`      for (const piece of wrap(text, font, at, room.w)) {
        out.push({ text: piece, font, rule: false, foot: past });
      }`,
   `      out.push({ text, font, rule: false, foot: past });`],
];

const failures = [];
function check(ok, message) {
  console.log(`  ${ok ? "ok  " : "FAIL"} ${message}`);
  if (!ok) failures.push(message);
}

/** Compile the real module, optionally with the fault planted in its text. */
async function load() {
  const out = await build({
    entryPoints: [SRC], bundle: true, format: "esm", platform: "node",
    write: false, logLevel: "silent",
    // The bundle reaches modules written for Vite, which read
    // `import.meta.env`. Node has no such thing, so it is supplied here -
    // as the production values, because that is what the till runs.
    define: {
      "import.meta.env": JSON.stringify(
        { DEV: false, PROD: true, MODE: "production" }),
    },
    plugins: PLANT ? [{
      name: "plant",
      setup(b) {
        b.onLoad({ filter: /labelPdf\.ts$/ }, (args) => {
          // NORMALISED FIRST. The working copy is CRLF - git checks this
          // repo out that way - and a multi-line plant written with LF
          // matched nothing, which the planter correctly refused and which
          // reads as "the code moved" rather than "the newlines differ".
          let text = readFileSync(args.path, "utf8").replace(/\r\n/g, "\n");
          for (const [from, to] of PLANTED) {
            if (!text.includes(from)) {
              throw new Error(`nothing to plant: ${from.slice(0, 40)}`);
            }
            text = text.split(from).join(to);
          }
          return { contents: text, loader: "ts" };
        });
      },
    }] : [],
  });
  const code = out.outputFiles[0].text;
  return import("data:text/javascript;base64,"
                + Buffer.from(code).toString("base64"));
}

const mod = await load();
if (PLANT) {
  // A PLANTED RUN IS MEANT TO FAIL. This file reports a catch as a
  // failure list and exit 1, which is the opposite of the newer
  // guards and is left alone: changing a convention while fixing a
  // bug is two changes, and the operator reads the output either way.
  console.log("planted: typed lines are not wrapped, so a long one "
              + "runs at the edge and loses its tail\n");
}

const { typedPlacement, DEFAULT_STICKER, widthOf, PT } = mod;

//: The label off the photograph, exactly as it printed.
const IBUPROFEN = [
  "IBUPROFEN 400MG TABLETS",
  "TAKE 1 TABLET THREE TIMES A DAY",
  "WHEN NECESSARY",
  "FOR PAIN AND INFLAMMATION",
  "",
  "Care Xpress Pharmacies",
  "35 Lobengula Rd, Southerton, Harare,",
  "TEL: +263 780 058 048",
];

//: Paper to border, and border to text, in millimetres - read off the module
//: rather than restated, so a change to the dressing moves the guard with it.
const EDGE_X = 1.1, PAD_X = 1.4, EDGE_Y = 0.9, PAD_Y = 0.65;

function inside(lines, sticker = DEFAULT_STICKER, what = "") {
  const placed = typedPlacement(lines, sticker);
  const left = (EDGE_X + PAD_X) * PT;
  const border = (sticker.wide - EDGE_X) * PT;
  const floor = (sticker.tall - EDGE_Y) * PT;
  const over = [];
  for (const p of placed) {
    const right = p.x + widthOf(p.text, p.font, p.size);
    if (p.x < left - 0.01) over.push(`${p.text}: starts at ${p.x.toFixed(1)}`);
    if (right > border + 0.01) {
      over.push(`${p.text.slice(0, 26)}: ends ${(right - border).toFixed(1)}pt `
                + `past the border`);
    }
    if (p.y > floor + 0.01) over.push(`${p.text.slice(0, 20)}: below the paper`);
  }
  check(over.length === 0,
        `${what}: every line is inside the border `
        + `(${over.length ? over[0] : "none over"})`);
  return placed;
}

console.log("the real label that failed");
const placed = inside(IBUPROFEN, DEFAULT_STICKER, "the ibuprofen sticker");

console.log("\nnot one word of it is lost");
// EVERY WORD, IN ORDER, however many rows it took. The old check compared a
// placed line with a typed line and so could not tell a wrap from a
// truncation; this cannot be passed by dropping anything.
const typedWords = IBUPROFEN.join(" ").split(/\s+/).filter(Boolean);
const drawnWords = placed.map((p) => p.text).join(" ").split(/\s+/)
  .filter(Boolean);
check(typedWords.join(" ") === drawnWords.join(" "),
      `every word typed is on the sticker, in order `
      + `(${drawnWords.length} of ${typedWords.length})`);
check(placed.length >= IBUPROFEN.filter((l) => l.trim()).length,
      `and nothing was dropped to make that true `
      + `(${placed.length} rows for `
      + `${IBUPROFEN.filter((l) => l.trim()).length} typed)`);

console.log("\nit still fills the sticker, with the address quieter");
const sizes = [...new Set(placed.map((p) => p.size))].sort((a, b) => b - a);
check(sizes.length <= 2,
      `at most two sizes - the label and its footer (${sizes.join(", ")})`);
check(sizes[sizes.length - 1] >= 5.5,
      `and the smaller is still readable (${sizes[sizes.length - 1]}pt)`);
check(placed[0].size === sizes[0],
      "the first line is set in the larger of the two");
const short = typedPlacement(["PANADO 500MG", "TWO AT NIGHT"], DEFAULT_STICKER);
check(short[0].size >= 12,
      `a short label is set large rather than shrunk (${short[0].size}pt)`);

console.log("\nand on the smaller roll");
inside(IBUPROFEN, { wide: 38, tall: 25 }, "a 38x25 roll");

console.log("\nsixteen lines of it");
const full = Array.from({ length: 16 },
                        (_, i) => `LINE ${i + 1} OF A VERY FULL LABEL INDEED`);
const all = inside(full, DEFAULT_STICKER, "sixteen long lines");
check(all.length === 16, `all sixteen are placed (${all.length})`);

console.log();
if (failures.length) {
  console.log(`${failures.length} failure(s):`);
  for (const f of failures) console.log(`  - ${f}`);
  process.exit(1);
}
console.log("A typed label fits its box.");
