/** The proportion bar says what the numbers say, and never more.
 *
 *  A bar is read INSTEAD of the figures, not alongside them, so a bar that is
 *  out by a segment is worse than no bar: nobody checks it against the counts
 *  it was drawn from. These are the four ways it could lie.
 *
 *    1. THE SHARES ARE THE COUNTS. Each segment's share of the width is its
 *       share of the claims, in a fixed order, so a day with more refusals
 *       does not reorder the bar under the reader.
 *    2. THE COLOURS ARE THE BADGE COLOURS - the same hexes, read out of the
 *       palette rather than retyped here. A bar and a badge disagreeing about
 *       one fact is the whole fault this work closes.
 *    3. A ZERO IS NOT A SEGMENT. The 3px minimum is what makes one refusal in
 *       forty visible; without the filter it also makes none look like one.
 *    4. NOTHING IS NOT A BAR. A day with no claims says so in words. An empty
 *       strip is a claim about proportion, there is no proportion of nothing,
 *       and it looks exactly like a bar that has not loaded.
 *
 *  THE BUNDLE OWNS THE MOUNTING, and that is not a detail. Handing
 *  `createElement` out to the page and rendering there gave two React
 *  instances: the component's hooks ran with a null dispatcher and every
 *  render threw `Cannot read properties of null (reading 'useState')`, which
 *  reaches the page as a blank body with nothing in the console but a missing
 *  font. One entry, one React, one `mount`.
 *
 *  Run:  node qa/a-verdict-bar-tells-the-truth.mjs [--plant]
 */
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import process from "node:process";

const ROOT = path.resolve(import.meta.dirname, "..");
const FRONT = path.join(ROOT, "frontend");
const WORK = fs.mkdtempSync(path.join(tmpdir(), "verdictbar-"));
const PLANT = process.argv.includes("--plant");
const BAR = path.join(FRONT, "src", "components", "VerdictBar.tsx");

/** The hexes the badges wear, read out of the palette rather than retyped. */
function paletteHexes(name) {
  const src = fs.readFileSync(path.join(FRONT, "src", "chartPalette.ts"), "utf8");
  const block = src.match(new RegExp(`const ${name} = \\{([\\s\\S]*?)\\};`))?.[1]
    ?? "";
  return Object.fromEntries(
    [...block.matchAll(/(\w+):\s*"(#[0-9a-fA-F]{6})"/g)]
      .map((m) => [m[1], m[2].toLowerCase()]));
}

function bundle() {
  /* THE ENTRY HAS TO LIVE INSIDE `frontend/`, and this is the whole reason
     the first three attempts came back blank. esbuild resolves a bare
     `react` relative to the file that imports it. An entry in the system
     temp directory resolved it by walking UP from there - finding either
     nothing or some other copy - while `VerdictBar`'s own chain resolved the
     project's. Two Reacts in one bundle means the component's hooks run
     against a dispatcher the renderer never set, and every render throws
     `Cannot read properties of null (reading 'useState')`. The page comes
     back empty with nothing in the console but a missing font. */
  const entry = path.join(FRONT, ".verdict-probe-entry.tsx");
  fs.writeFileSync(entry,
    `import { createRoot } from "react-dom/client";\n`
    + `import VerdictBar from ${JSON.stringify(BAR)};\n`
    + `(window as any).RX = {\n`
    + `  mount(id: string, counts: any) {\n`
    + `    createRoot(document.getElementById(id)!)\n`
    + `      .render(<VerdictBar counts={counts} />);\n`
    + `  },\n`
    + `};\n`);
  const out = path.join(WORK, "bar.js");
  const win = process.platform === "win32";
  const exe = path.join(FRONT, "node_modules", "@esbuild",
                        win ? "win32-x64/esbuild.exe" : "linux-x64/bin/esbuild");
  const vite = `--define:import.meta.env={"DEV":false,"PROD":true,`
             + `"MODE":"production","BASE_URL":"/"}`;
  const args = [entry, "--bundle", `--outfile=${out}`, "--format=iife",
                "--loader:.tsx=tsx", "--jsx=automatic", "--log-level=error",
                `--define:process.env.NODE_ENV="production"`, vite];
  execFileSync(fs.existsSync(exe) ? exe : "npx",
               fs.existsSync(exe) ? args : ["esbuild", ...args],
               { cwd: FRONT, stdio: ["ignore", "ignore", "inherit"],
                 shell: !fs.existsSync(exe) });
  fs.rmSync(entry, { force: true });
  return out;
}

