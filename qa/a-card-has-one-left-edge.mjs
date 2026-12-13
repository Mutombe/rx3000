/** Everything readable in a register card starts at the same place, and a
 *  strip dropped into a rail does not bring its own margin with it.
 *
 *  Both reported from the screen:
 *
 *  "aligned in the left and haveing a standard consitency in the
 *  arrangements of items in the card" - the tick had a grid column of its
 *  own, so the name and both figure labels began one tick-width in, at a
 *  place the card's padding did not explain, and nothing lined up down a
 *  column of cards.
 *
 *  "in the top filter you have put an overall border, it should match its
 *  inner padding at the bottom with the inner padding at the top" -
 *  `.view-strip` carries `margin-bottom` because it normally stands above
 *  a table. Put inside the filter rail it became the rail's bottom
 *  padding, so a rail with 2px of space at the top had 14 at the bottom.
 */
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const CSS = readFileSync(join(ROOT, "frontend/src/styles.css"), "utf8");
let wrong = 0;
const ok = (s) => console.log(`  OK   ${s}`);
const no = (s) => { console.log(`   X   ${s}`); wrong++; };

const rule = (sel) => {
  const at = CSS.indexOf(`\n${sel} {`);
  if (at < 0) return null;
  return CSS.slice(at, CSS.indexOf("}", at));
};

// 1. The readable things all start in column one.
for (const sel of [".reg-drug-open", ".reg-drug-meta"]) {
  const body = rule(sel);
  if (!body) { no(`${sel} is gone`); continue; }
  if (/grid-column:\s*1(\s*\/|;|\s)/.test(body)) ok(`${sel} starts at the card's left edge`);
  else no(`${sel} no longer starts in the first column`);
}
// 2. And the controls are grouped away from them, not interleaved.
const controls = rule(".reg-drug-controls");
if (controls && /grid-column:\s*2/.test(controls)) {
  ok(".reg-drug-controls holds the tick and the download together on the right");
} else {
  no(".reg-drug-controls does not sit in its own column");
}
// 3. The tick must NOT have a column of its own again.
const tick = rule(".reg-drug-tick");
if (tick && /grid-column/.test(tick)) {
  no(".reg-drug-tick has taken a grid column again, which indents the text");
} else {
  ok(".reg-drug-tick takes no column of its own");
}
// 4. A strip inside the rail carries no standalone margin.
const forms = rule(".reg-forms");
if (forms && /margin-bottom:\s*0/.test(forms)) {
  ok(".reg-forms drops the strip's own margin inside the rail");
} else {
  no(".reg-forms keeps a bottom margin, so the rail's padding is lopsided");
}
// 5. And the rail's own padding is still equal on all sides.
const rail = CSS.slice(CSS.indexOf(".filter-bar, .dt-filters, .toolbar {"));
const pad = rail.slice(0, 2600).match(/\n\s*padding:\s*([^;]+);/);
if (pad && !/\s/.test(pad[1].trim())) {
  ok(`the rail's padding is one value on all four sides (${pad[1].trim()})`);
} else {
  no(`the rail's padding is not symmetric: ${pad ? pad[1].trim() : "not found"}`);
}

// The facts are one line, not a stack. A card whose metadata wraps makes
// its row taller than its neighbours, and a grid of cards at two heights
// is the thing this was reported for.
const meta = rule(".reg-drug-meta");
if (meta && /white-space:\s*nowrap/.test(meta) && /overflow:\s*hidden/.test(meta)) {
  ok(".reg-drug-meta is held to a single line");
} else {
  no(".reg-drug-meta can wrap, so cards will stand at different heights");
}

// AND THE NAME IS NOT CENTRED BY THE BUTTON IT SITS IN. The base rule is
// `button, .btn { display: inline-flex; justify-content: center }`, which
// centres a button's only child no matter what text-align says - so the
// card read as left-aligned in the stylesheet and was centred on screen.
// Checked as the two things that actually decide it.
const open = rule(".reg-drug-open");
if (open && /display:\s*block/.test(open)) {
  ok(".reg-drug-open is a block, so the base button's centring cannot apply");
} else if (open && /justify-content:\s*(flex-)?start/.test(open)) {
  ok(".reg-drug-open overrides the base button's centring");
} else {
  no(".reg-drug-open inherits `justify-content: center` and will centre the name");
}

if (wrong) {
  console.log(`\nFAIL a card does not read down one edge (${wrong} wrong)`);
  process.exit(1);
}
console.log("\nok   one left edge in the card, and an even rail");
