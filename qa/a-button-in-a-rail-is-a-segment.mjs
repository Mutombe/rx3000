/* A BUTTON IN A RAIL IS A SEGMENT, NOT A BOX INSIDE A BOX.
 *
 *    node qa/a-button-in-a-rail-is-a-segment.mjs            (needs 5180)
 *    node qa/a-button-in-a-rail-is-a-segment.mjs --plant
 *
 * WHY THIS IS GUARDED RATHER THAN JUST FIXED.
 *
 * A rail is drawn as ONE bordered box with hairlines between its parts. The
 * rule has been written in `styles.css` since the rails were built, and for
 * months every control obeyed it except the buttons, which kept a full
 * outline and a white fill. The result, on the day book and fourteen other
 * screens, was a square-cornered white box inside a rounded white rail -
 * reported with a screenshot, twice, as "an inner border that looks like it
 * has sharp corners while its outer border has curved corners".
 *
 * It was never noticed because NOTHING WAS BROKEN. Every button worked,
 * every rail was the right width, and no other guard looks at whether a
 * control draws an edge. A rule that only lives in a comment is a rule that
 * is already drifting, which is why it now lives in a test.
 *
 * WHAT IS ALLOWED ABOVE THE RULE. One action per rail may be filled: the
 * primary. That is the whole point of the supplier statement bar - a single
 * blue Download at the far end and everything left of it quiet - and it is
 * what this change copied. So a filled button is checked to be a PRIMARY
 * one, not merely tolerated.
 */
import { chromium } from "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core/index.mjs";

/* The same headless shell every other .mjs guard in this folder drives. */
const EXE = "C:/Users/PC/AppData/Local/ms-playwright/chromium_headless_shell-1228/chrome-headless-shell-win64/chrome-headless-shell.exe";

const BASE = "http://localhost:5180";
const PAGES = ["/till-expenses", "/cashbook", "/expenses", "/credit-accounts",
               "/scripts", "/dispensing-history", "/patients", "/suppliers"];
const PLANT = process.argv.includes("--plant");

/* Transparent in every spelling a browser may hand back. */
const clear = (c) => c === "transparent" || /rgba\(0, 0, 0, 0\)/.test(c)
                  || /, 0\)$/.test(c);

/* THE PLANT puts a quiet button's outline back - the exact state the
 * product shipped in until this release. If the guard still passes with
 * this applied, it is not reading what it claims to read.
 *
 * It is added with `addStyleTag` and given a tick, NOT appended inside the
 * reading function. Appending a sheet and calling getComputedStyle in the
 * same synchronous block hands back the value from BEFORE the sheet: the
 * first version of this plant did exactly that, reported every button
 * still transparent, and the guard announced a clean pass over a page it
 * had just broken. See `page-evaluate-is-another-world`. */
const PLANT_CSS = `:is(.filter-bar,.dt-filters,.toolbar) > .btn:not(.primary)
  { background: #fff !important; border-color: #ccc !important }`;

const READ = () => {
  const out = [];
  for (const rail of document.querySelectorAll(
         ".filter-bar, .dt-filters, .toolbar")) {
    for (const el of rail.children) {
      /* `.exp` is a span wrapping its own button, so the button is what
         draws, not the span. Everything else is checked as it stands. */
      const btn = el.matches(".btn, button") ? el
                : el.matches(".exp") ? el.querySelector(".btn, button") : null;
      if (!btn) continue;
      const cs = getComputedStyle(btn);
      out.push({
        cls: (btn.className || "").toString(),
        inExp: el.matches(".exp"),
        text: btn.innerText.trim().replace(/\s+/g, " ").slice(0, 22),
        bg: cs.backgroundColor, bc: cs.borderTopColor,
        bw: parseFloat(cs.borderTopWidth) || 0,
      });
    }
  }
  return out;
};

const browser = await chromium.launch({ executablePath: EXE });
const page = await browser.newPage({ viewport: { width: 1600, height: 1000 } });

/* SIGN IN FIRST, or every page is the login screen and the guard reads
   nought rails and calls that a pass - which is exactly what it did the
   first time it ran. The count is asserted below for that reason. */
await page.goto(`${BASE}/login`);
await page.waitForTimeout(1300);
const inputs = await page.locator("input").all();
if (inputs.length < 2) {
  console.log("cannot run: the sign-in page did not come up on " + BASE);
  await browser.close();
  process.exit(2);
}
await inputs[0].fill(process.env.RX_USER || "admin");
await inputs[1].fill(process.env.RX_PASS || "admin123");
await page.keyboard.press("Enter");
await page.waitForTimeout(2600);

const boxes = [];
const blues = [];
let seen = 0, rails = 0;

for (const path of PAGES) {
  await page.goto(`${BASE}${path}`, { waitUntil: "domcontentloaded" });
  await page.waitForTimeout(2200);
  rails += await page.evaluate(() =>
    document.querySelectorAll(".filter-bar,.dt-filters,.toolbar").length);
  if (PLANT) {
    await page.addStyleTag({ content: PLANT_CSS });
    await page.waitForTimeout(250);
  }
  for (const b of await page.evaluate(READ)) {
    seen++;
    const filled = !clear(b.bg);
    const outlined = b.bw > 0 && !clear(b.bc);
    /* An Export is the rail's primary by the stylesheet rather than by its
       class list, so it counts as one. */
    const isPrimary = /\bprimary\b|\bdanger\b/.test(b.cls) || b.inExp;
    if (isPrimary) { if (filled) blues.push(`${path} "${b.text}"`); continue; }
    if (filled || outlined) {
      boxes.push(`${path} "${b.text}" draws `
        + `${filled ? `a fill (${b.bg})` : ""}${filled && outlined ? " and " : ""}`
        + `${outlined ? `an outline (${b.bw}px ${b.bc})` : ""}`
        + ` inside the rail's own box`);
    }
  }
}
await browser.close();

const check = (ok, said, why) => {
  console.log(`  ${ok ? "ok  " : "FAIL"} ${said}`);
  if (!ok) console.log(`       ${why}`);
  return ok;
};

console.log();
/* A COUNT OF NOUGHT IS NOT A PASS. The first run of this guard reported
   "0 button(s) across 0 rail(s)" and called itself clean, because the
   session had not signed in and every page was the login screen. A test
   whose subject is absent agrees with whatever it is asked. */
let fine = check(rails >= PAGES.length,
  `every page put up a rail to read (${rails} across ${PAGES.length})`,
  `only ${rails} rail(s) were found. Either the session is not signed in `
  + `or ${BASE} is not serving this product - nothing below was measured`);
fine = check(seen > 0,
  `${seen} button(s) found inside those rails`,
  "not one rail held a button, so the rule this guard exists for was "
  + "never exercised") && fine;
fine = check(boxes.length === 0,
  `${seen} button(s) across ${rails} rail(s) draw no box of their own`,
  boxes.join("\n       ")) && fine;
fine = check(blues.length > 0,
  `a rail's action is filled, so the instrument has one end`,
  "not one rail carried a filled action. The supplier statement bar this "
  + "was asked to copy is one blue Download at the far end with everything "
  + "quiet to its left - quiet everywhere is only half of it") && fine;

console.log();
console.log(fine
  ? `  A rail reads as one instrument. ${blues.length} filled action(s): `
    + blues.join(", ")
  : "  A box inside a box is what was reported, twice, with a screenshot.");
process.exit(fine ? 0 : 1);
