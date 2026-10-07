/** Escape takes back one step, and never more than one.
 *
 *  WHY THIS IS GUARDED RATHER THAN TRUSTED
 *
 *  The whole value of Escape is that it is safe to press. A dispenser learns in
 *  a week that it closes whatever is in front of them, and from then on they
 *  press it without looking. Every fault in it is therefore a fault somebody
 *  walks into at speed, with a script half captured.
 *
 *  THE FAULT THIS WAS WRITTEN AFTER
 *
 *  With a medicine search part typed and its list showing, Escape left the
 *  screen. The list is not a dialog, has no backdrop, and did not announce
 *  itself as expanded, so the last rule — step back a screen — was the one that
 *  matched. Four fields of a script would have gone to a keystroke pressed to
 *  close a drop-down. A field being typed into now keeps the screen.
 *
 *  WHAT THIS CHECKS, on a page that stands in for the real ones so the guard
 *  does not need a server, a login or a build:
 *
 *    * two dialogs open, one press, one closed — never both;
 *    * one dialog open, one press, nothing left;
 *    * a field being typed into keeps the screen and only loses focus;
 *    * nothing open and nothing focused steps back a screen;
 *    * and a keystroke another component has already answered is left alone.
 *
 *  Run: node qa/escape-takes-back-one-step.mjs [--plant]
 */
