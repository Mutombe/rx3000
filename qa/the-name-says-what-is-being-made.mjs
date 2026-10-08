/** What a preparation is called settles what it is, and says so.
 *
 *  WHY THIS IS GUARDED AND NOT TRUSTED
 *
 *  The form decides the basis, and the basis decides every weight on the
 *  bench: one per cent is 1g in 100g of a cream and 1g in 100ml of a solution.
 *  A form guessed wrong is therefore not a cosmetic error, it is a wrong
 *  quantity of a drug, worked out confidently and shown as if it were checked.
 *
 *  That is the price of taking the question off the screen. It was a select the
 *  pharmacist answered; it is now a reading of what they typed, which is
 *  better for them and far less forgiving of us.
 *
 *  THE CASE THAT MATTERS MOST
 *
 *  "Eye drops" contains "drops". Match the shorter name first and the form is
 *  right and the route is wrong -- and the route is the half that decides
 *  whether a counter may make it at all, because an eye demands sterile and a
 *  counter cannot do sterile. Getting that backwards would let a bench make up
 *  something for an eye and say nothing.
 *
 *  WHAT THIS CHECKS, against the real combination table served by the API
 *  rather than a list typed into this file:
 *
 *    * the pairs beat their own halves -- eye drops over drops, dusting powder
 *      over powder, eye ointment over ointment;
 *    * a plain form word is read, and lands on that form's usual route;
 *    * a form word inside a longer word is not read at all;
 *    * the vehicle answers when the title does not;
 *    * nothing is invented from a name that names nothing;
 *    * and every form in the table is reachable by writing its own name, or
 *      there is a form a pharmacist can type and we will not recognise.
 *
 *  Run: node qa/the-name-says-what-is-being-made.mjs [--plant]
 */
import { readFileSync, writeFileSync, mkdtempSync } from "node:fs";
import { execFileSync } from "node:child_process";
import { tmpdir } from "node:os";
import { join, dirname } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const root = join(here, "..");
const plant = process.argv.includes("--plant");

// ---- the real table, from the service that owns it ------------------
const combinations = JSON.parse(execFileSync("python", ["-c", [
  "import sys, json",
  "sys.path.insert(0, r'" + join(root, "backend") + "')",
  "from app.services import preparations",
  "print(json.dumps(preparations.combinations()))",
].join("\n")], { encoding: "utf8" }));

// ---- the real module, types stripped -------------------------------
const esbuild = await import(pathToFileURL(
  join(root, "frontend", "node_modules", "esbuild", "lib", "main.js")).href);
let source = readFileSync(
  join(root, "frontend", "src", "preparationName.ts"), "utf8");
if (plant) {
  // THE FAULT AS IT WOULD ARRIVE: the obvious ordering, which is whatever
  // order the table came in, so a pair loses to its own half.
  const needle = "return [...combinations].sort((a, b) => b.called.length - a.called.length";
  if (!source.includes(needle)) {
    console.log("FAIL  the ordering is not where this guard expects it, so the "
      + "plant would prove nothing");
    process.exit(1);
  }
  source = source.replace(needle, "return [...combinations].sort((a, b) => 0 * (a.called.length - b.called.length)");
}
const out = await esbuild.transform(source, { loader: "ts", target: "es2022" });
const dir = mkdtempSync(join(tmpdir(), "prepname-"));
const file = join(dir, "preparationName.mjs");
writeFileSync(file, out.code);
const { guessPreparation, because, settles } =
  await import(pathToFileURL(file).href);

const faults = [];
const guess = (name, vehicle = "") =>
  guessPreparation(name, combinations, vehicle);

// ---- the pairs beat their halves -----------------------------------
for (const [name, form, route] of [
  ["Chloramphenicol eye drops", "drops", "ophthalmic"],
  ["Sofradex ear drops", "drops", "aural"],
  ["Betnovate eye ointment", "ointment", "ophthalmic"],
  ["Zinc dusting powder", "dusting powder", "topical"],
  ["Clotrimazole vaginal cream", "cream", "vaginal"],
]) {
  const got = guess(name);
  if (!got) {
    faults.push(`"${name}" was read as nothing at all`);
  } else if (got.is.form !== form || got.is.route !== route) {
    faults.push(`"${name}" was read as ${got.is.form} going ${got.is.route}, `
      + `where it is a ${form} going ${route}. The route is the half that `
      + `decides whether a counter may make it: an eye demands sterile and a `
      + `counter cannot do sterile`);
  }
}

