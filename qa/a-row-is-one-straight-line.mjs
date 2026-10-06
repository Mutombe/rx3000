/**
 * A row reads as one line across, from the first cell to the last.
 *
 * WHAT WENT WRONG, AND IT WAS THREE THINGS
 *
 * THE RULE UNDER A ROW BROKE IN THE MIDDLE. `.clip` is `display: block` and
 * `.clip-2` is `-webkit-box` — right on a span inside a cell, ruinous on the
 * cell itself, because the td then stops being a table cell, drops out of the
 * row's layout and draws its own bottom rule nineteen pixels above everybody
 * else's. Nine cells in this product carried it directly.
 *
 * CELLS ALIGNED TO DIFFERENT BASELINES. `overflow: hidden` on a table cell
 * moves its baseline to the bottom margin edge, and cells default to
 * `vertical-align: baseline` — so a link, a plain value, a clipped name and a
 * button in one row sat at four heights, seventeen pixels apart.
 *
 * AND A MUTED SPAN IN A NUMERIC CELL STACKS. `main td.num > .muted` is
 * `display: block`, deliberately, so a figure can carry a sub-figure beneath
 * it. Used for something that is not a sub-figure, it makes one row two lines
 * tall while its neighbours are one.
 *
 * WHAT THIS MEASURES
 *
 * Rendered, not read: every cell's bottom rule on the same pixel, and the
 * text in every cell on the same baseline. Both are things a reader notices
 * immediately and neither is visible in the source.
 *
 * Run: node qa/a-row-is-one-straight-line.mjs [--plant]
 */
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core/index.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
const CSS = readFileSync(
  join(HERE, "..", "frontend", "src", "styles.css"), "utf8");
const SHELL = "C:/Users/PC/AppData/Local/ms-playwright/"
  + "chromium_headless_shell-1228/chrome-headless-shell-win64/"
  + "chrome-headless-shell.exe";

/** The shapes a real table row holds, which is what makes this worth checking:
 *  a link with an underline, a plain value, a clipped name, a stacked figure,
 *  a two line reason, and an actions cell with a button in it. */
const ROW = `<tr>
  <td class="mono"><a class="entity-link tone-money">CLM9276</a></td>
  <td>Generation Health</td>
  <td class="clip">Memory Nyapau</td>
  <td class="nowrap">24 Jul, 2026</td>
  <td class="num"><b>ZWG 14.70</b><span class="ca-share"> · 100%</span></td>
  <td><span class="clip-2">No valid pre-authorisation was held for this script, and the scheme wants the motivation before it will look again.</span></td>
  <td class="actions"><button class="btn small secondary">Bill patient</button></td>
</tr>`;

/** How far out a row may be before a reader sees it.
 *
 *  Two pixels, not one: an inline with a border — an entity link carries an
 *  underline — rounds its line box differently from bare text, and the last
 *  pixel of that is not something anybody sees. Three would be. */
const TOLERANCE = 2;

async function measure(plant) {
  const browser = await chromium.launch({ executablePath: SHELL });
  const page = await browser.newPage({ viewport: { width: 1440, height: 700 } });
  try {
    const extra = plant
      // The shape that broke it: a clipping class on the cell itself.
      ? "<style>.dt td.clip { display: block; } "
        + ".dt td, .dt th { vertical-align: baseline; }</style>"
      : "";
    await page.setContent(`<!doctype html><meta charset=utf-8>
      <style>${CSS}</style>${extra}
      <main class="main" style="padding:24px"><div class="card">
        <table class="dt"><thead><tr>
          <th>Claim</th><th>Scheme</th><th>Patient</th><th>When</th>
          <th class="num">Short</th><th>Reason</th><th class="actions"></th>
        </tr></thead><tbody>${ROW.repeat(3)}</tbody></table>
      </div></main>`);
    // Awaited, not returned: a promise returned from inside a try/finally
    // resolves AFTER the finally has already closed the browser.
    const out = await page.evaluate(() => {
      // The baseline of a cell's first real text, found with a Range so a
      // wrapper's own height cannot flatter the answer.
      const baseline = (cell) => {
        const walk = document.createTreeWalker(cell, NodeFilter.SHOW_TEXT);
        let node;
        while ((node = walk.nextNode())) {
          if (!node.textContent.trim()) continue;
          const r = document.createRange();
          r.selectNodeContents(node);
          // The FIRST line box, not the whole range. A cell clamped to two
          // lines legitimately has text on a second baseline, and measuring
          // the range's bottom would read that as the row being crooked.
          const first = r.getClientRects()[0];
          if (first && first.height) return Math.round(first.bottom);
        }
        return null;
      };
      /** How many line boxes a cell's text occupies. */
      const lineCount = (cell) => {
        const walk = document.createTreeWalker(cell, NodeFilter.SHOW_TEXT);
        let node, most = 0;
        while ((node = walk.nextNode())) {
          if (!node.textContent.trim()) continue;
          const r = document.createRange();
          r.selectNodeContents(node);
          most = Math.max(most, r.getClientRects().length);
        }
        return most;
      };
      return [...document.querySelectorAll(".dt tbody tr")].map((tr) => {
        const cells = [...tr.children];
        const rules = cells.map((c) => Math.round(c.getBoundingClientRect().bottom));
        // LIKE COMPARED WITH LIKE. A cell clamped to two lines is centred in
        // the row, so its first line legitimately sits above a one line cell's
        // only line. Comparing those two says the row is crooked when it is
        // simply taller in one column — so the baselines compared are those of
        // the cells that hold the same number of lines.
        const texts = cells.filter((c) => lineCount(c) === 1)
          .map(baseline).filter((n) => n !== null);
        return {
          rules: Math.max(...rules) - Math.min(...rules),
          texts: Math.max(...texts) - Math.min(...texts),
        };
      });
    });
    return out;
  } finally {
    await browser.close();
  }
}

const rows = await measure(process.argv.includes("--plant"));
const bad = [];
rows.forEach((r, i) => {
  if (r.rules > TOLERANCE) {
    bad.push(`row ${i + 1}: the rule under it is ${r.rules}px out of line `
      + `between its first cell and its last — it breaks in the middle of the `
      + `table and starts again at a different height`);
  }
  if (r.texts > TOLERANCE) {
    bad.push(`row ${i + 1}: the text sits on ${r.texts}px of different `
      + `baselines across the row, so one column reads higher than the next`);
  }
});

if (process.argv.includes("--plant")) {
  console.log(bad.length
    ? "ok  planted fault caught: a clipping class on the cell itself and "
      + "baseline alignment, which is what broke the rule under every row"
    : "FAIL  a broken row went unreported");
  process.exit(bad.length ? 0 : 1);
}

if (!bad.length) {
  console.log(`ok  every cell in a row shares one rule and one baseline, `
    + `across a link, a clipped name, a stacked figure and a button`);
  process.exit(0);
}
console.log(`\nFAIL  ${bad.length} row fault(s)\n`);
for (const line of bad) console.log("  " + line);
process.exit(1);
