/**
 * The dispensary line is edited in the table, and the table has one shape.
 *
 * WHAT THIS IS ABOUT
 *
 * Adding a medicine used to open a dialog over the table. Not because anybody
 * chose that — because the line had no directions yet and directions were the
 * one field the table could not hold. So four pieces of the line lived in a
 * dialog (diagnosis, repeats, duration, auto-refill), the dialog opened itself
 * on every single medicine, and it arrived between a dispenser and the next
 * box they were about to scan.
 *
 * The four are a code and three small numbers. A cell holds a number. So they
 * are columns now, the dialog is something you open when you want it, and this
 * guard holds both halves of that in place:
 *
 *   1. SELECTING A MEDICINE DOES NOT OPEN A DIALOG. `addItem` may point the
 *      screen at the new line and may put the cursor in a cell. It may not
 *      call `setEditing`, which is what raises the full editor.
 *
 *   2. ALL FOUR ROW SHAPES CARRY ALL TEN COLUMNS. The header strip, a real
 *      line, the "search for a medicine" row, and the ruled rows below are
 *      four separate pieces of markup sharing one grid template. A column
 *      added to one and forgotten in another does not fail, error, or look
 *      broken on an empty screen — every rule after the missing cell simply
 *      draws in the wrong place, and only once there is something in the
 *      table. That is the failure this file exists for.
 *
 *   3. AND IT MEASURES, rather than trusting the cascade. Three other
 *      `grid-template-columns` declarations for `.rx-item-head` exist above
 *      the one that wins, left over from the layout before this one. Counting
 *      tracks in the stylesheet by eye picks the wrong rule; Chromium does
 *      not. So the header and a row are laid out and compared cell by cell,
 *      and every cell is checked for ink painted past its own content box —
 *      the fault that reads as "the padding is wrong" and is actually a word
 *      too big for the column it was given.
 *
 * Run: node qa/the-whole-line-is-in-the-table.mjs [--plant]
 */
// Playwright is not a dependency of this repository; it is here because this
// machine brought it, so it is imported by the path it actually lives at.
import { chromium } from "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core/index.mjs";
import { readFileSync, writeFileSync } from "node:fs";
import { spawnSync } from "node:child_process";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { readSource } from "./normalise.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = join(HERE, "..");
const SRC = join(ROOT, "frontend", "src");
const PAGE = join(SRC, "pages", "Dispense.tsx");
const SHELL = "C:/Users/PC/AppData/Local/ms-playwright/"
  + "chromium_headless_shell-1228/chrome-headless-shell-win64/"
  + "chrome-headless-shell.exe";

/** The ten columns, left to right, by the class each cell carries.
 *
 *  This list IS the contract. Every one of the four row shapes names every one
 *  of these exactly once, in this order, which is what makes them one table
 *  instead of four that happen to agree. */
const COLUMNS = [
  "rx-item-name", "rx-item-qty", "rx-item-sig",
  "rx-item-dx", "rx-item-rpt", "rx-item-days", "rx-item-auto",
  "rx-item-money", "rx-item-margin", "rx-item-actions",
];

/** The two columns that are MEANT to cut their contents off.
 *
 *  Medicine and Directions take the grid's `fr` tracks: they are given what
 *  is left after the eight sized columns, a medicine name is as long as a
 *  medicine name is, and the answer to a cut-off one is the tooltip, not a
 *  wider column. Every other cell holds something of a known size and must
 *  fit it — and every HEADING must fit, in all ten, because a column name
 *  with its last letter shaved off is how the whole "AMOUNT was one pixel
 *  from the rule beside it" business was reported as a padding fault. */
const FLUID = new Set(["rx-item-name", "rx-item-sig"]);

/** The four pieces of markup that have to agree, and where each one starts. */
const SHAPES = [
  { what: "the column headings", from: "rx-item-head rx-item-cols" },
  { what: "a line on the script", from: 'onClick={() => setOpenItem(idx)}' },
  { what: "the add-a-medicine row", from: "rx-item rx-item-new" },
  { what: "the ruled rows below the script", from: "rx-item rx-item-waiting" },
];