// ---- a plain form word, on that form's usual route -----------------
for (const [name, form] of [
  ["Calamine lotion", "lotion"],
  ["Hydrocortisone 1% cream", "cream"],
  ["Magnesium trisilicate mixture", "mixture"],
  ["Simple linctus syrup", "syrup"],
  ["Menthol and eucalyptus inhalation", "inhalation"],
]) {
  const got = guess(name);
  if (!got || got.is.form !== form) {
    faults.push(`"${name}" was read as ${got ? got.is.form : "nothing"}, `
      + `where the name plainly says ${form}`);
  }
}

// ---- a form word inside a longer word is not a form ----------------
for (const name of ["Creamy vanishing base", "Sprayed-on dressing"]) {
  const got = guess(name);
  if (got) {
    faults.push(`"${name}" was read as a ${got.is.form} on the strength of `
      + `${because(got)}. A form word inside a longer word is a spelling `
      + `accident, not a categorisation`);
  }
}

// ---- the vehicle answers when the title does not -------------------
const byVehicle = guess("Hydrocortisone 1%", "Aqueous Cream BP");
if (!byVehicle || byVehicle.is.form !== "cream") {
  faults.push(`a preparation whose title says nothing and whose vehicle is `
    + `"Aqueous Cream BP" was read as `
    + `${byVehicle ? byVehicle.is.form : "nothing"}. The ingredient making the `
    + `rest up is the vehicle, and the vehicle is named for the form`);
} else if (byVehicle.where !== "the vehicle") {
  faults.push(`the vehicle settled it and the screen would say the name did, `
    + `which is an assumption pointing at the wrong words`);
}
// and the title still wins over the vehicle
const titleWins = guess("Hydrocortisone ointment", "Aqueous Cream BP");
if (!titleWins || titleWins.is.form !== "ointment") {
  faults.push(`"Hydrocortisone ointment" in a cream base was read as `
    + `${titleWins ? titleWins.is.form : "nothing"}. What somebody typed beats `
    + `what we inferred`);
}

// ---- nothing is invented -------------------------------------------
for (const name of ["", "Hydrocortisone 1%", "Mrs Moyo's prescription"]) {
  if (guess(name)) {
    faults.push(`"${name}" names no form and was categorised anyway. A wrong `
      + `assumption shown confidently is worse than an empty field`);
  }
}

// ---- a name that stops naming a form clears what was read ----------
//
// THE FAULT THIS WAS ADDED AFTER, found by typing into the real dialog.
// Entering "Betnovate eye ointment" and then clearing it back to
// "Hydrocortisone 1%" left the heading reading "ophthalmic ointment" against
// a preparation whose name no longer said anything -- a categorisation
// belonging to the previous thing, shown as though it belonged to this one,
// and deciding every weight underneath it.
{
  const was = settles(guess("Betnovate eye ointment"));
  if (was.form !== "ointment" || was.basis !== "w/w") {
    faults.push(`a read name settles nothing: got `
      + `${JSON.stringify(was)}`);
  }
  const now = settles(guess("Hydrocortisone 1%"));
  if (now.form || now.route || now.basis) {
    faults.push(`a name that names no form still settles `
      + `${JSON.stringify(now)}. Nothing read has to mean nothing known, or `
      + `the previous preparation's category decides this one's weights`);
  }
}

// ---- every form is reachable by its own name -----------------------
const forms = [...new Set(combinations.map((c) => c.form))];
for (const form of forms) {
  const got = guess(`Something ${form}`);
  if (!got || got.is.form !== form) {
    faults.push(`a preparation written as "${form}" is read as `
      + `${got ? got.is.form : "nothing"}. That is a form a pharmacist can `
      + `type and this will not recognise, so they would have to correct it `
      + `every time`);
  }
}

if (plant) {
  if (faults.length) {
    console.log("ok  planted fault caught: the combinations tried in table "
      + "order, so a pair loses to its own half and eye drops are read as "
      + "oral drops");
    process.exit(0);
  }
  console.log("FAIL  a pair losing to its own half went unreported");
  process.exit(1);
}

if (!faults.length) {
  console.log(`ok  all ${forms.length} forms are read from a name, the pairs `
    + `beat their halves, the vehicle answers when the title does not, and a `
    + `name that names nothing is left alone`);
  process.exit(0);
}

console.log(`\nFAIL  ${faults.length} fault(s) in reading what is being made\n`);
for (const f of faults) console.log("  " + f);
process.exit(1);
