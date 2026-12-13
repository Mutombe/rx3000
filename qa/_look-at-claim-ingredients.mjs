/** What the claim dialog shows for a line billed as its ingredients. */
import { chromium } from "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core/index.mjs";
import { readFileSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const CSS = readFileSync(join(ROOT, "frontend/src/styles.css"), "utf8");
const X = `<svg width="13" height="13" viewBox="0 0 16 16"><path d="M3 3l10 10M13 3L3 13" stroke="currentColor" stroke-width="2" fill="none"/></svg>`;

/* Read off Dispense.tsx: a claim line, then what it is sent as. */
const line = (name, code, qty, ask, paid, parts) => `
<li class="${parts.length ? "is-viaparts" : ""}">
  <label class="fin-code-pick"><input type="checkbox" checked></label>
  ${parts.length
    /* A SPLIT LINE HAS NO CODE FIELD OF ITS OWN, and this harness drew one
       anyway - an empty input box on the very row whose point is that it has
       no code. So it showed a tidy gap where the screen showed an empty box,
       and it would have agreed with any fix made to the gap. Read off
       Dispense.tsx, which renders `fin-code-viaparts` on that branch. */
    ? ``
    : `<span class="sc-field is-compact"><input class="sc-input" value="${code}" size="8"></span>`}
  <span class="fin-code-name"><span class="tone-medicine">${name}</span></span>
  <span class="fin-code-qty">×${qty}</span>
  <span class="fin-code-money">${ask}</span>
</li>
${parts.length ? `<li class="fin-code-parts">
  <span class="fin-parts-say">Sent to CIMAS as</span>
  <ul>
    ${parts.map((p) => `<li>
      <span class="sc-field is-compact"><input class="sc-input" value="${p[1]}" size="8"></span>
      <span class="fin-parts-name tone-medicine">${p[0]}</span>
      <span class="fin-parts-qty">×${p[2]}</span>
    </li>`).join("")}
  </ul>
</li>` : ""}`;

const html = `<!doctype html><html><head><meta charset="utf-8"><style>${CSS}</style>
<style>body{margin:0;background:var(--bg,#eceef1);padding:20px}
.wrap{width:560px;background:var(--surface,#fff);border-radius:10px;padding:16px}</style>
</head><body><div class="wrap"><div class="fin-codes">
  <div class="fin-code-heads" aria-hidden="true"><span></span><span></span><span></span><span></span><span>Amount</span></div>
  <ul class="fin-code-list">
    ${line("AMOXICILLIN 500MG CAPS", "711234", 21, "8.40", "", [])}
    ${line("AMLOTEL 5/40MG", "", 30, "33.33", "",
           [["AMLODIPINE 5MG", "700111", 30, "11.11"],
            ["TELMISARTAN 40MG", "700222", 30, "22.22"]])}
    ${line("METFORMIN 850MG TABS", "713000", 60, "11.00", "", [])}
  </ul>
</div></div></body></html>`;

const f = join(ROOT, "qa", "_claimparts.html");
writeFileSync(f, html, "utf8");
const b = await chromium.launch({ executablePath: "C:/Users/PC/AppData/Local/ms-playwright/chromium_headless_shell-1228/chrome-headless-shell-win64/chrome-headless-shell.exe" });
const p = await b.newPage({ viewport: { width: 620, height: 420 } });
await p.goto("file:///" + resolve(f).replace(/\\/g, "/"));
const shot = join(ROOT, "qa", "_claimparts.png");
await p.screenshot({ path: shot, fullPage: true });
console.log(JSON.stringify(await p.evaluate(() => {
  const r = (e) => e.getBoundingClientRect();
  const nest = document.querySelector(".fin-code-parts");
  const own = [...document.querySelectorAll(".fin-code-list > li:not(.fin-code-parts)")];
  return {
    nestedLeft: Math.round(r(nest).left),
    lineLeft: Math.round(r(own[0]).left),
    nestedRowHeights: [...document.querySelectorAll(".fin-code-parts > ul > li")].map((e) => Math.round(r(e).height)),
    nameLefts: [...document.querySelectorAll(".fin-parts-name")].map((e) => Math.round(r(e).left)),
  };
}), null, 1));
console.log("shot:", shot);
await b.close();
