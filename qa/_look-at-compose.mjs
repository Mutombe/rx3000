import { chromium } from "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core/index.mjs";
import { readFileSync, writeFileSync, unlinkSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";
const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const CSS = readFileSync(join(ROOT, "frontend/src/styles.css"), "utf8");
const html = `<!doctype html><html><head><meta charset="utf-8"><style>${CSS}</style>
<style>body{padding:28px;background:#eceef1}.modal{position:static;max-width:34rem;margin:0 auto}</style>
</head><body>
<div class="modal"><h2>Compose message</h2>
<form class="compose">
  <div class="field"><label>Patients</label>
    <button type="button" class="compose-door">
      <span class="compose-who"><b>14</b> patients
        <span class="muted compose-names">Tendai Moyo, Rudo Chikafu, Farai Nyoni and 11 more</span></span>
      <span class="compose-door-go">Change</span></button>
  </div>
  <div class="field"><label>Channels</label>
    <div class="chip-set">
      <button class="chip chip--whatsapp on">WhatsApp</button>
      <button class="chip chip--sms on">SMS</button>
      <button class="chip chip--email">Email</button>
      <button class="btn ghost small chip-set-all">All three</button>
    </div></div>
  <div class="field"><label>Message</label><textarea rows="5"></textarea></div>
  <div class="modal-actions compose-actions">
    <span class="compose-sum"><b>28</b> messages — 14 × 2 channels</span>
    <button type="button" class="btn ghost">Cancel</button>
    <button type="submit" class="btn primary">Send now</button>
  </div>
</form></div></body></html>`;
const page = join(ROOT, "qa", "_compose.html");
writeFileSync(page, html, "utf8");
const b = await chromium.launch({ executablePath: "C:/Users/PC/AppData/Local/ms-playwright/chromium_headless_shell-1228/chrome-headless-shell-win64/chrome-headless-shell.exe" });
const p = await b.newPage({ viewport: { width: 760, height: 640 } });
await p.goto("file:///" + page.replace(/\\/g, "/"));
const m = await p.evaluate(() => {
  const L = (s) => Math.round(document.querySelector(s).getBoundingClientRect().left);
  const W = (s) => Math.round(document.querySelector(s).getBoundingClientRect().width);
  const labels = [...document.querySelectorAll(".compose .field > label")].map((e) => Math.round(e.getBoundingClientRect().left));
  const controls = [".compose-door", ".chip-set", ".compose textarea"].map(L);
  const widths = [".compose-door", ".compose textarea"].map(W);
  const chips = [...document.querySelectorAll(".chip")].map((e) => Math.round(e.getBoundingClientRect().height));
  return { labels, controls, widths, chips,
           chipOnColour: getComputedStyle(document.querySelector(".chip--whatsapp.on")).backgroundColor,
           chipOffColour: getComputedStyle(document.querySelector(".chip--email")).backgroundColor };
});
await p.screenshot({ path: join(ROOT, "qa", "_compose.png") });
await b.close();
console.log("  label left edges  :", m.labels.join(", "));
console.log("  control left edges:", m.controls.join(", "));
console.log("  control widths    :", m.widths.join(", "));
console.log("  chip heights      :", m.chips.join(", "));
console.log("  chip on / off     :", m.chipOnColour, "/", m.chipOffColour);
const same = (a) => new Set(a).size === 1;
console.log(`\n  every label on one edge : ${same(m.labels)}`);
console.log(`  every control on one edge: ${same(m.controls)}`);
console.log(`  controls the same width : ${same(m.widths)}`);
console.log(`  chips the same height   : ${same(m.chips)}`);
try { unlinkSync(page); } catch {}
