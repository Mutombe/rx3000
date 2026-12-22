/**
 * A DELIVERY LABEL IS ONE STICKER, AND NOTHING ESSENTIAL IS EVER DROPPED.
 *
 * WHAT CAME OFF A LIVE ROLL, and the reason this exists. A delivery label
 * was photographed on the counter in two pieces: the script number, the
 * time, the item count and the dispenser on one sticker, and DELIVERY, the
 * patient, their address and their telephone number on the next. A driver
 * sticks ONE of those on a bag.
 *
 * Nothing was broken. The builder wrote seventeen rows, the roll that
 * pharmacy runs holds nine, and `rasteriseLines` split them across as many
 * stickers as it took - correctly, quietly, and uselessly. Neither side was
 * wrong on its own; there was simply no number passed between them.
 *
 * So the builder is given the budget and trims to it, and this guard is the
 * thing that says it still does. It builds the label at the geometry FIVE
 * real rolls produce and checks, for each:
 *
 *   one sticker            the rows used never exceed what the roll holds.
 *   the four that matter   who it is for, where it goes, their number, and
 *                          which bag. A label that fits by dropping the
 *                          address has not been fixed.
 *   nothing clipped        no row is longer than the columns it was built
 *                          for. The margin that stops the first character
 *                          being eaten is in `linesRaster`, and a row that
 *                          overruns the column count defeats it.
 *   no punctuation noise   `16113 MBIZO KWEKWE, , , , 0000` is what a live
 *                          address looks like before `tidyAddress`, and
 *                          17,660 of that pharmacy's patients carry the
 *                          shape. Four commas and a placebo postal code on
 *                          a label read at a gate in bad light.
 *
 *   node qa/a-delivery-label-is-one-sticker.mjs
 *   node qa/a-delivery-label-is-one-sticker.mjs --plant
 */
