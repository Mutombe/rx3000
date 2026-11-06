/**
 * Every name in a header row is the same size as the others.
 *
 * WHAT WENT WRONG
 *
 * The dispensing grid is a grid of divs, and its header strip is the same
 * markup as its rows wearing the same classes - which is what keeps the
 * columns aligned down the page. It also means the header's cells inherited
 * the DATA cells' type: `.rx-item-qty` and `.rx-item-money` set
 * `font-size: var(--t-md)` for the figures underneath, and a child's own rule
 * beats the strip's inherited `--t-xs`. So two of the six column names
 * rendered at 14px among four at 10.5, and one at weight 600 among four at
 * 700.
 *
 * It was reported as a padding fault, which is what it had become. Measured,
 * the room to the left of each name inside its own cell:
 *
 *     MEDICINE   10.5px    8px        AMOUNT   14px     1px
 *     QTY        14px      5px        MARGIN   10.5px  13px
 *     DIRECTIONS 10.5px    9px        ACTION   10.5px  28px
 *
 * "AMOUNT" sat one pixel off the rule beside it. The padding was the same
 * everywhere; the word had grown too big for the room the padding left.
 *
 * THE RULE
 *
 * A header row names its columns in one voice. One size and one weight across
 * the row, whatever classes an individual cell happens to wear - and if a
 * header shares its markup with its rows, the header says so at a weight that
 * wins.
 *
 * Run: node qa/a-column-name-is-one-size.mjs    (needs 5180 and the API)
 */
import { chromium } from "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core/index.mjs";

const EXE = "C:/Users/PC/AppData/Local/ms-playwright/chromium_headless_shell-1228/"
          + "chrome-headless-shell-win64/chrome-headless-shell.exe";
const BASE = process.env.RX_BASE || "http://localhost:5180";

const PAGES = [
  "/dispense", "/patients", "/stock", "/stock?tab=batches", "/suppliers",
  "/orders", "/scripts", "/repeats", "/will-call", "/to-follows",
  "/dispensing-history", "/claim-recovery", "/deliveries", "/leads",
  "/goods-receipts", "/branches", "/shifts", "/admin?tab=audit",
  "/admin?tab=notices", "/stock-performance",
];

const browser = await chromium.launch({ executablePath: EXE });
const page = await browser.newPage({ viewport: { width: 1680, height: 950 } });

await page.goto(`${BASE}/login`);
await page.waitForTimeout(1500);
const inputs = await page.locator("input").all();
if (inputs.length < 2) {
  console.log("cannot run: the sign-in page did not come up on " + BASE);
  process.exit(2);
}
await inputs[0].fill(process.env.RX_USER || "admin");
await inputs[1].fill(process.env.RX_PASS || "admin123");
await page.keyboard.press("Enter");
await page.waitForTimeout(2800);

/** Every header row on the page: the type of each name in it. */
const READ = () => {
  const out = [];
  const strips = [
    ...document.querySelectorAll("thead tr"),
    ...document.querySelectorAll(".rx-item-cols"),
  ];
  for (const strip of strips) {
    const kids = [...strip.children].filter((k) => {
      const r = k.getBoundingClientRect();
      // A name somebody can read. An empty cell has no voice to be out of.
      return r.width > 0 && (k.textContent || "").trim().length > 0;
    });
    if (kids.length < 2) continue;
    out.push({
      where: strip.tagName === "TR"
        ? (strip.closest("table")?.className || "table")
        : strip.className.split(" ")[0],
      names: kids.map((k) => ({
        t: (k.textContent || "").trim().replace(/\s+/g, " ").slice(0, 14),
        size: getComputedStyle(k).fontSize,
        weight: getComputedStyle(k).fontWeight,
      })),
    });
  }
  return out;
};

const bad = [];
let rows = 0, names = 0;

for (const path of PAGES) {
  await page.goto(`${BASE}${path}`, { waitUntil: "domcontentloaded" });
  await page.waitForTimeout(2200);
  for (const strip of await page.evaluate(READ)) {
    rows++;
    names += strip.names.length;
    const sizes = new Map();
    const weights = new Map();
    for (const n of strip.names) {
      sizes.set(n.size, [...(sizes.get(n.size) ?? []), n.t]);
      weights.set(n.weight, [...(weights.get(n.weight) ?? []), n.t]);
    }
    const odd = (m, what) => {
      if (m.size < 2) return;
      // The majority is the row's voice; whatever differs is the fault.
      const sorted = [...m].sort((a, b) => b[1].length - a[1].length);
      const [voice, with_] = sorted[0];
      for (const [other, which] of sorted.slice(1)) {
        bad.push(`${path} .${strip.where}: ${which.map((t) => `"${t}"`).join(", ")} `
          + `at ${what} ${other} where the other ${with_.length} `
          + `(${with_.slice(0, 3).map((t) => `"${t}"`).join(", ")}) are ${voice}`);
      }
    };
    odd(sizes, "size");
    odd(weights, "weight");
  }
}

console.log(`  ${bad.length ? "FAIL" : "ok  "} ${rows} header row(s), `
  + `${names} column name(s), across ${PAGES.length} screens`);

// THE CHECK IS NOT VACUOUS. Grow one name and it must say so.
await page.goto(`${BASE}/patients`, { waitUntil: "domcontentloaded" });
await page.waitForTimeout(2200);
await page.addStyleTag({ content:
  "thead tr > *:nth-child(3) { font-size: 17px !important; }" });
await page.waitForTimeout(300);
const planted = (await page.evaluate(READ))
  .filter((s) => new Set(s.names.map((n) => n.size)).size > 1);
await browser.close();

if (!planted.length) {
  console.log("\nFAIL  a column name was grown to 17px and this reported "
    + "nothing, so it cannot see the fault it exists for");
  process.exit(1);
}
console.log(`  ok   planted fault caught in .${planted[0].where}: `
  + planted[0].names.map((n) => `${n.t}@${n.size}`).slice(0, 4).join(" "));

if (bad.length) {
  console.log(`\nFAIL  ${bad.length} header row(s) speaking in more than one voice\n`);
  for (const line of bad) console.log("  " + line);
  process.exit(1);
}
console.log("\nok    every header row names its columns in one voice");
