/**
 * THE TILL IS A WORKING STATION, SO THE PAGE NEVER SCROLLS.
 *
 * Asked for in these words: "WE NEED ALL COMPONENTS OF THE TILL PAGE TO FIT
 * INTO THE HEIGHT OF THE SCREEN AND FIT NOMATTER WHAT, ALL THE THINGS THAT CAN
 * GROW AND NEED SCROLLONG WILL BE SCROLLED IN THEIR COMPONENTS LIKE THE TABLE
 * LIST, BUT ALL WILL BE CONTAINED, WE DONT WANT THE TILL PAGE TO BE
 * SCROLLABLE, BECAUSE ITS A WORKIGN STATION CONSOLE LIKE THE DISPENSARY
 * CONSOLE".
 *
 * WHY A GUARD AND NOT A SCREENSHOT. The property is a number - how much taller
 * the document is than the window - and it regresses the moment anybody adds a
 * bar above the console. That is not hypothetical: the version before this
 * one sized the console with `calc(100vh - var(--above-main) - var(--s5))`,
 * and `--above-main` knows about the top bar and the demo countdown and
 * nothing else. `.stale-api`, the banner shown when the API is behind the
 * code, is a SIBLING of <main>, so it took 97 measured pixels out of the page
 * that the arithmetic went on claiming. The page was too tall by exactly a
 * banner on any morning between a deploy and a restart.
 *
 * THE INTERESTING CASE IS THE ONE WITH BARS ON IT, and it cannot be reached by
 * waiting: the no-drawer card needs `/api/pos/opening` to answer `false`. So
 * this INSERTS real elements of that class and measures again. That is the honest test of the property
 * claimed - the page absorbs what appears above the console - and the first
 * version of this measurement, which did not insert anything, passed while
 * reporting `notice_h: null` and proved nothing about the case that was
 * reported.
 *
 * WHAT MUST GIVE WAY is the list of basket lines, and it has to actually
 * scroll rather than merely be short: a `.till-lines` of 0px would satisfy
 * "nothing overflows" and would be a basket nobody can read.
 *
 * AND IT MEASURES `.main`, NOT THE DOCUMENT. See the note on `measure`: the
 * document's own overflow is always zero here, so a guard that read it would
 * pass whatever anybody did to the layout. That version of this file existed
 * for about ten minutes and reported eight passes while proving nothing.
 *
 * Credentials come from RX_TEST_USER / RX_TEST_PASS; nothing is typed here.
 * Run through the browser skill, like the other .mjs guards:
 *
 *   node <skill>/browser.mjs http://localhost:5180/pos \
 *     --script qa/browser/the-till-fits-one-screen.mjs
 */

/** A rounding of a pixel is not an overflow. Browsers hand back fractional
 *  heights and a 1px difference is sub-pixel arithmetic, not a page that
 *  scrolls. Two is where a real bar would start. */
const SLACK = 2;