// ---------------------------------------------------------------------------
// 1 and 2: read the page.
// ---------------------------------------------------------------------------

function sourceFaults() {
  const bad = [];
  const page = readSource(PAGE);

  // The shape this guard measures has to be the shape the product has.
  if (!page.includes("disp-grid") || !page.includes("rx-item-head")) {
    return [`Dispense.tsx no longer builds its table from \`disp-grid\` and `
      + `\`rx-item-head\`, so this check is measuring something the product `
      + `does not have. Update it against the page.`];
  }

  // ---- 1. the dialog does not open itself -------------------------------
  const add = page.slice(page.indexOf("function addItem(p: Product)"));
  const body = add.slice(0, add.indexOf("\n  }\n"));
  if (!body) {
    bad.push("addItem could not be read out of Dispense.tsx, so whether "
      + "choosing a medicine opens a dialog is unchecked");
  } else if (/setEditing\(/.test(body)) {
    bad.push("choosing a medicine opens the line editor over the table again "
      + "(addItem calls setEditing). Everything that dialog held is a column "
      + "now; opening it on every medicine added puts a dialog between a "
      + "dispenser and the next box they were going to scan");
  }

  // ---- 2. the four shapes carry the same ten columns --------------------
  const starts = SHAPES.map((s) => ({ ...s, at: page.indexOf(s.from) }));
  for (const s of starts) {
    if (s.at < 0) {
      bad.push(`${s.what} could not be found in Dispense.tsx (looked for `
        + `\`${s.from}\`), so its columns are unchecked`);
    }
  }
  const found = starts.filter((s) => s.at >= 0).sort((a, b) => a.at - b.at);
  for (let i = 0; i < found.length; i += 1) {
    const s = found[i];
    // To the next shape, or to the end of the table. The shapes appear in
    // source order, so one block ends where the next begins.
    const end = i + 1 < found.length ? found[i + 1].at : page.length;
    const block = page.slice(s.at, end);
    for (const col of COLUMNS) {
      // Word-bounded, or rx-item-days would be found inside nothing and
      // rx-item-name inside rx-item-names if one ever existed.
      const hits = (block.match(new RegExp(`${col}(?![\\w-])`, "g")) || []).length;
      if (hits === 0) {
        bad.push(`${s.what} has no \`${col}\` cell. All ten columns are one `
          + `grid template, so a shape missing one draws every rule after it `
          + `in the wrong place — and only once there is something in the `
          + `table, which is the only time anybody looks at it`);
      }
    }
  }
  return bad;
}

// ---------------------------------------------------------------------------
// 3: lay it out and measure it.
// ---------------------------------------------------------------------------

/** The header and one row, in the classes the page uses, at the widths this
 *  product is actually run at. Written here rather than imported, and kept
 *  honest by the source check above. */
function markup({ shortRow } = {}) {
  const head = `<div class="rx-item-head rx-item-cols">
    <span class="rx-item-name rx-col-edit" data-c="rx-item-name">Medicine</span>
    <span class="rx-item-qty rx-col-edit" data-c="rx-item-qty">Qty</span>
    <span class="rx-item-sig rx-col-edit" data-c="rx-item-sig">Directions</span>
    <span class="rx-item-dx rx-col-edit" data-c="rx-item-dx">Dx</span>
    <span class="rx-item-rpt rx-col-edit" data-c="rx-item-rpt">Rpt</span>
    <span class="rx-item-days rx-col-edit" data-c="rx-item-days">Days</span>
    <span class="rx-item-auto" data-c="rx-item-auto">Auto</span>
    <span class="rx-item-money rx-col-edit" data-c="rx-item-money">Amount</span>
    <span class="rx-item-margin" data-c="rx-item-margin">Margin</span>
    <span class="rx-item-actions" data-c="rx-item-actions">Action</span>
  </div>`;
  // The widest plausible content in each cell: a long medicine name, a
  // three-figure quantity beside the shelf-count button, a real sig, a code
  // with a decimal point in it.
  const cells = [
    `<span class="rx-item-name tone-medicine" data-c="rx-item-name"
       ><span class="cell-text">Co-amoxiclav 875/125mg tablets</span
       ><span class="badge muted">S2 · register</span></span>`,
    `<span class="rx-item-qty is-short" data-c="rx-item-qty"
       ><span class="rx-qty-n">180</span
       ><button class="rx-qty-fix">!</button></span>`,
    `<span class="rx-item-sig" data-c="rx-item-sig"><span class="cell-text"
       >Take ONE tablet three times a day after food</span></span>`,
    `<span class="rx-item-dx" data-c="rx-item-dx"
       ><span class="cell-text">Z76.9</span></span>`,
    `<span class="rx-item-rpt" data-c="rx-item-rpt">6</span>`,
    `<span class="rx-item-days" data-c="rx-item-days">180</span>`,
    `<span class="rx-item-auto" data-c="rx-item-auto"
       ><button class="rx-auto is-on">A</button></span>`,
    `<span class="rx-item-money" data-c="rx-item-money">$1,240.00</span>`,
    `<span class="rx-item-margin" data-c="rx-item-margin"
       ><span class="badge">42%</span></span>`,
    `<span class="rx-item-actions" data-c="rx-item-actions"
       ><button class="rx-icon">a</button><button class="rx-icon">b</button
       ><button class="rx-icon">c</button></span>`,
  ];
  // THE PLANT: a row one cell short of its header, which is the fault this
  // half of the guard is for. It is not an error and it does not look broken.
  const row = `<div class="rx-item"><div class="rx-item-head">${
    (shortRow ? cells.filter((_, i) => i !== 4) : cells).join("")
  }</div></div>`;
  return `<div class="shell"><div class="content"><main class="main">
    <div class="disp-dense"><div class="card sec-medicines">
      <div class="disp-grid">${head}${row}</div>
    </div></div></main></div></div>`;
}

async function layoutFaults({ shortRow } = {}) {
  const bad = [];
  const css = readFileSync(join(SRC, "styles.css"), "utf8");
  const browser = await chromium.launch({ executablePath: SHELL });
  try {
    for (const width of [1440, 1280, 1152, 1024]) {
      const page = await browser.newPage({ viewport: { width, height: 900 } });
      await page.setContent(`<!doctype html><html><head><meta charset="utf-8">
        <style>${css}</style></head><body>${markup({ shortRow })}</body></html>`);
      const m = await page.evaluate((cols) => {
        const box = (n) => {
          const r = n.getBoundingClientRect();
          const cs = getComputedStyle(n);
          // How much of the CONTENT box is left over after what is actually
          // painted in it. A flex container's scrollWidth cannot answer this:
          // a centred item that fits reports a clean fit whether or not it
          // does. So the ink is measured with a Range over the contents.
          const inner = r.width
            - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight);
          const rng = document.createRange();
          rng.selectNodeContents(n);
          const ink = rng.getBoundingClientRect().width;
          return { left: Math.round(r.left), width: Math.round(r.width),
                   room: Math.round(inner - ink) };
        };
        const head = document.querySelector(".rx-item-cols");
        const row = document.querySelector(".rx-item:not(.rx-item-cols) .rx-item-head");
        const pick = (el) => Object.fromEntries(cols.map((c) => {
          const n = el.querySelector(`[data-c="${c}"]`);
          return [c, n ? box(n) : null];
        }));
        return {
          tracks: getComputedStyle(row).gridTemplateColumns.split(" ").length,
          kids: row.children.length,
          heads: head.children.length,
          head: pick(head), row: pick(row),
        };
      }, COLUMNS);
      await page.close();

      const at = `at ${width}px`;

      if (m.tracks !== COLUMNS.length) {
        bad.push(`${at} the row resolves to ${m.tracks} column(s) and the `
          + `table has ${COLUMNS.length}. The declaration that wins the `
          + `cascade is not the one that was edited — there are three older `
          + `\`grid-template-columns\` for .rx-item-head above it`);
      }
      if (m.kids !== m.heads) {
        bad.push(`${at} the headings have ${m.heads} cell(s) and the row has `
          + `${m.kids}`);
      }

      for (const col of COLUMNS) {
        const h = m.head[col];
        const r = m.row[col];
        if (!h) { bad.push(`${at} the headings have no ${col} cell`); continue; }
        if (!r) { bad.push(`${at} the row has no ${col} cell`); continue; }
        if (h.left !== r.left || h.width !== r.width) {
          bad.push(`${at} the ${col} column's heading is at ${h.left}px wide `
            + `${h.width}px and the cell under it is at ${r.left}px wide `
            + `${r.width}px. The heading no longer sits over its column, and `
            + `every column after it is out too`);
        }
        for (const [which, cell] of [["heading", h], ["cell", r]]) {
          if (which === "cell" && FLUID.has(col)) continue;
          if (cell.room < 0) {
            bad.push(`${at} the ${col} ${which} paints ${-cell.room}px past `
              + `its own content box. This reads as a padding fault and is `
              + `not one: the content is too big for the column it was given`);
          }
        }
      }
    }
  } finally {
    await browser.close();
  }
  return bad;
}

