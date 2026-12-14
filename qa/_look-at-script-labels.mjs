/** The Labels half of the alter dialog: the switch, the cards, the scroll.
 *
 * WHAT THIS CHECKS AND WHAT IT DELIBERATELY DOES NOT.
 *
 * The sticker inside each card is drawn by `labelPreviewDoc`, the same
 * renderer that prints, and its millimetre sizing is that renderer's business
 * and is tested where it lives. Redrawing a sticker here would be the second
 * label design the component's own comment refuses to create.
 *
 * So the iframe is a blank page of the right size, and what is measured is
 * everything around it: that the card is two columns, that the sticker column
 * is not stretched, that the list scrolls while the bar above it does not,
 * and that the switch is the product's own `.seg` rather than a new control.
 */
import { chromium } from "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core/index.mjs";
import { readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const CSS = readFileSync(join(ROOT, "frontend/src/styles.css"), "utf8");

const meds = [
  ["AMOXICILLIN 500MG CAPS", "ONE CAPSULE THREE TIMES A DAY", "Finish the course.", 21],
  ["METFORMIN 850MG TABS", "ONE TABLET TWICE A DAY WITH FOOD", "May cause stomach upset.", 60],
  ["AMLODIPINE 5MG TABS", "ONE TABLET EVERY MORNING", "", 30],
  ["ATORVASTATIN 20MG TABS", "ONE TABLET AT NIGHT", "Avoid grapefruit.", 30],
  ["LOSARTAN 50MG TABS", "ONE TABLET DAILY", "", 30],
];

const card = (name, dose, warn, qty, i, edited) => `
<div class="sl-card${edited ? " is-edited" : ""}">
  <div class="sl-paper">
    <iframe title="Label ${i + 1}" srcdoc="<body style='margin:0;background:#fff'></body>"></iframe>
  </div>
  <div class="sl-fields">
    <div class="sl-name"><b class="tone-medicine">${name}</b>
      <span class="muted">${i + 1} of ${meds.length}</span></div>
    <div class="sl-text">
      <label class="sl-field"><span>Directions</span>
        <textarea rows="2">${dose}</textarea></label>
      <label class="sl-field"><span>Warnings</span>
        <textarea rows="2">${warn}</textarea></label>
    </div>
    <div class="sl-card-actions">
      <label class="sl-field sl-qty"><span>Quantity</span>
        <input type="number" value="${qty}"></label>
      ${edited ? `<button class="btn ghost sm">Put it back</button>` : ""}
      <button class="btn sm">Print this one</button>
    </div>
  </div>
</div>`;

const html = `<!doctype html><html><head><meta charset="utf-8"><style>${CSS}</style>
<style>body{margin:0;background:var(--bg,#eceef1);padding:18px;font-family:system-ui,sans-serif}
.modal{width:58rem;max-width:100%;background:var(--surface,#fff);border-radius:10px;padding:18px}
/* No override: the dialog's own rules decide the height, which is the
   whole point - the harness must not hand it one it would not have. */</style>
</head><body><div class="modal">
  <h2 style="margin:0 0 10px">Alter a script</h2>
  <div class="alt-split alt-one"><div class="alt-work">
    <div class="alt-chosen">
      <b class="tone-script">RX261200481</b>
      <span class="muted"> · Tanaka Moyo</span>
      <div class="seg alt-switch" role="tablist">
        <button role="tab">Lines</button>
        <button role="tab" class="on">Labels</button>
      </div>
    </div>
    <div class="alt-pane">
      <div class="sl-wrap">
        <div class="sl-bar">
          <span class="sl-count">5 labels</span>
          <label class="sl-copies">Copies<input type="number" value="1"></label>
          <button class="btn primary sm">Print all 5</button>
        </div>
        <div class="sl-list">
          ${meds.map((m, i) => card(m[0], m[1], m[2], m[3], i, i === 1)).join("")}
        </div>
      </div>
    </div>
  </div></div>
</div></body></html>`;

const out = join(ROOT, "qa", "_scriptlabels.html");
writeFileSync(out, html);

const browser = await chromium.launch({
  executablePath: "C:/Users/PC/AppData/Local/ms-playwright/chromium_headless_shell-1228/chrome-headless-shell-win64/chrome-headless-shell.exe",
});
const page = await browser.newPage({ viewport: { width: 1000, height: 700 } });
await page.goto("file:///" + out.replace(/\\/g, "/"));

const m = await page.evaluate(() => {
  const list = document.querySelector(".sl-list");
  const bar = document.querySelector(".sl-bar");
  const cards = [...document.querySelectorAll(".sl-card")];
  const first = cards[0];
  const paper = first.querySelector(".sl-paper iframe");
  const fields = first.querySelector(".sl-fields");
  const seg = document.querySelector(".alt-switch");
  return {
    cards: cards.length,
    listScrolls: list.scrollHeight > list.clientHeight + 2,
    listOverflowY: getComputedStyle(list).overflowY,
    barInsideList: list.contains(bar),
    cardColumns: getComputedStyle(first).gridTemplateColumns,
    paperWidth: Math.round(paper.getBoundingClientRect().width),
    paperHeight: Math.round(paper.getBoundingClientRect().height),
    fieldsLeft: Math.round(fields.getBoundingClientRect().left),
    paperRight: Math.round(paper.getBoundingClientRect().right),
    segIsProductControl: seg.classList.contains("seg"),
    segButtons: seg.querySelectorAll("button").length,
    editedBorder: getComputedStyle(cards[1]).borderLeftWidth,
    plainBorder: getComputedStyle(cards[0]).borderLeftWidth,
    // Nothing may spill out of the dialog sideways.
    widest: Math.max(...cards.map((c) => Math.round(c.scrollWidth - c.clientWidth))),
    cardHeight: Math.round(first.getBoundingClientRect().height),
    listHeight: Math.round(list.getBoundingClientRect().height),
  };
});
console.log(JSON.stringify(m, null, 1));

const bad = [];
if (m.cards !== 5) bad.push("a card went missing");
if (!m.listScrolls) bad.push("five labels do not make the list scroll, so a "
  + "dozen would run off the dialog instead of scrolling inside it");
if (m.listOverflowY !== "auto") bad.push("the list is not the thing that scrolls");
if (m.barInsideList) bad.push("the print-all bar scrolls away with the labels");
if (m.paperWidth < 180 || m.paperWidth > 220)
  bad.push(`the sticker is ${m.paperWidth}px, not its own 54mm`);
if (Math.abs(m.paperHeight - m.paperWidth * 34 / 54) > 6)
  bad.push("the sticker has been stretched out of its own proportions");
if (m.fieldsLeft <= m.paperRight)
  bad.push("the fields overlap the sticker");
if (!m.segIsProductControl)
  bad.push("the switch is not the product's own .seg control");
if (m.segButtons !== 2) bad.push("the switch does not have exactly two sides");
if (m.editedBorder === m.plainBorder)
  bad.push("an edited card is indistinguishable from an untouched one");
if (m.widest > 0) bad.push("a card overflows sideways");
/* HOW MANY STICKERS ARE IN FRONT OF SOMEBODY AT ONCE. The first draft showed
   one and a half of five, which is a list that has to be explored rather than
   read. Two whole cards is the floor; the card bloating is what takes it
   below, so the card is what is measured. */
if (m.listHeight / m.cardHeight < 2)
  bad.push(`only ${(m.listHeight / m.cardHeight).toFixed(1)} cards fit at `
    + `once (card ${m.cardHeight}px in a ${m.listHeight}px list)`);

await page.screenshot({ path: join(ROOT, "qa", "_scriptlabels.png"), fullPage: false });
await browser.close();

if (bad.length) { bad.forEach((b) => console.log("  BAD: " + b)); process.exit(1); }
console.log("shot: " + join(ROOT, "qa", "_scriptlabels.png"));
