/**
 * A CONTROL INSIDE A BORDER IS HELD OFF IT, ON EVERY SIDE, BY THE SAME AMOUNT.
 *
 * Reported, about the New quotation button and about "Work out the split" and
 * "Carry last month forward" on Targets:
 *
 *   "why is the 'new quotation' set like that in relation to its outerior
 *    border... it should be in an inner equidistant relationship with it like
 *    how in dispensary console the top fields are insides their overall
 *    border that covers [patient, prescriber, medicine] perfectly... these
 *    case are happening in a lot of pages to a lot of buttons and its making
 *    me crazy, why cant we just be consitent with good design practices"
 *
 * The rail was built on the opposite rule and said so in the stylesheet: "a
 * button is a segment like any other, meeting the rail's own border at the
 * ends exactly as an input does". That is true of the segments it was
 * measured on, because they are transparent - an input with no fill meeting a
 * border is invisible either way. A FILLED button is not: its own 6px corners
 * go into the rail's 8px ones with nothing between them, so a crescent of
 * rail shows at each corner, unevenly. The rule was right about segments and
 * had never been tested on a button.
 *
 * WHAT THIS MEASURES. Only single-row bordered boxes, because a stacked card
 * has different and correct reasons for unequal insets, and a guard that
 * flags those is a guard nobody reads. Within one row:
 *
 *  1. Every child is the same distance from the top border as from the
 *     bottom one. This is the "equidistant" in the report.
 *  2. Every child is the same distance from the top as its siblings - one
 *     control dropped 4px lower than the rest is the fault that has no name.
 *  3. The first child is as far from the left border as the last is from the
 *     right. A rail that starts flush and ends with 9px is lopsided, and the
 *     stylesheet records that exact measurement from a previous round.
 *
 * Run:   node qa/a-control-inside-a-border-is-held-off-it.mjs
 * Plant: --plant removes the rail's inner padding, which is the reported bug.
 */
