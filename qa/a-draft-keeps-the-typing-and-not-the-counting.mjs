/** A long form remembers what was typed, and refuses to remember a count.
 *
 *  WHAT WAS ASKED FOR
 *
 *    "we should have drafts in long forms like new product adding and in
 *     forms like stock receiving form, so when the user fills some stuff in
 *     the fields, and closes the modal or goes to another page, they should
 *     be able to come back and the unsaved information will be in the
 *     fields as draft"
 *
 *  The dispensary has had exactly this since `scriptDraft` was written, and
 *  its reasoning carries over whole: a prompt on the way out is a toll gate
 *  on the most-used exit in the building, and keeping the typing asks
 *  nothing. So `useFormDraft` is that net generalised, not a second
 *  mechanism with its own rules.
 *
 *  WHAT THIS GUARD IS REALLY ABOUT: WHAT A DRAFT MUST NOT BRING BACK
 *
 *  `scriptDraft` refuses to restore compliance ticks, because "restoring a
 *  tick would put words in a pharmacist's mouth about a check they may
 *  never have done". The same reasoning reaches two more things on these
 *  forms, and both of them move stock or money:
 *
 *    opening stock      a count of a shelf. Typed an hour ago and restored
 *                       now, it is a delivery nobody made.
 *    a price            what the shop charges, and the margin is worked out
 *                       from it.
 *
 *  And one thing it must not bring back ONTO THE WRONG RECORD: a batch
 *  number and an expiry are facts about one carton, and a recall is run on
 *  a batch. The receiving draft is therefore keyed on the receipt AND the
 *  product, so a different line has no draft rather than the last line's.
 *
 *  Checks 1 and 2 run the hook's own rules rather than reading them, and
 *  check 3 reads the two callers, because which fields are excluded is a
 *  decision in the caller and nowhere else.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";

const ROOT = new URL("..", import.meta.url).pathname.replace(/^\//, "");
const HOOK = join(ROOT, "frontend", "src", "hooks", "useFormDraft.ts");
const PRODUCT = join(ROOT, "frontend", "src", "pages", "Stock.tsx");
const RECEIVE = join(ROOT, "frontend", "src", "pages", "ReceiveStock.tsx");

const SWAPPED = new Map();
const source = (p) => SWAPPED.get(p) ?? readFileSync(p, "utf8");

function bare(src) {
  return src.replace(/\/\*[\s\S]*?\*\//g, "")
    .split("\n").filter((l) => !l.trim().startsWith("//"))
    .map((l) => l.replace(/\s+\/\/.*$/, "")).join("\n");
}

/** `readFormDraft` lifted out and given a store to read from.
 *
 *  Run rather than read, because the three rules it enforces - whose draft,
 *  how old, what version - are all `if` statements that a plant can disable
 *  while leaving every identifier a text check looks for exactly where it
 *  was. `/KEEP_MS/` matched a const declaration and said the age cut was
 *  present over a build that had stopped applying it.
 */
function reader(src) {
  const from = src.indexOf("export function readFormDraft");
  if (from < 0) return "there is no `readFormDraft` in useFormDraft.ts";
  const end = src.indexOf("\n}", from);
  if (end < 0) return "`readFormDraft` has no closing brace in column 0";
  const body = src.slice(from, end + 2)
    .replace("export function readFormDraft<T>(name: string,\n"
             + "                                 userId: number | null): Partial<T> | null {",
             "function readFormDraft(name, userId) {")
    .replace(/as Held<T>/g, "")
    // `let raw: string | null = null` - a declaration's own annotation,
    // which the signature replace above does not reach.
    .replace(/\blet\s+(\w+)\s*:[^=]+=/g, "let $1 =");
  if (/:\s*(string|number|null|boolean)\b/.test(body)) {
    return "`readFormDraft` has annotations this cannot strip - widen the "
         + "strip or export it for testing";
  }
  try {
    // eslint-disable-next-line no-new-func
    return new Function(`
      const PREFIX = "d_"; const VERSION = 1;
      const KEEP_MS = 8 * 60 * 60 * 1000;
      const store = {};
      const sessionStorage = {
        getItem: (k) => (k in store ? store[k] : null),
        setItem: (k, v) => { store[k] = v; },
        removeItem: (k) => { delete store[k]; },
      };
      const key = (n) => PREFIX + n;
      const clearFormDraft = (n) => sessionStorage.removeItem(key(n));
      ${body}
      return { read: readFormDraft, put: (n, held) =>
        sessionStorage.setItem(key(n), JSON.stringify(held)) };
    `)();
  } catch (err) {
    return `\`readFormDraft\` could not be evaluated: ${err.message}`;
  }
}

