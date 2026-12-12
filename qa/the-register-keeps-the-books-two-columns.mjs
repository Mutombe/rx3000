/** The register shows received and supplied apart, on screen AND in the export.
 *
 *  The paper DD register is headed "Amount received" and "Amount
 *  supplied". They are never the same column: one signed figure asks a
 *  reader to work out which of the two it is from the sign in front of it,
 *  every line, down a page, and a minus sign is the easiest thing on a
 *  form to miss.
 *
 *  BOTH HALVES, because this page has already been fixed on the screen and
 *  not in the file once before. Its own note says so: the badge was
 *  corrected and the export was not, so the register an inspector was
 *  handed said "5" where the law says PP10. The artefact is the thing that
 *  leaves the building.
 *
 *  And one vocabulary: a register that writes "dispense" and "dispensed"
 *  for one act colours only half of them, because the badge compares
 *  against one spelling.
 */
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const PAGE = readFileSync(join(ROOT, "frontend/src/pages/Register.tsx"), "utf8");
const CSS = readFileSync(join(ROOT, "frontend/src/styles.css"), "utf8");
const SEED = readFileSync(join(ROOT, "backend/app/realseed.py"), "utf8");
let wrong = 0;
const ok = (s) => console.log(`  OK   ${s}`);
const no = (s) => { console.log(`   X   ${s}`); wrong++; };

// 1. The screen has both columns.
for (const word of ["Received", "Supplied"]) {
  if (new RegExp(`<Th[^>]*>${word}</Th>`).test(PAGE)) ok(`the table heads a ${word} column`);
  else no(`the table has no ${word} column`);
}
// 2. And they are separated by DIRECTION, not printed as one signed figure.
if (/quantity_delta > 0 \? e\.quantity_delta : ""/.test(PAGE)
    && /quantity_delta < 0 \? -e\.quantity_delta : ""/.test(PAGE)) {
  ok("each cell carries only its own direction, and is empty otherwise");
} else {
  no("the two cells do not split on the direction of the movement");
}
if (/\{e\.quantity_delta > 0 \? `\+\$\{e\.quantity_delta\}` : e\.quantity_delta\}/.test(PAGE)) {
  no("a single signed quantity cell is still rendered");
}
// 3. The export carries the same two columns.
const exportHas = (w) => new RegExp(`header: "${w}"`).test(PAGE);
if (exportHas("Received") && exportHas("Supplied")) {
  ok("the EXPORT carries both columns - the artefact, not just the screen");
} else {
  no("the export still writes one Qty column; the file an inspector is handed is the artefact");
}
if (exportHas("Qty")) no("the export still has a signed Qty column beside them");
// 4. A received line is marked, not merely computable.
if (/className=\{e\.quantity_delta > 0 \? "reg-in" : ""\}/.test(PAGE)) ok("a received row is marked");
else no("a received row is no longer marked");
if (/\.reg-table tr\.reg-in > td/.test(CSS)) ok("and the mark has a colour");
else no("reg-in has no style, so the mark is invisible");
// 5. The table was widened for the extra column.
const m = CSS.match(/table\.reg-table\s*\{\s*min-width:\s*([\d.]+)rem/);
if (m && parseFloat(m[1]) >= 81) ok(`the table reserves room for it (${m[1]}rem)`);
else no(`min-width is ${m ? m[1] + "rem" : "unset"}; the extra column squeezes a name`);
// 6. One word for one act.
if (/entry_type="dispensed"/.test(SEED)) no("realseed still writes 'dispensed' beside the live 'dispense'");
else ok("the seed writes the same word the live path writes");

if (wrong) {
  console.log(`\nFAIL the register does not keep the book's two columns (${wrong} wrong)`);
  process.exit(1);
}
console.log("\nok   received and supplied are two columns, on screen and in the file");
