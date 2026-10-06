/**
 * A value read inside a fetch is a dependency of that fetch.
 *
 * WHAT WENT WRONG
 *
 * A currency switch went onto three claims screens. On two of them the fetch
 * was wrapped in `useCallback(..., [toast])` — so picking ZWG set the state,
 * re-rendered the button as pressed, and asked the server for nothing. The
 * control moved and the screen did not.
 *
 * That is the worst kind of broken, because it is indistinguishable from a
 * backend that returned the same rows. Somebody clicks it twice, decides the
 * data must really be like that, and carries on reading the wrong list.
 *
 * WHAT THIS CHECKS
 *
 * For every `useCallback` whose body builds a request URL, every piece of
 * component state interpolated into that URL appears in the dependency list.
 * Read from the source, because nothing throws: the only symptom is a screen
 * that quietly disagrees with its own controls.
 *
 * WHY NOT THE LINT RULE. `react-hooks/exhaustive-deps` finds this and is not
 * enabled here, and turning it on across a product this size reports hundreds
 * of places where a stale closure is deliberate. This asks the narrower
 * question that has actually bitten: a request that ignores the control
 * steering it.
 *
 * Run: node qa/a-control-that-moves-changes-something.mjs [--plant]
 */
import { readdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { readSource } from "./normalise.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
const SRC = join(HERE, "..", "frontend", "src");

function sources(dir) {
  const out = [];
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const full = join(dir, entry.name);
    if (entry.isDirectory()) out.push(...sources(full));
    else if (entry.name.endsWith(".tsx")) out.push(full);
  }
  return out;
}

/** Every `const [name, setName] = useState(...)` in a file. */
function stateNames(src) {
  const names = new Set();
  const re = /const\s*\[\s*([A-Za-z_$][\w$]*)\s*,\s*set[A-Za-z_$][\w$]*\s*\]\s*=\s*useState/g;
  let m;
  while ((m = re.exec(src))) names.add(m[1]);
  return names;
}

/**
 * The `useCallback(...)` blocks in a file, with body and dependency list.
 *
 * Brace-counted rather than parsed, which is enough here: the body always
 * starts at the arrow's `{` and the deps are the bracketed list after it.
 */
function callbacks(src) {
  const found = [];
  const re = /useCallback\(\s*(?:async\s*)?\(\s*\)\s*=>\s*\{/g;
  let m;
  while ((m = re.exec(src))) {
    let depth = 1;
    let i = m.index + m[0].length;
    while (i < src.length && depth > 0) {
      if (src[i] === "{") depth++;
      else if (src[i] === "}") depth--;
      i++;
    }
    const body = src.slice(m.index, i);
    const tail = src.slice(i, i + 400);
    const deps = tail.match(/^\s*,\s*\[([^\]]*)\]/);
    found.push({
      at: m.index,
      body,
      deps: deps ? deps[1].split(",").map((d) => d.trim()).filter(Boolean) : null,
    });
  }
  return found;
}

function faults(extra) {
  const bad = [];
  for (const file of sources(SRC)) {
    let src = readSource(file);
    if (file.endsWith("ClaimCheck.tsx") && extra) src += extra;
    const state = stateNames(src);
    if (!state.size) continue;

    for (const cb of callbacks(src)) {
      if (cb.deps === null) continue;
      // Only the callbacks that ask the server for something.
      if (!/api\.(get|post|put|patch|delete)\s*[<(]/.test(cb.body)) continue;

      // What the request URL is built from: anything interpolated into a
      // template string, or appended to one, inside this body.
      const used = new Set();
      for (const m of cb.body.matchAll(/\$\{([^}]+)\}/g)) {
        for (const word of m[1].match(/[A-Za-z_$][\w$]*/g) || []) {
          if (state.has(word)) used.add(word);
        }
      }
      // `q.set("currency", currency)` and `currency ? ... : ...` guards too.
      for (const m of cb.body.matchAll(/\.set\(\s*["'][^"']+["']\s*,\s*([A-Za-z_$][\w$]*)/g)) {
        if (state.has(m[1])) used.add(m[1]);
      }

      const missing = [...used].filter((name) => !cb.deps.includes(name));
      if (!missing.length) continue;

      const line = src.slice(0, cb.at).split("\n").length;
      const where = file.split(/[\\/]src[\\/]/)[1].replace(/\\/g, "/");
      bad.push(`${where}:${line}  the request is built from `
        + `${missing.map((n) => `\`${n}\``).join(", ")}, which `
        + `${missing.length === 1 ? "is" : "are"} not in its dependency list `
        + `[${cb.deps.join(", ")}]. Changing it will move the control and ask `
        + `the server for nothing, which looks exactly like a server that `
        + `returned the same rows`);
    }
  }
  return bad;
}

if (process.argv.includes("--plant")) {
  const planted = `
const [pickedCurrency, setPickedCurrency] = useState("");
const reload = useCallback(() => {
  api.get(\`/api/claiming/check?currency=\${pickedCurrency}\`).then(setData);
}, [toast]);
`;
  const bad = faults(planted);
  const caught = bad.some((b) => b.includes("pickedCurrency"));
  console.log(caught
    ? "ok  planted fault caught: a currency in the URL and not in the deps, "
      + "which is how a switch moved and the screen did not"
    : "FAIL  a request ignoring its own control went unreported");
  process.exit(caught ? 0 : 1);
}

const bad = faults();
if (!bad.length) {
  console.log("ok  every request is rebuilt when the control steering it moves");
  process.exit(0);
}
console.log(`\nFAIL  ${bad.length} control(s) that move without changing anything\n`);
for (const line of bad) console.log("  " + line);
process.exit(1);
