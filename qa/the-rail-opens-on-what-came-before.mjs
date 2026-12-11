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
  say(/ent-medicine/.test(rail) && /ent-person/.test(rail)
      && /ent-prescriber/.test(rail),
      "a medicine, a person and a prescriber each carry their own entity "
      + "class");
  const css = readFileSync(join(ROOT, "frontend/src/styles.css"), "utf8");
  for (const [cls, token] of [["ent-medicine", "--e-medicine"],
                              ["ent-person", "--e-person"],
                              ["ent-prescriber", "--e-prescriber"]]) {
    say(new RegExp(`\\.${cls} \\{ color: var\\(${token}\\); \\}`).test(css),
        `.${cls} is the product's own ${token}, not a colour chosen here`);
  }
  // And nothing may re-declare a colour over them at equal weight, which
  // is how the prescriber and the patient came out grey the first time.
  say(!/\.wl-past-who \{[^}]*color:/s.test(css),
      "the row itself declares no colour, so the entity class is what "
      + "decides - a default at the same specificity silently wins");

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
