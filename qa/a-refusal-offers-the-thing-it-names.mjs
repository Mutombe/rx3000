/** A refusal that names another route offers it, and nothing is refused for
 *  being old.
 *
 *  WHAT WAS REPORTED
 *
 *    "did you put a time window on non dispensing? because when i try to
 *     'non dispense' historical claims in the dispensary history, it say
 *     'already dispensed', what does that mean? we should be able to non
 *     dispense anything we want to"
 *
 *  THERE IS NO TIME WINDOW, and check 1 is that there never is one.
 *  `non_dispense` refuses on three STATES and never on age: the bag was
 *  never billed, money has been taken, or the bag was collected. A
 *  historical dispensing trips the third, because the medicine left the
 *  building - and putting back something that left is a RETURN, which keeps
 *  the dispensing and records the goods coming back. The register has to
 *  show that it went out. That distinction is correct and is not the bug.
 *
 *  THE BUG WAS THAT THE MENU NAMED A REMEDY AND DID NOT OFFER IT
 *
 *  "This was collected, so it is a return" - greyed out, with nothing to
 *  press and no return anywhere on the menu. The page that can do it has
 *  existed all along. That is `a-notice-must-open-a-page-that-can-act`, the
 *  same lesson as the transfer notice that landed on a screen with no Agree
 *  button, and check 2 is that this menu now carries the way out.
 *
 *  AND THE SAME SHAPE ON THE DELIVERY SCREEN
 *
 *    "we should be able to add a new product when receiving stock, if we are
 *     maybe receiving a product that is not in our inventory"
 *
 *  Receive Stock said "Add the product first - a delivery cannot invent
 *  one", which is true and was also the end of the road with a van at the
 *  door. Same fault, same fix: the search that finds nothing now opens the
 *  dialog that makes one.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";

const ROOT = new URL("..", import.meta.url).pathname.replace(/^\//, "");
const SERVICE = join(ROOT, "backend", "app", "services", "non_dispense.py");
const HISTORY = join(ROOT, "frontend", "src", "pages", "DispensingHistory.tsx");
const RECEIVE = join(ROOT, "frontend", "src", "pages", "ReceiveStock.tsx");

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

function faults() {
  const bad = [];

  // ---- 1. NOTHING IS REFUSED FOR BEING OLD --------------------------
  const service = pyBare(source(SERVICE));
  // A WINDOW NEEDS ARITHMETIC ON A CLOCK, NOT A CLOCK.
  //
  // A first version flagged `datetime.utcnow()` outright and failed on
  // correct code: this service calls it twice, to STAMP `cleared_at` and
  // `changed_at`. Writing down when something happened is the opposite of
  // refusing because of when it happened. What a cutoff cannot be built
  // without is a span or a comparison, so those are what is looked for.
  for (const [what, pattern] of [
    ["an age in days", /\btimedelta\s*\(/],
    ["a clock in a comparison",
     /(now|today|utcnow)\s*\(\s*\)\s*[-<>]|[-<>]=?\s*(datetime|date)\.(now|today|utcnow)/],
    ["a cutoff", /\b(cutoff|within_days|max_age|window_days|too_old)\b/],
  ]) {
    if (pattern.test(service)) {
      bad.push(`non_dispense refuses on ${what}. Nothing about how long ago `
        + `a bag went out changes whether the patient took it, and a window `
        + `here is a rule nobody can see and nobody agreed to.`);
    }
  }
  // And the three it DOES refuse on are still the three.
  for (const said of ["never billed", "already been paid for",
                      "has been collected"]) {
    if (!source(SERVICE).includes(said)) {
      bad.push(`non_dispense no longer refuses a bag that "${said}" - the `
        + `three states it turns on are the whole of what it may refuse.`);
    }
  }

  // ---- 2. AND THE REFUSAL OFFERS WHAT IT NAMES ----------------------
  const history = bare(source(HISTORY));
  const menu = history.slice(history.indexOf('key: "withdraw"'));
  const block = menu.slice(0, 2400);
  if (!/it is a return/.test(block)) {
    bad.push("the history menu no longer explains why a collected bag "
      + "cannot be 'not taken'.");
  }
  if (!/key: "reverse"/.test(block)) {
    bad.push("the history menu says a collected bag 'is a return' and "
      + "offers no return. A refusal that names another route has to open "
      + "it - the page that can do it has existed all along, and greying "
      + "out the only visible action is how somebody concludes the system "
      + "will not let them.");
  }
  if (!/\/dispensings\/\$\{r\.id\}/.test(block)) {
    bad.push("the reverse action on the history menu goes nowhere.");
  }

  // ---- 3. A DELIVERY CAN MAKE THE LINE IT IS BOOKING IN -------------
  const receive = bare(source(RECEIVE));
  // RENDERED, not imported. `/NewMedicine/` matched the import line, so
  // unmounting the dialog left the check green over a screen that could no
  // longer add anything - the same trap as the helper component whose own
  // definition satisfied a check about the form using it.
  if (!/<NewMedicine[\s/>]/.test(receive)) {
    bad.push("Receive Stock never renders the new-medicine dialog, so a "
      + "carton of something the catalogue has never heard of still ends "
      + "the errand.");
  }
  const nothing = receive.slice(receive.indexOf("Nothing in the catalogue"));
  if (!/<button/.test(nothing.slice(0, 500))) {
    bad.push("the 'nothing in the catalogue' message on Receive Stock is "
      + "still only a message.");
  }
  // AND IT MUST NOT BOOK THE STOCK TWICE. The dialog can take a quantity;
  // this screen books the packs itself a moment later.
  const draft = receive.slice(receive.indexOf("setMaking({"),
                              receive.indexOf("setMaking({") + 400);
  if (draft && !/quantity:\s*""/.test(draft)) {
    bad.push("the new-medicine draft opened from a delivery carries a "
      + "quantity. This screen books the packs in itself, so a quantity "
      + "there puts the delivery on the shelf twice.");
  }

  // ---- 4. AND THE TWO PANELS' ACTIONS SIT IN A ROW ------------------
  const rows = (receive.match(/className="btn-row rcv-actions"/g) || []).length;
  if (rows < 2) {
    bad.push(`only ${rows} of the two action pairs on Receive Stock is in a `
      + `row, so they sit shoulder to shoulder with no gap and the two `
      + `panels do not line up with each other.`);
  }
  return bad;
}

const PLANTS = {
  // A REAL CUTOFF, of the kind that was suspected: a bag older than a week
  // refused for its age. An `import timedelta` was the first plant here and
  // caught nothing, correctly - importing a span is not applying one.
  window: [SERVICE, "    rows = dispensings_on(db, sale)",
           "    rows = dispensings_on(db, sale)\n"
           + "    from datetime import timedelta as _td\n"
           + "    if sale.created_at and sale.created_at < datetime.utcnow() - _td(days=7):\n"
           + "        raise CannotCancel(\"This bag is more than a week old.\")"],
  deadend: [HISTORY, '                            key: "reverse",',
            '                            key: "reverse_disabled",'],
  // The dialog unmounted. Taking the import out caught nothing - the JSX
  // still names the component, so the check still saw it.
  noadd: [RECEIVE, "        <NewMedicine", "        <NoSuchDialog"],
  unspaced: [RECEIVE, 'className="btn-row rcv-actions"', 'className="rcv-actions"'],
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
  console.log("ok   nothing is refused for being old, and every refusal that "
            + "names another route offers it");
  process.exit(0);
}
for (const line of bad) console.log(`FAIL ${line}`);
process.exit(1);
