/** Every filter control in a rail stands at the same height.
 *
 *  WHAT WAS WRONG, MEASURED AT 1280px ACROSS THE PRODUCT:
 *
 *    /ledger?tab=journal   search 40   date 40    dropdown 28
 *    /credit-accounts      search 40   toggle 40  dropdown 28
 *    /stock                text 40     toggle 40  dropdown 28
 *
 *  Every filter rail in the product held a dropdown twelve pixels shorter
 *  than the box beside it. One rule did it:
 *
 *    :is(.filter-bar, .dt-filters, .toolbar) .sel-trigger { height: auto }
 *
 *  That rule exists to stop a combobox being sized like a FORM FIELD ACROSS -
 *  `.sel-trigger` is `width: 100%`, which in a wrapping flex row takes a line
 *  of its own and pushes the next control onto a third. The width fix was
 *  right and `height: auto` came along with it, so a correct fix carried an
 *  incorrect one into every rail at once.
 *
 *  WHY IT IS MEASURED AND NOT READ.
 *
 *  Nothing is wrong in the source. The base `.sel-trigger` declares
 *  `height: var(--control)` - the product's one control height - and the rail
 *  rule overrides it six hundred lines away, in a block whose comment is
 *  entirely about width. Reading either one tells you nothing; only putting
 *  the two controls side by side on a real page and measuring them does.
 *
 *  `one-control-one-height`, and `symmetry-is-a-rule-not-a-polish`: the rule
 *  goes on the rails rather than on the screen that noticed.
 *
 *  WHAT IS A FILTER CONTROL HERE: a text or search box, a dropdown, a filter
 *  toggle. Deliberately NOT a button - an action in a toolbar is a different
 *  class of thing from a control that narrows a list, and `.toolbar` carries
 *  primary buttons whose own sizing is argued elsewhere in the stylesheet.
 *
 *  THE PLANT puts `height: auto` back on the rail dropdowns, injected as a
 *  style tag rather than edited into styles.css: the dev UI is `vite preview`
 *  over a built bundle, so an edit would need a two-minute rebuild, and a
 *  guard nobody runs is a guard that is not run.
 *
 *  Run:  node <browser-automation>/browser.mjs http://localhost:5180/ \
 *          --script qa/a-filter-rail-is-one-height.mjs
 *        PLANT=1 before it to check the plant.
 */

/** The pages whose rails are measured. A rail with one control proves
 *  nothing, so a page is only evidence when it holds two of different kinds;
 *  pages that turn out not to are reported as unreachable, never as passing. */
const PAGES = [
  "/ledger?tab=journal",
  "/credit-accounts",
  "/stock",
  "/reconciliation",
];

const PLANT = !!process.env.PLANT;

