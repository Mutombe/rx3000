/**
 * A BUTTON KEEPS ALL FOUR OF ITS OWN EDGES.
 *
 * WHY THIS GUARD EXISTS
 *
 * Reported with a screenshot: "there is something that is eating these
 * buttons, I don't know if it's clipping or cutting, but it's happening to a
 * lot of buttons in the app, find them all and fix them."
 *
 * It was not clipping and it was not an overflow boundary - both were
 * measured and both were innocent. A rail paints a divider hairline on every
 * one of its children:
 *
 *     .toolbar > * { border-left: 1px solid var(--line-soft); }
 *
 * and then took it off again for buttons:
 *
 *     .toolbar > .btn { border-left: none; }
 *
 * For a span or a label that is exactly right - they have no border of their
 * own, so the hairline is the only thing being added and removed. For a
 * `.btn` it is not. The removal lands on the BUTTON'S OWN left edge, and the
 * button renders as a three-sided box with its left side missing. On an
 * outline button that reads as a control somebody has sliced the side off,
 * which is precisely what the screenshot showed on /targets for "Work out
 * the split" and "Carry last month forward".
 *
 * The fix is that the hairline is never applied to a button, so nothing has
 * to be un-applied. This guard holds the property rather than the rule: it
 * renders a rail and reads the computed borders back.
 *
 * WHY IT MEASURES RATHER THAN GREPS
 *
 * The first attempt at this fault was diagnosed by reading the stylesheet and
 * got the wrong cause - it blamed `margin-left: auto` flinging the last
 * button to the far edge, which is a real and different bug. Only the
 * computed style says which edges a button actually has.
 *
 *     node qa/a-button-keeps-its-own-edges.mjs [--plant]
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
  // THE PLANT: put back the rule that ate them. One line, and it is the
  // exact line that shipped.
  css += "\n.filter-bar > .btn, .dt-filters > .btn, .toolbar > .btn"
       + "{ border-left: none; }\n";
}

const page = join(ROOT, "qa", ".tmp-button-edges.html");
writeFileSync(page, `<!doctype html><meta charset="utf-8"><style>${css}</style>
<body style="margin:0;background:#fff"><div style="width:1500px">
  <div class="toolbar">
    <span>Turnover (month)</span>
    <input value="40000">
    <button class="btn primary" id="p">Work out the split</button>
    <button class="btn secondary" id="s">Carry last month forward</button>
  </div>
  <div class="toolbar" style="margin-top:20px">
    <span>Short rail</span><button class="btn secondary" id="t">Leave it</button>
  </div>
  <div class="filter-bar" style="margin-top:20px">
    <input type="search" placeholder="Find"><span>Branch</span>
    <button class="btn secondary" id="f">Export</button>
  </div>
</div></body>`);

const script = join(ROOT, "qa", ".tmp-button-edges.mjs");
writeFileSync(script, `export default async function run(page) {
  return await page.evaluate(() => {
    const out = {};
    for (const id of ["p", "s", "t", "f"]) {
      const el = document.getElementById(id);
      if (!el) { out[id] = null; continue; }
      const c = getComputedStyle(el);
      out[id] = {
        name: el.textContent.trim(),
        L: c.borderLeftStyle, R: c.borderRightStyle,
        T: c.borderTopStyle, B: c.borderBottomStyle,
      };
    }
    return out;
  });
}`);

const out = execFileSync("node", [
  join(process.env.USERPROFILE || process.env.HOME, ".claude", "skills",
       "browser-automation", "browser.mjs"),
  "file:///" + page.replace(/\\\\/g, "/"), "--script", script,
], { encoding: "utf8", maxBuffer: 1 << 24 });

const json = out.slice(out.indexOf("script     ") + 11);
const got = JSON.parse(json.slice(0, json.lastIndexOf("}") + 1));

// Tidy up after itself. The first run of this guard left its two scratch
// files in qa/ and they went into a commit - a guard that litters the tree
// it is guarding is a guard somebody turns off.
try { unlinkSync(page); unlinkSync(script); } catch { /* best effort */ }

let passed = 0, failed = 0;
const check = (said, ok, detail) => {
  if (ok) { passed++; console.log(`  ok   ${said}`); }
  else { failed++; console.log(`  X    ${said}`); if (detail) console.log(`       ${detail}`); }
};

check("there are buttons to measure", Object.values(got).every(Boolean),
      JSON.stringify(got));

for (const [id, b] of Object.entries(got)) {
  if (!b) continue;
  const sides = [b.L, b.R, b.T, b.B];
  const some = sides.some((s) => s !== "none");
  const all = sides.every((s) => s !== "none");
  // A button with no border at all is a ghost button and is fine. A button
  // with three sides is the fault.
  check(`"${b.name}" is whole, not three-sided`, !some || all,
        `L=${b.L} R=${b.R} T=${b.T} B=${b.B}`);
}

console.log(`\n  ${passed} passed, ${failed} failed\n`);
if (PLANT) console.log("  (--plant: `.toolbar > .btn { border-left: none }` restored)");
process.exit(failed ? 1 : 0);
