/**
 * Ten trackers, one card shape.
 *
 * WHY THIS EXISTS
 *
 *     "i think in the overal perfomance page, we need the cards to have
 *      equal height, and width"
 *
 * They did not. Measured against the built stylesheet with the real content,
 * the ten cards on /performance stood 210px to 296px, and no row of them
 * lined up: 258 against 296, 258 against 275, 210 against 218. Three
 * separate things each showed as a step in a row -
 *
 *   a description wrapping to a second line on six of the ten (19px),
 *   a live caveat sentence under the figures on two of them (27px),
 *   stat counts running from nought to four.
 *
 * A row of cards that nearly line up reads as a fault in the page rather
 * than as a difference in the data, and there is no difference in the data:
 * they are ten trackers of the same kind.
 *
 * WHAT HOLDS IT NOW, AND WHAT EACH PART IS FOR
 *
 *   the paragraph moved behind an InfoHint, leaving one short line that is
 *     written to fit and clamped to one line if it ever does not;
 *   the card is a three-row grid, so the figures take the slack and a card
 *     with one stat stands as tall as a card with four without being padded
 *     out with an invented number;
 *   `align-items: stretch` levels each row against itself;
 *   `grid-auto-rows: 1fr` levels every row against every other row, which
 *     `stretch` alone does not - that left the page at 277, 299 and 237 down
 *     its four rows.
 *
 * Take any one of those four away and the page goes ragged again, which is
 * what this measures. It is measured in a browser because every part of it is
 * layout: none of it is visible in the text, and the first three were in
 * place while the page was still uneven.
 *
 * Run: node qa/a-card-is-the-same-card-across-a-page.mjs [--plant]
 */
import { writeFileSync, mkdtempSync, readFileSync, existsSync, readdirSync }
  from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { tmpdir } from "node:os";
import { spawnSync } from "node:child_process";

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = join(HERE, "..");
const ASSETS = join(ROOT, "frontend", "dist", "assets");

const PLANT = process.argv.includes("--plant");

/* The built stylesheet, found by name rather than hard-coded: the hash
   changes on every build, and a guard that reads a stale file passes against
   CSS nobody is shipping. */
let sheet;
try {
  const named = readdirSync(ASSETS).filter(
    (f) => f.startsWith("Staff-") && f.endsWith(".css"));
  if (named.length !== 1) {
    console.log(`FAIL  expected one Staff-*.css in frontend/dist/assets, `
              + `found ${named.length}. Run \`npm run build\` in frontend/.`);
    process.exit(1);
  }
  sheet = readFileSync(join(ASSETS, named[0]), "utf8");
} catch {
  console.log("FAIL  frontend/dist/assets is not there. Run "
            + "`npm run build` in frontend/ first.");
  process.exit(1);
}

if (PLANT) {
  /* Put `align-items: start` back on the grid - which is what it was, and
     the single most load-bearing of the four. */
  const broken = sheet.replace(/(\.perf-grid\{[^}]*?)align-items:stretch/,
                               "$1align-items:start");
  if (broken === sheet) {
    console.log("could not plant: .perf-grid does not stretch as expected");
    process.exit(1);
  }
  sheet = broken;
}

/* The ten cards as the page builds them: the real short lines, the real stat
   counts, the live caveat on the two that carry one. */
const CARDS = [
  ["The dispensary, this month", "Taken, dispensed and earned this month", 4],
  ["Scripts by dispenser", "Who dispensed what, and how much", 3],
  ["Every branch, measured", "Each shop's takings, money and drawers", 4],
  ["What each branch is aiming at", "This month's target, shop by shop", 3,
   "Nothing has been set for this month yet, so every shop is being graded "
   + "against the pharmacy's own figure."],
  ["Requests that did not become a supply",
   "What was asked for and never supplied", 4],
  ["How long patients wait", "Asked to answered, and asked to in hand", 3],
  ["Spent, against taken", "Running costs against what came in", 4],
  ["What the drawers are out by", "Every counted drawer, over and short", 4],
  ["Months from the old system",
   "Headline months this software did not see", 0],
  ["Stock movement by branch", "What moved, what earned, what sat still", 1,
   "Chinamano makes the most profit; one shop has not moved a line in nine "
   + "days."],
];

