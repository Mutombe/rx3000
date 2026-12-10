/** A claim recorded by hand never passes for one the funder answered us.
 *
 *  WHAT A MANUAL CLAIM IS, AND WHY IT IS DANGEROUS ON A SCREEN
 *
 *  The pharmacy raised it on NH263's own platform and typed the answer in
 *  here. So it is genuinely answered - the funder allowed money and the
 *  patient owes the rest - and genuinely unverified by anything in this
 *  building. Both halves have to reach the reader, because six weeks later,
 *  looking at a short payment, "who said the aid paid 525" has exactly one
 *  answer and it is a person.
 *
 *  THE ORDERING BUG THIS EXISTS FOR
 *
 *  `ClaimCapture.badge` already had a rule: with nothing from the funder, an
 *  approved claim reads "Nobody was asked". That rule is right and it is
 *  wrong here - our gateway was never asked, so `from_the_funder` is false,
 *  and a manual claim would be headed "Nobody was asked" over figures a
 *  funder really did pay. The fix is one branch ABOVE that one, and it is
 *  only correct because of where it sits. Move it two lines down and every
 *  check still passes except the behaviour.
 *
 *  So check 1 is about ORDER, which is not something a type or a test of the
 *  happy path can see.
 *
 *  AND THE FOURTH BUTTON THAT DID NOT FIT
 *
 *  `.fin-aid-when` is a grid of equal columns whose width is written in the
 *  stylesheet and whose column COUNT is written in the markup - the exact
 *  fault its own comment describes, from when the third button was added.
 *  Adding "Manual" divided 19rem into 73px columns where "Hold the claim"
 *  needs 75, and the buttons are `white-space: nowrap`, so it was cut by two
 *  pixels rather than wrapped. Measured here at four dialog widths so the
 *  fifth button cannot do it again quietly.
 */
import { mkdtempSync, writeFileSync, readFileSync, readdirSync, existsSync }
  from "node:fs";
import { tmpdir, homedir } from "node:os";
import { join } from "node:path";
import { pathToFileURL } from "node:url";
import { createRequire } from "node:module";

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
    } catch { /* next */ }
  }
  throw new Error("No chromium on this machine. Checked:\n  " + roots.join("\n  "));
}
const chromium = theBrowser();
const LAUNCH = { headless: true, channel: "chromium",
                 args: ["--no-sandbox", "--disable-dev-shm-usage"] };

