/**
 * Every word on a page begins on the same vertical line.
 *
 * WHAT WENT WRONG
 *
 * A page is a stack of bare furniture - a head, a tab bar, a filter row - and
 * cards. The bare furniture was placed at the container's own edge. A card is
 * also placed at the container's edge, but a card has a 1px border and 16px
 * of padding, so the first letter inside it begins 17px further in.
 *
 * So every screen in this product had two left edges seventeen pixels apart:
 * one for the words in the head, one for the words in every card below it.
 * The complaint came with a red line drawn down a screenshot through the card
 * contents, showing the title and the breadcrumb sitting to the left of it.
 *
 * Seventeen pixels is too small to name and far too big to miss. It is the
 * single most repeated measurement on the screen - it happens on every page,
 * at the top, where the eye lands first - which is exactly why the product
 * read as assembled rather than designed.
 *
 * THE RULE
 *
 * Two rails, each used consistently:
 *
 *   THE BOX RAIL   the container's edge. Card edges, and the rule under the
 *                  page head, which is the same kind of line.
 *   THE WORD RAIL  the box rail plus `--rail` (17px). Every word, whether it
 *                  is in a card or not.
 *
 * WHAT THIS MEASURES
 *
 * It builds a page out of the product's own stylesheet and the markup its own
 * components emit, renders it, and reads back the left edge of every word and
 * every box. A word off the word rail fails. A box off the box rail fails.
 *
 * Run:   node qa/one-rail-down-the-page.mjs [--plant]
 */
