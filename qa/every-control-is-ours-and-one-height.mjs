/** No native dropdown, no native calendar, and one height for all of them.
 *
 *  WHAT WENT WRONG, TWICE
 *
 *  1. ELEVEN HEIGHTS. Things a person types into stood 23, 24, 26, 28, 30, 32,
 *     34, 38, 44, 48, 54 and 56 pixels tall, in different places. Each number
 *     was reasonable where it was written. The set of them is why the product
 *     did not feel like one product: a search box beside a form field beside a
 *     table cell, all slightly different, reads as three applications.
 *
 *  2. NATIVE WIDGETS. A `<select>` draws the operating system's own list, in
 *     the operating system's own colours, at the operating system's own size.
 *     `<input type="date">` is worse: three browsers draw three different
 *     controls and a Windows WebView draws a fourth. The product already had
 *     `Select` precisely so a dropdown would look the same everywhere, and
 *     fifteen native ones were still standing next to it.
 *
 *  SO THIS CHECKS THREE THINGS
 *
 *  - No `<select>` and no `<input type="date">` in any screen.
 *  - Every height on a control rule in the stylesheet is one of the three
 *    tokens, or carries a comment saying why it is not.
 *  - The tokens themselves are in order and `--control` is the base.
 *
 *  THE EXEMPTIONS ARE NAMED, not pattern-matched, so adding one is a decision
 *  somebody has to write down here rather than a selector that quietly widens.
 *
 *  Run:  node qa/every-control-is-ours-and-one-height.mjs [--plant]
 */
import { readFileSync, readdirSync, statSync } from "node:fs";
import path from "node:path";

const ROOT = path.join(import.meta.dirname, "..", "frontend", "src");
const CSS = path.join(ROOT, "styles.css");
const PLANT = process.argv.includes("--plant");

/* ------------------------------------------------------------------ files */

function screens(dir, out = []) {
  for (const name of readdirSync(dir)) {
    const p = path.join(dir, name);
    if (statSync(p).isDirectory()) screens(p, out);
    else if (name.endsWith(".tsx")) out.push(p);
  }
  return out;
}

/** Comments and template literals are not markup. A file that EXPLAINS why it
 *  no longer uses a `<select>` must not fail for saying the word - and three
 *  of them do explain it at length, which is how the rule survives.
 *
 *  Double-quoted strings are deliberately LEFT IN. Blanking them would blank
 *  `type="date"` down to `type=` and the calendar check would match nothing,
 *  which is exactly what --plant caught the first time this was run. */
