/** A notification row holds its own text, and says how serious it is.
 *
 *  WHAT WAS REPORTED
 *
 *  "the notification items in /notifications should be designed well, right
 *  now some are on top of each other", and of the panel under the bell, "in
 *  the right end of that dropdown the items should end well there".
 *
 *  WHAT IT ACTUALLY WAS - ONE CAUSE, BOTH SURFACES
 *
 *  Both lists draw a row as <button>, so both inherited the base control
 *  rule in styles.css:
 *
 *      height: var(--control);   a hard 40px
 *      align-items: center;
 *      white-space: nowrap;
 *
 *  and neither row opted out of any of it. Measured before the fix, on the
 *  page and in the panel alike: every row 40px tall over 49px of content,
 *  centred - so a row's own text began 4px ABOVE its top edge and ended 5px
 *  BELOW its bottom one, painting over the row underneath. That is the
 *  reported overlap, and it was never about the data.
 *
 *  The same `nowrap` is the second report: in the 368px panel a long body
 *  could not wrap, so it laid out at its max-content 575px and ran 217px past
 *  the dropdown's right-hand edge.
 *
 *  WHY THIS IS MEASURED AND NOT READ
 *
 *  Because nothing in the markup is wrong. Every class, every element and
 *  every nesting is exactly what it should be, and the fault is three
 *  declarations inherited from a rule 22,000 lines away. Reading either
 *  component tells you nothing. Only laying it out and comparing where the
 *  text paints against where the row is finds it - which is the lesson of
 *  `a-sentence-stays-inside-its-row.mjs`, whose shape this borrows.
 *
 *  THE SERIOUSNESS, AND THE BUG UNDER IT
 *
 *  Also checked here, because it is the other half of the same report ("their
 *  color in their left should indicate the seriousness in color coding and
 *  that end should have sharp corners").
 *
 *  Three producers write `urgency` in two vocabularies - transfer_notes and
 *  stock_watch say "needs_attention", hr_diary says "urgent" - and both
 *  readers tested one word. So every HR warning raised at `urgent` drew as
 *  ordinary: a lapsed practising certificate, an unrun payroll, an unanswered
 *  leave request. Check 4 reads the producers and fails if any word they
 *  write is missing from notificationTone.ts, so that cannot come back
 *  quietly the next time a producer is added.
 */
import {
  mkdtempSync, writeFileSync, readFileSync, readdirSync, existsSync,
} from "node:fs";
import { tmpdir, homedir } from "node:os";
import { join } from "node:path";
import { pathToFileURL } from "node:url";
import { createRequire } from "node:module";

/** The browser this machine actually has one of.
 *
 *  SCANNED, not hardcoded. The sibling guard names
 *  `danielsanmedium.dscodegpt-3.24.84`, and that extension has since been
 *  updated three times - so it falls through to `playwright-core`, which is
 *  installed here with no browser downloaded, and dies on an install banner.
 *  A guard that cannot start is a guard that is passing by never running.
 */
function theBrowser() {
  const roots = [];
  for (const base of [join(homedir(), ".vscode-server/extensions"),
                      join(homedir(), ".vscode/extensions")]) {
    if (!existsSync(base)) continue;
    const dirs = readdirSync(base)
      .filter((d) => d.startsWith("danielsanmedium.dscodegpt-"))
      .sort((a, b) => a.localeCompare(b, undefined,
        { numeric: true, sensitivity: "base" }));
    if (dirs.length) roots.push(join(base, dirs[dirs.length - 1], "standalone") + "/");
  }
  roots.push(process.cwd() + "/");
  for (const root of roots) {
    try {
      const mod = createRequire(root)("patchright");
      const got = mod?.chromium ?? mod?.default?.chromium;
      if (got) return got;
    } catch { /* try the next */ }
  }
  throw new Error("No chromium on this machine. Checked:\n  " + roots.join("\n  "));
}
const chromium = theBrowser();

/** `channel: "chromium"`, as the browser-automation skill launches it: the
 *  bundled headless shell is not downloaded on this machine. */
const LAUNCH = { headless: true, channel: "chromium",
                 args: ["--no-sandbox", "--disable-dev-shm-usage"] };

