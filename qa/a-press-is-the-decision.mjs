/**
 * A press is the decision, and the shortfall is still asked about.
 *
 * Three reports from the counter on 19 November 2026, under "WE WANT TO SAVE
 * TIME HERE PLEASE".
 *
 * 1. THE TILL'S ROUNDING DIALOG WAITED FOR THE SERVER.
 *
 *    "the rounding modal in till is taking time to close, and yet is should
 *    close instantly once the action button has been clicked, all processing
 *    can be done in the BG, or in the item's line in 'awainting payment'
 *    table"
 *
 *    `roundToTill` awaited the POST and closed after it. A modal is a trap
 *    while it is busy - the till underneath cannot be reached - so a slow link
 *    stopped the counter rather than delaying one sale.
 *
 * 2. THE PATIENT DIALOG WAITED BEFORE IT EVEN STARTED.
 *
 *    "why is it not close fast once the Add patient or updated patient button
 *    is clicked, and then process in the BG whatever it want to process"
 *
 *    Registering already closed on the press. The wait was in FRONT of that:
 *    `save` awaited `/api/patients/duplicates` with the form still up, so
 *    every Add cost a round trip before anything moved. The look is not
 *    optional - the server refuses an unreviewed match and this form exists to
 *    show who matched - so it is asked earlier instead, while the name is
 *    being typed.
 *
 * 3. THE SHORTFALL ROUNDING PROMPT HAD STOPPED APPEARING.
 *
 *    "the rounding modal that should appear after a shortfall that is not
 *    rounded is nolonger appearing, we've been actually depening on the till
 *    operator to round."
 *
 *    When it moved out of the submit path on 17 November - rightly, so the
 *    figure is the funder's rather than our estimate - it landed INSIDE one
 *    arm of a chain of toast branches and inherited two gates that have
 *    nothing to do with rounding: a claim with `trouble` skipped it, and a
 *    member who said they would pay cash returned before it. A rejected claim
 *    leaves the whole bill with the patient, which is the largest unrounded
 *    figure a counter ever sees and was the one case guaranteed never to be
 *    asked about.
 *
 * WHY A SOURCE GUARD. There is a live one for the first of these -
 * `a-dialog-does-not-wait-for-the-server.mjs` drives a real browser against a
 * server held at six seconds - and it is the better test. It needs the dev API
 * and the preview build up. This one runs anywhere, in a second, and holds the
 * shape; the live one holds the behaviour.
 *
 * Run: node qa/a-press-is-the-decision.mjs [--plant]
 */
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { readSource } from "./normalise.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
const SRC = join(HERE, "..", "frontend", "src");

const POS = join(SRC, "pages", "POS.tsx");
const DISPENSE = join(SRC, "pages", "Dispense.tsx");
const PATIENT = join(SRC, "components", "PatientForm.tsx");

/** Source with its comments removed, blocks included.
 *
 *  Each of these fixes is explained beside itself, and the explanations quote
 *  the old code. Matching on the file as written finds the explanation and
 *  reports the bug as still there.
 */
