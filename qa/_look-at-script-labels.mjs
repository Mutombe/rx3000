/** The Labels half of the alter dialog: the paper you type on.
 *
 * WHAT CHANGED, AND WHY THIS HARNESS NOW DRAWS THE REAL STICKER.
 *
 * It used to stand a blank page of the right size where the sticker goes, on
 * the reasoning that the renderer's millimetres are the renderer's business.
 * That was true while the sticker was a picture. It is the EDITOR now - every
 * line on it is a place somebody clicks and types - so whether the sticker
 * draws, whether its spots are reachable, and whether what is typed comes back
 * out are the whole of what this pane is, and none of them can be checked
 * against a blank page.
 *
 * So `print.ts` is bundled with esbuild and the real `labelPreviewDoc` is
 * called. Not a second label design: the one the printer uses.
 *
 *   npx esbuild frontend/src/print.ts --bundle --format=esm \
 *     --outfile=qa/_print.mjs --platform=neutral
 */
import { chromium } from "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core/index.mjs";
import { readFileSync, writeFileSync, existsSync } from "node:fs";
import { execFileSync } from "node:child_process";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const CSS = readFileSync(join(ROOT, "frontend/src/styles.css"), "utf8");
const BUNDLE = join(ROOT, "qa", "_print.mjs");

if (!existsSync(BUNDLE)) {
  execFileSync("npx", ["esbuild", "src/print.ts", "--bundle", "--format=esm",
                       `--outfile=${BUNDLE}`, "--platform=neutral"],
               { cwd: join(ROOT, "frontend"), stdio: "inherit", shell: true });
}
const { labelPreviewDoc, LABEL_SPOTS } =
  await import("file:///" + BUNDLE.replace(/\\/g, "/"));

const meds = [
  ["AMOXICILLIN", "500MG CAPS", "ONE CAPSULE THREE TIMES A DAY", "Finish the course.", 21],
  ["METFORMIN", "850MG TABS", "ONE TABLET TWICE A DAY WITH FOOD", "May cause stomach upset.", 60],
  ["AMLODIPINE", "5MG TABS", "ONE TABLET EVERY MORNING", "", 30],
  ["ATORVASTATIN", "20MG TABS", "ONE TABLET AT NIGHT", "Avoid grapefruit.", 30],
  ["LOSARTAN", "50MG TABS", "ONE TABLET DAILY", "", 30],
];

const label = (name, strength, dose, warn, qty, i) => ({
  patient_name: "Tanaka Moyo",
  patient_id_number: "63-1882234-K-42",
  rx_number: "RX261200481",
  product_name: name,
  strength,
  dosage_form: "Tablet",
  quantity: qty,
  dosage_instructions: dose,
  warnings: warn,
  schedule: 2,
  schedule_code: "PP",
  batch_number: "VX-4471",
  manufacturer: i === 2 ? "" : "Varichem Pharmaceuticals",
  expiry_date: "2028-03-31",
  repeats_remaining: 0,
  next_repeat_date: null,
  doctor_name: i === 4 ? "" : "Dr S Chigumba",
  dispensed_by: "K Deshe",
  dispensed_at: "2026-12-13T14:22:09",
  pharmacy_name: "Care Xpress Pharmacy",
  pharmacy_reg_no: "270822",
  pharmacy_address: "114 Samora Machel Avenue, Harare",
  pharmacy_phone: "+263 242 700 123",
  item_number: i + 1,
  item_count: meds.length,
  doctor_practice_no: "AH-11204",
  unit_price: 0,
  line_total: 0,
  branch_code: "CX-CHI",
  branch_name: "Care Xpress Chinamano",
  branch_address: "Cnr Chinamano & Fifth, Harare",
  branch_phone: "+263 242 700 456",
  branch_reg_no: "",
  dispensing_id: 900 + i,
});

const labels = meds.map((m, i) => label(m[0], m[1], m[2], m[3], m[4], i));

