/**
 * An action button states its own emphasis, and carries a mark.
 *
 * THE RULE, IN THE WORDS IT WAS GIVEN IN
 *
 * "Every button should be beautiful and intuitive, and every action button
 * should have an icon if need be. People scan things, they don't read them."
 *
 * That is not decoration. A dispenser works this product with a queue in front
 * of them. They find a control by its shape and its mark, not by reading three
 * sentences of buttons left to right, and a row of identical dark pills has to
 * be read every single time.
 *
 * WHAT WAS WRONG, MEASURED BEFORE ANYTHING WAS CHANGED
 *
 *   419 of 550 labelled buttons carried no mark at all. Three quarters.
 *
 *   The base rule paints `button, .btn` with the accent, so a button naming no
 *   emphasis is solid because nobody said otherwise. That is how a detail page
 *   came to show "Dispense it" and "Reprint labels" as two identical black
 *   pills with nothing to say which was the point. `btn sm` and `btn small`
 *   were the same fault wearing a size.
 *
 * WHAT THIS CHECKS, AND THE ONE IT DELIBERATELY DOES NOT
 *
 *   EVERY `.btn` NAMES ITS EMPHASIS. Exact: it needs no condition evaluated
 *   and has no false positives. This is the root cause and the check that
 *   earns its place.
 *
 *   A LABELLED BUTTON CARRIES A MARK, counted against a backlog that may
 *   shrink and must not grow, so what is left is a number rather than an
 *   intention. A backlog rather than a hard rule because the remaining labels
 *   are bespoke sentences whose verb names no act — "Never mind", "Only the
 *   ones I picked" — and a mark that does not mean something precise is noise
 *   on exactly the screen this rule is about.
 *
 *   TWO SOLID BUTTONS IN ONE ROW, counted only among buttons with no condition
 *   in front of them. Most buttons in these rows are conditional: a ternary's
 *   branches, or `{status === "pending" && …}` beside `{status === "out" && …}`.
 *   Those cannot both be on screen and this cannot evaluate a condition to know
 *   it. Counting them reported fourteen rows of which eleven could not exist,
 *   which is a check describing the source rather than the screen. Narrow and
 *   sound beats wide and wrong.
 *
 * Run: node qa/an-action-can-be-scanned.mjs [--plant]
 */
import { readdirSync, statSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { readSource } from "./normalise.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = join(HERE, "..");
const SRC = join(ROOT, "frontend", "src");

/** How many labelled buttons may still be bare. Measured, and it comes down. */
const BACKLOG = 200;

const TAGS = ["button", "Link", "BusyButton"];
const HAS_ICON = /<[A-Z][A-Za-z0-9]*[\s/]/;
const EMPHASIS = /\b(primary|secondary|ghost|danger|link)\b/;

function files(dir) {
  const out = [];
  for (const name of readdirSync(dir)) {
    const at = join(dir, name);
    if (statSync(at).isDirectory()) out.push(...files(at));
    else if (name.endsWith(".tsx")) out.push(at);
  }
  return out;
}

/**
 * Past the `>` that really ends the tag, counting braces and respecting quotes.
 *
 * `<button[^>]*>` stops at the `>` of `=>` in a handler, and almost every
 * button here has one. Measured that way, 257 buttons looked as though they
 * had complicated labels. They had "Cancel".
 */
function endOfTag(src, start) {
  let depth = 0;
  let quote = "";
  for (let i = start; i < src.length; i++) {
    const ch = src[i];
    if (quote) {
      if (ch === "\\") { i++; continue; }
      if (ch === quote) quote = "";
    } else if (ch === '"' || ch === "'" || ch === "`") {
      quote = ch;
    } else if (ch === "{") {
      depth++;
    } else if (ch === "}") {
      depth--;
    } else if (ch === ">" && depth === 0) {
      return i + 1;
    }
  }
  return -1;
}

/** Where the `<div>` opened just before `from` closes. Counts nested divs. */
function closeOfDiv(src, from) {
  let depth = 1;
  const re = /<div\b|<\/div>/g;
  re.lastIndex = from;
  let m;
  while ((m = re.exec(src))) {
    depth += m[0] === "</div>" ? -1 : 1;
    if (depth === 0) return m.index;
  }
  return src.length;
}

function buttons(src) {
  const out = [];
  const re = new RegExp("<(" + TAGS.join("|") + ")\\b", "g");
  let m;
  while ((m = re.exec(src))) {
    const openEnd = endOfTag(src, m.index);
    if (openEnd < 0 || src[openEnd - 2] === "/") continue;
    const close = src.indexOf("</" + m[1] + ">", openEnd);
    if (close < 0) continue;
    const opening = src.slice(m.index, openEnd);
    const cls = /className=(?:"([^"]*)"|\{`([^`]*)`\})/.exec(opening);
    const classes = (cls && (cls[1] || cls[2])) || "";
    if (!/\bbtn\b/.test(classes)) continue;
    out.push({
      classes,
      body: src.slice(openEnd, close),
      start: m.index,
      end: close,
    });
  }
  return out;
}

