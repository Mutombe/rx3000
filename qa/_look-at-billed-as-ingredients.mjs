/** What a line billed as its ingredients actually looks like on the table. */
import { chromium } from "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core/index.mjs";
import { readFileSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const CSS = readFileSync(join(ROOT, "frontend/src/styles.css"), "utf8");

const X = `<svg width="13" height="13" viewBox="0 0 16 16"><path d="M3 3l10 10M13 3L3 13" stroke="currentColor" stroke-width="2" fill="none"/></svg>`;
const ICON = (n) => `<svg width="16" height="16" viewBox="0 0 16 16"><circle cx="8" cy="8" r="${n}" stroke="currentColor" stroke-width="1.6" fill="none"/></svg>`;

/* Read off Dispense.tsx: the row, then the ingredients under it. */
const row = (name, qty, sig, money, parts, open) => `
<div class="rx-item${open ? " is-open" : ""}">
  <div class="rx-item-head">
    <span class="rx-item-name tone-medicine"><span class="cell-text">${name}</span></span>
    <span class="rx-item-qty">${qty}</span>
    <span class="rx-item-sig">${sig}</span>
    <span class="rx-item-dx">I10</span>
    <span class="rx-item-rpt">0</span>
    <span class="rx-item-days">30</span>
    <span class="rx-item-auto"></span>
    <span class="rx-item-money">${money}</span>
    <span class="rx-item-margin">24%</span>
    <span class="rx-item-actions">
      <button type="button" class="rx-icon chk-idle">${ICON(6)}</button>
      <button type="button" class="rx-icon${parts.length ? " is-split" : ""}">${ICON(5)}</button>
      <button type="button" class="rx-icon">${ICON(4)}</button>
      <button type="button" class="rx-icon is-remove">${X}</button>
    </span>
  </div>
  ${parts.length || open === "parts" ? `
  <div class="rx-parts">
    <div class="rx-parts-head">
      <span>Billed to the aid as<span class="rx-parts-why">${ICON(6)}</span></span>
      <span class="rx-parts-h">Qty</span>
      <span class="rx-parts-h rx-parts-total">Share of ${money}</span>
    </div>
    <ul class="rx-parts-list">
      ${parts.map((p) => `<li>
        <span class="rx-parts-name tone-medicine">${p[0]}</span>
        <input class="rx-parts-qty" type="number" value="${p[1]}">
        <input class="rx-parts-amt" type="number" value="${p[2]}">
        <button type="button" class="rx-icon is-remove">${X}</button>
      </li>`).join("")}
    </ul>
    ${open === "parts" ? `<button type="button" class="rx-parts-add">+ <span>${parts.length ? "Another ingredient" : "Add an ingredient"}</span></button>` : ""}
    ${parts.length === 1 ? `<p class="rx-parts-note">One ingredient on its own bills the whole line under that one code. Add the other, or take it off to bill AMLOTEL as itself.</p>` : ""}
  </div>` : ""}
</div>`;

const html = `<!doctype html><html><head><meta charset="utf-8"><style>${CSS}</style>
<style>body{margin:0;background:var(--bg,#eceef1);padding:16px}
.disp-grid{background:var(--surface,#fff);border-radius:8px;padding:8px 12px}</style>
</head><body class="disp-dense"><div class="disp-grid">
  <div class="rx-item-head rx-item-cols">
    <span>Medicine</span><span>Qty</span><span>Directions</span><span>Dx</span>
    <span>Rpt</span><span>Days</span><span></span><span>Price</span>
    <span>Margin</span><span></span>
  </div>
  ${row("AMOXICILLIN 500MG CAPS", "21", "One three times a day", "8.40", [], false)}
  ${row("AMLOTEL AMLODIPINE/TELMISARTAN 5/40MG", "30", "One at night", "33.33",
        [["AMLODIPINE 5MG", 30, 12], ["TELMISARTAN 40MG", 30, 24]], "parts")}
  ${row("METFORMIN 850MG TABS", "60", "One twice a day", "11.00", [], false)}
  ${row("CO-DIOVAN 160/12.5MG", "28", "One in the morning", "46.20",
        [["VALSARTAN 160MG", 28, 30]], false)}
  ${row("PARACETAMOL 500MG", "20", "Two when needed", "2.10", [], false)}
</div></body></html>`;

const f = join(ROOT, "qa", "_parts.html");
writeFileSync(f, html, "utf8");
const b = await chromium.launch({ executablePath: "C:/Users/PC/AppData/Local/ms-playwright/chromium_headless_shell-1228/chrome-headless-shell-win64/chrome-headless-shell.exe" });
const p = await b.newPage({ viewport: { width: 1180, height: 700 } });
await p.goto("file:///" + resolve(f).replace(/\\/g, "/"));
const shot = join(ROOT, "qa", "_parts.png");
await p.screenshot({ path: shot, fullPage: true });
const m = await p.evaluate(() => {
  const r = (el) => el ? el.getBoundingClientRect() : null;
  const parts = document.querySelector(".rx-parts");
  const name = document.querySelectorAll(".rx-item-name")[1];
  const li = [...document.querySelectorAll(".rx-parts-list > li")];
  return {
    partsLeft: Math.round(r(parts).left),
    nameLeft: Math.round(r(name).left),
    rowHeights: li.map((x) => Math.round(r(x).height)),
    amtRights: li.map((x) => Math.round(r(x.querySelector(".rx-parts-amt")).right)),
    qtyRights: li.map((x) => Math.round(r(x.querySelector(".rx-parts-qty")).right)),
    totalRight: Math.round(r(document.querySelector(".rx-parts-total")).right),
    partsRight: Math.round(r(parts).right),
  };
});
console.log(JSON.stringify(m, null, 1));
console.log("shot:", shot);
await b.close();
