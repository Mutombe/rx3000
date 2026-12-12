/** The dispensary rail opens on history, and the lists are behind one control.
 *
 * ASKED FOR:
 *
 *   "in the shortlist bar in the right in the dispensary consol, it should
 *    show patient prescription history but if the patient is not selected
 *    it should show dispensary history. those are the only things we should
 *    show, you can put an 3 dot option to show other things like Waiting,
 *    time critical, overdue, asked, chronic, due"
 *
 * WHAT IT WAS. The rail was built as a worklist, so it opened on the queue
 * and put seven controls above the first row: three tiles (Waiting,
 * Time-critical, Overdue) and four tabs (Asked, Chronic, Due, Drafts).
 * Every one of them answers "what else is outstanding in the shop" - a
 * real question, and not the one in front of somebody mid-script, which is
 * "what has this patient had before".
 *
 * ONE REQUEST, NOT TWO. `/api/dispensing/history` already takes a
 * `patient_id`, so "this patient's history" and "this dispensary's
 * history" are the same question with one filter different. Nothing new
 * was added on the server.
 *
 * WHY DISPENSING AND NOT PRESCRIPTIONS. A script captured and never handed
 * over answers a different question. The one being asked at a counter is
 * what this person actually received.
 */
import { readFileSync, writeFileSync } from "node:fs";
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const RAIL = join(ROOT, "frontend/src/components/DispensaryWorklist.tsx");
const CONSOLE_PAGE = join(ROOT, "frontend/src/pages/Dispense.tsx");

const PLANTS = {
  opensonqueue: [join(ROOT, "frontend/src/pages/Dispense.tsx"),
                 'useState<WorklistPanel>("history")',
                 'useState<WorklistPanel>("queue")'],
  railfallback: [RAIL, 'useState<Panel>("history")', 'useState<Panel>("queue")'],
  infoisback: [RAIL, 'className="wl-dots"', 'className="wl-dots-removed"'],
  crushedrow: [join(ROOT, "frontend/src/styles.css"),
               "  height: auto; min-height: 0;\n}", "}"],
  lineperrow: [RAIL, "function intoScripts", "function intoScriptsGone"],
  // Takes the declaration itself out of `.wl-dots`, which is the bug
  // that shipped: the house `padding: 0 16px` then leaves a 32px
  // border-box square a content box of zero and the glyph vanishes.
  crushedglyph: [join(ROOT, "frontend/src/styles.css"),
                 "  padding: 0;\n  background: var(--surface);",
                 "  background: var(--surface);"],
  greyrow: [join(ROOT, "frontend/src/styles.css"),
            ".ent-medicine { color: var(--e-medicine); }",
            ".ent-medicine { color: inherit; }"],
  alwaysopen: [RAIL, "const [moreOpen, setMoreOpen] = useState(false);",
               "const [moreOpen, setMoreOpen] = useState(true);"],
  ignorespatient: [RAIL, 'if (forPatient?.id) params.set("patient_id", String(forPatient.id));',
                   "// dropped"],
  notwired: [CONSOLE_PAGE, "        forPatient={patient", "        xforPatient={patient"],
};

