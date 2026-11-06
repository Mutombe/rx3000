/**
 * A button that is not a button says so.
 *
 * WHAT WENT WRONG
 *
 * `button, .btn` paints EVERY <button> in the product with the accent fill,
 * at --control height, with --s4 either side. That is an opt-out default, and
 * the opt-out is easy to forget, because a class that sets a text colour and
 * a size LOOKS complete when you read it.
 *
 * The calendar shipped that way. Every one of its forty-two day cells, both
 * month arrows and the "Today" key were accent-filled blocks with the class's
 * own ink painted on top of them. Measured on the running screen:
 *
 *     .df-day     ink rgb(107,105,117) on fill rgb(27,27,34)    2.3:1
 *     .df-step    ink rgb( 60, 59, 71) on fill rgb(27,27,34)    1.3:1
 *     .df-quick   ink rgb( 27, 27, 34) on fill rgb(27,27,34)      1:1
 *
 * The last of those is the same colour on itself: the word "Today" was drawn
 * and could not be seen. It was reported from a photograph, with "the date
 * picker looks really bad", because nothing in the build could tell.
 *
 * THE RULE
 *
 * A classed <button> that sets its own text colour, or underlines itself, and
 * never sets a background, is painting that ink onto the accent fill. Either
 * it wants the fill - in which case it must not restate the ink - or it does
 * not, in which case it says so with a background of its own. `styles.css`
 * carries one shared reset for the chrome-less ones; adding a class to it is
 * the fix, and it is one line.
 *
 * WHAT IS NOT THIS FAULT
 *
 *   - a button wearing `btn`, `secondary`, `danger`, `ghost` or `primary`:
 *     those variants paint themselves, and a class beside them is adjusting
 *     a painted button rather than writing a new one;
 *   - a class that sets no colour at all: it keeps --accent-ink, which is
 *     what the fill was designed to be read against;
 *   - a :hover, :focus or [aria-pressed] rule, which describes a moment and
 *     not the resting state a person looks at.
 *
 * Run: node qa/a-button-that-is-not-a-button-says-so.mjs [--plant]
 */
import { readFileSync, readdirSync, statSync } from "node:fs";
import { dirname, join, relative } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));
const SRC = join(HERE, "..", "frontend", "src");
const SHEET = join(SRC, "styles.css");

/** The variants that paint themselves. A button wearing one of these is not
 *  writing new chrome, it is adjusting chrome that exists. */
const PAINTED = new Set(["btn", "secondary", "danger", "ghost", "primary"]);

/** Size variants. `small` and `sm` only set height and padding, and the name
 *  collides with `p.small`, whose colour has nothing to do with buttons. */
const SIZES = new Set(["small", "sm"]);

/** Split the sheet into rules ONCE, by hand.
 *
 *  A regex of the shape `[^{}]*\.cls[^{}]*\{` over four thousand lines
 *  backtracks without end - it ran for two minutes and was killed. Walking
 *  the braces is linear and is not clever. */
function rulesOf(css) {
  const out = [];
  let sel = "", body = "", inBody = false;
  for (const ch of css.replace(/\/\*[\s\S]*?\*\//g, " ")) {
    if (ch === "{") {
      if (/@/.test(sel.trim())) { inBody = false; sel = ""; continue; }
      inBody = true; body = ""; continue;
    }
    if (ch === "}") {
      if (inBody && sel.trim()) out.push([sel.trim(), body]);
      sel = ""; body = ""; inBody = false; continue;
    }
    if (inBody) body += ch; else sel += ch;
  }
  return out;
}

function screens(dir, out = []) {
  for (const n of readdirSync(dir)) {
    const p = join(dir, n);
    if (statSync(p).isDirectory()) screens(p, out);
    else if (/\.tsx$/.test(n)) out.push(p);
  }
  return out;
}

const esc = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
const NAMES = (c) => new RegExp(`(^|[^-\\w])\\.${esc(c)}(?![-\\w])`);
const PAINTS = /(^|;|\s)background(-color)?\s*:/;
const INK = /(^|;|\s)(color|text-decoration)\s*:/;
const MOMENT = /:(hover|focus|active|disabled|checked|focus-visible|focus-within)|\[aria-/;

function check(css) {
  const rules = rulesOf(css);

  /* Every class worn by a <button> somewhere in the product, and where. */
  const worn = new Map();
  for (const file of screens(SRC)) {
    const src = readFileSync(file, "utf8");
    const rel = relative(SRC, file).replace(/\\/g, "/");
    const re = /<button\b[^>]*?className=(?:"([^"]*)"|\{"([^"]*)"|\{`([^`]*)`)/gs;
    let m;
    while ((m = re.exec(src))) {
      const list = (m[1] ?? m[2] ?? m[3] ?? "")
        .replace(/\$\{[^}]*\}/g, " ").split(/\s+/).filter(Boolean);
      if (list.some((c) => PAINTED.has(c))) continue;
      for (const c of list) {
        if (SIZES.has(c)) continue;
        if (!worn.has(c)) worn.set(c, new Set());
        worn.get(c).add(rel);
      }
    }
  }

  const bad = [];
  for (const [cls, files] of [...worn].sort()) {
    const names = NAMES(cls);
    const resting = rules.filter(([sel]) =>
      sel.split(",").some((s) => names.test(s) && !MOMENT.test(s)));
    if (!resting.length) continue;                 // unstyled: the fill, on purpose
    if (resting.some(([, b]) => PAINTS.test(b))) continue;
    const inked = resting.find(([, b]) => INK.test(b));
    if (!inked) continue;                          // no ink restated: fill is fine
    bad.push(`.${cls} (${[...files].join(", ")}) sets its own ink and no `
      + `ground, so it is painting it onto the accent fill: `
      + `{ ${inked[1].trim().replace(/\s+/g, " ").slice(0, 70)} }`);
  }
  return { bad, counted: worn.size };
}

// ---------------------------------------------------------------------------
const css = readFileSync(SHEET, "utf8");
const planting = process.argv.includes("--plant");

if (!planting) {
  const { bad, counted } = check(css);
  console.log(`  ${bad.length ? "FAIL" : "ok  "} ${counted} classed button(s) read`);
  if (bad.length) {
    console.log(`\nFAIL  ${bad.length} button(s) painting ink onto the accent fill\n`);
    for (const line of bad) console.log("  " + line);
    console.log("\n  Add the class to the chrome-less reset in styles.css "
      + '("A BUTTON THAT IS NOT A BUTTON"), or drop the colour and let the '
      + "fill's own ink stand.");
    process.exit(1);
  }
  console.log("\nok    every chrome-less button declares its own ground");
}

// THE CHECK IS NOT VACUOUS. Take the reset's ground away and it must say so.
if (planting) {
  const planted = css.replace(
    /(\.df-day, \.df-step, \.df-clear, \.df-open, \.df-quick,[\s\S]{0,300}?\{\s*)background: none;/,
    "$1");
  if (planted === css) {
    console.log("FAIL  the plant did not apply: the chrome-less reset in "
      + "styles.css is not where this expects it");
    process.exit(1);
  }
  const { bad } = check(planted);
  if (!bad.length) {
    console.log("FAIL  the reset's ground was taken away and this reported "
      + "nothing, so it cannot see the fault it exists for");
    process.exit(1);
  }
  console.log(`  ok   planted fault caught: ${bad.length} button(s), `
    + `first is ${bad[0].slice(0, 48)}…`);
  // Nothing is written to disk: the planted sheet is a string in this
  // process, so there is no file to put back if this is interrupted.
}