const ROOT = new URL("..", import.meta.url).pathname.replace(/^\//, "");
const CSS = join(ROOT, "frontend", "src", "styles.css");
const CAPTURE = join(ROOT, "frontend", "src", "components", "ClaimCapture.tsx");
const CONSOLE = join(ROOT, "frontend", "src", "pages", "Dispense.tsx");
const ENGINE = join(ROOT, "backend", "app", "services", "claims_engine.py");
const ROUTER = join(ROOT, "backend", "app", "routers", "prescriptions_router.py");

const SWAPPED = new Map();
const source = (path) => SWAPPED.get(path) ?? readFileSync(path, "utf8");

/** Source with its comments gone.
 *
 *  Every claim below is about what the code DOES, and these files explain at
 *  length what they used to do - quoting the very words being checked for. A
 *  guard that reads its own explanation passes on a file reverted to the
 *  fault it describes.
 */
function bare(src) {
  let out = src.replace(/\/\*[\s\S]*?\*\//g, "");
  out = out.split("\n").filter((l) => !l.trim().startsWith("//"))
           .map((l) => l.replace(/\s+\/\/.*$/, "")).join("\n");
  return out;
}

function pyBare(src) {
  let out = src.replace(/"""[\s\S]*?"""/g, "");
  out = out.split("\n").filter((l) => !l.trim().startsWith("#"))
           .map((l) => l.replace(/\s+#.*$/, "")).join("\n");
  return out;
}

/** The claim result's `standing()`, lifted out of the .tsx and made callable.
 *
 *  It takes one argument, returns `{tone, word}`, imports nothing and touches
 *  no React, so it can be run on its own - which is the only way to tell a
 *  branch that is in the right place from one that is in the right place and
 *  dead. Returns the function, or a sentence saying why not.
 */
function theBadge(src) {
  const from = src.indexOf("function standing(");
  if (from < 0) return "there is no `standing()` in ClaimCapture.tsx";
  // To the closing brace in column 0, which is how this file writes them.
  const end = src.indexOf("\n}", from);
  if (end < 0) return "`standing()` has no closing brace in column 0";
  const body = src.slice(from, end + 2)
    // Its one type annotation. Nothing else in it is TypeScript.
    .replace("function standing(c: Capture): { tone: string; word: string }",
             "function standing(c)");
  if (/:\s*(string|number|boolean|Capture)\b/.test(body)) {
    return "`standing()` has grown type annotations this cannot strip, so it "
         + "can no longer be run here - widen the strip or export it";
  }
  try {
    // eslint-disable-next-line no-new-func
    return new Function(`${body}; return standing;`)();
  } catch (err) {
    return `\`standing()\` could not be evaluated: ${err.message}`;
  }
}

const WIDTHS = [600, 680, 760, 900];

function page(css) {
  const seg = `
    <div class="seg fin-aid-when" role="radiogroup">
      <button type="button">Claim now</button>
      <button type="button">Hold the claim</button>
      <button type="button">Not this time</button>
      <button type="button" class="is-manual on">Manual</button>
    </div>`;
  const rows = WIDTHS.map((w) => `
    <div class="modal disp-finish" style="width:${w}px">
      <div class="fin-aid">
        <div class="fin-aid-row probe" data-at="${w} plain">${seg}</div>
        <div class="fin-aid-row probe" data-at="${w} with a reason">${seg}
          <input class="fin-aid-reason"
                 placeholder="Why it was done by hand. Switch down, scheme not routed…">
        </div>
      </div>
    </div>`).join("");
  return `<!doctype html><html data-theme="light"><head><meta charset="utf-8">
    <style>${css}</style></head><body>${rows}</body></html>`;
}

async function measure(css) {
  const dir = mkdtempSync(join(tmpdir(), "rx-manual-"));
  const file = join(dir, "harness.html");
  writeFileSync(file, page(css), "utf8");
  const browser = await chromium.launch(LAUNCH);
  try {
    const tab = await browser.newPage({ viewport: { width: 1280, height: 1200 } });
    await tab.goto(pathToFileURL(file).href, { waitUntil: "load" });
    return await tab.evaluate(() => {
      const out = [];
      for (const row of document.querySelectorAll(".probe")) {
        const box = row.getBoundingClientRect();
        for (const b of row.querySelectorAll(".fin-aid-when button")) {
          const r = b.getBoundingClientRect();
          out.push({
            at: row.dataset.at,
            text: b.textContent.trim(),
            shows: Math.round(b.clientWidth),
            needs: Math.round(b.scrollWidth),
            // nowrap, so an over-long label is CUT, not wrapped - and a cut
            // with no ellipsis is a word that silently loses its last letters.
            cut: b.scrollWidth > b.clientWidth + 1,
            ellipsis: getComputedStyle(b).textOverflow === "ellipsis",
            past: Math.round(r.right - box.right),
          });
        }
      }
      return out;
    });
  } finally {
    await browser.close();
  }
}

async function faults(css) {
  const bad = [];

  // ---- 1. THE BADGE, RUN RATHER THAN READ.
  //
  // A first version of this compared where `recorded_by_hand` appears
  // against where `from_the_funder` does, and a plant of `if (false &&
  // c.recorded_by_hand)` sailed past it: the branch was dead and every
  // string the check looked for was still in the file, in the right order.
  // That is the same shape as the plant that short-circuited a call whose
  // text a check was matching, and the answer is the same - call the thing.
  //
  // `standing` is pure: one argument, no imports, no React. So it is sliced
  // out, its one type annotation removed, and ACTUALLY EVALUATED against
  // the three claims that matter.
  const cap = source(CAPTURE);
  const verdict = theBadge(cap);
  if (typeof verdict !== "function") {
    bad.push(`the claim result's badge function could not be read, so none `
      + `of what it decides is checked here: ${verdict}`);
  } else {
    const manual = { status: "partial", recorded_by_hand: true,
                     from_the_funder: false };
    const nobody = { status: "partial", recorded_by_hand: false,
                     from_the_funder: false };
    const real = { status: "approved", recorded_by_hand: false,
                   from_the_funder: true };
    const said = verdict(manual);
    if (/nobody was asked/i.test(said.word)) {
      bad.push("a claim recorded by hand is headed \"Nobody was asked\" - "
        + "over money a funder really did pay. `from_the_funder` is being "
        + "read before `recorded_by_hand`, and the order is the whole fix.");
    } else if (!/by hand/i.test(said.word)) {
      bad.push(`a claim recorded by hand is headed "${said.word}", which `
        + `does not say a person typed it in off another screen. Six weeks `
        + `later that is the first thing anybody needs to know.`);
    }
    if (said.tone === "is-paid") {
      bad.push("a claim recorded by hand wears the green of one our switch "
        + "got an answer to. Nothing in this building verified it.");
    }
    // AND THE RULES IT SITS ABOVE MUST STILL WORK. A branch inserted at the
    // top is the easiest possible way to swallow the two below it.
    if (!/nobody was asked/i.test(verdict(nobody).word)) {
      bad.push(`a claim nothing was ever asked about now reads `
        + `"${verdict(nobody).word}" - the manual branch has swallowed the `
        + `rule underneath it.`);
    }
    if (!/accepted/i.test(verdict(real).word)) {
      bad.push(`a claim the funder actually accepted now reads `
        + `"${verdict(real).word}".`);
    }
  }

  // ---- 2. AN UNTICKED LINE IS NEVER GIVEN AN AMOUNT.
  const con = bare(source(CONSOLE));
  if (!/paid_by_line:/.test(con)) {
    bad.push("the console never sends `paid_by_line`, so nothing the "
      + "dispenser types about what the funder paid reaches the server.");
  } else {
    const block = con.slice(con.indexOf("paid_by_line:"),
                            con.indexOf("paid_by_line:") + 420);
    if (!/!i\.no_claim/.test(block)) {
      bad.push("the amounts sent to the server are not filtered by the tick, "
        + "so a medicine the dispenser took OFF the aid can still carry a "
        + "figure the funder never paid for it.");
    }
    if (!/!==\s*""/.test(block) && !/\.trim\(\)\s*!==/.test(block)) {
      bad.push("a line with nothing typed in it is sent anyway, so \"nobody "
        + "has filled this in\" reaches the server as a figure and becomes "
        + "indistinguishable from the funder refusing the line.");
    }
  }
  if (!/Record \$\{items\.length\}/.test(con)) {
    bad.push("the action still says Dispense on a manual claim. Nothing is "
      + "being decided here - the funder answered it elsewhere - and the "
      + "word is the only thing that says so.");
  }

  // ---- 3. THE SERVER SENDS NOTHING ON THIS PATH, EVER.
  const engine = pyBare(source(ENGINE));
  const body = engine.slice(engine.indexOf("def record_by_hand"),
                            engine.indexOf("def _recorded_said"));
  if (!body) {
    bad.push("there is no `record_by_hand`, so there is nothing to record a "
      + "manual claim with.");
  } else {
    for (const sending of ["gateway", "submit_claim", "_attempt", "send("]) {
      if (body.includes(sending)) {
        bad.push(`record_by_hand reaches \`${sending}\`. The funder already `
          + `has this claim; sending it again is a duplicate against the `
          + `member's benefit.`);
      }
    }
    if (!/currency\.to_base/.test(body)) {
      bad.push("record_by_hand never converts the funder's share back to the "
        + "shop's money. What is typed is in the fund's currency and the till "
        + "is in the base - on a ZiG fund that is a 35x error in the "
        + "patient's favour or the pharmacy's.");
    }
  }
  const router = pyBare(source(ROUTER));
  if (!/claim\.record_by_hand/.test(router)) {
    bad.push("recording a claim by hand is not gated on a capability, so "
      + "anybody who can dispense can decide a medical aid paid 40 dollars.");
  }
  if (!/if body\.claim\.manual:/.test(router)) {
    bad.push("the dispensing path has no branch for a manual claim, so the "
      + "flag is accepted and ignored and the claim goes to the switch.");
  }

  // ---- 4. AND THE FOUR BUTTONS FIT.
  for (const b of await measure(css)) {
    if (b.cut && !b.ellipsis) {
      bad.push(`"${b.text}" (${b.at}) shows ${b.shows}px of ${b.needs}px and `
        + `has no ellipsis, so it is cut mid-word on the row somebody reads `
        + `to decide what happens to a claim.`);
    }
    if (b.past > 1) {
      bad.push(`"${b.text}" (${b.at}) paints ${b.past}px past the right edge `
        + `of its row.`);
    }
  }
  return bad;
}

const css = readFileSync(CSS, "utf8");

const PLANTS = {
  // THE ORDERING BUG, which is the one this guard is really for.
  order: [CAPTURE,
    "  if (c.recorded_by_hand) {",
    "  if (false && c.recorded_by_hand) {"],
  // THE OTHER WAY THE NEW BRANCH GOES WRONG: it is in the right place and
  // catches too much, so the two rules underneath it never run again.
  swallow: [CAPTURE,
    "  if (c.recorded_by_hand) {",
    "  if (true || c.recorded_by_hand) {"],
  // The segment back to the width three buttons needed.
  narrow: [CSS,
    ".fin-aid-row:has(.fin-aid-reason) .fin-aid-when { flex: 0 0 22rem; }",
    ".fin-aid-row:has(.fin-aid-reason) .fin-aid-when { flex: 0 0 19rem; }"],
  // A blank field sent as a figure.
  blank: [CONSOLE,
    "                                 && (paidByLine[i.product.id] ?? \"\").trim() !== \"\")",
    "                                 )"],
  // The conversion dropped - the 35x fault.
  money: [ENGINE,
    "    theirs = (allowed if rate == 1.0\n"
    + "              else currency.to_base(allowed, code, rate))",
    "    theirs = allowed"],
  // The gate taken off.
  ungated: [ROUTER,
    "            decision = _permissions.check(db, user, \"claim.record_by_hand\")",
    "            decision = {\"allowed\": True, \"why\": \"\"}"],
};

if (process.argv.includes("--plant")) {
  const which = process.argv[process.argv.indexOf("--plant") + 1] || "";
  const [file, from, to] = PLANTS[which] || [];
  if (!file) {
    console.log(`PLANT NOT KNOWN: ${which}. One of ${Object.keys(PLANTS)}`);
    process.exit(1);
  }
  // The repo is CRLF and the plants are written with \n.
  const was = readFileSync(file, "utf8");
  const flat = was.replace(/\r\n/g, "\n");
  if (!flat.includes(from)) {
    console.log(`PLANT NOT APPLIED - what "${which}" plants against has moved`);
    process.exit(1);
  }
  SWAPPED.set(file, flat.replace(from, to));
  const bad = await faults(file === CSS ? SWAPPED.get(CSS) : css);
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
  console.log("ok   a manual claim says who worked it out, sends nothing, "
            + "and its four buttons fit");
  process.exit(0);
}
for (const line of bad) console.log(`FAIL ${line}`);
process.exit(1);
