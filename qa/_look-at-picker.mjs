import { chromium } from "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core/index.mjs";
import { readFileSync, writeFileSync, unlinkSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";
const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const CSS = readFileSync(join(ROOT, "frontend/src/styles.css"), "utf8");
const VIEWS = ["Everyone", "On repeat", "Owing", "No contact"];
const rows = [["Tendai Mushonga","0772 114 220"],["Rudo Chikafu","rudo@example.com"],
              ["Blessing Ncube","no phone or email on file"],["Farai Moyo","0712 908 551"]];
const html = `<!doctype html><html><head><meta charset="utf-8"><style>${CSS}</style></head>
<body><div class="modal-backdrop"><div class="modal modal-full pick-patients">
<h2>Choose patients</h2>
<div class="toolbar pick-patients-bar">
 <input type="search" class="filter-search" placeholder="Name, phone, membership or code">
 <span class="view-strip pick-patients-views">
  ${VIEWS.map((v,i)=>`<button class="view-chip${i===0?" on":""}">${v}</button>`).join("")}
 </span>
</div>
<div class="pick-patients-list"><table class="table pick-patients-table">
<thead><tr><th class="pick-tick"><input type="checkbox"></th><th>Patient</th><th>Contact</th></tr></thead>
<tbody>${rows.map(([n,c])=>`<tr><td class="pick-tick"><input type="checkbox"></td><td>${n}</td><td class="muted">${c}</td></tr>`).join("")}</tbody>
</table></div>
<div class="modal-foot pick-patients-actions"><span class="pick-patients-count">2 chosen</span>
<button class="btn ghost">Cancel</button><button class="btn primary">Use these</button></div>
</div></div></body></html>`;
const f = join(ROOT, "qa", "_pick.html");
writeFileSync(f, html, "utf8");
const b = await chromium.launch({ executablePath: "C:/Users/PC/AppData/Local/ms-playwright/chromium_headless_shell-1228/chrome-headless-shell-win64/chrome-headless-shell.exe" });
const p = await b.newPage({ viewport: { width: 1280, height: 700 } });
await p.goto("file:///" + f.replace(/\\/g, "/"));
const m = await p.evaluate(() => {
  const R = (s) => document.querySelector(s).getBoundingClientRect();
  const bar = R(".pick-patients-bar"), find = R(".filter-search"),
        views = R(".pick-patients-views"), input = R(".filter-search"),
        modal = R(".pick-patients");
  const chips = [...document.querySelectorAll(".view-chip")].map((c) => {
    const r = c.getBoundingClientRect();
    return { t: Math.round(r.top), l: Math.round(r.left), w: Math.round(r.width) };
  });
  return { modalW: Math.round(modal.width), barH: Math.round(bar.height),
           findTop: Math.round(find.top), findW: Math.round(find.width),
           viewsTop: Math.round(views.top), viewsW: Math.round(views.width),
           inputW: Math.round(input.width),
           overlap: Math.round(find.right - views.left),
           chipRows: [...new Set(chips.map((c) => c.t))].length, chips };
});
await p.screenshot({ path: join(ROOT, "qa", "_pick.png"), fullPage: true });
await b.close();
for (const [k, v] of Object.entries(m)) console.log(`  ${k.padEnd(10)}:`, JSON.stringify(v));
try { unlinkSync(f); } catch {}
