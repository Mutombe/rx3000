/** Does the printed label actually fit on the label?
 *
 *  The sticker is 58 × 42mm and the CSS clips whatever exceeds it, so a label
 *  that is too tall does not look broken — it looks finished, with the bottom
 *  silently missing. That is the worst possible failure for a dispensing label:
 *  the part that gets cut is the audit trail, and nobody notices until an
 *  inspector asks.
 *
 *  WHAT THIS GUARD WAS DOING INSTEAD, FOR AS LONG AS IT HAS EXISTED.
 *
 *  Three faults, each of which on its own made it answer "fine" always:
 *
 *  1. IT MEASURED AN 800px STICKER. The label is `height: 100vh` - it takes
 *     the page it is printed on - and the frame this rendered into was 400 by
 *     800. Nothing overflows 800px of a 42mm label, so the one thing the guard
 *     exists to catch could not be caught. The frame is the sticker now.
 *  2. IT IMPORTED `/src/print.ts`, which only a `vite dev` server serves. The
 *     dev UI here is `vite preview` over `frontend/dist`, so the import threw
 *     and the run died before any measurement. It reads an esbuild bundle of
 *     the same file now, which needs no server at all.
 *  3. IT PRINTED PATIENT NAMES to the console, and these are real labels off
 *     a real database. A measurement needs the medicine, not the person.
 *
 *  And it measured only the whole label, which is not where the fault lands.
 *  A fixed-height flex column does not overflow: it CRUSHES whichever child
 *  may shrink. Measured on a real label, the directions box came out 1.5px
 *  tall - the padding and none of the words. So the directions are measured
 *  on their own, and a sticker that does not say what to take is a failure
 *  whatever its total height.
 *
 *  Needs the dev API (port 8177) and the dev UI (port 5180), and the bundle:
 *    npx esbuild src/print.ts --bundle --format=iife --global-name=RXPRINT \
 *      --outfile=../qa/_print.iife.js --platform=browser      (from frontend/)
 */
import { chromium } from "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core/index.mjs";
import { existsSync } from "node:fs";
import { execFileSync } from "node:child_process";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const BUNDLE = join(ROOT, "qa", "_print.iife.js");
if (!existsSync(BUNDLE)) {
  execFileSync("npx", ["esbuild", "src/print.ts", "--bundle", "--format=iife",
                       "--global-name=RXPRINT", `--outfile=${BUNDLE}`,
                       "--platform=browser"],
               { cwd: join(ROOT, "frontend"), stdio: "inherit", shell: true });
}

/** THE ROLLS THIS IS MEASURED ON, and why there are two.
 *
 *  58 x 42 is what `sticker()` in shellPrinter.ts defaults to. 54 x 34 is a
 *  roll a shop can and does set instead - it is the size this product's own
 *  label preview was wrongly drawn at for months - and it is where a full
 *  label stops fitting. Measuring only the generous one is how a layout that
 *  crushes the directions off a small roll passes: at 58 x 42 there is slack,
 *  and slack hides which child of a fixed-height column gives way.
 *
 *  The label takes whatever page it is printed on, so the page IS the test. */
const PAPERS = [
  { wide: 58, tall: 42, says: "the default roll" },
  { wide: 54, tall: 34, says: "the small roll" },
];

const b = await chromium.launch({ executablePath: "C:/Users/PC/AppData/Local/ms-playwright/chromium_headless_shell-1228/chrome-headless-shell-win64/chrome-headless-shell.exe" });
const page = await b.newPage({ viewport: { width: 900, height: 900 } });
await page.goto("http://localhost:5180/login");
await page.waitForTimeout(900);
const i = await page.locator("input").all();
await i[0].fill("admin"); await i[1].fill("admin123");
await page.keyboard.press("Enter");
await page.waitForTimeout(2400);

// Real labels off a real script, not a fixture: the long ones are the problem
// and a fixture is always the short one somebody had to hand.
const rows = await page.evaluate(async () => {
  const token = localStorage.getItem("rx5000_token") || localStorage.getItem("rx3000_token");
  const h = { Authorization: `Bearer ${token}` };
  const scripts = await (await fetch("/api/prescriptions?limit=40", { headers: h })).json();
  const list = Array.isArray(scripts) ? scripts : scripts.items ?? [];
  const out = [];
  for (const s of list.slice(0, 25)) {
    try {
      const labels = await (await fetch(`/api/prescriptions/${s.id}/labels`, { headers: h })).json();
      out.push(...labels);
    } catch { /* a script with nothing dispensed has no labels */ }
  }
  return out;
});
/** AND THE FULLEST LABEL THIS PRODUCT CAN PRINT, every time.
 *
 *  A guard that measures only what the development database happens to hold
 *  has teeth that depend on the data. This one found 25 labels with no
 *  manufacturer, no branch address and a two-word direction, and passed on a
 *  layout that crushed the directions off a real CareXpress sticker.
 *
 *  So one worst case is measured alongside them: every field a Zimbabwean
 *  dispensing label carries, at the length it really comes in at. If the
 *  sticker cannot hold this, somebody's can't. */
