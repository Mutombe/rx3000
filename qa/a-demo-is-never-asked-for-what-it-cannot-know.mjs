/** Every prompt that asks a demo visitor for a code tells them the code.
 *
 *      node qa/a-demo-is-never-asked-for-what-it-cannot-know.mjs
 *      (needs the app on 5180 and its api behind it)
 *
 *  THE FAULT THIS EXISTS FOR
 *
 *  A demo account is issued a session, not credentials, and `demo.start` gives
 *  it the demonstration PIN so the protected actions can be shown at all. That
 *  code being set has a second consequence nobody traced: `/api/auth/pin`
 *  answers `pin_set: true`, so the till lock arms for a visitor exactly as it
 *  does for a pharmacist. Five quiet minutes on the till or the dispensary and
 *  a person evaluating the product was shown four empty boxes, asked for a
 *  code that exists, that they had never been told, that they could not guess
 *  and could not change.
 *
 *  The step-up dialog had already solved this and says the code on itself. The
 *  lock did not, because the two prompts had no reason to know about each
 *  other. That is the shape of the bug worth guarding: not "the lock is
 *  wrong", but "a second prompt appeared and nobody remembered the first one's
 *  lesson". So this drives the real screen rather than reading the source.
 *
 *  AND IT CHECKS THE OTHER WAY ROUND, which is the part that matters more. A
 *  real session must be told no code at all, or a live till would be printing
 *  somebody's PIN on a dialog in front of a shop.
 */
import { chromium } from "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core/index.mjs";

const EXE = "C:/Users/PC/AppData/Local/ms-playwright/chromium_headless_shell-1228/chrome-headless-shell-win64/chrome-headless-shell.exe";
const BASE = process.env.RX_BASE || "http://localhost:5180";
const API = process.env.RX_API || "http://localhost:8177";

const failures = [];
function check(ok, said) {
  console.log(`  ${ok ? "ok  " : "FAIL"} ${said}`);
  if (!ok) failures.push(said);
}

/** A session, planted the way the app itself holds one. */
async function signIn(page, token) {
  await page.goto(`${BASE}/login`);
  await page.evaluate((t) => {
    try { localStorage.setItem("rx5000_token", t); } catch { /* private mode */ }
  }, token);
}

/** How long the till waits before locking, for this run.
 *
 *  `lockAfter` can only ever make it sooner, which is why it is allowed to
 *  exist. Four seconds rather than a few hundred milliseconds, because the
 *  timer re-arms the moment the till is unlocked: at 700ms the till locked
 *  itself again before this could look at it, and an unlock that worked
 *  perfectly read as four empty boxes. */
const IDLE = 4000;

/** Bring the lock up without sitting still for five minutes. */
async function lockTheTill(page) {
  await page.goto(`${BASE}/pos?lockAfter=${IDLE}`, { waitUntil: "domcontentloaded" });
  const lock = page.locator('[aria-label="Till locked"]');
  for (let waited = 0; waited < 20000; waited += 500) {
    await page.waitForTimeout(500);
    if (await lock.count()) return lock;
    // Dismissed to a bar on a previous visit, or armed late. Ask for it.
    const bar = page.locator(".lock-bar");
    if (await bar.count()) {
      await bar.click();
      await page.waitForTimeout(600);
      if (await lock.count()) return lock;
    }
  }
  return null;
}

const started = await fetch(`${API}/api/auth/demo`, {
  method: "POST",
  headers: { "content-type": "application/json" },
  body: JSON.stringify({ full_name: "Tendai Moyo" }),
}).then((r) => (r.ok ? r.json() : null)).catch(() => null);

if (!started?.access_token) {
  console.log("cannot run: a demo session could not be started against " + API
    + ". Self-service demonstrations are closed unless the API was started "
    + "with DEMOS_OPEN=1. This whole guard is about the demonstration, so "
    + "there is nothing here to measure without one.");
  process.exit(2);
}
const told = await fetch(`${API}/api/auth/demo/state`, {
  headers: { authorization: `Bearer ${started.access_token}` },
}).then((r) => r.json());

console.log("\n  the visitor, who has a code and has never been told it\n");
check(!!told.pin, `the server has a code for the demonstration (${told.pin ? "yes" : "none"})`);

const browser = await chromium.launch({ executablePath: EXE });
const page = await browser.newPage({ viewport: { width: 1400, height: 900 } });

