import { chromium } from "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core/index.mjs";
import { readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";
const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const CSS = readFileSync(join(ROOT, "frontend/src/styles.css"), "utf8");
const drugs = [
  ["ADCO-DOL TABS 100S", "DAT0002", "none held", "no entries"],
  ["CO-CODAMOL 8/500 (CAPS) TABS 1000S", "VAR0305", "14,064 held", "1 entry, 25 Nov 2026"],
  ["GOLDGESIC 320/8/150/32MG TABS 1000`S", "127001", "7,491 held", "10 entries, 26 Nov 2026"],
  ["MORPHINE 10MG TABS 56S", "11531", "none held", "no entries"],
  ["ADCODOL", "no code", "19 held", "2 entries, 20 Nov 2026"],
  ["CONCERTA 18MG TABS 30S", "SAV011", "none held", "no entries"],
];
const card = (n, c, h, e) => `
<div class="reg-drug">
  <button class="reg-drug-open"><span class="reg-drug-name ent-medicine">${n}</span></button>
  <span class="reg-drug-meta">
    <span class="reg-drug-code">${c}</span><span class="reg-dot">·</span>
    <span class="reg-drug-held${h === "none held" ? " none" : ""}">${h}</span>
    <span class="reg-dot">·</span><span class="reg-drug-said">${e}</span>
  </span>
  <span class="reg-drug-controls">
    <label class="reg-drug-tick"><input type="checkbox"></label>
    <span class="reg-drug-get"><button class="btn ghost small icon-only">v</button></span>
  </span>
</div>`;
const html = `<!doctype html><html><head><meta charset="utf-8"><style>${CSS}</style>
<style>body{padding:24px;background:#f6f7f9}</style></head>
<body><div class="reg-drugs">${drugs.map((d) => card(...d)).join("")}</div></body></html>`;
const page = join(ROOT, "qa", "_card.html");
writeFileSync(page, html, "utf8");
const browser = await chromium.launch({
  executablePath: "C:/Users/PC/AppData/Local/ms-playwright/chromium_headless_shell-1228/chrome-headless-shell-win64/chrome-headless-shell.exe",
});
const p = await browser.newPage({ viewport: { width: 1280, height: 520 } });
await p.goto("file:///" + page.replace(/\\/g, "/"));
const edges = await p.evaluate(() => [...document.querySelectorAll(".reg-drug")].map((c) => {
  const box = c.getBoundingClientRect();
  const name = c.querySelector(".reg-drug-name").getBoundingClientRect();
  const meta = c.querySelector(".reg-drug-meta").getBoundingClientRect();
  return { card: Math.round(box.left), name: Math.round(name.left),
           meta: Math.round(meta.left), height: Math.round(box.height),
           metaLines: Math.round(meta.height) };
}));
await p.screenshot({ path: join(ROOT, "qa", "_card.png") });
await browser.close();
console.log("  card-left  name-left  meta-left   height  metaH");
for (const e of edges) {
  const ok = e.name === e.meta ? "" : "   <- NAME AND META DISAGREE";
  console.log(`  ${String(e.card).padStart(9)} ${String(e.name).padStart(10)} `
    + `${String(e.meta).padStart(10)} ${String(e.height).padStart(8)} `
    + `${String(e.metaLines).padStart(6)}${ok}`);
}
const heights = new Set(edges.map((e) => e.height));
console.log(`\n  distinct card heights: ${heights.size} (${[...heights].join(", ")})`);
console.log(`  name starts at the meta's edge on all cards: `
  + `${edges.every((e) => e.name === e.meta)}`);
