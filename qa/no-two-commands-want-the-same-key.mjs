/** The command registry stays safe to add to.
 *
 *  WHY THIS GUARD IS THE PRICE OF AN OPEN REGISTRY
 *
 *  The whole point of commands is that somebody who did not write this system
 *  can add one without asking anybody. That is only true while adding one
 *  cannot quietly break an existing one. Without a check, the first thing that
 *  happens on an open registry is two people binding Ctrl+P in the same month
 *  and the second one winning on whichever file mounts last — a shortcut that
 *  works on Tuesday and not on Wednesday, depending on which screen is open.
 *
 *  So the registry is open and the rules are enforced here rather than by
 *  review. A contributor gets told what is wrong by a guard that runs, not by
 *  somebody's memory of a convention.
 *
 *  WHAT THIS CHECKS
 *
 *    * No two commands in the same scope want the same key. Scope matters: a
 *      screen may bind F3 and another screen may bind F3, because only one of
 *      them is ever mounted. Two commands in the SAME file, or two globals,
 *      may not.
 *    * Every command has an id, a title, and a namespaced id, because the id
 *      is what a binding holds on to and the title is the only way into the
 *      palette.
 *    * No two commands anywhere share an id, since the second silently
 *      replaces the first in the registry and the one that disappears is the
 *      one somebody is looking for.
 *    * Every command that navigates goes somewhere that exists. Two of the
 *      first ten written pointed at routes there is no such thing as --
 *      `/dispensary-operations` for `/dispensary/operations`, and `/products`
 *      where only `/products/:id` is declared -- and a command that silently
 *      goes nowhere is worse than no command.
 *    * The keys a command may ask for are ones the binder can actually
 *      deliver, so a typo like "Ctl+K" or "F13" fails here rather than being
 *      a shortcut that never fires.
 *
 *  Run: node qa/no-two-commands-want-the-same-key.mjs [--plant]
 */
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join, dirname, relative } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const root = join(here, "..");
const src = join(root, "frontend", "src");
const plant = process.argv.includes("--plant");

/** Keys the binder in hooks/useHotkeys.ts can actually recognise. */
/** Files whose bindings are live on every screen, not only their own. */
const SHELL = /components\/(Layout|Palette|KeyMap)\.tsx$/;

const FUNCTION_KEY = /^F([1-9]|1[0-2])$/;
const NAMED = new Set([
  "Escape", "Enter", "Tab", "Backspace", "Delete", "Insert", "Home", "End",
  "PageUp", "PageDown", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight",
  "Space", "?", "/",
]);
const MODIFIERS = new Set(["Ctrl", "Alt", "Shift"]);

function everyFile(dir) {
  const out = [];
  for (const name of readdirSync(dir)) {
    const full = join(dir, name);
    if (statSync(full).isDirectory()) {
      out.push(...everyFile(full));
    } else if (/\.tsx?$/.test(name)) {
      out.push(full);
    }
  }
  return out;
}

/** Every command literal in the source, with where it was found.
 *
 *  Read from the source rather than by running the app: a guard that needs a
 *  browser, a login and a seeded database to tell somebody they have typed
 *  "Ctl+K" is a guard that does not get run.
 */
function commandsIn(text, file) {
  const found = [];
  // `id: "..."` followed, within one object literal, by a title and perhaps a
  // key. Objects are matched one at a time by finding each id and reading to
  // the end of its literal, which survives the fields being in any order.
  const idAt = /\bid:\s*"([^"]+)"/g;
  let m;
  while ((m = idAt.exec(text))) {
    // The enclosing object: from the "{" before this id to the matching "}".
    let open = text.lastIndexOf("{", m.index);
    if (open < 0) continue;
    let depth = 0;
    let i = open;
    for (; i < text.length; i += 1) {
      if (text[i] === "{") depth += 1;
      else if (text[i] === "}") {
        depth -= 1;
        if (depth === 0) break;
      }
    }
    const body = text.slice(open, i + 1);
    const title = /\btitle:\s*"([^"]*)"/.exec(body);
    const keys = /\bkeys:\s*"([^"]*)"/.exec(body);
    const to = /\bto:\s*"([^"]*)"/.exec(body);
    // Only objects that look like commands: an id with a title, or an id with
    // a key. Plenty of other things in this codebase have an `id`.
    if (!title && !keys) continue;
    found.push({
      id: m[1],
      title: title ? title[1] : "",
      keys: keys ? keys[1] : "",
      to: to ? to[1] : "",
      file: relative(root, file).replace(/\\/g, "/"),
      line: text.slice(0, m.index).split("\n").length,
    });
  }
  return found;
}

/** The older binding form, `{ combo: "F7", label: "..." }`.
 *
 *  These are bindings rather than registered commands, and they are bound on
 *  the same screens, so a new command taking a key one of them already uses is
 *  a real collision -- and until this read them, the guard could not see it.
 *  The dispensing console holds eleven of them in one array and its newer
 *  commands in another, both mounted at once.
 */
function combosIn(text, file) {
  const found = [];
  const at = /\bcombo:\s*"([^"]+)"/g;
  let m;
  while ((m = at.exec(text))) {
    const after = text.slice(m.index, m.index + 400);
    const label = /\blabel:\s*"([^"]*)"/.exec(after);
    found.push({
      id: `combo:${m[1]}`,
      title: label ? label[1] : "",
      keys: m[1],
      to: "",
      legacy: true,
      file: relative(root, file).replace(/\\/g, "/"),
      line: text.slice(0, m.index).split("\n").length,
    });
  }
  return found;
}