const card = ([title, says, stats, foot], i) => `
<div class="card perf-card" data-card="${i}">
  <div class="perf-card-head">
    <h3>${title}<span class="ih"><button class="ih-btn" aria-label="What this measures"><svg width="15" height="15" viewBox="0 0 256 256"><circle cx="128" cy="128" r="96" fill="none" stroke="currentColor" stroke-width="16"/></svg></button></span></h3>
    <p class="perf-says muted">${says}</p>
  </div>
  <div class="perf-card-body">
    ${stats
      ? `<div class="wc-bands">${Array.from({ length: stats }, (_, n) => `
          <div class="wl-stat"><b>$12,345.67</b><span>A figure ${n + 1}</span></div>`)
          .join("")}</div>`
      : `<p class="perf-nothing muted">${says}</p>`}
    ${foot ? `<p class="perf-foot muted">${foot}</p>` : ""}
  </div>
  <div class="perf-card-foot">
    <span class="perf-grade is-good">8% ahead of target</span>
    <a class="btn secondary small" href="#">Open</a>
    <button class="btn secondary small">Export</button>
  </div>
</div>`;

const dir = mkdtempSync(join(tmpdir(), "perf-card-"));
const file = join(dir, "index.html");
const OUT = join(dir, "result.json");

writeFileSync(file, `<!doctype html><meta charset="utf-8"><title>perf</title>
<style>${sheet}</style>
<body class="staff"><div class="shell"><main>
<div class="perf-grid">${CARDS.map(card).join("")}</div>
</main></div></body>`, "utf8");

writeFileSync(join(dir, "drive.mjs"), `
import { writeFileSync } from "node:fs";
export default async function run(page) {
  const at = async (width) => {
    await page.setViewportSize({ width, height: 1200 });
    await page.evaluate((w) => {
      document.querySelector("main").style.width = (w - 40) + "px";
    }, width);
    return page.evaluate(() => {
      const cards = [...document.querySelectorAll("[data-card]")];
      const rows = cards.map((c) => {
        const b = c.getBoundingClientRect();
        const said = c.querySelector(".perf-says");
        const lh = parseFloat(getComputedStyle(said).lineHeight);
        const foot = c.querySelector(".perf-card-foot").getBoundingClientRect();
        return {
          h: Math.round(b.height), w: Math.round(b.width),
          top: Math.round(b.top),
          saysLines: Math.round(said.getBoundingClientRect().height / lh),
          footFromBottom: Math.round(b.bottom - foot.bottom),
        };
      });
      const hs = rows.map((r) => r.h), ws = rows.map((r) => r.w);
      return {
        heights: [Math.min(...hs), Math.max(...hs)],
        widths: [Math.min(...ws), Math.max(...ws)],
        saysLines: Math.max(...rows.map((r) => r.saysLines)),
        footSpread: Math.max(...rows.map((r) => r.footFromBottom))
                  - Math.min(...rows.map((r) => r.footFromBottom)),
        columns: new Set(rows.map((r) => r.top)).size,
      };
    });
  };
  const got = { wide: await at(1920), laptop: await at(1366) };
  writeFileSync(${JSON.stringify(OUT)}, JSON.stringify(got, null, 1));
  return got;
}
`, "utf8");

const done = spawnSync(process.execPath,
  [join(process.env.USERPROFILE || process.env.HOME || "", ".claude",
        "skills", "browser-automation", "browser.mjs"),
   pathToFileURL(file).href, "--script", join(dir, "drive.mjs")],
  { encoding: "utf8" });

if (!existsSync(OUT)) {
  console.log(done.stdout + done.stderr);
  console.log("\nFAIL  the harness did not run");
  process.exit(1);
}
const got = JSON.parse(readFileSync(OUT, "utf8"));

const bad = [];
for (const [where, m] of Object.entries(got)) {
  const [lo, hi] = m.heights;
  const [wlo, whi] = m.widths;
  const say = (ok, words) => {
    console.log((ok ? "  ok   " : "  FAIL ") + `${where}: ${words}`);
    if (!ok) bad.push(where + " " + words);
  };
  say(lo === hi, `every card one height (${lo}-${hi}px)`);
  say(wlo === whi, `every card one width (${wlo}-${whi}px)`);
  say(m.saysLines === 1, `the line on the card stays one line `
                       + `(longest is ${m.saysLines})`);
  say(m.footSpread === 0, `Open and Export sit on one line across the page `
                        + `(${m.footSpread}px of drift)`);
  // Sanity: the harness must actually be laying the cards out in a grid, or
  // "all one height" is true of a single column and proves nothing.
  say(m.columns < CARDS.length, `the cards are in a grid, not a stack `
                              + `(${m.columns} rows for ${CARDS.length})`);
}

if (PLANT) {
  if (bad.length) {
    console.log("\nPLANT CAUGHT - `align-items: start` lets every card take "
              + "its own height and the rows go ragged again");
    process.exit(0);
  }
  console.log("\nPLANT MISSED - the cards stayed level without the grid "
            + "being told to stretch them");
  process.exit(1);
}

if (bad.length) {
  console.log(`\nFAIL  ${bad.length} measurement(s)`);
  process.exit(1);
}
console.log("\nTen trackers, one card shape, at both widths.");
