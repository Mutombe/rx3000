// A mark that must stay whole does not live inside a box whose job is to cut.
//
// REPORTED FROM THE COUNTER: "The currency chip in the medical aid field in
// the dispensary console is sunk/cut at the bottom."
//
// It was drawn inside `.cell-text`, the span that carries the scheme's name.
// That span has `overflow: hidden` with `text-overflow: ellipsis`, because a
// long scheme name has to truncate. A bordered chip is taller than the text
// line it sits on, so its own bottom border fell outside the clip and was
// shaved off.
//
// Nudging the chip - a negative margin, a smaller border - would have been
// fighting the clip, and the next change to the field's line-height would
// have brought it back. The name truncates and the chip does not, so they
// are two boxes, and the one that must stay whole is not inside the one that
// trims.
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const read = (p) => readFileSync(join(ROOT, p), "utf8");

const wrong = [];
const say = (ok, what) => {
  console.log((ok ? "  OK   " : "   X   ") + what);
  if (!ok) wrong.push(what);
};

const tsx = read("frontend/src/pages/Dispense.tsx");
const css = read("frontend/src/styles.css");

// THE CLIP IS REAL AND MUST STAY. If `cell-text` ever stops trimming, this
// guard is measuring nothing and should be re-read rather than trusted.
const cellText = css.match(/^\.cell-text \{[^}]*\}/m)?.[0] ?? "";
say(/overflow:\s*hidden/.test(cellText) && /text-overflow:\s*ellipsis/.test(cellText),
    "the scheme name's box still trims with an ellipsis, which is why a " +
    "chip cannot live in it");

// WHERE THE CHIP IS. Walk from the chip backwards and see whether the
// nearest unclosed `cell-text` span is still open - a substring test for
// "cell-text appears before aid-cur" would pass on the broken markup too,
// which is the kind of check that let this ship.
const at = tsx.indexOf('className="aid-cur');
say(at > 0, "the currency chip is still drawn");
if (at > 0) {
  // WALK BACKWARDS AND BALANCE, rather than looking for the nearest
  // `cell-text` above the chip. The first version of this check did the
  // latter and FAILED on correct markup: this file holds many fields, so
  // the nearest `cell-text` above the chip belonged to a different one
  // entirely. A check that is wrong about where it is looking is worse
  // than no check, because it sends the next person to fix the markup.
  const before = tsx.slice(0, at);
  // A SELF-CLOSING SPAN OPENS NOTHING. Counting `<span className="spacer" />`
  // as an opener made this report the right answer for the wrong reason -
  // it named the spacer as the chip's parent.
  const tags = [...before.matchAll(/<span\b[^>]*?\/>|<span\b[^>]*>|<\/span>/g)];
  let depth = 0;
  let enclosing = null;
  for (let i = tags.length - 1; i >= 0; i--) {
    const t = tags[i][0];
    if (t.endsWith("/>")) continue;
    if (t === "</span>") depth++;
    else if (depth === 0) { enclosing = t; break; }
    else depth--;
  }
  say(enclosing === null || !enclosing.includes("cell-text"),
      "the chip is OUTSIDE the box that trims " +
      `(enclosed by ${enclosing ? enclosing.slice(0, 34) + "..." : "no span"})`);
}

// AND ITS OWN BOX IS STATED, so it does not take its height from whatever
// line it lands on.
const chip = css.match(/^\.aid-cur \{[^}]*\}/m)?.[0] ?? "";
say(/display:\s*inline-flex/.test(chip),
    "the chip states its own box rather than inheriting a line's height");
say(/line-height:\s*[\d.]+/.test(chip),
    "with a line-height of its own");
say(/align-items:\s*center/.test(chip) && /vertical-align:\s*middle/.test(chip),
    "and sits on the text's row rather than hanging below it");

if (wrong.length) {
  console.log(`\nFAIL a chip is clipped by the box it stands in (${wrong.length} wrong)`);
  process.exit(1);
}
console.log("\nok   the currency chip is whole, and outside the box that trims");
