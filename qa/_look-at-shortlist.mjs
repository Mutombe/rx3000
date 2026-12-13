import { chromium } from "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core/index.mjs";
import { readFileSync, writeFileSync, unlinkSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";
const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const CSS = readFileSync(join(ROOT, "frontend/src/styles.css"), "utf8");
const html = `<!doctype html><html><head><meta charset="utf-8"><style>${CSS}</style>
<style>body{padding:20px;background:#eceef1}.wl{width:340px;background:#fff;padding:12px;border-radius:10px}</style>
</head><body><div class="wl">
  <div class="wl-head" style="display:flex;align-items:center;gap:6px;margin-bottom:10px">
    <span class="wl-find-wrap"><input class="wl-find" style="flex:1" placeholder="Name, Rx number, medicine">
      <button class="wl-find-go">R</button></span>
    <button class="wl-dots">D</button>
  </div>
  <div class="wl-list" style="display:grid;gap:6px">
    <button class="wl-row" id="wait"><span class="wl-row-top"><b>NYASHA CHIYANGWA</b><span class="wl-wait">4m</span></span>
      <span class="wl-row-mid">ETORICOXIB 120MG, SECNIDAZOLE</span></button>
    <div class="wl-past"><div class="wl-row" id="hist"><button class="wl-past-row" style="background:none;border:0;padding:0">
      <span><b>TAMIRIRAISHE DLAMINI</b></span><span class="muted">12/11</span></button>
      <div class="wl-past-foot"><span class="wl-tag is-claim">CIMAS USD</span>
        <span class="wl-tag is-quiet">5 lines</span><span class="wl-past-spacer"></span>
        <button class="icon-btn is-reverse">R</button></div></div></div>
    <div class="wl-past"><div class="wl-row" id="cash"><button class="wl-past-row" style="background:none;border:0;padding:0">
      <span><b>SHADRECK TIRIPANO</b></span><span class="muted">12/11</span></button>
      <div class="wl-past-foot"><span class="wl-tag">Cash</span>
        <span class="wl-tag is-quiet">3 lines</span><span class="wl-past-spacer"></span>
        <button class="icon-btn is-undo">X</button></div></div></div>
  </div></div></body></html>`;
const file = join(ROOT, "qa", "_wl.html");
writeFileSync(file, html, "utf8");
const b = await chromium.launch({ executablePath: "C:/Users/PC/AppData/Local/ms-playwright/chromium_headless_shell-1228/chrome-headless-shell-win64/chrome-headless-shell.exe" });
const p = await b.newPage({ viewport: { width: 420, height: 420 } });
await p.goto("file:///" + file.replace(/\\/g, "/"));
const m = await p.evaluate(() => {
  const h = (s) => Math.round(document.querySelector(s).getBoundingClientRect().height);
  const box = (s) => { const r = document.querySelector(s).getBoundingClientRect();
    return { h: Math.round(r.height), w: Math.round(r.width), top: Math.round(r.top) }; };
  return { wait: h("#wait"), hist: h("#hist"), cash: h("#cash"),
    find: box(".wl-find-wrap"), dots: box(".wl-dots"),
    dotsBg: getComputedStyle(document.querySelector(".wl-dots")).backgroundColor,
    dotsBorder: getComputedStyle(document.querySelector(".wl-dots")).borderTopWidth,
    rev: box(".icon-btn.is-reverse"), undo: box(".icon-btn.is-undo"),
    ink: getComputedStyle(document.querySelector("#hist .wl-past-row")).color,
    cardBg: getComputedStyle(document.querySelector("#hist")).backgroundColor,
    parts: { row: box("#hist .wl-past-row"), foot: box("#hist .wl-past-foot"),
             tag: box("#hist .wl-tag"),
             pad: getComputedStyle(document.querySelector("#hist")).padding,
             gap: getComputedStyle(document.querySelector("#hist")).rowGap } };
});
await p.screenshot({ path: join(ROOT, "qa", "_wl.png") });
await b.close();
console.log("  card heights  waiting", m.wait, " history", m.hist, " cash", m.cash);
console.log("  search row", m.find.h, "tall at top", m.find.top, " | dots", m.dots.h, "tall at top", m.dots.top);
console.log("  dots background:", m.dotsBg, " border:", m.dotsBorder);
console.log("  reverse icon", m.rev.w + "x" + m.rev.h, " cancel icon", m.undo.w + "x" + m.undo.h);
console.log(`\n  all three cards one height : ${m.wait === m.hist && m.hist === m.cash}`);
console.log(`  dots match the search row  : ${m.dots.h === m.find.h && m.dots.top === m.find.top}`);
console.log(`  the two icons match        : ${m.rev.h === m.undo.h && m.rev.w === m.undo.w}`);
console.log("  row ink:", m.ink, " on card:", m.cardBg);
console.log("  history parts -> row", m.parts.row.h, "foot", m.parts.foot.h,
            "tag", m.parts.tag.h, "padding", m.parts.pad, "gap", m.parts.gap);
try { unlinkSync(file); } catch {}