/** `worthKeeping` lifted out and made callable. Pure, one expression. */
function keeper(src) {
  const from = src.indexOf("function worthKeeping");
  if (from < 0) return "there is no `worthKeeping` in useFormDraft.ts";
  const end = src.indexOf("\n}", from);
  if (end < 0) return "`worthKeeping` has no closing brace in column 0";
  const body = src.slice(from, end + 2)
    .replace(/function worthKeeping<T extends object>\([\s\S]*?\): boolean \{/,
             "function worthKeeping(form, empty) {")
    .replace(/\(empty as Record<string, unknown>\)/g, "empty");
  if (/:\s*(string|number|boolean|unknown)\b/.test(body)) {
    return "`worthKeeping` has annotations this cannot strip";
  }
  try {
    // eslint-disable-next-line no-new-func
    return new Function(`${body}; return worthKeeping;`)();
  } catch (err) {
    return `\`worthKeeping\` could not be evaluated: ${err.message}`;
  }
}

function faults() {
  const bad = [];
  const hook = source(HOOK);
  const code = bare(hook);

  // ---- 1. THE FOUR RULES INHERITED FROM scriptDraft -----------------
  if (/\blocalStorage\b/.test(code)) {
    bad.push("the draft uses localStorage, so it outlives the tab and waits "
      + "on a till two people share. `scriptDraft` uses sessionStorage for "
      + "exactly that reason.");
  }
  if (!/sessionStorage/.test(code)) {
    bad.push("the draft is not in sessionStorage.");
  }
  // AND THE TWO THAT DECIDE WHETHER A DRAFT COMES BACK, RUN.
  const r = reader(hook);
  if (typeof r !== "object" || !r.read) {
    bad.push(`the draft's read could not be run, so none of its rules are `
      + `checked here: ${r}`);
  } else {
    const HOUR = 60 * 60 * 1000;
    const mine = { v: 1, savedAt: Date.now(), userId: 7,
                   form: { name: "FEXOFENADINE" } };
    r.put("t1", mine);
    if (!r.read("t1", 7)) {
      bad.push("a draft this person left an hour ago does not come back, "
        + "which is the whole feature.");
    }
    r.put("t2", mine);
    if (r.read("t2", 9)) {
      bad.push("a draft comes back to somebody who did not leave it. A "
        + "handover at the same tab hands over a half-typed form.");
    }
    r.put("t3", { ...mine, savedAt: Date.now() - 12 * HOUR });
    if (r.read("t3", 7)) {
      bad.push("a draft from twelve hours ago still comes back, so "
        + "yesterday's abandoned typing is waiting in the morning.");
    }
    r.put("t4", { ...mine, v: 0 });
    if (r.read("t4", 7)) {
      bad.push("a draft written by an older shape of this form is handed "
        + "back, and its fields may mean something else now.");
    }
  }

  // ---- 2. AND DEFAULTS ARE NOT TYPING -------------------------------
  const worth = keeper(hook);
  if (typeof worth !== "function") {
    bad.push(`the draft's own 'is this worth keeping' rule could not be `
      + `read, so none of it is checked here: ${worth}`);
  } else {
    const empty = { name: "", category: "medicine", units_per_pack: 1,
                    quantity_on_hand: 0 };
    if (worth({ category: "medicine", units_per_pack: 1 }, empty)) {
      bad.push("a form holding nothing but its own defaults is kept as a "
        + "draft, so opening a form and closing it leaves 'unsaved work' "
        + "behind - which is how people learn to ignore the message.");
    }
    if (worth({ name: "" }, empty)) {
      bad.push("an empty field counts as typing.");
    }
    if (!worth({ name: "FEXOFENADINE" }, empty)) {
      bad.push("something actually typed is NOT kept, which is the whole "
        + "feature.");
    }
    if (!worth({ units_per_pack: 30 }, empty)) {
      bad.push("a default changed to something else is not kept.");
    }
  }

  // ---- 3. WHAT THE CALLERS REFUSE TO BRING BACK ---------------------
  const product = bare(source(PRODUCT));
  const at = product.indexOf("useFormDraft({");
  const call = at < 0 ? "" : product.slice(at, at + 700);
  if (!call) {
    bad.push("the product form keeps no draft at all.");
  } else {
    for (const field of ["quantity_on_hand", "unit_price", "cost_price"]) {
      if (!new RegExp(`"${field}"`).test(call)) {
        bad.push(`the product form's draft does not skip \`${field}\`. `
          + `An opening count restored an hour later is a delivery nobody `
          + `made, and a price is what the shop charges.`);
      }
    }
    if (!/active:\s*showForm\s*&&\s*!editing/.test(call)) {
      bad.push("the product draft is written while editing an existing "
        + "product, so one line's details wait in the next line's form.");
    }
  }

  // AND THE RECEIVING LINE IS KEYED ON THE LINE IT BELONGS TO.
  const receive = bare(source(RECEIVE));
  if (!/useFormDraft\(/.test(receive)) {
    bad.push("the receiving form keeps no draft at all.");
  } else if (!/receive_line_\$\{receiptId[^}]*\}_\$\{picked\?\.id[^}]*\}/.test(receive)) {
    bad.push("the receiving draft is not keyed on BOTH the receipt and the "
      + "product. A batch number and an expiry are facts about one carton, "
      + "and a recall is run on a batch - restored onto another medicine "
      + "they are a lie about which box is on the shelf.");
  }
  // And both are spent when the thing they were for is saved.
  for (const [what, src] of [["product form", product],
                             ["receiving form", receive]]) {
    if (!/\.clear\(\)/.test(src)) {
      bad.push(`the ${what} never clears its draft, so it outlives its own `
        + `save and the last record's typing waits in the next one's form.`);
    }
  }
  return bad;
}

const PLANTS = {
  shared: [HOOK, "sessionStorage.getItem", "localStorage.getItem"],
  anybody: [HOOK, "    if (held.userId !== userId) return null;", ""],
  forever: [HOOK, "    if (!held.savedAt || Date.now() - held.savedAt > KEEP_MS) {",
            "    if (false) {"],
  defaults: [HOOK, "    if (value === was) return false;", ""],
  counts: [PRODUCT, 'skip: ["quantity_on_hand", "unit_price", "cost_price"],',
           'skip: ["unit_price", "cost_price"],'],
  anyline: [RECEIVE, "name: `receive_line_${receiptId ?? 0}_${picked?.id ?? 0}`,",
            "name: `receive_line`,"],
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
  console.log("ok   a draft keeps what was typed, dies with the tab, and "
            + "never brings back a count or another carton's batch");
  process.exit(0);
}
for (const line of bad) console.log(`FAIL ${line}`);
process.exit(1);