function codeOnly(path) {
  return readSource(path)
    .replace(/\/\*[\s\S]*?\*\//g, "")
    .split("\n")
    .filter((line) => !line.trimStart().startsWith("//"))
    .join("\n");
}

function faults({ plantTill = false, plantRound = false,
                  plantPatient = false } = {}) {
  const bad = [];

  // ---- 1. the till's rounding dialog ------------------------------------
  let pos = codeOnly(POS);
  if (plantTill) {
    pos = pos.replace(/async function roundToTill[\s\S]*?\n  \}/,
      `async function roundToTill(sale, to) {
    const after = await api.post(\`/api/pos/sales/\${sale.id}/rounding\`, { to });
    setRoundingSale(null);
    loadPending();
  }`);
  }
  const till = pos.match(/async function roundToTill\([\s\S]*?\n  \}/);
  if (!till) {
    bad.push("`roundToTill` has gone or been renamed in POS.tsx, so the rule "
      + "that the till's rounding dialog shuts on the press cannot be checked");
  } else if (!/closeThenSave|useOptimistic|run\(\{/.test(till[0])) {
    bad.push("the till's rounding dialog waits for the server before it "
      + "closes. A modal is a trap while it is busy, so the whole till is "
      + "unreachable for as long as the write takes");
  }

  // ---- 3. the shortfall is asked about, whatever the claim did ----------
  let dispense = codeOnly(DISPENSE);
  if (plantRound) {
    // Put the prompt back inside the branch it was trapped in.
    dispense = dispense
      .replace(/if \(roundLimit > 0 && owed > 0\.005[\s\S]*?\n        \}\n/, "")
      .replace("} else if (owed > 0.005) {",
        "} else if (owed > 0.005) {\n          if (roundLimit > 0) { setRoundFor({ saleId: made.id, exact: owed, said: \"\" }); }");
  }
  const calls = [...dispense.matchAll(/setRoundFor\(\{/g)];
  if (calls.length !== 1) {
    bad.push(`the shortfall rounding prompt is raised ${calls.length} time(s) `
      + "in Dispense.tsx. It is one question asked in one place; more than "
      + "one is how it ended up behind a condition that was never true");
  } else {
    const at = calls[0].index;
    const trouble = dispense.indexOf("if (trouble) {");
    const cash = dispense.indexOf('before.payHow !== "aid"');
    if (trouble >= 0 && at > trouble) {
      bad.push("the shortfall rounding prompt is raised inside the chain of "
        + "toast branches, so a rejected or reversed claim never asks it - "
        + "and that is the case where the WHOLE bill is the patient's, which "
        + "is the largest unrounded figure a counter ever sees");
    }
    if (cash >= 0 && at > cash) {
      bad.push("the shortfall rounding prompt is raised after the return for "
        + "a patient who said they would pay cash. Their scheme is still "
        + "billed, so there is still a shortfall, and the till is still the "
        + "thing that has to be handed a figure it can make");
    }
  }

  // ---- 2. the patient dialog -------------------------------------------
  let patient = codeOnly(PATIENT);
  if (plantPatient) patient = patient.replace(/looked\.current/g, "null");
  if (!/looked\.current/.test(patient)) {
    bad.push("the patient form has no answer in hand when the button is "
      + "pressed, so Add Patient awaits `/api/patients/duplicates` with the "
      + "form still up and the counter waits for a round trip before "
      + "anything moves");
  }
  const save = patient.match(/async function save\([\s\S]*?\n  \}/);
  if (!save) {
    bad.push("`save` has gone or been renamed in PatientForm.tsx");
  } else if (!/shut: onClose/.test(patient)) {
    bad.push("the patient form no longer closes on the press at all");
  }
  return bad;
}

if (process.argv.includes("--plant")) {
  const checks = [
    ["plantTill", /till's rounding dialog waits for the server/],
    ["plantRound", /inside the chain of toast branches/],
    ["plantPatient", /no answer in hand when the button is/],
  ];
  let allCaught = true;
  for (const [flag, want] of checks) {
    const bad = faults({ [flag]: true });
    const caught = bad.some((b) => want.test(b));
    console.log(caught ? `ok  planted fault caught: ${flag}`
                       : `FAIL  ${flag} went unreported`);
    if (!caught) allCaught = false;
  }
  process.exit(allCaught ? 0 : 1);
}

const bad = faults();
if (!bad.length) {
  console.log("ok  the till's rounding dialog and the patient form shut on "
    + "the press, and a shortfall no drawer can make is asked about whatever "
    + "the claim did");
  process.exit(0);
}
console.log(`\nFAIL  ${bad.length} fault(s)\n`);
for (const line of bad) console.log("  " + line);
process.exit(1);