const WORST = {
  patient_name: "A PATIENT WITH A LONG NAME",
  patient_id_number: "63-1882234-K-42",
  rx_number: "RX261200481",
  product_name: "SODIUM CHLORIDE",
  strength: "0.9% 1000ML",
  dosage_form: "Infusion",
  quantity: 24,
  dosage_instructions:
    "ONE TABLET THREE TIMES A DAY AFTER FOOD UNTIL THE COURSE IS FINISHED",
  warnings: "May cause drowsiness. Do not drive or operate machinery.",
  schedule: 4,
  schedule_code: "PP",
  batch_number: "VX-4471-2026",
  manufacturer: "Varichem Pharmaceuticals (Private) Limited",
  expiry_date: "2028-03-31",
  repeats_remaining: 0,
  next_repeat_date: null,
  doctor_name: "Dr S Chigumba",
  dispensed_by: "K Deshe",
  dispensed_at: "2026-12-13T14:22:09",
  pharmacy_name: "Care Xpress Pharmacy",
  pharmacy_reg_no: "270822",
  pharmacy_address: "114 Samora Machel Avenue, Harare",
  pharmacy_phone: "+263 242 700 123",
  item_number: 3,
  item_count: 6,
  doctor_practice_no: "AH-11204",
  unit_price: 0,
  line_total: 0,
  branch_code: "CX-CHI",
  branch_name: "Care Xpress Chinamano",
  branch_address: "Cnr Chinamano & Fifth Street, Harare",
  branch_phone: "+263 242 700 456",
  branch_reg_no: "",
  dispensing_id: null,
};
rows.push(WORST);
console.log(`measuring ${rows.length} labels on `
  + `${PAPERS.length} rolls (the last label is the fullest this can print)`);

await page.addScriptTag({ path: BUNDLE });

const measure = async (paper) => page.evaluate(async ({ labels, paper }) => {
  const frame = document.createElement("iframe");
  // THE STICKER, AND NOT A CONVENIENT RECTANGLE. `.label` is `height: 100vh`,
  // so the frame's own height is the paper the measurement is against.
  frame.style.cssText = `position:fixed;left:-9999px;border:0;`
    + `width:${paper.wide}mm;height:${paper.tall}mm`;
  document.body.appendChild(frame);
  const d = frame.contentDocument;
  const out = [];
  for (const l of labels) {
    d.open();
    d.write(`<!doctype html><html><head><style>html,body{margin:0;padding:0}`
      + `</style></head><body>${window.RXPRINT.labelSheetHtml([l])}</body></html>`);
    d.close();
    await new Promise((r) => setTimeout(r, 25));
    const el = d.querySelector(".label");
    if (!el) continue;
    const dose = el.querySelector(".dose");
    out.push({
      // NO PATIENT. These are real people's labels off a real database, and
      // the measurement is about the medicine and the words on the sticker.
      product: `${l.product_name} ${l.strength || ""}`.trim().slice(0, 28),
      sig: (l.dosage_instructions || "").length,
      warn: (l.warnings || "").length,
      needed: Math.round(el.scrollHeight),
      have: Math.round(el.clientHeight),
      // What the directions actually got, against one line of their own type.
      doseH: dose ? Math.round(dose.getBoundingClientRect().height) : 0,
      doseWants: dose ? Math.round(dose.scrollHeight) : 0,
    });
  }
  frame.remove();
  return out;
}, { labels: rows, paper });

const bad = [];
let seen = 0;
for (const paper of PAPERS) {
  const measured = await measure(paper);
  seen += measured.length;
  /* THE DIRECTIONS, ON THEIR OWN, and this is the check that matters.
     A fixed-height flex column CRUSHES before it overflows, so a sticker can
     measure as fitting perfectly while saying nothing about what to take.
     Under 7px is less than one line of 6.6pt: the padding and no words. */
  const mute = measured.filter((m) => m.sig > 0 && m.doseH < 7);
  const squeezed = measured.filter((m) => m.sig > 0 && m.doseWants > m.doseH + 1);
  console.log(`\n${paper.wide} x ${paper.tall}mm - ${paper.says}: `
    + `${measured.length} labels, ${mute.length} with the directions crushed `
    + `off, ${squeezed.length} with them shortened`);
  if (mute.length) {
    console.table(mute.slice(0, 8));
    bad.push(`${mute.length} label(s) on ${paper.says} print no directions at `
      + "all while having directions on file - which looks finished, and is "
      + "the worst thing this file can produce");
  }
}
await b.close();

if (!seen) bad.push("nothing was measured, so this guard proved nothing");
if (bad.length) {
  bad.forEach((x) => console.log("  BAD: " + x));
  process.exit(1);
}
console.log("\nevery label says what to take, on both rolls");
