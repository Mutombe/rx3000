/**
 * An alert reads as a sentence with a mark beside it, not as a row of columns.
 *
 * WHAT WENT WRONG
 *
 * `.alert` was `display: flex`, so that its icon and its words would keep
 * apart. A flex container makes a flex item of every child - including each
 * run of bare text - so an alert written as a sentence was laid out as a row
 * of columns with eight pixels wedged between them:
 *
 *     <b>{expected}</b> and it reached <b>{after}</b>. Something changed.
 *
 * Twenty-one alerts in the product had more than one block in them. On the
 * worst, a full-width table was laid out BESIDE the sentence introducing it,
 * and drawn straight through the words: "0 of 2 waiting payments are worth
 * somebody's time" printed over a column of figures. That one arrived as a
 * screenshot with the overlap circled.
 *
 * THE RULE
 *
 * An alert is a block. Inline content inside it flows as one sentence. A mark
 * is floated into its own gutter. A list or a table after the sentence clears
 * the mark and keeps the alert's whole measure.
 *
 * WHAT THIS MEASURES
 *
 * The shapes the product actually builds, rendered against the real
 * stylesheet:
 *
 *   1. nothing inside an alert overlaps anything else inside it;
 *   2. a sentence containing a `<b>` is still a sentence - the bold word sits
 *      within a space of the word before it, not a gap away;
 *   3. a table or list in an alert takes the full measure rather than a
 *      column of it.
 *
 * Run:   node qa/an-alert-is-a-sentence.mjs [--plant]
 */
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));
const PLANT = process.argv.includes("--plant");

const { chromium } = await import(
  "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core/index.mjs");

// Normalised, because the stylesheet is stored with Windows line endings
// and the plant below matches on text that spans lines.
const CR = String.fromCharCode(13);
let css = readFileSync(join(HERE, "../frontend/src/styles.css"), "utf8")
  .split(CR).join("");
if (PLANT) {
  // The fault as it shipped: every child its own column.
  css = css.replace(
    "  display: block;\n  border: 1px solid var(--line);\n  border-radius: var(--r-md);\n  padding: var(--s3);\n  margin-bottom: var(--s3);\n  font-weight: 500; line-height: 1.45;",
    "  display: flex; align-items: flex-start; gap: var(--s2);\n  border: 1px solid var(--line);\n  border-radius: var(--r-md);\n  padding: var(--s3);\n  margin-bottom: var(--s3);\n  font-weight: 500; line-height: 1.45;")
    .replace(".alert > svg {\n  float: left; margin: 2px var(--s2) 0 0;\n}",
             ".alert > svg { flex: 0 0 auto; margin-top: 2px; }");
  // A PLANT THAT DID NOT TAKE PROVES NOTHING. If `.alert` is rewritten and
  // these two replacements stop matching, the guard would quietly go on
  // measuring the correct stylesheet and reporting that the fault was caught.
  if (!css.includes("display: flex; align-items: flex-start; gap: var(--s2);")
      || !css.includes(".alert > svg { flex: 0 0 auto; margin-top: 2px; }")) {
    console.log("FAIL  the plant did not take: `.alert` no longer reads the "
      + "way this guard expects, so it is guarding nothing");
    process.exit(1);
  }
}

const MARK = `<svg width="16" height="16" viewBox="0 0 16 16" data-mark>`
  + `<circle cx="8" cy="8" r="8" fill="currentColor"/></svg>`;

//: The shapes taken from the product: a sentence split by bold words, a
//: sentence then a list, a sentence then a table, and a mark with words.
const SHAPES = [
  { name: "a sentence broken by bold words",
    html: `<div class="alert warn">The book said <b data-bold>$412.00</b>`
      + ` and it reached <b>$407.50</b>. Something changed it in between.</div>` },
  { name: "a sentence then a list",
    html: `<div class="alert warn"><b data-bold>Still held:</b>`
      + `<ul data-wide><li>Amoxicillin 500mg</li><li>Ventolin</li></ul></div>` },
  { name: "a sentence then a table",
    html: `<div class="alert warn"><b data-bold>0 of 2 waiting payments are `
      + `worth somebody's time. The rest cannot be matched on this set of `
      + `books, and the reasons are below.</b>`
      + `<table class="dt" data-wide><tbody><tr><td class="num">2</td>`
      + `<td>No claim here was ever raised for this</td><td class="num">41.89</td>`
      + `<td>The advice quotes CLM987855, and no claim with that number has `
      + `ever been raised here.</td></tr></tbody></table></div>` },
  { name: "a mark and a sentence",
    html: `<div class="alert info">${MARK}<span data-bold>Code set for `
      + `Vanessa. Type it below.</span></div>` },
];

