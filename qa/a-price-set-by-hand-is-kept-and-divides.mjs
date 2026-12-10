/** A price set by hand sticks, and the whole line divides by the quantity.
 *
 *  TWO THINGS WERE ASKED FOR AND THEY PULL ON THE SAME DIALOG
 *
 *    "once the pharmacist overrides the price of an item in the dispensary,
 *     we save it in the database and the next time someone has to dispense
 *     the prices are there ... THIS WILL HELP SO THAT PEOPLE DONT HAVE TO
 *     KEEP OVERIDING THE PRICES ALL THE TIME"
 *
 *    "if the quantity is 2 and the price overidden as $12, it means each
 *     is $6"
 *
 *  The first already existed and was OFF: `SetThePrice` has always carried a
 *  "Keep this price for good" tick, and the server has always honoured it -
 *  it writes price history, stamps a `reprice` movement and sets
 *  `product.unit_price = price * units_per_pack`. It defaulted to false, so
 *  the common case was a price fixed for one patient and wrong again for the
 *  next dispenser. The default is now true; the tick is still there for a
 *  genuine one-off.
 *
 *  The second did not exist. The dialog took a per-unit price and showed the
 *  line total as a read-only sum, and the figure a counter agrees with the
 *  person in front of them is the total.
 *
 *  WHY THE DIVISION IS CHECKED RATHER THAN READ
 *
 *  Because the arithmetic is the whole feature and it has a trap in it: 10.00
 *  over 3 is 3.3333, and rounding that to the cent on the way in bills 9.99
 *  for a line somebody agreed at ten. So `typeWhole` is run, on the real
 *  source, against quantities that do not divide cleanly.
 *
 *  AND THE ALTER MODAL MUST NOT GROW A PRICE FIELD OF ITS OWN
 *
 *  "Can i also change the price" - of the Alter a script dialog, which could
 *  correct the medicine, the quantity, the directions and the days and not
 *  the price. It now can, THROUGH `SetThePrice` and `/api/price-override`.
 *  A `price` parameter on the alter request would have been a second way to
 *  move money, behind `script.alter` instead of `script.price_set`, writing
 *  no `PriceOverride` row. Check 3 is that it never grows one.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";

const ROOT = new URL("..", import.meta.url).pathname.replace(/^\//, "");
const DIALOG = join(ROOT, "frontend", "src", "components", "SetThePrice.tsx");
const ALTER = join(ROOT, "frontend", "src", "components", "AlterScript.tsx");
const ROUTER = join(ROOT, "backend", "app", "routers",
                    "dispensing_extras_router.py");

const SWAPPED = new Map();
const source = (p) => SWAPPED.get(p) ?? readFileSync(p, "utf8");

function bare(src) {
  return src.replace(/\/\*[\s\S]*?\*\//g, "")
    .split("\n").filter((l) => !l.trim().startsWith("//"))
    .map((l) => l.replace(/\s+\/\/.*$/, "")).join("\n");
}

function pyBare(src) {
  return src.replace(/"""[\s\S]*?"""/g, "")
    .split("\n").filter((l) => !l.trim().startsWith("#"))
    .map((l) => l.replace(/\s+#.*$/, "")).join("\n");
}

/** `typeWhole` lifted out and made callable.
 *
 *  It is pure arithmetic over three setters, so the setters are captured and
 *  the number it computes is read back. Running it is the only way to tell a
 *  correct division from one that rounds on the way in - both look identical
 *  in a diff.
 */
function divider(src) {
  const from = src.indexOf("function typeWhole(");
  if (from < 0) return "there is no `typeWhole` in SetThePrice.tsx";
  const end = src.indexOf("\n  }", from);
  if (end < 0) return "`typeWhole` has no closing brace";
  const body = src.slice(from, end + 4).replace(
    "function typeWhole(value: string)", "function typeWhole(value)");
  if (/:\s*(string|number|boolean)\b/.test(body)) {
    return "`typeWhole` has grown annotations this cannot strip";
  }
  try {
    // eslint-disable-next-line no-new-func
    return new Function("quantity", "cost", `
      let each = null, margin = null, whole = null, typing = null;
      const setEach = (v) => { each = v; };
      const setMargin = (v) => { margin = v; };
      const setWhole = (v) => { whole = v; };
      const setTyping = (v) => { typing = v; };
      const marginOf = (e, c) => (!e ? null : Math.round(((e - c) / e) * 1000) / 10);
      ${body}
      return (value) => { typeWhole(value); return { each: Number(each), whole, margin }; };
    `);
  } catch (err) {
    return `\`typeWhole\` could not be evaluated: ${err.message}`;
  }
}

