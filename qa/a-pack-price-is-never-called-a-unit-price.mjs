/** Every form that sets a price says which price it is setting.
 *
 *  THE NAMING TRAP THIS GUARDS
 *
 *  `Product.unit_price` holds what ONE PACK sells for, and `cost_price` what
 *  one pack cost. The model says so and calls the names "a lie of long
 *  standing", kept because they are on every importer, every price list and
 *  half the reports. `per_unit()` is the accessor that means what the
 *  column's name says.
 *
 *  A form is where that lie becomes somebody else's problem. Two were found
 *  the day this was written, failing in OPPOSITE directions:
 *
 *    Stock.tsx         "Selling price (incl. VAT)" - ambiguous, and beside
 *                      no pack size at all, because the form never collected
 *                      `units_per_pack`. So every product it made had a pack
 *                      of 1 and `per_unit()` returned the whole pack price
 *                      for one tablet. That is the reported fault:
 *                      "[Fexofenadine 180mg, Pack size 30, Retail $14 per
 *                      pack] ... it was dispensing packs instead of units,
 *                      and was using the price of packs on units"
 *
 *    NewMedicine.tsx   "Selling price, each" and "Cost, each" - which is
 *                      plainly wrong rather than ambiguous. A dispenser with
 *                      30 to a pack typing 0.47 for a tablet set the price of
 *                      the whole box to 47 cents.
 *
 *  So this checks three things of every form that writes those columns: it
 *  does not call them "each", it collects the pack size, and it shows what
 *  one unit works out at. The third is what the pharmacist actually asked
 *  for - "if she prices the pack the units should automatically price
 *  themselves" - and it is also the cheapest possible check on the other
 *  two, because a wrong label is obvious the moment the arithmetic is
 *  printed beside it.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";

const ROOT = new URL("..", import.meta.url).pathname.replace(/^\//, "");

/** Every form that writes the pack price columns. A new one belongs here. */
const FORMS = [
  ["the stock screen's product form",
   join(ROOT, "frontend", "src", "pages", "Stock.tsx")],
  ["the counter's new-medicine modal",
   join(ROOT, "frontend", "src", "components", "NewMedicine.tsx")],
];

const SWAPPED = new Map();
const source = (p) => SWAPPED.get(p) ?? readFileSync(p, "utf8");

/** Source with comments gone: each of these files explains this fault at
 *  length, quoting the very words being checked for. */
function bare(src) {
  return src.replace(/\/\*[\s\S]*?\*\//g, "")
    .split("\n").filter((l) => !l.trim().startsWith("//"))
    .map((l) => l.replace(/\s+\/\/.*$/, "")).join("\n");
}

function faults() {
  const bad = [];
  for (const [what, path] of FORMS) {
    const src = bare(source(path));
    if (!/unit_price/.test(src)) continue;   // not a pricing form

    // 1. IT MUST NOT CALL A PACK PRICE "EACH".
    for (const m of src.matchAll(/<label[^>]*>([^<]{0,60}?(?:price|cost)[^<]{0,40}?)<\/label>/gi)) {
      const label = m[1].replace(/\s+/g, " ").trim();
      if (/\beach\b|\bper unit\b|\bunit price\b/i.test(label)) {
        bad.push(`${what}: a field labelled "${label}" writes a PACK price. `
          + `Somebody with 30 to a pack types the price of a tablet and sets `
          + `the price of the box.`);
      }
      if (!/pack/i.test(label)) {
        bad.push(`${what}: "${label}" does not say whether it is the pack or `
          + `the unit. It is the pack.`);
      }
    }

    // 2. IT MUST COLLECT THE PACK SIZE AS A NUMBER.
    //
    // MEASURED AS A CONTROL THE FORM RENDERS, not as the string appearing
    // somewhere in the file. A first version tested `/units_per_pack/` over
    // the whole source and passed on a form with no such field at all,
    // because the helper component's own definition is in the same file and
    // mentions it four times. The question is whether a person can type it.
    // AND A FILE THAT DEFINES THE HELPER MUST RENDER IT. Checking for the
    // input binding alone fell into the same hole a second time: the helper
    // is declared in the same file and its own body contains exactly that
    // binding, so deleting every `<PerPackField />` from the form left the
    // check green over a form with no pack-size field on it.
    const collects = /function PerPackField/.test(src)
      ? /<PerPackField[\s/>]/.test(src)
      : /value=\{\s*form\.units_per_pack\s*\}/.test(src);
    if (!collects) {
      bad.push(`${what}: renders no field bound to \`units_per_pack\`, so `
        + `every product it makes has a pack of 1 whatever is typed in the `
        + `free-text pack size - and one tablet is then priced and counted `
        + `as a whole pack.`);
    }

    // 3. AND IT MUST SHOW WHAT ONE UNIT COMES TO.
    //
    // Same correction: `<EachLine` USED, or the division written inline in
    // the markup. The component's declaration proves nothing about whether
    // the form draws it.
    const shows = /<EachLine[\s/>]/.test(src)
      || /\bmoney\(\s*form\.unit_price\s*\/\s*Number\(\s*form\.units_per_pack/.test(src);
    if (!shows) {
      bad.push(`${what}: never shows what one unit works out at, so nothing `
        + `on screen contradicts a pack price typed as a unit price.`);
    }
  }
  return bad;
}

const PLANTS = {
  // The exact wording that was live in NewMedicine.tsx.
  each: [FORMS[1][1], "<label>Selling price, per pack</label>",
         "<label>Selling price, each</label>"],
  // The Stock form back to collecting no pack size at all, which is the
  // state it was in when the fault was reported. Both places it is offered,
  // so the clinical and front-shop branches go together.
  nopack: [FORMS[0][1], "<PerPackField form={form} set={set} />", ""],
  // And the arithmetic taken off the screen, leaving the field but removing
  // the one line that would contradict a pack price typed as a unit price.
  silent: [FORMS[0][1],
           "              <EachLine perPack={Number(form.units_per_pack) || 1}\n"
           + "                        price={Number(form.unit_price) || 0}\n"
           + "                        cost={Number(form.cost_price) || 0}\n"
           + "                        money={money} />", ""],
};

if (process.argv.includes("--plant")) {
  const which = process.argv[process.argv.indexOf("--plant") + 1] || "";
  const [file, from, to] = PLANTS[which] || [];
  if (!file) {
    console.log(`PLANT NOT KNOWN: ${which}. One of ${Object.keys(PLANTS)}`);
    process.exit(1);
  }
  const flat = readFileSync(file, "utf8").replace(/\r\n/g, "\n");
  if (!flat.includes(from)) {
    console.log(`PLANT NOT APPLIED - what "${which}" plants against has moved`);
    process.exit(1);
  }
  SWAPPED.set(file, flat.replaceAll ? flat.split(from).join(to) : flat.replace(from, to));
  const bad = faults();
  if (!bad.length) {
    console.log(`PLANT NOT CAUGHT - "${which}" changed nothing this measures`);
    process.exit(1);
  }
  console.log(`plant "${which}" caught:`);
  console.log("   " + bad[0]);
  process.exit(0);
}

const bad = faults();
if (!bad.length) {
  console.log(`ok   ${FORMS.length} pricing form(s) name the pack, collect `
            + `the pack size, and show what a unit comes to`);
  process.exit(0);
}
for (const line of bad) console.log(`FAIL ${line}`);
process.exit(1);
