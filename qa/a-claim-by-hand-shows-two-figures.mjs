/**
 * WHAT A LINE IS WORTH AND WHAT THE FUNDER ALLOWED ARE TWO FIGURES.
 *
 * This list showed one. The asking price was in the markup and switched off
 * in CSS - `.fin-code-money { display: none }` - so a dispenser typing what a
 * funder paid had nothing on screen to type it against, and carried the price
 * in their head from the panel above.
 *
 * Both boxes are fixed-width and right-aligned on purpose: money boxes sized
 * from their content grow as figures are typed, and the medicine beside them
 * would reflow on every keystroke. This measures that they do not.
 *
 *   node qa/a-claim-by-hand-shows-two-figures.mjs [--plant]
 */
import { chromium } from "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core/index.mjs";
import { readFileSync, writeFileSync, unlinkSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const PLANT = process.argv.includes("--plant");
let CSS = readFileSync(join(ROOT, "frontend/src/styles.css"), "utf8")
  .split("\r\n").join("\n");

if (PLANT) {
  // The shape this replaced: one content-sized money column.
  const FIX = `.fin-codes.is-manual .fin-code-list li,
.fin-codes.is-manual .fin-code-heads {
  grid-template-columns: auto minmax(0, 1fr) auto 5.5rem 5.5rem;
}`;
  if (!CSS.includes(FIX)) {
    console.log("  the rule this plants against is gone."); process.exit(1);
  }
  CSS = CSS.replace(FIX, `.fin-codes.is-manual .fin-code-list li,
.fin-codes.is-manual .fin-code-heads {
  grid-template-columns: auto minmax(0, 1fr) auto auto auto;
}`);
}

/* Figures of different lengths, which is the whole point: a content-sized
   column lines them up by accident when they are all the same width. */
const LINES = [
  ["AMOXICILLIN 250MG/5ML SUSP 100ML", 2, "7.00", "7.00"],
  ["ETORICOXIB 120MG (PCD) TABS", 1, "1850.25", "1850.25"],
  ["SALBUTAMOL SOLUTION (FARCOLIN) 20ML", 3, "9.75", "120.00"],
  ["AZITHROMYCIN SUSP 200MG/5ML (ZEE) 30ML", 1, "32.00", "0.00"],
];
const row = ([name, qty, ask, paid]) => `
 <li><label class="fin-code-pick"><input type="checkbox" checked></label>
  <span class="fin-code-name">${name}</span>
  <span class="fin-code-qty">×${qty}</span>
  <input class="fin-money-in fin-money-ask" value="${ask}">
  <input class="fin-money-in fin-paid-amount" value="${paid}"></li>`;

const html = `<!doctype html><html><head><meta charset="utf-8"><style>${CSS}</style>
<style>body{margin:0}.modal{max-width:56rem;padding:var(--s6)}</style></head>
<body><div class="modal disp-finish is-pay"><div class="fin-panel fin-codes is-manual">
 <div class="fin-code-heads"><span></span><span>Medicine</span><span></span>
  <span>Price (USD)</span><span>They paid (ZWG)</span></div>
 <ul class="fin-code-list">${LINES.map(row).join("")}</ul>
</div></div></body></html>`;

const f = join(ROOT, "qa", "_two-figures.html");
writeFileSync(f, html, "utf8");
const b = await chromium.launch({ executablePath: "C:/Users/PC/AppData/Local/ms-playwright/chromium_headless_shell-1228/chrome-headless-shell-win64/chrome-headless-shell.exe" });

const faults = [];
for (const width of [900, 1180, 1500]) {
  const p = await b.newPage({ viewport: { width, height: 400 } });
  await p.goto("file:///" + resolve(f).replace(/\\/g, "/"));
  const m = await p.evaluate(() => {
    const rights = (s) => [...document.querySelectorAll(s)]
      .map((e) => Math.round(e.getBoundingClientRect().right));
    const heads = [...document.querySelectorAll(".fin-code-heads > span")]
      .map((e) => Math.round(e.getBoundingClientRect().right));
    return {
      ask: rights(".fin-money-ask"), paid: rights(".fin-paid-amount"),
      headAsk: heads[3], headPaid: heads[4],
      cut: [...document.querySelectorAll(".fin-code-name")]
             .some((e) => e.scrollWidth > e.clientWidth + 1),
      overlap: (() => {
        const a = document.querySelector(".fin-money-ask").getBoundingClientRect();
        const b = document.querySelector(".fin-paid-amount").getBoundingClientRect();
        return Math.round(b.left - a.right);
      })(),
    };
  });
  await p.close();
  const one = (xs) => new Set(xs).size === 1;
  console.log(`  ${width}px  price col ${[...new Set(m.ask)].join("/")}`
    + `  paid col ${[...new Set(m.paid)].join("/")}  gap ${m.overlap}px`);
  if (!one(m.ask)) faults.push(`${width}px: the price column does not line up (${m.ask.join(", ")})`);
  if (!one(m.paid)) faults.push(`${width}px: the paid column does not line up (${m.paid.join(", ")})`);
  if (Math.abs(m.headAsk - m.ask[0]) > 2)
    faults.push(`${width}px: the "Price" heading is ${m.headAsk - m.ask[0]}px off its column`);
  if (Math.abs(m.headPaid - m.paid[0]) > 2)
    faults.push(`${width}px: the "They paid" heading is ${m.headPaid - m.paid[0]}px off its column`);
  if (m.overlap < 4) faults.push(`${width}px: the two money boxes are ${m.overlap}px apart`);
  if (m.cut) faults.push(`${width}px: a medicine name is cut off`);
}
await b.close();
try { unlinkSync(f); } catch {}

if (PLANT) {
  if (faults.length) {
    console.log(`\n  PLANT CAUGHT (${faults.length}):`);
    for (const x of faults.slice(0, 6)) console.log("    -", x);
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
console.log("\n  ok: two money columns, each lining up with itself and its heading.");
