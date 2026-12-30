/** A date field reads what a person actually types into it.
 *
 *  ASKED FOR AS: "in all our date fields we need flexibility - if someone
 *  puts 12/12/2027 it should work, or even if they put with spacings like
 *  12 12 2027 or 12 12 27. That field should be very flexible and
 *  intuitional."
 *
 *  Those three already worked. What did not is everything a real hand does
 *  on the way to them: a double space, a space beside the slash, the
 *  separators left out because a keypad is faster, and the month written in
 *  words - which is how an expiry is printed on most packs.
 *
 *  AND THE OTHER HALF, which is the half that was actually failing. This
 *  product drew its own date control precisely so a date would look and
 *  behave the same on every machine, and seventeen native `<input
 *  type="date">` were left behind in the staff and payroll screens. A native
 *  date input accepts nothing but what the browser's own widget emits: no
 *  typing, no spacings, no flexibility of any kind, and a different look on
 *  every machine. A parser widened on one control while seventeen fields do
 *  not use that control is `a-fix-that-covers-the-fallback-path-is-not-the-
 *  fix` again.
 *
 *  So this guard holds both:
 *
 *    1. The table of shapes `readTyped` accepts, and the ones it must still
 *       refuse - an ambiguous or impossible date is put back, never guessed.
 *    2. No `<input type="date">` anywhere in the product.
 *
 *    node qa/a-date-takes-what-anybody-types.mjs [--plant]
 */
