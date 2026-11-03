/**
 * A response header the browser will not expose is a header that was not sent.
 *
 * WHY THIS NEEDS A GUARD
 *
 * `allow_headers` and `expose_headers` are two different CORS settings and
 * only one of them is obvious. `allow_headers` is about what the browser may
 * SEND; reading a header back off a cross-origin RESPONSE needs
 * `expose_headers`, and without it the browser hides the header from the page
 * entirely. `res.headers.get("X-Thing")` returns null.
 *
 * Every front end in this product is cross-origin. The dev server on 5180
 * talks to the API on 8177, and the desktop shell's webview talks to a hosted
 * API from `http://tauri.localhost`. So this is not an edge case; it is every
 * request the product ever makes.
 *
 * And the failure is completely silent. The server sets the header correctly.
 * The request succeeds. Nothing appears in the console, nothing appears in the
 * server log, and the symptom lands somewhere else entirely — for `X-Actor`
 * it is "the person named at the till quietly stops being named about twenty
 * minutes in", with no error anywhere to connect it to CORS. That is a day of
 * debugging in the wrong half of the system.
 *
 * WHAT THIS CHECKS
 *
 * Every custom response header the front end reads is listed in
 * `expose_headers`. Read off both sources rather than from a list kept here,
 * so a header added next year is covered the day somebody reads it.
 *
 * Deliberately only `X-` headers. The handful CORS exposes to every page
 * without being asked — Content-Type, Content-Length and the rest — are
 * already readable and listing them would be noise.
 *
 * Run: node qa/a-response-header-the-browser-cannot-read-is-not-sent.mjs [--plant]
 */
import { readdirSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));
const SRC = join(HERE, "..", "frontend", "src");
const MAIN = join(HERE, "..", "backend", "app", "main.py");

/** Every .ts and .tsx under src, at any depth. */
function sources(dir) {
  const out = [];
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const full = join(dir, entry.name);
    if (entry.isDirectory()) out.push(...sources(full));
    else if (/\.tsx?$/.test(entry.name)) out.push(full);
  }
  return out;
}

/** What the API is told to expose, lower-cased. */
function exposed(extra = "") {
  const py = readFileSync(MAIN, "utf8") + extra;
  // The whole list, however it is wrapped across lines.
  const block = py.match(/expose_headers\s*=\s*\[([^\]]*)\]/s);
  if (!block) return null;
  return new Set(
    [...block[1].matchAll(/["']([^"']+)["']/g)].map((m) => m[1].toLowerCase()),
  );
}

/** Every custom header the front end reads off a response. */
function wanted(extra = "") {
  const found = [];
  for (const file of sources(SRC)) {
    const src = readFileSync(file, "utf8")
      + (file.endsWith("api.ts") ? extra : "");
    // `res.headers.get("X-…")`, `response.headers.get('x-…')`, either quote.
    for (const m of src.matchAll(
      /\bheaders\s*\.\s*get\s*\(\s*["'](x-[^"']+)["']\s*\)/gi,
    )) {
      const line = src.slice(0, m.index).split("\n").length;
      const where = file.split(/[\\/]src[\\/]/)[1].replace(/\\/g, "/");
      found.push({ name: m[1].toLowerCase(), where: `${where}:${line}` });
    }
  }
  return found;
}

function faults(extra = "") {
  const bad = [];
  const list = exposed();
  if (list === null) {
    bad.push(
      "main.py has no `expose_headers` at all. Any custom header the server "
      + "sets is invisible to every page in the product, because all of them "
      + "are cross-origin — the dev server to 8177, and the desktop shell to "
      + "the hosted API from http://tauri.localhost",
    );
    return bad;
  }
  const seen = new Set();
  for (const { name, where } of wanted(extra)) {
    if (list.has(name) || seen.has(name)) continue;
    seen.add(name);
    bad.push(
      `${where} reads the response header \`${name}\`, which is not in `
      + `main.py's \`expose_headers\`. The server can set it and the browser `
      + `will hide it: the read returns null with nothing failing anywhere, `
      + `in the server log or the console. Add it to the list`,
    );
  }
  return bad;
}

if (process.argv.includes("--plant")) {
  // A page reading a header nobody exposed, which is the whole fault.
  const bad = faults('\nconst nope = res.headers.get("X-Nobody-Exposed-This");\n');
  const caught = bad.some((b) => b.includes("x-nobody-exposed-this"));
  console.log(caught
    ? "ok  planted fault caught: a header read off a cross-origin response "
      + "that CORS was never told to expose, which fails by returning null "
      + "and saying nothing"
    : "FAIL  an unexposed response header went unreported, so the next one "
      + "costs a day in the wrong half of the system");
  process.exit(caught ? 0 : 1);
}

const bad = faults();
if (!bad.length) {
  console.log("ok  every custom response header the front end reads is one "
    + "CORS has been told to expose");
  process.exit(0);
}
console.log(`\nFAIL  ${bad.length} header(s) the browser will not hand over\n`);
for (const line of bad) console.log("  " + line);
process.exit(1);