// ---------------------------------------------------------------------------

/** A thin cell under the pointer must give itself room WITHOUT moving the
 *  table. Both halves matter and the second is the one that bites:
 *
 *  Widening a track re-flows the row. Medicine and Directions are the two
 *  flexible columns and both sit to the LEFT of every thin one, so they give
 *  up the width and the hovered cell's own left edge moves left with them. A
 *  pointer near that edge then falls outside the cell, the hover ends, the
 *  table snaps back, the pointer is inside again - a column that flickers
 *  under the hand. It also puts that row out of step with the header for as
 *  long as it is hovered.
 *
 *  So this measures the cell at rest, puts the pointer on it, and measures
 *  again: wider, same left edge, and the HEADER's matching cell not moved at
 *  all - which is what proves the row rose rather than the grid re-flowed.
 */
/** A COLUMN WIDENS. NOT A CELL, AND NOT A LAYER.
 *
 *  Six of these columns are narrower than a control needs, so one of them
 *  takes room while it is being used. What that has to look like was settled
 *  from the counter, and it is four things at once:
 *
 *    1. THE WHOLE COLUMN, top to bottom. The cell under the hand widens and
 *       so does its heading and every other row, because they are a column.
 *       A cell that widens alone leaves the row disagreeing with its own
 *       headings for as long as a hand is on it.
 *    2. NOTHING IS COVERED. No cell is drawn over the one before or after it.
 *       A figure a person came to read must not end up half behind a box -
 *       `$1,240.00` with its first characters covered reads as `40.00`, at
 *       full strength, in the same type as every other figure on the row.
 *    3. NOTHING IS LOST. Every other column is still drawn and still has
 *       width. The room comes off the two fluid columns, which ellipsise.
 *    4. THE TABLE DOES NOT MOVE. The row is the same width before and after,
 *       so the thing is momentary arithmetic inside a fixed box.
 *
 *  All four are measured, on all six columns, because the first three can
 *  each be met while another is broken - and the design that was shipped
 *  before this met 4 by breaking 1 and 2.
 */
