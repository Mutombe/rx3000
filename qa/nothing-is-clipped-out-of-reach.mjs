/**
 * NOTHING YOU CAN PRESS IS DRAWN WHERE IT CANNOT BE PRESSED.
 *
 * Reported:
 *
 *   "you seem to have replace the other action buttons[like claim form] with
 *    dots in the far right end in scripts page, why is that, because we cant
 *    access them now"
 *
 * Nothing was replaced with dots. The button was still rendered, 55px past the
 * right edge of a 147px cell, and the dots were that cell's own
 * `text-overflow: ellipsis` drawn over the place it should have been. A
 * control that is present, enabled, in the accessibility tree, and physically
 * outside its own clipping box is the worst shape this fault can take: every
 * test that asks "is the button there" says yes.
 *
 * TWO CAUSES AT ONCE, which is why this measures the outcome and not either
 * one of them:
 *
 *   The flattening rule at `.dt td > :is(div, p)` turns a plain div in a cell
 *   into `display: inline` so a second line of prose joins the first. It
 *   exempts eleven classes "whose rule declares display: flex, display: grid
 *   or grid-template" - and `.sc-actions` declares `display: flex` and was not
 *   on the list, so it lost the `flex-wrap` that was supposed to save it.
 *
 *   And every table here is `table-layout: fixed`, so a column with no
 *   declared width gets an equal share whatever is in it. Two buttons needing
 *   213px were given 147px.
 *
 * Either alone is survivable. Together they put a control out of reach.
 *
 * WHAT COUNTS AS OUT OF REACH. Clipped by an ancestor whose overflow is
 * HIDDEN. An ancestor with `auto` or `scroll` is not a fault - `.dt-scroll` is
 * how this product shows a wide table, and a control at the far end of one is
 * reached by scrolling to it, which is the affordance working. Only hidden
 * means gone.
 *
 * Run:   node qa/nothing-is-clipped-out-of-reach.mjs
 * Plant: --plant narrows the Scripts actions column back, which reproduces
 *        the report by name.
 */
const UI = process.env.RX_UI || "http://127.0.0.1:5180";
const PLANT = process.argv.includes("--plant");
const PAGES = [
  "/scripts", "/dispensing-history", "/claiming", "/patients", "/stock",
  "/suppliers", "/orders", "/people", "/ledger", "/money-owed", "/payables",
  "/repeats", "/deliveries", "/shifts", "/compliance", "/branches",
  "/quotations", "/targets", "/pharmacies", "/reconciliation",
];

