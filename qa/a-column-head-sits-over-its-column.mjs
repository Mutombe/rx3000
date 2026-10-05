/**
 * The words at the top of a column sit over that column, with things in it.
 *
 * WHAT WENT WRONG, AND WHY IT LOOKED FINE
 *
 * The till's basket is a grid, not a `<table>`: a head row, then a scrolling
 * list of rows sharing the same column template. The head was a SIBLING of the
 * list rather than inside it, and the two then measured themselves against
 * different widths — the moment the basket held enough to scroll, the list
 * lost fifteen pixels to the scrollbar and the head did not.
 *
 * So every column after the first slid left under a head that had not moved.
 * On an empty till it was perfect, which is why it survived: it only went
 * wrong once a cashier had scanned something, which is the only time anybody
 * is looking at it.
 *
 * MEASURED, AND MEASURED WITH A SCROLLBAR THAT TAKES SPACE
 *
 * This matters more than it sounds. The headless browser here uses OVERLAY
 * scrollbars, which take no width, so the fault is invisible to it — the first
 * run of this check reported everything aligned while the real till was 15px
 * out on every column. Windows, where this product runs, uses classic
 * scrollbars. So the scrollbar is emulated with a transparent right border,
 * which removes width from the content box exactly as a real one does.
 *
 * A check that cannot see the fault it was written for is worse than no check,
 * because it is then evidence that there is nothing wrong.
 *
 * Run: node qa/a-column-head-sits-over-its-column.mjs [--plant]
 */
// Playwright is not a dependency of this repository; it is here because this
// machine brought it, so it is imported by the path it actually lives at.
import { chromium } from "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core/index.mjs";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { readSource } from "./normalise.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
const SRC = join(HERE, "..", "frontend", "src");
const CSS = readFileSync(join(SRC, "styles.css"), "utf8");
const SHELL = "C:/Users/PC/AppData/Local/ms-playwright/"
  + "chromium_headless_shell-1228/chrome-headless-shell-win64/"
  + "chrome-headless-shell.exe";

const HEAD = `<div class="till-row till-row-head" aria-hidden="true">
  <span>Item</span><span class="num">Qty</span><span class="num">Price</span>
  <span class="num">Total</span><span></span></div>`;

const row = (n) => `<div class="till-row">
  <span class="till-name"><span class="cell-text">Amoxicillin 500mg #${n}</span></span>
  <span class="num"><input class="cell-input is-num" value="1"></span>
  <span class="num">$5.00</span><span class="num">$5.00</span><span></span></div>`;

/** The basket, with the head inside the scroller or outside it. */
function basket(rows, { headOutside }) {
  const body = Array.from({ length: rows }, (_, i) => row(i + 1)).join("")
    + `<div class="till-row till-row-fill"></div>`;
  return `<div class="till-dense ${rows > 8 ? "scrolling" : ""}"
               style="height:420px;display:flex">
    <div class="card sec till-basket" style="width:620px">
      ${headOutside ? HEAD : ""}
      <div class="till-lines">${headOutside ? "" : HEAD}${body}</div>
    </div></div>`;
}

async function measure(page, rows, opts) {
  await page.setContent(`<!doctype html><meta charset=utf-8>
    <style>${CSS}</style>
    <!-- A classic scrollbar, which this headless build does not draw: it takes
         the same 15px out of the content box that Windows does. -->
    <style>.scrolling .till-lines { border-right: 15px solid transparent; }</style>
    ${basket(rows, opts)}`);
  return page.evaluate(() => {
    const head = document.querySelector(".till-row-head");
    const first = [...document.querySelectorAll(".till-row")]
      .find((r) => !r.classList.contains("till-row-head")
                && !r.classList.contains("till-row-fill"));
    if (!head || !first) return null;
    const lefts = (el) => [...el.children]
      .map((c) => Math.round(c.getBoundingClientRect().left));
    return { head: lefts(head), body: lefts(first) };
  });
}

async function faults({ plant } = {}) {
  const bad = [];
  const browser = await chromium.launch({ executablePath: SHELL });
  const page = await browser.newPage({ viewport: { width: 1280, height: 700 } });
  try {
    for (const rows of [2, 20]) {
      const m = await measure(page, rows, { headOutside: !!plant });
      if (!m) {
        bad.push(`the basket drew no rows at ${rows}, so this check is reading `
          + `markup that no longer matches the till`);
        continue;
      }
      const drift = m.head.map((h, i) => m.body[i] - h);
      const worst = Math.max(...drift.map(Math.abs));
      if (worst > 0) {
        bad.push(`with ${rows} line(s) in the basket the head is ${worst}px out `
          + `of line with the rows under it (${drift.join(", ")}). The head and `
          + `the list are measuring different widths — put the head INSIDE the `
          + `box that scrolls, so there is one width and one scrollbar for both`);
      }
    }
    // And the head has to be somewhere it can stick, or it scrolls away.
    const pos = await page.evaluate(() =>
      getComputedStyle(document.querySelector(".till-row-head")).position);
    if (pos !== "sticky" && !plant) {
      bad.push(`the head is ${pos}, not sticky, so it scrolls out of sight and `
        + `a cashier reading row forty has no column names`);
    }
  } finally {
    await browser.close();
  }
  return bad;
}

// The markup this measures is written here rather than imported, so it has to
// be kept honest against the page it stands in for.
const page = readSource(join(SRC, "pages", "POS.tsx"));
if (!/till-row till-row-head/.test(page) || !/till-lines/.test(page)) {
  console.log("FAIL  the till no longer builds its basket from "
    + "`till-row-head` and `till-lines`, so this check is measuring a shape "
    + "the product does not have. Update it against POS.tsx.");
  process.exit(1);
}

if (process.argv.includes("--plant")) {
  const bad = await faults({ plant: true });
  const caught = bad.some((b) => /out of line/.test(b));
  console.log(caught
    ? "ok  planted fault caught: the head put back outside the scroller, which "
      + "is 15px out the moment the basket holds enough to scroll"
    : "FAIL  a head measuring a different width from its rows went unreported");
  process.exit(caught ? 0 : 1);
}

const bad = await faults();
if (!bad.length) {
  console.log("ok  the till's column heads sit over their columns, empty and "
    + "full, with a scrollbar taking width as it does on Windows");
  process.exit(0);
}
console.log(`\nFAIL  ${bad.length} fault(s) in the till's columns\n`);
for (const line of bad) console.log("  " + line);
process.exit(1);
