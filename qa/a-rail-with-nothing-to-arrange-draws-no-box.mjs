/**
 * A rail with nothing to arrange draws no box - and what is in it keeps one.
 *
 * WHAT WENT WRONG
 *
 * `.filter-bar`, `.dt-filters` and `.toolbar` are one shape: a bordered rail
 * divided into segments by hairlines, where each control gives up its own box
 * because the rail is drawing one. That is right when there is something to
 * divide. It was being drawn whatever was inside it, and measured across
 * thirty-six screens, FOURTEEN OF THE TWENTY RAILS IN THE PRODUCT HELD ONE OR
 * TWO SEGMENTS:
 *
 *     /patients          1244px  [a search box]
 *     /authorisations    1244px  [a search box]
 *     /deliveries        1278px  [a search box, "0"]
 *     /admin?tab=notices 1244px  ["Active only", "Raise a notice"]
 *
 * A 1,244-pixel bordered box around one tick, photographed on the counter
 * notices, with the complaint: "it's really better to remove the outer
 * component border than to poorly place the inner component."
 *
 * THE RULE, BOTH HALVES
 *
 *   1. Fewer than three segments, or a file drop in it, and the rail stands
 *      down: no border and no ground. It is a row, not an instrument.
 *   2. AND WHAT IS INSIDE GETS ITS BOX BACK. This half is the one that can be
 *      forgotten, and forgetting it is worse than the fault: a search box in
 *      a rail has no border of its own, so a rail that stands down without
 *      giving it one leaves letters floating on the page.
 *
 * Both are measured here, because the first is easy to see and the second is
 * easy to miss - a borderless search on a white card looks like a design
 * decision until somebody tries to find where to click.
 *
 * Run: node qa/a-rail-with-nothing-to-arrange-draws-no-box.mjs   (needs 5180)
 */
import { chromium } from "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core/index.mjs";

const EXE = "C:/Users/PC/AppData/Local/ms-playwright/chromium_headless_shell-1228/"
          + "chrome-headless-shell-win64/chrome-headless-shell.exe";
const BASE = process.env.RX_BASE || "http://localhost:5180";

const PAGES = [
  "/patients", "/repeats", "/suppliers", "/claim-recovery", "/dispensing-history",
  "/authorisations", "/deliveries", "/scripts", "/will-call", "/to-follows",
  "/stock", "/stock?tab=batches", "/stock?tab=movements", "/orders", "/leads",
  "/admin?tab=prices", "/admin?tab=notices", "/admin?tab=automation",
  "/admin?tab=backups", "/admin?tab=audit", "/stock-performance", "/branches",
];

const browser = await chromium.launch({ executablePath: EXE });
const page = await browser.newPage({ viewport: { width: 1600, height: 950 } });

await page.goto(`${BASE}/login`);
await page.waitForTimeout(1300);
const inputs = await page.locator("input").all();
if (inputs.length < 2) {
  console.log("cannot run: the sign-in page did not come up on " + BASE);
  process.exit(2);
}
await inputs[0].fill(process.env.RX_USER || "admin");
await inputs[1].fill(process.env.RX_PASS || "admin123");
await page.keyboard.press("Enter");
await page.waitForTimeout(2600);

/** Every rail on the page: what it holds, whether it drew a box, and whether
 *  the controls inside it have one. */
const READ = () => {
  const out = [];
  for (const rail of document.querySelectorAll(".filter-bar, .dt-filters, .toolbar")) {
    const r = rail.getBoundingClientRect();
    if (!r.width) continue;
    const kids = [...rail.children].filter((k) => k.getBoundingClientRect().width > 0);
    const cs = getComputedStyle(rail);
    const boxed = parseFloat(cs.borderTopWidth) > 0
      && cs.borderTopStyle !== "none"
      && cs.borderTopColor !== "rgba(0, 0, 0, 0)";
    /* A control that a person types into or opens. A tick is not one: it has
       never had a box of its own and must not be given one. */
    const controls = [...rail.querySelectorAll("input, .sel-trigger, .df")]
      .filter((c) => !c.matches('input[type="checkbox"], input[type="radio"]'))
      .filter((c) => c.getBoundingClientRect().width > 0)
      .map((c) => {
        const ccs = getComputedStyle(c);
        return {
          what: c.className || c.tagName.toLowerCase(),
          bordered: parseFloat(ccs.borderTopWidth) > 0
            && ccs.borderTopStyle !== "none"
            && ccs.borderTopColor !== "rgba(0, 0, 0, 0)",
        };
      });
    out.push({
      cls: rail.className.split(" ")[0],
      w: Math.round(r.width),
      n: kids.length,
      drop: Boolean(rail.querySelector(":scope > .fd")),
      boxed,
      controls,
      says: kids.map((k) => (k.textContent || "").trim().slice(0, 16)).filter(Boolean),
    });
  }
  return out;
};

const bad = [];
let rails = 0, stoodDown = 0, keptTheBox = 0;

for (const path of PAGES) {
  await page.goto(`${BASE}${path}`, { waitUntil: "domcontentloaded" });
  await page.waitForTimeout(1900);
  for (const rail of await page.evaluate(READ)) {
    rails++;
    const shouldStandDown = rail.n < 3 || rail.drop;

    if (shouldStandDown) {
      stoodDown++;
      if (rail.boxed) {
        bad.push(`${path} .${rail.cls}: ${rail.w}px of border around `
          + `${rail.n} thing(s) ${JSON.stringify(rail.says)}. A rail with `
          + `nothing to divide is a box around a box`);
      }
      // THE HALF THAT IS EASY TO MISS.
      for (const c of rail.controls) {
        if (!c.bordered) {
          bad.push(`${path} .${rail.cls}: the rail stood down and "${c.what}" `
            + `inside it did not get its box back, so it is letters floating `
            + `on the page`);
        }
      }
    } else {
      keptTheBox++;
      if (!rail.boxed) {
        bad.push(`${path} .${rail.cls}: ${rail.n} segments and no border, so `
          + `the hairlines between them divide nothing`);
      }
    }
  }
}

console.log(`  ${bad.length ? "FAIL" : "ok  "} ${rails} rail(s) across `
  + `${PAGES.length} screens: ${stoodDown} stood down, ${keptTheBox} kept the box`);

// THE CHECK IS NOT VACUOUS. Put the border back on a rail that should not have
// one, and this must say so.
await page.goto(`${BASE}/patients`, { waitUntil: "domcontentloaded" });
await page.waitForTimeout(2000);
await page.addStyleTag({ content:
  ".filter-bar, .dt-filters, .toolbar { border: 1px solid #888 !important; }" });
await page.waitForTimeout(300);
const planted = (await page.evaluate(READ))
  .filter((r) => (r.n < 3 || r.drop) && r.boxed);
await browser.close();

if (!planted.length) {
  console.log("\nFAIL  the border was put back on a one-segment rail and this "
    + "reported nothing, so it cannot see the fault it exists for");
  process.exit(1);
}
console.log(`  ok   planted fault caught: .${planted[0].cls} at ${planted[0].w}px `
  + `around ${planted[0].n} thing(s)`);

if (bad.length) {
  console.log(`\nFAIL  ${bad.length} rail fault(s)\n`);
  for (const line of bad) console.log("  " + line);
  process.exit(1);
}
console.log("\nok    a rail draws a box only when it has something to divide, "
  + "and what is inside a rail that stood down keeps its own");
