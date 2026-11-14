/** Every card in the reports chooser is the same size, whatever it says.
 *
 *  THE CHOOSER WAS A SKYLINE. Each card carries the question its report
 *  answers, and across the catalogue those sentences run from 51 characters
 *  to 383. Left to itself a card took whatever height its own sentence needed,
 *  so the grid was ragged by row and by module - and the eye reads a tall card
 *  as a bigger or more important report, which is a claim nothing here makes.
 *  The height was an accident of how talkative one report's author had been.
 *
 *  WHY THIS DOES NOT LOG IN. The existing `report-cards-layout` check drives
 *  the real screen, which needs a dev API, a dev UI, a database and an admin
 *  password, so it only runs when somebody has all four standing up. The rule
 *  being guarded here is a rule about the stylesheet, and the stylesheet is
 *  on disk. So this builds the chooser's own markup against the product's own
 *  `styles.css` and measures it in chromium. It runs from a clean checkout.
 *
 *  The sentences are generated rather than fetched for the same reason: the
 *  property is not "today's catalogue happens to fit", it is "whatever the
 *  sentence length, the card is one size". The lengths swept here go past the
 *  longest purpose in the catalogue in both directions.
 *
 *  Run:    node qa/a-chooser-card-is-one-size.mjs
 *  Plant:  node qa/a-chooser-card-is-one-size.mjs --plant
 */
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core/index.mjs";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const CSS = join(ROOT, "frontend", "src", "styles.css");
const planting = process.argv.includes("--plant");

/** Widths a pharmacy actually opens this on: a laptop, a desk monitor, and
 *  the narrow case where the grid falls to a single column. */
const WIDTHS = [1440, 1100, 560];

/** Sentence lengths to sweep, in characters. The catalogue's own shortest is
 *  51 and its longest 383; both ends here are past that. */
const LENGTHS = [0, 24, 51, 80, 118, 160, 240, 383, 520];

const WORD = "dispensed stock movement against the funder's answer settled ";

function sentence(chars) {
  if (!chars) return "";
  let out = "";
  while (out.length < chars) out += WORD;
  return out.slice(0, chars).trim();
}

/** One-line and two-line titles both appear in the catalogue; a card must not
 *  change height because its own title happened to be short. */
const TITLES = [
  "Dead money",
  "Stock on the road",
  "What the shelves are earning across every branch this period",
];

const css = readFileSync(CSS, "utf8");

function markup() {
  const cards = [];
  let n = 0;
  for (const title of TITLES) {
    for (const chars of LENGTHS) {
      // EVERY THIRD ONE WEARS THE BADGE, as the catalogue does: a report that
      // needs a manager says so on its card. The badge sits inside the title,
      // so without a reserved title box it pushes that card's description a
      // line lower than its neighbours' and the row stops lining up.
      const locked = (n++ % 3 === 0)
        ? `<span class="badge muted rc-lock">Manager</span>` : "";
      cards.push(
        `<button class="rc-item">`
        + `<span class="rc-item-title">${title}${locked}</span>`
        + `<span class="rc-item-purpose">${sentence(chars)}</span>`
        + `</button>`);
    }
  }
  // Two groups, because the fault this guards also showed between modules:
  // a module whose titles were all short drew shorter cards than the one
  // above it, and the two blocks sat on the page together.
  const group = (name, from, to) =>
    `<div class="rc-group"><h4 class="rc-module">${name}</h4>`
    + `<div class="rc-list">${cards.slice(from, to).join("")}</div></div>`;
  const half = Math.ceil(cards.length / 2);
  return `<div class="card">${group("Dispensary", 0, half)}`
       + `${group("Till", half, cards.length)}</div>`;
}

/** The planted fault is the stylesheet as it was before this rule existed:
 *  no levelled rows, no set height, no clamp. Every one of those three is
 *  what makes the cards agree, so removing them is removing the rule rather
 *  than breaking something incidental. */