function strip(src) {
  return src.replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "");
}

function look() {
  let labelled = 0;
  let bare = 0;
  const loudRows = [];
  const accidental = [];

  for (const file of files(SRC)) {
    const src = strip(readSource(file));
    const name = file.split(/[\\/]/).pop();

    for (const b of buttons(src)) {
      const text = b.body.replace(/<[^>]*>/g, "")
                         .replace(/\{[^{}]*\}/g, "").trim();
      if (!text) continue;                 // an icon-only control is fine
      labelled++;
      if (!HAS_ICON.test(b.body)) bare++;
      if (!EMPHASIS.test(b.classes)) {
        accidental.push(name + ': "' + text.slice(0, 32) + '" has class "'
          + b.classes + '", which names no emphasis, so it takes the accent '
          + "from the base rule and shouts without being asked to");
      }
    }

    const rows = src.matchAll(
      /className="(?:page-actions|modal-actions)"[^>]*>/g);
    for (const m of rows) {
      const from = m.index + m[0].length;
      const slice = src.slice(from, closeOfDiv(src, from));
      const solid = buttons(slice).filter(
        (b) => /\bprimary\b/.test(b.classes)
          || !/\b(secondary|ghost|link|danger)\b/.test(b.classes));
      const always = solid.filter((b) => {
        const before = slice.slice(Math.max(0, b.start - 140), b.start)
          .trimEnd();
        // The three shapes a guard takes here, each optionally opening a
        // parenthesis: `cond && (`, `cond ? (`, and the `: (` that starts a
        // ternary's other branch.
        return !/&&\s*\(?$/.test(before)
          && !/\?\s*\(?$/.test(before)
          && !/(^|\n)\s*:\s*\(?$/.test(before);
      });
      if (always.length > 1) {
        loudRows.push(name + ": an action row shows " + always.length
          + " solid buttons at once, none of them conditional. One action is "
          + "the point of a screen and the rest are available; two primaries "
          + "is the same as none");
      }
    }
  }
  return { labelled, bare, loudRows, accidental };
}

function faults() {
  const { labelled, bare, loudRows, accidental } = look();
  const bad = [...accidental, ...loudRows];
  if (bare > BACKLOG) {
    bad.push(bare + " of " + labelled + " labelled buttons carry no mark, "
      + "against a backlog of " + BACKLOG + ". People scan a screen rather "
      + "than read it, so a button with no mark has to be read. Add one with "
      + "tools/add_button_icons.py, or give its verb a mark in "
      + "tools/button_icons.py");
  }
  return { bad, labelled, bare };
}

if (process.argv.includes("--plant")) {
  // The fault as reported: a button that takes the accent because nobody said
  // otherwise, sitting beside one that asked for it.
  const { accidental } = look();
  if (accidental.length) {
    console.log("FAIL  could not plant: " + accidental.length + " button(s) "
      + "already name no emphasis, so the check is already failing");
    process.exit(1);
  }
  const pretend = buttons('<button className="btn small">Reprint labels</button>');
  const flagged = pretend.filter((b) => !EMPHASIS.test(b.classes));
  if (!flagged.length) {
    console.log("FAIL  a button with class \"btn small\" was not treated as "
      + "naming no emphasis, which is the exact fault reported");
    process.exit(1);
  }
  console.log('ok  planted fault caught: a button classed "btn small" names '
    + "no emphasis and would take the accent from the base rule");
  process.exit(0);
}

const { bad, labelled, bare } = faults();
if (!bad.length) {
  console.log("ok  every one of the " + labelled + " labelled buttons names "
    + "its own emphasis, no action row shows two solid buttons at once, and "
    + (labelled - bare) + " of them carry a mark (" + bare + " bare, against "
    + "a backlog of " + BACKLOG + ")");
  process.exit(0);
}
console.log("\nFAIL  " + bad.length + " thing(s) a person would have to read "
  + "instead of scan\n");
for (const line of bad) console.log("  " + line);
process.exit(1);