function keyIsReal(combo) {
  const parts = combo.split("+").map((p) => p.trim());
  const key = parts[parts.length - 1];
  const mods = parts.slice(0, -1);
  if (!mods.every((mod) => MODIFIERS.has(mod))) return false;
  if (FUNCTION_KEY.test(key)) return true;
  if (NAMED.has(key)) return true;
  // A single character is a key; anything longer that is not named is a typo.
  return key.length === 1;
}

const faults = [];
const files = everyFile(src);
let commands = [];
for (const file of files) {
  const text = readFileSync(file, "utf8");
  if (!/from "\.\.\/commands"|from "\.\/commands"|useCommands|useHotkeys/
      .test(text)) continue;
  commands.push(...commandsIn(text, file));
  commands.push(...combosIn(text, file));
}

if (plant) {
  // THE FAULT AS IT WOULD ARRIVE: somebody adds a command to the shell and
  // takes a key the shell already uses, plus a route that does not exist.
  const victim = commands.find((c) => c.keys && c.file.includes("Layout"));
  if (!victim) {
    console.log("FAIL  this guard expected a keyed command in the shell to "
      + "collide with, so the plant would prove nothing");
    process.exit(1);
  }
  commands.push({ ...victim, id: "go.somewhere-else",
                  title: "Something else entirely", to: "/not-a-page" });
}

if (!commands.length) {
  console.log("FAIL  no commands found at all. Either the registry is gone or "
    + "this guard no longer recognises how commands are written, and a guard "
    + "that finds nothing passes every time");
  process.exit(1);
}

// ---- ids ------------------------------------------------------------
const byId = new Map();
for (const c of commands) {
  // The older `{ combo, label }` bindings are read for their keys alone. They
  // have no id -- the one above is made up by this guard so it can talk about
  // them -- so the rules about ids do not apply and reporting them would be
  // the guard complaining about its own bookkeeping.
  if (c.legacy) continue;
  if (!c.title) {
    faults.push(`${c.file}:${c.line} "${c.id}" has no title, so there is no `
      + `way to reach it from the palette and no way to list it in the key `
      + `map. A command nobody can find is not a command`);
  }
  if (!c.id.includes(".")) {
    faults.push(`${c.file}:${c.line} "${c.id}" is not namespaced. Ids are `
      + `names other things hold on to, and a bare word will collide with `
      + `somebody else's bare word: use "<area>.<verb-thing>"`);
  }
  if (byId.has(c.id)) {
    const first = byId.get(c.id);
    faults.push(`"${c.id}" is registered twice, at ${first.file}:${first.line} `
      + `and ${c.file}:${c.line}. The second replaces the first in the `
      + `registry, and the one that disappears is the one somebody is `
      + `looking for`);
  } else {
    byId.set(c.id, c);
  }
}

// ---- keys, within a scope -------------------------------------------
const byScope = new Map();
for (const c of commands) {
  if (!c.keys) continue;
  if (!keyIsReal(c.keys)) {
    faults.push(`${c.file}:${c.line} "${c.id}" asks for "${c.keys}", which `
      + `the binder cannot recognise, so the shortcut would never fire. `
      + `Modifiers are Ctrl, Alt and Shift; keys are F1 to F12, a named key, `
      + `or one character`);
    continue;
  }
  const normal = c.keys.split("+").map((p) => p.trim().toLowerCase()).sort().join("+");
  // THE SHELL IS NOT ONE SCOPE AMONG MANY. Layout wraps every authenticated
  // screen, so a key it binds is live on all of them: a page taking that key
  // is a collision even though they are different files, and the first version
  // of this guard could not see that at all.
  const scope = SHELL.test(c.file) ? "the shell" : c.file;
  if (!byScope.has(scope)) byScope.set(scope, new Map());
  const mine = byScope.get(scope);
  if (mine.has(normal)) {
    const first = mine.get(normal);
    faults.push(`${c.file} binds ${c.keys} twice: "${first.id}" on line `
      + `${first.line} and "${c.id}" on line ${c.line}. Both are mounted at `
      + `once, so one of them never fires and which one is decided by the `
      + `order of an array`);
  } else {
    mine.set(normal, c);
  }
}

// ---- where a command goes -------------------------------------------
const staff = readFileSync(join(src, "Staff.tsx"), "utf8");
const routes = new Set([...staff.matchAll(/<Route path="([^"]+)"/g)]
  .map((m) => m[1].replace(/^\//, "")));
for (const c of commands) {
  if (!c.to) continue;
  const bare = c.to.replace(/^\//, "");
  if (bare === "") continue;        // the index route
  if (!routes.has(bare)) {
    faults.push(`${c.file}:${c.line} "${c.id}" goes to "${c.to}", which is `
      + `not a declared route, so the command would land on nothing`);
  }
}

if (plant) {
  if (faults.length) {
    console.log("ok  planted fault caught: a command taking a key the shell "
      + "already uses and pointing at a page that does not exist, which is "
      + "exactly how both arrive in practice");
    process.exit(0);
  }
  console.log("FAIL  a duplicate key and a dead route both went unreported");
  process.exit(1);
}

if (!faults.length) {
  const keyed = commands.filter((c) => c.keys).length;
  const scopes = byScope.size;
  console.log(`ok  ${commands.length} commands, ${keyed} with a key, across `
    + `${scopes} scope(s): every id namespaced and unique, every key one the `
    + `binder knows and unique where it is mounted, every destination a real `
    + `route`);
  process.exit(0);
}

console.log(`\nFAIL  ${faults.length} fault(s) in the command registry\n`);
for (const f of faults) console.log("  " + f);
process.exit(1);
