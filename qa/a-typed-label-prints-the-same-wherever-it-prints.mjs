/** A typed label is ONE drawing, whichever printer it reaches.
 *
 * WHAT WAS WRONG
 *
 * `labelPdf.ts` says it in its own header: a label is one layout feeding
 * several renderers, "there must not be three layouts". The typed label had
 * four.
 *
 * Three of them were the real ones and all came off `typedPlacement`: the
 * ZPL a Zebra gets, the raster a driver gets, and the PDF. On 24 December
 * that layout was rewritten so a short label fills its sticker instead of
 * sitting in the corner - it wraps each line to the paper, sets the medicine
 * large and the pharmacy small, rules where a blank line was typed, and
 * spreads the block down the sticker.
 *
 * The fourth was `print.ts`, and it did not change, because nothing tied it
 * to the others. It was a flex column of `font-size: 9pt` lines pinned to
 * `flex-start`: no wrap, no second size, no rule, no spread. That is the
 * path taken whenever the label route is not ready, and the ONLY path for a
 * pharmacy with no label printer - and it is also the preview beside the
 * typing, so the screen agreed with the wrong sticker.
 *
 * Photographed at Kwekwe at 15:08 on 24 December, after the fix shipped in
 * 1.8.242: eight lines of small type in the top eighth of the paper and five
 * sixths of it blank. The tell that it was this path and not the roll is one
 * line - the roll layout BREAKS "9281 Metro Hypermarket, Kwekwe Township,
 * Kwekwe." over two rows, and on the photograph it ran across the box whole.
 *
 * WHAT THIS GUARDS
 *
 *   every word is drawn      each string `typedPlacement` placed appears in
 *                            the markup, once
 *   at the place it was put  with that line's own x, y and size - so the
 *                            markup cannot quietly re-position or re-size it
 *   the box comes too        a rect for every piece of furniture, border and
 *                            section rules alike
 *   nothing is invented      the markup declares no size the layout did not,
 *                            which is what a hard-coded 9pt is
 *   the preview is the print both documents carry the same drawing
 *
 * WHY IT CHECKS THE MARKUP AND NOT A PICTURE
 *
 * A screenshot comparison would need a browser and would pass a drawing that
 * is right by accident. These are the layout's own numbers: if the markup
 * carries them, the browser cannot put the words anywhere else.
 *
 *   node qa/a-typed-label-prints-the-same-wherever-it-prints.mjs
 *   node qa/a-typed-label-prints-the-same-wherever-it-prints.mjs --plant
 */
import { build } from "esbuild";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import path from "node:path";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const SRC = path.join(HERE, "..", "frontend", "src", "print.ts");
const LAYOUT = path.join(HERE, "..", "frontend", "src", "labelPdf.ts");
const PLANT = process.argv.includes("--plant");

//: THE FAULT, PUT BACK: the flat 9pt flex column this replaced, spelled out
//: as it stood, so the guard runs against the real thing rather than a
//: paraphrase of it.
const PLANTED_FROM = `function typedLabelHtml(lines: string[],
                        mm = sticker()): string {`;
const PLANTED_TO = `function typedLabelHtml(lines: string[],
                        mm = sticker()): string {
  return \`<div class="label tl" style="width:\${mm.wide}mm;height:\${mm.tall}mm">\`
    + lines.map((line) => (line.trim()
      ? \`<div class="tl-line" style="font-size:9pt">\${esc(line)}</div>\`
      : \`<div class="tl-line tl-gap">&nbsp;</div>\`)).join("")
    + \`</div>\`;
}
function unreachableTypedLabelHtml(lines: string[],
                        mm = sticker()): string {`;

const failures = [];
function check(ok, message) {
  console.log(`  ${ok ? "ok  " : "FAIL"} ${message}`);
  if (!ok) failures.push(message);
}

/** The real modules, optionally with the fault planted in the text of one. */
async function load(entry, plantIn) {
  const out = await build({
    entryPoints: [entry], bundle: true, format: "esm", platform: "browser",
    write: false, logLevel: "silent",
    // Reaches modules written for Vite, which read `import.meta.env`. Node
    // has no such thing, so the production values are supplied - that is
    // what the till runs.
    define: {
      "import.meta.env": JSON.stringify(
        { DEV: false, PROD: true, MODE: "production" }),
    },
    plugins: plantIn ? [{
      name: "plant",
      setup(b) {
        b.onLoad({ filter: /print\.ts$/ }, (args) => {
          // NORMALISED FIRST. The working copy is CRLF - this repo is
          // checked out that way - and a multi-line plant written with LF
          // matches nothing, which reads as "the code moved" rather than
          // "the newlines differ".
          const text = readFileSync(args.path, "utf8").replace(/\r\n/g, "\n");
          if (!text.includes(PLANTED_FROM)) {
            throw new Error("nothing to plant: typedLabelHtml has moved");
          }
          return {
            contents: text.split(PLANTED_FROM).join(PLANTED_TO),
            loader: "ts",
          };
        });
      },
    }] : [],
  });
  return import("data:text/javascript;base64,"
                + Buffer.from(out.outputFiles[0].text).toString("base64"));
}

