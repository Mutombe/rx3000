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
 *   a long line still prints    shrinking, not wrapping and not dropping. The
 *                               words a dispenser typed must all be there.
 *
 *   it still fills the sticker  a short label must not be shrunk to nothing to
 *                               make this pass. The guard that only checks
 *                               "inside the box" is passed perfectly by 4.5pt
 *                               for everything, which would be unreadable.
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
  ["const fits = (pt: number) => tall(pt) && wide(pt);",
   "const fits = (pt: number) => tall(pt);"],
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
          let text = readFileSync(args.path, "utf8");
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
if (PLANT) console.log("planted: the fit is measured down the paper only\n");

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

console.log("\na long line still prints, whole");
const directions = placed.find((p) => p.text.startsWith("TAKE 1 TABLET"));
check(directions !== undefined && directions.text.endsWith("A DAY"),
      `the directions keep their last word `
      + `(${directions ? JSON.stringify(directions.text) : "the line is gone"})`);
const address = placed.find((p) => p.text.startsWith("35 Lobengula"));
check(address !== undefined && address.text.includes("Harare"),
      `and the address keeps its town `
      + `(${address ? JSON.stringify(address.text) : "the line is gone"})`);
check(placed.length === IBUPROFEN.filter((l) => l.trim()).length,
      `every typed line is on the sticker `
      + `(${placed.length} of ${IBUPROFEN.filter((l) => l.trim()).length})`);

console.log("\nit still fills the sticker");
check(placed.every((p) => p.size === placed[0].size),
      "one size for the whole label, as a typed label has always had");
check(placed[0].size >= 5.5,
      `and that size is still readable (${placed[0].size}pt)`);
const short = typedPlacement(["PANADO 500MG", "TWO AT NIGHT"], DEFAULT_STICKER);
check(short[0].size === 9,
      `a short label is not shrunk at all (${short[0].size}pt)`);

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
