/* NOTHING SQUARE SITS IN A ROUNDED CORNER.
 *
 *    node qa/nothing-square-sits-in-a-rounded-corner.mjs          (needs 5180)
 *    node qa/nothing-square-sits-in-a-rounded-corner.mjs --plant
 *
 * WHY, AND WHY IT TOOK THREE REPORTS
 *
 * A filter rail is drawn as ONE bordered box with hairlines between its
 * parts, rounded at the corners. A segment at either end that paints its own
 * ground or draws its own edge with a square corner puts a sharp corner
 * inside a curved one, and that is what the eye catches:
 *
 *   "an inner border that looks like it has sharp corners while its outer
 *    border has curved corners"
 *   "the inner border does not curve, it looks like its sharp corner and
 *    goes straight without curving and yet its in a border that curves, AND
 *    ITS HAPPENING IN A LOT OF COMPONENTS IN THE UI"
 *
 * The first report was answered by taking the BORDERS off rail buttons, and
 * a comment was left in styles.css saying "nothing inside draws a corner
 * now, so there is nothing to disagree". That was true of borders and never
 * true of GROUNDS, which is the half anybody actually sees - so the fault
 * came back under a different class and was reported again.
 *
 * Swept across twenty screens, it was nine places on five of them: the word
 * in front of a range, the dim sentence at the tail, the Export's filled
 * blue button, and every quiet segment at either end the moment a pointer
 * lands on it and hover hands it a ground.
 *
 * So this does not look for a class. It walks every rounded, painted box on
 * the page, finds the children sitting hard against its inside corners, and
 * asks whether they are as round there as their parent is. A tenth place
 * wearing a name nobody has thought of yet is caught by the same walk.
 *
 * THE KNOWN EXCEPTION, STATED RATHER THAN HIDDEN. CSS can select the first
 * and last CHILD of a rail; it cannot select the child that happens to start
 * or end a WRAPPED LINE. A rail that has run onto two rows therefore has two
 * corner positions nothing can reach. There is one - the history rail - and
 * the answer to it is to stop that rail wrapping, which is its own piece of
 * work. It is allowed here by name and by count so that an eleventh place
 * cannot hide behind it.
 */
import { chromium } from "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core/index.mjs";

const EXE = "C:/Users/PC/AppData/Local/ms-playwright/chromium_headless_shell-1228/chrome-headless-shell-win64/chrome-headless-shell.exe";
const BASE = "http://localhost:5180";
const PLANT = process.argv.includes("--plant");

const PAGES = ["/dispensary-performance", "/stock", "/credit-accounts", "/patients",
  "/scripts", "/cashbook", "/till-expenses", "/orders", "/dispensing-history",
  "/quotations", "/payables", "/suppliers", "/will-call", "/repeats", "/expenses",
  "/reports", "/reconciliation", "/claiming", "/remittances", "/money-owed"];

/* A RAIL THAT HAS WRAPPED IS MEASURED, NOT EXCUSED BY NAME.
 *
 * `:first-child` and `:last-child` reach the ends of a rail's child list.
 * They do not reach the child that happens to START or END a wrapped LINE,
 * and CSS has no selector that does - so a rail on two rows has two corner
 * positions no rule can round.
 *
 * The history rail wraps at 1680px: 1,671px of segments in 1,516px of rail.
 * It was tempting to list it here by name, and that was wrong twice over.
 * It wrapped on one run and not the next depending on how long the branch
 * was called that day, so a fixed allowance made this guard flap; and a
 * named allowance is where the next fault hides.
 *
 * So the wrap is DETECTED on the page rather than declared in this file.
 * A wrapped rail's corners are set aside - nothing could have fixed them -
 * and the number of wrapped rails is asserted in its own right, because
 * that is the fault underneath and it is the one worth fixing. Note that a
 * wrapping flex container never shrinks its items to avoid wrapping; it
 * moves them. So the answer is fewer or narrower segments, not a shrink. */
const WRAPPED_RAILS_ALLOWED = 1;

let bad = 0;
const say = (ok, line, detail) => {
  if (!ok) bad++;
  console.log(`  ${ok ? "ok  " : "FAIL"} ${line}`);
  if (!ok && detail) for (const d of [].concat(detail)) console.log(`         ${d}`);
};