import { build } from "../frontend/node_modules/esbuild/lib/main.js";
import { readdirSync, readFileSync, statSync, writeFileSync } from "node:fs";
import { join, resolve, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { spawnSync } from "node:child_process";

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const FIELD = join(ROOT, "frontend/src/components/DateField.tsx");
const SRC = join(ROOT, "frontend/src");
const fails = [];

/** What must be read, and what must be refused. */
const ACCEPTS = {
  "12/12/2027": "2027-12-12",
  "12 12 2027": "2027-12-12",
  "12 12 27": "2027-12-12",
  "12-12-2027": "2027-12-12",
  "12.12.2027": "2027-12-12",
  "12  12  2027": "2027-12-12",
  "12 / 12 / 2027": "2027-12-12",
  "12122027": "2027-12-12",
  "121227": "2027-12-12",
  "12 Dec 2027": "2027-12-12",
  "12 December 2027": "2027-12-12",
  "12DEC27": "2027-12-12",
  "12-dec-27": "2027-12-12",
  "2027-12-12": "2027-12-12",
  "2027/12/12": "2027-12-12",
  "20271212": "2027-12-12",
  "1/2/27": "2027-02-01",
  "05 03 1958": "1958-03-05",
  "": "",
  "   ": "",
};
/** Refused, and that is the point: a date nobody typed must not be saved.
 *  The caller puts the box back to what it held. */
const REFUSES = ["12/12", "31/02/2027", "12 Dcx 2027", "nonsense",
                 "12 Ju 2027", "99/99/9999", "0/0/2027", "12/13/2027"];

/** React and the icon set stubbed: this guard is about a pure function, and
 *  bundling a UI library to reach it is slow and can fail for reasons that
 *  have nothing to do with dates. */
const stub = {
  name: "stub-ui",
  setup(b) {
    b.onResolve({ filter: /^(react|react-dom|react\/jsx-runtime|@phosphor-icons\/react)$/ },
                (a) => ({ path: a.path, namespace: "stub" }));
    b.onLoad({ filter: /.*/, namespace: "stub" }, () => ({
      contents: "export default new Proxy({}, {get:()=>()=>null});"
              + "export const useEffect=()=>{},useLayoutEffect=()=>{},"
              + "useMemo=(f)=>f(),useRef=()=>({current:null}),"
              + "useState=(v)=>[typeof v==='function'?v():v,()=>{}],"
              + "createPortal=()=>null,jsx=()=>null,jsxs=()=>null,"
              + "CalendarBlank=null,CaretLeft=null,CaretRight=null,X=null;",
      loader: "js",
    }));
  },
};

async function theParserReadsWhatPeopleType() {
  const out = await build({
    entryPoints: [FIELD], bundle: true, format: "esm", write: false,
    platform: "neutral", plugins: [stub],
    define: { "import.meta.env": "{}" },
  });
  const code = out.outputFiles[0].text;
  const mod = await import(
    "data:text/javascript;base64," + Buffer.from(code).toString("base64"));
  if (typeof mod.readTyped !== "function") {
    fails.push("DateField.tsx does not export `readTyped`, so what the field "
             + "accepts cannot be held to a table");
    return;
  }
  for (const [typed, want] of Object.entries(ACCEPTS)) {
    const got = mod.readTyped(typed);
    if (got !== want) {
      fails.push(`typing ${JSON.stringify(typed)} gave ${JSON.stringify(got)}`
               + ` and should give ${JSON.stringify(want)}`);
    }
  }
  for (const typed of REFUSES) {
    const got = mod.readTyped(typed);
    if (got !== null) {
      fails.push(`typing ${JSON.stringify(typed)} was read as `
               + `${JSON.stringify(got)} - an impossible or ambiguous date `
               + `must be refused and put back, never guessed`);
    }
  }
}

function everyDateFieldIsTheProductsOwn() {
  const hits = [];
  (function walk(dir) {
    for (const entry of readdirSync(dir)) {
      const path = join(dir, entry);
      if (statSync(path).isDirectory()) { walk(path); continue; }
      if (!/\.tsx$/.test(entry)) continue;
      const src = readFileSync(path, "utf8")
        .replace(/\{\/\*[\s\S]*?\*\/\}/g, "")
        .replace(/\/\*[\s\S]*?\*\//g, "")
        .replace(/^\s*\/\/.*$/gm, "");
      const n = (src.match(/type="date"/g) || []).length;
      if (n) hits.push(`${path.slice(ROOT.length + 1).replace(/\\/g, "/")} (${n})`);
    }
  })(SRC);
  if (hits.length) {
    fails.push("a native <input type=\"date\"> is still drawn, which accepts "
             + "none of the shapes above and looks different on every "
             + "machine: " + hits.join(", "));
  }
}

async function main() {
  await theParserReadsWhatPeopleType();
  everyDateFieldIsTheProductsOwn();
  if (fails.length) {
    console.log("a date field does not take what anybody types:");
    for (const f of fails) console.log("  -", f);
    return 1;
  }
  console.log(`ok ${Object.keys(ACCEPTS).length} shapes read, `
            + `${REFUSES.length} refused, and every date in the product is `
            + `drawn by DateField`);
  return 0;
}

async function plant() {
  const was = readFileSync(FIELD);
  const text = was.toString("utf8");
  const broken = text.replace(
    /const dmy = \/\^\(\\d\{1,2\}\)\\D\+\(\\d\{1,2\}\)\\D\+\(\\d\{2,4\}\)\$\//,
    'const dmy = /^(\\d{1,2})[-/.](\\d{1,2})[-/.](\\d{2,4})$/');
  if (broken === text) {
    console.error("plant could not be set: the widened day-first pattern was "
                + "not found");
    return 1;
  }
  try {
    writeFileSync(FIELD, broken);
    const res = spawnSync(process.execPath, [fileURLToPath(import.meta.url)],
                          { encoding: "utf8", cwd: ROOT });
    const out = (res.stdout || "") + (res.stderr || "");
    if (res.status === 0) {
      console.error("PLANT NOT CAUGHT: spaces were refused as separators and "
                  + "the guard passed anyway");
      console.error(out);
      return 1;
    }
    const first = out.split("\n").find((l) => l.trim().startsWith("-")) || "";
    console.log("plant caught:", first.trim().replace(/^-\s*/, "")
                || out.trim().split("\n").pop());
    return 0;
  } finally {
    writeFileSync(FIELD, was);
  }
}

process.exit(await (process.argv.includes("--plant") ? plant() : main()));