/** Let a zero draw a segment again.
 *
 *  The quiet one. Every real day still looks right; only a day with nothing
 *  refused grows a 3px sliver of red saying a claim was refused when none
 *  was - and 3px is exactly the width a reader takes for "one or two".
 */
function plant() {
  const was = fs.readFileSync(BAR, "utf8");
  const from = ".filter((p) => p.n > 0);";
  if (!was.includes(from)) {
    console.log("PLANT cannot find the zero filter; re-point the plant.");
    process.exit(1);
  }
  fs.writeFileSync(BAR, was.replace(from, ";"));
  return () => fs.writeFileSync(BAR, was);
}

let restore = () => {};
if (PLANT) restore = plant();

let script;
try {
  script = bundle();
} catch (e) {
  restore();
  console.log(`FAIL the bar does not bundle: ${String(e).split("\n")[0]}`);
  process.exit(1);
}

const TAG = "scr" + "ipt";
const css = fs.readFileSync(path.join(FRONT, "src", "styles.css"), "utf8");
fs.writeFileSync(path.join(WORK, "page.html"), [
  '<!doctype html><html><head><meta charset="utf-8">',
  `<style>${css}</style></head><body>`,
  '<div id="full"></div><div id="none"></div><div id="one"></div>',
  '<pre id="boom"></pre>',
  `<${TAG}>window.onerror = function (m, f, l) {`,
  '  document.getElementById("boom").textContent += m + " @" + l + " ";',
  `  return false; };</${TAG}>`,
  `<${TAG}>${fs.readFileSync(script, "utf8")}</${TAG}>`,
  `<${TAG}>`,
  '  window.RX.mount("full", { ok: 4, warn: 6, waiting: 2, bad: 5 });',
  '  window.RX.mount("none", { ok: 0, warn: 0, waiting: 0, bad: 0 });',
  '  window.RX.mount("one",  { ok: 39, warn: 0, waiting: 0, bad: 1 });',
  `</${TAG}></body></html>`,
].join("\n"));

fs.writeFileSync(path.join(WORK, "probe.mjs"), [
  "export default async function run(page) {",
  "  await page.waitForTimeout(700);",
  "  return await page.evaluate(() => {",
  "    const read = (id) => {",
  "      const root = document.getElementById(id);",
  '      const bar = root.querySelector(".verdict-bar");',
  "      return {",
  '        empty: root.querySelector(".verdict-bar-empty")',
  "                   ?.textContent?.trim() ?? null,",
  "        height: bar ? Math.round(bar.getBoundingClientRect().height) : null,",
  "        segs: bar ? [...bar.children].map((s) => ({",
  "          grow: Number(getComputedStyle(s).flexGrow),",
  "          fill: getComputedStyle(s).backgroundColor,",
  "          gap: getComputedStyle(s).borderRightWidth,",
  "          px: Math.round(s.getBoundingClientRect().width),",
  '          tip: s.getAttribute("title"),',
  "        })) : null,",
  '        aria: bar?.getAttribute("aria-label") ?? null,',
  '        words: [...root.querySelectorAll(".verdict-key")]',
  '                 .map((k) => k.textContent.replace(/\\s+/g, " ").trim()),',
  "      };",
  "    };",
  "    return {",
  '      full: read("full"), none: read("none"), one: read("one"),',
  '      boom: document.getElementById("boom").textContent.trim(),',
  "    };",
  "  });",
  "}",
].join("\n"));

const runner = String.raw`C:\Users\PC\.claude\skills\browser-automation\browser.mjs`;
let seen;
try {
  const raw = execFileSync(process.execPath, [
    runner, `file:///${path.join(WORK, "page.html").replace(/\\/g, "/")}`,
    "--script", path.join(WORK, "probe.mjs"),
  ], { encoding: "utf8", cwd: ROOT });
  const at = raw.indexOf("{", raw.indexOf("script "));
  seen = JSON.parse(raw.slice(at, raw.lastIndexOf("}") + 1));
} catch (e) {
  restore();
  console.log(`FAIL could not render the bar: ${String(e).split("\n")[0]}`);
  process.exit(1);
}
restore();
if (process.env.RX_RAW) console.log(JSON.stringify(seen, null, 1));

