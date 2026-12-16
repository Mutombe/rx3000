/** A label says "1 tablet", never "1 TOPICAL".
 *
 *  THE COMPLAINT, from the Chinamano counter: medicines printing INJ and
 *  labels reading "1 TOPICAL".
 *
 *  Three label paths built the quantity line themselves - the ESC/POS
 *  sticker in deviceAgent.ts, the PDF sticker in labelPdf.ts and the HTML
 *  print in print.ts - and each wrote `${quantity} ${dosage_form}`. But
 *  dosage_form is a CLASSIFICATION: Topical, Injection, Solution, Cream.
 *  Put after a number it becomes a unit that does not exist, on the sticker
 *  that goes on the box a patient carries home.
 *
 *  Two checks, because either alone passes a broken build: that the one
 *  function gives the right answers, and that no label path has gone back
 *  to building the line itself.
 */
import { readFileSync, writeFileSync, unlinkSync } from "node:fs";
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = join(HERE, "..");
const SRC = join(ROOT, "frontend", "src");
let wrong = 0;
const ok = (s) => console.log(`  OK   ${s}`);
const no = (s) => { console.log(`   X   ${s}`); wrong++; };

const probe = `
import { handedOver } from "../frontend/src/formulation.ts";
// THE LABEL SAYS "x30" NOW, AND THE RULE THIS GUARD IS ABOUT IS STRONGER.
//
// It used to require a counting noun where the thing is genuinely counted
// out - "30 tablets" - and the bare number otherwise, so that a tube of
// cream could never read "1 TOPICAL" or an ampoule "5 INJ". Asked for from
// the counter: "instead of '7 tablets' on the labels it can just be 'x7'".
//
// That answers the same danger better. A multiplier names no unit at all, so
// there is no classification to leak into one, no singular to get wrong, and
// seven characters of a narrow sticker go back to the medicine's name. The
// cases below are the same cases: what changed is that the right answer for
// every one of them is now a multiplier.
const cases: [any, string][] = [
  [{ quantity: 30, product_name: "AMOXICILLIN 500MG CAPS", dosage_form: "Capsule" }, "x30"],
  [{ quantity: 1,  product_name: "AMOXICILLIN 500MG CAPS", dosage_form: "Capsule" }, "x1"],
  [{ quantity: 30, product_name: "METFORMIN 500MG TABS",   dosage_form: "Tablet"  }, "x30"],
  [{ quantity: 1,  product_name: "METFORMIN 500MG TABS",   dosage_form: "Tablet"  }, "x1"],
  [{ quantity: 1,  product_name: "BETNOVATE CREAM 20G",    dosage_form: "Topical" }, "x1"],
  [{ quantity: 5,  product_name: "ADRENALINE 1MG/ML",      dosage_form: "Injection" }, "x5"],
  [{ quantity: 1,  product_name: "DORZOLAMIDE EYE DROPS",  dosage_form: "Drops" }, "x1"],
  [{ quantity: 2,  product_name: "PARACETAMOL SUPPOSITORIES", dosage_form: "" }, "x2"],
  [{ quantity: 1,  product_name: "CLOTRIMAZOLE PESSARIES", dosage_form: "" }, "x1"],
  [{ quantity: 0,  product_name: "ANYTHING", dosage_form: "Tablet" }, ""],
];
// THE ORIGINAL DANGER IS IN THE TABLE ITSELF. Every expected answer above is
// a bare multiplier or nothing, so a classification pasted after a number -
// "1 TOPICAL" - or a counting noun with the wrong plural - "30 Tablet" -
// fails as a wrong answer rather than needing a rule of its own. A second
// loop here would be graded by the harness below against its own sentence,
// which is how this guard briefly reported ten faults it had invented.
for (const [line, want] of cases) {
  const got = handedOver(line);
  console.log((got === want ? "PASS|" : "FAIL|") + line.product_name + "|" + got + "|" + want);
}
`;
// RUN FROM A FILE, NOT --eval. A multi-line --eval goes through a Windows
// shell, which ate it: the probe produced nothing, every behaviour check
// silently vanished, and the guard passed on three file checks while
// proving none of the ten things it claims to.
const SCRATCH = join(HERE, "_handed-over-probe.ts");
writeFileSync(SCRATCH, probe.trim(), "utf8");
let out = "";
try {
  out = execFileSync("npx", ["tsx", SCRATCH], {
    cwd: HERE, encoding: "utf8", shell: process.platform === "win32",
  });
} finally {
  try { unlinkSync(SCRATCH); } catch { /* already gone */ }
}
const verdicts = out.split("\n").filter((r) => r.includes("|"));
if (verdicts.length !== 10) {
  no(`the probe answered ${verdicts.length} of 10 cases - it did not run`);
}
for (const row of out.split("\n").filter((r) => r.includes("|"))) {
  const [verdict, who, got, want] = row.trim().split("|");
  if (verdict === "PASS") ok(`${who} -> "${got}"`);
  else no(`${who} -> "${got}", wanted "${want}"`);
}

// AND NOBODY BUILDS IT THEMSELVES AGAIN. The regex looks for a quantity and
// a dosage_form in one expression, which is the shape of the bug however it
// is spelled.
const SELF_BUILT = /\$\{[^}]*quantity[^}]*\}[^`]{0,40}\$\{[^}]*dosage_form/;
for (const file of ["deviceAgent.ts", "labelPdf.ts", "print.ts"]) {
  const text = readFileSync(join(SRC, file), "utf8");
  if (SELF_BUILT.test(text)) {
    no(`${file} builds the quantity line from dosage_form itself again`);
  } else if (!text.includes("handedOver")) {
    no(`${file} no longer asks handedOver for the quantity line`);
  } else {
    ok(`${file} asks the one function`);
  }
}

if (wrong) {
  console.log(`\nFAIL a label counts in a classification (${wrong} wrong)`);
  process.exit(1);
}
console.log("\nok   a label counts with a multiplier, and names no unit it cannot count");