function codeOnly(src) {
  return src
    .replace(/\/\*[\s\S]*?\*\//g, (b) => b.replace(/[^\n]/g, " "))
    .replace(/\/\/[^\n]*/g, (b) => " ".repeat(b.length))
    .replace(/`(?:[^`\\]|\\[\s\S])*`/g, (b) => b.replace(/[^\n]/g, " "));
}

/* --------------------------------------------------------------- the scale */

/** A rule whose height belongs to the scale even though it is not one of the
 *  three tokens. Each needs a reason, and the reason is the point. */
const ABOVE_THE_BASE = new Map([
  [".pin-setup .lock-field > input[type=\"password\"]",
   "four digits typed under pressure at a locked till, deliberately bigger "
   + "than anything else in the product"],
  [".adj-modal input.adj-count",
   "the counted figure in a stock adjustment: the one number on the screen "
   + "that must be read back before it is committed"],
]);

/** Selectors whose height is not a control's at all.
 *
 *  A checkbox and a radio are not things a person types into - they are 16px
 *  marks, and stretching one to 40 would draw a box the size of a button. The
 *  rule is about the height of a FIELD. The `.df-` parts are the calendar's
 *  own innards: a day cell, a weekday header, a month arrow.
 *
 *  `.df-span` is the panel those innards sit in, and its height is stated on
 *  purpose: six weeks of days is 214px and four rows of months is not, so the
 *  box jumped and the footer moved out from under the pointer between one tap
 *  and the next. A panel that holds still is not a control that is too tall. */
const NOT_A_CONTROL =
  /\.cell-text|\.df-day|\.df-dow|\.df-step|\.df-clear|\.df-open|\.df-span|type="checkbox"|type="radio"/;

/** Anything a person types into, or presses to choose with. */
const A_CONTROL =
  /(^|[\s,>+~])(input|select|textarea)\b|\.sel-trigger|\.df\b|\.field\s*>\s*(input|select)/;

/**
 * Wrappers that stand in for the control inside them, found rather than listed.
 *
 * WHY THIS HAD TO BE ADDED
 *
 * The dispensary worklist's search stood 28px — off the scale entirely, twelve
 * pixels shorter than the three fields across the gutter from it — and this
 * check passed it for the life of the feature. The pattern is a frame holding
 * a magnifier, a borderless input and a trailing button:
 *
 *     .wl-find-wrap { height: 28px; ... }     <- the number lives here
 *     .wl-find      { height: 100%; ... }     <- the input says "whatever"
 *
 * `A_CONTROL` never matched `.wl-find-wrap`, because the selector has no
 * `input` in it; and the rule that DOES have the input in it carries no
 * pixels. So the height of a control was written in a place this check did not
 * look, which is not an oversight in one stylesheet — it is the normal way to
 * build a field with something on each end, and there are several.
 *
 * So the wrappers are derived: any selector that has a descendant rule setting
 * an input to the full height is itself the control, and its own height is
 * held to the scale.
 */
function wrappersOwningAControl(css) {
  const owners = new Set();
  const blocks = css.matchAll(/([^{}@]+)\{([^{}]*)\}/g);
  for (const b of blocks) {
    const sel = (b[1].split("\n").pop().trim() || b[1].trim());
    const body = b[2];
    if (!/\bheight:\s*100%/.test(body)) continue;
    for (const one of sel.split(",")) {
      // ".wl-find-wrap > input", ".x .y input", ".foo-input" — take whatever
      // stands before the last element or class, which is the frame.
      const m = one.trim().match(
        /^(.*?[\w\])])\s*[>\s]\s*(?:input|select|textarea)\b/);
      if (m) { owners.add(m[1].trim()); continue; }
      // The product's commoner shape: the input has its OWN class, and the
      // frame is that class with `-wrap` on the end.
      const own = one.trim().match(/^(\.[\w-]+)$/);
      if (own && /(find|input|field|box|search)/.test(own[1])) {
        owners.add(`${own[1]}-wrap`);
      }
    }
  }
  return owners;
}

function theScale(css) {
  const bad = [];
  const want = {};
  for (const m of css.matchAll(/--control(-sm|-lg)?:\s*(\d+)px/g)) {
    want[m[1] ?? ""] = Number(m[2]);
  }
  if (!(want[""] > 0)) bad.push("no --control token in the stylesheet");
  else if (!(want["-sm"] < want[""] && want[""] < want["-lg"])) {
    bad.push(`the scale is out of order: sm ${want["-sm"]}, base ${want[""]}, `
           + `lg ${want["-lg"]}`);
  }

  /* The frames that hold a full-height input, which are controls whatever
     their selector says. Worked out first, because the sweep below needs it. */
  const frames = wrappersOwningAControl(css);

  /* Walk declaration blocks, so a height is judged against the selector that
     owns it rather than against whatever line happens to be above it. */
  const blocks = css.matchAll(/([^{}@]+)\{([^{}]*)\}/g);
  for (const b of blocks) {
    const sel = b[1].split("\n").pop().trim() || b[1].trim();
    const body = b[2];
    const framed = [...frames].some(
      (f) => sel === f || sel.split(",").some((one) => one.trim() === f));
    if ((!A_CONTROL.test(sel) && !framed) || NOT_A_CONTROL.test(sel)) continue;
    for (const h of body.matchAll(/\b(?:min-)?height:\s*(\d+)px/g)) {
      const named = [...ABOVE_THE_BASE.keys()].some((k) => sel.includes(k));
      if (named) continue;
      bad.push(`${sel} stands ${h[1]}px. Every control is `
             + `var(--control), var(--control-sm) or var(--control-lg).`);
    }
  }
  return bad;
}

/* --------------------------------------------------------------- the sweep */

let css = readFileSync(CSS, "utf8");
const files = screens(ROOT);

const found = [];
for (const file of files) {
  let src = readFileSync(file, "utf8").replace(/\r\n/g, "\n");
  const rel = path.relative(ROOT, file).replace(/\\/g, "/");
  if (PLANT && rel === "components/Filters.tsx") {
    src = src.replace(
      /<DateField value=\{value\.from\}/,
      '<input type="date" value={value.from}');
  }
  const code = codeOnly(src);
  for (const m of code.matchAll(/<select\b/g)) {
    found.push([rel, lineOf(src, m.index), "a native <select>. Use Select."]);
  }
  for (const m of code.matchAll(/<input[^<>]*\btype="date(time-local)?"/g)) {
    found.push([rel, lineOf(src, m.index),
                "a native calendar. Use DateField."]);
  }
}

if (PLANT) {
  // The dropdown trigger goes back to a raw pixel height, which is the exact
  // fault this guard exists for: one control drifting off the scale.
  css = css.replace("width: 100%; height: var(--control); padding: 0 var(--s3);",
                    "width: 100%; height: 44px; padding: 0 var(--s3);");
}

const scale = theScale(css);

function lineOf(src, at) { return src.slice(0, at).split("\n").length; }

/* --------------------------------------------------------------- the verdict */

const problems = [
  ...found.map(([f, l, why]) => `${f}:${l} - ${why}`),
  ...scale,
];

if (PLANT) {
  if (problems.length >= 2
      && problems.some((p) => p.includes("native calendar"))
      && problems.some((p) => p.includes("44px"))) {
    console.log("ok --plant  both faults caught");
    console.log(problems.map((p) => "     " + p).join("\n"));
    process.exit(0);
  }
  console.log("FAIL --plant  the check did not catch what was planted");
  console.log(problems.map((p) => "     " + p).join("\n"));
  process.exit(1);
}

if (problems.length) {
  console.log(`FAIL  ${problems.length} control${problems.length === 1 ? "" : "s"} `
            + "off the scale or not ours\n");
  for (const p of problems) console.log("  " + p);
  console.log("\nThe three heights are var(--control-sm), var(--control) and\n"
            + "var(--control-lg). A control that must stand taller is named in\n"
            + "ABOVE_THE_BASE in this file, with the reason.");
  process.exit(1);
}

console.log(`ok  ${files.length} screens, no native dropdown or calendar`);
console.log(`ok  every control height on the scale`
          + ` (${ABOVE_THE_BASE.size} named exceptions)`);