async function hoverFaults() {
  const bad = [];
  const css = readFileSync(join(SRC, "styles.css"), "utf8");
  const browser = await chromium.launch({ executablePath: SHELL });
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
    await page.setContent(`<!doctype html><html><head><meta charset="utf-8">
      <style>${css}</style></head><body>${markup()}</body></html>`);

    // Every box in the heading row and in the line, in one read, so the two
    // can be compared column for column.
    const shot = () => page.evaluate(() => {
      const read = (row) => [...row.children].map((n) => {
        const r = n.getBoundingClientRect();
        return { c: n.dataset.c || n.className,
                 left: Math.round(r.left * 10) / 10,
                 right: Math.round(r.right * 10) / 10,
                 width: Math.round(r.width * 10) / 10 };
      });
      const line = document.querySelector(".rx-item > .rx-item-head");
      return {
        head: read(document.querySelector(".rx-item-cols")),
        row: read(line),
        total: Math.round(line.getBoundingClientRect().width * 10) / 10,
      };
    });

    // The pointer is moved to the cell's own middle rather than asked to
    // hover it. Playwright's hover first checks the element can be clicked,
    // and an EMPTY cell in a ruled row cannot - which is exactly the cell
    // this has to be able to put a pointer on to prove it widens nothing.
    const point = async (x, y) => {
      await page.mouse.move(x, y);
      await page.waitForTimeout(220);
    };
    const away = async () => { await page.mouse.move(2, 2);
                               await page.waitForTimeout(220); };

    const THIN = ["rx-item-qty", "rx-item-dx", "rx-item-rpt", "rx-item-days",
                  "rx-item-auto", "rx-item-margin"];
    // BOTH CELLS OF THE COLUMN GET THE POINTER.
    //
    // A heading is part of its column, so hovering one has to widen the
    // column exactly as hovering a line does - the pharmacy's own words: it
    // does not matter whether the cell is a header or an inner one. It was
    // built the other way round first, with the headings deliberately inert,
    // which left a dead strip along the top of every narrow column and was
    // reported as the behaviour simply not being there.
    const WHERE = [
      ["the line", ".rx-item > .rx-item-head"],
      ["the heading", ".rx-item-cols"],
    ];
    for (const col of THIN) {
     for (const [whose, rowSel] of WHERE) {
      await away();
      const was = await shot();
      const i = was.row.findIndex((b) => b.c === col);
      if (i < 0) { bad.push(`no ${col} cell in the row to put a pointer on`); continue; }
      const at = await page.evaluate(([c, sel]) => {
        const n = document.querySelector(`${sel} > [data-c="${c}"]`);
        if (!n) return null;
        const r = n.getBoundingClientRect();
        return { x: Math.round(r.left + r.width / 2),
                 y: Math.round(r.top + r.height / 2) };
      }, [col, rowSel]);
      if (!at) { bad.push(`no ${col} cell in ${whose} to put a pointer on`); continue; }
      await point(at.x, at.y);
      const now = await shot();

      if (!(now.row[i].width > was.row[i].width)) {
        bad.push(`a pointer on ${whose} of ${col} takes the column no room `
          + `(${was.row[i].width}px either way). A number field with the `
          + `browser's spinner inside ${was.row[i].width}px is a control `
          + `nobody can use, and a heading that widens nothing is a dead `
          + `strip along the top of the column`);
        continue;
      }
      // 1. The column, not the cell.
      if (!(now.head[i].width > was.head[i].width)) {
        bad.push(`${col} widened to ${now.row[i].width}px and its HEADING `
          + `stayed at ${now.head[i].width}px. A cell is not a column: the `
          + `line and the headings above it disagree for as long as a hand `
          + `is on it`);
      }
      if (Math.abs(now.head[i].left - now.row[i].left) > 1
          || Math.abs(now.head[i].right - now.row[i].right) > 1) {
        bad.push(`${col} is at ${now.row[i].left}..${now.row[i].right} while `
          + `its heading is at ${now.head[i].left}..${now.head[i].right}: the `
          + `column is not widening top to bottom`);
      }
      // 2. Nothing covered.
      for (const where of ["row", "head"]) {
        for (let j = 0; j + 1 < now[where].length; j += 1) {
          if (now[where][j].right > now[where][j + 1].left + 1) {
            bad.push(`with ${col} open, ${now[where][j].c} reaches `
              + `${now[where][j].right} and ${now[where][j + 1].c} begins at `
              + `${now[where][j + 1].left} in the ${where}: one is drawn over `
              + `the other, so what is underneath is buried`);
            break;
          }
        }
      }
      // 3. Nothing lost.
      const gone = now.row.filter((b) => b.width < 3).map((b) => b.c);
      if (gone.length) {
        bad.push(`with ${col} open, ${gone.join(", ")} has nothing left to be `
          + `drawn in. Every column stays visible: the room comes off the two `
          + `fluid columns, which ellipsise`);
      }
      // 4. The table does not move.
      if (Math.abs(now.total - was.total) > 1) {
        bad.push(`the row is ${was.total}px wide and ${now.total}px with `
          + `${col} open from ${whose}: widening a column must not change `
          + `the table`);
      }
     }
    }
    await away();

    // AND A RULED ROW IS STILL THE COLUMN.
    //
    // This measured the opposite first: an empty cell was required to widen
    // nothing, on the argument that a cell with nothing in it has nothing to
    // show. That was the overlay's rule, where widening meant a box lifting
    // out of one cell. A column widening is the column making room, and on a
    // part-filled script most of a narrow column's surface is these rows - so
    // a hand landing there and nothing happening is the behaviour being
    // absent, which is how it was reported from the counter.
    await page.evaluate(() => {
      const row = document.querySelector(".rx-item:not(.rx-item-cols)");
      const ruled = row.cloneNode(true);
      ruled.classList.add("rx-item-waiting");
      [...ruled.querySelector(".rx-item-head").children].forEach((c) => {
        c.innerHTML = ""; c.setAttribute("data-c", "ruled-" + c.dataset.c);
      });
      row.after(ruled);
    });
    const rWas = await shot();
    const rBox = await page.evaluate(() => {
      const n = document.querySelector(
        '.rx-item-waiting .rx-item-head > [data-c="ruled-rx-item-dx"]');
      if (!n) return null;
      const r = n.getBoundingClientRect();
      return { x: Math.round(r.left + r.width / 2),
               y: Math.round(r.top + r.height / 2) };
    });
    if (rBox) {
      await point(rBox.x, rBox.y);
      const rNow = await shot();
      const j = rNow.row.findIndex((b) => b.c === "rx-item-dx");
      if (!(rNow.row[j].width > rWas.row[j].width)) {
        bad.push(`a pointer on an empty cell in a ruled row left the Dx `
          + `column at ${rWas.row[j].width}px. Those rows are most of a `
          + `narrow column's surface on a part-filled script, so a hand `
          + `landing on one and nothing happening reads as the column `
          + `widening not being there at all`);
      }
    }
  } finally {
    await browser.close();
  }
  return bad;
}

