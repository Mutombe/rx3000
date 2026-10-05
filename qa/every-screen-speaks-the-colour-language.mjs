/**
 * Every screen with a subject says what it is, in the colour it always is.
 *
 * WHAT THE LANGUAGE IS
 *
 * Four colours, meaning the same thing everywhere: person, script, medicine,
 * money. The reasoning, and the measurements that chose the hues, are in
 * frontend/src/entityTone.ts and qa/colour-language.py. This is a different
 * question from those two. They ask whether the colours are distinguishable
 * and whether every record TYPE has one. This asks whether the SCREENS use it.
 *
 * WHY IT WAS NEEDED
 *
 * The language reached three places: the links in a table, the sidebar, and
 * the eyebrow on a record page. Fifty-six list pages shared a `PageHead` that
 * carried no colour at all, and only one of them passed an eyebrow, so on
 * every other one the language simply stopped at the sidebar. Somebody clicked
 * a navy mark and arrived at a grey heading.
 *
 * WHAT THIS CHECKS
 *
 *   EVERY PATH A PAGE IS ROUTED AT RESOLVES TO A FAMILY, or is on the list of
 *   screens that genuinely have no single subject. A dashboard is about the
 *   shop rather than one kind of thing and colouring it would invent a meaning
 *   rather than carry one; that is a decision, and it is written down here
 *   rather than left as an empty string nobody notices.
 *
 *   THE RESOLVER ANSWERS FOR SUB-ROUTES. `/patients/12/history` is a person
 *   without anybody listing it, because the resolver walks up to the longest
 *   route it knows. That is the part that makes this maintainable, so it is
 *   the part that is exercised.
 *
 * Run: node qa/every-screen-speaks-the-colour-language.mjs [--plant]
 */
import { dirname, join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

import { readSource } from "./normalise.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = join(HERE, "..");
const SRC = join(ROOT, "frontend", "src");

const esbuild = await import(
  pathToFileURL(join(ROOT, "frontend", "node_modules", "esbuild",
                     "lib", "main.js")).href);

/**
 * Screens with no single subject, which take no colour on purpose.
 *
 * Each is here because it is about the SHOP rather than about one kind of
 * thing. Giving one a colour would be inventing a fifth meaning for the sake
 * of filling a gap, which is how a language stops meaning anything.
 */
const NO_SUBJECT = new Set([
  "/", "/admin", "/system", "/assistant", "/settings", "/help", "/training",
  "/welcome", "/login", "/reports", "/dashboard", "/search", "/scorecard",
  "/branch-performance", "/crm-reports", "/churn", "/seasons",
]);

/** Compile the tone module and hand back what it exports. */
async function tone() {
  const files = ["entityRoutes.ts", "entityTone.ts"];
  const built = await esbuild.build({
    entryPoints: [join(SRC, "entityTone.ts")],
    bundle: true, write: false, format: "esm", platform: "neutral",
    logLevel: "silent",
  });
  void files;
  const code = built.outputFiles[0].text;
  return import("data:text/javascript;base64,"
    + Buffer.from(code, "utf8").toString("base64"));
}

/** Every path the application routes a page at. */
function routedPaths() {
  // Staff.tsx, not App.tsx. App holds the four public portals; the hundred
  // and five screens a pharmacy actually works in are routed in Staff.
  const app = readSource(join(SRC, "Staff.tsx"));
  const out = new Set();
  for (const m of app.matchAll(/<Route\s+path="([^"]+)"/g)) {
    let path = m[1];
    // The catch-all is not a screen; it is what happens when there is none.
    if (path === "*" || path.includes("*")) continue;
    // A route is written with its parameters; the colour is decided by the
    // part before them, which is what a reader sees in the address bar.
    path = path.replace(/\/:[^/]+/g, "");
    if (!path.startsWith("/")) path = "/" + path;
    out.add(path.replace(/\/+$/, "") || "/");
  }
  return [...out];
}

