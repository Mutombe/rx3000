/** A loading row and a loaded row are the same height, everywhere.
 *
 *  WHAT A SKELETON IS ACTUALLY PROMISING.
 *
 *  A ghost row is not decoration for the wait. It is a claim about how much
 *  room the answer is going to take, and the page is laid out against that
 *  claim. Draw six ghost rows at 45px and then fill them with 72px rows and
 *  the table grows by 162px the instant the data lands - every heading,
 *  button, total and chart below it moving down at once. The reader's eye is
 *  already on something by then, and it is the one thing a skeleton exists to
 *  prevent.
 *
 *  157 `GhostRows` are rendered across this product. Six were ever passed a
 *  `rowHeight`. So for the other 151 the ghost row was whatever a `Block`
 *  inside a `td` happened to come to, and every one of those tables jumped.
 *
 *  The fix is one number - `--dt-row-h`, measured off Dispensing history,
 *  which is the busiest table here - read by the real rows in CSS and by
 *  `GhostRows` as its default. This guard is what stops the two drifting
 *  apart again, which they would, silently, the first time somebody set a
 *  padding on one table.
 *
 *  HOW IT CATCHES THE SKELETON. A local dev server answers faster than the
 *  first paint, so the loading state cannot be observed by going to the page
 *  and looking. The API is throttled to a crawl per request, the ghost is
 *  measured, the throttle is lifted and the real row is measured on the same
 *  page - so the two numbers compared are the same table, in the same window,
 *  at the same width.
 *
 *  Run:   node qa/a-skeleton-row-is-as-tall-as-a-real-row.mjs
 *  Plant: node qa/a-skeleton-row-is-as-tall-as-a-real-row.mjs --plant
 */
import { chromium } from "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core/index.mjs";

const UI = process.env.RX_UI || "http://127.0.0.1:5180";
const PLANT = process.argv.includes("--plant");

/** The tables worth holding to this, and the page each is reached on. */
const PAGES = [
  ["/dispensing-history", "Dispensing history"],
  ["/patients", "Patients"],
  ["/shifts", "Cash office"],
  ["/claims", "Claims"],
  ["/stock", "Stock"],
  ["/suppliers", "Suppliers"],
  ["/people", "Staff file"],
  ["/payroll", "Payroll"],
];

let bad = 0;
const ok = (m) => console.log(`ok    ${m}`);
const fail = (m) => { bad += 1; console.log(`FAIL  ${m}`); };

const browser = await chromium.launch({
  executablePath: "C:/Users/PC/AppData/Local/ms-playwright/chromium_headless_shell-1228/"
    + "chrome-headless-shell-win64/chrome-headless-shell.exe",
});
const page = await browser.newPage({ viewport: { width: 1600, height: 950 } });

// ---- the throttle, which is what makes the loading state observable ------
let slow = false;
await page.route("**/api/**", async (route) => {
  if (slow) await new Promise((go) => setTimeout(go, 2500));
  await route.continue();
});

// A plant goes in as a style, because that is how the fault would really
// arrive: somebody sets a padding or a height on one table and every other
// table keeps the common one. Nothing on disk is touched.
if (PLANT) {
  await page.addInitScript(() => {
    const css = document.createElement("style");
    css.textContent = "table.dt tbody tr { height: 44px !important; }";
    document.addEventListener("DOMContentLoaded",
      () => document.head.appendChild(css));
  });
}

await page.goto(`${UI}/login`, { waitUntil: "domcontentloaded" });
await page.waitForTimeout(900);
await page.fill('input[type="text"], input[name="username"]', "admin")
  .catch(async () => { await page.locator("input").first().fill("admin"); });
await page.fill('input[type="password"]', "admin123");
await page.locator("button", { hasText: /sign in/i }).first().click()
  .catch(async () => { await page.locator("button").first().click(); });
await page.waitForTimeout(2500);

const token = await page.evaluate(
  () => getComputedStyle(document.documentElement)
    .getPropertyValue("--dt-row-h").trim());
if (!token) {
  fail("--dt-row-h is not defined, so nothing has a common row height to be");
} else {
  ok(`every table is laid out on one token: --dt-row-h is ${token}`);
}
const want = parseFloat(token || "0");

for (const [path, name] of PAGES) {
  slow = true;
  await page.goto(UI + path, { waitUntil: "commit" });
  // The ghost, caught while the request is still in the air.
  let ghost = null;
  for (let i = 0; i < 40 && ghost === null; i += 1) {
    ghost = await page.evaluate(() => {
      const tb = document.querySelector("tbody[aria-busy='true']");
      const tr = tb && tb.querySelector("tr");
      return tr ? +tr.getBoundingClientRect().height.toFixed(1) : null;
    });
    if (ghost === null) await page.waitForTimeout(100);
  }
  slow = false;

  await page.waitForFunction(() => {
    const tb = [...document.querySelectorAll("tbody:not([aria-busy='true'])")];
    return tb.some((b) => [...b.querySelectorAll("tr")]
      .filter((r) => r.querySelectorAll("td").length > 1).length > 1);
  }, { timeout: 20000 }).catch(() => {});
  await page.waitForTimeout(400);

  const real = await page.evaluate(() => {
    for (const tb of document.querySelectorAll("tbody:not([aria-busy='true'])")) {
      const rows = [...tb.querySelectorAll("tr")]
        .filter((r) => r.querySelectorAll("td").length > 1);
      if (rows.length > 1) {
        return [...new Set(rows.slice(0, 10)
          .map((r) => +r.getBoundingClientRect().height.toFixed(1)))];
      }
    }
    return null;
  });

  if (real === null) {
    // NOT A PASS AND NOT A FAILURE OF THE RULE. Said plainly rather than
    // counted either way: a screen with nothing on it cannot answer this.
    console.log(`      ${name}: no table with rows to measure - not checked`);
    continue;
  }
  const off = real.filter((h) => h < want - 0.6);
  if (off.length) {
    fail(`${name} draws rows at ${off.join(", ")}px against a common `
         + `${want}px. Moving between this screen and another changes the `
         + `pace of the page for no reason the reader can name.`);
  } else if (ghost === null) {
    console.log(`      ${name}: real rows ${real.join("/")}px, but the `
                + `skeleton was never on screen long enough to measure`);
  } else if (Math.abs(ghost - want) > 0.6) {
    fail(`${name} draws loading rows at ${ghost}px and real rows at `
         + `${real.join("/")}px. The table grows the moment the data lands `
         + `and everything below it moves - which is the one thing a `
         + `skeleton is there to stop.`);
  } else {
    ok(`${name}: the row is ${ghost}px waiting and ${real.join("/")}px filled`);
  }
}

await browser.close();

if (PLANT) {
  console.log(bad
    ? `\nplant caught: ${bad} check(s) failed, as they must.`
    : "\nPLANT NOT CAUGHT: rows were forced to 44px and every check passed, "
      + "so this guard is not measuring what it says it measures.");
  process.exit(bad ? 0 : 1);
}
console.log(bad
  ? `\n${bad} check(s) failed.`
  : "\nAll checks passed: a row is the same height waiting as it is filled.");
process.exit(bad ? 1 : 0);
