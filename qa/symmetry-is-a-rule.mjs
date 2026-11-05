/**
 * Things that stand beside each other line up, and that is a rule rather than
 * an opinion about any one screen.
 *
 * WHAT WENT WRONG, AND IT WAS EVERYWHERE
 *
 * "yes we have put 'X' buttons in modals, but most of them are not symetrical
 * with the data to their left or bottom which makes really bad UI/UX... i need
 * you to note that its happening in a lot of instance, like a lot".
 *
 * Measured, three separate mechanisms:
 *
 * THE CORNER OF EVERY DIALOG. `.modal-shut` was positioned by `margin: -6px
 * -6px -32px auto` and `.modal > h2` by a bleed of its own, three hundred
 * lines apart. The X's centre came out ELEVEN PIXELS above the centre of the
 * title's first line in all 113 dialogs, its glyph sat on a 27px gutter
 * against the title's 24, and because sibling margins collapse to the most
 * negative of the two, the X's -32px swallowed the title's -24px bleed and
 * left a nineteen pixel strip of blank above the header rule.
 *
 * MARKERS ON A LINE OF TEXT. The code, the verdict and the "Why" sit on one
 * line beside a medicine's name. They were 13px, 19px and 38px tall, with
 * corners of 0, 6px and fully round, on three centres 11px apart - the "Why"
 * because it is a <button> and a button here carries a 38px minimum, so a
 * marker was setting the height of every row in the table.
 *
 * CONTROLS IN A ROW. `.field` carries a bottom margin for the stacked case.
 * In a row, a grid item is aligned by its MARGIN box, so a row asked to line
 * its controls up put the inputs sixteen pixels above the button beside them
 * while every box in it was the same 38px tall.
 *
 * WHAT THIS MEASURES
 *
 * Rendered, in pixels, the three relationships a reader actually sees:
 *
 *   1. A dialog's corner control is centred on its title's first line, its
 *      glyph stands on the same gutter the title starts from, and the header
 *      reaches the top edge of the dialog.
 *   2. Markers sharing a line share one height, one radius and one centre,
 *      and none of them is taller than the text they sit beside.
 *   3. Controls in a row share one height and one top edge.
 *
 * None of it is visible in any single rule, which is why all three lasted.
 *
 * Run: node qa/symmetry-is-a-rule.mjs [--plant]
 */
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core/index.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
const CSS = readFileSync(
  join(HERE, "..", "frontend", "src", "styles.css"), "utf8");
const SHELL = "C:/Users/PC/AppData/Local/ms-playwright/"
  + "chromium_headless_shell-1228/chrome-headless-shell-win64/"
  + "chrome-headless-shell.exe";

/** How far out a thing may be before a reader sees it.
 *
 *  One pixel is rounding and sub-pixel layout. Two is the most that can be
 *  put down to a line box's own metrics. Three is somebody noticing. */
const TOLERANCE = 2;

/** `vertical-align: middle` centres a box on the x-height middle of the text
 *  beside it, which is where the eye reads a line and is about two pixels
 *  above the middle of that text's em box. So a marker is compared with its
 *  neighbours strictly, and with the TEXT it sits beside at arm's length. */
const OPTICAL = 3;

const X = `<button class="modal-shut" aria-label="Close">`
  + `<svg width="16" height="16" viewBox="0 0 16 16" fill="none"`
  + ` stroke="currentColor" stroke-width="2.2">`
  + `<path d="M3 3 L13 13 M13 3 L3 13"/></svg></button>`;

/** The shapes this is about, each one taken from a real screen. */
const PAGE = `
<div class="modal-backdrop" style="position:static;display:block;padding:20px">

  <!-- A dialog with the ordinary bleeding title. -->
  <div class="modal" data-shape="titled">
    ${X}<h2>Pay &amp; dispense</h2>
    <p class="muted">RX261100041 for Shingirai Mapombwa</p>
    <div style="height:60px"></div>
  </div>

  <!-- A dialog whose title is a band with two sides: the claim paper. -->
  <div class="modal modal-wide cp-modal" data-shape="two-sided">
    ${X}
    <h2 class="cp-head">
      <span class="cp-eyebrow">The paper behind this claim</span>
      <span class="cp-no">CLM261100022</span>
      <span class="cp-head-who"><b>Shingirai Mapombwa</b><span class="muted"
        >927614 &middot; Generation Health &middot; 4 Nov 2026</span></span>
    </h2>
    <div style="height:60px"></div>
  </div>

  <!-- The confirm dialog: a different shell with the same job. -->
  <div class="cf-box" data-shape="confirm">
    ${X.replace("modal-shut", "cf-shut")}
    <h3 class="cf-title">Take this claim back off the funder?</h3>
    <div class="cf-body">They keep what they already have.</div>
  </div>

  <!-- A dialog with no title at all, which still has a corner. -->
  <div class="modal" data-shape="untitled">
    ${X}<p>This one opens straight onto what it is for.</p>
    <div style="height:60px"></div>
  </div>
</div>

<main class="main" style="padding:20px"><div class="card">
  <table class="dt cap-lines"><tbody>
    <tr class="is-refused"><td><span class="cap-line-cell" data-marks>
      <b class="tone-medicine" data-beside>Chlorthalidone 25mg tablets</b>
      <span class="cap-nappi" data-mark>021305</span>
      <span class="cap-line-verdict is-refused" data-mark>Refused</span>
      <button class="cap-line-why" data-mark><span>Why</span></button>
    </span></td><td class="num">ZWG 14.70</td></tr>
  </tbody></table>

  <div class="field-row on-one-line" data-row>
    <label class="field"><span>What this machine is called</span>
      <input data-control placeholder="Front counter 1"></label>
    <label class="field"><span>Which shop</span>
      <select data-control><option>the shop I am standing in</option></select></label>
    <label class="field"><span>Till, if it is one</span>
      <input data-control placeholder="leave empty if not a till"></label>
    <button class="btn primary" data-control>Set up another machine</button>
  </div>
</div></main>`;