async function faults() {
  return [...sourceFaults(), ...await layoutFaults(), ...await hoverFaults()];
}

if (process.argv.includes("--plant")) {
  // TWO FAULTS, BOTH PROVEN SEPARATELY.
  //
  // The layout half plants its own fault in the markup it builds, so it needs
  // no file edited. The source half plants a real edit to Dispense.tsx, and a
  // module that has already read that file cannot re-read it — so that half
  // runs in a fresh process.
  const shortRow = await layoutFaults({ shortRow: true });
  const caughtRow = shortRow.some((b) => /cell\(s\) and the row has/.test(b)
    || /heading is at/.test(b));

  // THE PLANT FOR THE HOVER HALF IS THE DESIGN THAT WAS SHIPPED BEFORE IT:
  // the hovered cell keeps its track and rises over its neighbours on a
  // shadow. It looks right in a screenshot, the table never moves, and it
  // buries the two columns beside it while leaving the heading narrow.
  const cssFile = join(SRC, "styles.css");
  const cssWas = readFileSync(cssFile, "utf8");
  let caughtRise = false;
  let riseSaid = "";
  try {
    writeFileSync(cssFile, cssWas + `
.disp-dense .disp-grid .rx-item-head > .rx-item-dx:not(:empty):hover {
  position: relative; z-index: 5; justify-self: start;
  width: max-content; min-width: calc(100% + 2.75rem); overflow: visible;
  background: var(--surface); box-shadow: 0 0 0 1px var(--rule);
}
`);
    const out = await hoverFaults();
    const said = out.join(" | ");
    caughtRise = /is drawn over the other|drawn over/.test(said)
      && /stayed at|not widening top to bottom/.test(said);
    if (!caughtRise) riseSaid = said.slice(0, 400);
  } finally {
    writeFileSync(cssFile, cssWas);
  }

  // AND THE PLANT FOR THE RULED ROWS IS THE ONE DECLARATION THAT BROKE THEM:
  // `pointer-events: none` on the waiting row. It was there to stop a ruled
  // line looking like something you could act on, and it made the pointer
  // fall through the row to the table behind it - so an empty cell was never
  // hovered and its column never widened, which is how this was reported
  // from the counter. It is invisible in any screenshot.
  let caughtRuled = false;
  let ruledSaid = "";
  try {
    writeFileSync(cssFile, cssWas + `
.disp-dense .rx-item-waiting { pointer-events: none; }
`);
    const out = await hoverFaults();
    const saidIt = out.join(" | ");
    caughtRuled = /empty cell in a ruled row/.test(saidIt);
    if (!caughtRuled) ruledSaid = saidIt.slice(0, 400);
  } finally {
    writeFileSync(cssFile, cssWas);
  }

  const was = readFileSync(PAGE, "utf8");
  let caughtDialog = false;
  let said = "";
  try {
    const broken = was.replace(
      "    startCellEdit({ product: p, quantity: 1, dosage_instructions: \"\" } as DraftItem,",
      "    setEditing(items.length);\r\n"
      + "    startCellEdit({ product: p, quantity: 1, dosage_instructions: \"\" } as DraftItem,");
    if (broken === was) {
      said = "could not find the line in addItem to break";
    } else {
      writeFileSync(PAGE, broken);
      const out = spawnSync(process.execPath, [fileURLToPath(import.meta.url)],
                            { cwd: ROOT, encoding: "utf8" });
      caughtDialog = out.status !== 0
        && /opens the line editor over the table again/.test(out.stdout);
      if (!caughtDialog) said = (out.stdout || out.stderr || "").trim().slice(-400);
    }
  } finally {
    writeFileSync(PAGE, was);
  }

  console.log(caughtRow
    ? "  ok   a row one cell short of its header is caught"
    : "  FAIL a row one cell short of its header laid out and nothing noticed");
  console.log(caughtRise
    ? "  ok   a cell that rises over its neighbours instead of widening its "
      + "whole column is caught"
    : "  FAIL a cell rose over the two columns beside it, with its own "
      + `heading left narrow, and nothing noticed. ${riseSaid}`);
  console.log(caughtRuled
    ? "  ok   a ruled row that lets the pointer fall through it is caught"
    : "  FAIL the waiting rows went back to refusing the pointer, so an "
      + `empty cell widened nothing, and nothing noticed. ${ruledSaid}`);
  console.log(caughtDialog
    ? "  ok   the dialog opening itself on every medicine added is caught"
    : `  FAIL the dialog was put back and nothing noticed. ${said}`);
  process.exit(caughtRow && caughtRise && caughtRuled && caughtDialog ? 0 : 1);
}

const bad = await faults();
if (!bad.length) {
  console.log("ok  the whole line is in the table: ten columns, four row "
    + "shapes that agree, nothing painted past its own cell, and no dialog "
    + "opening itself on a medicine.");
  process.exit(0);
}
console.log(`\nFAIL  ${bad.length} fault(s) in the dispensary table\n`);
for (const line of bad) console.log("  " + line);
process.exit(1);