import { execFileSync } from "node:child_process";
import { mkdtempSync, writeFileSync, rmSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const PLANT = process.argv.includes("--plant");
const work = mkdtempSync(join(tmpdir(), "rx-label-"));

/* THE PLANTS PUT THE BUG BACK, each one a thing that was actually true of
   this code before today. A guard that greps for the fix passes on a fix
   that is present and broken; these take it away and measure the label. */
const PLANTS = [
  ["the builder ignores the sticker and writes what it likes",
   "src/deviceAgent.ts",
   "const budget = rows > 0 ? rows : Number.MAX_SAFE_INTEGER;",
   "const budget = Number.MAX_SAFE_INTEGER;"],
  ["the address goes on the label exactly as the database holds it",
   "src/deviceAgent.ts",
   "const clean = tidyAddress(o.address || \"\");",
   "const clean = (o.address || \"\");"],
  ["the telephone number is dropped to make room",
   "src/deviceAgent.ts",
   "const must: Line[] = [...head, ...name, ...where, ...tel];",
   "const must: Line[] = [...head, ...name, ...where];"],
  ["a long name takes two double-height rows again",
   "src/deviceAgent.ts",
   "const name: Line[] = big.length <= 1",
   "const name: Line[] = big.length <= 9"],
];

/* ONE AT A TIME, NOT ALL FOUR AT ONCE.
   Planted together they mask each other: the first plant alone makes every
   label overflow, so the other three would be reported caught whether this
   guard noticed them or not. Each goes in, is measured, and comes out. */
const touched = new Map();
function plant(which) {
  const [, file, from, to] = which;
  const p = join(ROOT, "frontend", file);
  if (!touched.has(p)) touched.set(p, readFileSync(p, "utf8"));
  const s = readFileSync(p, "utf8");
  for (const nl of ["\n", "\r\n"]) {
    const f = from.split("\n").join(nl);
    if (s.split(f).length - 1 === 1) {
      writeFileSync(p, s.split(f).join(to.split("\n").join(nl)));
      return true;
    }
  }
  return false;
}
function restore() {
  for (const [p, s] of touched) writeFileSync(p, s);
  touched.clear();
}

/* BUILT FROM SOURCE EVERY RUN, because a plant that rewrites a module this
   process has already imported tests nothing - the old one is cached. */
const entry = join(work, "entry.ts");
writeFileSync(entry, `
import { deliveryLabelLines, tidyAddress } from ${JSON.stringify(
  join(ROOT, "frontend/src/deviceAgent").split("\\").join("/"))};
import { layoutOn } from ${JSON.stringify(
  join(ROOT, "frontend/src/linesRaster").split("\\").join("/"))};
const FACTS = {
  patient_name: "Ethel Bare",
  address: "16113 MBIZO KWEKWE, , , , 0000",
  phone: "781607321", rx_number: "RX261200723", items: 1,
  dispensed_by: "Ethel Bare", when: "22/12/2026, 14:28:28",
  pharmacy_name: "Care Xpress Kwekwe",
  pharmacy_address: "16113 Mbizo, Kwekwe", pharmacy_phone: "0242 700 123",
};
const LONG = { ...FACTS, patient_name: "Nyaradzo Chikwanha-Moyo",
  address: "35 Litchfeild Lane, Borrowdale, , , 0000", items: 3 };
const out = [];
for (const [who, f] of [["ordinary", FACTS], ["long name", LONG]])
for (const [roll, w, h, cols, dpi] of [
  ["58x42 @203", 58, 42, 28, 203], ["58x42 @300", 58, 42, 34, 300],
  ["50x30 @203", 50, 30, 28, 203], ["38x25 @203", 38, 25, 24, 203],
  ["80x50 @203", 80, 50, 48, 203],
] as any) {
  const lay = layoutOn({ wide: w, tall: h }, cols, dpi);
  const lines = deliveryLabelLines(f, cols, lay.rows);
  out.push({ who, roll, cols, budget: lay.rows,
    used: lines.reduce((n, l) =>
      n + (l.double || l.tall ? 2 : 1) + (l.feed ?? 0), 0),
    text: lines.map((l) => l.text),
    widest: Math.max(...lines.map((l) =>
      (l.text || "").length * (l.double ? 2 : 1))) });
}
console.log(JSON.stringify({ out, tidy: tidyAddress(FACTS.address) }));
`);

function measure() {
  const bundle = join(work, `b${Math.random().toString(36).slice(2)}.cjs`);
  execFileSync("npx", ["esbuild", entry, "--bundle", "--platform=node",
                       "--format=cjs", "--outfile=" + bundle,
                       "--log-level=error"],
               { cwd: join(ROOT, "frontend"), shell: true });
  return JSON.parse(execFileSync("node", [bundle], { encoding: "utf8" }));
}

function faultsIn({ out, tidy }) {
  const faults = [];
  for (const r of out) {
  const all = r.text.join("\n");
  if (!PLANT) {
    console.log(`  ${r.who.padEnd(9)} ${r.roll}  ${r.cols} cols  `
                + `${r.used}/${r.budget} rows`);
  }
  if (r.used > r.budget) {
    faults.push(`${r.who} on ${r.roll}: ${r.used} rows into a ${r.budget}-row `
                + `sticker, so the label comes out in pieces`);
  }
  if (r.widest > r.cols) {
    faults.push(`${r.who} on ${r.roll}: a row is ${r.widest} characters wide `
                + `on ${r.cols} columns, so it runs off the sticker`);
  }
  // THE FOUR THAT ARE NEVER DROPPED.
  if (!/ETHEL BARE|NYARADZO/.test(all)) {
    faults.push(`${r.who} on ${r.roll}: the patient's name is not on it`);
  }
  if (!/MBIZO|LITCHFEILD|Litchfeild|NO ADDRESS/i.test(all)) {
    faults.push(`${r.who} on ${r.roll}: no address and no word saying so`);
  }
  if (!/781607321/.test(all)) {
    faults.push(`${r.who} on ${r.roll}: the patient's telephone number is gone`);
  }
  if (!/RX261200723/.test(all)) {
    faults.push(`${r.who} on ${r.roll}: nothing says which bag this is`);
  }
  // AND NO PUNCTUATION STANDING IN FOR INFORMATION.
  if (/,\s*,/.test(all)) {
    faults.push(`${r.who} on ${r.roll}: empty address fields printed as commas`);
  }
  if (/(^|\s)0{4,}(\s|$)/m.test(all)) {
    faults.push(`${r.who} on ${r.roll}: a placeholder postal code is printed`);
  }
}

  if (tidy !== "16113 MBIZO KWEKWE") {
    faults.push(`tidyAddress left ${JSON.stringify(tidy)}`);
  }
  return faults;
}

if (PLANT) {
  let seen = 0;
  try {
    for (const which of PLANTS) {
      if (!plant(which)) {
        console.log(`  NOT PLANTED  ${which[0]} - the line it edits is gone`);
        restore();
        continue;
      }
      const faults = faultsIn(measure());
      restore();
      if (faults.length) {
        seen += 1;
        console.log(`  CAUGHT  ${which[0]}`);
        console.log(`            ${faults[0]}`);
      } else {
        console.log(`  MISSED  ${which[0]}`);
      }
    }
  } finally {
    restore();
    rmSync(work, { recursive: true, force: true });
  }
  console.log(`\n  ${seen}/${PLANTS.length} plants seen.`);
  process.exit(seen === PLANTS.length ? 0 : 1);
}

let faults;
try {
  faults = faultsIn(measure());
} finally {
  rmSync(work, { recursive: true, force: true });
}
if (faults.length) {
  console.log(`\n  ${faults.length} fault(s):`);
  for (const f of faults) console.log("    -", f);
  process.exit(1);
}
console.log("\n  ok: one sticker on every roll, nothing essential dropped, "
            + "nothing wider than the paper.");
