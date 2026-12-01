/**
 * The REAL ModalClose, in a real React tree, in a real browser.
 *
 * qa/escape-shuts-one-thing.mjs proves the mechanism: capture phase,
 * deferred decision, a stack, and `preventDefault` as the one signal. It
 * drives `pushDialog` directly, so what it does NOT prove is the part React
 * owns — that mounting a `<ModalClose>` pushes, that unmounting pops, and
 * that the push order matches the order the dialogs are stacked on the
 * screen.
 *
 * That ordering is not obvious and is not a detail. React runs a CHILD's
 * effects before its PARENT's. So a dialog rendered inside another dialog's
 * subtree, in the same commit, registers FIRST — and if the stack were
 * trusted blindly, Escape would shut the outer dialog and leave the inner one
 * sitting on top of nothing.
 *
 * WHAT IS DRIVEN
 *
 *   1. one <ModalClose>: Escape calls its onClose
 *   2. a second dialog opened over the first, in its own commit (a press, as
 *      it happens in the product): Escape shuts the inner one only
 *   3. the inner one unmounts, and Escape then shuts the outer one - so the
 *      pop happened
 *   4. BOTH mounted in the SAME commit, inner nested inside outer: still the
 *      inner one, which is the case React's child-first effect order gets
 *      wrong
 *   5. escape={false}: the X still works, the key does not
 *
 * Run: node qa/escape-shuts-one-thing.react.mjs
 */
