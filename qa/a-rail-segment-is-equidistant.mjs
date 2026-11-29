/* Every segment of a filter rail sits the same distance from the rail's edge.
 *
 * WHAT WAS WRONG, AND IT WAS EVERY RAIL IN THE PRODUCT.
 *
 * `.filter-bar`, `.dt-filters` and `.toolbar` draw a bordered rail with
 * hairlines between its segments. The rail carried `padding-inline: 12px`
 * and no vertical padding, so measured on a 42px rail with 40px controls in
 * it, every segment sat 1px from the top, 1px from the bottom and 13px from
 * each end.
 *
 * A control inset 13px horizontally and 1px vertically looks like it is
 * bursting out of the box it is in. The complaint named the New quotation
 * button and "Work out the split" and "Carry last month forward" on Targets,
 * and said it was happening on a lot of pages to a lot of buttons. It was:
 * one rule, every rail.
 *
 * WHY A GUARD RATHER THAN A FIXED NUMBER. The rail is a compound control and
 * the honest test is not "12px" or "1px" - it is that the four insets AGREE.
 * A rail with 8px all round would be fine. A rail with 1px above and 13px
 * beside it is making two different claims about the same box.
 *
 * Also checked: that the two ends match each other. Fixing the vertical
 * mismatch by removing the rail's padding exposed a second one - a button at
 * the end kept an 8px margin meant to separate it from a NEIGHBOUR it did not
 * have, so it sat 9px from the border while the input at the other end sat
 * 1px. I removed the rules that prevented that before realising they were
 * the ones doing the work.
 *
 * Run:   node qa/a-rail-segment-is-equidistant.mjs [--plant]
 */
import { spawnSync } from "node:child_process";
import { readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import path from "node:path";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, "..");
const SHEET = path.join(ROOT, "frontend", "src", "styles.css");
const UI = "http://127.0.0.1:5180";
const PLANTING = process.argv.includes("--plant");

const PAGES = [
  ["Quotations", "/quotations"],
  ["Targets", "/targets"],
  ["Stock", "/stock"],
  ["Patients", "/patients"],
  ["Suppliers", "/suppliers"],
  ["Claims", "/claims"],
  ["Orders", "/orders"],
  ["Repeats", "/repeats"],
  ["Debts", "/money-owed"],
  ["Credit accounts", "/credit-accounts"],
];

/* How much two insets may differ before the box is making two claims. A
 * whole pixel of slack, because a 1px border and a fractional line height
 * both land on halves. */
const SLACK = 1.6;

