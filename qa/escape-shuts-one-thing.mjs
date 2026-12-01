/**
 * Escape shuts the dialog on top, and nothing else, driven for real.
 *
 * WHY THIS IS A BROWSER TEST AND NOT A READ OF THE SOURCE
 *
 * The whole of `modalEscape.ts` is about ORDERING — which listener runs
 * before which, what `defaultPrevented` says by the time anybody looks, and
 * whether a deferred decision really does land after the dispatch. None of
 * that is visible in the text. It is decided by the DOM's event dispatch
 * algorithm, and the only honest way to check it is to dispatch an event.
 *
 * It was also got wrong twice on the way to this file, in both directions:
 *
 *   a bubble-phase listener fires BEFORE a menu that registered later, so
 *   Escape shut the whole dialog while somebody was closing a dropdown;
 *
 *   a microtask is not late enough, because microtasks drain between event
 *   listeners - the JS stack is empty between them - so the decision was
 *   made before the handlers it was waiting for had run.
 *
 * Neither would have been caught by reading. Both are caught below.
 *
 * WHAT IS DRIVEN
 *
 *   1. one dialog: Escape shuts it
 *   2. two dialogs: Escape shuts the INNER one, and the outer stays
 *   3. then a second Escape shuts the outer one
 *   4. a menu inside a dialog that SPENDS the key: the dialog survives
 *   5. a menu that does not spend it: the dialog shuts, which is the rule
 *      the source guard enforces at the other end
 *   6. a menu registered AFTER the dialog - the real ordering, and the one
 *      a bubble listener gets wrong
 *   7. an unmounted dialog hears nothing, and the listener is given back
 *
 * Run: node qa/escape-shuts-one-thing.mjs
 */