function faults() {
  const bad = [];
  const dialog = source(DIALOG);
  const code = bare(dialog);

  // ---- 1. THE WHOLE LINE DIVIDES, AND DOES NOT ROUND ON THE WAY IN ----
  const make = divider(dialog);
  if (typeof make !== "function") {
    bad.push(`the line-total field could not be read, so its arithmetic is `
      + `unchecked: ${make}`);
  } else {
    for (const [total, quantity, want] of [
      [12, 2, 6],          // the reported case, exactly
      [24, 3, 8],
      [10, 3, 10 / 3],     // does not divide cleanly - the trap
      [7.5, 4, 1.875],
      [5, 1, 5],
    ]) {
      const got = make(quantity, 0)(String(total));
      if (Math.abs(got.each - want) > 0.00005) {
        bad.push(`typing ${total} for a quantity of ${quantity} gives `
          + `${got.each} each, not ${want}. ${total} over ${quantity} is the `
          + `only price at which the line comes to what was agreed.`);
      }
    }
    // AND THE CENT TRAP SAID OUT LOUD: 10/3 must not come back 3.33.
    const third = make(3, 0)("10");
    if (Math.abs(third.each - 3.33) < 0.0001) {
      bad.push("10.00 over 3 is being rounded to 3.33 on the way in, so the "
        + "line bills 9.99 for something agreed at ten.");
    }
  }

  // ---- 2. AND IT IS KEPT BY DEFAULT ----------------------------------
  if (!/useState\(true\)/.test(code.slice(code.indexOf("const [keep,")) .slice(0, 60))) {
    bad.push("the price dialog no longer keeps a price by default, so a "
      + "pharmacist fixing a wrong shelf price fixes it for one patient and "
      + "the next dispenser does it again.");
  }
  if (!/keep,?\s*$|keep,/m.test(code) || !/onSet\(\{\s*each:\s*asked,\s*keep/.test(code)) {
    bad.push("the dialog does not send `keep`, so the catalogue is never "
      + "updated whatever the tick says.");
  }
  // The server half, which is what actually writes it.
  const router = pyBare(source(ROUTER));
  if (!/product\.unit_price\s*=\s*round\(price\s*\*\s*pack/.test(router)) {
    bad.push("the server no longer writes the kept price back to the "
      + "catalogue as a PACK price, so `per_unit` would divide it a second "
      + "time.");
  }

  // ---- 3. THE ALTER MODAL GOES THROUGH THE AUTHORISATION -------------
  const alter = bare(source(ALTER));
  if (!/SetThePrice/.test(alter)) {
    bad.push("the alter modal cannot change a price at all.");
  }
  if (!/api\.post\("\/api\/price-override"/.test(alter)) {
    bad.push("the alter modal does not go through /api/price-override, so a "
      + "price it sets leaves no record of who authorised it.");
  }
  if (!/script\.price_set/.test(alter)) {
    bad.push("the alter modal sets a price without asking for "
      + "`script.price_set`, so `script.alter` has quietly become permission "
      + "to move money.");
  }
  // AND THE REQUEST ITSELF MUST STAY FREE OF A PRICE.
  // EVERY alter call, not the first one. There are two - the removal and the
  // correction - and checking only `indexOf` read the removal's 600
  // characters while a price smuggled into the correction went unseen.
  for (let at = alter.indexOf("/alter`"); at >= 0;
       at = alter.indexOf("/alter`", at + 1)) {
    const request = alter.slice(at, at + 600);
    if (/\bprice\b\s*:/.test(request)) {
      bad.push("an alter request carries a price field. That is a second way "
        + "to move money, behind the wrong code and writing no PriceOverride "
        + "row.");
      break;
    }
  }
  const alterEndpoint = router.slice(router.indexOf("def alter_script"));
  if (/price.*Body\(/.test(alterEndpoint.slice(0, 700))) {
    bad.push("the alter endpoint accepts a price. Prices belong to "
      + "`script.price_set` and to the PriceOverride row it writes.");
  }
  return bad;
}

const PLANTS = {
  round: [DIALOG, "setEach(String(Math.round(per * 10000) / 10000));",
          "setEach(per.toFixed(2));"],
  multiply: [DIALOG, "const per = n / (quantity || 1);",
             "const per = n * (quantity || 1);"],
  notkept: [DIALOG, "const [keep, setKeep] = useState(true);",
            "const [keep, setKeep] = useState(false);"],
  // THE AUTHORISATION SWAPPED FOR THE CHEAPER ONE. `script.alter` is the
  // code this modal already holds, so reusing it for the price is the
  // tempting shortcut and is exactly the thing that must not happen.
  wrongcode: [ALTER, '        "script.price_set",', '        "script.alter",'],
  // And a price smuggled onto the alter request itself, which moves money
  // behind `script.alter` and writes no PriceOverride row.
  sideways: [ALTER,
             "            item_id: itemId,\n"
             + "            quantity: quantity === \"\" ? null : Number(quantity),",
             "            item_id: itemId,\n            price: 1.0,\n"
             + "            quantity: quantity === \"\" ? null : Number(quantity),"],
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
  SWAPPED.set(file, flat.split(from).join(to));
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
  console.log("ok   a hand-set price is kept by default, the whole line "
            + "divides by the quantity, and the alter modal goes through the "
            + "code that owns prices");
  process.exit(0);
}
for (const line of bad) console.log(`FAIL ${line}`);
process.exit(1);