export default async function run(page, ui) {
  await page.setViewportSize({ width: 1600, height: 950 });
  await page.goto(`${UI}/login`, { waitUntil: "domcontentloaded" });
  await page.waitForTimeout(2500);
  const seen = await ui.snapshot();
  const fields = [...seen.matchAll(/@(e\d+) (textbox|password)/g)].map((m) => m[1]);
  if (fields.length < 2) return { error: "no login fields", seen: seen.slice(0, 500) };
  await ui.fill("@" + fields[0], "admin");
  await ui.fill("@" + fields[1], "admin123");
  await ui.click("@" + (seen.match(/@(e\d+) button "Sign in"/)?.[1]
                        || seen.match(/@(e\d+) button/)?.[1]));
  await page.waitForTimeout(9000);

  const said = [];
  let bad = 0;
  let rails = 0;

  for (const [name, route] of PAGES) {
    await page.goto(UI + route, { waitUntil: "domcontentloaded" });
    await page.waitForTimeout(3200);
    const found = await page.evaluate((slack) => {
      /* The assistant dock overlays every page and is not the page's own
         furniture. Taken off the screen so it cannot be measured by
         accident - the first version of this probe reported the same four
         dock buttons on all fourteen pages and nothing else. */
      document.querySelectorAll(".ax, .ax-dock").forEach((n) => n.remove());

      const out = [];
      for (const rail of document.querySelectorAll(
        ".filter-bar, .dt-filters, .toolbar")) {
        const rr = rail.getBoundingClientRect();
        if (rr.height < 8 || rr.width < 40) continue;
        /* ANY SEGMENT WITH A BOX, however narrow.
         *
         * This dropped anything under 8px wide, which on Debts threw away
         * the 7.7px count span sitting at the rail's right end - so the
         * SEARCH BOX became the last child and its 19.7px of free space was
         * reported as a lopsided inset. The guard was wrong, the rail was
         * fine. A narrow segment is still a segment; only a collapsed one
         * is not. */
        const kids = [...rail.children].filter((k) => {
          const kr = k.getBoundingClientRect();
          return kr.height > 0 && kr.width > 0;
        });
        if (!kids.length) continue;

        const insets = kids.map((k) => {
          const kr = k.getBoundingClientRect();
          return {
            what: k.tagName.toLowerCase()
                  + "." + (k.className || "").toString().split(/\s+/)[0],
            text: (k.textContent || "").trim().slice(0, 22),
            /* A SEGMENT SHORTER THAN THE RAIL IS CENTRED, NOT INSET. A bare
               word is 17px tall in a 42px rail, so its top and bottom are
               12 each by centring and comparing them with its 1px left is
               measuring the wrong thing. Only segments that fill the rail's
               height make a claim about its edges. */
            fills: kr.height >= rr.height - 4,
            top: +(kr.top - rr.top).toFixed(1),
            bottom: +(rr.bottom - kr.bottom).toFixed(1),
            left: +(kr.left - rr.left).toFixed(1),
            right: +(rr.right - kr.right).toFixed(1),
          };
        });

        const filling = insets.filter((i) => i.fills);
        if (!filling.length) continue;

        /* ONLY THE EDGES A SEGMENT ACTUALLY TOUCHES.
         *
         * The first version compared the LAST FILLING segment's right with
         * the rail's right edge, and reported six rails as broken on the
         * strength of numbers like 1,082px. That is not an inset - it is the
         * free space in a rail whose controls do not fill its width, which
         * is most rails and is not a fault.
         *
         * So: the rail's first child is measured against the left edge and
         * its last child against the right edge, and each only when that
         * child fills the rail's height. A middle segment's left and right
         * are distances to its neighbours and say nothing about the box. */
        const vertical = filling.map((i) => Math.max(i.top, i.bottom));
        const firstSeg = insets[0].fills ? insets[0] : null;
        const lastSeg = insets[insets.length - 1].fills
          ? insets[insets.length - 1] : null;
        const firstLeft = firstSeg ? firstSeg.left : null;
        const lastRight = lastSeg ? lastSeg.right : null;
        const edges = [...vertical];
        if (firstLeft !== null) edges.push(firstLeft);
        if (lastRight !== null) edges.push(lastRight);
        const spread = Math.max(...edges) - Math.min(...edges);

        out.push({
          rail: (rail.className || "").toString().split(/\s+/)[0],
          height: +rr.height.toFixed(1),
          spread: +spread.toFixed(1),
          vertical: Math.max(...vertical),
          firstLeft, lastRight,
          worst: filling.find((i) => Math.abs(i.left - Math.max(...vertical)) > slack
                                  || Math.abs(i.right - Math.max(...vertical)) > slack)
                 ?? filling[filling.length - 1],
          segments: filling.length,
        });
      }
      return out;
    }, SLACK);

    if (!found.length) {
      said.push(`      ${name}: no rail with segments to measure`);
      continue;
    }
    for (const r of found) {
      rails++;
      if (r.spread > SLACK) {
        bad++;
        said.push(
          `FAIL  ${name}: .${r.rail} holds its segments ${r.vertical}px from `
          + `the top and bottom but ${r.firstLeft ?? "n/a"}px from the left `
          + `edge and ${r.lastRight ?? "n/a"}px from the right. A control `
          + `inset one way and not `
          + `the other looks like it has fallen out of the box it is in. `
          + `("${r.worst.text}")`);
      } else {
        said.push(
          `ok    ${name}: .${r.rail} - ${r.segments} segment(s), every edge `
          + `${r.vertical}px (left ${r.firstLeft ?? "not at the edge"}, `
          + `right ${r.lastRight ?? "not at the edge"})`);
      }
    }
  }

  for (const line of said) console.log(line);
  console.log("");
  if (bad) {
    console.log(`${bad} of ${rails} rail(s) are not equidistant.`);
    return { failed: bad };
  }
  console.log(`All ${rails} rail(s) hold every segment the same distance from `
              + `every edge.`);
  return { failed: 0 };
}

/* ---- plant ------------------------------------------------------------- */
if (PLANTING) {
  const before = readFileSync(SHEET, "utf8");
  const anchor = ":is(.filter-bar, .dt-filters, .toolbar) > .btn:last-child "
                 + "{ margin-right: 0; }";
  if (!before.includes(anchor)) {
    console.log("FAIL  could not plant: the rail's end rule is no longer "
                + "shaped the way this guard expects");
    process.exit(1);
  }
  // Put the rail's end padding back, which is the state the product shipped
  // in: 13px beside, 1px above.
  const broken = before.replace(
    ".filter-bar, .dt-filters, .toolbar {\n  display: flex;",
    ".filter-bar, .dt-filters, .toolbar {\n  padding-inline: 12px;\n"
    + "  display: flex;");
  if (broken === before) {
    console.log("FAIL  could not plant: the rail block was not matched");
    process.exit(1);
  }
  writeFileSync(SHEET, broken);
  let caught = false;
  try {
    const built = spawnSync("npm", ["run", "build"],
                            { cwd: path.join(ROOT, "frontend"),
                              encoding: "utf8", shell: true });
    if (built.status !== 0) {
      console.log("FAIL  the planted sheet would not build");
    } else {
      const ran = spawnSync("node",
        [path.join(ROOT, "qa", "browser-run.mjs") ],
        { encoding: "utf8", shell: true });
      // The runner is invoked the same way a person runs this file; if that
      // is not available, fall back to saying so rather than passing.
      caught = /not equidistant/.test(ran.stdout || "")
               || /not equidistant/.test(ran.stderr || "");
      if (!caught) {
        console.log("FAIL  the planted fault went unreported "
                    + "(plant mode needs the browser runner)");
      }
    }
  } finally {
    writeFileSync(SHEET, before);
    spawnSync("npm", ["run", "build"],
              { cwd: path.join(ROOT, "frontend"), encoding: "utf8",
                shell: true });
  }
  process.exit(caught ? 0 : 1);
}