function planted(source) {
  return source
    .replace("grid-auto-rows: 1fr;", "")
    .replace(".rc-item { min-height: 118px; }", "")
    .replace("-webkit-line-clamp: 2;", "")
    .replace("-webkit-line-clamp: 3;", "")
    // And the reserved title box, which is what holds the descriptions on
    // one line across a row whether or not a card carries a badge.
    .replace("min-height: calc(var(--t-md) * 1.3 * 2);", "");
}

const browser = await chromium.launch({
  executablePath: "C:/Users/PC/AppData/Local/ms-playwright/chromium_headless_shell-1228/"
    + "chrome-headless-shell-win64/chrome-headless-shell.exe",
});
const page = await browser.newPage();

const findings = [];
for (const width of WIDTHS) {
  await page.setViewportSize({ width, height: 1000 });
  await page.setContent(
    `<!doctype html><html><head><meta charset="utf-8"><style>`
    + (planting ? planted(css) : css)
    + `</style><style>body{padding:24px}</style></head><body>`
    + markup() + `</body></html>`,
    { waitUntil: "load" });

  const seen = await page.evaluate(() => {
    const cards = [...document.querySelectorAll(".rc-item")];
    const heights = cards.map((el) =>
      Math.round(el.getBoundingClientRect().height));
    // A card whose own content is taller than the box it is drawn in is text
    // escaping the card, which is the fault the clamp exists to stop and a
    // worse one than a ragged grid.
    const spilling = cards.filter((el) => {
      const box = el.getBoundingClientRect();
      return [...el.children].some(
        (c) => c.getBoundingClientRect().bottom > box.bottom + 1);
    }).length;
    // AND EVERY DESCRIPTION IN A ROW BEGINS ON THE SAME LINE.
    // Cards are laid out in a grid, so "a row" is every card whose own top
    // is the same. Within one, the top of each `.rc-item-purpose` must agree
    // - that is the line a reader's eye runs along when comparing five
    // reports, and a badge on one card must not move it.
    const rows = new Map();
    for (const el of cards) {
      const top = Math.round(el.getBoundingClientRect().top);
      const said = el.querySelector(".rc-item-purpose");
      if (!said) continue;
      const at = Math.round(said.getBoundingClientRect().top);
      if (!rows.has(top)) rows.set(top, []);
      rows.get(top).push(at);
    }
    const ragged = [...rows.values()]
      .map((tops) => Math.max(...tops) - Math.min(...tops))
      .filter((spread) => spread > 1);
    return { heights, spilling, ragged: Math.max(0, ...ragged),
             raggedRows: ragged.length };
  });

  const tallest = Math.max(...seen.heights);
  const shortest = Math.min(...seen.heights);
  // A pixel of slack, for a sub-pixel row height rounding one way at one
  // width and the other way at the next.
  if (tallest - shortest > 1) {
    findings.push(`at ${width}px the cards run from ${shortest}px to `
      + `${tallest}px, a difference of ${tallest - shortest}px`);
  }
  if (seen.raggedRows) {
    findings.push(`at ${width}px, ${seen.raggedRows} row(s) start their `
      + `descriptions on different lines, by as much as ${seen.ragged}px`);
  }
  if (seen.spilling) {
    findings.push(`at ${width}px, ${seen.spilling} card(s) have text below `
      + `their own bottom edge`);
  }
}

await browser.close();

if (planting) {
  console.log(findings.length
    ? `ok  planted fault caught: ${findings[0]}`
    : "FAIL  the stylesheet was stripped of the rule and nothing noticed");
  process.exit(findings.length ? 0 : 1);
}

if (!findings.length) {
  console.log(`ok  ${TITLES.length * LENGTHS.length} chooser cards at `
    + `${WIDTHS.join("px, ")}px: one height at every width, with sentences `
    + `from nothing to ${Math.max(...LENGTHS)} characters, every `
    + `description in a row on one line whether its card wears a badge or `
    + `not, and no card's text below its own edge`);
  process.exit(0);
}

console.log(`\nFAIL  the chooser's cards do not agree on a height\n`);
for (const line of findings) console.log("  " + line);
process.exit(1);
