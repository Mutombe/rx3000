/** No button may be cut off by the column it sits in.
 *
 *  This has now been decided three times and reversed twice. Action cells are
 *  meant to `clip`, not ellipsis: three dots at the end of a row of buttons read
 *  as a "more actions" menu, do nothing when clicked, and disguise the fact that
 *  a control has been sliced off at the cell edge. Two later stylesheet rules set
 *  `ellipsis` anyway — one of them directly beneath its own comment instructing
 *  the opposite, and the buttons went back to being unreachable.
 *
 *  A comment cannot defend a decision. This can: it measures each button against
 *  the cell it sits in and fails when one hangs outside, which is the thing that
 *  actually matters and the thing nobody can see by looking.
 *
 *      node qa/action-cells.mjs          # needs the dev server on :5180
 *
 *  IT MEASURED `button` TAGS, AND THAT IS HOW IT MISSED THE ONE THAT WAS
 *  REPORTED. Half the action cells in this product carry a react-router
 *  `<Link className="btn">`, which renders an `<a>`. This counted only
 *  `querySelectorAll("button")`, so a clipped LINK passed - and the very same
 *  blind spot was in the stylesheet, whose `:has(td.actions button + button)`
 *  ladder stopped counting at the anchor and handed the column a width for
 *  two controls when it held four. One oversight, written down twice, with
 *  the guard agreeing with the bug.
 *
 *  So it measures `.btn` now, which is what every one of these controls
 *  actually carries whatever element it came out as. On /suppliers that is
 *  the difference between "ok, 2 buttons" and Statement hanging 74px outside
 *  its cell with Retire 164px behind it.
 *
 *  AND IT READS EVERY ROW, not the first. A cell's contents change down a
 *  table - a retired wholesaler offers Restore where the others offer
 *  Retire, and Restore is the wider word - so the first row is the one case
 *  that proves least.
 */
import { chromium } from "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core/index.mjs";
const b = await chromium.launch({ executablePath: "C:/Users/PC/AppData/Local/ms-playwright/chromium_headless_shell-1228/chrome-headless-shell-win64/chrome-headless-shell.exe" });
const page = await b.newPage({ viewport: { width: 1500, height: 950 } });
await page.goto("http://localhost:5180/login"); await page.waitForTimeout(1200);
const i = await page.locator("input").all();
await i[0].fill("admin"); await i[1].fill("admin123");
await page.keyboard.press("Enter"); await page.waitForTimeout(3000);
const failures = [];
const PAGES = ["/will-call","/to-follows","/repeats","/claims-held","/payables","/deliveries",
               "/laybys","/orders","/remittances?tab=advices","/recall","/shifts","/reminders",
               // Four controls with long words on them, one of them a link.
               // This is the page the whole blind spot was found on.
               "/suppliers","/credit-accounts","/stock-performance","/rfqs"];
console.log("ACTION cells only — text-overflow, and whether a real button is clipped:\n");
for (const p of PAGES) {
  await page.goto("http://localhost:5180" + p, { waitUntil: "domcontentloaded" });
  await page.waitForTimeout(3600);
  const r = await page.evaluate(() => {
    const cells = [...document.querySelectorAll("td.actions, td.lb-actions")];
    if (!cells.length) return null;
    const cs = getComputedStyle(cells[0]);
    // A CONTROL, NOT A `<button>`. An `<a class="btn">` is a button to
    // everybody except a selector that asks for the tag name.
    // `querySelectorAll` already returns each element once, however many of
    // the selectors it matches, so a `<button class="btn">` counts as one.
    const controls = td => [...td.querySelectorAll("button, .btn")];
    let worst = 0, most = 0;
    const clipped = [];
    for (const td of cells) {
      const tr = td.getBoundingClientRect();
      const here = controls(td);
      most = Math.max(most, here.length);
      worst = Math.max(worst, td.scrollWidth - td.clientWidth);
      for (const x of here) {
        if (x.getBoundingClientRect().right > tr.right + 1) {
          const said = x.textContent.trim() || x.getAttribute("aria-label")
            || x.getAttribute("title") || "an unnamed control";
          if (!clipped.includes(said)) clipped.push(said);
        }
      }
    }
    return { n: cells.length, overflow: cs.overflow, to: cs.textOverflow,
             over: worst, btns: most, clipped };
  });
  if (!r) { console.log(`  —    ${p.padEnd(24)} no action cells`); continue; }
  const bad = r.clipped.length > 0;
  if (bad) failures.push(`${p}: ${r.clipped.join(" / ")}`);
  // An ellipsis on an action cell is the disguise itself, so it fails too —
  // even when nothing happens to be overflowing at this width today.
  if (r.to === "ellipsis") failures.push(`${p}: action cell still set to ellipsis`);
  console.log(`  ${bad ? "FAIL" : "ok  "} ${p.padEnd(24)} text-overflow:${r.to.padEnd(8)} ${String(r.over).padStart(4)}px over, ${r.btns} controls in the fullest cell${bad ? ", CLIPPED: " + r.clipped.join(" / ") : ""}`);
}
await b.close();
if (failures.length) {
  console.log("");
  console.log(failures.length + " failing:");
  for (const f of failures) console.log("  " + f);
} else {
  console.log("");
  console.log("no button is cut off");
}
process.exit(failures.length ? 1 : 0);