function checks() {
  const wrong = [];
  const say = (ok, what) => {
    console.log((ok ? "  OK   " : "   X   ") + what);
    if (!ok) wrong.push(what);
  };

  const rail = readFileSync(RAIL, "utf8");
  const page = readFileSync(CONSOLE_PAGE, "utf8");

  // THE ONE THAT DECIDES, WHICH IS NOT THE RAIL'S.
  //
  // This checked the rail's own default and passed while the screen
  // opened on the queue, because the rail reads `panelProp ?? ownPanel`
  // and the console ALWAYS passes a panel. A default that is never
  // reached is not a default, and a check that reads it is measuring a
  // dead line. Reported immediately after the release that claimed it.
  say(/useState<WorklistPanel>\("history"\)/.test(page),
      "the console opens the rail on what came before - it passes a panel "
      + "on every render, so its own state is the only default there is");
  say(/useState<Panel>\("history"\)/.test(rail),
      "and the rail falls back to the same thing when nobody tells it");

  say(/const \[moreOpen, setMoreOpen\] = useState\(false\)/.test(rail),
      "and the other lists start shut, so the rail opens with one control "
      + "rather than seven");

  // The three tiles and the four tabs must BOTH be behind it, not one of them.
  const gated = (rail.match(/\{moreOpen && \(/g) || []).length;
  say(gated >= 2,
      `both the tiles and the tabs are behind that control (${gated} gated `
      + "blocks; the tiles and the tabs are two)");

  say(/params\.set\("patient_id"/.test(rail),
      "the history is the patient's where one is selected");
  say(/api\.get<\{ items: PastLine\[\] \}>\(`\/api\/dispensing\/history/.test(rail),
      "and it is the DISPENSING history - what they actually received, "
      + "not what was written for them");

  // ANCHORED. `/forPatient=\{patient/` also matches `xforPatient=`, so a
  // prop renamed out of existence read as present - which is the whole
  // thing this line is here to notice.
  say(/(^|[\s{])forPatient=\{patient/m.test(page),
      "the console tells the rail who it is on, or the patient's half "
      + "could never happen");

  // The fall-back half: no patient, and it must still show the shop's.
  const at = rail.indexOf("panel !== \"history\"");
  const body = rail.slice(at, at + 900);
  say(!/if \(!forPatient\) return/.test(body),
      "a console with nobody on it still asks - that is the dispensary "
      + "history, not a reason to show nothing");

  // Both empty states must say which they are.
  say(/Nothing has been dispensed to \$\{forPatient\.name\}/.test(rail)
      && /Nothing has been dispensed here yet/.test(rail),
      "an empty rail says whose history is empty, rather than leaving a "
      + "dispenser to guess which question was asked");

  // ---- THE HEADING CARRIES ONE CONTROL ----------------------------
  say(!/InfoHint/.test(rail),
      "the info icon is gone - it defined what puts a row on a list the "
      + "rail no longer opens on, in the spot the control belongs in");
  say(/className="wl-dots"/.test(rail),
      "and the other lists are reached from where it was");

  // ---- A FACT WEARS THE COLOUR IT WEARS EVERYWHERE ELSE -----------
  // The row carries two facts that are entities: who it was for and what
  // was on it. The prescriber was on an earlier draft of this row and is
  // not any more - a fifth line on a rail this narrow buys less than it
  // costs, and the script it opens names them.
  say(/ent-medicine/.test(rail) && /ent-person/.test(rail),
      "a medicine and a person each carry their own entity class");
  const css = readFileSync(join(ROOT, "frontend/src/styles.css"), "utf8");
  for (const [cls, token] of [["ent-medicine", "--e-medicine"],
                              ["ent-person", "--e-person"]]) {
    say(new RegExp(`\\.${cls} \\{ color: var\\(${token}\\); \\}`).test(css),
        `.${cls} is the product's own ${token}, not a colour chosen here`);
  }
  // And nothing may re-declare a colour over them at equal weight, which
  // is how the prescriber and the patient came out grey the first time.
  say(!/\.wl-past-who \{[^}]*color:/s.test(css),
      "the row itself declares no colour, so the entity class is what "
      + "decides - a default at the same specificity silently wins");

  // ---- A ROW IS A SCRIPT, AND PRESSING IT OPENS THAT SCRIPT -------
  // ANCHORED ON THE BRACKET. `/function intoScripts/` also matches
  // `intoScriptsGone`, which is the third time in this file a substring
  // check has read a renamed thing as present.
  say(/function intoScripts\(/.test(rail),
      "the dispensed lines are gathered back into the scripts they came "
      + "from - four lines of one script are one row, not four");
  say(/onPickPast\?\.\(/.test(rail),
      "and pressing a row opens it");
  say(/onPickPast=\{\(row\) => openQueued/.test(page),
      "through the same loader a queued script uses, so the patient, the "
      + "prescriber and the lines all land in the console");
  say(/wl-past-what ent-person/.test(rail),
      "the patient's name is the headline, in the person colour");

  // ---- IT PAGES, LIKE EVERY OTHER PANEL HERE ----------------------
  say(/pageOf\(scripts\)/.test(rail) && /pager\(scripts\.length\)/.test(rail),
      "the history pages through the rail's own window rather than "
      + "showing whatever one request returned");

  // ---- WHOSE MONEY, AND THE CORRECTION THAT FITS IT ---------------
  say(/wl-tag is-claim/.test(rail) && /Cash/.test(rail),
      "a row says whether a funder paid for it");
  say(/takeItBack\(\{/.test(rail),
      "a claimed script offers the reversal, the same door the dispensing "
      + "history uses");
  say(/onUndispense\?\.\(rx\.last_dispensing_id\)/.test(rail),
      "and one nobody claimed offers the line back instead - the two are "
      + "different corrections and only one of them fits");
  say(/onUndispense=\{\(id\) => setCancelBag\(id\)/.test(page),
      "which opens the dialog this page already owns");

  // ---- AND THE BUTTON DOES NOT CRUSH ITS OWN ROWS -----------------
  //
  // Every button here is `--control` tall. A grid of three text rows
  // inside a 40px button crushed the middle track to 5.9px and drew the
  // medicines through the script number. Measured, not guessed.
  say(/\.wl-past-open \{[^}]*height: auto/s.test(css),
      "the row that opens a script is let size itself, instead of "
      + "wearing the 40px every button here is given");

  // ---- A SQUARE ICON BUTTON SAYS WHAT ITS PADDING IS --------------
  //
  // Every button in this product is given `padding: 0 16px`. A rule that
  // pins a button to `--control-sm` square and does not override that
  // leaves a content box of EXACTLY 0px once the border is counted, and
  // an <svg> is a shrinkable flex item - so the glyph collapses to zero
  // width inside a bordered empty square. Reported three times as "there
  // is just a white box", and measured at 0x16 in a 34x32 button before
  // it gave itself up.
  //
  // `.icon-btn` has carried `padding: 0` since it was written. The rule
  // here is the general one: if you fix the size, state the padding.
  const squares = [...css.matchAll(/\.([a-z-]+)\s*\{([^}]*)\}/g)]
    .filter(([, , body]) => /width:\s*var\(--control-sm\)/.test(body)
                         && /height:\s*var\(--control-sm\)/.test(body));
  const silent = squares.filter(([, , body]) => !/padding:/.test(body))
    .map(([, name]) => name);
  say(silent.length === 0,
      `every square icon button states its padding, or the house 16px `
      + `leaves it no room for its glyph (silent: ${silent.join(", ") || "none"})`);
  say(squares.length > 0,
      `and there is at least one to check (${squares.length} found)`);

  return wrong;
}

function plant(which) {
  const [file, before, after] = PLANTS[which] || [];
  if (!file) { console.log(`PLANT NOT KNOWN: ${which}`); return 1; }
  const raw = readFileSync(file);
  const flat = raw.toString("utf8").replace(/\r\n/g, "\n");
  if (!flat.includes(before)) {
    console.log(`PLANT NOT APPLIED - what "${which}" plants against has moved`);
    return 1;
  }
  writeFileSync(file, flat.replace(before, after));
  let out = "", code = 0;
  try {
    out = execFileSync(process.execPath, [fileURLToPath(import.meta.url)],
                       { encoding: "utf8" });
  } catch (ran) { out = ran.stdout || ""; code = ran.status || 1; }
  finally { writeFileSync(file, raw); }
  if (code === 0) {
    console.log(`PLANT NOT CAUGHT - "${which}" changed nothing this measures`);
    return 1;
  }
  const said = out.split("\n").filter((l) => l.startsWith("   X"));
  console.log(`plant "${which}" caught:`);
  console.log("  " + (said[0] || "").trim());
  return 0;
}

const at = process.argv.indexOf("--plant");
if (at >= 0) {
  process.exit(plant(process.argv[at + 1]));
} else {
  const wrong = checks();
  if (wrong.length) {
    console.log(`\nFAIL the rail is not showing what the counter asked for `
                + `(${wrong.length} wrong)`);
    process.exit(1);
  }
  console.log("\nok   the rail opens on what came before, and the worklists "
              + "are one press away");
}
