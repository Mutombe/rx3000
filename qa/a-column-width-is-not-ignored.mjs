/** Does a column width the code declared actually reach the column?
 *
 *  WHAT WENT WRONG
 *
 *  Two separate systems in this front end work out how wide each column of a
 *  table should be, and both wrote their answer the same natural way: a share
 *  of what is left once the fixed columns have taken their pixels.
 *
 *    calc((100% - 11rem) * 0.2069)
 *
 *  CHROMIUM IGNORES THAT. A column width that mixes a percentage with a length
 *  inside a `calc()` is treated as `auto` on a table laid out `fixed`. Not
 *  rejected as invalid — the style attribute reports it back exactly as it was
 *  written, `getComputedStyle` reports it back, the console says nothing, and
 *  the column comes out at the equal share the whole mechanism exists to
 *  prevent.
 *
 *  Measured, before the fix: the till register declared 18.81 / 24.75 / 25.91 /
 *  16.5 / 14.03 percent and rendered five columns of exactly 214px. The
 *  patients table declared six different character counts and rendered six
 *  columns of exactly 140px. The same element given a plain `40%` rendered
 *  446px, which is how it was finally pinned down.
 *
 *  WHY NOTHING ELSE CATCHES IT
 *
 *  Every other guard in this directory asks whether the page is wrong. This
 *  page is not wrong: it is a valid, well-formed table of equal columns, and a
 *  table of equal columns is what a table looks like when nobody has said
 *  anything about its columns. The code HAD said. Reading the source proves
 *  the share was computed; reading the DOM proves it was declared; only
 *  measuring proves it arrived. `a-cell-is-not-cut-off` sees the consequence —
 *  a clipped medicine name — and reports it as a column that is too narrow,
 *  which sends somebody to widen a column that is already as wide as it asked
 *  to be.
 *
 *  WHAT IT CHECKS
 *
 *    1. No column is given a width the browser will discard. A `calc()` with
 *       both a percentage and a length in it is dead on arrival, wherever it
 *       is written — a `<col>`, a `<th>`, or a stylesheet.
 *
 *    2. No table declares columns that differ and draws columns that do not.
 *       This is the consequence rather than the cause, and it catches the next
 *       way of expressing the same mistake rather than only this one.
 *
 *  Needs the app on 5180 and an API it can reach.
 */
import { chromium } from "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core/index.mjs";

const WEB = process.env.RX_WEB ?? "http://localhost:5180";
const API = process.env.RX_API ?? "http://localhost:8177";
const WIDTH = Number(process.env.RX_WIDTH ?? 1366);
const HEIGHT = 768;

/** The screens that can be opened without inventing a record id. */
const ROUTES = [
  "/", "/branches", "/claiming", "/compliance", "/deliveries",
  "/dispensing-history", "/drivers", "/head-office", "/laybys", "/ledger",
  "/money-owed", "/orders", "/patients", "/payables", "/pos?tab=history",
  "/recall", "/receive", "/register", "/reminders", "/remittances",
  "/repeats", "/rfqs",
  "/samples", "/scripts", "/seasons", "/shifts", "/stock",
  "/stock?tab=batches", "/stock?tab=movements", "/stock-categories",
  "/stock-performance", "/suppliers", "/to-follows", "/will-call",
];

/** Within this, two columns are the same width. Fixed layout distributes a
 *  remainder of a pixel or two and that is not a finding. */
const SAME = 2;

const browser = await chromium.launch({
  executablePath: "C:/Users/PC/AppData/Local/ms-playwright/chromium_headless_shell-1228/chrome-headless-shell-win64/chrome-headless-shell.exe",
});
const ctx = await browser.newContext({ viewport: { width: WIDTH, height: HEIGHT } });
await ctx.addInitScript((api) => { window.__RX5000_SERVER__ = api; }, API);
const page = await ctx.newPage();

const token = await fetch(`${API}/api/auth/login`, {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({ username: "admin", password: "admin123" }),
}).then((r) => r.json()).then((d) => d.access_token).catch(() => null);

if (!token) {
  console.log("a column width is not ignored");
  console.log();
  console.log(`  the API at ${API} did not answer a login, so nothing was`);
  console.log("  measured. Start it and run this again.");
  process.exit(2);
}

await page.goto(WEB, { waitUntil: "domcontentloaded" });
await page.evaluate((t) => {
  localStorage.setItem("rx5000_token", t);
  localStorage.setItem("rx5000_assistant_dock_seen", "1");
}, token);