export default async function run(page) {
  await page.setViewportSize({ width: 1280, height: 900 });

  // The ledger's filter selects are built from what the books hold. A dev API
  // that predates that endpoint would simply draw no dropdown, and a rail
  // with nothing to compare is not evidence either way - so it is answered
  // here when the server cannot.
  await page.route("**/api/ledger/entries/facets*", async (route) => {
    const live = await route.fetch().catch(() => null);
    if (live && live.status() === 200) return route.fulfill({ response: live });
    return route.fulfill({
      status: 200, contentType: "application/json",
      body: JSON.stringify({
        sources: [{ value: "sale", count: 1 }, { value: "banking", count: 1 }],
        periods: [{ value: "202611", count: 1 }, { value: "202610", count: 1 }],
        statuses: [{ value: "posted", count: 1 }],
      }),
    });
  });

  await page.goto("http://localhost:5180/login",
                  { waitUntil: "domcontentloaded" });
  // WAITED FOR, NOT GUESSED AT. A fixed delay here failed intermittently with
  // "cannot read properties of undefined", which is this file falling over
  // rather than a verdict about the product.
  await page.waitForSelector("input", { timeout: 20000 });
  const boxes = await page.locator("input").all();
  if (boxes.length < 2) {
    return { ok: false, rails: [], failures: [], notReachable: [],
             why: "the sign-in form was not on /login, so nothing was "
                + "measured. Is the dev UI on 5180?" };
  }
  await boxes[0].fill("admin");
  await boxes[1].fill("admin123");
  await page.keyboard.press("Enter");
  await page.waitForTimeout(4000);

  // `failures` are faults in the product. `notReachable` is a statement about
  // this data, and must never be reported as the first one.
  const out = { rails: [], failures: [], notReachable: [] };

  for (const path of PAGES) {
    await page.goto(`http://localhost:5180${path}`,
                    { waitUntil: "domcontentloaded" });
    // LONG ENOUGH FOR THE RAIL TO BE BUILT FROM WHAT CAME BACK. Several of
    // these rails draw their dropdowns from a fetch - which sources the
    // journal holds, which departments the catalogue has - so a short wait
    // measures a rail with its selects missing and reports the page as "not
    // evidence either way", which is a true sentence that proves nothing.
    await page.waitForTimeout(5500);
    if (PLANT) {
      // THE FAULT, PUT BACK. Injected into the page in front of us rather
      // than through addInitScript, which in this product leaves the app
      // failing to sign in at all - and a plant "caught" because the page
      // never loaded proves nothing.
      await page.addStyleTag({
        content: ":is(.filter-bar, .dt-filters, .toolbar) .sel-trigger"
               + " { height: auto !important; padding: 6px 12px !important; }",
      }).catch(() => {});
      await page.waitForTimeout(250);
    }

    const found = await page.evaluate(() => {
      const rails = [...document.querySelectorAll(
        ".filter-bar, .dt-filters, .toolbar")];
      return rails.map((rail) => ({
        controls: [...rail.querySelectorAll(
          "input:not([type=checkbox]):not([type=hidden])"
          + ", .sel-trigger, .filter-toggle")]
          .map((el) => ({
            what: el.classList.contains("sel-trigger") ? "dropdown"
              : el.classList.contains("filter-toggle") ? "toggle"
              : `box[${el.getAttribute("type") || "text"}]`,
            h: Math.round(el.getBoundingClientRect().height),
          }))
          // A control nobody can see has no height to agree about.
          .filter((c) => c.h > 0),
      })).filter((r) => r.controls.length);
    });

    let measured = 0;
    for (const rail of found) {
      const kinds = new Set(rail.controls.map((c) => c.what));
      if (kinds.size < 2) continue;      // nothing to compare
      measured += 1;
      const heights = [...new Set(rail.controls.map((c) => c.h))].sort();
      out.rails.push({ path, kinds: [...kinds], heights });
      if (heights.length > 1) {
        const said = rail.controls
          .map((c) => `${c.what} ${c.h}px`).join(", ");
        out.failures.push(
          `${path}: the filter rail holds controls at ${heights.join(
            " and ")}px - ${said}. One control, one height.`);
      }
    }
    if (!measured) {
      out.notReachable.push(
        `${path}: no rail on this page held two kinds of control, so it is `
        + `not evidence either way`);
    }
  }

  const clean = out.failures.length === 0;

  // AT LEAST TWO RAILS HAVE TO HAVE BEEN MEASURED, pass or plant.
  //
  // A guard that reports success because it never reached the thing it
  // measures is the fault it exists to catch wearing a different hat - and
  // on a signed-out page every selector here finds nothing and every set is
  // empty, which looks exactly like agreement.
  if (out.rails.length < 2) {
    out.ok = false;
    out.why = "fewer than two filter rails were measured, so nothing was "
            + "proved. Is the dev UI on 5180 signed in? "
            + [...out.failures, ...out.notReachable].join("; ");
    return out;
  }

  if (PLANT) {
    out.ok = !clean;
    out.plant = clean
      ? "PLANT MISSED: the rail dropdowns were put back to `height: auto` "
        + "and nothing objected."
      : "PLANT CAUGHT: " + out.failures.slice(0, 3).join(" | ");
    return out;
  }
  out.ok = clean;
  if (clean) {
    out.said = `${out.rails.length} filter rails measured; every control in `
             + `each stands at one height`;
  }
  return out;
}
