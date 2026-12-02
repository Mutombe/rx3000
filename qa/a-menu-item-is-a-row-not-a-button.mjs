/**
 * EVERY ITEM IN A ROW MENU STARTS AT THE SAME LEFT EDGE.
 *
 * WHY THIS GUARD EXISTS
 *
 * Reported with a screenshot of the dispensing history's dots menu: "we need
 * to fix these options". Measured, the five items' icons sat 95, 15, 94, 50
 * and 18 pixels in from the menu's own edge - each item centred in the menu,
 * so the column of icons zigzagged and the eye had no line to run down. The
 * longest label was the most central and the shortest the most adrift, which
 * is why it reads as damage rather than as a layout choice.
 *
 * NOTHING IN `.rowmenu-list` CAUSED IT. The menu declares `display: flex`,
 * `align-items: flex-start` and `text-align: left`, and all three are
 * correct. The centring came from the base rule every button in the product
 * shares:
 *
 *     button, .btn { ... justify-content: center; height: var(--control); }
 *
 * which is right for a button - whose contents are a centred face - and
 * wrong for a menu item, whose contents are a row. `text-align: left` does
 * nothing against it, because the icon and the words are flex children and
 * text-align does not place them. The second half of the same leak pinned
 * every item to 40px, so an item carrying a greyed reason underneath had
 * 36px of words and 16px of padding to fit into 40.
 *
 * THAT IS WHAT THIS GUARD IS FOR. A fault with no local cause cannot be
 * found by reading the rule that looks wrong, because the rule that looks
 * wrong is correct. Only the computed style says where an item actually
 * starts - so this renders a menu and reads the boxes back.
 *
 *     node qa/a-menu-item-is-a-row-not-a-button.mjs [--plant]
 */
import { readdirSync, writeFileSync, readFileSync, unlinkSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { execFileSync } from "node:child_process";

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = join(HERE, "..");
const PLANT = process.argv.includes("--plant");

const assets = join(ROOT, "frontend", "dist", "assets");
let css;
try {
  const name = readdirSync(assets).find((f) => /^Staff-.*\.css$/.test(f));
  if (!name) throw new Error("no Staff-*.css");
  css = readFileSync(join(assets, name), "utf8");
} catch (e) {
  console.log("  X    the built stylesheet is there to read");
  console.log(`       ${e.message} - run \`npm run build\` in frontend/ first`);
  process.exit(1);
}

if (PLANT) {
  // THE PLANT IS THE ABSENCE, which is how the fault arrived: not a wrong
  // rule added, but a right one never written. Taking the two declarations
  // back off hands the item straight back to `button, .btn`.
  css += "\n.rowmenu-list > button { justify-content: center;"
       + " height: var(--control); min-height: 0; }\n";
}

const item = (label, hint, icon = true) =>
  `<button role="menuitem"${hint ? " disabled" : ""}>`
  + (icon ? '<span class="rowmenu-icon"><svg width="14" height="14"></svg></span>' : "")
  + '<span class="rowmenu-words"><span class="rowmenu-label">' + label + "</span>"
  + (hint ? `<span class="rowmenu-hint">${hint}</span>` : "")
  + "</span></button>";

const page = join(ROOT, "qa", ".tmp-menu-row.html");
writeFileSync(page, `<!doctype html><meta charset="utf-8"><style>${css}</style>
<body style="margin:0;background:#fff">
<div class="rowmenu-list" role="menu" style="top:20px;left:20px;right:auto">
${item("Alter script", "")}
${item("Add to bill", "This bill is settled, so nothing can be added")}
${item("Print the claim form", "")}
${item("Download the claim form", "")}
${item("Not taken", "Something has been paid, so it is a refund")}
</div></body>`);

const script = join(ROOT, "qa", ".tmp-menu-row.mjs");
writeFileSync(script, `export default async function run(page) {
  return await page.evaluate(() => {
    const list = document.querySelector(".rowmenu-list").getBoundingClientRect();
    return [...document.querySelectorAll(".rowmenu-list > button")].map((b) => {
      const box = b.getBoundingClientRect();
      const icon = b.querySelector(".rowmenu-icon").getBoundingClientRect();
      const words = b.querySelector(".rowmenu-words").getBoundingClientRect();
      const cs = getComputedStyle(b);
      return {
        label: b.querySelector(".rowmenu-label").textContent,
        iconLeft: Math.round(icon.left - list.left),
        height: Math.round(box.height),
        // The words have to FIT, padding and all, not merely not overlap.
        room: Math.round(box.height - words.height),
        padding: Math.round(parseFloat(cs.paddingTop) + parseFloat(cs.paddingBottom)),
      };
    });
  });
}`);

const out = execFileSync("node", [
  join(process.env.USERPROFILE || process.env.HOME, ".claude", "skills",
       "browser-automation", "browser.mjs"),
  "file:///" + page.replace(/\\/g, "/"), "--script", script,
], { encoding: "utf8", maxBuffer: 1 << 24 });

// Cut at the BLANK LINE that ends the script section, not at the last `]`
// in the whole report: the runner prints a console/network section after it
// and a bracket in there swallowed the parse.
const cut = out.slice(out.indexOf("script     ") + 11);
const got = JSON.parse(cut.slice(0, cut.indexOf("\n\n")));

try { unlinkSync(page); unlinkSync(script); } catch { /* best effort */ }

let passed = 0, failed = 0;
const check = (said, ok, detail) => {
  if (ok) { passed++; console.log(`  ok   ${said}`); }
  else { failed++; console.log(`  X    ${said}`); if (detail) console.log(`       ${detail}`); }
};

check("there are items to measure", got.length === 5, JSON.stringify(got));

const edges = [...new Set(got.map((i) => i.iconLeft))];
check("every item starts at the same left edge", edges.length === 1,
      got.map((i) => `${i.label}@${i.iconLeft}`).join("  "));

for (const i of got) {
  check(`"${i.label}" is as tall as what is in it`, i.room >= i.padding - 1,
        `${i.height}px box, ${i.height - i.room}px of words, `
        + `${i.padding}px of padding - short by ${i.padding - i.room}px`);
}

console.log(`\n  ${passed} passed, ${failed} failed\n`);
if (PLANT) console.log("  (--plant: the two declarations that undo `button, .btn` taken back off)");
process.exit(failed ? 1 : 0);