const browser = await chromium.launch({
  executablePath: "C:/Users/PC/AppData/Local/ms-playwright/chromium_headless_shell-1228/"
    + "chrome-headless-shell-win64/chrome-headless-shell.exe",
});
const page = await browser.newPage({ viewport: { width: 1100, height: 900 } });
await page.setContent(
  `<!doctype html><html><head><meta charset="utf-8"><style>${css}</style>`
  + `<style>body{padding:24px;width:900px}</style></head><body>`
  + SHAPES.map((s) => `<div data-shape="${s.name}">${s.html}</div>`).join("")
  + `</body></html>`, { waitUntil: "load" });

const faults = await page.evaluate(() => {
  const out = [];
  const box = (n) => n.getBoundingClientRect();
  for (const holder of document.querySelectorAll("[data-shape]")) {
    const name = holder.getAttribute("data-shape");
    const alert = holder.querySelector(".alert");
    const kids = [...alert.children];

    // 1. NOTHING OVERLAPS ANYTHING.
    for (let i = 0; i < kids.length; i++) {
      for (let j = i + 1; j < kids.length; j++) {
        const a = box(kids[i]), b = box(kids[j]);
        const over = Math.min(a.right, b.right) - Math.max(a.left, b.left);
        const down = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
        // A float and the text beside it share rows on purpose; that is not
        // an overlap unless their boxes actually intersect.
        if (over > 1 && down > 1) {
          out.push(`${name}: two things inside the alert overlap by `
            + `${Math.round(over)}×${Math.round(down)}px`);
        }
      }
    }

    // 2. A SENTENCE IS STILL A SENTENCE.
    const bold = alert.querySelector("[data-bold]");
    // Only where the marked span is the first thing in the alert. Where words
    // come before it, it is mid-sentence and its left edge is wherever the
    // sentence reached, which is the point.
    const startsIt = bold && ![...alert.childNodes]
      .slice(0, [...alert.childNodes].indexOf(bold))
      .some((n) => n.nodeType === 3 ? n.textContent.trim()
                 : !n.hasAttribute("data-mark"));
    if (bold && startsIt) {
      const first = box(bold);
      const inner = alert.getBoundingClientRect();
      const pad = parseFloat(getComputedStyle(alert).paddingLeft);
      const mark = alert.querySelector("[data-mark]");
      const from = mark
        ? box(mark).right + parseFloat(getComputedStyle(mark).marginRight)
        : inner.left + pad;
      if (first.left - from > 2) {
        out.push(`${name}: the sentence starts ${Math.round(first.left - from)}px `
          + "in from where its line begins, so it was laid out as a column");
      }
    }

    // 3. A TABLE OR LIST TAKES THE WHOLE MEASURE.
    const wide = alert.querySelector("[data-wide]");
    if (wide) {
      const inner = box(alert);
      const style = getComputedStyle(alert);
      const measure = inner.width - parseFloat(style.paddingLeft)
        - parseFloat(style.paddingRight) - 2;
      const got = box(wide).width;
      if (measure - got > 2) {
        out.push(`${name}: the table or list is ${Math.round(got)}px wide in a `
          + `${Math.round(measure)}px alert, so it was given a column`);
      }
    }
  }
  return out;
});
await browser.close();

if (PLANT) {
  console.log(faults.length
    ? `ok  planted fault caught: ${faults[0]}`
    : "FAIL  a sentence was laid out as a row of columns and nothing noticed");
  process.exit(faults.length ? 0 : 1);
}
if (!faults.length) {
  console.log(`ok  ${SHAPES.length} alert shape(s): nothing overlaps, every `
    + "sentence begins on its own line, and every table or list takes the "
    + "alert's whole measure");
  process.exit(0);
}
console.log(`\nFAIL  ${faults.length} fault(s) inside alerts\n`);
for (const f of faults) console.log("  " + f);
process.exit(1);
