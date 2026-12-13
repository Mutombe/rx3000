/**
 * THE SENTENCE EXPLAINING WHY A BUTTON IS OFF DOES NOT MOVE THE BUTTON.
 *
 * `.finish-foot` wraps, and `.disp-blocked` had no width of its own, so a
 * long shortfall sentence ran to two lines and carried the Dispense button
 * onto a row beneath itself - the one control somebody is reaching for,
 * displaced by the text about it. Reported from the live app in those words.
 *
 *   node qa/a-blocked-footer-keeps-its-button.mjs
 *   node qa/a-blocked-footer-keeps-its-button.mjs --plant
 */
import { chromium } from "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core/index.mjs";
import { readFileSync, writeFileSync, unlinkSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const PLANT = process.argv.includes("--plant");
let CSS = readFileSync(join(ROOT, "frontend/src/styles.css"), "utf8")
  .split("\r\n").join("\n");

if (PLANT) {
  const FIX = `  flex: 1 1 0; min-width: 0;
}
.finish-foot .disp-blocked > span {
  min-width: 0; overflow: hidden; text-overflow: ellipsis;
  white-space: nowrap;
}`;
  if (!CSS.includes(FIX)) {
    console.log("  the rule this plants against is gone."); process.exit(1);
  }
  CSS = CSS.replace(FIX, "}\n.finish-foot .disp-blocked > span {");
}

/* The real sentence, from the real report. */
const WHY = "No AZITHROMYCIN SUSP 200MG/5ML (ZEE) 30ML on this shelf. "
  + "Care Xpress Lobengula has 18. +1 more short, all held elsewhere.";

/* The part a dispenser acts on: which branch has stock, and how much. If
   the ellipsis eats this, the sentence is decoration. */
const MUST_SHOW = "Care Xpress Lobengula has 18.";

const html = `<!doctype html><html><head><meta charset="utf-8"><style>${CSS}</style>
<style>body{margin:0}.modal{max-width:56rem;margin:20px auto;padding:var(--s6)}</style>
</head><body><div class="modal disp-finish is-pay">
 <div class="finish-foot">
  <p class="disp-blocked" title="${WHY}">
   <svg width="14" height="14"></svg><span>${WHY}</span></p>
  <span class="finish-spacer"></span>
  <button class="btn primary fin-dispense">
   <span class="fin-dispense-main">Dispense 2 items</span>
   <span class="fin-dispense-sub">and print 2</span></button>
 </div></div></body></html>`;

const f = join(ROOT, "qa", "_foot.html");
writeFileSync(f, html, "utf8");
const b = await chromium.launch({ executablePath: "C:/Users/PC/AppData/Local/ms-playwright/chromium_headless_shell-1228/chrome-headless-shell-win64/chrome-headless-shell.exe" });

const faults = [];
for (const width of [900, 1180, 1500]) {
  const p = await b.newPage({ viewport: { width, height: 400 } });
  await p.goto("file:///" + f.replace(/\\/g, "/"));
  const m = await p.evaluate((MUST) => {
    const R = (s) => document.querySelector(s).getBoundingClientRect();
    const say = R(".disp-blocked"), btn = R(".fin-dispense"), foot = R(".finish-foot");
    const span = document.querySelector(".disp-blocked > span");
    return {
      sayTop: Math.round(say.top), sayBottom: Math.round(say.bottom),
      btnTop: Math.round(btn.top), btnRight: Math.round(btn.right),
      footRight: Math.round(foot.right), footH: Math.round(foot.height),
      sayLines: Math.round(say.height / parseFloat(getComputedStyle(span).lineHeight || "20")),
      cut: span.scrollWidth > span.clientWidth + 1,
      /* WHERE THE ELLIPSIS ACTUALLY FALLS. A Range over the text node gives
         the x of the end of the part that matters, measured rather than
         guessed from a character count - the name is proportional text and
         a count would be wrong by a word either way. */
      actionableEnd: (() => {
        const t = span.firstChild;
        const at = span.textContent.indexOf(MUST) + MUST.length;
        if (!t || at < MUST.length) return -1;
        const r = document.createRange();
        r.setStart(t, 0); r.setEnd(t, at);
        return Math.round(r.getBoundingClientRect().right
                          - span.getBoundingClientRect().left);
      })(),
      room: Math.round(span.clientWidth),
      sameRow: Math.abs(say.top - btn.top) < 14 || (btn.top < say.bottom && btn.bottom > say.top),
    };
  }, MUST_SHOW);
  await p.close();
  console.log(`  ${width}px  foot ${m.footH}px  sentence ${m.sayLines} line(s)`
    + `  button ${m.sameRow ? "beside it" : "BELOW IT"}`
    + `  ${m.cut ? "(cut with an ellipsis)" : ""}`);
  if (!m.sameRow) faults.push(`${width}px: the button sits below the sentence`);
  if (m.sayLines > 1) faults.push(`${width}px: the sentence runs to ${m.sayLines} lines`);
  // The button is the rightmost thing in the row.
  if (m.footRight - m.btnRight > 40) {
    faults.push(`${width}px: the button is ${m.footRight - m.btnRight}px off the right edge`);
  }
  // A SENTENCE CUT BEFORE ITS ANSWER IS DECORATION. The first draft fitted
  // on one line and cut at "on this branch's shelf", hiding the branch that
  // actually had stock - which is the only part somebody can act on.
  console.log(`      "${MUST_SHOW}" ends at ${m.actionableEnd}px of ${m.room}px of room`);
  if (m.actionableEnd < 0) {
    faults.push(`${width}px: the sentence no longer names where the stock is`);
  } else if (m.actionableEnd > m.room) {
    faults.push(`${width}px: the ellipsis falls before "${MUST_SHOW}" `
                + `(needs ${m.actionableEnd}px, has ${m.room}px)`);
  }
}
await b.close();
try { unlinkSync(f); } catch {}

if (PLANT) {
  if (faults.length) {
    console.log(`\n  PLANT CAUGHT (${faults.length}):`);
    for (const x of faults) console.log("    -", x);
    process.exit(0);
  }
  console.log("\n  PLANT NOT CAUGHT - this guard does not check what it claims.");
  process.exit(1);
}
if (faults.length) {
  console.log(`\n  ${faults.length} fault(s):`);
  for (const x of faults) console.log("    -", x);
  process.exit(1);
}
console.log("\n  ok: one line, and the button stays at the right of the row.");
