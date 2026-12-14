/** The receiving screen beside the transfer screen it is meant to match.
 *
 * Both are "raise a document from nothing" pages, and they are drawn from the
 * real class vocabulary of their own files: `ReceiveStock.tsx` uses Panel /
 * FormRow / Field, which render `.card` + `.card-head` + `.form-row` +
 * `.field.span-N`; `RaiseTransferNote.tsx` uses `.card.tn-form` with the same
 * `.form-row` and `.field` inside it.
 *
 * Rendered side by side because the complaint is comparative - one looks
 * professionally made and the other does not - and a single screen cannot
 * answer a comparative question.
 */
import { chromium } from "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core/index.mjs";
import { readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const CSS = readFileSync(join(ROOT, "frontend/src/styles.css"), "utf8");

const field = (label, span, value, hint) => `
  <div class="field span-${span}">
    <label>${label}</label>
    <input value="${value}">
    ${hint ? `<div class="hint">${hint}</div>` : ""}
  </div>`;

/* RECEIVING, as ReceiveStock.tsx draws it. */
const receiving = `
<div class="page">
  <div class="page-head">
    <div><h1>Receive Stock</h1>
    <p class="muted">A delivery that arrived without a purchase order behind it.</p></div>
    <div class="page-count"><b>1,240.50</b> booked</div>
  </div>

  <div class="card">
    <div class="card-head"><h3>The delivery</h3></div>
    <div class="form-row">
      ${field("Supplier", 4, "Zimbabwe Pharmaceuticals")}
      ${field("Their invoice number", 3, "INV-88214")}
      ${field("What the invoice totals", 3, "1240.50", "Correctable while the delivery is open.")}
      ${field("Delivery note", 2, "DN-5512")}
    </div>
    <button class="btn primary">Start this delivery</button>
  </div>

  <div class="card">
    <div class="card-head"><h3>What came off the van</h3></div>
    <div class="form-row">
      ${field("Scan or search", 6, "amoxi")}
      ${field("Batch", 3, "A24X9")}
      ${field("Expiry", 3, "2028-04-30")}
    </div>
    <table class="dt">
      <thead><tr><th class="col-code">Code</th><th class="col-med">Medicine</th>
        <th class="num col-count">Packs</th><th class="num col-money">Cost</th>
        <th class="num col-money">Line</th><th></th></tr></thead>
      <tbody>
        <tr><td class="mono">711234</td><td class="col-med"><span class="tone-medicine">AMOXICILLIN 500MG CAPS 100S</span></td>
          <td class="num">12</td><td class="num">8.40</td><td class="num">100.80</td>
          <td><button class="btn ghost icon-only">×</button></td></tr>
        <tr><td class="mono">713000</td><td class="col-med"><span class="tone-medicine">METFORMIN 850MG TABS 60S</span></td>
          <td class="num">20</td><td class="num">3.15</td><td class="num">63.00</td>
          <td><button class="btn ghost icon-only">×</button></td></tr>
      </tbody>
    </table>
  </div>
</div>`;

/* THE TRANSFER NOTE, as RaiseTransferNote.tsx draws it. */
const transfer = `
<div class="page">
  <div class="page-head">
    <div><h1>Raise a transfer note</h1>
    <p class="muted">Stock leaving one shop for another.</p></div>
  </div>

  <div class="card tn-form">
    <div class="form-row three">
      ${field("From", 4, "Care Xpress Central Ave")}
      ${field("To", 4, "Care Xpress Chinamano")}
      ${field("Reference", 4, "TN-0412")}
    </div>
    <div class="field span-12">
      <label>Add a product</label>
      <input value="amoxi" placeholder="Search by name or stock code">
    </div>
  </div>

  <div class="card">
    <table class="dt tn-lines">
      <thead><tr><th class="col-code">Stock code</th><th>Medicine</th>
        <th class="num col-count">Packs</th><th></th></tr></thead>
      <tbody>
        <tr><td class="mono">711234</td><td><span class="tone-medicine">AMOXICILLIN 500MG CAPS 100S</span></td>
          <td class="num">12</td><td><button class="icon-btn is-danger">×</button></td></tr>
        <tr><td class="mono">713000</td><td><span class="tone-medicine">METFORMIN 850MG TABS 60S</span></td>
          <td class="num">20</td><td><button class="icon-btn is-danger">×</button></td></tr>
      </tbody>
    </table>
  </div>
</div>`;

const html = `<!doctype html><html><head><meta charset="utf-8"><style>${CSS}</style>
<style>body{margin:0;background:var(--bg,#eceef1);font-family:system-ui,sans-serif}
.pair{display:grid;grid-template-columns:1fr 1fr;gap:18px;padding:18px;align-items:start}
.pair > div{background:var(--bg,#eceef1)}
.tag{font:600 12px system-ui;color:#556;padding:0 0 6px}</style>
</head><body><div class="pair">
  <div><div class="tag">RECEIVING</div>${receiving}</div>
  <div><div class="tag">TRANSFER NOTE (the reference)</div>${transfer}</div>
</div></body></html>`;

const out = join(ROOT, "qa", "_receiving.html");
writeFileSync(out, html);

const browser = await chromium.launch({
  executablePath: "C:/Users/PC/AppData/Local/ms-playwright/chromium_headless_shell-1228/chrome-headless-shell-win64/chrome-headless-shell.exe",
});
const page = await browser.newPage({ viewport: { width: 1500, height: 900 } });
await page.goto("file:///" + out.replace(/\\/g, "/"));

const m = await page.evaluate(() => {
  const look = (root) => {
    const scope = document.querySelectorAll(".pair > div")[root];
    const card = scope.querySelector(".card");
    const cs = getComputedStyle(card);
    const fields = [...scope.querySelectorAll(".field")];
    const row = scope.querySelector(".form-row");
    return {
      cardPadding: cs.padding,
      cardRadius: cs.borderTopLeftRadius,
      cardShadow: cs.boxShadow === "none" ? "none" : "yes",
      cardBorder: cs.borderTopWidth,
      rowColumns: row ? getComputedStyle(row).gridTemplateColumns.split(" ").length : 0,
      rowDisplay: row ? getComputedStyle(row).display : "",
      fieldHeights: [...new Set(fields.map((f) =>
        Math.round(f.querySelector("input").getBoundingClientRect().height)))],
      labelSize: fields.length
        ? getComputedStyle(fields[0].querySelector("label")).fontSize : "",
    };
  };
  return { receiving: look(0), transfer: look(1) };
});
console.log(JSON.stringify(m, null, 1));

await page.screenshot({ path: join(ROOT, "qa", "_receiving.png"), fullPage: false });
await browser.close();
console.log("shot: " + join(ROOT, "qa", "_receiving.png"));
