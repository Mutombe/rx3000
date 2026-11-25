/** The box a reader sees is the box that lights up, and a cell of controls
 *  is as wide as the controls in it.
 *
 *      node qa/a-rail-is-the-field-the-reader-sees.mjs
 *
 *  NEEDS NO SERVER, which is the point. Every other browser guard in this
 *  directory signs into 5180 and walks real screens, so none of them can run
 *  when the dev API is stale - and both faults below live entirely in the
 *  stylesheet. This one renders the BUILT stylesheet over a page of plain
 *  markup and measures it. It is a real measurement of the real CSS; it is
 *  not a reading of the source, which is how both of these got shipped.
 *
 *  THE FIRST FAULT, reported from the counter:
 *
 *    "in the dispensary history and products page when i put my focus on the
 *     search field the search field focus is not as wide as the search field
 *     itself which i think you should fix and i think its happening in many
 *     many areas in the app, fix them all"
 *
 *  Inside a rail - `.filter-bar`, `.dt-filters`, `.toolbar` - a control gives
 *  up its own border and background, so the box a reader sees is the RAIL,
 *  drawn end to end. `.filter-search` carried `max-width: 46rem`, and the
 *  focus ring is drawn on the INPUT: focusing the search on Dispensing
 *  history put a 736px ring inside a 1,200px bordered box and left 198px of
 *  bar empty at its right end. Nothing looked wrong until somebody focused
 *  it, and then the box and the thing inside it disagreed about what the box
 *  was.
 *
 *  THE SECOND, reported in the same breath:
 *
 *    "its actually better to make sure the 3 buttons at the right end are
 *     visible and not sunk, like how the link button is sunk in its left"
 *
 *  `--actions-w` is sized by counting icon buttons, and the counting rules
 *  look for ADJACENT `.icon-btn` siblings. `RowMenu` puts its trigger inside
 *  a `div.rowmenu`, so a cell holding two buttons and a menu was measured as
 *  a cell holding two. On the dispensing history that cell is a grid of three
 *  fixed tracks needing 114px, and the column handed it 112 - and because the
 *  grid ends `justify-content: end`, the overflow leaves by the right edge of
 *  the last column, clipping the dots against the table's own border while
 *  the first glyph sat at the start of a squeezed track, reading as sunk.
 *
 *  WHY IT MUST BE MEASURED AND NOT READ. `--actions-w` is a custom property
 *  resolved by the cascade across half a dozen `:has()` rules of nearly equal
 *  weight, and the one that wins is not the one that looks authoritative: the
 *  first attempt at this fix tied on specificity with the two-icon rule, lost
 *  on source order, and reported 7rem while the sheet plainly said 7.5rem
 *  twenty lines above it. Only `getComputedStyle` knows.
 */