const LOOK = () => {
  const out = [];
  const num = (v) => parseFloat(v) || 0;
  const paints = (cs) => {
    const bg = cs.backgroundColor;
    const solid = bg && bg !== "transparent" && !/, *0\)$/.test(bg);
    const bw = num(cs.borderTopWidth) + num(cs.borderLeftWidth);
    const bc = cs.borderTopColor;
    const edged = bw > 0 && bc !== "transparent" && !/, *0\)$/.test(bc);
    return solid || edged;
  };
  for (const parent of document.querySelectorAll("main *")) {
    const pcs = getComputedStyle(parent);
    const pr = Math.min(num(pcs.borderTopLeftRadius), num(pcs.borderBottomLeftRadius));
    if (pr < 4 || !paints(pcs)) continue;
    if (pcs.overflow === "hidden" || pcs.overflowX === "hidden") continue;
    const pb = parent.getBoundingClientRect();
    if (pb.width < 160 || pb.height < 20) continue;
    for (const kid of parent.children) {
      const kb = kid.getBoundingClientRect();
      if (kb.width < 8 || kb.height < 8) continue;
      const kcs = getComputedStyle(kid);
      if (!paints(kcs)) continue;
      const atLeft = Math.abs(kb.left
        - (pb.left + num(pcs.paddingLeft) + num(pcs.borderLeftWidth))) <= 1.5;
      const atRight = Math.abs((pb.right - num(pcs.paddingRight)
        - num(pcs.borderRightWidth)) - kb.right) <= 1.5;
      if (!atLeft && !atRight) continue;
      const want = Math.max(0, pr - num(pcs.borderLeftWidth) - num(pcs.paddingLeft));
      const kr = atLeft
        ? Math.min(num(kcs.borderTopLeftRadius), num(kcs.borderBottomLeftRadius))
        : Math.min(num(kcs.borderTopRightRadius), num(kcs.borderBottomRightRadius));
      if (kr >= Math.min(want, pr) - 0.5) continue;
      /* A wrapped parent's corner positions are not its first and last
         child, so nothing in CSS could have rounded this one. Counted as a
         wrap below, not as a square corner somebody failed to fix. */
      const rows = new Set([...parent.children]
        .filter((c) => c.getBoundingClientRect().height > 1)
        .map((c) => Math.round(c.getBoundingClientRect().top)));
      if (rows.size > 1) { out.push({ wrapped: true }); continue; }
      out.push({
        side: atLeft ? "left" : "right",
        parent: (parent.className || "").toString().split(/\s+/).slice(0, 2).join(".").slice(0, 30)
          || parent.tagName,
        kid: (kid.className || "").toString().split(/\s+/).slice(0, 2).join(".").slice(0, 30)
          || kid.tagName,
        parentR: Math.round(pr), kidR: Math.round(kr),
      });
    }
  }
  return out;
};

const browser = await chromium.launch({ executablePath: EXE });
const page = await browser.newPage({ viewport: { width: 1680, height: 1000 } });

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

const found = {};
let railsSeen = 0;
for (const p of PAGES) {
  await page.goto(BASE + p, { waitUntil: "domcontentloaded" });
  await page.waitForTimeout(1400);
  if (PLANT) {
    /* Exactly what the product drew before: the end segments square again.
       Added as a sheet and given a tick, per `page-evaluate-is-another-world`. */
    await page.addStyleTag({ content:
      ":is(.filter-bar,.dt-filters,.toolbar) > :first-child,"
      + ":is(.filter-bar,.dt-filters,.toolbar) > :first-child > .btn,"
      + ":is(.filter-bar,.dt-filters,.toolbar) > :last-child,"
      + ":is(.filter-bar,.dt-filters,.toolbar) > :last-child > .btn"
      + " { border-radius: 0 !important }" });
    await page.waitForTimeout(220);
  }
  found[p] = await page.evaluate(LOOK);
  railsSeen += await page.evaluate(() =>
    document.querySelectorAll("main :is(.filter-bar, .dt-filters, .toolbar)").length);
}

console.log(`\nnothing square sits in a rounded corner${PLANT ? "  [--plant]" : ""}\n`);

/* NON-VACUITY: a sweep that visited nothing passes everything. */
say(railsSeen >= 12, `there are rails to walk (${railsSeen} across ${PAGES.length} screens)`);

const over = [];
let wrapped = 0;
let total = 0;
for (const [p, hits] of Object.entries(found)) {
  const square = hits.filter((h) => !h.wrapped);
  wrapped += hits.filter((h) => h.wrapped).length ? 1 : 0;
  total += square.length;
  if (square.length) {
    over.push(`${p}: `
      + square.map((h) => `${h.kid} ${h.side} ${h.kidR} in ${h.parent} ${h.parentR}`).join("; "));
  }
}
say(over.length === 0,
    `no end segment is squarer than the rail holding it (${total} found)`,
    over);

/* THE FAULT UNDERNEATH, counted on its own. A rail on two rows is untidy
   in its own right and it is also the only place the rule above cannot
   reach, so it is not allowed to grow quietly. */
say(wrapped <= WRAPPED_RAILS_ALLOWED,
    `no more rails have wrapped onto a second row than the one known to `
    + `(${wrapped} wrapped, ${WRAPPED_RAILS_ALLOWED} allowed)`,
    Object.entries(found).filter(([, h]) => h.some((x) => x.wrapped)).map(([p]) => p));

await browser.close();
console.log(`\n  ${bad ? bad + " failed" : "all ok"}`);
process.exit(bad ? 1 : 0);