export default async function run(page, ui) {
  const out = { failed: [], said: [] };
  const ok = (what, passed, detail = "") => {
    out.said.push(`${passed ? "OK  " : " X  "} ${what}${detail ? ` (${detail})` : ""}`);
    if (!passed) out.failed.push(what);
  };

  const user = process.env.RX_TEST_USER;
  const pass = process.env.RX_TEST_PASS;

  // ---- in, if the door is showing -----------------------------------------
  const door = await ui.snapshot();
  if (/button "Sign in"/i.test(door)) {
    if (!user || !pass) return { error: "set RX_TEST_USER and RX_TEST_PASS" };
    const boxes = [...door.matchAll(/@(e\d+) (?:textbox|password)/g)].map((m) => m[1]);
    if (boxes.length < 2) return { error: "no sign-in fields", door };
    await ui.fill(`@${boxes[0]}`, user);
    await ui.fill(`@${boxes[1]}`, pass);
    const go = door.match(/@(e\d+) button "Sign in"/i)?.[1];
    if (go) await ui.click(`@${go}`);
    await page.waitForTimeout(3000);
    await page.goto(new URL("/pos", page.url()).toString());
  }

  // Waited FOR THE CONSOLE, not for a delay: a client-rendered page that is
  // merely slow is indistinguishable from a broken one otherwise.
  await page.waitForFunction(
    () => document.querySelector(".pos-page") !== null, { timeout: 25000 },
  ).catch(() => {});
  if (!(await page.locator(".pos-page").count())) {
    return { error: "the till console did not render", out };
  }

  /* MEASURE `.main`, NOT THE DOCUMENT - and this is the whole reason the
     numbers in this guard can be trusted.
     The first version of it read
     `document.scrollingElement.scrollHeight - clientHeight`, which is the
     obvious thing and is STRUCTURALLY ZERO on this shell: the desktop rules
     set `html, body { overflow: hidden }` and make `.main` the scroller. So
     it reported "0px over" on every tab, with and without bars, and went on
     reporting it with the containment deliberately broken. A measurement
     that cannot change is not evidence, and it read exactly like proof.
     Caught by planting the regression and watching nothing happen: with the
     flex fill removed the document still said 0 and `.main` said 337. */
  const measure = () => page.evaluate(() => {
    const doc = document.scrollingElement || document.documentElement;
    const main = document.querySelector(".main");
    const pane = document.querySelector(".pos-page");
    const lines = document.querySelector(".till-lines");
    const h = (el) => (el ? Math.round(el.getBoundingClientRect().height) : null);
    return {
      page: main ? main.scrollHeight - main.clientHeight : null,
      // Kept and reported, so that a future reader can see it is always zero
      // and not be tempted to measure it.
      document_always_zero: doc.scrollHeight - doc.clientHeight,
      pane: pane ? pane.scrollHeight - pane.clientHeight : null,
      stale: h(document.querySelector(".stale-api")),
      lines_h: h(lines),
      lines_scroll: lines ? lines.scrollHeight > lines.clientHeight : null,
    };
  });

  const bare = await measure();
  out.bare = bare;
  ok("the till tab does not scroll the page", bare.page <= SLACK, `${bare.page}px over`);
  ok("and the console does not scroll either - its children do",
     bare.pane !== null && bare.pane <= SLACK, `${bare.pane}px over`);

  // ---- the other two tabs --------------------------------------------------
  for (const name of ["Awaiting payment", "History"]) {
    const snap = await ui.snapshot();
    const ref = snap.match(new RegExp(`@(e\\d+) button "[^"]*${name}[^"]*"`, "i"))?.[1];
    if (!ref) { ok(`the ${name} tab could be opened`, false, "no button"); continue; }
    await ui.click(`@${ref}`);
    await page.waitForTimeout(1500);
    const m = await measure();
    ok(`${name} does not scroll the page`, m.page <= SLACK, `${m.page}px over`);
    // Back to the till for the next one.
    const again = await ui.snapshot();
    const back = again.match(/@(e\d+) button "[^"]*(?:Back to the till|Till)[^"]*"/i)?.[1];
    if (back) { await ui.click(`@${back}`); await page.waitForTimeout(1200); }
  }

  // ---- AND NOW THE CASE THAT WAS REPORTED ---------------------------------
  // Two bars put above the console, of the two classes that really appear
  // there. If the page absorbs these it absorbs anything, because nothing
  // else on this screen is taller.
  const withBars = await page.evaluate(() => {
    const pane = document.querySelector(".pos-page");
    const main = document.querySelector(".main");
    const made = [];
    const notice = document.createElement("div");
    notice.className = "till-nodrawer";
    notice.innerHTML = '<div><b>No drawer is open on this till.</b> <span> You '
      + 'can scan and price as normal; money cannot be taken until a drawer is '
      + 'open, so that what you take belongs to your own count.</span></div>'
      + '<button class="btn-link">Open the drawer</button>';
    pane.insertBefore(notice, pane.firstChild);
    made.push(notice);

    // A SECOND BAR OF THE SAME KIND, rather than the old "Adding to RX..."
    // one, which no longer exists: the counter holds several bags as rows now
    // and the bar had nothing left to say. Two notices is still the test that
    // matters - the page absorbs whatever accumulates above the console - and
    // injecting a class the product no longer has would be measuring a bar
    // that can never appear.
    const adding = document.createElement("div");
    adding.className = "till-nodrawer";
    adding.innerHTML = '<div><b>A second standing notice.</b> <span> Of the '
      + 'same kind, to prove the page absorbs more than one of them rather '
      + 'than exactly one.</span></div>'
      + '<button class="btn-link">Do something</button>';
    pane.insertBefore(adding, pane.firstChild);
    made.push(adding);

    const lines = document.querySelector(".till-lines");
    const h = (el) => (el ? Math.round(el.getBoundingClientRect().height) : null);
    const seen = {
      notice_h: h(notice),
      adding_h: h(adding),
      page: main.scrollHeight - main.clientHeight,
      pane: pane.scrollHeight - pane.clientHeight,
      lines_h: h(lines),
      lines_scroll: lines ? lines.scrollHeight > lines.clientHeight : null,
    };
    made.forEach((el) => el.remove());
    return seen;
  });
  out.withBars = withBars;

  ok("two standing notices together do not make the page "
     + "scroll", withBars.page <= SLACK, `${withBars.page}px over`);
  ok("nor the console", withBars.pane <= SLACK, `${withBars.pane}px over`);
  // THE NOTICE'S HEIGHT, which was asked to be halved. Measured at 66px
  // before - 8px padding either side, the sentence on ONE line, and a 40px
  // button that was the whole card. 34 is half of it with a pixel of room;
  // it measured 26 once the action became a link.
  ok("the no-drawer notice is no taller than half what it was",
     withBars.notice_h !== null && withBars.notice_h <= 34,
     `${withBars.notice_h}px, against 66 before`);
  // AND THE BASKET IS WHAT GAVE WAY, rather than something vanishing. A list
  // of zero height satisfies "nothing overflows" and is useless.
  ok("the basket list is what shrank, and it scrolls",
     withBars.lines_h !== null && withBars.lines_h > 24,
     `${withBars.lines_h}px tall, scrolling: ${withBars.lines_scroll}`);

  // The banner that broke the arithmetic version. Not a failure when it is
  // absent - a healthy API has none - but worth reporting, because a run with
  // it present is the stronger evidence.
  out.stale_banner_px = bare.stale;

  return { ...out, passed: out.failed.length === 0 };
}
