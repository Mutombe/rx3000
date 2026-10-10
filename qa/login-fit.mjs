/** Do all three login panels come out the same height, with nothing clipped and
 *  no scrollbar, at every screen height a till or a laptop actually has?
 *
 *  `scrollHeight > clientHeight` is the test. It is true the moment content
 *  overflows, whether or not a scrollbar is painted, so it catches the case
 *  where `overflow: hidden` would have quietly cut the last line off.
 *
 *  AND DO THE THINGS INSIDE THE CARD SIT CLEAR OF EACH OTHER, which is a
 *  different question and the one this could not answer.
 *
 *  The card was a fixed height measured against the three panels. A notice is
 *  not a panel: come back from an expired demo and "Your demo has ended" is in
 *  there too, with nowhere to go. `.login-body` centres what it holds, so the
 *  excess went out of both ends at once. The notice rode up over the tagline
 *  and clipped its descenders; the offer at the foot was squeezed until its
 *  second line printed through its own border and under the footer links,
 *  nineteen pixels of one sitting on the other.
 *
 *  The card's own scrollHeight equalled its clientHeight the whole time,
 *  because nothing overflowed the CARD. Its children overlapped each other
 *  inside it. So the check above passed, and would pass again.
 *
 *  Hence the second test: take the boxes down the card in document order and
 *  require each one to end before the next one starts. It runs with the notice
 *  present, because that is the state nobody measured.
 */
import { chromium } from "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core/index.mjs";
const b = await chromium.launch({ executablePath: "C:/Users/PC/AppData/Local/ms-playwright/chromium_headless_shell-1228/chrome-headless-shell-win64/chrome-headless-shell.exe" });
const rows = [];
for (const height of [540, 600, 660, 700, 800, 900, 1000, 1200]) {
  const page = await b.newPage({ viewport: { width: 1280, height } });
  await page.goto("http://localhost:5180/login");
  await page.waitForTimeout(1300);

  const read = async (label) => {
    const m = await page.locator(".login-card").evaluate((e) => ({
      h: Math.round(e.getBoundingClientRect().height),
      client: e.clientHeight, scroll: e.scrollHeight,
      pageScrolls: document.documentElement.scrollHeight > document.documentElement.clientHeight,
    }));
    rows.push({
      viewport: height, panel: label, card: m.h,
      pct: `${Math.round((m.h / height) * 100)}%`,
      overflows: m.scroll > m.client + 1 ? `YES by ${m.scroll - m.client}px` : "no",
      pageScrolls: m.pageScrolls,
    });
  };
  await read("signin");
  await page.locator(".link-btn", { hasText: "forgotten" }).click();
  await page.waitForTimeout(350);
  await read("reset");
  await page.locator(".link-btn", { hasText: "Back to sign in" }).click();
  await page.waitForTimeout(300);
  await page.locator(".alt-card").click();
  await page.waitForTimeout(350);
  await read("demo");
  await page.close();
}

// ---- and with a notice in it, nothing sitting on anything else -----------
//
// The notice is injected rather than reached, because reaching it for real
// means signing into a demo and waiting four hours for it to run out. It is
// the same markup in the same place that Login.tsx renders from
// `location.state.demoEnded`.
const collisions = [];
for (const height of [600, 700, 900, 1200]) {
  const page = await b.newPage({ viewport: { width: 1280, height } });
  await page.goto("http://localhost:5180/login");
  await page.waitForTimeout(1300);
  await page.evaluate(() => {
    const body = document.querySelector(".login-body");
    const n = document.createElement("div");
    n.className = "login-note";
    n.innerHTML = "<b>Your demo has ended.</b> Nothing you entered was thrown "
      + "away. Ask us for an account and you carry on from exactly where you "
      + "stopped.";
    body.insertBefore(n, body.firstChild);
  });
  await page.waitForTimeout(400);

  const found = await page.evaluate(() => {
    // Everything that stacks down the card, in the order it is painted. The
    // body's children rather than the body itself: the body is one box and
    // the collision was between two things inside it.
    const parts = [
      ...document.querySelectorAll(".login-card > p.tag"),
      ...document.querySelectorAll(".login-body > *"),
      ...document.querySelectorAll(".login-card > .login-foot"),
    ].filter((e) => e.getBoundingClientRect().height > 0);
    const name = (e) => "." + (String(e.className).split(" ")[0] || e.tagName.toLowerCase());
    const out = [];
    for (let i = 0; i < parts.length - 1; i++) {
      const a = parts[i].getBoundingClientRect();
      const b = parts[i + 1].getBoundingClientRect();
      // A pixel of tolerance: a border that lands on a fractional device pixel
      // is not two things on top of each other.
      if (a.bottom > b.top + 1) {
        out.push(`${name(parts[i])} ends at ${Math.round(a.bottom)} and `
               + `${name(parts[i + 1])} starts at ${Math.round(b.top)}`);
      }
    }
    const card = document.querySelector(".login-card");
    return { out, overflows: card.scrollHeight > card.clientHeight + 1 };
  });
  for (const line of found.out) collisions.push({ viewport: height, overlap: line });
  if (found.overflows) collisions.push({ viewport: height, overlap: "the card itself overflows" });
  await page.close();
}

await b.close();
console.table(rows);
const bad = rows.filter((r) => r.overflows !== "no");
if (collisions.length) {
  console.log("\nWith a notice in the card, these sit on each other:");
  console.table(collisions);
} else {
  console.log("\nWith a notice in the card, nothing sits on anything else.");
}
const failed = bad.length + collisions.length;
console.log(failed
  ? `FAIL: ${bad.length} panel(s) overflow, ${collisions.length} collision(s)`
  : "PASS: no panel overflows at any height, and nothing in the card collides");
process.exit(failed ? 1 : 0);
