/** The dispensary says a medicine's strength once, and its form once.
 *
 *  The strength and the dosage form are their own columns, but most names
 *  in this catalogue already contain both. Printing the columns beside the
 *  name regardless gave the counter
 *
 *      AMOXICILLIN 250MG/5ML SUSP 100ML 250MG
 *      BUDESONIDE INHALER 200MCG 200MCG inhaler
 *      BREATHIN (SODIUM CHLORIDE NASAL DROPS) INJECTION
 *
 *  Measured live: 7,110 products repeat their strength that way and 2,093
 *  repeat their form. It is the line a dispenser checks a box against, and
 *  a fact said twice on it is noise exactly where noise is expensive.
 */
import { readdirSync, readFileSync, writeFileSync, unlinkSync } from "node:fs";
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
import { fullName } from "../frontend/src/formulation.ts";
const cases: [any, boolean, string][] = [
  // The three off the counter's own screen.
  [{ name: "AMOXICILLIN 250MG/5ML SUSP 100ML", strength: "250MG" }, false,
   "AMOXICILLIN 250MG/5ML SUSP 100ML"],
  [{ name: "BUDESONIDE INHALER 200MCG", strength: "200MCG", dosage_form: "inhaler" }, true,
   "BUDESONIDE INHALER 200MCG"],
  [{ name: "BREATHIN (SODIUM CHLORIDE NASAL DROPS)", dosage_form: "drops" }, true,
   "BREATHIN (SODIUM CHLORIDE NASAL DROPS)"],
  [{ name: "CASTOR OIL 100ML", strength: "100ML" }, false, "CASTOR OIL 100ML"],
  // A strength the name does NOT carry is still shown - this must not
  // become a rule that hides information.
  [{ name: "METFORMIN TABS", strength: "500MG" }, false, "METFORMIN TABS 500MG"],
  [{ name: "PANADO", strength: "500MG", dosage_form: "tablet" }, true,
   "PANADO 500MG tablet"],
  // Written two ways is still once.
  [{ name: "ASPIRIN 300 MG TABS", strength: "300MG" }, false, "ASPIRIN 300 MG TABS"],
  [{ name: "SOMETHING", strength: "", dosage_form: "" }, true, "SOMETHING"],
];
for (const [p, withForm, want] of cases) {
  const got = fullName(p, withForm);
  console.log((got === want ? "PASS|" : "FAIL|") + p.name + "|" + got + "|" + want);
}
`;
const SCRATCH = join(HERE, "_full-name-probe.ts");
writeFileSync(SCRATCH, probe.trim(), "utf8");
let out = "";
try {
  out = execFileSync("npx", ["tsx", SCRATCH], {
    cwd: HERE, encoding: "utf8", shell: process.platform === "win32",
  });
} finally {
  try { unlinkSync(SCRATCH); } catch { /* gone */ }
}
const rows = out.split("\n").filter((r) => r.includes("|"));
if (rows.length !== 8) no(`the probe answered ${rows.length} of 8 - it did not run`);
for (const row of rows) {
  const [v, who, got, want] = row.trim().split("|");
  if (v === "PASS") ok(`${who.slice(0, 38)} -> "${got}"`);
  else no(`${who.slice(0, 38)} -> "${got}", wanted "${want}"`);
}

// AND NO SCREEN BUILDS IT BY HAND, ANYWHERE.
//
// THE FIRST VERSION OF THIS GUARD NAMED TWO FILES - the two that had just
// been fixed - and passed while TEN other sites still joined a name to a
// strength themselves. The register's own cards were one of them, so a
// drug's page read "MORPHINE 10MG SR CAPS 60S 10MG" with this check
// green. A guard written around a fix tests the fix; it has to test the
// FAULT, which means sweeping every file for the shape of it rather than
// listing the places somebody remembered.
const SELF_BUILT = /`\$\{\w+\.name\}[^`]{0,30}\$\{\w+\.strength/;
const walk = (dir) => readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
  const at = join(dir, e.name);
  if (e.isDirectory()) return walk(at);
  return /\.tsx?$/.test(e.name) ? [at] : [];
});
const offenders = walk(SRC).filter((f) => !/formulation\.ts$/.test(f))
  .filter((f) => SELF_BUILT.test(readFileSync(f, "utf8")));
if (offenders.length === 0) {
  ok(`no file joins a name to a strength by hand (${walk(SRC).length} scanned)`);
} else {
  for (const f of offenders) {
    no(`${f.slice(SRC.length + 1)} builds name + strength itself`);
  }
}

// The two screens the counter meets first must actually call it.
for (const [file, must] of [["pages/Dispense.tsx", "fullName(p)"],
                            ["components/CellMedicineSearch.tsx", "fullName(p, true)"],
                            ["pages/Register.tsx", "fullName("]]) {
  const text = readFileSync(join(SRC, file), "utf8");
  if (!text.includes(must)) no(`${file} no longer asks fullName`);
  else ok(`${file} asks the one function`);
}

if (wrong) {
  console.log(`\nFAIL the counter says a medicine's strength twice (${wrong} wrong)`);
  process.exit(1);
}
console.log("\nok   the strength and the form are each said once");