const print = await load(SRC, PLANT);
const layout = await load(LAYOUT, false);

/** The sticker off the counter at Kwekwe, and a short one. A short label is
 *  the case the rewrite was for, and a long one is the case that wraps. */
const CASES = [
  ["the Kwekwe ibuprofen sticker", [
    "IBUPROFEN 400MG TABLETS",
    "TAKE 1 TABLET THREE TIMES A DAY",
    "WHEN NECESSARY",
    "FOR PAIN AND INFLAMMATION",
    "",
    "Care Xpress Pharmacies",
    "9281 Metro Hypermarket, Kwekwe Township, Kwekwe.",
    "TEL. +263 790 793 593",
  ]],
  ["three words on a big sticker", ["KEEP REFRIGERATED"]],
  ["a medicine and a shop", [
    "AMOXYCILLIN 500MG CAPSULES", "", "Care Xpress Pharmacies",
  ]],
];

const PAPERS = [{ wide: 58, tall: 42 }, { wide: 56, tall: 49 }];

for (const [what, lines] of CASES) {
  for (const paper of PAPERS) {
    console.log(`\n${what}, on ${paper.wide}x${paper.tall}`);
    const placed = layout.typedPlacement(lines, paper);
    const furniture = layout.typedFurniture(paper, lines);
    const doc = print.typedLabelPreviewDoc(
      lines, { w: paper.wide, h: paper.tall });

    check(placed.length > 0, "the layout placed something to check against");

    let drawnRight = 0;
    const missing = [];
    for (const t of placed) {
      const at = (n) => String(Math.round(n * 100) / 100);
      const esc = t.text.replace(/&/g, "&amp;")
        .replace(/</g, "&lt;").replace(/>/g, "&gt;");
      // The whole element for this line: its own x, its own y, its own size
      // and its own words, in one piece.
      const want = new RegExp(
        `<text x="${at(t.x).replace(/\./g, "\\.")}"`
        + ` y="${at(t.y).replace(/\./g, "\\.")}"`
        + ` font-size="${at(t.size).replace(/\./g, "\\.")}"`
        + `[^>]*>${esc.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}</text>`);
      if (want.test(doc)) drawnRight += 1; else missing.push(t.text);
    }
    check(drawnRight === placed.length,
      `all ${placed.length} placed lines drawn where the layout put them`
      + (missing.length ? ` — missing ${JSON.stringify(missing.slice(0, 2))}` : ""));

    const rects = (doc.match(/<rect /g) || []).length;
    check(rects === furniture.length,
      `the box and its rules: ${furniture.length} bars drawn (found ${rects})`);

    // A SIZE THE LAYOUT NEVER CHOSE is a layout of its own. The old markup's
    // signature was a literal 9pt; any hard-coded point size is the fault.
    check(!/font-size:\s*\d/.test(doc) && !/\d+pt/.test(doc.replace(/\d+mm/g, "")),
      "no point size is written into the markup by hand");

    // Bold belongs to the first line and to nothing else here.
    const bolds = (doc.match(/font-weight="bold"/g) || []).length;
    const wantBold = placed.filter((t) => t.font === "bold").length;
    check(bolds === wantBold,
      `${wantBold} line(s) set bold, as the layout asked`);
  }
}

// THE PREVIEW IS THE PRINT. Both documents are built by the same function,
// so the drawing inside them must be identical character for character.
{
  console.log("\nthe preview beside the typing and the sheet sent to print");
  const lines = CASES[0][1];
  const paper = { wide: 58, tall: 42 };
  const preview = print.typedLabelPreviewDoc(
    lines, { w: paper.wide, h: paper.tall });
  const svg = preview.slice(preview.indexOf("<svg"), preview.indexOf("</svg>"));
  const placed = layout.typedPlacement(lines, paper);
  check(svg.length > 0, "the preview carries a drawing at all");
  check(placed.every((t) => svg.includes(`>${t.text.replace(/&/g, "&amp;")}</text>`)),
    "every placed line is in the previewed drawing");
}

console.log("");
if (PLANT) {
  if (failures.length) {
    console.log(`The plant was caught: ${failures.length} check(s) failed.`);
    process.exit(0);
  }
  console.log("THE PLANT WAS NOT CAUGHT. These checks prove nothing.");
  process.exit(1);
}
if (failures.length) {
  console.log(`${failures.length} check(s) failed.`);
  console.log("A typed label must be the drawing `typedPlacement` worked out,");
  console.log("whether it goes to a Zebra, to a driver or through the browser.");
  process.exit(1);
}
console.log("A typed label is one drawing, wherever it prints.");
