/**
 * A CARD IN THE RAIL IS NEVER SQUEEZED SMALLER THAN WHAT IS IN IT.
 *
 * `.wl-list` is `display: flex; flex-direction: column`, so every card in it
 * is a flex item - and a flex item's default `flex-shrink: 1` means the
 * browser's answer to "this list is too tall" is to squash the cards, not to
 * scroll. With a dozen scripts on the rail every history card was crushed
 * from the 76px its contents need to the 56px floor, and the foot - the
 * medical-aid badge and the reverse / not-dispensed control - ended 21px
 * BELOW the card that was supposed to contain it. `justify-content: center`
 * then split the overflow top and bottom, which is why a sliver of an amber
 * badge peeked out under every card and nothing else of the foot was there.
 *
 * WHY FIVE CARDS WAS NOT ENOUGH TO SEE IT. A short list fits, nothing
 * shrinks, and every measurement comes back correct. The fault only exists
 * once the list overflows, which is the ordinary case on a working counter
 * and never the case in a hand-made fixture of two or three rows. So this
 * fills the rail past its height on purpose.
 *
 *   node qa/a-history-card-fits-its-own-contents.mjs [--plant]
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
  const FIX = ".wl-list > .wl-row, .wl .wl-row { flex: 0 0 auto; }";
  if (!CSS.includes(FIX)) {
    console.log("  the rule this plants against is gone."); process.exit(1);
  }
  CSS = CSS.replace(FIX, "");
}

/* The component's own markup, read off DispensaryWorklist.tsx. */
const card = (who, when, meds, rx, scheme) => `
<div class="wl-row wl-past-row">
  <button type="button" class="wl-past-open">
    <span class="wl-past-what ent-person">${who}</span>
    <span class="wl-past-when">${when}</span>
    <span class="wl-past-who ent-medicine">${meds}</span>
    <span class="wl-past-rx">${rx}</span>
  </button>
  <div class="wl-past-foot">
    <span class="wl-tag is-claim">${scheme}</span>
    <span class="wl-tag is-quiet">3 lines</span>
    <span class="wl-past-spacer"></span>
    <button type="button" class="wl-past-deliver"><svg width="13" height="13"><circle cx="6" cy="6" r="5" fill="currentColor"/></svg><span>Delivery</span></button>
    <button type="button" class="icon-btn is-reverse"><svg width="13" height="13"><circle cx="6" cy="6" r="5" fill="currentColor"/></svg></button>
  </div>
</div>`;

const ROWS = [
  ["MERCY NLEYA", "13/12/2026", "CELECOXIB (CELOFEN) 200MG CAPSULES 100S 200M…", "RX261200217", "CIMAS"],
  ["LINDIWE NLEYA", "13/12/2026", "GOLDGESIC 320/8/150/32MG TABS 1000`S 32MG, PRE…", "RX261200216", "FMH ZWG"],
  ["LINTLE HOVE", "13/12/2026", "METRONIDAZOLE 400MG TABS 1000S 400MG, AMOXY…", "RX261200215", "Cash"],
  ["JARETH NYAMWENA", "13/12/2026", "METOCLOPRAMIDE SYRUP 100ML 100ML", "RX261200214", "PSMAS"],
];

const html = `<!doctype html><html><head><meta charset="utf-8"><style>${CSS}</style>
<style>body{margin:0}
.rail{width:340px;height:560px;display:flex;flex-direction:column;margin:12px}</style>
</head><body><div class="rail"><div class="wl-list wl-past">
${Array.from({ length: 12 }, (_, i) => card(...ROWS[i % ROWS.length])).join("")}
</div></div></body></html>`;

const f = join(ROOT, "qa", "_fits.html");
writeFileSync(f, html, "utf8");
const b = await chromium.launch({ executablePath: "C:/Users/PC/AppData/Local/ms-playwright/chromium_headless_shell-1228/chrome-headless-shell-win64/chrome-headless-shell.exe" });
const p = await b.newPage({ viewport: { width: 380, height: 600 } });
await p.goto("file:///" + resolve(f).replace(/\\/g, "/"));
const cards = await p.evaluate(() => [...document.querySelectorAll(".wl-row")].map((el, i) => {
  const r = el.getBoundingClientRect();
  const foot = el.querySelector(".wl-past-foot").getBoundingClientRect();
  const icon = el.querySelector(".icon-btn").getBoundingClientRect();
  const chip = el.querySelector(".wl-past-deliver");
  const chipBox = chip ? chip.getBoundingClientRect() : null;
  return {
    n: i + 1, card: Math.round(r.height), needs: el.scrollHeight,
    below: Math.round(foot.bottom - r.bottom),
    iconBelow: Math.round(icon.bottom - r.bottom),
    chipBelow: chipBox ? Math.round(chipBox.bottom - r.bottom) : 0,
    chipH: chipBox ? Math.round(chipBox.height) : 0,
    scrolls: el.closest(".wl-list").scrollHeight > el.closest(".wl-list").clientHeight,
  };
}));
await p.screenshot({ path: join(ROOT, "qa/_fits.png") });
await b.close();
try { unlinkSync(f); } catch {}

const faults = [];
if (!cards[0].scrolls)
  faults.push("the rail is not overflowing, so this guard is not testing the "
            + "case the fault lives in");
for (const c of cards) {
  if (c.card < c.needs)
    faults.push(`card ${c.n} is ${c.card}px tall and its contents need ${c.needs}px`);
  if (c.below > 0)
    faults.push(`card ${c.n}: the foot ends ${c.below}px below the card`);
  if (c.chipBelow > 0)
    faults.push(`card ${c.n}: the Delivery chip is ${c.chipBelow}px below the card`);
  if (c.chipH > 20)
    faults.push(`card ${c.n}: the Delivery chip is ${c.chipH}px tall, so it sets `
              + "the foot's height and every card in the rail grows to suit a "
              + "control most of them do not have");
  if (c.iconBelow > 0)
    faults.push(`card ${c.n}: the reverse / not-dispensed control is ${c.iconBelow}px `
              + "below the card, so it cannot be seen or pressed");
}
console.log(`  ${cards.length} cards, rail ${cards[0].scrolls ? "overflowing" : "NOT overflowing"}`
          + `, each ${cards[0].card}px tall against ${cards[0].needs}px of content`);

if (PLANT) {
  if (faults.length) {
    console.log(`\n  PLANT CAUGHT (${faults.length}):`);
    for (const x of faults.slice(0, 5)) console.log("    -", x);
    process.exit(0);
  }
  console.log("\n  PLANT NOT CAUGHT - this guard does not check what it claims.");
  process.exit(1);
}
if (faults.length) {
  console.log(`\n  ${faults.length} fault(s):`);
  for (const x of faults.slice(0, 8)) console.log("    -", x);
  process.exit(1);
}
console.log("\n  ok: every card holds its own contents, foot and controls included.");
