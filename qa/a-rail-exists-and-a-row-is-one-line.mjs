/** Does the page HAVE a rail, and is a table row one line high?
 *
 *  WHAT WENT WRONG, AND WHY NOTHING HERE CAUGHT IT
 *
 *  `/quotations` drew its search box, its date range, its Standing dropdown
 *  and its New-quotation button as four direct children of `.page`, which is
 *  `display: block`. Measured at 1500px:
 *
 *      space between the dropdown and the button      0px
 *      space between the controls and the list        2px
 *      rail border                                    none
 *
 *  `FilterBar` returns a BARE FRAGMENT - it draws the controls and nothing
 *  around them - so every property of a rail is supplied by whatever wraps
 *  it. Ten of the eleven callers wrap it, eight in a `.dt-filters` of their
 *  own and three by handing it to `DataTable` as its `toolbar`, which wraps it
 *  at `DataTable.tsx:760`. One did not, and that page had no rail at all.
 *
 *  THE TWO GUARDS THAT SHOULD HAVE HAD IT BOTH MEASURE RAILS THAT EXIST.
 *  `a-filter-rail-is-one-height` compares the controls inside a rail;
 *  `a-button-row-owns-its-own-gap` compares the gaps inside one. Neither asks
 *  whether there is a rail, and on a page with none both of them find no rail,
 *  measure nothing, and say nothing. A missing container is invisible to every
 *  check written in terms of that container - which is the general lesson, and
 *  the reason check 1 is phrased from the CONTROL outwards rather than from
 *  the rail inwards.
 *
 *  THE SECOND HALF: A ROW IS ONE LINE
 *
 *  Asked for in these words - "every data table row in our system has the
 *  height of the table in dispensary history, that should be the standard
 *  everywhere, no more 2 lines in a cell, keep the important ones."
 *
 *  Measured, that standard is 32px: 6px of padding either side of an 18.85px
 *  line box. What broke it was 184 second lines inside cells across 70 files -
 *  `<div className="muted small">` under the value - each turning a 32px row
 *  into 44 or 49. They are set inline with a separator now rather than
 *  deleted, because deleting 184 of them removes information somebody relies
 *  on, and `.cell-own-line` is the opt-out for the ones that must stack.
 *
 *  WHAT IT CHECKS
 *
 *    1. Every filter control on every page is inside a rail. Asked of the
 *       control, not of the rail, so a page with no rail fails rather than
 *       falling silent.
 *    2. A rail stands clear of the thing it filters - at least 16px - unless
 *       it is nested inside `.dt-toolbar`, where a zero margin is deliberate.
 *    3. Two controls side by side in a rail are separated, either by space
 *       between their boxes or by the rail's own hairline plus the segment's
 *       padding. Both are legitimate; neither being present is not.
 *    4. A table row holding only text is one line high, and a second line in
 *       a cell does not make it two - measured against the real stylesheet on
 *       markup this guard supplies, because the dev API serves no rows.
 *
 *  Run:  node <browser-automation>/browser.mjs http://localhost:5180/ \
 *          --script qa/a-rail-exists-and-a-row-is-one-line.mjs
 *        PLANT=1 before it to check the plants.
 */

/** Pages that carry a filter rail of some shape. `/quotations` first, because
 *  it is the one that was wrong. */
const PAGES = [
  "/quotations",
  "/dispensing-history",
  "/stock",
  "/credit-accounts",
  "/ledger?tab=journal",
  "/accounts",
  "/payables",
];

/** The classes that mean "a row of controls above a table". */
const RAILS = ".dt-filters, .filter-bar, .toolbar, .dt-toolbar";

/** The classes `FilterBar` draws. Each one is a filter control, and each one
 *  belongs inside a rail. */
const CONTROLS = ".filter-search, .filter-range, .filter-dim, .filter-clear";

/** The least space that reads as "these are two separate controls". */
const APART = 8;

/** The least space between a rail and the thing it filters. */
const CLEAR = 16;

/** One line, plus a pixel of rounding either way. A plain `.dt` row is 32 and
 *  `.dt-comfortable` is 33, so the standard is a band rather than a number. */
const ONE_LINE = 36;

const PLANT = !!process.env.PLANT;

/** Markup for check 4. Deliberately the SHAPES THE PRODUCT WRITES, not the
 *  end state: a plain value, a value with a `muted small` under it, a pill
 *  with one under it, and a cell holding a button. The stylesheet is what is
 *  under test, so this fixture supplies only the input to it. */
