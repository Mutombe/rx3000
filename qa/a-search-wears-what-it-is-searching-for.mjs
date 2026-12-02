/**
 * THE THREE SEARCHES ON THE DISPENSARY CONSOLE WEAR THEIR SUBJECT.
 *
 * WHY THIS GUARD EXISTS
 *
 * "When typing the patient name in the dispensary console, it should be in
 * the patient colour and the results should have the patient colour code too
 * - the same when we search the prescriber, and the same for the medicine."
 *
 * THE CONSOLE'S THREE LANES ARE THREE IDENTICAL BOXES, STACKED. Patient,
 * prescriber, medicine: same width, same height, same border, one above the
 * next, each with a 15px glyph at the far right. The glyph already carried
 * the family colour and so did the border and ring under the cursor - but
 * what a dispenser is actually LOOKING AT, the twenty characters they have
 * just typed and the list of names underneath, was plain ink in all three.
 * So the one colour-coded thing in the lane was at the end of it, away from
 * the eye-line, and the middle said nothing about which of the three stacked
 * boxes the hand had landed in.
 *
 * That is the lane where dispensing the wrong strength starts.
 *
 * WHAT IT HOLDS, AND WHAT IT DELIBERATELY DOES NOT
 *
 * The field's text and the matched NAME, in the colour that record wears
 * everywhere else in the product. Not the row's muted details - the ID
 * number, the practice number, the price - which are facts about the thing
 * rather than the thing. Not the placeholder: an empty field stays quiet,
 * which is why `.lane-field > input::placeholder` sets its own colour. And
 * not a highlighted row, where the row's own ink wins, because a coloured
 * name on an inverted background is two colours fighting.
 *
 * It asserts the field and the list are THE SAME colour rather than that
 * each is some particular hex. The point is the association: a value that
 * drifts between the box and the list below it is worse than no colour at
 * all, because the eye is being told the two are different things.
 *
 *     node qa/a-search-wears-what-it-is-searching-for.mjs [--plant]
 */
import { readdirSync, writeFileSync, readFileSync, unlinkSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { execFileSync } from "node:child_process";

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = join(HERE, "..");
const PLANT = process.argv.includes("--plant");

const assets = join(ROOT, "frontend", "dist", "assets");
let css;
try {
  const name = readdirSync(assets).find((f) => /^Staff-.*\.css$/.test(f));
  if (!name) throw new Error("no Staff-*.css");
  css = readFileSync(join(assets, name), "utf8");
} catch (e) {
  console.log("  X    the built stylesheet is there to read");
  console.log(`       ${e.message} - run \`npm run build\` in frontend/ first`);
  process.exit(1);
}

if (PLANT) {
  // THE PLANT IS THE HALF-FIX, which is the version somebody would actually
  // ship: colour the field, leave the list. It looks right while typing and
  // says nothing at the moment a row is chosen - which is the moment that
  // decides what gets dispensed.
  css += "\n.pick-person > span > b, .pick-prescriber > span > b,"
       + " .pick-medicine > span > b { color: var(--ink); }\n";
}

const page = join(ROOT, "qa", ".tmp-lane-colour.html");
writeFileSync(page, `<!doctype html><meta charset="utf-8"><style>${css}</style>
<body class="disp-dense" style="margin:0;background:#fff">
<div class="lane-field"><input id="disp-patient" value="Mukapa">
  <span class="lane-icon tone-person"></span></div>
<div class="product-pick pick-person"><span><b>MUKAPA, Kenneth</b
  ><span class="muted"> 63-123456</span></span><span class="muted">CIMAS</span></div>
<div class="product-pick pick-person is-on"><span><b>MUKAPA, Grace</b
  ></span><span class="muted">Private</span></div>

<div class="lane-field"><input id="disp-doctor" value="Chimhina">
  <span class="lane-icon tone-prescriber"></span></div>
<div class="product-pick doc-pick pick-prescriber"><span><b>Dr T Chimhina</b
  ></span><span class="doc-nums"></span></div>

<div class="lane-field"><input id="disp-product" value="Celecoxib">
  <span class="lane-icon tone-medicine"></span></div>
<div class="product-pick pick-medicine"><span><b>CELECOXIB</b> 200MG
  <span class="muted">Capsule</span></span><span class="muted">4.10</span></div>
</body>`);

const script = join(ROOT, "qa", ".tmp-lane-colour.mjs");
writeFileSync(script, `export default async function run(page) {
  return await page.evaluate(() => {
    const col = (s) => { const e = document.querySelector(s);
      return e ? getComputedStyle(e).color : "MISSING"; };
    return {
      person:     { field: col("#disp-patient"), row: col(".pick-person > span > b") },
      prescriber: { field: col("#disp-doctor"),  row: col(".pick-prescriber > span > b") },
      medicine:   { field: col("#disp-product"), row: col(".pick-medicine > span > b") },
      ink: getComputedStyle(document.body).color,
      // The details beside the name must NOT have taken the colour with it.
      aside: col(".pick-person .muted"),
      highlighted: col(".pick-person.is-on > span > b"),
    };
  });
}`);

const out = execFileSync("node", [
  join(process.env.USERPROFILE || process.env.HOME, ".claude", "skills",
       "browser-automation", "browser.mjs"),
  "file:///" + page.replace(/\\/g, "/"), "--script", script,
], { encoding: "utf8", maxBuffer: 1 << 24 });

const cut = out.slice(out.indexOf("script     ") + 11);
const got = JSON.parse(cut.slice(0, cut.indexOf("\n\n")));

try { unlinkSync(page); unlinkSync(script); } catch { /* best effort */ }

let passed = 0, failed = 0;
const check = (said, ok, detail) => {
  if (ok) { passed++; console.log(`  ok   ${said}`); }
  else { failed++; console.log(`  X    ${said}`); if (detail) console.log(`       ${detail}`); }
};

const families = ["person", "prescriber", "medicine"];
for (const f of families) {
  const { field, row } = got[f];
  check(`the ${f} search is not plain ink`,
        field !== got.ink && field !== "MISSING", `field is ${field}`);
  check(`the ${f} results match the ${f} field`, field === row,
        `field ${field}, row ${row}`);
}

// Three families, three DIFFERENT colours - or the colour says nothing.
const hues = new Set(families.map((f) => got[f].field));
check("the three lanes are three different colours", hues.size === 3,
      [...hues].join("  "));

check("the details beside the name stay muted",
      got.aside !== got.person.row, `aside ${got.aside}`);
check("a highlighted row keeps the row's own ink",
      got.highlighted === got.ink, `highlighted ${got.highlighted}`);

console.log(`\n  ${passed} passed, ${failed} failed\n`);
if (PLANT) console.log("  (--plant: the field coloured, the results left plain)");
process.exit(failed ? 1 : 0);