/* THE CHECK IS NOT VACUOUS.
 *
 * With `--plant` the one request that carries the hint is cut off, which is
 * the state the lock was in before it made that request at all: the dialog
 * comes up, asks for a code, and says nothing about what it is. The run must
 * then fail. A guard whose subject is a sentence on a dialog has to be shown
 * failing when the sentence is not there, or it is only checking that a lock
 * exists. */
const planting = process.argv.includes("--plant");
if (planting) {
  await page.route("**/api/auth/demo/state", (r) => r.abort());
  console.log("  (planting: the lock cannot learn the code, so this must FAIL)");
}

await signIn(page, started.access_token);
const lock = await lockTheTill(page);
if (!lock) {
  console.log("  FAIL the till never locked for a demo session, so the thing "
    + "this exists to check could not be reached");
  await browser.close();
  process.exit(1);
}
const said = (await lock.innerText()).replace(/\s+/g, " ");
check(said.includes(told.pin),
  `the lock says the demonstration code to the visitor it is asking`);

// And it is the code the server actually checks, not a number on a screen.
// A keypress per digit, because that is what a person does and it is the only
// thing the component is built for. `fill` writes the value straight into the
// box and the controlled input puts its own value back, so the code never
// reaches the component's state and a filled box reads as empty. The focus
// moves itself after each digit; the wait is for it to land.
await page.locator('[aria-label="Till locked"] .pin-box').first().click();
for (const digit of told.pin) {
  await page.keyboard.press(digit);
  await page.waitForTimeout(150);
}
// Looked at straight away, and well inside the idle window, so a till that
// unlocked and then quietly re-armed is not mistaken for one that refused.
let still = 1;
for (let waited = 0; waited < 2500; waited += 250) {
  await page.waitForTimeout(250);
  still = await page.locator('[aria-label="Till locked"]').count();
  if (!still) break;
}
if (still) {
  const why = await page.evaluate(() => {
    const box = document.querySelector('[aria-label="Till locked"]');
    const err = box && box.querySelector(".alert.error");
    const boxes = [...(box ? box.querySelectorAll("input") : [])]
      .map((i) => i.value || "_").join("");
    return { err: err ? err.textContent.trim() : "", boxes };
  });
  console.log(`       typed into the boxes: "${why.boxes}"`);
  if (why.err) console.log(`       the lock said: ${why.err}`);
}
check(!still, "and typing it unlocks the till");

console.log("\n  a real account, which none of this may reach\n");

const real = await fetch(`${API}/api/auth/login`, {
  method: "POST",
  headers: { "content-type": "application/json" },
  body: JSON.stringify({
    username: process.env.RX_USER || "admin",
    password: process.env.RX_PASS || "admin123",
  }),
}).then((r) => (r.ok ? r.json() : null)).catch(() => null);

if (!real?.access_token) {
  console.log("  note  a real session could not be opened, so the half of this "
    + "that matters most was not run");
  await browser.close();
  process.exit(2);
}

const page2 = await browser.newPage({ viewport: { width: 1400, height: 900 } });
await signIn(page2, real.access_token);
const lock2 = await lockTheTill(page2);
if (!lock2) {
  // A real account with no code is never locked, which is correct and means
  // there is no dialog to inspect.
  const hasPin = await fetch(`${API}/api/auth/pin`, {
    headers: { authorization: `Bearer ${real.access_token}` },
  }).then((r) => r.json()).then((d) => d.pin_set).catch(() => null);
  check(hasPin === false,
    "the till did not lock for the real account, which is right only because "
    + "it has no code set");
} else {
  const said2 = (await lock2.innerText()).replace(/\s+/g, " ");
  check(!/demonstration/i.test(said2) && !said2.includes(told.pin),
    "the lock quotes no code at a real session");
}

await browser.close();

if (planting) {
  if (failures.length) {
    console.log("\nok    planted fault caught: with the hint cut off the lock "
      + "asks for a code it never names, and this reports it");
    process.exit(0);
  }
  console.log("\nFAIL  the hint was cut off and this still passed, so it is "
    + "not checking the thing it exists for");
  process.exit(1);
}

if (failures.length) {
  console.log(`\nFAIL  ${failures.length} of the above\n`);
  process.exit(1);
}
console.log("\nok    a demo visitor is told the code they are asked for, and a "
  + "real till is told none");