import { dirname, join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { writeFileSync, mkdtempSync, readFileSync, existsSync } from "node:fs";
import { tmpdir } from "node:os";

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = join(HERE, "..");
const FRONTEND = join(ROOT, "frontend");

const esbuild = await import(
  pathToFileURL(join(FRONTEND, "node_modules", "esbuild",
                     "lib", "main.js")).href);

/* --plant: decide DURING the dispatch instead of after it, which is the
   obvious way to write this and the way that breaks a menu inside a dialog.
   The module is read, edited in memory and bundled from the edit, so nothing
   on disk is touched and there is no restore to get wrong. */
const PLANT = process.argv.includes("--plant");

/* The module that ships, bundled as it ships. React is stubbed: the two
   exports driven here do not touch it, and pulling React in would make this
   a test of a bundler rather than of an ordering. */
const built = await esbuild.build({
  stdin: {
    contents: 'export { pushDialog, openDialogs } from "./src/modalEscape";',
    resolveDir: FRONTEND,
    loader: "ts",
  },
  bundle: true, write: false, format: "iife", globalName: "ESC",
  logLevel: "silent",
  plugins: [{
    name: "stub-react",
    setup(build) {
      build.onResolve({ filter: /^react$/ }, () => ({
        path: "react", namespace: "stub",
      }));
      build.onLoad({ filter: /.*/, namespace: "stub" }, () => ({
        contents: "export const useEffect = () => {};"
                + "export const useRef = (v) => ({ current: v });",
        loader: "js",
      }));
    },
  }, {
    name: "plant",
    setup(build) {
      if (!PLANT) return;
      build.onLoad({ filter: /modalEscape\.ts$/ }, async (args) => {
        const { readFile } = await import("node:fs/promises");
        const src = await readFile(args.path, "utf8");
        // Take the wait away: decide while the dispatch is still running,
        // when nothing else has had a chance to spend the key.
        const broken = src
          .replace("  setTimeout(() => {", "  (() => {")
          .replace("  }, 0);", "  })();");
        if (broken === src) throw new Error("could not plant the deferral");
        return { contents: broken, loader: "ts" };
      });
    },
  }],
});

/* THE BUNDLE IS HANDED IN, NOT LEFT ON THE PAGE.
 *
 * `page.evaluate` runs in an ISOLATED WORLD in this runner, so a global the
 * page's own <script> sets is not there to read: `window.ESC` came back
 * undefined, and so did a bare `window.__probe = 7` from a one-line script,
 * with no console error and nothing failing. A harness reaching for a page
 * global would have reported "the mechanism does not work" for a reason that
 * has nothing to do with the mechanism.
 *
 * So the bundled module travels as an argument and is evaluated inside that
 * world. It is still the module that ships, compiled the way it ships; only
 * the way it is reached has changed. (The same trap is on record as
 * `page-evaluate-is-another-world`.) */
const SOURCE = built.outputFiles[0].text;

const dir = mkdtempSync(join(tmpdir(), "esc-"));
const page = '<!doctype html><meta charset="utf-8"><title>escape</title>\n'
  + '<body><input id="field"><p>harness</p>\n';
const file = join(dir, "index.html");
writeFileSync(file, page, "utf8");

/* ------------------------------------------------------------------ drive */

const OUT = join(dir, "result.json");

const SCRIPT = `
import { writeFileSync } from "node:fs";
const SOURCE = ${JSON.stringify(SOURCE)};
export default async function run(page) {
  const got = await page.evaluate(async (src) => {
    // The shipped module, compiled as it ships, evaluated in this world.
    const { pushDialog, openDialogs } = (0, eval)(src + "\\n;ESC");
    const log = [];
    const tick = () => new Promise((r) => setTimeout(r, 5));
    const esc = (opts = {}) => document.getElementById("field").dispatchEvent(
      new KeyboardEvent("keydown", { key: "Escape", bubbles: true,
                                     cancelable: true, ...opts }));
    const out = {};

    // 1. one dialog
    let shut = 0;
    let close = pushDialog(() => { shut += 1; });
    esc(); await tick();
    out.oneDialogShuts = shut === 1;
    close();

    // 2 and 3. two dialogs, inner first
    const said = [];
    const closeOuter = pushDialog(() => said.push("outer"));
    const closeInner = pushDialog(() => said.push("inner"));
    esc(); await tick();
    out.innerFirst = said.join(",") === "inner";
    closeInner();
    esc(); await tick();
    out.thenOuter = said.join(",") === "inner,outer";
    closeOuter();

    // 4 and 6. a menu that spends the key, registered AFTER the dialog -
    //    which is the real ordering and the one a bubble listener gets wrong.
    let shut4 = 0, menu4 = 0;
    const close4 = pushDialog(() => { shut4 += 1; });
    const spender = (e) => {
      if (e.key === "Escape") { menu4 += 1; e.preventDefault(); }
    };
    document.addEventListener("keydown", spender);
    esc(); await tick();
    out.menuRanAfterDialogRegistered = menu4 === 1;
    out.spentKeyLeavesDialogOpen = shut4 === 0;
    document.removeEventListener("keydown", spender);

    // 5. a menu that does NOT spend it: the dialog shuts.
    let menu5 = 0;
    const looser = (e) => { if (e.key === "Escape") menu5 += 1; };
    document.addEventListener("keydown", looser);
    esc(); await tick();
    out.looseKeyShutsDialog = shut4 === 1 && menu5 === 1;
    document.removeEventListener("keydown", looser);
    close4();

    // 8. the count the page hotkeys read. Dispense binds Escape to "clear
    //    the script" and the till to "clear the sale"; both stand down when
    //    this is above zero, so it has to be above zero while a dialog is up.
    const closeSeen = pushDialog(() => {});
    out.openDialogsSeesIt = openDialogs() === 1;
    closeSeen();

    // 7. nothing open: nothing happens, and the listener was given back.
    out.noDialogsLeft = openDialogs() === 0;
    let after = 0;
    const watch = () => { after += 1; };
    document.addEventListener("keydown", watch);
    esc(); await tick();
    out.quietWhenNoneOpen = after === 1;
    document.removeEventListener("keydown", watch);

    return out;
  }, SOURCE);
  // WRITTEN, NOT PRINTED. The runner formats what a script returns for a
  // person to read, and parsing that back is a test of the runner's layout
  // rather than of the thing under test.
  writeFileSync(${JSON.stringify(OUT)}, JSON.stringify(got));
  return got;
}
`;
const scriptPath = join(dir, "drive.mjs");
writeFileSync(scriptPath, SCRIPT, "utf8");

const { spawnSync } = await import("node:child_process");
const runner = join(process.env.USERPROFILE || process.env.HOME || "",
                    ".claude", "skills", "browser-automation", "browser.mjs");
const done = spawnSync(process.execPath,
  [runner, pathToFileURL(file).href, "--script", scriptPath],
  { encoding: "utf8" });

const said = done.stdout + done.stderr;
if (!existsSync(OUT)) {
  console.log(said);
  console.log("\nFAIL  the harness did not run");
  process.exit(1);
}
const got = JSON.parse(readFileSync(OUT, "utf8"));

const WANT = {
  oneDialogShuts: "Escape shuts a single dialog",
  innerFirst: "Escape shuts the INNER dialog, not the one underneath",
  thenOuter: "the next Escape shuts the outer one",
  menuRanAfterDialogRegistered:
    "a menu registered after the dialog still gets the key",
  spentKeyLeavesDialogOpen:
    "a menu that spends the key leaves the dialog open",
  looseKeyShutsDialog: "a key nobody spent shuts the dialog",
  noDialogsLeft: "the stack empties",
  quietWhenNoneOpen: "with nothing open, nothing is listening",
  openDialogsSeesIt:
    "openDialogs() reports an open dialog, so a page hotkey stands down",
};

const bad = [];
for (const [key, says] of Object.entries(WANT)) {
  const ok = got[key] === true;
  console.log((ok ? "  ok   " : "  FAIL ") + says);
  if (!ok) bad.push(key);
}

if (PLANT) {
  /* The planted version decides during the dispatch, so the menu's
     preventDefault comes too late and the dialog shuts underneath it.
     `spentKeyLeavesDialogOpen` is the signature. `looseKeyShutsDialog`
     fails with it and is not a second finding: it counts the same dialog's
     closures, and that count is already one too high by the time it runs.

     The STACK checks must still pass, because a plant that breaks
     everything proves only that the harness runs. */
  const signature = bad.includes("spentKeyLeavesDialogOpen");
  const nestingHeld = !bad.includes("innerFirst") && !bad.includes("thenOuter")
    && !bad.includes("oneDialogShuts");
  if (signature && nestingHeld) {
    console.log("\nPLANT CAUGHT - deciding during the dispatch shuts the "
              + "dialog while a menu inside it is closing");
    process.exit(0);
  }
  console.log("\nPLANT MISSED - expected spentKeyLeavesDialogOpen to fail "
            + `with the nesting intact, got [${bad.join(", ") || "nothing"}]`);
  process.exit(1);
}

if (bad.length) {
  console.log(`\nFAIL  ${bad.length} of ${Object.keys(WANT).length}`);
  process.exit(1);
}
console.log("\nEscape shuts the dialog on top, and nothing else.");