import { chromium } from "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core/index.mjs";
import { readFileSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const root = join(here, "..");
const plant = process.argv.includes("--plant");
const NEWLINE = String.fromCharCode(10);

const SHELL = "C:/Users/PC/AppData/Local/ms-playwright/chromium_headless_shell-1228/"
  + "chrome-headless-shell-win64/chrome-headless-shell.exe";

/** The real module, compiled the way the application compiles it.
 *
 *  Through esbuild rather than a regular expression. The first attempt stripped
 *  the types by hand, left three signatures behind, and the browser took a file
 *  that defined nothing — a guard that passes because its subject never loaded
 *  is worse than no guard.
 */
async function theModule() {
  const esbuild = await import(
    pathToFileURL(join(root, "frontend", "node_modules", "esbuild",
                       "lib", "main.js")).href);
  let src = readFileSync(join(root, "frontend", "src", "escape.ts"), "utf8");
  if (plant) {
    // THE FAULT AS IT WAS: no protection for a field being typed into, so
    // the step-back rule catches a keystroke meant for a drop-down.
    // Planted in the source rather than the compiled output, whose
    // indentation this file cannot predict: the first attempt cut the
    // wrong amount and the page took a script that defined nothing.
    const rows = src.split(NEWLINE);
    const at = rows.findIndex((r) => r.includes('if (isTyping())'));
    if (at < 0) {
      throw new Error('the typing check is not where this guard expects '
        + 'it, so the plant would prove nothing');
    }
    let shut = at;
    while (shut < rows.length && rows[shut].trim() !== '}') shut += 1;
    rows.splice(at, shut - at + 1);
    src = rows.join(NEWLINE);
  }
  // Types stripped and nothing else. An iife format would wrap the
  // declarations in a closure, and then the page cannot reach them, which
  // is what "watchEscape is not defined" meant the first time round.
  const out = await esbuild.transform(src, {
    loader: "ts", target: "es2020",
  });
  const code = out.code.replace(/^export /gm, "");
  // The module's exports have to be reachable from the page.
  return code + "\nwindow.watchEscape = watchEscape;"
              + "\nwindow.holdEscape = holdEscape;";
}

/** A page with the shapes the real screens use and nothing else. */
const PAGE = `<!doctype html><html><body>
  <div id="app">
    <input id="field" />
    <button id="plain">plain</button>
  </div>
  <script>window.__steps = 0;</script>
</body></html>`;

async function main() {
  const b = await chromium.launch({ executablePath: SHELL });
  const p = await b.newPage();
  await p.setContent(PAGE);
  await p.addScriptTag({ content: await theModule() });
  await p.evaluate(() => {
    window.__back = () => { window.__steps += 1; };
    // history.length is 1 on a fresh about:blank, and rule 5 asks for more
    // than one. Reported rather than faked around.
    Object.defineProperty(window.history, "length", { value: 5 });
    window.__stop = watchEscape(window.__back);
    window.openDialog = (name) => {
      const el = document.createElement("div");
      el.className = "modal-backdrop";
      el.dataset.name = name;
      el.addEventListener("click", () => el.remove());
      const inner = document.createElement("div");
      inner.className = "modal";
      inner.addEventListener("click", (e) => e.stopPropagation());
      el.appendChild(inner);
      document.body.appendChild(el);
    };
  });

  const faults = [];
  const open = () => p.evaluate(() =>
    [...document.querySelectorAll(".modal-backdrop")].map((e) => e.dataset.name));
  const steps = () => p.evaluate(() => window.__steps);

  // ---- two dialogs, one press -------------------------------------
  await p.evaluate(() => { window.openDialog("under"); window.openDialog("over"); });
  await p.keyboard.press("Escape");
  let left = await open();
  if (left.length !== 1 || left[0] !== "under") {
    faults.push(`two dialogs open and one press left [${left}]. Escape has to `
      + `close the one in front and not the one behind it as well: somebody `
      + `three dialogs deep wants out of the one they are looking at`);
  }

  // ---- and the second press clears the rest ------------------------
  await p.keyboard.press("Escape");
  left = await open();
  if (left.length !== 0) {
    faults.push(`a second press left [${left}] still open`);
  }
  if (await steps() !== 0) {
    faults.push("closing dialogs also stepped back a screen, so one press "
      + "did two things");
  }

  // ---- a field being typed into keeps the screen -------------------
  await p.focus("#field");
  await p.type("#field", "Amox");
  await p.keyboard.press("Escape");
  const focused = await p.evaluate(() => document.activeElement.id);
  if (await steps() !== 0) {
    faults.push("Escape in a half-typed field left the screen. A dispenser "
      + "four fields into a script would lose all four to a keystroke they "
      + "pressed to close a drop-down");
  }
  if (focused === "field") {
    faults.push("Escape in a field did nothing at all, so it is not a step "
      + "back from anything");
  }
  const kept = await p.inputValue("#field");
  if (kept !== "Amox") {
    faults.push(`Escape in a field changed what was typed to "${kept}". It is `
      + `a way out, not an undo`);
  }

  // ---- nothing open, nothing focused: a screen back ---------------
  await p.evaluate(() => document.activeElement.blur());
  await p.keyboard.press("Escape");
  if (await steps() !== 1) {
    faults.push(`with nothing open and nothing focused, Escape stepped back `
      + `${await steps()} times instead of once`);
  }

  // ---- a keystroke somebody else answered is left alone -----------
  await p.evaluate(() => {
    window.__steps = 0;
    window.__answer = (e) => { if (e.key === "Escape") e.preventDefault(); };
    window.addEventListener("keydown", window.__answer, true);
  });
  await p.keyboard.press("Escape");
  if (await steps() !== 0) {
    faults.push("a keystroke another component had already answered was acted "
      + "on again, which closes two things on one press");
  }

  await b.close();

  if (plant) {
    if (faults.length) {
      console.log("ok  planted fault caught: Escape in a half-typed field left "
        + "the screen, which is the one way this key can lose somebody's work");
      return 0;
    }
    console.log("FAIL  a typed field losing the screen went unreported");
    return 1;
  }
  if (!faults.length) {
    console.log("ok  Escape closes the dialog in front and only that one, "
      + "keeps the screen while a field is being typed into, and steps back "
      + "once when nothing is open");
    return 0;
  }
  console.log(`\nFAIL  ${faults.length} fault(s) in what Escape does\n`);
  for (const f of faults) console.log("  " + f);
  return 1;
}

process.exit(await main());