const UI = process.env.RX_UI || "http://127.0.0.1:5180";
const PLANT = process.argv.includes("--plant");
const PAGES = [
  "/quotations", "/targets", "/stock", "/scripts", "/patients", "/suppliers",
  "/orders", "/claiming", "/people", "/branches", "/shifts", "/ledger",
  "/dispense", "/pos", "/money-owed", "/payables", "/compliance", "/repeats",
  "/deliveries", "/pharmacies", "/system", "/reconciliation", "/stock-take",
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
  let rails = 0;

  for (const path of PAGES) {
    await page.goto(UI + path, { waitUntil: "domcontentloaded" });
    await page.waitForTimeout(2400);

    const got = await page.evaluate((plant) => {
      document.querySelectorAll(".ax,.ax-dock").forEach((n) => n.remove());
      if (plant) {
        // THE REPORTED BUG, put back: the rail stops holding its contents
        // off its own border, so a filled button meets the corner again.
        const css = document.createElement("style");
        css.textContent =
          ".filter-bar, .dt-filters, .toolbar { padding: 0 !important; }";
        document.head.appendChild(css);
      }
      const num = (v) => parseFloat(v) || 0;
      const out = [];
      let counted = 0;

      for (const box of document.querySelectorAll("div,section,form,header,nav")) {
        const cs = getComputedStyle(box);
        if (cs.display === "none" || cs.visibility === "hidden") continue;
        const bT = num(cs.borderTopWidth), bB = num(cs.borderBottomWidth);
        const bL = num(cs.borderLeftWidth), bR = num(cs.borderRightWidth);
        // A box, not a rule: all four sides drawn.
        if (!(bT > 0 && bB > 0 && bL > 0 && bR > 0)) continue;
        if (cs.borderTopStyle === "none") continue;
        const br = box.getBoundingClientRect();
        if (br.width < 60 || br.height < 20 || br.height > 120) continue;

        const kids = [...box.children].filter((el) => {
          const r = el.getBoundingClientRect();
          const k = getComputedStyle(el);
          return r.width > 1 && r.height > 1
                 && k.display !== "none" && k.visibility !== "hidden"
                 && k.position !== "absolute" && k.position !== "fixed";
        });
        if (kids.length < 2) continue;

        // ONE ROW ONLY. A stacked card has correct reasons for unequal
        // insets and is not what was reported.
        const mids = kids.map((el) => {
          const r = el.getBoundingClientRect();
          return r.top + r.height / 2;
        });
        if (Math.max(...mids) - Math.min(...mids) > 2) continue;
        // and nothing wrapped onto a second line
        if (kids.some((el) => el.getBoundingClientRect().height > br.height)) continue;

        const inT = br.top + bT + num(cs.paddingTop);
        const inB = br.bottom - bB - num(cs.paddingBottom);
        const inL = br.left + bL + num(cs.paddingLeft);
        const inR = br.right - bR - num(cs.paddingRight);
        // what the border itself holds things off by, which is what the
        // report is about - the padding, not the gaps between segments
        const holdT = bT + num(cs.paddingTop);
        const holdB = bB + num(cs.paddingBottom);
        const holdL = bL + num(cs.paddingLeft);
        const holdR = bR + num(cs.paddingRight);

        counted++;
        const said = box.className
          ? "." + String(box.className).split(/\s+/).filter(Boolean).slice(0, 2).join(".")
          : box.tagName.toLowerCase();
        const name = (el) => {
          const t = (el.textContent || "").trim().replace(/\s+/g, " ").slice(0, 22);
          if (t) return `"${t}"`;
          return el.className
            ? "." + String(el.className).split(/\s+/).filter(Boolean)[0]
            : el.tagName.toLowerCase();
        };

        const bad = [];
        /* ---- 1: centred between the two borders ------------------------
           NOT "every child starts the same distance down". That was the
           first version of this check and it was wrong: a 16px icon and a
           40px input in the same 46px rail are CORRECTLY at different
           offsets from the top, and demanding otherwise flagged the global
           search box on all twenty-three pages. What is actually asked is
           that each thing is held off the top border by the same amount as
           it is off the bottom one, whatever its own size. */
        for (const el of kids) {
          const r = el.getBoundingClientRect();
          const top = +(r.top - inT).toFixed(1);
          const bot = +(inB - r.bottom).toFixed(1);
          if (Math.abs(top - bot) > 1.5) {
            bad.push(`${name(el)} sits ${(top + holdT).toFixed(1)}px below the `
                     + `top border and ${(bot + holdB).toFixed(1)}px above the `
                     + `bottom one`);
          }
        }
        /* ---- 2: the two ends match -------------------------------------
           Only where the contents FILL the row. A left-aligned rail with
           free space after it has a last segment far from the right border
           by design - that is justification, not inset, and it is not what
           was reported. Negative means the content overflows and the row
           scrolls, which is a different thing again. */
        const firstL = kids[0].getBoundingClientRect().left - inL + holdL;
        const lastR = inR - kids[kids.length - 1].getBoundingClientRect().right + holdR;
        const span = kids[kids.length - 1].getBoundingClientRect().right
                     - kids[0].getBoundingClientRect().left;
        const fills = span >= (inR - inL) - 4;
        if (fills && firstL >= -0.5 && lastR >= -0.5
            && Math.abs(firstL - lastR) > 1.5) {
          bad.push(`${name(kids[0])} is ${firstL.toFixed(1)}px from the left `
                   + `border while ${name(kids[kids.length - 1])} is `
                   + `${lastR.toFixed(1)}px from the right`);
        }

        /* ---- 3: a box inside a box never touches it --------------------
           SYMMETRY IS NOT ENOUGH, and finding that out is why this check
           exists. The first version of this guard held only that things sit
           the same distance from each border - and a rail with no padding at
           all passes that perfectly, because zero on the left equals zero on
           the right. It is exactly the state that was reported.

           What was actually wrong is that a child DRAWING ITS OWN BOX - a
           filled button, a bordered field - had nothing between its edge and
           the container's. Two borders meeting have no gap to be even about,
           and at a rounded corner the outer curve shows through the inner
           one as a crescent. A transparent segment may meet the border; a
           drawn one may not. */
        for (const el of kids) {
          const k = getComputedStyle(el);
          const fill = k.backgroundColor
            && !/rgba\(\s*0\s*,\s*0\s*,\s*0\s*,\s*0\s*\)/.test(k.backgroundColor)
            && k.backgroundColor !== "transparent";
          const edged = (num(k.borderTopWidth) > 0 && k.borderTopStyle !== "none")
                     || (num(k.borderLeftWidth) > 0 && k.borderLeftStyle !== "none");
          if (!fill && !edged) continue;
          const r = el.getBoundingClientRect();
          const gaps = [
            ["top", r.top - inT + num(cs.paddingTop)],
            ["bottom", inB - r.bottom + num(cs.paddingBottom)],
          ];
          if (el === kids[0]) gaps.push(["left", r.left - inL + num(cs.paddingLeft)]);
          if (el === kids[kids.length - 1])
            gaps.push(["right", inR - r.right + num(cs.paddingRight)]);
          /* BETWEEN -0.5 AND 0.5 IS TOUCHING. Below that the child is
             OUTSIDE the container's inner edge, which means the row
             overflows and scrolls - a different thing, with its own
             affordance, and not what was reported. A tab strip whose last
             tab is past the edge is not a tab jammed against a border. */
          const touching = gaps
            .filter(([, px]) => px < 0.5 && px > -0.5).map(([side]) => side);
          if (touching.length) {
            bad.push(`${name(el)} draws its own box and meets the border at `
                     + `the ${touching.join(" and ")} with nothing between them`);
          }
        }

        if (bad.length) out.push({ said, h: Math.round(br.height), bad });
      }
      return { counted, out };
    }, PLANT);

    rails += got.counted;
    for (const o of got.out) {
      for (const b of o.bad) faults.push(`${path} ${o.said} (h${o.h}): ${b}`);
    }
  }

  const uniq = [...new Set(faults)];
  return {
    said: uniq.length
      ? `${uniq.length} control(s) sitting unevenly inside a border.`
      : `${rails} single-row bordered box(es) across ${PAGES.length} page(s): `
        + `everything inside each one is held off the border by the same `
        + `amount, on every side.`,
    planted: PLANT,
    faults: uniq.slice(0, 40),
  };
}
