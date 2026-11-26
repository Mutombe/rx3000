/** Render the price-quote label and look at it, at the size it is printed.
 *
 *      node qa/quote-look.mjs                 58 x 42mm, the common roll
 *      node qa/quote-look.mjs 50 30           any other sticker, in mm
 *
 *  WHY A PICTURE AND NOT A NUMBER. The fault that prompted this arrived as a
 *  photograph of a sticker, because that is the only way anybody could see
 *  it: the quote was clipped at both edges and spilled onto the next label,
 *  and nothing in the software knew. `a-quote-fits-the-sticker-it-is-printed
 *  -on.py` now measures all of that and fails the build. This is the other
 *  half - it draws the thing so a person can judge whether it is any good,
 *  which no assertion does.
 *
 *  DRAWN IN A REAL BROWSER, on purpose. `quotePages` measures every column
 *  with `widthOf`, which asks a canvas for the real advance width of the
 *  real face. Under Node there is no canvas and it falls back to a generous
 *  estimate, so a layout checked only there is checked against a guess. Here
 *  the metrics are Chromium's, which is what the till's own canvas gives the
 *  rasteriser.
 *
 *  It writes a PNG at print size next to this file and says whether anything
 *  crossed the edge of the sticker.
 */
import { mkdtempSync, writeFileSync, existsSync, readdirSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { execFileSync } from "node:child_process";

import { chromium } from "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core/index.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = join(HERE, "..");
const WIDE = Number(process.argv[2] || 58);
const TALL = Number(process.argv[3] || 42);
/** Pixels per millimetre in the picture. 203dpi is 8 a millimetre, which is
 *  the head's own resolution - so what is on screen is dot for dot what the
 *  roll can print, rather than a smoothed-over idea of it. */
const PER_MM = 8;

const QUOTE = {
  lines: [
    ["REFPAIN (ACECLOFENAC 100MG)", 30, 8],
    ["TRIOLMESAR 40MG/12.5MG TABS", 30, 21],
    ["NEBIVOLOL 2.5MG TABS", 60, 17],
    ["PREGABALIN 50MG (EPICA) CAPS", 30, 10],
    ["PREGABALIN 25MG (EPICA) CAPS", 30, 10],
    ["ATORVASTATIN 20MG (ASPAVOR)", 30, 10],
    ["DAPAGLIFLOZIN 10MG TABS 30S", 30, 27],
    ["GALVUSMET 50/850MG (VILDA)", 30, 24],
    ["RIVAROXABAN 20MG 30S", 30, 27],
    ["VITAMIN B12 10ML VIAL", 1, 12],
  ].map(([name, quantity, price]) => ({ name, quantity, price })),
  admin: 0, gross: 166, levy: 166,
  scheme: "PSMAS GENERAL",
  patient: "BEAULAH MUGONI",
  rx_number: "RX261100295",
  quoted_by: "Vanessa Tokonyai",
  holds_days: 14,
  pharmacy_name: "CARE XPRESS PHARMACIES",
  pharmacy_address: "52 Josiah Chinamano Ave, Cnr Leopold Takawira, Harare",
  pharmacy_phone: "+263 784 354 998",
  quoted_at: "2026-11-25T16:11:00Z",
  stored: false,
};

const tmp = mkdtempSync(join(tmpdir(), "quote-look-"));
const entry = join(tmp, "entry.mjs");
writeFileSync(entry, `
import { quotePages, quoteFurniture, cssFontFor } from ${JSON.stringify(
  join(ROOT, "frontend/src/labelPdf.ts").replace(/\\/g, "/"))};
window.quotePages = quotePages;
window.quoteFurniture = quoteFurniture;
window.cssFontFor = cssFontFor;
`, "utf-8");

const bundle = join(tmp, "bundle.js");
// Node 22 refuses to spawn a .cmd without a shell (EINVAL), and a shell
// eats the quotes out of the JSON below. So esbuild's own JS entry is run
// with this same node, which needs neither.
execFileSync(process.execPath, [
  join(ROOT, "frontend/node_modules/esbuild/bin/esbuild"),
  entry, "--bundle", "--format=iife", "--platform=browser",
  `--define:import.meta.env=${JSON.stringify({
    DEV: false, PROD: true, MODE: "production", BASE_URL: "/", SSR: false,
    VITE_API_BASE: "",
  })}`,
  `--outfile=${bundle}`,
], { cwd: join(ROOT, "frontend"), stdio: ["ignore", "ignore", "inherit"] });

// POINTED AT A CHROMIUM THAT IS ACTUALLY THERE. The playwright-core this
// borrows is pinned to a build number, and the machine has several; left to
// itself it asks for the one it was compiled against and prints an install
// banner instead of a label. Any recent build draws the same text.
const installed = (() => {
  const root = join(process.env.LOCALAPPDATA || "", "ms-playwright");
  if (!existsSync(root)) return undefined;
  const builds = readdirSync(root)
    .filter((d) => d.startsWith("chromium-"))
    .map((d) => join(root, d, "chrome-win64", "chrome.exe"))
    .filter((f) => existsSync(f));
  return builds.pop();
})();
if (!installed) {
  console.log("No Chromium is installed, so the quote cannot be drawn "
    + "with real font metrics. Install one with: "
    + "npx playwright install chromium");
  process.exit(2);
}
const browser = await chromium.launch({ executablePath: installed });
const page = await browser.newPage();
await page.setContent("<body style='margin:0;background:#888'></body>");
await page.addScriptTag({ path: bundle });

const result = await page.evaluate(({ quote, wide, tall, perMm }) => {
  const PT = 72 / 25.4;
  const pages = window.quotePages(quote, { wide, tall });
  const out = [];
  for (const p of pages) {
    const c = document.createElement("canvas");
    c.width = Math.round(wide * perMm);
    c.height = Math.round(tall * perMm);
    const g = c.getContext("2d");
    g.fillStyle = "#fff"; g.fillRect(0, 0, c.width, c.height);
    g.fillStyle = "#000";
    for (const r of window.quoteFurniture(p.rules, { wide, tall })) {
      g.fillRect(r.x / PT * perMm, r.y / PT * perMm,
                 Math.max(1, r.w / PT * perMm), Math.max(1, r.h / PT * perMm));
    }
    let worst = 0;
    for (const t of p.text) {
      g.font = window.cssFontFor(t.font, t.size / PT * perMm, "px");
      g.textBaseline = "alphabetic";
      g.fillText(t.text, t.x / PT * perMm, t.y / PT * perMm);
      worst = Math.max(worst,
        (t.x + g.measureText(t.text).width / perMm * PT) / PT);
    }
    out.push({ png: c.toDataURL("image/png"), worstMm: worst });
  }
  return out;
}, { quote: QUOTE, wide: WIDE, tall: TALL, perMm: PER_MM });

let bad = 0;
result.forEach((r, i) => {
  const file = join(HERE, `quote-${WIDE}x${TALL}-${i + 1}.png`);
  writeFileSync(file, Buffer.from(r.png.split(",")[1], "base64"));
  // MEASURED IN THE BROWSER'S OWN METRICS, not the Node estimate the layout
  // falls back to. This is the number that decides whether a character goes
  // missing off the right-hand edge of a real sticker.
  const over = r.worstMm > WIDE;
  if (over) bad += 1;
  console.log(`${over ? "FAIL" : "ok  "}  label ${i + 1} of ${result.length}` +
    `   ink reaches ${r.worstMm.toFixed(1)}mm of ${WIDE}mm   ${file}`);
});

await browser.close();
if (!result.length) { console.log("FAIL  no label was produced at all"); bad = 1; }
console.log(bad ? `\n${bad} FAILED` : "\nok   nothing crosses the edge of the sticker");
process.exit(bad ? 1 : 0);