const FIXTURE = `
  <div id="rx-row-fixture" style="position:fixed;left:0;top:0;width:900px;
       visibility:hidden;pointer-events:none;z-index:-1">
    <table class="dt">
      <tbody data-which="rows">
        <tr data-shape="plain"><td>QT-0001</td><td>CITY CLINIC</td></tr>
        <tr data-shape="second-line"><td>QT-0002</td>
          <td>HARARE CENTRAL<div class="muted small">Their ref PO-99214</div></td></tr>
        <tr data-shape="pill-and-line"><td>QT-0003</td>
          <td><span class="pill tone-warn">expired</span>
              <div class="muted small">its date has passed</div></td></tr>
        <tr data-shape="opted-out"><td>QT-0004</td>
          <td>BULAWAYO<div class="muted small cell-own-line">kept on its own line</div></td></tr>
        <!-- THE WILL CALL SHAPE, which the first version of the rule missed
             because its second lines are not called 'muted small'. Three
             continuations in one cell, one of them a bespoke class. -->
        <tr data-shape="will-call"><td>ADAMS</td>
          <td><b>AMOXICILLIN 500MG</b>
            <div class="wc-directions">One three times a day after food</div>
            <div class="muted small">RX261100295 &middot; V TOKONYAI</div>
            <div class="muted small"><b>$4.10 to pay</b></div></td></tr>
        <!-- A bare 'muted', and a 'cell-note': two more names the list missed. -->
        <tr data-shape="bare-muted"><td>SMITH</td>
          <td>CIPROFLOXACIN<div class="muted">not on the aid</div>
            <div class="cell-note">asked for a quote first</div></td></tr>
        <!-- AND A REAL CONTAINER, which must survive. A grid laid out inline
             is destroyed, so the exemption list is load-bearing. -->
        <tr data-shape="container"><td>JONES</td>
          <td><div class="count-cell"><span>12</span><span>packs</span></div></td></tr>
      </tbody>
    </table>
    <div class="qt-add" id="rx-add-fixture">
      <div class="field span-6"><label>Quantity</label><input value="1"></div>
      <div class="field span-2"><label>Find a product</label>
        <input placeholder="Name or catalogue number"></div>
      <div class="field span-2"><label>Or write it in</label>
        <input placeholder="Reteplase 18mg">
        <div class="hint">For something the shop does not stock.</div></div>
      <div class="qt-add-buttons">
        <button class="btn">Add line</button>
        <button class="btn ghost">As a heading</button>
      </div>
    </div>
  </div>`;