const ROOT = new URL("..", import.meta.url).pathname.replace(/^\//, "");
const CSS = join(ROOT, "frontend", "src", "styles.css");
const TONE = join(ROOT, "frontend", "src", "notificationTone.ts");
const BELL = join(ROOT, "frontend", "src", "components", "NotificationBell.tsx");
const PAGE = join(ROOT, "frontend", "src", "pages", "Notifications.tsx");
const SERVICES = join(ROOT, "backend", "app", "services");

/** Long enough to need two lines in the panel and to overflow it unwrapped. */
const BODY = "Chinamano sent 14 packs of AMOXICILLIN 500MG CAPS and Lobengula "
  + "counted 12. The difference is waiting to be settled by somebody who can "
  + "write it off or chase it, and until then the stock sits against neither "
  + "branch.";
const TITLE = "Lobengula counted in 12 lines and 2 are short on AMOXICILLIN "
  + "500MG CAPS, which is a long title by any standard";

const LEVELS = ["is-urgent", "is-attention", "is-ordinary"];

function noteRows() {
  return LEVELS.map((level, i) => `
    <button class="note-row ${level}${i < 2 ? " note-unread" : ""}">
      <span class="note-main">
        <span class="note-title">${TITLE}</span>
        <span class="note-body">${BODY}</span>
      </span>
      <span class="note-when">14:22</span>
    </button>`).join("");
}

function bellRows() {
  return LEVELS.map((level) => `
    <div class="bell-item ${level}">
      <button class="bell-row bell-unread">
        <span class="bell-title">${TITLE}</span>
        <span class="bell-body">${BODY}</span>
        <span class="bell-when">2 hours ago</span>
      </button>
      <button class="bell-dismiss">x</button>
    </div>`).join("");
}

/** Both surfaces, in both themes - the state colours differ between them. */
function page(css, theme) {
  return `<!doctype html><html data-theme="${theme}"><head><meta charset="utf-8">
  <style>${css}</style><style>body{margin:0;padding:0}</style></head><body>
  <div class="page" style="width:980px">
    <div class="card note-list" id="wide">${noteRows()}</div>
  </div>
  <div class="page" style="width:520px">
    <div class="card note-list" id="narrow">${noteRows()}</div>
  </div>
  <div class="bell-wrap" style="position:static">
    <div class="bell-panel" style="position:static">
      <div class="bell-head"><strong>Notifications</strong></div>
      <div class="bell-list">${bellRows()}</div>
      <div class="bell-foot"><button class="linkish">See everything</button></div>
    </div>
  </div></body></html>`;
}

async function measure(css, theme) {
  const dir = mkdtempSync(join(tmpdir(), "rx-notif-"));
  const file = join(dir, "harness.html");
  writeFileSync(file, page(css, theme), "utf8");
  const browser = await chromium.launch(LAUNCH);
  try {
    const tab = await browser.newPage({ viewport: { width: 1280, height: 1400 } });
    await tab.goto(pathToFileURL(file).href, { waitUntil: "load" });
    return await tab.evaluate(() => {
      const out = { escapes: [], spills: [], crushed: [], cut: [],
                    bars: [], squares: [] };
      const r = (el) => el.getBoundingClientRect();

      for (const [what, sel, kids] of [
        ["page", ".note-row", ".note-title, .note-body, .note-when"],
        ["panel", ".bell-row", ".bell-title, .bell-body, .bell-when"],
      ]) {
        [...document.querySelectorAll(sel)].forEach((row, i) => {
          const box = r(row);
          for (const kid of row.querySelectorAll(kids)) {
            const k = r(kid);
            // A row that is shorter than its own text does not clip it: the
            // text paints out of both ends and over the neighbours. This is
            // the overlap, measured where it happens.
            const over = Math.round(box.top - k.top);
            const under = Math.round(k.bottom - box.bottom);
            if (over > 1 || under > 1) {
              out.escapes.push(`${what} row ${i}: .${kid.className} paints `
                + `${Math.max(over, under)}px outside the row, so it lands on `
                + `the row ${over > under ? "above" : "below"} it.`);
            }
            if (Math.round(k.right - box.right) > 1) {
              out.spills.push(`${what} row ${i}: .${kid.className} runs `
                + `${Math.round(k.right - box.right)}px past the right-hand `
                + `edge of its row.`);
            }

            // AND IT MUST STILL BE THERE AT ALL, which is the half the
            // overflow check cannot see.
            //
            // Over-constrain the row - put it back on the base control's
            // 40px - and these children do not overflow it. They are flex
            // items on the column axis, `overflow: hidden` zeroes their
            // automatic minimum size, so they SHRINK: measured at height 0
            // for the title and the body, with only the timestamp left. The
            // row renders as a strip with a time on it and no notification.
            // Nothing paints outside, so every measurement above calls that
            // perfect.
            if (kid.textContent.trim() && Math.round(k.height) === 0) {
              out.crushed.push(`${what} row ${i}: .${kid.className} is `
                + `crushed to no height at all - its words are not shown. `
                + `The row is shorter than what it holds.`);
            }

            // AND WHAT IS CUT MUST SAY SO. With `white-space` left to the
            // base control the body is one unwrappable line, `overflow:
            // hidden` cuts it mid-letter, and the line clamp never fires
            // because there was only ever one line to clamp. Measured: 786px
            // of sentence shown through a 306px window with `text-overflow:
            // clip`. Nothing paints outside that either.
            if (kid.scrollWidth > kid.clientWidth + 1 && kid.clientWidth
                && getComputedStyle(kid).textOverflow !== "ellipsis") {
              out.cut.push(`${what} row ${i}: .${kid.className} shows `
                + `${kid.clientWidth}px of ${kid.scrollWidth}px and has no `
                + `text-overflow, so the sentence stops mid-letter with `
                + `nothing to say it continues.`);
            }
          }
        });
      }

      // The seriousness bar: one per row, square, and a different colour per
      // level. Read off ::before, which is what actually paints it.
      for (const sel of [".note-row", ".bell-row"]) {
        for (const el of document.querySelectorAll(sel)) {
          const cs = getComputedStyle(el, "::before");
          const level = (el.closest("[class*='is-']") || el).className
            .split(/\s+/).find((c) => c.startsWith("is-")) || "none";
          out.bars.push({
            where: sel, level,
            width: parseFloat(cs.width) || 0,
            colour: cs.backgroundColor,
            radius: cs.borderTopLeftRadius + " " + cs.borderBottomLeftRadius,
          });
        }
      }

      // And the box around them is square at that end, or the first and last
      // bar curve away from the edge they are supposed to be sitting on.
      for (const sel of [".note-list", ".bell-panel"]) {
        const el = document.querySelector(sel);
        const cs = getComputedStyle(el);
        out.squares.push({ sel,
          top: cs.borderTopLeftRadius, bottom: cs.borderBottomLeftRadius });
      }
      return out;
    });
  } finally {
    await browser.close();
  }
}

/** Every urgency word the backend actually writes. */
function wordsWritten() {
  const said = new Set();
  for (const name of readdirSync(SERVICES)) {
    if (!name.endsWith(".py")) continue;
    const src = source(join(SERVICES, name));
    for (const m of src.matchAll(/urgency["']?\s*[:=]\s*["'](\w+)["']/g))
      said.add(m[1]);
    // hr_diary builds the word in a conditional and passes it through.
    for (const m of src.matchAll(/["']urgency["']\s*:\s*["'](\w+)["']/g))
      said.add(m[1]);
    for (const m of src.matchAll(/["']urgency["']\s*:\s*["'](\w+)["']\s+if/g))
      said.add(m[1]);
  }
  return said;
}

/** The source files, so a plant can swap one out without touching disk. */
const SWAPPED = new Map();
function source(path) {
  return SWAPPED.get(path) ?? readFileSync(path, "utf8");
}

async function faults(css) {
  const bad = [];

  for (const theme of ["light", "dark"]) {
    const got = await measure(css, theme);
    for (const line of got.escapes) bad.push(`[${theme}] ${line}`);
    for (const line of got.spills) bad.push(`[${theme}] ${line}`);
    for (const line of got.crushed) bad.push(`[${theme}] ${line}`);
    for (const line of got.cut) bad.push(`[${theme}] ${line}`);

    for (const bar of got.bars) {
      if (bar.width < 2) {
        bad.push(`[${theme}] ${bar.where} ${bar.level}: the seriousness bar `
          + `is ${bar.width}px wide, which is no colour coding at all.`);
      }
      // SHARP, which is the ask. A radius here curves the strip away from the
      // edge at both ends and leaves it reading as a sliver of nothing.
      if (!/^0px 0px$/.test(bar.radius)) {
        bad.push(`[${theme}] ${bar.where} ${bar.level}: the bar's corners are `
          + `${bar.radius}, not sharp.`);
      }
    }

    for (const where of [".note-row", ".bell-row"]) {
      const mine = got.bars.filter((b) => b.where === where);
      const colours = new Set(mine.map((b) => b.colour));
      if (colours.size < LEVELS.length) {
        bad.push(`[${theme}] ${where}: ${LEVELS.length} levels of seriousness `
          + `draw in ${colours.size} colour(s) - ${[...colours].join(", ")}. `
          + `A level nobody can tell apart is not a level.`);
      }
    }

    for (const box of got.squares) {
      if (box.top !== "0px" || box.bottom !== "0px") {
        bad.push(`[${theme}] ${box.sel} is rounded at the coloured end `
          + `(${box.top} / ${box.bottom}), so the first and last bar curve `
          + `away from the edge.`);
      }
    }
  }

  // 4. EVERY WORD A PRODUCER WRITES IS A WORD THE SCREEN KNOWS.
  const tone = source(TONE);
  const mapped = new Set(
    [...tone.matchAll(/^\s{2}(\w+):\s*"(urgent|attention|ordinary)"/gm)]
      .map((m) => m[1]));
  for (const word of wordsWritten()) {
    if (!mapped.has(word)) {
      bad.push(`a producer writes urgency "${word}" and notificationTone.ts `
        + `does not map it, so it falls to ordinary and draws like news. `
        + `This is exactly how every hr_diary "urgent" was rendered flat.`);
    }
  }

  // 5. AND BOTH SURFACES ASK IT, rather than testing one word themselves.
  for (const [what, path] of [["the bell", BELL], ["the page", PAGE]]) {
    const src = source(path);
    if (!src.includes("seriousClass(")) {
      bad.push(`${what} does not call seriousClass(), so whatever colour the `
        + `stylesheet offers, no row is given a level.`);
    }
    const code = src.replace(/\/\*[\s\S]*?\*\//g, "")
                    .split("\n").filter((l) => !l.trim().startsWith("//"))
                    .join("\n");
    if (/urgency\s*===/.test(code)) {
      bad.push(`${what} still tests urgency against a literal, which is the `
        + `one-word test that lost every hr_diary "urgent".`);
    }
  }

  // 6. AND THE PANEL HOLDS ONLY WHAT IS STILL WAITING.
  const bell = source(BELL);
  if (!bell.includes("/api/notifications?unread_only=true")) {
    bad.push("the bell asks for the whole feed, so a notification somebody "
      + "has already dealt with stays in the dropdown under a badge that "
      + "does not count it.");
  }
  if (!/className="bell-dismiss"/.test(bell)) {
    bad.push("there is no mark-as-opened button on a dropdown row, so the "
      + "only way to clear one is to go to the page it points at.");
  }

  return bad;
}

const css = readFileSync(CSS, "utf8");

if (process.argv.includes("--plant")) {
  const which = process.argv[process.argv.indexOf("--plant") + 1] || "height";
  const PLANTS = {
    // Put the row back on the base control's fixed height. This is the
    // reported bug, exactly.
    height: [
      "  height: auto; min-height: 0;        /* OFF the 40px control height */",
      "  /* height left to the base control */"],
    // And back on its nowrap, which is the dropdown's right-hand edge.
    nowrap: [
      "  white-space: normal;                /* OFF nowrap */",
      "  /* white-space left to the base control */"],
    // Round the bar, which is what the row's old --r-sm did to it.
    round: [
      "  width: 4px; border-radius: 0;",
      "  width: 4px; border-radius: var(--r-sm);"],
    // One colour for every level, which is what testing one word gave.
    flat: [
      ".note-row.is-urgent,    .bell-item.is-urgent    { --seriousness: var(--danger); }",
      ".note-row.is-urgent,    .bell-item.is-urgent    { --seriousness: var(--info); }"],
    // THE ORIGINAL BUG: the screen stops knowing a word a producer writes.
    tone: [`  urgent: "urgent",`, `  /* urgent is no longer mapped */`, TONE],
    // And the dropdown goes back to holding what has been dealt with.
    feed: ['"/api/notifications?unread_only=true"',
           '"/api/notifications"', BELL],
  };
  const [from, to, file] = PLANTS[which] || [];
  if (!from) {
    console.log(`PLANT NOT KNOWN: ${which}. One of ${Object.keys(PLANTS)}`);
    process.exit(1);
  }
  const was = file ? readFileSync(file, "utf8") : css;
  if (!was.includes(from)) {
    console.log(`PLANT NOT APPLIED - what "${which}" plants against has moved`);
    process.exit(1);
  }
  if (file) SWAPPED.set(file, was.replace(from, to));
  const bad = await faults(file ? css : css.replace(from, to));
  if (!bad.length) {
    console.log(`PLANT NOT CAUGHT - "${which}" changed nothing this measures`);
    process.exit(1);
  }
  console.log(`plant "${which}" caught:`);
  console.log("   " + bad[0]);
  process.exit(0);
}

const bad = await faults(css);
if (!bad.length) {
  console.log("ok   notification rows hold their own text, and their left "
            + "edge says how serious each one is");
  process.exit(0);
}
for (const line of bad) console.log(`FAIL ${line}`);
process.exit(1);
