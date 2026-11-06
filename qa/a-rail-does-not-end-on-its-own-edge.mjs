/** Nothing in a rail is printed on the rail's own border, and the patient
 *  filters are one lane.
 *
 *      node qa/a-rail-does-not-end-on-its-own-edge.mjs    (needs 5180)
 *
 *  THE FAULT THIS EXISTS FOR
 *
 *  `.filter-bar`, `.dt-filters` and `.toolbar` are one shape: a bordered rail
 *  divided into segments by hairlines. Every segment carries its own padding,
 *  so the words in the middle of the rail sit clear of the rules either side
 *  of them. The two segments on the ends had nothing holding them off the
 *  rail's own border, and what sits on an end is almost always a word rather
 *  than a control: the count, "Overdue only", "Update selling prices", "Runs
 *  nightly at 23:30", "1 of 2 currencies have claims, kept apart".
 *
 *  Measured across the product, every rail had its last segment's letters
 *  against the border and most had the first one there too. It reads as text
 *  that overflowed rather than text that was placed.
 *
 *  WHY IT HAS TO BE MEASURED FROM THE BORDER, which is the mistake I made
 *  first. The obvious measurement is the child's offset inside the rail's
 *  content box, and that number is zero whatever the padding is, because the
 *  content box moves with the padding. It reported no change after the fix.
 *  The border is the edge a person sees the word sitting on, so the border is
 *  what the gap is measured from.
 *
 *  AND THE FILTERS BELOW IT. The patient list's nine filters wanted 1,350px
 *  against the 1,084 a 1440 laptop gives them, so they wrapped and the table
 *  began forty pixels further down on every screen a counter has. Shorter
 *  words fixed it; this holds them short.
 */
import { chromium } from "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core/index.mjs";

const EXE = "C:/Users/PC/AppData/Local/ms-playwright/chromium_headless_shell-1228/chrome-headless-shell-win64/chrome-headless-shell.exe";
const BASE = process.env.RX_BASE || "http://localhost:5180";

/** Pages that carry a rail, spread across the parts of the product. */
const PAGES = [
  "/patients", "/repeats", "/suppliers", "/claim-recovery",
  "/dispensing-history", "/authorisations", "/deliveries", "/scripts",
  "/will-call", "/to-follows",
];

/** Less than this and the word is on the border rather than near it. */
const CLEAR = 8;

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

/** Every rail on the page now, with the gap at each end. */
const READ = () => {
  const out = [];
  for (const rail of document.querySelectorAll(".filter-bar, .dt-filters, .toolbar")) {
    const kids = [...rail.children].filter((k) => k.getBoundingClientRect().width > 0);
    if (!kids.length) continue;
    const r = rail.getBoundingClientRect();
    const cs = getComputedStyle(rail);
    /* A RAIL THAT HAS STOOD DOWN HAS NO BORDER TO BE PRINTED ON.
       Fewer than three segments, or a file drop in it, and the rail draws no
       box at all - see "A RAIL WITH NOTHING TO ARRANGE IS NOT A RAIL" in
       styles.css, and the guard beside this one. Measured against a border
       that is not there, every one of those reads as a word sitting 0px from
       the edge, which is how this reported ten faults the moment the boxes
       came off. There is no edge. The gap it is asking about is the page's
       own margin, and that is not this file's question. */
    if (parseFloat(cs.borderLeftWidth) === 0
        || cs.borderLeftStyle === "none"
        || cs.borderLeftColor === "rgba(0, 0, 0, 0)") continue;
    // From the BORDER. See the note at the top of this file.
    const edge = {
      left: r.left + parseFloat(cs.borderLeftWidth),
      right: r.right - parseFloat(cs.borderRightWidth),
    };
    const first = kids[0].getBoundingClientRect();
    const last = kids[kids.length - 1].getBoundingClientRect();
    const name = (el) => (el.textContent || "").trim().slice(0, 30)
      || el.getAttribute("placeholder") || el.tagName.toLowerCase();
    out.push({
      cls: rail.className,
      left: Math.round(first.left - edge.left),
      right: Math.round(edge.right - last.right),
      first: name(kids[0]),
      last: name(kids[kids.length - 1]),
    });
  }
  return out;
};

const bad = [];
let seen = 0;
for (const path of PAGES) {
  await page.goto(`${BASE}${path}`, { waitUntil: "domcontentloaded" });
  await page.waitForTimeout(2200);
  for (const rail of await page.evaluate(READ)) {
    seen++;
    if (rail.left < CLEAR) {
      bad.push(`${path} .${rail.cls}: "${rail.first}" starts ${rail.left}px from `
        + `the rail's left border, so it is printed on it`);
    }
    if (rail.right < CLEAR) {
      bad.push(`${path} .${rail.cls}: "${rail.last}" ends ${rail.right}px from `
        + `the rail's right border, so it is printed on it`);
    }
  }
}
console.log(`  ${bad.length ? "FAIL" : "ok  "} ${seen} rail(s) across ${PAGES.length} `
  + `pages, ${bad.length} ending on an edge`);

// ---- the patient filters, which must stay one lane ----------------------
await page.goto(`${BASE}/patients`, { waitUntil: "domcontentloaded" });
await page.waitForTimeout(2400);
for (const w of [1440, 1600, 1920]) {
  await page.setViewportSize({ width: w, height: 950 });
  await page.waitForTimeout(600);
  const v = await page.evaluate(() => {
    const box = document.querySelector(".pt-views");
    if (!box) return null;
    const kids = [...box.querySelectorAll(".pt-view")];
    return {
      lanes: new Set(kids.map((k) => Math.round(k.getBoundingClientRect().top))).size,
      n: kids.length,
    };
  });
  if (!v) { console.log("  note  the patient filters are not on the page"); break; }
  const ok = v.lanes === 1;
  console.log(`  ${ok ? "ok  " : "FAIL"} patient filters at ${w}: `
    + `${v.n} in ${v.lanes} lane(s)`);
  if (!ok) {
    bad.push(`the patient list's ${v.n} filters take ${v.lanes} lanes at ${w}px. `
      + `They are read in one glance or they are two rows of something`);
  }
}

// THE CHECK IS NOT VACUOUS. Take the rail's end padding away and it must say so.
//
// ON DISPENSING HISTORY, not on repeats, which is where this used to plant.
// Repeats holds two segments, so its rail now stands down and draws no box,
// and the skip above - correctly - passes over it. Planting on a rail that is
// no longer a rail tested nothing and reported it as a failure. Dispensing
// history carries eight segments and keeps its border.
await page.setViewportSize({ width: 1600, height: 950 });
await page.goto(`${BASE}/dispensing-history`, { waitUntil: "domcontentloaded" });
await page.waitForTimeout(2400);
await page.addStyleTag({ content:
  ".filter-bar, .dt-filters, .toolbar { padding-inline: 0 !important; }" });
await page.waitForTimeout(400);
const planted = (await page.evaluate(READ)).filter((r) => r.left < CLEAR || r.right < CLEAR);
await browser.close();

if (!planted.length) {
  console.log("\nFAIL  the rail's end padding was taken away and this reported "
    + "nothing, so it cannot see the fault it exists for");
  process.exit(1);
}
console.log(`  ok   planted fault caught: "${planted[0].last}" at `
  + `${planted[0].right}px from the edge`);

if (bad.length) {
  console.log(`\nFAIL  ${bad.length} thing(s) sitting on an edge\n`);
  for (const line of bad) console.log("  " + line);
  process.exit(1);
}
console.log("\nok    every rail holds its two ends off its own border, and the "
  + "patient filters are one lane");
