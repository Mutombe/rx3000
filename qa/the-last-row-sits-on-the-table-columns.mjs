/** The totals row is a row of the table, on the table's own columns.
 *
 *  WHAT IT WAS
 *
 *  A flex strip of nine figures — gross, what the scheme pays, what the
 *  patient pays, the levy, the above-rate charge, VAT, cost, and a margin
 *  with a percentage after it — each cell as wide as its own text, pushed to
 *  the right-hand end, lining up with nothing. Under a ten-column table.
 *
 *  Three remain, because three are what somebody at the counter acts on: what
 *  the script comes to, what it cost, and what is left. The rest is said by
 *  the claim a moment later on Pay & dispense, or belongs on a receipt.
 *
 *  WHAT MUST STAY TRUE
 *
 *  One definition. The table's ten `--c-*` variables live on `.disp-grid` and
 *  every row reads them, the heading and this row included — which is also
 *  why the footer had to move INSIDE `.disp-grid`: as a sibling it could not
 *  see them at all. A second template kept in step by hand is the thing this
 *  guard exists to prevent, because it looks right on the day it is written.
 *
 *  Measured, not read. The two templates are compared as the browser resolves
 *  them, track by track, and the borders are compared as painted.
 */
import { mkdtempSync, writeFileSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { pathToFileURL } from "node:url";
import { createRequire } from "node:module";

function theBrowser() {
  const roots = [
    "C:/Users/PC/.vscode/extensions/danielsanmedium.dscodegpt-3.24.84/standalone/",
    "C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/",
  ];
  for (const root of roots) {
    try { return createRequire(root)("patchright").chromium; } catch { /* next */ }
  }
  for (const root of roots) {
    try { return createRequire(root)("playwright-core").chromium; } catch { /* next */ }
  }
  throw new Error("No chromium on this machine. Checked: " + roots.join(", "));
}
const chromium = theBrowser();

const ROOT = new URL("..", import.meta.url).pathname.replace(/^\//, "");
const CSS = join(ROOT, "frontend", "src", "styles.css");

const HEAD_CELLS = ["name", "qty", "sig", "dx", "rpt", "days", "auto",
                    "money", "margin", "actions"];

function page(css, width) {
  const head = HEAD_CELLS.map((c) =>
    `<span class="rx-item-${c}">${c}</span>`).join("");
  return `<!doctype html><html><head><meta charset="utf-8"><style>${css}</style></head>
  <body class="disp-dense"><div id="box" style="width:${width}px">
    <div class="disp-grid">
      <div class="rx-item-head rx-item-cols">${head}</div>
      <div class="st-foot">
        <span class="st-foot-cell st-foot-gross"><span>Gross</span><b>$43.80</b></span>
        <span class="st-foot-cell st-foot-cost"><span>Cost</span><b>$38.09</b></span>
        <span class="st-foot-cell st-foot-margin"><span>Margin</span><b>$5.71</b></span>
      </div>
    </div></div></body></html>`;
}

async function look(css, width) {
  const dir = mkdtempSync(join(tmpdir(), "rx-cols-"));
  const file = join(dir, "cols.html");
  writeFileSync(file, page(css, width), "utf8");
  const browser = await chromium.launch();
  try {
    const tab = await browser.newPage({ viewport: { width: 1600, height: 900 } });
    await tab.goto(pathToFileURL(file).href, { waitUntil: "load" });
    return await tab.evaluate(() => {
      const L = (s) => document.querySelector(s).getBoundingClientRect();
      const T = (s) => getComputedStyle(document.querySelector(s)).gridTemplateColumns;
      const r = (n) => Math.round(n);
      return {
        head: T(".rx-item-head"),
        foot: T(".st-foot"),
        footIsGrid: getComputedStyle(document.querySelector(".st-foot")).display,
        insideTheGrid: !!document.querySelector(".disp-grid > .st-foot"),
        grossLeft: r(L(".st-foot-gross").left - L(".rx-item-name").left),
        grossRight: r(L(".st-foot-gross").right - L(".rx-item-margin").left),
        costLeft: r(L(".st-foot-cost").left - L(".rx-item-margin").left),
        costWidth: r(L(".st-foot-cost").width - L(".rx-item-margin").width),
        marginLeft: r(L(".st-foot-margin").left - L(".rx-item-actions").left),
        marginWidth: r(L(".st-foot-margin").width - L(".rx-item-actions").width),
        grossWidth: r(L(".st-foot-gross").width),
        // Nothing the user asked to be gone.
        gone: ["VAT", "pays", "%"].filter((w) =>
          document.querySelector(".st-foot").textContent.includes(w)),
      };
    });
  } finally {
    await browser.close();
  }
}

async function faults(css) {
  const bad = [];
  const narrow = await look(css, 980);
  const wide = await look(css, 1400);

  if (!narrow.insideTheGrid) {
    bad.push("The totals row is not inside `.disp-grid`, so it cannot read "
           + "the ten column variables and lines up with nothing.");
  }
  if (narrow.footIsGrid !== "grid") {
    bad.push(`The totals row is \`display: ${narrow.footIsGrid}\`, so it is `
           + "laying itself out by its own text widths.");
  }
  if (narrow.head !== narrow.foot) {
    bad.push("The heading and the totals row resolve to different column "
           + `templates.\n       heading: ${narrow.head}\n       totals:  ${narrow.foot}`);
  }
  for (const [what, got] of [
    ["Gross starts at the Medicine column", narrow.grossLeft],
    ["Gross ends on the Margin column's left border", narrow.grossRight],
    ["Cost starts on the Margin column's left border", narrow.costLeft],
    ["Cost is as wide as the Margin column", narrow.costWidth],
    ["Margin starts on the Action column's left border", narrow.marginLeft],
    ["Margin is as wide as the Action column", narrow.marginWidth],
  ]) {
    if (got !== 0) bad.push(`${what}: out by ${got}px.`);
  }
  // The cell over the fluid columns grows; the two beside it do not.
  if (wide.grossWidth <= narrow.grossWidth) {
    bad.push("The wide cell does not grow when the table does, so it is "
           + "pinned to a width instead of following the column above it.");
  }
  if (wide.costWidth !== 0 || wide.marginWidth !== 0) {
    bad.push("Cost or Margin stopped matching its column once the table grew.");
  }
  if (narrow.gone.length) {
    bad.push(`The totals row still carries ${narrow.gone.join(", ")}. `
           + "Only Gross, Cost and Margin belong there, and Margin is the "
           + "amount without the percentage.");
  }
  return bad;
}

const css = readFileSync(CSS, "utf8");

if (process.argv.includes("--plant")) {
  // Put the old flex strip back and prove this notices.
  const broken = css.replace(
    /\.disp-dense \.disp-grid \.st-foot \{[\s\S]*?\n\}/,
    ".disp-dense .disp-grid .st-foot { display: flex; }");
  if (broken === css) {
    console.log("PLANT NOT APPLIED - the rule this plants against has moved");
    process.exit(1);
  }
  const bad = await faults(broken);
  if (!bad.length) {
    console.log("PLANT NOT CAUGHT - the totals row lined up without its rule");
    process.exit(1);
  }
  console.log("plant caught:");
  console.log("   " + bad[0].split("\n")[0]);
  process.exit(0);
}

const bad = await faults(css);
if (!bad.length) {
  console.log("ok   the totals row is three figures on the table's own "
            + "columns, at two widths");
  process.exit(0);
}
for (const line of bad) console.log(`FAIL ${line}`);
process.exit(1);