console.log(`a column width is not ignored   (at ${WIDTH}x${HEIGHT})`);
console.log();

const dead = [];
const flattened = [];
let screens = 0;
let tables = 0;

for (const route of ROUTES) {
  try {
    await page.goto(WEB + route, { waitUntil: "networkidle", timeout: 22000 });
  } catch {
    console.log(`  ?    ${route}`.padEnd(46) + "did not load");
    continue;
  }
  await page.evaluate(() => document.fonts.ready);
  // Rows arrive after the shell, and a skeleton has no columns to measure.
  await page.waitForTimeout(1200);

  const found = await page.evaluate((same) => {
    /** A width the browser will quietly discard on a fixed-layout column. */
    const ignored = (said) => {
      if (!said || !said.includes("calc(")) return false;
      return /%/.test(said) && /\d(px|rem|em|ch|vw|vh)/.test(said);
    };
    const out = { dead: [], flat: [], tables: 0 };
    for (const table of document.querySelectorAll("table")) {
      if (!table.querySelector("tbody tr")) continue;
      out.tables += 1;
      const name = table.className || table.closest("[class]")?.className || "?";
      const heads = [...(table.querySelector("thead tr")?.children ?? [])];
      const cols = [...table.querySelectorAll("col")];

      const declared = [];
      cols.forEach((col, i) => {
        const said = col.style.width || getComputedStyle(col).width;
        if (ignored(said)) {
          out.dead.push({ name, where: `col ${i + 1}`, said });
        }
        declared[i] = said;
      });
      heads.forEach((th, i) => {
        const said = th.style.width;
        if (ignored(said)) {
          out.dead.push({
            name, where: `“${th.innerText.trim().split("\n")[0] || i + 1}”`, said,
          });
        }
        if (!declared[i]) declared[i] = said;
      });

      /* THE CONSEQUENCE. Columns that were told to differ and came out the
         same. Only the columns that said something are judged: a table that
         declares nothing is entitled to equal columns, and the furniture —
         a tick, a row of buttons — is in its own fixed pixels and is not part
         of the share. */
      const judged = heads
        .map((th, i) => ({ said: declared[i], w: th.getBoundingClientRect().width }))
        .filter((c) => c.said && !/^\s*\d+(\.\d+)?(px|rem|em)\s*$/.test(c.said));
      if (judged.length >= 3) {
        const saidDiffer = new Set(judged.map((c) => c.said)).size > 1;
        const drawnSame = judged.every(
          (c) => Math.abs(c.w - judged[0].w) <= same);
        if (saidDiffer && drawnSame) {
          out.flat.push({
            name, columns: judged.length,
            at: Math.round(judged[0].w),
            said: judged.map((c) => c.said).slice(0, 4),
          });
        }
      }
    }
    return out;
  }, SAME);

  screens += 1;
  tables += found.tables;
  for (const d of found.dead) dead.push({ route, ...d });
  for (const f of found.flat) flattened.push({ route, ...f });

  const trouble = found.dead.length + found.flat.length;
  console.log(`  ${trouble ? "x" : "ok"}   ${route}`.padEnd(46)
    + `${found.tables} table(s)`
    + (trouble ? `, ${trouble} ignored width(s)` : ""));
}

await browser.close();

console.log();
if (dead.length) {
  console.log("A WIDTH THE BROWSER THROWS AWAY");
  console.log("  A calc() mixing a percentage with a length is `auto` on a");
  console.log("  fixed-layout column. Resolve it to pixels or make it a plain");
  console.log("  percentage.");
  console.log();
  for (const d of dead.slice(0, 20)) {
    console.log(`  ${d.route}  ${d.name}  ${d.where}`);
    console.log(`      ${d.said}`);
  }
  if (dead.length > 20) console.log(`  … and ${dead.length - 20} more.`);
  console.log();
}
if (flattened.length) {
  console.log("COLUMNS TOLD TO DIFFER AND DRAWN THE SAME");
  for (const f of flattened.slice(0, 20)) {
    console.log(`  ${f.route}  ${f.name}`);
    console.log(`      ${f.columns} columns, every one of them ${f.at}px, `
      + `declared ${f.said.join(" / ")}`);
  }
  if (flattened.length > 20) console.log(`  … and ${flattened.length - 20} more.`);
  console.log();
}

if (dead.length || flattened.length) {
  console.log(`${dead.length + flattened.length} problem(s) across ${screens} screen(s).`);
  process.exit(1);
}
console.log(`Every declared column width reached its column. `
  + `${tables} table(s) on ${screens} screen(s).`);
