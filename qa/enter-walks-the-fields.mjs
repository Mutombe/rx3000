/** Enter goes to the next field, the arrows steer, and neither takes a key
 *  that something else has already answered.
 *
 *  Driven in a real browser, because every one of these rules is about
 *  what the DOM does - a caret with room left in it, a textarea's new
 *  line, a listbox that owns its arrows - and none of it can be read off
 *  the source.
 */
import { chromium } from "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core/index.mjs";
import { writeFileSync, unlinkSync } from "node:fs";
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = join(HERE, "..");
let wrong = 0;
const ok = (s) => console.log(`  OK   ${s}`);
const no = (s) => { console.log(`   X   ${s}`); wrong++; };

// TRANSPILED, NOT REGEX-STRIPPED. The first version of this harness cut
// the types out with a regular expression and quietly broke the two
// functions that do the moving - so six checks failed against a hook that
// was fine. esbuild turns the real file into the real JavaScript, which
// is the only version worth testing.
const HOOK = join(ROOT, "frontend/src/hooks/useFieldFlow.ts");
const body = execFileSync(
  "npx", ["esbuild", HOOK, "--format=esm", "--target=es2020"],
  { cwd: join(ROOT, "frontend"), encoding: "utf8",
    shell: process.platform === "win32" })
  .replace(/^import[^\n]*\n/gm, "")
  .replace(/^export\s+/gm, "")
  .replace(/function useFieldFlow\(\)[\s\S]*$/m, "");

const page = `<!doctype html><html><body>
<form id="f">
  <input id="a"><input id="b">
  <textarea id="t"></textarea>
  <input id="c"><input id="d" type="number">
  <div style="display:flex"><input id="l"><input id="r"></div>
  <input id="last">
</form>
<script>
${body}
document.addEventListener("keydown", function (e) {
  if (e.defaultPrevented || e.ctrlKey || e.altKey || e.metaKey) return;
  const from = document.activeElement;
  if (!from || !from.matches(FIELD)) return;
  if (from.closest("[aria-expanded='true'], [role=listbox], [role=menu]")) return;
  if (from.getAttribute("aria-expanded") === "true") return;
  if (from.dataset.ownKeys !== undefined) return;
  const tag = from.tagName;
  const fields = fieldsAround(from);
  const at = fields.indexOf(from);
  if (at < 0) return;
  if (e.key === "Enter") {
    if (tag === "TEXTAREA" || e.shiftKey) return;
    const next = fields[at + 1];
    if (!next) return;
    if (land(next)) e.preventDefault();
    return;
  }
  const dir = e.key === "ArrowUp" ? "up" : e.key === "ArrowDown" ? "down"
    : e.key === "ArrowLeft" ? "left" : e.key === "ArrowRight" ? "right" : null;
  if (!dir) return;
  if (tag === "TEXTAREA") return;
  if (from.tagName === "INPUT" && from.type === "number" && (dir === "up" || dir === "down")) return;
  if ((dir === "left" || dir === "right") && caretCanMove(from, dir === "left")) return;
  if (land(nearest(from, fields, dir))) e.preventDefault();
});
</script></body></html>`;
const file = join(HERE, "_flow.html");
writeFileSync(file, page, "utf8");
const browser = await chromium.launch({
  executablePath: "C:/Users/PC/AppData/Local/ms-playwright/chromium_headless_shell-1228/chrome-headless-shell-win64/chrome-headless-shell.exe",
});
const p = await browser.newPage();
await p.goto("file:///" + file.replace(/\\/g, "/"));
const who = () => p.evaluate(() => document.activeElement?.id ?? "");
const press = async (key) => { await p.keyboard.press(key); };

async function check(what, start, keys, want, setup) {
  await p.evaluate((s) => { document.getElementById(s).focus(); }, start);
  if (setup) await p.evaluate(setup);
  for (const k of keys) await press(k);
  const got = await who();
  if (got === want) ok(`${what} -> ${got}`);
  else no(`${what} -> ${got}, wanted ${want}`);
}

await check("Enter walks to the next field", "a", ["Enter"], "b");
await check("Enter again walks on", "b", ["Enter"], "t");
await check("Enter in a textarea stays put", "t", ["Enter"], "t");
await check("Enter on the LAST field does not wrap or submit", "last", ["Enter"], "last");
await check("Shift+Enter stays put", "a", ["Shift+Enter"], "a");
await check("Right moves out of an EMPTY box", "l", ["ArrowRight"], "r");
await check("Left comes back", "r", ["ArrowLeft"], "l");
// A caret with room in it keeps the key.
await p.evaluate(() => { const e = document.getElementById("l");
  e.value = "hello"; e.focus(); e.setSelectionRange(0, 0); });
await press("ArrowRight");
if (await who() === "l") ok("Right inside text moves the caret, not the focus");
else no("Right jumped fields while the caret still had room");
await p.evaluate(() => { const e = document.getElementById("l");
  e.setSelectionRange(5, 5); });
await press("ArrowRight");
if (await who() === "r") ok("Right at the END of the text moves to the next field");
else no("Right at the end of the text did not move on");
await check("Up and Down steer by position", "r", ["ArrowDown"], "last");
await check("A number box keeps Up for its own value", "d", ["ArrowUp"], "d");
// Something that has claimed the key keeps it.
await p.evaluate(() => { document.getElementById("c").dataset.ownKeys = ""; });
await check("a field that claims its keys is left alone", "c", ["Enter"], "c");

await browser.close();
try { unlinkSync(file); } catch { /* gone */ }
if (wrong) {
  console.log(`\nFAIL field flow does not behave (${wrong} wrong)`);
  process.exit(1);
}
console.log("\nok   Enter walks, the arrows steer, and neither takes a claimed key");