import { chromium } from "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core/index.mjs";
import { readFileSync, readdirSync, writeFileSync, mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { pathToFileURL } from "node:url";

const EXE = "C:/Users/PC/AppData/Local/ms-playwright/chromium_headless_shell-1228/chrome-headless-shell-win64/chrome-headless-shell.exe";
const ROOT = resolve(import.meta.dirname, "..");
const DIST = join(ROOT, "frontend", "dist", "assets");

/** THE BUILT SHEET, NOT THE SOURCE. `styles.css` is one of several the build
 *  concatenates, and a rule's weight only settles once they are all in one
 *  file in one order. Hashed, so it is found rather than named. */
const sheet = readdirSync(DIST).find((f) => /^Staff-.*\.css$/.test(f));
if (!sheet) {
  console.log("cannot run: no built stylesheet in frontend/dist/assets. "
              + "Run `npx vite build` in frontend/ first.");
  process.exit(2);
}

/** A rail of the shape the dispensing history draws, and an action cell of
 *  the shape it draws under one - two icon buttons and a row menu.
 *
 *  PLAIN MARKUP ON PURPOSE. The classes are the contract between the screens
 *  and the sheet; if a screen stops using them this guard goes quiet and
 *  `dead-classes` is the one that speaks. What is being measured here is
 *  whether the sheet keeps its side of it. */
const PAGE = `<!doctype html><html><head><meta charset="utf-8">
<link rel="stylesheet" href="./sheet.css"></head><body style="padding:40px">
<div style="width:1200px">
  <div class="filter-bar" id="rail">
    <input type="search" class="filter-search" id="search"
           placeholder="Script, claim or invoice number, patient, prescriber or medicine…">
    <span class="filter-dim"><button class="sel-trigger" type="button">Period: all</button></span>
    <span class="dt-count">1,204 scripts</span>
  </div>
  <div class="filter-bar" id="lonerail">
    <input type="search" class="filter-search" id="lonesearch" placeholder="Search…">
  </div>
  <div class="dt-filters" id="scanrail">
    <div class="scan-bar" id="scanbar">
      <span class="scan-icon">#</span>
      <input class="scan-input" id="scansearch"
             placeholder="Search or scan: name, AHFoZ code, barcode…">
    </div>
    <span class="filter-dim"><button class="sel-trigger" type="button">Category: all</button></span>
    <span class="filter-dim"><button class="sel-trigger" type="button">Schedule: all</button></span>
    <button class="filter-toggle" type="button"><span class="filter-tick"></span>Low stock only</button>
  </div>
  <div class="dt-scroll">
  <table class="dt dt-widest" id="table">
    <colgroup><col style="width:4rem"><col style="width:13ch"><col style="width:14ch"
      ><col style="width:16ch"><col style="width:18ch"><col style="width:4ch"
      ><col style="width:12ch"><col style="width:9ch"><col id="actionscol"></colgroup>
    <thead><tr><th></th><th>When</th><th>Script</th><th>Patient</th><th>Medicine</th>
      <th class="num">Qty</th><th>Checked by</th><th>Money</th>
      <th class="actions" id="actionshead"></th></tr></thead>
    <tbody><tr>
      <td>&middot;</td><td>12 Nov 14:02</td><td>RX261100295</td><td>Vanessa M</td>
      <td>Amoxil 500mg</td><td class="num">21</td><td>K Deshe</td><td>$12.40</td>
      <td class="actions dh-actions" id="cell">
        <button class="icon-btn wants" type="button">L</button>
        <button class="icon-btn" type="button">P</button>
        <div class="rowmenu"><button class="icon-btn rowmenu-open" type="button">.</button></div>
      </td>
    </tr></tbody>
  </table>
  </div>
</div></body></html>`;

/** What the fault would be, what to put back, and what it should be called.
 *
 *  PLANTED IN THE BUILT SHEET, IN THE PEN, not in `styles.css`. This guard
 *  already reads the built file and copies it to a scratch directory, so a
 *  plant is one swap in that copy and the project is never touched - no
 *  restore to get wrong, and `--plant` is safe to interrupt. Each anchor is
 *  the minified form, so a plant that stops matching means the rule it
 *  reproduces has been rewritten and the fault is worth re-thinking.
 */
const PLANTS = [
  ["putting the 46rem cap back on a search inside a rail, so the ring is "
   + "short of the bar by whatever the rail had spare",
   ".filter-search{max-width:none}", ".filter-search{max-width:46rem}"],
  ["sizing the action column by adjacent icon buttons only, so a row menu "
   + "stops counting and three controls are given the width of two",
   "+.rowmenu)", "+.icon-btn)"],
  ["leaving a scan bar out of the rail's own list of controls, so the "
   + "products search keeps its box inside the rail's box, draws no ring of "
   + "its own and never takes the width",
   ".df,.scan-bar)", ".df)"],
];

const planting = process.argv.includes("--plant");
let css = readFileSync(join(DIST, sheet), "utf-8");

if (planting) {
  // UNSET MEANS "FAN OUT", and `?? 0` meant the parent took plant zero and
  // reported its findings as though they were the product's. An index of 0
  // is a legitimate child, so the test is whether the variable is there at
  // all, never whether it is truthy.
  const which = process.env.RX_PLANT;
  const [called, here, there] = which === undefined ? [] : (PLANTS[+which] ?? []);
  if (which === undefined) {
    // One child process per plant, so a fault planted for one check cannot
    // mask another and the report names them one at a time.
    const { spawnSync } = await import("node:child_process");
    let worst = 0;
    for (let i = 0; i < PLANTS.length; i++) {
      const done = spawnSync(process.execPath,
        [import.meta.filename, "--plant"],
        { env: { ...process.env, RX_PLANT: String(i) }, encoding: "utf-8" });
      const said = (done.stdout || "").trim().split(/\r?\n/).filter(Boolean);
      if (done.status === 0) {
        console.log(`FAIL  planted ${PLANTS[i][0]} and nothing was reported`);
        worst = 1;
      } else if (done.status !== 1) {
        console.log(`FAIL  planting ${PLANTS[i][0]} could not run: `
                    + (said.at(-1) ?? done.stderr?.trim() ?? "no output"));
        worst = 1;
      } else {
        console.log(`ok  planted fault caught - ${PLANTS[i][0]}:`);
        console.log("      " + (said.at(-1) ?? "reported").trim().slice(0, 150));
      }
    }
    process.exit(worst);
  }
  if (!called) {
    console.log(`cannot plant: there is no plant number ${which}`);
    process.exit(3);
  }
  const seen = css.split(here).length - 1;
  if (seen === 0) {
    console.log(`cannot plant ${called}: the rule it reproduces is no longer `
                + `written the way this guard knows (${here})`);
    process.exit(3);
  }
  css = css.split(here).join(there);
}

const pen = mkdtempSync(join(tmpdir(), "rx-rail-"));
writeFileSync(join(pen, "sheet.css"), css);
writeFileSync(join(pen, "page.html"), PAGE);

const browser = await chromium.launch({ executablePath: EXE });
const page = await browser.newPage({ viewport: { width: 1400, height: 900 } });
await page.goto(pathToFileURL(join(pen, "page.html")).href);
await page.waitForTimeout(250);

const bad = [];

// --------------------------------------------------------------------------
// 1. THE RING REACHES THE NEXT CONTROL, and the lone search reaches the end.
//
// Tab rather than click or `focus()`, because `:focus-visible` is what half
// these rules key on and a programmatic focus does not set it - which had
// this reporting "no focus ring at all" on a perfectly good rail.
// --------------------------------------------------------------------------
for (const [field, rail, what, focusOn] of [
  ["#search", "#rail", "a rail with a period picker and a count beside it"],
  ["#lonesearch", "#lonerail", "a rail holding nothing but the search"],
  // THE PRODUCTS RAIL, whose search is a `ScanBar` - a div with the field
  // inside it. The box measured is the BAR, because the bar is what a person
  // sees and the field in it has never drawn a border of its own.
  ["#scanbar", "#scanrail", "the products rail, whose search is a scan bar",
   "#scansearch"],
]) {
  // TABBED TO, NOT FOCUSED FROM SCRIPT. Half these rules key on
  // `:focus-visible`, which a programmatic `focus()` does not set - so the
  // first version of this guard reported "no focus ring at all" on a rail
  // that rings perfectly well for a person, and the only reason it did not
  // report it on BOTH rails is that one of them happens to use
  // `:focus-within` instead. Walk the tab order until the field has it.
  const target = focusOn ?? field;
  await page.evaluate(() => { document.body.focus(); window.scrollTo(0, 0); });
  await page.keyboard.press("Tab");
  for (let i = 0; i < 24; i++) {
    const there = await page.evaluate((f) =>
      document.activeElement === document.querySelector(f), target);
    if (there) break;
    await page.keyboard.press("Tab");
  }
  const m = await page.evaluate(([f, r]) => {
    const F = document.querySelector(f), R = document.querySelector(r);
    const fb = F.getBoundingClientRect(), rb = R.getBoundingClientRect();
    const rs = getComputedStyle(R), cs = getComputedStyle(F);
    const next = [...R.children].find((k) => k !== F);
    // The rail holds its own ends off its border; a field that stops at the
    // padding edge has stopped where it should.
    const padRight = parseFloat(rs.paddingRight) || 0;
    const stopsAt = next ? next.getBoundingClientRect().left
                         : rb.right - padRight;
    return {
      cap: cs.maxWidth,
      short: Math.round(stopsAt - fb.right),
      width: Math.round(fb.width),
      // EITHER KIND OF RING COUNTS. A rail that has stood down - fewer
      // than three segments, so it draws no box - hands the control its own
      // border back and rings it with `box-shadow` while explicitly setting
      // `outline: none`. Reading only the outline reported "no focus ring at
      // all" on a field that rings perfectly well, which is this guard
      // failing rather than the sheet.
      // A control in a rail gives up its own box; the rail is drawing one.
      // A second border inside the first is the fault this screen reported.
      // THE TOP EDGE, NEVER THE LEFT. The rail puts a hairline down the left
      // of each segment and takes the control's own left border off to avoid
      // drawing two, so `borderLeftWidth` is zero whether or not the control
      // kept its box - which had this guard passing on a scan bar that was
      // still drawing three sides of one inside the rail.
      ownBorder: parseFloat(cs.borderTopWidth) || 0,
      ring: `${cs.outlineWidth} ${cs.outlineStyle}`,
      shadow: cs.boxShadow,
      focused: document.activeElement === F,
      // The rail's ring belongs to the control, not to a field nested inside
      // it: two rings a few pixels apart is the other way to get this wrong.
      innerRings: [...F.querySelectorAll("input")].filter((i) => {
        const s = getComputedStyle(i);
        return /solid|dashed|dotted/.test(s.outlineStyle)
            || (s.boxShadow && s.boxShadow !== "none");
      }).length,
      railDrawsABox: (parseFloat(getComputedStyle(R).borderLeftWidth) || 0) > 0,
    };
  }, [field, rail]);
  // Two pixels of rounding is not a finding; two hundred is the bug.
  if (m.short > 2) {
    bad.push(`On ${what} the search stops ${m.short}px short of the next `
             + `thing in the rail. Inside a rail the field has no border of `
             + `its own, so the box the reader sees is the rail and the ring `
             + `is drawn on the field: ${m.short}px of bordered bar lights up `
             + `as nothing. max-width is ${m.cap}.`);
  }
  if (m.cap !== "none") {
    bad.push(`The search in ${what} still carries max-width: ${m.cap}. A `
             + `capped field inside an uncapped box is a box that lies about `
             + `what it is.`);
  }
  const rings = /solid|dashed|dotted|auto/.test(m.ring)
    || (m.shadow && m.shadow !== "none");
  if (m.railDrawsABox && m.ownBorder > 0) {
    bad.push(`The search in ${what} keeps a ${m.ownBorder}px border of its own `
             + `inside a rail that is drawing one, so the screen shows a box `
             + `inside a box - and because the rail takes the left edge off `
             + `to avoid a double hairline, it is three sides of one.`);
  }
  if (m.innerRings) {
    bad.push(`The search in ${what} draws ${m.innerRings} further ring(s) on `
             + `a field nested inside it, a few pixels in from the ring on `
             + `the control itself.`);
  }
  if (!rings) {
    bad.push(`The search in ${what} draws no focus ring at all - outline `
             + `${m.ring}, box-shadow ${m.shadow} - so there is nothing to `
             + `be the wrong width.`);
  }
}

// --------------------------------------------------------------------------
// 2. THE CELL OF CONTROLS FITS THE COLUMN IT IS GIVEN.
//
// Measured at exactly `--actions-w`, which is what the column comes out at on
// a crowded table - the case that reported this. A wide viewport hands the
// cell the table's surplus and everything fits, which is why reading the
// number off a roomy screen proves nothing.
// --------------------------------------------------------------------------
const cell = await page.evaluate(() => {
  const t = document.querySelector("#table");
  const said = getComputedStyle(t).getPropertyValue("--actions-w").trim();
  document.querySelector("#actionscol").style.width = said;
  t.style.tableLayout = "fixed";
  // SQUEEZED TO THE DECLARED WIDTHS, which takes BOTH of these. `.dt-widest`
  // carries a `min-width` so a crowded table scrolls inside its card instead
  // of starving its columns, and that floor beat `width: 0` on its own - the
  // cell came out at 279px of borrowed surplus and the guard happily
  // reported that three controls fit, which they do at 279px and did not at
  // the 112px the column was really handing them.
  t.style.minWidth = "0";
  t.style.width = "0";
  const C = document.querySelector("#cell");
  const cb = C.getBoundingClientRect();
  const cs = getComputedStyle(C);
  const ctrl = [...C.querySelectorAll(".icon-btn")];
  const boxes = ctrl.map((b) => b.getBoundingClientRect());
  const px = (v) => parseFloat(v) || 0;
  const tracks = cs.gridTemplateColumns.trim().split(/\s+/).map(px);
  const padL = px(cs.paddingLeft), padR = px(cs.paddingRight);
  return {
    said,
    // A custom property is substituted but never computed, so a calc() here
    // arrives at `Proportions` as the literal word and measures as nothing.
    isCalc: /calc|var\(/.test(said),
    given: Math.round(cb.width),
    // WHAT THE CELL ACTUALLY NEEDS, from its own tracks - not `scrollWidth`.
    //
    // `scrollWidth` was the obvious measurement and it is blind to this
    // fault. The cell ends `justify-content: end`, so when the tracks do not
    // fit they are pushed LEFT, out through the padding; nothing overflows
    // the scroll box, so `scrollWidth` came back one pixel UNDER the squeezed
    // cell and the guard passed on the exact layout that was reported.
    needs: Math.round(tracks.reduce((a, b) => a + b, 0)
                      + px(cs.columnGap) * Math.max(0, tracks.length - 1)
                      + padL + padR),
    count: ctrl.length,
    padL: Math.round(padL),
    // THE EDGE A PERSON SEES THE BUTTON SITTING ON. Measured from the cell's
    // border, for the same reason `a-rail-does-not-end-on-its-own-edge`
    // measures from the rail's: an offset inside the content box is zero
    // whatever the padding is, because the content box moves with it.
    firstFromEdge: Math.round(Math.min(...boxes.map((b) => b.left - cb.left))),
    lastFromEdge: Math.round(Math.min(...boxes.map((b) => cb.right - b.right))),
    spillRight: Math.round(Math.max(...boxes.map((b) => b.right - cb.right))),
  };
});

if (!cell.said) {
  bad.push("The table holding a three-control action cell declares no "
           + "--actions-w at all, so the column is whatever 11rem of default "
           + "happens to be and the cell is on its own.");
} else if (cell.isCalc) {
  bad.push(`--actions-w is \`${cell.said}\`. Proportions reads this property `
           + `as a string and parses it itself; a custom property is `
           + `substituted but never computed, so a calc() or var() arrives `
           + `verbatim and measures as nothing.`);
}
if (cell.count !== 3) {
  bad.push(`This guard's own cell should hold three controls and holds `
           + `${cell.count}, so it is not measuring what it claims to.`);
}
if (cell.needs > cell.given) {
  bad.push(`A cell holding ${cell.count} controls needs ${cell.needs}px and `
           + `its column gives it ${cell.given}px (--actions-w: ${cell.said}). `
           + `A row menu is a control even though its trigger is wrapped in a `
           + `div, and the rules that size this column count adjacent `
           + `.icon-btn siblings.`);
}
if (cell.firstFromEdge < cell.padL) {
  bad.push(`The first control in the action cell sits ${cell.firstFromEdge}px `
           + `from the cell's border where the cell declares ${cell.padL}px of `
           + `padding, so the group has been pushed out through its own left `
           + `edge and reads as sunk into the cell - "not sunk, like how the `
           + `link button is sunk in its left". The cell ends `
           + `justify-content: end, so a column too narrow for its tracks `
           + `spills LEFT and nothing is clipped or scrollable: this is the `
           + `only way to see it.`);
}
if (cell.spillRight > 0) {
  bad.push(`A control hangs ${cell.spillRight}px past the action cell's right `
           + `edge, over the table's own border.`);
}

await browser.close();

if (!bad.length) {
  console.log("ok  a search in a rail runs to the next control in it, keeps "
              + "no cap of its own, and draws a ring; and an action cell of "
              + "two buttons and a row menu is given a column that holds its "
              + `tracks (--actions-w: ${cell.said}, needs ${cell.needs}px of `
              + `${cell.given}px, first control ${cell.firstFromEdge}px off `
              + `the edge).`);
  process.exit(0);
}
console.log(`\nFAIL  ${bad.length} thing(s) where the box and its contents `
            + `disagree
`);
for (const line of new Set(bad)) console.log("  " + line + "\n");
process.exit(1);