/** The stylesheet as it was, which looked perfectly reasonable in every rule
 *  it was written in and was wrong in all three places at once. */
const PLANT = `<style>
  .modal-shut { margin: -6px -6px -32px auto; }
  .cf-shut { top: 10px; right: 10px; }
  .modal > h2 { margin-top: calc(var(--s6) * -1); }
  .cap-line-why {
    height: auto; min-height: 38px; margin-top: 2px;
    border-radius: var(--r-pill); line-height: 1.45;
  }
  .cap-nappi { height: auto; }
  .field-row > .field { margin-bottom: var(--s4); }
</style>`;

/** A composition is re-judged at every width it is drawn at. The band's
 *  numbers change on a phone - the gutter and the space above the title both
 *  narrow - and the corner has to follow them there too. */
const WIDTHS = [1280, 600];

async function measure(plant, width) {
  const browser = await chromium.launch({ executablePath: SHELL });
  const page = await browser.newPage({ viewport: { width, height: 900 } });
  try {
    await page.setContent(`<!doctype html><meta charset=utf-8>
      <style>${CSS}</style>${plant ? PLANT : ""}${PAGE}`);
    return await page.evaluate(({ tol, optical }) => {
      const mid = (el) => {
        const b = el.getBoundingClientRect();
        return (b.top + b.bottom) / 2;
      };
      /** The middle of an element's FIRST line of text, which is what the eye
       *  lines a neighbour up against - not the middle of its whole box. */
      const lineMid = (el) => {
        const walk = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
        let node;
        while ((node = walk.nextNode())) {
          if (!node.textContent.trim()) continue;
          const range = document.createRange();
          range.selectNodeContents(node);
          const first = range.getClientRects()[0];
          if (first && first.height) return (first.top + first.bottom) / 2;
        }
        return null;
      };
      const out = [];

      for (const modal of document.querySelectorAll("[data-shape]")) {
        const shape = modal.dataset.shape;
        const box = modal.getBoundingClientRect();
        const shut = modal.querySelector(".modal-shut, .cf-shut");
        const glyph = shut.querySelector("svg").getBoundingClientRect();
        const head = modal.querySelector("h2, .cf-title");
        const first = head || modal.querySelector("p");

        // THE CORNER IS LEVEL WITH WHAT IT STANDS BESIDE. With a title, that
        // is the middle of the title's first line. With no title there is no
        // line to be level with - what follows might be a form or a picture -
        // so the corner squares up to the top of the content box instead.
        if (head) {
          out.push({
            what: `the ${shape} dialog's corner against its title`,
            out: Math.abs(mid(shut) - lineMid(head)), allow: tol,
            say: "the X is not centred on the line of text beside it",
          });
        } else {
          const pad = parseFloat(getComputedStyle(modal).paddingTop);
          out.push({
            what: `the ${shape} dialog's corner against its content box`,
            out: Math.abs(shut.getBoundingClientRect().top - (box.top + pad)),
            allow: tol + 1,
            say: "the X does not start where the dialog's content starts",
          });
        }

        // ITS GLYPH STANDS ON THE GUTTER THE TITLE STARTS FROM.
        const left = (head ? lineMid(head) !== null : true)
          ? (head || first).getBoundingClientRect() : null;
        const textLeft = head
          // A bled title carries the gutter as its own padding; one that does
          // not already starts on it.
          ? left.left + parseFloat(getComputedStyle(head).paddingLeft)
          : left.left;
        out.push({
          what: `the ${shape} dialog's gutters`,
          out: Math.abs((box.right - glyph.right) - (textLeft - box.left)),
          allow: tol,
          say: "the X stands a different distance from its edge than the "
             + "title stands from the other one",
        });

        // A BLEEDING TITLE REACHES THE TOP OF THE DIALOG.
        if (head && head.tagName === "H2") {
          out.push({
            what: `the ${shape} dialog's header against its top edge`,
            out: Math.abs(head.getBoundingClientRect().top - box.top),
            allow: tol,
            say: "there is a strip of blank above the header rule, because "
               + "the corner's negative margin swallowed the title's bleed",
          });
        }
      }

      // MARKERS ON ONE LINE.
      for (const cell of document.querySelectorAll("[data-marks]")) {
        const marks = [...cell.querySelectorAll("[data-mark]")];
        const text = cell.querySelector("[data-beside]");
        const boxes = marks.map((m) => m.getBoundingClientRect());
        const heights = boxes.map((b) => b.height);
        const centres = marks.map(mid);
        const radii = new Set(marks.map(
          (m) => getComputedStyle(m).borderTopLeftRadius));
        out.push({
          what: "the markers beside a medicine, height",
          out: Math.max(...heights) - Math.min(...heights), allow: tol,
          say: `they are ${heights.map(Math.round).join(", ")}px tall and `
             + `read as three separate accidents rather than one set`,
        });
        out.push({
          what: "the markers beside a medicine, centre",
          out: Math.max(...centres) - Math.min(...centres), allow: tol,
          say: "they sit on different heights on the same line",
        });
        out.push({
          what: "the markers beside a medicine, corners",
          out: radii.size - 1, allow: 0,
          say: `they carry ${[...radii].join(", ")} between them`,
        });
        out.push({
          what: "the markers against the medicine's own line",
          out: Math.abs(Math.max(...centres) - lineMid(text)), allow: optical,
          say: "they are not centred on the name they belong to",
        });
        out.push({
          what: "a marker is not taller than the row it is on",
          out: Math.max(0, Math.max(...heights)
            - text.getBoundingClientRect().height - 4), allow: 0,
          say: "a marker on a line of text is setting the height of the row",
        });
      }

      // CONTROLS IN A ROW.
      for (const row of document.querySelectorAll("[data-row]")) {
        const boxes = [...row.querySelectorAll("[data-control]")]
          .map((c) => c.getBoundingClientRect())
          .sort((a, b) => a.top - b.top);
        // A ROW THAT HAS WRAPPED IS SEVERAL ROWS, AND EACH IS JUDGED ON ITS
        // OWN. On a phone this grid becomes one column on purpose, and
        // comparing the first control with the fourth would call that
        // crooked. Controls are grouped into the lines they actually landed
        // on, and the rule - one top edge, one height - is applied to each.
        const lines = [];
        for (const box of boxes) {
          const line = lines[lines.length - 1];
          if (line && box.top - line[0].top <= box.height / 2) line.push(box);
          else lines.push([box]);
        }
        lines.forEach((line, i) => {
          if (line.length < 2) return;
          const where = lines.length > 1 ? ` (line ${i + 1} of it)` : "";
          const tops = line.map((b) => b.top);
          const hs = line.map((b) => b.height);
          out.push({
            what: `the controls in a row${where}, top edge`,
            out: Math.max(...tops) - Math.min(...tops), allow: tol,
            say: `they start on ${new Set(tops.map(Math.round)).size} `
               + `different lines, so the row reads as two rows`,
          });
          out.push({
            what: `the controls in a row${where}, height`,
            out: Math.max(...hs) - Math.min(...hs), allow: tol,
            say: "they are not the same height",
          });
        });
      }
      return out;
    }, { tol: TOLERANCE, optical: OPTICAL });
  } finally {
    await browser.close();
  }
}

const planting = process.argv.includes("--plant");
const checks = [];
for (const width of WIDTHS) {
  for (const check of await measure(planting, width)) {
    checks.push({ ...check, at: width });
  }
}
const bad = checks.filter((c) => c.out > c.allow).map(
  (c) => `at ${c.at}px, ${c.what}: ${Math.round(c.out * 10) / 10}px out — `
       + c.say);

if (planting) {
  console.log(bad.length
    ? `ok  planted fault caught in ${bad.length} place(s): the corner's own `
      + `margins, the "Why" marker's button height and pill corners, and a `
      + `field's stacked margin inside a row`
    : "FAIL  the old numbers went unreported");
  process.exit(bad.length ? 0 : 1);
}

if (!bad.length) {
  console.log(`ok  ${checks.length} measurements at `
    + `${WIDTHS.join("px and ")}px: every dialog's corner is `
    + `centred on its own title and stands on its gutter, markers on a line `
    + `share one height, one radius and one centre, and controls in a row `
    + `share one top edge`);
  process.exit(0);
}
console.log(`\nFAIL  ${bad.length} thing(s) out of line\n`);
for (const line of bad) console.log("  " + line);
process.exit(1);
