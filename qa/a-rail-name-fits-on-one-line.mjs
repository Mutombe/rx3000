/* A RAIL NAME FITS ON ONE LINE, WITH ITS PIN AND ITS COUNT BESIDE IT.
 *
 *    node qa/a-rail-name-fits-on-one-line.mjs            (needs 5180)
 *    node qa/a-rail-name-fits-on-one-line.mjs --plant
 *
 * WHY THIS IS MEASURED AND NOT EYEBALLED.
 *
 * `.nav a` is `height: var(--control)` - a fixed 44px row - and `.nav-label`
 * had no layout rule anywhere in `styles.css`. A flex item's default is
 * `min-width: auto`, "never shrink below my own text", so a long name did not
 * truncate: it held its width and shoved the pin and the count off the end of
 * the row, and at narrower rails it wrapped inside a box with no room for a
 * second line.
 *
 * WHAT THE ARITHMETIC MISSES, AND IT IS MOST OF THE BUDGET. Every row carries
 * a `.nav-pin` at `opacity: 0`. It is invisible and it is still 20px wide,
 * `flex: 0 0 auto`, and with its margin and the row's gap it takes 36px off
 * every name in the rail whether anybody hovers it or not. The rail is 248px;
 * the row inside it is 213px; a name actually gets 121px, or 85px once its
 * row also carries a count.
 *
 * SO THE ROWS THAT CARRY A COUNT ARE THE ONES THAT MATTER, and this guard
 * does not guess which those are. It reads them out of
 * `backend/app/services/nav_counts.py`, the one place that decides, and
 * badges exactly those. Add a route there and this guard starts demanding
 * that route's name fit, which is the point: the person adding a count is
 * editing a service in `backend/` and has no reason to think they have
 * changed the look of the sidebar.
 *
 * WHAT IS CHECKED
 *
 * 1. Every name is `white-space: nowrap`. Wrapping in a fixed row is not a
 *    degradation, it is a fault, and this is the rule that forbids it at any
 *    rail width, any zoom and in any translation.
 * 2. No name is truncated as the rail is actually drawn, at the default
 *    width, with the counts the product really serves.
 *
 * NOT CHECKED: the 200px minimum `useRailWidth` lets somebody drag to.
 * Thirteen names cannot fit there with no badge at all, and shortening every
 * one to clear it would leave a rail of stubs. That case is answered by rule
 * 1 - an ellipsis is readable and the full name is in the row's `aria-label`.
 *
 * Counting lines with `Range.getClientRects()` is NOT how this reads, and
 * the first version of it did: under `overflow: hidden` a range returns a
 * second rect for the CLIPPED FRAGMENT, so every truncated name reported
 * itself as two lines and the guard blamed wrapping that was not happening.
 * Truncation is the thing that can be seen and the thing that is measured.
 */
import { readFileSync } from "node:fs";
import { chromium } from "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core/index.mjs";

const EXE = "C:/Users/PC/AppData/Local/ms-playwright/chromium_headless_shell-1228/chrome-headless-shell-win64/chrome-headless-shell.exe";

const BASE = "http://localhost:5180";
const RAIL = 248;            /* `--rail` in styles.css: the default width. */
const PLANT = process.argv.includes("--plant");

/* The routes the server really puts a number beside, read from the one place
   that decides rather than copied into a list here that would go stale. */
const COUNTS = new URL("../backend/app/services/nav_counts.py", import.meta.url);
const counted = [...readFileSync(COUNTS, "utf8").matchAll(/"(\/[a-z0-9/-]+)"/g)]
  .map((m) => m[1]);

let bad = 0;
const say = (ok, line) => { if (!ok) bad++; console.log(`  ${ok ? "ok  " : "FAIL"} ${line}`); };

const browser = await chromium.launch({ executablePath: EXE });
const page = await browser.newPage({ viewport: { width: 1600, height: 1000 } });