export default async function run(page) {
  await page.setViewportSize({ width: 1500, height: 1000 });

  await page.goto("http://localhost:5180/login",
                  { waitUntil: "domcontentloaded" });
  await page.waitForSelector("input", { timeout: 20000 });
  const boxes = await page.locator("input").all();
  if (boxes.length < 2) {
    return { ok: false, why: "the sign-in form was not on /login, so nothing "
                           + "was measured. Is the dev UI on 5180?" };
  }
  await boxes[0].fill("admin");
  await boxes[1].fill("admin123");
  await page.keyboard.press("Enter");
  await page.waitForTimeout(4000);

  const out = { ok: true, pages: [], failures: [], notReachable: [] };
  let controlsSeen = 0;
  let railsSeen = 0;

  for (const path of PAGES) {
    await page.goto(`http://localhost:5180${path}`,
                    { waitUntil: "domcontentloaded" });
    await page.waitForTimeout(2600);

    if (PLANT) {
      // PLANT 1 - UNWRAP THE RAIL. The children are lifted out of it and put
      // where `/quotations` had them: direct children of `.page`. This is the
      // fault exactly as it shipped, not an approximation of it.
      await page.evaluate((sel) => {
        const rail = document.querySelector(sel);
        const host = rail?.closest(".page");
        if (!rail || !host) return;
        const at = rail.nextSibling;
        while (rail.firstChild) host.insertBefore(rail.firstChild, at);
        rail.remove();
      }, ".page > .dt-filters, .page > .filter-bar, .page > .toolbar");
      // PLANT 2 and 3 - the rail keeps its box but loses its spacing and its
      // hairlines, which is how the same page reads on a caller that wraps
      // FilterBar in a bare div rather than in `.dt-filters`.
      await page.addStyleTag({ content: `
        .dt-filters, .filter-bar, .toolbar { margin-bottom: 0 !important; }
        .dt-filters > *, .filter-bar > *, .toolbar > * {
          border-left: none !important; padding-inline: 0 !important;
        }` });
      await page.waitForTimeout(250);
    }

    const found = await page.evaluate(
      ({ RAILS, CONTROLS, APART, CLEAR }) => {
        const px = (v) => Math.round(v);
        const seen = { controls: [], rails: [] };

        // ---- check 1: asked of the CONTROL ----------------------------
        for (const c of document.querySelectorAll(CONTROLS)) {
          const box = c.getBoundingClientRect();
          if (box.height === 0) continue;         // not on screen, not evidence
          seen.controls.push({
            what: (c.className || c.tagName).toString().slice(0, 26),
            inRail: !!c.closest(RAILS),
            parent: (c.parentElement?.className || c.parentElement?.tagName
                     || "").toString().slice(0, 30),
          });
        }

        // ---- checks 2 and 3: asked of each rail ------------------------
        for (const rail of document.querySelectorAll(RAILS)) {
          const box = rail.getBoundingClientRect();
          if (box.height === 0) continue;
          const cs = getComputedStyle(rail);
          // A rail inside another rail, or inside `.dt-toolbar`, is a segment
          // of it rather than a rail standing over a table. Its own margin is
          // deliberately zero and the outer one carries the spacing.
          const nested = !!rail.parentElement?.closest(RAILS);

          let next = rail.nextElementSibling;
          while (next && next.getBoundingClientRect().height === 0) {
            next = next.nextElementSibling;
          }

          const kids = [...rail.children]
            .map((k) => ({ el: k, b: k.getBoundingClientRect() }))
            .filter((k) => k.b.height > 0);

          // Two controls side by side are separated by space between their
          // boxes OR by the hairline the rail draws on the later one's left
          // edge plus that segment's own padding. Both are the house design.
          const tight = [];
          for (let i = 1; i < kids.length; i += 1) {
            const a = kids[i - 1];
            const b = kids[i];
            if (px(a.b.top) !== px(b.b.top)) continue;    // different lines
            const space = b.b.left - a.b.right;
            if (space >= APART) continue;
            const bs = getComputedStyle(b.el);
            const hairline = parseFloat(bs.borderLeftWidth) > 0;
            const padded = parseFloat(bs.paddingLeft) >= APART;
            if (hairline && padded) continue;
            tight.push({
              a: (a.el.className || a.el.tagName).toString().slice(0, 22),
              b: (b.el.className || b.el.tagName).toString().slice(0, 22),
              space: px(space), hairline, pad: px(parseFloat(bs.paddingLeft)),
            });
          }

          // MEASURED FROM THE LOWEST CONTROL, NOT THE RAIL'S BORDER.
          //
          // `.dt-toolbar` carries its own bottom padding and a zero margin:
          // the space is inside it rather than under it, and a rail measured
          // at its border box reports 0px while 16 pixels of clear room sit
          // right there on the screen. Both /stock and /accounts failed that
          // way on the first run - a true measurement of the wrong distance.
          //
          // What a reader actually sees is the gap between the last control
          // and the top of the table, so that is the distance. It still
          // catches the fault this guard was written for: on `/quotations`
          // before the fix the lowest control's bottom was 2px above the
          // card, whichever box it was measured from.
          const lowest = kids.length
            ? Math.max(...kids.map((k) => k.b.bottom)) : box.bottom;
          seen.rails.push({
            cls: rail.className.toString().slice(0, 40),
            nested,
            kids: kids.length,
            mb: px(parseFloat(cs.marginBottom)),
            below: next
              ? px(next.getBoundingClientRect().top - lowest) : null,
            nextCls: next
              ? (next.className || next.tagName).toString().slice(0, 26) : null,
            tight,
          });
        }
        return seen;
      }, { RAILS, CONTROLS, APART, CLEAR });

    controlsSeen += found.controls.length;
    railsSeen += found.rails.length;
    out.pages.push({ path, controls: found.controls.length,
                     rails: found.rails.length });

    for (const c of found.controls) {
      if (!c.inRail) {
        out.failures.push(
          `${path}: \`${c.what}\` is not inside a rail - its parent is `
          + `\`${c.parent}\`. A filter control outside a rail has no gap to `
          + `the control beside it and no space above the list it filters.`);
      }
    }
    for (const r of found.rails) {
      if (!r.nested && r.below !== null && r.below < CLEAR) {
        out.failures.push(
          `${path}: the rail \`${r.cls}\` sits ${r.below}px above `
          + `\`${r.nextCls}\`, the thing it filters. At least ${CLEAR} is the `
          + `page's rhythm; a bordered rail this close reads as one box with `
          + `the table.`);
      }
      for (const t of r.tight) {
        out.failures.push(
          `${path}: in \`${r.cls}\`, \`${t.b}\` sits ${t.space}px from `
          + `\`${t.a}\` with ${t.hairline ? "a hairline" : "no hairline"} and `
          + `${t.pad}px of padding. Two controls need space between their `
          + `boxes or a rule and padding between them.`);
      }
    }
  }

  // ---- check 4: one row, one line -----------------------------------
  //
  // MEASURED ON MARKUP THIS GUARD SUPPLIES, because the dev API on 8177
  // predates most of these routes and serves no rows - every `.dt` on screen
  // holds skeletons, and a skeleton row is whatever height the skeleton is.
  // The stylesheet is the thing under test and it is the real one, loaded by
  // the real app, so the fixture is the INPUT to the rule rather than its
  // result. A fixture that set the heights would prove nothing.
  await page.evaluate((html) => {
    document.getElementById("rx-row-fixture")?.remove();
    document.body.insertAdjacentHTML("beforeend", html);
  }, FIXTURE);

  if (PLANT) {
    // PLANT 4 - PUT THE SECOND LINES BACK ON THEIR OWN LINE, which is how
    // every one of the 184 of them drew before this.
    // PLANT 5 - PUT THE ADD ROW BACK ON FOUR TRACKS ALIGNED AT THE BOTTOM,
    // which is the row exactly as it shipped.
    await page.addStyleTag({ content: `
      .dt td :is(div, p):is(.muted.small, .small.muted) {
        display: block !important;
      }
      .qt-add {
        grid-template-columns: 6rem 2fr 2fr auto !important;
        align-items: end !important;
      }
      .qt-add > .field.span-6 { grid-column: span 6 !important; }
      .qt-add > .field.span-2 { grid-column: span 2 !important; }
      .qt-add > .qt-add-buttons { margin-top: 0 !important; }` });
  }
  await page.waitForTimeout(200);

  const rows = await page.evaluate((limit) => {
    const box = document.getElementById("rx-row-fixture");
    if (!box) return null;
    return [...box.querySelectorAll('[data-which="rows"] tr')].map((r) => ({
      shape: r.dataset.shape,
      h: Math.round(r.getBoundingClientRect().height),
      over: Math.round(r.getBoundingClientRect().height) > limit,
    }));
  }, ONE_LINE);

  // ---- check 5: the add row is horizontally symmetrical --------------
  //
  // "The fields here should be horizontally symmetrical, this is just standard
  // design etiquette." They were not, and could not be: the row declared four
  // grid tracks while the fields inside it carry `span-6`, `span-2`, `span-2`
  // from the twelve-column form grid, so the browser built SIX tracks - two of
  // them 0px - and the four controls landed on four different lines at 826,
  // 353, 257 and 191px wide.
  //
  // MEASURED, NOT READ. The spans are correct in the markup and the tracks are
  // correct in the stylesheet; it is only their meeting that is wrong, and
  // `grid-template-columns` reports back exactly what was written either way.
  const addRow = await page.evaluate(() => {
    const row = document.getElementById("rx-add-fixture");
    if (!row) return null;
    const px = (v) => Math.round(v);
    const cells = [...row.children].map((f) => {
      const label = f.querySelector("label");
      const input = f.querySelector("input, button");
      return {
        cls: (f.className || "").toString().slice(0, 20),
        w: px(f.getBoundingClientRect().width),
        labelTop: label ? px(label.getBoundingClientRect().top) : null,
        inputTop: input ? px(input.getBoundingClientRect().top) : null,
      };
    });
    return {
      tracks: getComputedStyle(row).gridTemplateColumns.split(" ").length,
      zeroTracks: getComputedStyle(row).gridTemplateColumns
        .split(" ").filter((t) => parseFloat(t) === 0).length,
      cells,
      // The two free-text fields are the pair that must match. They are the
      // only two cells asking for the same span.
      textWidths: cells.filter((c) => c.cls.includes("span-2")).map((c) => c.w),
      tops: [...new Set(cells.map((c) => c.inputTop))],
    };
  });

  if (!addRow) {
    out.notReachable.push("the add-row fixture did not mount");
  } else {
    out.addRow = addRow;
    if (addRow.zeroTracks > 0) {
      out.failures.push(
        `the quotation add row drew ${addRow.tracks} grid tracks, `
        + `${addRow.zeroTracks} of them 0px wide. A span that does not fit the `
        + `track count makes the browser invent columns.`);
    }
    const [a, b] = addRow.textWidths;
    if (a === undefined || b === undefined || Math.abs(a - b) > 2) {
      out.failures.push(
        `the add row's two text fields are ${addRow.textWidths.join(" and ")}`
        + `px wide. Two fields asking for the same span get the same width.`);
    }
    if (addRow.tops.length > 1) {
      out.failures.push(
        `the add row's controls start at ${addRow.tops.join(", ")}px - `
        + `${addRow.tops.length} different lines. Every control in one row `
        + `sits on one line, whichever of them carries a hint.`);
    }
  }

  if (!rows) {
    out.notReachable.push("the row fixture did not mount, so row height was "
                          + "not measured");
  } else {
    out.rows = rows;
    for (const r of rows) {
      // `opted-out` is MEANT to be two lines: it asks for its own line, which
      // is how "keep the important ones" is said in markup. A guard that
      // failed it would make the opt-out unusable.
      if (r.shape === "opted-out") {
        if (r.h <= ONE_LINE) {
          out.failures.push(
            `the \`cell-own-line\` opt-out drew at ${r.h}px - one line. A cell `
            + `that asks to keep its own line must keep it, or "keep the `
            + `important ones" cannot be said at all.`);
        }
        continue;
      }
      // A GRID LAID OUT INLINE IS DESTROYED, so the exemption list is checked
      // from the other direction too: a real container must still stack.
      if (r.shape === "container") {
        if (r.h <= ONE_LINE) {
          out.failures.push(
            `a cell holding a \`.count-cell\` grid drew at ${r.h}px - one `
            + `line. The rule has been applied to a container, which lays its `
            + `children out in a row and loses the shape it existed for.`);
        }
        continue;
      }
      if (r.over) {
        out.failures.push(
          `a \`${r.shape}\` row drew at ${r.h}px against a standard of `
          + `${ONE_LINE}. A second line in a cell is set inline after the `
          + `value it qualifies, not under it.`);
      }
    }
  }

  // ---- check 6: the top bar is one height and one centre line --------
  //
  // "Design the top nav so that the height of components look the same and
  // perfect, everything should look like it was meant to be where it is."
  //
  // Measured at 1500px before this, the eight components in a 56px strip
  // stood at FIVE heights: the global search 40, its box 38, the bell 34, the
  // three chips and the account menu 32, and the theme switch 26. Nothing was
  // off its centre line - the bar is `align-items: center`, so a short
  // control is centred and simply floats - which is why reading the source
  // found nothing and why this is measured.
  //
  // `.topbar-sep` IS EXEMPT AND SAYS SO IN ITS OWN RULE: "two thirds of the
  // control height it stands between, which is a proportion rather than a
  // number somebody picked." A rule drawn the full height of what it divides
  // is a column, not a separator.
  if (PLANT) {
    // PLANT 6 - the three heights the bar had before, put back.
    await page.addStyleTag({ content: `
      .topbar .gs-field { height: var(--control) !important; }
      .bell { width: 34px !important; height: 34px !important; }
      .theme-seg { height: auto !important; }
      .theme-opt { height: 20px !important; }` });
    await page.waitForTimeout(250);
  }

  const nav = await page.evaluate(() => {
    const bar = document.querySelector(".topbar");
    if (!bar) return null;
    const px = (v) => Math.round(v * 10) / 10;
    const box = bar.getBoundingClientRect();
    const parts = [];
    const walk = (el, depth) => {
      for (const kid of el.children) {
        const r = kid.getBoundingClientRect();
        if (r.height === 0 || getComputedStyle(kid).display === "none") continue;
        parts.push({
          depth,
          cls: (kid.className || kid.tagName).toString().slice(0, 28),
          h: px(r.height), mid: px(r.top + r.height / 2),
          x: px(r.left), r: px(r.right),
        });
        if (depth < 1) walk(kid, depth + 1);
      }
    };
    walk(bar, 0);
    return { barH: px(box.height), mid: px(box.top + box.height / 2), parts };
  });

  if (!nav) {
    out.notReachable.push("there is no `.topbar` on this page, so the top "
                          + "bar was not measured");
  } else {
    // A SEPARATOR IS NOT A COMPONENT. Nor is a bare glyph or a count badge:
    // what is being compared is the things somebody can point at.
    const SEP = /topbar-sep|bell-dot|badge|-count|svg/i;
    const own = nav.parts.filter((p) => p.depth === 0 && !SEP.test(p.cls));
    const heights = [...new Set(own.map((p) => p.h))].sort((a, b) => a - b);
    out.nav = { barH: nav.barH, heights,
                components: own.map((p) => `${p.cls} h=${p.h}`) };
    if (own.length < 4) {
      out.notReachable.push(`only ${own.length} components were found in the `
                            + `top bar, so its heights prove nothing`);
    } else if (heights.length > 1) {
      out.failures.push(
        `the top bar holds components at ${heights.join(", ")}px - `
        + `${heights.length} different heights in a ${nav.barH}px strip: `
        + `${own.map((p) => `${p.cls}=${p.h}`).join(", ")}. One bar, one `
        + `control height.`);
    }
    // And every one of them on the bar's own centre line, separator included.
    for (const p of nav.parts.filter((q) => q.depth === 0)) {
      if (Math.abs(p.mid - nav.mid) > 1) {
        out.failures.push(
          `\`${p.cls}\` in the top bar is centred on ${p.mid}px against the `
          + `bar's ${nav.mid}px. Everything on a bar sits on one line.`);
      }
    }
    // Nothing on a bar may sit on top of anything else on it.
    const row = nav.parts.filter((p) => p.depth === 0);
    for (let i = 1; i < row.length; i += 1) {
      const gap = Math.round((row[i].x - row[i - 1].r) * 10) / 10;
      if (gap < 0) {
        out.failures.push(
          `\`${row[i].cls}\` overlaps \`${row[i - 1].cls}\` in the top bar `
          + `by ${-gap}px.`);
      }
    }
  }

  const clean = out.failures.length === 0;

  // NOTHING IS PROVED BY A PAGE THAT DID NOT LOAD. Signed out, every selector
  // here finds nothing and every set is empty, which looks exactly like
  // agreement - so the guard says how much it actually measured.
  if (controlsSeen < 4 || railsSeen < 3 || !rows || !addRow || !out.nav) {
    out.ok = false;
    out.why = `only ${controlsSeen} filter controls, ${railsSeen} rails and `
            + `${rows ? rows.length : 0} fixture rows were measured`
            + `${addRow ? "" : ", and the add row did not mount"}`
            + `${out.nav ? "" : ", and the top bar was not found"}, so `
            + `nothing was proved. Is the dev UI on 5180 signed in? `
            + [...out.failures, ...out.notReachable].join("; ");
    return out;
  }

  if (PLANT) {
    out.ok = !clean;
    out.plant = clean
      ? "PLANT MISSED: the rail was unwrapped, its spacing and hairlines "
        + "removed, the cell second lines put back on their own line and the "
        + "add row put back on four tracks and the top bar back to five "
        + "heights, and nothing objected."
      : "PLANT CAUGHT: " + out.failures.slice(0, 6).join(" | ");
    return out;
  }
  out.ok = clean;
  if (clean) {
    out.said = `${controlsSeen} filter controls across ${PAGES.length} pages `
             + `are each inside a rail; ${railsSeen} rails stand clear of `
             + `what they filter and separate the controls in them; a text `
             + `row is ${rows.find((r) => r.shape === "plain")?.h}px and a `
             + `row with a second line in a cell is `
             + `${rows.find((r) => r.shape === "second-line")?.h}px; the `
             + `quotation add row draws ${addRow.tracks} tracks with none at `
             + `0px, its two text fields at ${addRow.textWidths[0]}px each, `
             + `and every control on one line; and the top bar's `
             + `${out.nav.components.length} components all stand at `
             + `${out.nav.heights[0]}px on one centre line.`;
  }
  return out;
}
