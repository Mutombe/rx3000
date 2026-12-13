/** Does a history card fit its own contents inside the rail? */
import { chromium } from "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core/index.mjs";
import { readFileSync, writeFileSync, unlinkSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const CSS = readFileSync(join(ROOT, "frontend/src/styles.css"), "utf8");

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
    <button type="button" class="icon-btn is-reverse"><svg width="13" height="13"><circle cx="6" cy="6" r="5" fill="currentColor"/></svg></button>
  </div>
</div>`;

const ROWS = [
  ["MERCY NLEYA", "13/12/2026", "CELECOXIB (CELOFEN) 200MG CAPSULES 100S 200M…", "RX261200217", "CIMAS"],
  ["LINDIWE NLEYA", "13/12/2026", "GOLDGESIC 320/8/150/32MG TABS 1000`S 32MG, PRE…", "RX261200216", "FMH ZWG"],
  ["LINTLE HOVE", "13/12/2026", "METRONIDAZOLE 400MG TABS 1000S 400MG, AMOXY…", "RX261200215", "Cash"],
  ["JARETH NYAMWENA", "13/12/2026", "METOCLOPRAMIDE SYRUP 100ML 100ML", "RX261200214", "PSMAS"],
  ["MAHEZI ENERST", "13/12/2026", "LEVOFLOXACIN 500MG TABS 100S 500MG", "RX261200212", "Cash"],
];

const html = `<!doctype html><html><head><meta charset="utf-8"><style>${CSS}</style>
<style>body{margin:0;background:#eceef1}
.rail{width:340px;height:560px;display:flex;flex-direction:column;margin:12px}</style>
</head><body><div class="rail"><div class="wl-list wl-past">
${Array.from({length: 12}, (_, i) => card(...ROWS[i % ROWS.length])).join("")}
</div></div></body></html>`;

const f = join(ROOT, "qa", "_crush.html");
writeFileSync(f, html, "utf8");
const b = await chromium.launch({ executablePath: "C:/Users/PC/AppData/Local/ms-playwright/chromium_headless_shell-1228/chrome-headless-shell-win64/chrome-headless-shell.exe" });
const p = await b.newPage({ viewport: { width: 380, height: 600 } });
await p.goto("file:///" + resolve(f).replace(/\\/g, "/"));
const m = await p.evaluate(() => [...document.querySelectorAll(".wl-row")].map((el) => {
  const r = el.getBoundingClientRect();
  const foot = el.querySelector(".wl-past-foot").getBoundingClientRect();
  const cs = getComputedStyle(el);
  return {
    card: Math.round(r.height), needs: el.scrollHeight,
    shrink: cs.flexShrink, justify: cs.justifyContent,
    footBottom: Math.round(foot.bottom - r.bottom),
    footVisible: foot.bottom <= r.bottom + 0.5 && foot.top >= r.top - 0.5,
  };
}));
console.log(`  flex-shrink ${m[0].shrink}   justify-content ${m[0].justify}`);
for (const [i, x] of m.entries())
  console.log(`  card ${i + 1}: ${x.card}px tall, content needs ${x.needs}px`
    + `  foot ends ${x.footBottom > 0 ? x.footBottom + "px BELOW the card" : "inside"}`
    + `  ${x.footVisible ? "" : "<- CLIPPED"}`);
await p.screenshot({ path: join(ROOT, "qa/_crush.png") });
await b.close();
unlinkSync(f);
