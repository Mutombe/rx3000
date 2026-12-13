import { chromium } from "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core/index.mjs";
import { readFileSync, writeFileSync, unlinkSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";
const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const CSS = readFileSync(join(ROOT, "frontend/src/styles.css"), "utf8");

const shell = (body) => `<!doctype html><html><head><meta charset="utf-8">
<style>${CSS}</style>
<style>body{background:var(--bg,#eceef1);padding:0;margin:0}
.page{max-width:1100px;margin:0 auto;padding:24px}</style>
</head><body>${body}</body></html>`;

/* ---- the "Send stock to another branch" page, as it stands ------------- */
const NEW = shell(`<div class="page">
 <div class="page-head"><div><h1>Send stock to another branch</h1></div>
   <button class="btn ghost">Branches</button></div>

 <div class="card tn-form">
  <div class="form-row">
   <div class="field"><label>From</label>
     <p class="tn-is">Chinamano<span class="muted small"> &mdash; where you work, so it is where the stock leaves from</span></p>
   </div>
   <div class="field"><label>To</label>
     <button class="sel-trigger" type="button"><span>Choose…</span></button>
   </div>
  </div>
  <div class="field"><label>Add a product</label>
   <input placeholder="Search by name or stock code">
  </div>
 </div>

 <div class="card">
  <table class="dt tn-lines"><thead><tr><th class="col-code">Stock code</th><th>Description</th>
   <th class="num col-count">Quantity</th><th class="col-bin"></th></tr></thead><tbody>
   <tr><td class="mono">VAR0030</td><td><span class="tone-medicine">AMOXICILLIN 250MG CAPSULES 1000S</span></td>
    <td class="num"><input class="count-input" value="40"></td>
    <td class="num"><button class="icon-btn is-danger">T</button></td></tr>
   <tr><td class="mono">no code on file</td><td><span class="tone-medicine">PARACETAMOL 500MG TABLETS 1000S</span></td>
    <td class="num"><input class="count-input" value="12"></td>
    <td class="num"><button class="icon-btn is-danger">T</button></td></tr>
  </tbody></table>
 </div>

 <div class="card tn-form">
  <h2>Who is carrying it</h2>
  <div class="form-row three">
   <div class="field"><label>Station no</label><input></div>
   <div class="field"><label>Driver name</label><input></div>
   <div class="field"><label>Vehicle registration</label><input></div>
  </div>
  <div class="field"><label>Anything to note</label><input placeholder="e.g. sent with the Friday driver"></div>
 </div>

 <div class="card sheet-foot">
  <p class="muted">2 lines leaving now. Nobody can count it in until it has been sent.</p>
  <button class="btn primary">Send it</button>
 </div>
</div>`);

/* ---- the feed ---------------------------------------------------------- */
const note = (ref, standing, when, lines, btns, tone, word) => `<div class="card feed-note">
 <div class="feed-note-head">
   <div class="feed-note-who"><a class="mono">${ref}</a><span class="badge ${tone}">${word}</span></div>
   <div class="feed-note-when">${when}</div></div>
 <p class="feed-note-standing">${standing}</p>
 <ul class="feed-note-lines">${lines.map(([a,b,off])=>`<li class="${off?"is-off":""}"><span class="feed-line-what">${a}</span><span class="feed-line-count mono">${b}</span>${off?`<span class="feed-line-off">these two disagree</span>`:""}</li>`).join("")}</ul>
 <div class="btn-row">${btns}</div></div>`;

const FEED = shell(`<div class="page">
 <div class="page-head"><div><h1>Stock between branches</h1></div>
  <a class="btn primary">Send stock to a branch</a></div>
 <div class="page-tabs"><button class="on">Coming to us</button><button>Going out</button></div>
 ${note("IBT-000412","On its way from Central Ave. Count it in when it arrives.","Sent 11 Dec 2026",
   [["AMOXICILLIN 250MG CAPSULES 1000S","40 sent"],["PARACETAMOL 500MG TABLETS 1000S","12 sent"]],
   `<a class="btn sm primary">Count it in</a><button class="btn sm ghost">IBT note</button>`,"waiting","To count in")}
 ${note("IBT-000408","Counted, and some of it does not match what was sent.","Counted 9 Dec 2026",
   [["CO-CODAMOL 8/500 TABS 100S","20 sent, 18 counted",true]],
   `<a class="btn sm ghost">Where the counts disagree</a><button class="btn sm ghost">IBT note</button><button class="btn sm ghost">Receipt</button></div><p class="muted small feed-note-aside">The signed sheet is on file.</p><div class="btn-row">`,"danger","Counts disagree")}
</div>`);

const b = await chromium.launch({ executablePath: "C:/Users/PC/AppData/Local/ms-playwright/chromium_headless_shell-1228/chrome-headless-shell-win64/chrome-headless-shell.exe" });
for (const [name, html, h, W] of [["new", NEW, 1180, 1180], ["feed", FEED, 780, 1180], ["new-narrow", NEW, 1180, 900], ["feed-narrow", FEED, 820, 900], ["feed-wide", FEED, 780, 1500]]) {
  const f = join(ROOT, "qa", `_tn_${name}.html`);
  writeFileSync(f, html, "utf8");
  const p = await b.newPage({ viewport: { width: W, height: h } });
  await p.goto("file:///" + f.replace(/\\/g, "/"));
  const m = await p.evaluate(() => {
    const R = (e) => e.getBoundingClientRect();
    const cards = [...document.querySelectorAll(".card")];
    const inner = cards.map((c) => {
      const kid = c.firstElementChild;
      return kid ? Math.round(R(kid).left - R(c).left) : null;
    });
    const labels = [...document.querySelectorAll("label")].map((l) => Math.round(R(l).left));
    const ctrl = [...document.querySelectorAll("input,.sel-trigger,.tn-is")]
      .map((e) => (e.className || e.tagName) + "=" + Math.round(R(e).height));
    const fields = [...document.querySelectorAll(".form-row")].map(
      (r) => [...r.children].length);
    return { cardLefts: cards.map((c) => Math.round(R(c).left)),
             innerPadLeft: inner, labelLefts: [...new Set(labels)],
             controlHeights: [...new Set(ctrl)], fieldsPerRow: fields,
             cardWidths: [...new Set(cards.map((c) => Math.round(R(c).width)))],
             leftEdges: [...document.querySelectorAll(".feed-note")].map((n) => ({
               ref: Math.round(R(n.querySelector(".mono")).left),
               say: n.querySelector(".feed-note-standing") ? Math.round(R(n.querySelector(".feed-note-standing")).left) : null,
               line: Math.round(R(n.querySelector(".feed-line-what")).left),
               btn: Math.round(R(n.querySelector(".btn-row > *")).left),
             })),
             countGap: [...document.querySelectorAll(".feed-note-lines > li")].map((li) => {
               const w = R(li.querySelector(".feed-line-what")), c = R(li.querySelector(".feed-line-count"));
               return Math.round(c.left - w.left); }) };
  });
  await p.screenshot({ path: join(ROOT, "qa", `_tn_${name}.png`), fullPage: true });
  await p.close();
  console.log(`\n=== ${name} ===`);
  for (const [k, v] of Object.entries(m)) console.log(`  ${k.padEnd(16)}:`, JSON.stringify(v));
  try { unlinkSync(f); } catch {}
}
await b.close();
