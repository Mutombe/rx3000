/** The top of the sidebar is earned, and it settles.
 *
 *  WHAT WAS ASKED FOR
 *
 *      "we need to be able to track how often someone uses a certain page and
 *      make sure that it shows up in there, at the top... The tools that
 *      someone is constantly using should be the tools that they can
 *      constantly access, and they are very near and close."
 *
 *  WHAT THIS GUARDS, AND WHY EACH ONE IS A WAY IT COULD SHIP LOOKING RIGHT
 *
 *  * **A habit, not a look.** A rail that reorders itself after one click is
 *    a rail nobody can build muscle memory against, which is the only reason
 *    a shortcut is worth having.
 *  * **It forgets.** A plain count never does, so the month somebody spent in
 *    stock takes would hold the most valuable three rows in the product until
 *    they left the company.
 *  * **It cannot offer a screen the rail would not.** The rail is already
 *    filtered by the capability matrix; a shortcut list built from anything
 *    else is a way into a screen somebody was refused.
 *  * **One till, several people.** Pharmacies share machines. One person's
 *    habits must not arrange somebody else's sidebar.
 *  * **Nothing leaves the machine.** This is a record of what one person
 *    looks at all day.
 *
 *  HOW IT IS CHECKED
 *
 *  The real module, compiled and run - not read. `mostUsed.ts` is bundled
 *  with esbuild against a fake `localStorage` and then actually exercised, so
 *  the arithmetic is tested rather than the spelling of it. The wiring in
 *  `Layout.tsx` is read, because what is being asserted there is that two
 *  things are connected.
 *
 *      node qa/the-rail-learns-what-you-open.mjs
 *      node qa/the-rail-learns-what-you-open.mjs --plant
 */
import { createRequire } from "node:module";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

const SRC = new URL("../frontend/src/", import.meta.url);
const require = createRequire(new URL("../frontend/package.json", import.meta.url));
const esbuild = require("esbuild");

const DAY = 86_400_000;
const NOW = Date.UTC(2026, 11, 3, 9, 0, 0);

/** A machine's storage, without a machine. */
function fakeStore() {
  const kept = new Map();
  return {
    getItem: (k) => (kept.has(k) ? kept.get(k) : null),
    setItem: (k, v) => { kept.set(k, String(v)); },
    removeItem: (k) => { kept.delete(k); },
    get size() { return kept.size; },
    keys: () => [...kept.keys()],
  };
}

/** Compile the real module, with one line of it rewritten where a plant
 *  asks for it. The rewrite happens before esbuild sees the source, so what
 *  runs is genuinely the faulty module and not a stub pretending to be one. */
async function load(plant) {
  const out = await esbuild.build({
    entryPoints: [fileURLToPath(new URL("mostUsed.ts", SRC))],
    bundle: true, format: "esm", platform: "node", write: false,
    logLevel: "silent",
    plugins: [{
      name: "plant",
      setup(b) {
        b.onLoad({ filter: /mostUsed\.ts$/ }, (args) => {
          let text = readFileSync(args.path, "utf8");
          if (plant) {
            if (!text.includes(plant.from)) {
              throw new Error(`PLANT NOT APPLIED: ${plant.from.slice(0, 50)}`);
            }
            text = text.replace(plant.from, plant.to);
          }
          return { contents: text, loader: "ts" };
        });
      },
    }],
  });
  // Imported as data rather than written to disk: a plant that left a file
  // behind would be the next honest run's bug. See
  // `a-plant-must-not-write-bytecode` - the same trap, a different language.
  const code = Buffer.from(out.outputFiles[0].text).toString("base64");
  return import(`data:text/javascript;base64,${code}`);
}

const RAIL = ["/", "/dispense", "/stock", "/pos", "/claiming", "/patients"];