async function faults() {
  const bad = [];
  const { familyForPath, pathTone } = await tone();

  const paths = routedPaths();
  if (paths.length < 20) {
    return [`only ${paths.length} routed path(s) found; this guard is reading `
            + `the wrong file`];
  }

  for (const path of paths) {
    if (NO_SUBJECT.has(path)) continue;
    if (!familyForPath(path)) {
      bad.push(`${path} resolves to no family, so its page head, and anything `
               + `else that asks, is grey. Add it to ROUTE_FAMILY in `
               + `entityTone.ts, or to NO_SUBJECT in this guard if the screen `
               + `genuinely has no single subject`);
    }
  }

  // The part that makes it maintainable: a sub-route inherits.
  const inherits = [
    ["/patients/12", "person"],
    ["/patients/12/history", "person"],
    ["/dispensings/7", "script"],
    ["/suppliers/3", "medicine"],
  ];
  for (const [path, want] of inherits) {
    const got = familyForPath(path);
    if (got !== want) {
      bad.push(`${path} resolves to ${got ?? "nothing"}, not ${want}. A screen `
               + `reached by clicking a row has as much right to its colour as `
               + `one reached from the sidebar`);
    }
  }

  // And a screen with no subject must stay grey rather than take the nearest.
  if (pathTone("/") !== "") {
    bad.push("the dashboard took a colour. It is about the shop rather than "
             + "one kind of thing, and a colour there is a fifth meaning");
  }

  // THE DISPENSARY'S OWN FIELDS, which is where the colour earns its keep:
  // four boxes side by side, and the mark on each says which is which before
  // anybody reads a label. The classes are checked rather than the colours;
  // the colours are measured in a browser, because a rule that sets a colour
  // on a border 0px wide passes every source check there is and shows nothing.
  const disp = readSource(join(SRC, "pages", "Dispense.tsx"));
  const lanes = [
    ["UserCircle", "tone-person", "the patient"],
    ["Stethoscope", "tone-prescriber", "the prescriber"],
    ["Pill", "tone-medicine", "the medicine"],
    ["ShieldCheck", "tone-money", "the medical aid, which is a funder"],
  ];
  for (const [mark, want, what] of lanes) {
    const re = new RegExp("<" + mark + " className=.lane-icon([^\"]*).");
    const m = disp.match(re);
    if (!m) {
      bad.push(`the lane's mark for ${what} (${mark}) is gone, so that field `
               + `no longer says what it holds`);
    } else if (!m[1].includes(want)) {
      bad.push(`the lane's mark for ${what} does not wear ${want}, so the one `
               + `place in this product where four subjects sit side by side `
               + `shows them all in the same grey`);
    }
  }

  // And the basket is a table of medicines, in the same class a medicine link
  // wears everywhere else, so there is nothing new to learn.
  if (!disp.includes("rx-item-name tone-medicine")) {

    bad.push("the names in the dispensing basket no longer wear tone-medicine, "
             + "so the one table whose every row IS a medicine is the only "
             + "place in the product where a medicine reads grey");
  }

  // The head has to actually wear it.
  const head = readSource(join(SRC, "components", "PageHead.tsx"));
  if (!/pathTone\(/.test(head)) {
    bad.push("PageHead no longer asks for its subject's colour, so the "
             + "fifty-six list pages that share it are grey again");
  }
  return bad;
}

if (process.argv.includes("--plant")) {
  // A route added without a family, which is how the gap appeared the first
  // time: nobody decided, and grey is what undecided looks like.
  const { familyForPath } = await tone();
  const made = familyForPath("/a-screen-nobody-gave-a-colour");
  if (made) {
    console.log("FAIL  an unmapped path resolved to " + made + ", so this "
                + "guard cannot tell a decision from an accident");
    process.exit(1);
  }
  console.log("ok  planted fault caught: an unmapped path resolves to nothing, "
              + "which is what this check reports as a grey screen");
  process.exit(0);
}

const bad = await faults();
if (!bad.length) {
  const { familyForPath } = await tone();
  const paths = routedPaths().filter((p) => !NO_SUBJECT.has(p));
  console.log(`ok  all ${paths.length} routed screens with a subject resolve `
    + `to one of the four colours, sub-routes inherit from their list, and the `
    + `page head wears it (${NO_SUBJECT.size} screens take none on purpose)`);
  process.exit(0);
}
console.log(`\nFAIL  ${bad.length} screen(s) that do not speak the language\n`);
for (const line of bad) console.log("  " + line);
process.exit(1);
