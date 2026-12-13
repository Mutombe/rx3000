/** What the Pay & Dispense list looks like when a claim is recorded by hand. */
import { chromium } from "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core/index.mjs";
import { readFileSync, writeFileSync, unlinkSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const CSS = readFileSync(join(ROOT, "frontend/src/styles.css"), "utf8");

const LINES = [
  ["AMOXICILLIN 250MG/5ML SUSP 100ML", "AMOX250", 2, "24.00", "24.00"],
  ["ETORICOXIB 120MG (PCD) TABS", "ETOR120", 1, "18.50", "18.50"],
  ["SALBUTAMOL SOLUTION (FARCOLIN) 20ML", "no code on file", 3, "9.75", "7.20"],
  ["AZITHROMYCIN SUSP 200MG/5ML (ZEE) 30ML", "AZI200", 1, "32.00", "0.00"],
  ["PARACETAMOL 500MG TABS 24S", "PARA500", 1, "4.50", "4.50", true],
];
const row = ([name, code, qty, ask, paid, off]) => `
 <li class="${off ? "is-off" : ""}">
  <label class="fin-code-pick"><input type="checkbox" ${off ? "" : "checked"}></label>
  <span class="fin-code-name"><span class="tone-medicine">${name}</span>
    <small class="fin-code-chip"> ${code}</small></span>
  <span class="fin-code-qty">×${qty}</span>
  <input class="fin-money-in fin-money-ask" value="${ask}" ${off ? "disabled" : ""}>
  <input class="fin-money-in fin-paid-amount" value="${paid}" ${off ? "disabled" : ""}>
 </li>`;

const html = `<!doctype html><html><head><meta charset="utf-8"><style>${CSS}</style>
<style>body{margin:0;background:#eceef1}
.modal{max-width:56rem;margin:24px auto;padding:var(--s6);background:var(--surface);border-radius:10px}</style>
</head><body><div class="modal disp-finish is-pay">
 <div class="fin-panel fin-codes is-manual">
  <h4>What First Mutual Health ZWG paid
    <span class="badge warn">2 still at the asking price</span></h4>
  <div class="fin-code-heads" aria-hidden="true">
   <span></span><span>Medicine</span><span></span>
   <span>Price (USD)</span><span>They paid (ZWG)</span>
  </div>
  <ul class="fin-code-list">${LINES.map(row).join("")}</ul>
 </div></div></body></html>`;

const f = join(ROOT, "qa", "_mc.html");
writeFileSync(f, html, "utf8");
const b = await chromium.launch({ executablePath: "C:/Users/PC/AppData/Local/ms-playwright/chromium_headless_shell-1228/chrome-headless-shell-win64/chrome-headless-shell.exe" });
for (const width of [900, 1180]) {
  const p = await b.newPage({ viewport: { width, height: 340 } });
  await p.goto("file:///" + resolve(f).replace(/\\/g, "/"));
  const m = await p.evaluate(() => {
    const R = (s) => document.querySelector(s).getBoundingClientRect();
    const ask = [...document.querySelectorAll(".fin-money-ask")].map(e => Math.round(e.getBoundingClientRect().right));
    const paid = [...document.querySelectorAll(".fin-paid-amount")].map(e => Math.round(e.getBoundingClientRect().right));
    const names = [...document.querySelectorAll(".fin-code-name")].map(e => ({
      w: Math.round(e.clientWidth), cut: e.scrollWidth > e.clientWidth + 1 }));
    const heads = [...document.querySelectorAll(".fin-code-heads > span")].map(e => Math.round(e.getBoundingClientRect().right));
    return { ask, paid, names, headPrice: heads[3], headPaid: heads[4],
             rowH: Math.round(R(".fin-code-list li").height) };
  });
  console.log(`  ${width}px  row ${m.rowH}px`);
  console.log(`     price column right edges : ${m.ask.join(", ")}   head at ${m.headPrice}`);
  console.log(`     paid  column right edges : ${m.paid.join(", ")}  head at ${m.headPaid}`);
  console.log(`     medicine name widths     : ${m.names.map(n => n.w + (n.cut ? "(cut)" : "")).join(", ")}`);
  await p.screenshot({ path: join(ROOT, `qa/_mc-${width}.png`) });
  await p.close();
}
await b.close();
unlinkSync(f);