const esc = (v) => String(v ?? "").replace(/&/g, "&amp;").replace(/"/g, "&quot;")
  .replace(/</g, "&lt;").replace(/>/g, "&gt;");

/* THE ROLL'S OWN MILLIMETRES, as `sticker()` in shellPrinter.ts defaults them.
   Written here rather than imported because importing it drags the Tauri shell
   into a node process; the harness asserts the sticker lays out at exactly
   these, so a change to one without the other is caught rather than carried. */
const PAPER = { wide: 58, tall: 42 };
const ZOOM = 1.35;

const card = (l, i, edited) => `
<div class="sl-card${edited ? " is-edited" : ""}">
  <div class="sl-paper" style="width:calc(${PAPER.wide}mm * var(--sl-zoom));
       height:calc(${PAPER.tall}mm * var(--sl-zoom))">
    <iframe title="Label ${i + 1}: ${esc(l.product_name)}"
            style="width:${PAPER.wide}mm;height:${PAPER.tall}mm"
            srcdoc="${esc(labelPreviewDoc([l], { editable: true }))}"></iframe>
  </div>
  <div class="sl-fields">
    <div class="sl-name"><b class="tone-medicine">${esc(l.product_name)}</b>
      <span class="muted">${i + 1} of ${labels.length}</span></div>
    <p class="sl-how muted small">${edited
      ? "The record is unchanged. Only this sticker reads differently."
      : "Click any line on the sticker and type."}</p>
    ${edited ? `<div class="sl-changed">
      <button class="sl-undo-one">Directions &#8634;</button>
      <button class="sl-undo-one">Telephone &#8634;</button></div>` : ""}
    <div class="sl-add">
      ${(l.manufacturer ? [] : [{ key: "mfr", says: "Manufacturer" }])
        .concat(l.doctor_name ? [] : [{ key: "doc", says: "Prescriber" }])
        .concat(l.warnings ? [] : [{ key: "warn", says: "Warnings" }])
        .map((s) => `<button class="sl-add-one">+ ${s.says}</button>`).join("")}
    </div>
    ${i === 3 ? `<p class="sl-spill small">More words than the sticker holds.
       What is past the edge will not print.</p>` : ""}
    <div class="sl-card-actions">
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
          ${labels.map((l, i) => card(l, i, i === 1)).join("")}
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
const page = await browser.newPage({ viewport: { width: 1000, height: 760 } });
await page.goto("file:///" + out.replace(/\\/g, "/"));
await page.waitForTimeout(500);

const m = await page.evaluate(() => {
  const list = document.querySelector(".sl-list");
  const bar = document.querySelector(".sl-bar");
  const cards = [...document.querySelectorAll(".sl-card")];
  const first = cards[0];
  const box = first.querySelector(".sl-paper");
  const frame = first.querySelector(".sl-paper iframe");
  const doc = frame.contentDocument;
  const sticker = doc.querySelector(".label");
  const spots = [...doc.querySelectorAll("[data-spot]")];
  const dose = doc.querySelector('[data-spot="dose"]');
  const paper = box.getBoundingClientRect();
  const drawn = sticker.getBoundingClientRect();
  const seg = document.querySelector(".alt-switch");
  // From the sticker's own layout width, which is measured INSIDE the frame
  // and so is untouched by the transform on the frame itself. Measuring the
  // frame's own rect gives the transformed width and an answer of 1.
  const magnified = paper.width / drawn.width;
  return {
    cards: cards.length,
    listScrolls: list.scrollHeight > list.clientHeight + 2,
    listOverflowY: getComputedStyle(list).overflowY,
    barInsideList: list.contains(bar),
    cardColumns: getComputedStyle(first).gridTemplateColumns,
    paperWidth: Math.round(paper.width),
    paperHeight: Math.round(paper.height),
    fieldsLeft: Math.round(first.querySelector(".sl-fields").getBoundingClientRect().left),
    paperRight: Math.round(paper.right),
    segIsProductControl: seg.classList.contains("seg"),
    segButtons: seg.querySelectorAll("button").length,
    editedBorder: getComputedStyle(cards[1]).borderLeftWidth,
    plainBorder: getComputedStyle(cards[0]).borderLeftWidth,
    widest: Math.max(...cards.map((c) => Math.round(c.scrollWidth - c.clientWidth))),
    cardHeight: Math.round(first.getBoundingClientRect().height),
    listHeight: Math.round(list.getBoundingClientRect().height),
    // --- the sticker itself, inside the frame ---
    stickerDrew: !!sticker && drawn.width > 50,
    stickerWidthMm: +(drawn.width / (96 / 25.4)).toFixed(1),
    stickerHeightMm: +(drawn.height / (96 / 25.4)).toFixed(1),
    magnified: +magnified.toFixed(2),
    spotCount: spots.length,
    allEditable: spots.every((s) => s.isContentEditable),
    doseFontPx: +parseFloat(getComputedStyle(dose).fontSize).toFixed(1),
    // How big that type reads on the screen, once the paper is magnified.
    doseOnScreenPx: +(parseFloat(getComputedStyle(dose).fontSize)
                      * magnified).toFixed(1),
    // The sticker must sit flush in its box: no white margin round it, and
    // nothing of it cut off. Both were wrong - 8px of a 129px sticker fell out
    // of the bottom of the frame, taking the barcode with it.
    cutOffPx: Math.round(drawn.height * magnified - paper.height),
    stickerTop: Math.round(drawn.top),
    // A sticker with no manufacturer must not draw the line at all.
    emptySpotSays: (() => {
      const third = cards[2].querySelector("iframe").contentDocument;
      return third.querySelector('[data-spot="mfr"]') ? "drawn" : "absent";
    })(),
    addChips: cards[2].querySelectorAll(".sl-add-one").length,
    undoChips: cards[1].querySelectorAll(".sl-undo-one").length,
  };
});

// --- CAN IT ACTUALLY BE TYPED ON? ---
const typed = await page.evaluate(() => {
  const frame = document.querySelector(".sl-card .sl-paper iframe");
  const doc = frame.contentDocument;
  const tel = doc.querySelector('[data-spot="tel"]');
  const before = tel.innerText.trim();
  tel.focus();
  const focused = doc.activeElement === tel;
  tel.textContent = "Tel: +263 772 000 111";
  const after = tel.innerText.trim();
  const patient = doc.querySelector('[data-spot="patient"]');
  patient.textContent = "A VERY LONG PATIENT NAME THAT GOES ON AND ON AND ON";
  const spillsSideways = patient.scrollWidth > patient.clientWidth + 1;
  const dose = doc.querySelector('[data-spot="dose"]');
  dose.textContent = ("TAKE ONE TABLET THREE TIMES A DAY AFTER FOOD AND DO NOT "
    + "STOP UNTIL THE COURSE IS FINISHED EVEN IF YOU FEEL BETTER ").repeat(3);
  const sticker = doc.querySelector(".label");
  const spillsDown = sticker.scrollHeight > sticker.clientHeight + 1
                     || dose.scrollHeight > dose.clientHeight + 1;
  // Rubbed out entirely: the placeholder must say what belonged there.
  const mfr = doc.querySelector('[data-spot="mfr"]');
  mfr.textContent = "";
  const placeholder = getComputedStyle(mfr, "::before").content;
  return { before, after, focused, spillsSideways, spillsDown, placeholder };
});

console.log(JSON.stringify({ ...m, typed }, null, 1));

const bad = [];
if (m.cards !== 5) bad.push("a card went missing");
if (!m.listScrolls) bad.push("five labels do not make the list scroll, so a "
  + "dozen would run off the dialog instead of scrolling inside it");
if (m.listOverflowY !== "auto") bad.push("the list is not the thing that scrolls");
if (m.barInsideList) bad.push("the print-all bar scrolls away with the labels");
if (m.fieldsLeft <= m.paperRight) bad.push("the card's own text overlaps the sticker");
if (!m.segIsProductControl) bad.push("the switch is not the product's own .seg control");
if (m.segButtons !== 2) bad.push("the switch does not have exactly two sides");
if (m.editedBorder === m.plainBorder)
  bad.push("an edited card is indistinguishable from an untouched one");
if (m.widest > 0) bad.push("a card overflows sideways");

/* THE STICKER IS THE REAL ONE, AT ITS REAL SIZE. The magnification is a
   transform, so the sticker must still LAY OUT at 54mm by 34mm - that is what
   makes the overflow measurement answer for the paper that comes off the roll
   rather than for a blown-up picture of it. */
if (!m.stickerDrew) bad.push("the sticker did not draw at all");
if (Math.abs(m.stickerWidthMm - PAPER.wide) > 2.5)
  bad.push(`the sticker lays out ${m.stickerWidthMm}mm wide, not ${PAPER.wide}`
    + " - either the magnification has changed the layout, so what it shows is "
    + "no longer what prints, or the preview is on different paper from the "
    + "roll, which is how it came to squeeze a sticker that has room");
if (Math.abs(m.stickerHeightMm - PAPER.tall) > 2.5)
  bad.push(`the sticker lays out ${m.stickerHeightMm}mm tall, not ${PAPER.tall}`);
if (Math.abs(m.magnified - ZOOM) > 0.05)
  bad.push(`the paper is magnified ${m.magnified}x, not ${ZOOM}x`);
if (m.cutOffPx > 1)
  bad.push(`${m.cutOffPx}px of the magnified paper is cut off by its own box`);
if (m.stickerTop > 1)
  bad.push(`the sticker starts ${m.stickerTop}px down its own frame, so that `
    + "much of its foot - the telephone and the barcode - falls out of the "
    + "bottom of the preview while printing perfectly well");

/* EVERY LINE ON IT IS TYPEABLE. This is the feature. */
if (m.spotCount < 12)
  bad.push(`only ${m.spotCount} of ${LABEL_SPOTS.length} spots are on the paper`);
if (!m.allEditable) bad.push("a spot on the sticker cannot be typed into");
if (!typed.focused) bad.push("a spot on the sticker cannot take the caret");
if (typed.after === typed.before) bad.push("typing on the sticker changed nothing");
if (!/772 000 111/.test(typed.after)) bad.push("what was typed is not what it says");
if (!/Manufacturer/.test(typed.placeholder))
  bad.push("a line rubbed out leaves a gap that does not say what belonged there");

/* CAN BE READ WHILE IT IS BEING TYPED ON. At its own size the sticker's body
   type is about 8px, which is a picture of a label rather than something
   anybody can put a caret in. */
if (m.doseOnScreenPx < 11)
  bad.push(`the directions read at ${m.doseOnScreenPx}px on screen, which is `
    + "too small to edit");

/* AND IT SAYS WHEN WORDS WILL NOT FIT, both ways. A clipped sticker does not
   look broken; it looks finished with the bottom missing. */
if (!typed.spillsDown) bad.push("three paragraphs of directions did not register "
  + "as past the edge of the sticker");
if (!typed.spillsSideways) bad.push("a patient name far too long for the sticker "
  + "did not register as past the edge");

/* AN EMPTY SPOT IS OFF THE PAPER, and there is a way to put it back. */
if (m.emptySpotSays !== "absent")
  bad.push("a sticker with no manufacturer still draws the line, which costs "
    + "the directions a line of 34mm paper");
if (m.addChips < 1)
  bad.push("a sticker missing a line offers no way to add it");
if (m.undoChips < 2)
  bad.push("a sticker that was typed over does not name which lines were "
    + "changed, so nothing on screen tells a person's words from the record's");

/* HOW MANY STICKERS ARE IN FRONT OF SOMEBODY AT ONCE. */
if (m.listHeight / m.cardHeight < 2)
  bad.push(`only ${(m.listHeight / m.cardHeight).toFixed(1)} cards fit at `
    + `once (card ${m.cardHeight}px in a ${m.listHeight}px list)`);

await page.screenshot({ path: join(ROOT, "qa", "_scriptlabels.png"), fullPage: false });
await browser.close();

if (bad.length) { bad.forEach((b) => console.log("  BAD: " + b)); process.exit(1); }
console.log("shot: " + join(ROOT, "qa", "_scriptlabels.png"));