const want = paletteHexes("STATUS_LIGHT");
const rgb = (hex) => {
  const n = parseInt(hex.slice(1), 16);
  return `rgb(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255})`;
};
const bad = [];

if (seen.boom) {
  bad.push(`the page threw while drawing the bar: ${seen.boom.slice(0, 160)}`);
}
if (!Object.keys(want).length) {
  bad.push("no STATUS_LIGHT block in chartPalette, so there is nothing for a "
    + "bar and a badge to agree about.");
}

/* ------------------------------------------------- 1 & 2: shares and colours */
const full = seen.full;
if (!full.segs || full.segs.length !== 4) {
  bad.push(`counts of 4, 6, 2 and 5 drew ${full.segs?.length ?? 0} segments, `
    + `not four.`);
} else {
  const grows = full.segs.map((s) => s.grow);
  if (grows.join("/") !== "4/6/2/5") {
    bad.push(`the segments take ${grows.join("/")} of the width for counts of `
      + `4/6/2/5, so the bar is not the figures it was drawn from.`);
  }
  ["ok", "warn", "waiting", "bad"].forEach((tone, i) => {
    const expect = rgb(want[tone]);
    if (full.segs[i].fill !== expect) {
      bad.push(`the ${tone} segment is ${full.segs[i].fill} and the badge for `
        + `the same fact is ${expect}. One fact in two colours on one screen `
        + `is the fault this bar lives inside of.`);
    }
  });
  if (full.segs.slice(0, 3).some((s) => s.gap !== "2px")) {
    bad.push(`a segment has no 2px gap of surface after it, so two fills touch `
      + `and the eye puts the boundary in the wrong place.`);
  }
  if (full.height !== 8) bad.push(`the bar is ${full.height}px tall, not 8.`);
  if (!/4 answered in full/.test(full.aria ?? "")) {
    bad.push(`the bar's spoken label does not carry the counts: ${full.aria}`);
  }
  if (full.words.length !== 4) {
    bad.push(`${full.words.length} segments are named in words beneath, not 4. `
      + `Red against green is the pair a deuteranope cannot read, so the words `
      + `are not decoration - they are the encoding.`);
  }
  if (!/of 17 claims/.test(full.segs[0].tip ?? "")) {
    bad.push(`a segment's hover text does not say what it is a share of: `
      + `${full.segs[0].tip}`);
  }
}

/* ----------------------------------------------- 3: one claim, and no zeroes */
const one = seen.one;
if (!one.segs || one.segs.length !== 2) {
  bad.push(`39 answered and 1 refused drew ${one.segs?.length ?? 0} segments. `
    + `A count of zero must draw nothing: the 3px minimum that makes one `
    + `refusal in forty visible would also make none look like one.`);
} else if (one.segs[1].px < 3) {
  bad.push(`the single refused claim drew ${one.segs[1].px}px, which rounds `
    + `away to nothing - and that one claim is the reason to look.`);
}

/* -------------------------------------------------- 4: nothing is not a bar */
if (seen.none.segs) {
  bad.push(`a day with no claims drew a bar. There is no proportion of `
    + `nothing, and an empty strip looks exactly like one that has not loaded.`);
}
if (!seen.none.empty) {
  bad.push(`a day with no claims draws nothing and says nothing.`);
} else if (/^[-\u2013\u2014]$/.test(seen.none.empty)) {
  bad.push(`a day with no claims says "${seen.none.empty}" instead of saying `
    + `in words that nothing was sent.`);
}

if (process.env.RX_KEEP) console.log(`kept: ${WORK}`);
else fs.rmSync(WORK, { recursive: true, force: true });

if (bad.length) {
  for (const line of bad) console.log(`FAIL ${line}`);
  process.exit(PLANT ? 0 : 1);
}
if (PLANT) {
  console.log("PLANT NOT CAUGHT - a zero drew a segment and nothing noticed.");
  process.exit(1);
}
console.log("ok   the bar is the figures: four shares, the badge colours, a "
  + "2px gap, and words where there is nothing");