/* SIGN IN FIRST, or every `.nav-label` query returns nought and the guard
   calls that a pass. The count is asserted below for that reason. */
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

/* THE PLANT restores the longest name this release shortened, on a row that
 * really does carry a count. If the guard still passes with "Patient
 * Adherence" back in the rail, it is not reading what it claims to.
 *
 * Applied and given a tick before anything is measured, for the reason
 * `page-evaluate-is-another-world` records. */
const setUp = await page.evaluate(([rail, counted, plant]) => {
  document.documentElement.style.setProperty("--rail-user", rail + "px");
  document.querySelectorAll(".shell").forEach((s) => s.classList.remove("is-collapsed"));

  for (const to of counted) {
    for (const a of document.querySelectorAll(`.nav a[href$="${to}"]`)) {
      if (a.querySelector(".nav-count")) continue;
      const b = document.createElement("span");
      b.className = "nav-count";
      b.textContent = "999";
      a.appendChild(b);
    }
  }
  /* What matters is how many rows END UP carrying a number, not how many
     this guard had to add: on a database with real work in it some of them
     already have one, and counting only the additions reported two. */
  const badged = document.querySelectorAll(".nav a:has(.nav-count)").length;

  let planted = "";
  if (plant) {
    const el = [...document.querySelectorAll(".nav-label")]
      .find((n) => n.textContent.trim() === "Adherence");
    if (el) { el.textContent = "Patient Adherence"; planted = "Adherence"; }
  }
  return { badged, planted };
}, [RAIL, counted, PLANT]);

await page.waitForTimeout(400);

const read = await page.evaluate(() => {
  const rail = Math.round(document.querySelector(".sidebar").getBoundingClientRect().width);
  const names = [];
  document.querySelectorAll(".nav-label").forEach((el) => {
    const row = el.closest("a");
    names.push({
      text: el.textContent.trim(),
      wrap: getComputedStyle(el).whiteSpace,
      /* Wider than its box is a name the reader cannot finish. */
      over: el.scrollWidth - el.clientWidth,
      room: el.clientWidth,
      counted: !!(row && row.querySelector(".nav-count")),
    });
  });
  return { rail, names };
});

console.log(`\na rail name fits on one line${PLANT ? "  [--plant]" : ""}\n`);

/* NON-VACUITY FIRST. Each of these has silently turned a real run into an
   empty one at some point in this folder's history. */
say(read.names.length >= 60,
    `there is a rail to read (${read.names.length} names)`);
say(counted.length >= 10,
    `nav_counts names the rows that carry a number (${counted.length} routes)`);
say(setUp.badged >= 8,
    `those rows were given one to make room for (${setUp.badged} badged)`);
say(read.rail === RAIL,
    `the rail is at its default width (${read.rail}px, wanted ${RAIL}px)`);
if (PLANT) {
  say(setUp.planted === "Adherence", "the plant found its name to lengthen");
}

const loose = read.names.filter((n) => n.wrap !== "nowrap");
say(loose.length === 0,
    `every name is forbidden to wrap (${loose.length} may)`);
for (const n of loose) console.log(`         "${n.text}" is white-space: ${n.wrap}`);

const cut = read.names.filter((n) => n.over > 1);
say(cut.length === 0,
    `no name is truncated at the default width (${cut.length} were)`);
for (const n of cut) {
  console.log(`         "${n.text}" wants ${n.over}px more than its ${n.room}px`
              + (n.counted ? "  (its row carries a count)" : ""));
}

/* Not a failure, but the number somebody renaming a screen wants to see. */
const tight = read.names.filter((n) => n.over <= 1)
  .sort((a, b) => a.room - b.room).slice(0, 3);
console.log(`\n  tightest that still fit: `
  + tight.map((n) => `"${n.text}" in ${n.room}px`).join(", "));

await browser.close();
console.log(`\n  ${bad ? bad + " failed" : "all ok"}`);
process.exit(bad ? 1 : 0);