async function checks(plant) {
  const m = await load(plant);
  const out = [];
  const tell = (ok, said) => out.push([ok, said]);

  // ---- 1. three visits is a habit; two is a look
  {
    globalThis.localStorage = fakeStore();
    for (let n = 0; n < 3; n += 1) m.opened(7, "/stock", NOW);
    m.opened(7, "/pos", NOW); m.opened(7, "/pos", NOW);
    const top = m.mostUsed(7, RAIL, NOW);
    tell(top.includes("/stock") && !top.includes("/pos"),
         "three visits earns a place at the top and two does not");
  }

  // ---- 2. and it forgets: this week beats last quarter
  {
    globalThis.localStorage = fakeStore();
    for (let n = 0; n < 12; n += 1) m.opened(7, "/claiming", NOW - 120 * DAY);
    for (let n = 0; n < 3; n += 1) m.opened(7, "/stock", NOW - DAY);
    const top = m.mostUsed(7, RAIL, NOW);
    tell(top[0] === "/stock",
         "a dozen visits last quarter lose to three this week, so the rail "
         + "follows the job somebody is doing now");
  }

  // ---- 3. it cannot offer a screen the rail does not draw
  {
    globalThis.localStorage = fakeStore();
    for (let n = 0; n < 9; n += 1) m.opened(7, "/payroll", NOW);
    for (let n = 0; n < 3; n += 1) m.opened(7, "/stock", NOW);
    const top = m.mostUsed(7, RAIL, NOW);
    tell(!top.includes("/payroll") && top.includes("/stock"),
         "a screen this person may no longer open is not offered, however "
         + "much they used to use it");
  }

  // ---- 4. three places, not a second sidebar
  {
    globalThis.localStorage = fakeStore();
    for (const p of RAIL) for (let n = 0; n < 5; n += 1) m.opened(7, p, NOW);
    tell(m.mostUsed(7, RAIL, NOW).length === 3,
         "only three get a place, because a list long enough to read is "
         + "just the sidebar again");
  }

  // ---- 5. one till, several people
  {
    globalThis.localStorage = fakeStore();
    for (let n = 0; n < 4; n += 1) m.opened(7, "/stock", NOW);
    for (let n = 0; n < 4; n += 1) m.opened(8, "/pos", NOW);
    tell(m.mostUsed(7, RAIL, NOW).join() === "/stock"
         && m.mostUsed(8, RAIL, NOW).join() === "/pos",
         "two people sharing a till keep separate rails");
  }

  // ---- 6. the same answer every time it is asked
  {
    globalThis.localStorage = fakeStore();
    for (const p of ["/stock", "/pos", "/claiming", "/dispense"]) {
      for (let n = 0; n < 4; n += 1) m.opened(7, p, NOW);
    }
    const asked = new Set();
    for (let n = 0; n < 20; n += 1) asked.add(m.mostUsed(7, RAIL, NOW).join());
    tell(asked.size === 1,
         "pages used exactly alike come out in the same order every render, "
         + "so nothing swaps places under the cursor");
  }

  // ---- 7. a corrupt record costs the rail, not the counter
  {
    globalThis.localStorage = fakeStore();
    globalThis.localStorage.setItem("rx5000_rail_use_7", "{not json");
    let threw = false;
    let top = [];
    try { top = m.mostUsed(7, RAIL, NOW); } catch { threw = true; }
    tell(!threw && top.length === 0,
         "a corrupt record falls back to the ordinary rail rather than "
         + "throwing at a counter");
  }

  // ---- 8. nothing leaves the machine
  {
    const text = readFileSync(fileURLToPath(new URL("mostUsed.ts", SRC)), "utf8");
    tell(!/from\s+"\.\/api"|fetch\(|api\./.test(text),
         "what somebody opens all day is never sent anywhere");
  }

  return out;
}

/** The wiring, which is a question about two files being connected. */
function wiring(hurt) {
  const layout = hurt?.layout
    ?? readFileSync(fileURLToPath(new URL("components/Layout.tsx", SRC)), "utf8");
  const out = [];
  out.push([
    layout.includes("if (!railPaths.includes(location.pathname)) return;"),
    "only the screens the rail itself draws are counted",
  ]);
  out.push([
    layout.includes("setTop(mostUsed(who, railPaths));")
    && layout.includes("const railPaths = React.useMemo("),
    "the shortcuts are chosen from the rail's own paths, so the capability "
    + "matrix filters them once and filters them both",
  ]);
  out.push([
    layout.includes("if (settled.current ||"),
    "the list settles once per sign-in instead of re-ranking as somebody "
    + "moves around",
  ]);
  out.push([
    layout.includes("{group.links.map((l) => navLink(l))}")
    && layout.includes(".map((l) => navLink(l, \"top\"))"),
    "a shortcut is drawn by the same code as the link it points at, so the "
    + "two cannot drift",
  ]);
  out.push([
    layout.includes('<div className="nav-section">Most used</div>')
    && layout.includes("{top.length > 0 && ("),
    "the section is absent until somebody has a habit, rather than a "
    + "heading over nothing",
  ]);
  return out;
}

const PLANTS = [
  ["a habit is a single click, so the rail reorders after one visit",
   { from: "const A_HABIT = 2.5;", to: "const A_HABIT = 1;" }],
  ["it never forgets, so last quarter outranks this week for ever",
   { from: "return score * Math.pow(0.5, days / HALF_LIFE_DAYS);",
     to: "return score;" }],
  ["it ranks every page it has ever seen, the refused ones included",
   { from: ".filter(([path]) => on.has(path))", to: "" }],
  ["the top of the rail becomes a second sidebar",
   { from: "const ROOM = 3;", to: "const ROOM = 10;" }],
  ["one list for the whole till, so a colleague arranges your sidebar",
   { from: "return `rail_use_${who}`;", to: "return `rail_use`;" }],
  ["equal pages come out in whatever order, so the rail shuffles",
   { from: "|| a[0].localeCompare(b[0])", to: "|| (Math.random() - 0.5)" }],
];

const WIRING_PLANTS = [
  ["every url is counted, including the ones nothing can put in a rail",
   "if (!railPaths.includes(location.pathname)) return;", ""],
  ["the list re-ranks itself as somebody moves around",
   "if (settled.current ||", "if (false ||"],
  ["the shortcuts draw themselves, so they can drift from the real links",
   ".map((l) => navLink(l, \"top\"))", ".map((l) => <a key={l.to} href={l.to}>{l.label}</a>)"],
];

const plantMode = process.argv.includes("--plant");

const honest = [...(await checks(null)), ...wiring(null)];
for (const [ok, said] of honest) {
  console.log(`  ${ok ? "ok  " : "FAIL"}  ${said}`);
}
const bad = honest.filter(([ok]) => !ok);
console.log(`\n${honest.length - bad.length}/${honest.length} checks pass`);

if (!plantMode) process.exit(bad.length ? 1 : 0);
if (bad.length) {
  console.log("\nNot planting: the honest run already fails.");
  process.exit(1);
}

console.log("\n--plant: putting each fault back, one at a time");
let caught = 0;
const total = PLANTS.length + WIRING_PLANTS.length;

for (const [said, plant] of PLANTS) {
  let fell = [];
  try {
    fell = (await checks(plant)).filter(([ok]) => !ok).map(([, s]) => s);
  } catch (e) {
    console.log(`  PLANT NOT APPLIED  ${said}\n                     ${e.message}`);
    continue;
  }
  if (fell.length) { caught += 1; console.log(`  caught   ${said}\n           by: ${fell[0]}`); }
  else console.log(`  ESCAPED  ${said}`);
}

const layoutText = readFileSync(
  fileURLToPath(new URL("components/Layout.tsx", SRC)), "utf8");
for (const [said, from, to] of WIRING_PLANTS) {
  if (!layoutText.includes(from)) {
    console.log(`  PLANT NOT APPLIED  ${said}\n                     nothing matched ${from.slice(0, 48)}`);
    continue;
  }
  const fell = wiring({ layout: layoutText.replace(from, to) })
    .filter(([ok]) => !ok).map(([, s]) => s);
  if (fell.length) { caught += 1; console.log(`  caught   ${said}\n           by: ${fell[0]}`); }
  else console.log(`  ESCAPED  ${said}`);
}

console.log(`\n${caught}/${total} plants caught`);
process.exit(caught === total ? 0 : 1);
