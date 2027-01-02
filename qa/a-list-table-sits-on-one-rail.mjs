/* EVERY LIST TABLE SITS ON THE SAME RAIL, WHATEVER IS WRAPPED ROUND IT.
 *
 *    node qa/a-list-table-sits-on-one-rail.mjs            (needs 5180)
 *    node qa/a-list-table-sits-on-one-rail.mjs --plant
 *
 * WHY
 *
 * A card is padded 16px, and a table inside one is pulled back out by 12 -
 * the padding its own outer cells carry - so that the text in the first
 * column lands on the card's rail instead of 12px inside it, and a row reads
 * to the card's edges. That rule has been right for months. What it was not
 * was robust: it named `.card > .dt-scroll > table` and a handful of
 * siblings, so ANY div between the card and the table cancelled it outright,
 * and several screens put one there - `.refreshable` to carry a loading
 * tint, `.cu-scroll` to carry an overflow. Neither is a box anybody can see.
 *
 * Measured at 1680px across twelve list screens before the fix: the same
 * `table.dt` carried `margin: -12px` on Debtor Accounts, Suppliers, Orders,
 * Cash Book, Quotations, Will Call and Dispensing History, and `margin: 0`
 * on Patients, Scripts, Repeats and Till Expenses. A twelve-pixel step in
 * where a column starts, between screens that look like each other and are
 * read one after another. Reported with arrows drawn down both edges of two
 * of them: "we need to find everywhere that this is happening and fix it".
 *
 * So the rule is not "the margin is -12px" - that is the fix, and a guard
 * that restates the fix only proves somebody typed it. The rule is that
 * every one of these tables agrees with every other, and this counts the
 * distinct answers.
 */
import { chromium } from "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core/index.mjs";

const EXE = "C:/Users/PC/AppData/Local/ms-playwright/chromium_headless_shell-1228/chrome-headless-shell-win64/chrome-headless-shell.exe";
const BASE = "http://localhost:5180";
const PLANT = process.argv.includes("--plant");

/* Plain `.card` list screens. `.card.datatable` is deliberately the other
   way round - it has no padding of its own and its toolbar carries the inset,
   so its tables are pushed IN rather than pulled out - and it is not mixed
   in here. See the two blocks around `.card.datatable > table` in styles.css. */
const PAGES = ["/credit-accounts", "/patients", "/scripts", "/repeats",
               "/till-expenses", "/payables", "/orders", "/suppliers",
               "/cashbook", "/quotations", "/will-call", "/dispensing-history"];

let bad = 0;
const say = (ok, line, detail) => {
  if (!ok) bad++;
  console.log(`  ${ok ? "ok  " : "FAIL"} ${line}`);
  if (!ok && detail) for (const d of [].concat(detail)) console.log(`         ${d}`);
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
for (const p of PAGES) {
  await page.goto(BASE + p, { waitUntil: "domcontentloaded" });
  await page.waitForTimeout(1400);
  if (PLANT) {
    /* Exactly what the product did before: a wrapper swallows the pull.
       If every screen still agrees with this applied, nothing is measured. */
    await page.addStyleTag({ content:
      ".card > .refreshable > table, .card > .refreshable > .dt-scroll > table"
      + " { margin-left: 0 !important; margin-right: 0 !important }" });
    await page.waitForTimeout(200);
  }
  found[p] = await page.evaluate(() => {
    const t = document.querySelector("main .card table");
    if (!t) return null;
    const cs = getComputedStyle(t);
    return `${cs.marginLeft}|${cs.marginRight}`;
  });
}

console.log(`\na list table sits on one rail${PLANT ? "  [--plant]" : ""}\n`);

const read = Object.entries(found).filter(([, v]) => v);
say(read.length >= 10,
    `there are list tables to read (${read.length} of ${PAGES.length} screens)`,
    PAGES.filter((p) => !found[p]).map((p) => `${p} served no table`));

const answers = {};
for (const [p, v] of read) (answers[v] ||= []).push(p);
const kinds = Object.keys(answers);
say(kinds.length === 1,
    `every list table is positioned the same way (${kinds.length} distinct answer(s))`,
    kinds.map((k) => `${k}  <-  ${answers[k].join(", ")}`));

await browser.close();
console.log(`\n  ${bad ? bad + " failed" : "all ok"}`);
process.exit(bad ? 1 : 0);