export default async function run(page, ui) {
  await page.setViewportSize({ width: 1600, height: 1000 });
  await page.goto(`${UI}/login`, { waitUntil: "domcontentloaded" });
  await page.waitForTimeout(2500);
  const seen = await ui.snapshot();
  const fields = [...seen.matchAll(/@(e\d+) (textbox|password)/g)].map((m) => m[1]);
  if (fields.length < 2) return { fault: "the sign-in form was not drawn" };
  await ui.fill("@" + fields[0], "admin");
  await ui.fill("@" + fields[1], "admin123");
  await ui.click("@" + (seen.match(/@(e\d+) button "Sign in"/)?.[1]
                        ?? seen.match(/@(e\d+) button/)?.[1]));
  await page.waitForTimeout(9000);

  const faults = [];
  let controls = 0;

  for (const path of PAGES) {
    await page.goto(UI + path, { waitUntil: "domcontentloaded" });
    await page.waitForTimeout(3000);

    const got = await page.evaluate((plant) => {
      document.querySelectorAll(".ax,.ax-dock").forEach((n) => n.remove());
      if (plant) {
        // THE REPORTED BUG, put back: the column goes to the equal share a
        // fixed-layout table gives an undeclared one, and the second button
        // goes under the ellipsis again.
        const css = document.createElement("style");
        css.textContent =
          ".dt td:has(> .sc-actions), .dt th:nth-last-child(1)"
          + " { width: 9rem !important; max-width: 9rem !important; }"
          + ".sc-actions { display: inline !important; }";
        document.head.appendChild(css);
      }
      const num = (v) => parseFloat(v) || 0;
      const out = [];
      let counted = 0;

      const pressable = document.querySelectorAll(
        "button, a[href], input, select, textarea, [role='button'], [tabindex]");

      for (const el of pressable) {
        const cs = getComputedStyle(el);
        if (cs.display === "none" || cs.visibility === "hidden") continue;
        if (num(cs.opacity) < 0.05) continue;
        if (el.closest("[hidden],[aria-hidden='true']")) continue;
        const r = el.getBoundingClientRect();
        if (r.width < 2 || r.height < 2) continue;
        // Off-screen furniture - a closed menu parked above the viewport, a
        // sticky bar below the fold - is not clipped, it is elsewhere.
        if (r.bottom < 0 || r.top > window.innerHeight * 4) continue;
        counted++;

        // THE NEAREST ANCESTOR THAT ACTUALLY CUTS. Walked rather than asked
        // for, because the clip can come from any level - the cell, the card,
        // the page - and only `hidden` is unreachable.
        let cut = null;
        for (let p = el.parentElement; p; p = p.parentElement) {
          const pcs = getComputedStyle(p);
          const ox = pcs.overflowX, oy = pcs.overflowY;
          if (ox === "auto" || ox === "scroll" || oy === "auto" || oy === "scroll") {
            // Reachable by scrolling, and anything further out would be
            // clipping the scrollport rather than this control.
            cut = null;
            break;
          }
          if (ox === "hidden" || oy === "hidden") { cut = p; break; }
        }
        if (!cut) continue;

        const cr = cut.getBoundingClientRect();
        const ccs = getComputedStyle(cut);
        const box = {
          left: cr.left + num(ccs.borderLeftWidth),
          right: cr.right - num(ccs.borderRightWidth),
          top: cr.top + num(ccs.borderTopWidth),
          bottom: cr.bottom - num(ccs.borderBottomWidth),
        };
        // HOW MUCH OF IT IS GONE, not whether an edge is over the line. A
        // button overhanging by a pixel of antialiasing is still pressable;
        // one with most of itself outside is not. Half, because a control
        // with half its face showing can still be hit, and a rule that fires
        // on a sliver is a rule that gets switched off.
        const visW = Math.max(0, Math.min(r.right, box.right) - Math.max(r.left, box.left));
        const visH = Math.max(0, Math.min(r.bottom, box.bottom) - Math.max(r.top, box.top));
        const shown = (visW * visH) / (r.width * r.height);
        if (shown > 0.5) continue;

        const said = (el.textContent || "").trim().replace(/\s+/g, " ").slice(0, 24)
          || el.getAttribute("aria-label")?.slice(0, 24)
          || el.getAttribute("title")?.slice(0, 24)
          || (el.className
              ? "." + String(el.className).split(/\s+/).filter(Boolean)[0]
              : el.tagName.toLowerCase());
        const by = cut.className
          ? "." + String(cut.className).split(/\s+/).filter(Boolean).slice(0, 2).join(".")
          : cut.tagName.toLowerCase();
        const past = Math.round(Math.max(r.right - box.right, box.left - r.left,
                                         r.bottom - box.bottom, box.top - r.top));
        out.push(`"${said}" is ${Math.round(shown * 100)}% visible - `
                 + `${past}px of it is outside ${by}, which hides what overflows`);
      }
      return { counted, out: [...new Set(out)] };
    }, PLANT);

    controls += got.counted;
    for (const o of got.out) faults.push(`${path} ${o}`);
  }

  const uniq = [...new Set(faults)];
  return {
    said: uniq.length
      ? `${uniq.length} control(s) drawn where they cannot be pressed.`
      : `${controls} control(s) across ${PAGES.length} page(s): every one of `
        + `them is inside whatever clips it, so nothing is drawn out of reach.`,
    planted: PLANT,
    faults: uniq.slice(0, 40),
  };
}
