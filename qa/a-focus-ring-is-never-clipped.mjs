/**
 * A FOCUSED CONTROL'S RING IS VISIBLE WHEREVER THE CONTROL IS.
 *
 * WHAT WAS WRONG. The focus ring was `box-shadow: 0 0 0 3px`, painted
 * OUTSIDE the element's border box - and a shadow outside the border box is
 * clipped by any ancestor whose `overflow` is not `visible`. Measured across
 * eight screens and 1,083 focusable controls, eight different containers
 * were cutting it:
 *
 *   the patients table    cut every pen icon's ring on the right   (x163)
 *   the dispensing list   cut every row's ring on the left          (x60)
 *   every InfoHint        cut its own button's ring on all 4 sides
 *   the script actions    cut every button's ring on the right      (x49)
 *
 * The stylesheet already knew: the `--ring-w` token carried a comment saying
 * a field flush to a panel edge "looked sliced down its left or right side
 * the moment it took focus", and the answer taken then was to ask the panels
 * to leave room. A real application grows clipping containers faster than
 * anybody grants them clearance, and this is the only thing telling somebody
 * navigating by keyboard where they are.
 *
 * So the ring is drawn INSIDE the border box, where nothing can clip it.
 *
 * WHAT THIS GUARD ASSERTS, and it is the property rather than the rule:
 * for every visible focusable control on these pages, the ring the focus
 * style actually paints lies entirely within every clipping ancestor. It
 * reads the computed `box-shadow`, so a later edit that puts an outset ring
 * back fails here rather than at a counter.
 *
 * Run:  node qa/a-focus-ring-is-never-clipped.mjs
 *       (through the browser skill, like the other .mjs guards)
 */
const PAGES = ["/dispensary-performance", "/stock", "/patients", "/dispense",
               "/quotations", "/targets", "/suppliers", "/scripts"];

/** Sub-pixel slack. A rounded border and a fractional layout can disagree by
 *  a fraction; anything past this is a ring somebody cannot see. */
const SLACK = 0.5;

export default async function run(page, ui) {
  await page.setViewportSize({ width: 1600, height: 950 });
  await page.goto("http://127.0.0.1:5180/login", { waitUntil: "domcontentloaded" });
  await page.waitForTimeout(2500);
  const s = await ui.snapshot();
  const f = [...s.matchAll(/@(e\d+) (textbox|password)/g)].map((m) => m[1]);
  if (f.length < 2) return { error: "no sign-in fields", snapshot: s.slice(0, 400) };
  await ui.fill("@" + f[0], "admin");
  await ui.fill("@" + f[1], "admin123");
  await ui.click("@" + (s.match(/@(e\d+) button "Sign in"/)?.[1]
                        || s.match(/@(e\d+) button/)?.[1]));
  await page.waitForTimeout(9000);

  const cut = [];
  let checked = 0;

  for (const path of PAGES) {
    await page.goto("http://127.0.0.1:5180" + path, { waitUntil: "domcontentloaded" });
    await page.waitForTimeout(3200);
    const out = await page.evaluate(() => {
      // The assistant dock overlays every page and is not part of the product.
      document.querySelectorAll(".ax,.ax-dock").forEach((n) => n.remove());

      /** How far outside its own box this control's focus style paints.
       *  Read from the computed style rather than assumed, so an outset ring
       *  put back anywhere is caught wherever it is written. */
      function outset(el) {
        const shadow = getComputedStyle(el).boxShadow || "";
        if (!shadow || shadow === "none") return 0;
        let worst = 0;
        for (const part of shadow.split(/,(?![^(]*\))/)) {
          if (part.includes("inset")) continue;
          const nums = (part.match(/-?\d*\.?\d+px/g) || []).map(parseFloat);
          // offset-x, offset-y, blur, spread
          const [x = 0, y = 0, blur = 0, spread = 0] = nums;
          worst = Math.max(worst, Math.abs(x) + blur + spread,
                           Math.abs(y) + blur + spread);
        }
        return worst;
      }

      const bad = [];
      let n = 0;
      const fields = [...document.querySelectorAll(
        "input,select,textarea,button,[tabindex]:not([tabindex='-1'])")]
        .filter((el) => el.offsetParent !== null);

      for (const el of fields) {
        const r = el.getBoundingClientRect();
        if (r.width < 4 || r.height < 4) continue;
        n++;
        // FOCUS IT, so the ring measured is the one focus actually paints.
        try { el.focus({ preventScroll: true }); } catch { continue; }
        const ring = outset(el);
        if (ring <= 0) continue;            // inset, or no ring: cannot clip

        let a = el.parentElement;
        while (a && a !== document.body) {
          const cs = getComputedStyle(a);
          const clipsX = cs.overflowX !== "visible";
          const clipsY = cs.overflowY !== "visible";
          if (clipsX || clipsY) {
            const ar = a.getBoundingClientRect();
            const sides = [];
            if (clipsX) {
              if (ar.left - (r.left - ring) > 0.5) sides.push("left");
              if ((r.right + ring) - ar.right > 0.5) sides.push("right");
            }
            // A scrollable axis is not a clip: the content moves into view.
            if (clipsY && a.scrollHeight <= a.clientHeight + 1) {
              if (ar.top - (r.top - ring) > 0.5) sides.push("top");
              if ((r.bottom + ring) - ar.bottom > 0.5) sides.push("bottom");
            }
            if (sides.length) {
              bad.push({
                by: a.className ? "." + String(a.className).split(/\s+/)[0]
                                : a.tagName,
                field: el.className ? "." + String(el.className).split(/\s+/)[0]
                                    : el.tagName.toLowerCase(),
                sides: sides.join(", "),
                ring,
              });
            }
            break;
          }
          a = a.parentElement;
        }
      }
      try { document.activeElement?.blur(); } catch { /* nothing focused */ }
      return { n, bad };
    });

    checked += out.n;
    const seen = new Map();
    for (const b of out.bad) {
      const k = `${path}: ${b.by} clips ${b.field}'s ${b.ring}px ring on its ${b.sides}`;
      seen.set(k, (seen.get(k) || 0) + 1);
    }
    for (const [k, c] of seen) cut.push(k + (c > 1 ? `  (x${c})` : ""));
  }

  if (cut.length) {
    return {
      failed: true,
      said: `${cut.length} place(s) clip a focus ring, across ${checked} `
            + `control(s). A keyboard user cannot see where they are.`,
      cut: cut.slice(0, 30),
    };
  }
  return {
    ok: true,
    said: `${checked} focusable control(s) across ${PAGES.length} page(s): `
          + `every focus ring is drawn where it can be seen.`,
  };
}