import { dirname, join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { writeFileSync, mkdtempSync, readFileSync, existsSync } from "node:fs";
import { tmpdir } from "node:os";

const HERE = dirname(fileURLToPath(import.meta.url));
const FRONTEND = join(HERE, "..", "frontend");

const esbuild = await import(
  pathToFileURL(join(FRONTEND, "node_modules", "esbuild",
                     "lib", "main.js")).href);

/* --plant: resolve the dialog in front by registration order alone, which is
   what this did before a browser showed it picking the wrong one. Edited in
   memory and bundled from the edit, so nothing on disk is touched. */
const PLANT = process.argv.includes("--plant");

/* The app under test. It imports the SHIPPED ModalClose, so the hook call in
   that component is the thing being exercised rather than a copy of it. The
   icon package is stubbed: it draws an X and has nothing to do with a key. */
const APP = `
import React from "react";
import { createRoot } from "react-dom/client";
import ModalClose from "./src/components/ModalClose";

const said = [];
window.__said = said;

function Dialog({ name, onClose, escape, children }) {
  return (
    <div className="modal-backdrop">
      <div className="modal" data-dialog={name}>
        <ModalClose onClose={onClose} escape={escape} />
        {children}
      </div>
    </div>
  );
}

function App() {
  const [outer, setOuter] = React.useState(false);
  const [inner, setInner] = React.useState(false);
  const [both, setBoth] = React.useState(false);
  const [noKey, setNoKey] = React.useState(false);
  const [last, setLast] = React.useState(false);

  // Hung on window so the driver can stage each case without hunting for a
  // button, and so each case is a real React commit rather than a fake one.
  window.__stage = { setOuter, setInner, setBoth, setNoKey, setLast };

  return (
    <>
      {outer && (
        <Dialog name="outer" onClose={() => said.push("outer")}>
          {/* OPENED IN ITS OWN COMMIT, which is what a press does. */}
          {inner && (
            <Dialog name="inner" onClose={() => said.push("inner")} />
          )}
        </Dialog>
      )}
      {both && (
        /* BOTH IN ONE COMMIT, inner nested in outer's subtree. React runs the
           child's effects first, so this is the case that inverts. */
        <Dialog name="both-outer" onClose={() => said.push("both-outer")}>
          <Dialog name="both-inner" onClose={() => said.push("both-inner")} />
        </Dialog>
      )}
      {last && (
        /* THE X RENDERED LAST, after the dialog nested inside it. Effects run
           in the order fibers complete - depth first, left to right - so this
           registers the INNER dialog before the outer one's X, and the stack
           would be upside down. */
        <div className="modal-backdrop">
          <div className="modal" data-dialog="last-outer">
            <Dialog name="last-inner" onClose={() => said.push("last-inner")} />
            <ModalClose onClose={() => said.push("last-outer")} />
          </div>
        </div>
      )}
      {noKey && (
        <Dialog name="nokey" escape={false}
                onClose={() => said.push("nokey")} />
      )}
    </>
  );
}

createRoot(document.getElementById("root")).render(<App />);
`;

const built = await esbuild.build({
  stdin: { contents: APP, resolveDir: FRONTEND, loader: "tsx" },
  bundle: true, write: false, format: "iife", logLevel: "silent",
  jsx: "automatic",
  plugins: [{
    name: "plant",
    setup(build) {
      if (!PLANT) return;
      build.onLoad({ filter: /modalEscape\.ts$/ }, async (args) => {
        const { readFile } = await import("node:fs/promises");
        const src = await readFile(args.path, "utf8");
        const broken = src.replace(
          "  if (stack.length < 2) return stack[stack.length - 1];",
          "  return stack[stack.length - 1];");
        if (broken === src) throw new Error("could not plant inFront");
        return { contents: broken, loader: "ts" };
      });
    },
  }, {
    name: "stub-icons",
    setup(build) {
      // The X is a picture. Everything this file is about is the key.
      build.onResolve({ filter: /^@phosphor-icons\/react$/ }, () => ({
        path: "icons", namespace: "stub",
      }));
      build.onLoad({ filter: /.*/, namespace: "stub" }, () => ({
        contents: "export const X = () => null;", loader: "js",
      }));
    },
  }],
});

if (built.errors?.length) {
  console.log(built.errors.map((e) => e.text).join("\n"));
  console.log("\nFAIL  the app would not build");
  process.exit(1);
}

const dir = mkdtempSync(join(tmpdir(), "esc-react-"));
writeFileSync(join(dir, "app.js"), built.outputFiles[0].text, "utf8");
const file = join(dir, "index.html");
writeFileSync(file,
  '<!doctype html><meta charset="utf-8"><title>escape react</title>\n'
  + '<body><div id="root"></div><p>harness</p>\n'
  + '<script src="./app.js"></scr' + 'ipt>\n', "utf8");

const OUT = join(dir, "result.json");

/* `page.evaluate` runs in an ISOLATED WORLD in this runner, so `window.__said`
   set by the page's own script is not visible from it — the same trap as in
   escape-shuts-one-thing.mjs, where reaching for a page global read back
   undefined with no error at all. Here the driver has to reach the page's
   React state, so the work is done with page.$eval against a <script> added to
   the page's own world via addScriptTag, whose result is handed back through
   the DOM. */
const SCRIPT = `
import { writeFileSync } from "node:fs";

export default async function run(page) {
  // Runs in the PAGE's world, unlike page.evaluate.
  const inPage = async (body) => {
    await page.addScriptTag({ content:
      "(() => { const out = (() => {" + body + "})();"
      + "const el = document.createElement('i');"
      + "el.id = 'answer'; el.textContent = JSON.stringify(out);"
      + "document.querySelectorAll('#answer').forEach(n => n.remove());"
      + "document.body.appendChild(el); })();" });
    const said = await page.$eval("#answer", (el) => el.textContent);
    return JSON.parse(said);
  };

  const esc = () =>
    'document.body.dispatchEvent(new KeyboardEvent("keydown",'
    + '{ key: "Escape", bubbles: true, cancelable: true }));';
  const settle = () => page.waitForTimeout(60);

  const out = {};

  // 1. one dialog
  await inPage("window.__stage.setOuter(true); return 1;");
  await settle();
  await inPage("window.__said.length = 0;" + esc() + " return 1;");
  await settle();
  out.oneDialogShuts =
    (await inPage("return window.__said.join(',');")) === "outer";

  // 2. a second dialog, in its own commit
  await inPage("window.__stage.setInner(true); return 1;");
  await settle();
  await inPage("window.__said.length = 0;" + esc() + " return 1;");
  await settle();
  out.innerOnly =
    (await inPage("return window.__said.join(',');")) === "inner";

  // 3. the inner one goes, and the key then reaches the outer one
  await inPage("window.__stage.setInner(false); return 1;");
  await settle();
  await inPage("window.__said.length = 0;" + esc() + " return 1;");
  await settle();
  out.popped =
    (await inPage("return window.__said.join(',');")) === "outer";
  await inPage("window.__stage.setOuter(false); return 1;");
  await settle();

  // 4. BOTH in one commit - React's child-first effect order
  await inPage("window.__stage.setBoth(true); return 1;");
  await settle();
  await inPage("window.__said.length = 0;" + esc() + " return 1;");
  await settle();
  out.sameCommitInnerFirst =
    (await inPage("return window.__said.join(',');")) === "both-inner";
  await inPage("window.__stage.setBoth(false); return 1;");
  await settle();

  // 4b. the X rendered LAST, after the nested dialog
  await inPage("window.__stage.setLast(true); return 1;");
  await settle();
  await inPage("window.__said.length = 0;" + esc() + " return 1;");
  await settle();
  out.xLastStillInnerFirst =
    (await inPage("return window.__said.join(',');")) === "last-inner";
  await inPage("window.__stage.setLast(false); return 1;");
  await settle();

  // 5. escape={false}: the key is withheld, the X is not
  await inPage("window.__stage.setNoKey(true); return 1;");
  await settle();
  await inPage("window.__said.length = 0;" + esc() + " return 1;");
  await settle();
  out.withheldKeyDoesNothing =
    (await inPage("return window.__said.join(',');")) === "";
  await inPage(
    'document.querySelector("[data-dialog=nokey] .modal-shut").click();'
    + " return 1;");
  await settle();
  out.withheldStillHasItsX =
    (await inPage("return window.__said.join(',');")) === "nokey";

  writeFileSync(${JSON.stringify(OUT)}, JSON.stringify(out));
  return out;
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

if (!existsSync(OUT)) {
  console.log(done.stdout + done.stderr);
  console.log("\nFAIL  the harness did not run");
  process.exit(1);
}
const got = JSON.parse(readFileSync(OUT, "utf8"));

const WANT = {
  oneDialogShuts: "mounting a ModalClose mounts Escape",
  innerOnly: "a dialog opened over another shuts first, and alone",
  popped: "unmounting it pops, so the key reaches the one underneath",
  xLastStillInnerFirst:
    "and still the inner one when the outer dialog's X is written AFTER it "
    + "- resolved by nesting, not by the order the effects ran",
  sameCommitInnerFirst:
    "two dialogs in ONE commit: still the inner one (React runs a child's "
    + "effects first)",
  withheldKeyDoesNothing: "escape={false} withholds the key",
  withheldStillHasItsX: "escape={false} keeps the X",
};

const bad = [];
for (const [key, says] of Object.entries(WANT)) {
  const ok = got[key] === true;
  console.log((ok ? "  ok   " : "  FAIL ") + says);
  if (!ok) bad.push(key);
}

if (PLANT) {
  /* Registration order alone picks the outer dialog when the outer X is
     written after the nested one. That one check must fail and the rest must
     hold: a plant that breaks everything proves only that it runs. */
  if (bad.length === 1 && bad[0] === "xLastStillInnerFirst") {
    console.log("\nPLANT CAUGHT - registration order shuts the outer dialog "
              + "and leaves the inner one on top of nothing");
    process.exit(0);
  }
  console.log("\nPLANT MISSED - expected only xLastStillInnerFirst to fail, "
            + `got [${bad.join(", ") || "nothing"}]`);
  process.exit(1);
}

if (bad.length) {
  console.log(`\nFAIL  ${bad.length} of ${Object.keys(WANT).length}`);
  process.exit(1);
}
console.log("\nThe shipped ModalClose shuts its own dialog and no other.");
