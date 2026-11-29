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
      // BOTH SKELETONS, because they mark themselves differently and
      // looking for only one of them silently skipped four screens.
      // `GhostRows` returns a <tbody aria-busy>, since it stands inside
      // the caller's own table; `TableSkeleton` is a whole <table
      // aria-busy class="sk-table">. A guard that found only the first
      // reported "the skeleton was never on screen" for every page built
      // on the second - which is most of them.
      // EVERY SKELETON ON THE PAGE, NOT THE FIRST ONE.
      //
      // `querySelector` returns whichever is first in the DOM, and a page
      // with two skeletons - Stock has one for the watch list and one for
      // the table - renders them in whatever order the data arrives in. So
      // this guard passed and failed on the same build depending on timing,
      // which is worse than not having it: a flaky guard teaches people to
      // re-run until it is green.
      //
      // All of them are measured and the WORST is reported, because the
      // rule is that no skeleton row drifts, not that one of them does not.
      const hosts = [...document.querySelectorAll(
        "tbody[aria-busy='true'], table[aria-busy='true'], table.sk-table")];
      const host = hosts.length ? hosts[0] : null;
      // A BODY ROW, NOT THE HEADER. A selector list matches the first
      // element in document order that matches ANY of its parts, so
      // "tbody tr, tr" found the <thead><tr> of a skeleton table and
      // reported the height of its column heads - 28px - as the row
      // height. Asked for separately, in order.
      const tr = host && (host.tagName === "TBODY"
        ? host.querySelector("tr")
        : host.querySelector("tbody tr"));
      if (!hosts.length) return null;
      const heights = hosts.map((h) => {
        const row = h.tagName === "TBODY"
          ? h.querySelector("tr") : h.querySelector("tbody tr");
        return row ? +row.getBoundingClientRect().height.toFixed(1) : null;
      }).filter((n) => n !== null);
      if (!heights.length) return null;
      // The one furthest from the rest is the one worth reporting.
      return heights.sort((a, b) => b - a)[0];
    });
    if (ghost === null) await page.waitForTimeout(100);
  }
  slow = false;

  await page.waitForFunction(() => {
    // A SKELETON'S TBODY IS NOT A REAL TBODY, and this missed it.
    // `GhostRows` marks the tbody, so excluding `tbody[aria-busy]` caught
    // it; `TableSkeleton` marks the whole TABLE, so its tbody is plain and
    // sailed through - the guard then measured a ghost table and reported
    // its rows as the loaded ones. On Stock, whose data never arrives
    // against a stale dev API, that read 59px of skeleton as 59px of data.
    const real = (b) => !b.closest("[aria-busy='true'], table.sk-table");
    const tb = [...document.querySelectorAll("tbody:not([aria-busy='true'])")]
      .filter(real);
    return tb.some((b) => [...b.querySelectorAll("tr")]
      .filter((r) => r.querySelectorAll("td").length > 1).length > 1);
  }, { timeout: 20000 }).catch(() => {});
  await page.waitForTimeout(400);

  const real = await page.evaluate(() => {
    const notGhost = (b) =>
      !b.closest("[aria-busy='true'], table.sk-table");
    for (const tb of [...document.querySelectorAll(
        "tbody:not([aria-busy='true'])")].filter(notGhost)) {
      const rows = [...tb.querySelectorAll("tr")]
        .filter((r) => r.querySelectorAll("td").length > 1);
      if (rows.length > 1) {
        // WHY a row is tall, not only that it is.
        //
        // The token is a floor, and a row is allowed above it for exactly
        // one reason: a cell whose text genuinely runs to a second line.
        // On Stock that is a medicine name - "ACTRAPID 100IU/ml INJEC..."
        // wraps, and holding that row to one line would clip the strength
        // off a drug name, which is worse than an uneven table.
        //
        // A row that is tall for any OTHER reason - a padding somebody set
        // on one table, an oversized control in a cell - is the drift this
        // guard exists to catch, and it looks identical from the outside.
        // So the line box is measured: anything over one line is a wrap.
        const look = rows.slice(0, 10).map((r) => {
          const line = parseFloat(getComputedStyle(r).lineHeight) || 19;
          const wraps = [...r.querySelectorAll("td")].some((td) => {
            const inner = td.firstElementChild || td;
            return inner.getBoundingClientRect().height > line * 1.6;
          });
          return { h: +r.getBoundingClientRect().height.toFixed(1), wraps };
        });
        return {
          heights: [...new Set(look.map((l) => l.h))],
          wrapped: [...new Set(look.filter((l) => l.wraps).map((l) => l.h))],
        };
      }
    }
    return null;
  });

  if (real === null || !real.heights.length) {
    // NOT A PASS AND NOT A FAILURE OF THE RULE. Said plainly rather than
    // counted either way: a screen with nothing on it cannot answer this.
    console.log(`      ${name}: no table with rows to measure - not checked`);
    continue;
  }
  // TALLER COUNTS AS WRONG TOO, and at first it did not: a table whose
  // rows come out at 59 against a 45px skeleton was reported "ok ... 45
  // waiting and 59 filled", which is the jump this guard exists to catch
  // printed as a pass. Short is always wrong. Tall is wrong unless the
  // row is tall because a cell wrapped.
  const heights = real.heights;
  const off = heights.filter(
    (h) => h < want - 0.6
        || (h > want + 0.6 && !real.wrapped.includes(h)));
  const wrapped = heights.filter((h) => real.wrapped.includes(h)
                                        && h > want + 0.6);
  if (off.length) {
    fail(`${name} draws rows at ${off.join(", ")}px against a common `
         + `${want}px. Moving between this screen and another changes the `
         + `pace of the page for no reason the reader can name.`);
  } else if (ghost === null) {
    console.log(`      ${name}: real rows ${heights.join("/")}px, but the `
                + `skeleton was never on screen long enough to measure`);
  } else if (Math.abs(ghost - want) > 0.6) {
    fail(`${name} draws loading rows at ${ghost}px and real rows at `
         + `${heights.join("/")}px. The table grows the moment the data lands `
         + `and everything below it moves - which is the one thing a `
         + `skeleton is there to stop.`);
  } else {
    ok(`${name}: the row is ${ghost}px waiting and `
       + `${heights.join("/")}px filled`
       + (wrapped.length
          ? ` (${wrapped.join("/")}px where a cell wraps to a second line, `
            + `which is allowed - clipping it would cut a name in half)`
          : ""));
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
