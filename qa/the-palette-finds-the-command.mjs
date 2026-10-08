/** Typing part of a command's name finds it.
 *
 *  WHY THE SEARCH IS THE PART WORTH GUARDING
 *
 *  The registry's promise is that a command needs no key, because anybody can
 *  find it by typing what they want. If the matching is poor that promise is
 *  void: a dispenser types "add med", gets nothing, and goes back to the
 *  mouse, and the next person to add a feature goes back to arguing over
 *  function keys. Everything else about the registry rests on this working.
 *
 *  WHAT IT HAS TO GET RIGHT
 *
 *    * Words in any order. Somebody hunting for a command does not know which
 *      word we put first, so "add medicine" and "medicine add" must both find
 *      it.
 *    * Part of a word. "med" finds "medicine", because nobody finishes typing.
 *    * The best answer at the top. Typing "rep" must offer Repeats before
 *      "Dispense a repeat" -- the first row is the one Enter runs, so the
 *      order is not cosmetic, it decides what happens.
 *    * Commands that cannot run are still found, and still ranked below the
 *      ones that can. Somebody searching for "finish" on an empty script needs
 *      to find it and read why it is unavailable, not conclude the system
 *      cannot do it.
 *    * Gestures stay out. Escape and the palette's own key are not things
 *      anybody looks up by name.
 *    * A screen's commands leave the registry when the screen does, or the
 *      palette offers to do things to a screen nobody is on.
 *
 *  Run: node qa/the-palette-finds-the-command.mjs [--plant]
 */
import { readFileSync, writeFileSync, mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, dirname } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const root = join(here, "..");
const plant = process.argv.includes("--plant");

const esbuild = await import(pathToFileURL(
  join(root, "frontend", "node_modules", "esbuild", "lib", "main.js")).href);

/** The real module, types stripped and nothing else.
 *
 *  Through esbuild rather than a regular expression. A hand-written strip left
 *  three signatures behind once already in this repository and the result was
 *  a guard whose subject never loaded -- which passes, every time, while
 *  checking nothing.
 */
let source = readFileSync(join(root, "frontend", "src", "commands.ts"), "utf8");
if (plant) {
  // THE FAULT AS IT WOULD ARRIVE: matching the whole query as one string
  // instead of word by word, which is the obvious way to write it and breaks
  // the moment somebody types the words in the order they think of them.
  const needle = "if (!words.every((w) => haystack.includes(w))) continue;";
  if (!source.includes(needle)) {
    console.log("FAIL  the matching rule is not where this guard expects it, "
      + "so the plant would prove nothing");
    process.exit(1);
  }
  source = source.replace(needle,
    "if (!haystack.includes(words.join(' '))) continue;");
}
const out = await esbuild.transform(source, { loader: "ts", target: "es2022" });
const dir = mkdtempSync(join(tmpdir(), "commands-"));
const file = join(dir, "commands.mjs");
writeFileSync(file, out.code);
const { register, search, all, available, normalise } =
  await import(pathToFileURL(file).href);

const faults = [];
const ran = [];

const screen = register([
  { id: "dispense.add-medicine", title: "Add medicine", group: "Capture",
    keys: "F3", run: () => ran.push("add") },
  { id: "dispense.finish", title: "Finish and dispense", group: "Finish",
    keys: "F12", when: () => false, because: "no patient on the script yet",
    run: () => ran.push("finish") },
  { id: "dispense.escape", title: "Close", keys: "Escape", hidden: true,
    run: () => ran.push("escape") },
  { id: "go.repeats", title: "Repeats due", group: "Dispensing",
    run: () => ran.push("repeats") },
  { id: "dispense.repeat", title: "Dispense a repeat", group: "Capture",
    run: () => ran.push("one-repeat") },
]);

const titles = (q) => search(q).map((c) => c.title);

// ---- words in any order, and part of a word ------------------------
for (const query of ["add medicine", "medicine add", "add med", "med add"]) {
  if (!titles(query).includes("Add medicine")) {
    faults.push(`"${query}" does not find "Add medicine". Somebody hunting for `
      + `a command does not know which word we put first, and does not finish `
      + `typing either`);
  }
}

// ---- the best answer first -----------------------------------------
const rep = titles("rep");
if (rep[0] !== "Repeats due") {
  faults.push(`"rep" offers "${rep[0]}" first, where "Repeats due" is the `
    + `closer match. The first row is the one Enter runs, so this is not a `
    + `matter of presentation`);
}

// ---- unavailable is found, and ranked below available --------------
const finish = search("finish");
if (!finish.length) {
  faults.push("\"finish\" finds nothing while a Finish command is registered "
    + "and merely unavailable. Somebody with an empty script would conclude "
    + "the system cannot do it");
} else {
  const found = finish.find((c) => c.id === "dispense.finish");
  if (found && available(found)) {
    faults.push("a command whose `when` returns false reports itself as "
      + "available, so the palette would run it");
  }
  if (found && !found.because) {
    faults.push("an unavailable command carries no reason, so the palette can "
      + "only dim it and say nothing, which is a dead end");
  }
}
const everything = search("");
const offAbove = everything.findIndex((c) => !available(c));
const onBelow = everything.map((c) => available(c)).lastIndexOf(true);
if (offAbove !== -1 && onBelow > offAbove) {
  faults.push("an unavailable command is listed above an available one with "
    + "nothing typed, so the first row is one that cannot be run");
}

// ---- gestures stay out of the list ---------------------------------
if (titles("close").includes("Close")) {
  faults.push("a hidden gesture is offered in the palette. Escape is not "
    + "something anybody looks up by name and reads as noise beside things "
    + "somebody might actually want to do");
}

// ---- a key is a key however it is spelt ----------------------------
if (normalise("Ctrl+K") !== normalise("ctrl+k")) {
  faults.push("the same key spelt two ways does not compare equal, so the "
    + "collision check can be walked around by changing the capitals");
}

// ---- and the screen's commands leave with the screen ---------------
const beforeCount = all().length;
screen();
const afterCount = all().length;
if (afterCount !== beforeCount - 5) {
  faults.push(`unregistering left ${afterCount} of ${beforeCount} commands `
    + `behind. The palette would offer to act on a screen nobody is on`);
}

if (plant) {
  if (faults.length) {
    console.log("ok  planted fault caught: matching the query as one string, "
      + "so the words have to be typed in our order and not the reader's");
    process.exit(0);
  }
  console.log("FAIL  whole-string matching went unreported");
  process.exit(1);
}

if (!faults.length) {
  console.log("ok  a command is found by part of its name in any word order, "
    + "the closest match is offered first, an unavailable one is still found "
    + "and says why, and a screen's commands leave with the screen");
  process.exit(0);
}

console.log(`\nFAIL  ${faults.length} fault(s) in finding a command\n`);
for (const f of faults) console.log("  " + f);
process.exit(1);
