/**
 * A TRANSFER NOTE'S CARD HAS ONE LEFT EDGE, AND A COUNT STAYS WITH ITS
 * MEDICINE.
 *
 * Both faults were found by rendering the page and looking at it, not by
 * reading the markup - which is why this guard renders it too.
 *
 * AN ACTION ROW SHOWS ITS EDGES. `.btn.ghost` is borderless across the
 * product. On a note that has been counted the row is three ghosts and no
 * primary, so it drew as four pieces of text of which three were pressable,
 * and with nothing on the edge the eye took the text at 92px for the start
 * of the row rather than the box at 81px. The first draft of this guard
 * measured the box, which was never wrong, and so it passed a planted
 * regression. It measures the drawn edge now.
 *
 * A COUNT BESIDE ITS MEDICINE. The lines were a space-between flex row, so
 * the name went hard left and the figure hard right - and the wider the
 * screen the further apart, which is the opposite of what more room should
 * buy. Checked at three widths for exactly that reason.
 *
 *   node qa/a-transfer-note-has-one-left-edge.mjs
 *   node qa/a-transfer-note-has-one-left-edge.mjs --plant
 */
import { chromium } from "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core/index.mjs";
import { readFileSync, writeFileSync, unlinkSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const PLANT = process.argv.includes("--plant");
/* NORMALISED, BECAUSE THE REPO IS A MIX. styles.css checks out CRLF and
   this file is LF, so the first version of the plant looked for a rule
   written with \n inside a file written with \r\n, found nothing, and
   reported the fix missing rather than planting against it. */
/* NORMALISED, BECAUSE THE REPO IS A MIX. styles.css checks out CRLF
   and this file is LF, so the first plant looked for a rule written
   with one line ending inside a file written with the other, found
   nothing, and reported the fix missing rather than planting on it. */
let CSS = readFileSync(join(ROOT, "frontend/src/styles.css"), "utf8")
  .split("\r\n").join("\n");

if (PLANT) {
  /* THE RULES ARE REMOVED, NOT RENAMED. A guard that greps for a selector
     passes on a rule that is present and wrong; this takes each fix away
     and measures what the page then does. Two plants, because this guard
     makes two claims.

     One: the action row's edges go back to transparent.
     Two: the lines go back to the space-between flex row that put the name
     hard left and its figure hard right, a card's width apart. */
  const a = CSS.indexOf(".feed-note .btn-row > .btn.ghost,");
  const aEnd = CSS.indexOf("}", CSS.indexOf("border-color: var(--ink-mid); }", a));
  const GRID = `.feed-note-lines > li {
  display: grid; grid-template-columns: subgrid; grid-column: 1 / -1;
  gap: var(--s4); align-items: baseline;
  font-size: var(--t-sm); padding: var(--s2) 0;
}`;
  if (a < 0 || !CSS.includes(GRID)) {
    console.log("  a rule this plants against is gone."); process.exit(1);
  }
  CSS = CSS.slice(0, a) + CSS.slice(aEnd + 1);
  CSS = CSS.replace(GRID, `.feed-note-lines > li {
  display: flex; align-items: baseline; justify-content: space-between;
  gap: var(--s3); font-size: var(--t-sm); min-width: 0;
}`);
}

/* A note that has been counted: three ghost actions and no primary, which
   is the arrangement that produced the second left edge. */
const PAGE = `<!doctype html><html><head><meta charset="utf-8"><style>${CSS}</style>
<style>body{margin:0}.page{max-width:1100px;margin:0 auto;padding:24px}</style>
</head><body><div class="page">
 <div class="card feed-note">
  <div class="feed-note-head">
   <div class="feed-note-who"><a class="mono">IBT-000408</a>
    <span class="badge danger">Counts disagree</span></div>
   <div class="feed-note-when">Counted 9 Dec 2026</div></div>
  <p class="feed-note-standing">Counted, and some of it does not match what was sent.</p>
  <ul class="feed-note-lines">
   <li><span class="feed-line-what">CO-CODAMOL 8/500 TABS 100S</span>
       <span class="feed-line-count mono">20 sent, 20 counted</span></li>
   <li class="is-off"><span class="feed-line-what">AMOXICILLIN 250MG CAPSULES 1000S</span>
       <span class="feed-line-count mono">40 sent, 38 counted</span>
       <span class="feed-line-off">these two disagree</span></li>
  </ul>
  <div class="btn-row">
   <a class="btn sm ghost">Where the counts disagree</a>
   <button class="btn sm ghost">IBT note</button>
   <button class="btn sm ghost">Receipt</button></div>
  <p class="muted small feed-note-aside">The signed sheet is on file.</p>
 </div></div></body></html>`;

const file = join(ROOT, "qa", "_tn_guard.html");
writeFileSync(file, PAGE, "utf8");
const b = await chromium.launch({ executablePath: "C:/Users/PC/AppData/Local/ms-playwright/chromium_headless_shell-1228/chrome-headless-shell-win64/chrome-headless-shell.exe" });

const faults = [];
for (const width of [900, 1180, 1500]) {
  const p = await b.newPage({ viewport: { width, height: 560 } });
  await p.goto("file:///" + file.replace(/\\/g, "/"));
  const m = await p.evaluate(() => {
    const L = (s) => Math.round(document.querySelector(s).getBoundingClientRect().left);
    const R = (s) => document.querySelector(s).getBoundingClientRect();
    const lines = [...document.querySelectorAll(".feed-note-lines > li")].map((li) => ({
      nameLeft: Math.round(li.querySelector(".feed-line-what").getBoundingClientRect().left),
      countLeft: Math.round(li.querySelector(".feed-line-count").getBoundingClientRect().left),
      nameEnd: Math.round(li.querySelector(".feed-line-what").getBoundingClientRect().right),
    }));
    const edged = [...document.querySelectorAll(".btn-row > *")].map((e) => {
      const c = getComputedStyle(e);
      // A drawn edge is a border that is neither transparent nor absent,
      // or a background that is not the card's own.
      const clear = /transparent|rgba\(0, 0, 0, 0\)/;
      return !(clear.test(c.borderTopColor) || c.borderTopWidth === "0px")
             || !clear.test(c.backgroundColor);
    });
    return { ref: L(".feed-note-who .mono"), say: L(".feed-note-standing"),
             line: L(".feed-line-what"), btn: L(".btn-row > *"),
             aside: L(".feed-note-aside"), lines, edged,
             cardRight: Math.round(R(".feed-note").right) };
  });
  await p.close();

  const naked = m.edged.filter((e) => !e).length;
  if (naked) {
    faults.push(`${width}px: ${naked} of ${m.edged.length} actions in the row `
                + "draw no edge, so the row reads as text");
  }
  console.log(`      actions carrying a drawn edge: `
              + `${m.edged.filter(Boolean).length}/${m.edged.length}`);
  const edges = [m.ref, m.say, m.line, m.btn, m.aside];
  const one = new Set(edges).size === 1;
  console.log(`  ${width}px  edges ref/say/line/btn/aside: ${edges.join(" ")}`
              + `   ${one ? "one edge" : "RAGGED"}`);
  if (!one) faults.push(`${width}px: the card has ${new Set(edges).size} left edges (${edges.join(", ")})`);

  // The counts line up with one another, and none is flung to the far side.
  const countLefts = [...new Set(m.lines.map((l) => l.countLeft))];
  if (countLefts.length !== 1) {
    faults.push(`${width}px: the counts do not line up (${countLefts.join(", ")})`);
  }
  const far = m.cardRight - countLefts[0];
  const gap = countLefts[0] - m.lines[0].nameLeft;
  console.log(`      count column at +${gap} from the name, `
              + `${far}px short of the card's right edge`);
  // A count that sits within 40px of the card's right edge has been thrown
  // there by a space-between row rather than placed in a column.
  if (far < 60) faults.push(`${width}px: the count is pinned to the card's far edge`);
}
await b.close();
try { unlinkSync(file); } catch {}

if (PLANT) {
  if (faults.length) {
    console.log(`\n  PLANT CAUGHT (${faults.length}):`);
    for (const f of faults) console.log("    -", f);
    process.exit(0);
  }
  console.log("\n  PLANT NOT CAUGHT - this guard does not check what it claims.");
  process.exit(1);
}
if (faults.length) {
  console.log(`\n  ${faults.length} fault(s):`);
  for (const f of faults) console.log("    -", f);
  process.exit(1);
}
console.log("\n  ok: one left edge at every width, and the counts stand in a column.");