import { readFileSync, writeFileSync, mkdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = join(HERE, "..");
const PLANT = process.argv.includes("--plant");

const { chromium } = await import(
  "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core/index.mjs");
const EXE = "C:/Users/PC/AppData/Local/ms-playwright/chromium_headless_shell-1228/"
  + "chrome-headless-shell-win64/chrome-headless-shell.exe";

let css = readFileSync(join(ROOT, "frontend/src/styles.css"), "utf8");
if (PLANT) {
  // The fault as it shipped: the head's words at the container's edge, 17px
  // to the left of every word in every card under it.
  css = css.replace(".page-head-said { min-width: 0; padding-left: var(--word-rail); }",
                    ".page-head-said { min-width: 0; }")
    // And the table's pull-out, which is what puts a card's first column
    // under the heading that introduces it. One line, because this file is
    // CRLF on disk and a multi-line match would silently never fire - which
    // is exactly what the previous anchor here did after the rule it named
    // was rewritten.
    .replace("  margin-left: calc(var(--s3) * -1);", "");
}

// The markup below is copied from what the components emit: PageHead's
// header/page-head-said/h1, PageTabs' bar, and a `.card` with a heading in it.
// It is deliberately not imported - this measures the stylesheet, and a page
// that cannot be built from the stylesheet alone is not a stylesheet fault.
const PAGE = `<!doctype html><html><head><meta charset="utf-8">
<style>${css}</style></head><body><div class="shell"><div class="content">
<main class="main">
  <header class="page-head tone-person">
    <div class="page-head-said">
      <div class="page-eyebrow" data-word>MESSAGE</div>
      <h1><span data-word>Repeat due</span></h1>
      <div class="sub" data-word>What was sent, and when.</div>
    </div>
    <div class="page-actions"><button class="btn" data-rightword>Reminders</button></div>
  </header>
  <div class="card" data-box>
    <h3 data-word>What was sent</h3>
    <p data-word>Good day Patricia. Your repeat is due on 31 Dec.</p>
  </div>
  <div class="card" data-box>
    <h3 data-word>Everything else sent to this patient</h3>
    <!-- A table in a card is the rail one level down: its first column is
         written to the same line as the heading above it, and its last
         column ends where the heading's line ends. -->
    <table class="dt">
      <thead><tr>
        <th><span class="th-said" data-word>Medicine</span></th>
        <th class="num"><span class="th-said" data-rightword>Due</span></th>
      </tr></thead>
      <tbody><tr>
        <td><span data-word>Prednisolone 5mg</span></td>
        <td class="num"><span data-rightword>$3.00</span></td>
      </tr></tbody>
    </table>
  </div>
</main></div></div></body></html>`;

const out = join(HERE, ".rail");
mkdirSync(out, { recursive: true });
const file = join(out, "page.html");
writeFileSync(file, PAGE);

const browser = await chromium.launch({ executablePath: EXE });
const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
await page.goto(pathToFileURL(file).href);

const measured = await page.evaluate(() => {
  const read = (sel) => [...document.querySelectorAll(sel)].map((n) => ({
    text: (n.textContent || "").trim().slice(0, 38),
    left: Math.round(n.getBoundingClientRect().left * 100) / 100,
    right: Math.round(n.getBoundingClientRect().right * 100) / 100,
  }));
  // CALIBRATED OFF A REAL CARD, NOT OFF THE TOKEN.
  // A card is the thing the rails are defined by: its edge IS the box rail
  // and the first letter inside it IS the word rail. Reading the token
  // instead would let a stylesheet agree with itself while disagreeing with
  // what it draws, which is the whole fault this guard exists to catch.
  const card = document.querySelector("[data-box]");
  const edge = card.getBoundingClientRect();
  const style = getComputedStyle(card);
  const inset = parseFloat(style.paddingLeft)
    + parseFloat(style.borderLeftWidth);
  const box = Math.round(edge.left * 100) / 100;
  return {
    boxRail: box,
    rail: inset,
    boxRight: Math.round(edge.right * 100) / 100,
    words: read("[data-word]"),
    boxes: read("[data-box]"),
    rightWords: read("[data-rightword]"),
    // THE OUTER CELLS KEEP THE PADDING THAT HOLDS THEIR CONTENTS OFF AN EDGE.
    //
    // The first way this alignment was done took that padding away, which put
    // the words on the rail and put a right-aligned TOTAL column hard against
    // the card's border - the column name cut through its last letter on the
    // till register, and every figure in it touching the line. Alignment and
    // breathing room are two requirements and the fix has to meet both, so
    // both are measured.
    cells: (() => {
      const row = document.querySelector("tbody tr");
      const kids = row ? [...row.children] : [];
      const first = kids[0];
      const last = kids[kids.length - 1];
      if (!first || !last) return null;
      return {
        padLeft: parseFloat(getComputedStyle(first).paddingLeft),
        padRight: parseFloat(getComputedStyle(last).paddingRight),
        lastRight: Math.round(last.getBoundingClientRect().right * 100) / 100,
        firstLeft: Math.round(first.getBoundingClientRect().left * 100) / 100,
      };
    })(),
  };
});
await browser.close();

const wordRail = Math.round((measured.boxRail + measured.rail) * 100) / 100;

// A HAIRLINE IS AN EDGE, NOT AN INDENT.
//
// A framed table inside a card has its own 1px border, so its first column's
// words land one pixel in from the card's own words. That pixel is the
// table's edge - the same relationship the card's words have to the card's
// edge - and chasing it out with a negative margin would be hiding a real
// boundary to satisfy a number. Padding is what this guard is for: twelve
// pixels, seventeen pixels, the ones somebody chose. One pixel of border is
// allowed, and nothing more.
const HAIRLINE = 1.2;
const faults = [];
for (const w of measured.words) {
  if (Math.abs(w.left - wordRail) > HAIRLINE) {
    faults.push(`word “${w.text}” begins at ${w.left}, not on the word rail `
      + `at ${wordRail} (off by ${Math.round((w.left - wordRail) * 10) / 10})`);
  }
}
for (const b of measured.boxes) {
  if (Math.abs(b.left - measured.boxRail) > HAIRLINE) {
    faults.push(`box “${b.text}” begins at ${b.left}, not on the box rail `
      + `at ${measured.boxRail}`);
  }
}
const rightRail = Math.round((measured.boxRight - measured.rail) * 100) / 100;
for (const w of measured.rightWords) {
  if (Math.abs(w.right - rightRail) > HAIRLINE) {
    faults.push(`right-hand “${w.text}” ends at ${w.right}, not on the `
      + `right rail at ${rightRail}`);
  }
}

// A cell with no side padding, or one whose contents run past the card it is
// drawn in, is the fault the first attempt at this alignment shipped.
if (measured.cells) {
  const c = measured.cells;
  if (!(c.padLeft > 0)) {
    faults.push(`the first column has no left padding, so its contents are `
      + `written against the edge`);
  }
  if (!(c.padRight > 0)) {
    faults.push(`the last column has no right padding, so a right-aligned `
      + `figure ends on the card's border`);
  }
  if (c.lastRight > measured.boxRight + HAIRLINE) {
    faults.push(`the last column reaches ${c.lastRight}, past the card's own `
      + `edge at ${measured.boxRight}, so it is clipped`);
  }
  if (c.firstLeft < measured.boxRail - HAIRLINE) {
    faults.push(`the first column starts at ${c.firstLeft}, outside the `
      + `card's edge at ${measured.boxRail}`);
  }
}

if (PLANT) {
  console.log(faults.length
    ? `ok  planted fault caught: ${faults[0]}`
    : "FAIL  the head sat 17px left of every card and nothing noticed");
  process.exit(faults.length ? 0 : 1);
}
if (!faults.length) {
  console.log(`ok  boxes on ${measured.boxRail}, words on ${wordRail}, `
    + `${measured.words.length} word(s) and ${measured.boxes.length} box(es) `
    + "measured: one rail each");
  process.exit(0);
}
console.log(`\nFAIL  ${faults.length} element(s) off their rail\n`);
for (const f of faults) console.log("  " + f);
process.exit(1);
