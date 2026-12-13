import { chromium } from "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core/index.mjs";
import { readFileSync, writeFileSync, unlinkSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";
const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const CSS = readFileSync(join(ROOT, "frontend/src/styles.css"), "utf8");
const hits = [
  ["AMOXICILLIN 250MG 1000S (CAPS) CAPSULES", "VAR0030", 1000],
  ["PARACETAMOL 500MG TABS 1000S", "PCD0021", 1000],
  ["CO-CODAMOL 8/500 TABS 100S", "6414", 100],
];
const html = `<!doctype html><html><head><meta charset="utf-8"><style>${CSS}</style>
<style>body{padding:26px;background:#eceef1}.panel{background:#fff;border:1px solid #e3e6ea;border-radius:10px;padding:20px;max-width:860px;margin:0 auto}</style>
</head><body><div class="panel">
<h3 style="margin-top:0">What came off the van</h3>
<div class="rcv-scan"><input value="amox" style="width:100%"></div>
<table class="dt" style="width:100%;margin-top:14px"><thead><tr>
<th class="col-med">Medicine</th><th class="col-code">Code</th><th class="num col-count">Per pack</th>
</tr></thead><tbody>
${hits.map(([n, c, p], i) => `<tr class="rcv-hit${i === 0 ? " on" : ""}">
  <td>${n}</td><td class="mono">${c}</td>
  <td class="num"><b>${p}</b><span class="muted rcv-hit-unit">to a pack</span></td></tr>`).join("")}
</tbody></table>
<div class="rcv-picked">
  <div class="rcv-picked-what">
    <h4>AMOXICILLIN 250MG 1000S (CAPS) CAPSULES</h4>
    <p class="rcv-picked-facts"><b>1000</b> to a pack<span class="rcv-dot">·</span>no schedule recorded<span class="rcv-dot">·</span><span class="mono">VAR0030</span></p>
  </div>
  <button class="btn ghost icon-only rcv-drop" title="Not this one">T</button>
</div>
</div></body></html>`;
const file = join(ROOT, "qa", "_rcv.html");
writeFileSync(file, html, "utf8");
const b = await chromium.launch({ executablePath: "C:/Users/PC/AppData/Local/ms-playwright/chromium_headless_shell-1228/chrome-headless-shell-win64/chrome-headless-shell.exe" });
const p = await b.newPage({ viewport: { width: 940, height: 520 } });
await p.goto("file:///" + file.replace(/\\/g, "/"));
const m = await p.evaluate(() => {
  const r = (s) => document.querySelector(s).getBoundingClientRect();
  const rows = [...document.querySelectorAll(".rcv-hit")].map((e) => Math.round(e.getBoundingClientRect().height));
  const name = r(".rcv-picked h4"), facts = r(".rcv-picked-facts"), bin = r(".rcv-drop");
  const panel = r(".panel");
  return { rows,
    nameLeft: Math.round(name.left), factsLeft: Math.round(facts.left),
    binRight: Math.round(panel.right - bin.right),
    panelPadLeft: Math.round(name.left - panel.left),
    cursorTint: getComputedStyle(document.querySelector(".rcv-hit.on td")).backgroundColor,
    plainTint: getComputedStyle(document.querySelectorAll(".rcv-hit td")[3]).backgroundColor };
});
await p.screenshot({ path: join(ROOT, "qa", "_rcv.png") });
await b.close();
console.log("  result row heights   :", m.rows.join(", "));
console.log("  name left / facts left:", m.nameLeft, "/", m.factsLeft);
console.log("  bin inset from right :", m.binRight, " name inset from left:", m.panelPadLeft);
console.log("  cursor tint / plain  :", m.cursorTint, "/", m.plainTint);
console.log(`\n  rows all one height        : ${new Set(m.rows).size === 1}`);
console.log(`  name and facts share an edge: ${m.nameLeft === m.factsLeft}`);
console.log(`  cursor row is tinted        : ${m.cursorTint !== m.plainTint}`);
try { unlinkSync(file); } catch {}
