/**
 * A box that scrolls sideways does it because somebody decided it should.
 *
 * THE RULE CSS HAS, THAT NOBODY MEANS
 *
 * `overflow` promotes `visible` to `auto` on one axis the moment the other
 * axis is not visible. So this:
 *
 *     .panel { overflow-y: auto; }
 *
 * does not mean "scrolls vertically". It means "scrolls vertically, AND
 * horizontally the instant anything inside is one pixel too wide". Fifty-two
 * rules in this stylesheet said that, and not one of them meant it.
 *
 * It surfaced in the patient card in the dispensary: the grid was three pixels
 * over its box and the dialog grew a horizontal scrollbar along the bottom —
 * for three pixels of nothing, under a patient's allergies, on the screen a
 * pharmacist uses most.
 *
 * WHAT THIS CHECKS
 *
 *   Every rule that sets `overflow-y` says something about `overflow-x` too.
 *   Writing `overflow-x: auto` is a perfectly good answer — a wide table in a
 *   fixed box has to scroll. The point is that it is then a decision in the
 *   file rather than one CSS made on everybody's behalf.
 *
 *   And the same for the other direction, which has the identical trap.
 *
 * `clip` is the usual answer rather than `hidden`: `hidden` still makes a
 * scroll container, so content can still be scrolled by script or by a focus
 * ring moving into it. It hides the bar and keeps the drift.
 *
 * Run: node qa/nothing-scrolls-sideways-by-accident.mjs [--plant]
 */
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));
const SHEETS = [
  join(HERE, "..", "frontend", "src", "styles.css"),
  join(HERE, "..", "frontend", "src", "portal.css"),
];

/** Every `selector { body }` pair, with the line it starts on. */
function* rules(css) {
  const re = /([^{}]+)\{([^{}]*)\}/g;
  let m;
  while ((m = re.exec(css))) {
    yield {
      raw: m[1].trim(),
      body: m[2],
      line: css.slice(0, m.index).split("\n").length,
    };
  }
}

function faults(extra = "") {
  const bad = [];
  for (const sheet of SHEETS) {
    let css;
    try {
      css = readFileSync(sheet, "utf8");
    } catch {
      continue;      // portal.css is optional in some checkouts
    }
    if (extra) css += extra;
    for (const r of rules(css)) {
      // A shorthand `overflow:` sets both axes, so it is already a decision.
      if (/overflow:\s/.test(r.body)) continue;
      const y = /overflow-y:\s*(auto|scroll)/.test(r.body);
      const x = /overflow-x:\s*(auto|scroll)/.test(r.body);
      const saysX = /overflow-x:/.test(r.body);
      const saysY = /overflow-y:/.test(r.body);
      const where = `${sheet.split(/[\\/]/).pop()}:${r.line}`;
      const name = r.raw.split("\n").pop().trim().slice(0, 60);
      if (y && !saysX) {
        bad.push(`${where}  ${name}\n      sets overflow-y and says nothing `
          + `about overflow-x, so CSS makes it auto: this box scrolls sideways `
          + `the moment anything inside is a pixel too wide. Say `
          + `"overflow-x: clip" if it should not, or "overflow-x: auto" if it `
          + `should`);
      }
      if (x && !saysY) {
        bad.push(`${where}  ${name}\n      sets overflow-x and says nothing `
          + `about overflow-y, which has the same trap in the other direction`);
      }
    }
  }
  return bad;
}

if (process.argv.includes("--plant")) {
  // The shape that put a scrollbar under a patient's allergies.
  const bad = faults("\n.a-planted-panel { max-height: 10rem; overflow-y: auto; }\n");
  const caught = bad.some((b) => b.includes("a-planted-panel"));
  console.log(caught
    ? "ok  planted fault caught: a panel that sets only overflow-y, which is "
      + "the exact rule that grew a horizontal scrollbar in the patient card"
    : "FAIL  a one-axis overflow rule went unreported");
  process.exit(caught ? 0 : 1);
}

const bad = faults();
if (!bad.length) {
  console.log("ok  every scrolling box in the stylesheets says what it does on "
    + "both axes, so nothing scrolls sideways because CSS decided it should");
  process.exit(0);
}
console.log(`\nFAIL  ${bad.length} box(es) that scroll sideways by accident\n`);
for (const line of bad) console.log("  " + line);
process.exit(1);
