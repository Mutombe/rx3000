/**
 * A ROW IS AS TALL AS THE ROWS AROUND IT.
 *
 * Reported:
 *
 *   "in dispensary history why did you decide, to make make shortfalls and
 *    rejected claims rows have bigger height than the other items, they need
 *    to have a small height like the others"
 *
 * Nobody decided it. The chip-gap fix - "there is no space between
 * 'development' and 'simulators permitted' chip ... I NEED YOU TO FIX THIS
 * ACROSS THE ENTIRE APP" - put `white-space: normal` on every `.dt td` that
 * holds a badge, so a chip could drop below its value instead of widening the
 * column. `.dt td` is `nowrap`, and lifting it let the cell's PROSE wrap too.
 *
 * In the dispensing history's money column - 134px carrying an invoice number,
 * a figure, a payment word and the scheme's share - the text went to three
 * lines and the verdict chip to a fourth. 45px became 90px, on exactly the
 * rows carrying a verdict: rejected, reversed and shortfall. A cash row has no
 * chip, kept `nowrap`, and stayed 45px beside them.
 *
 * WHY THIS IS WORTH A GUARD AND NOT A FIX. The stylesheet already holds the
 * reason, at `main td > .muted`: "together they made every table in the
 * product ragged - a row was one line tall or two depending on whether that
 * particular record happened to have a telephone number, so the eye cannot
 * use the row height to track across a wide table, which is the one thing row
 * height is for". That rule flattens one known case. This measures the
 * property it was written for, across every table, whatever causes the next
 * breach.
 *
 * WHAT IT MEASURES. Per table, the height every row SHOULD be - the commonest
 * one, not the average, because an average drifts towards whatever is wrong -
 * and then any row more than a third taller than that. A third, because a
 * second line of body text in a 45px row is +19px (42%) and a chip dropping
 * below is +25px, while sub-pixel layout noise is under 1px.
 *
 * Deliberately NOT "every row is identical". A table with a genuine two-line
 * row design would fail that and be right to; a table where ONE record in
 * fifty is twice the others is the fault that was reported.
 *
 * Run:   node qa/a-row-is-as-tall-as-its-neighbours.mjs
 * Plant: --plant puts the wrap back on badge cells, which is the reported bug.
 */
const UI = process.env.RX_UI || "http://127.0.0.1:5180";
const PLANT = process.argv.includes("--plant");
const PAGES = [
  "/dispensing-history", "/scripts", "/claiming", "/patients", "/stock",
  "/suppliers", "/orders", "/people", "/ledger", "/money-owed", "/payables",
  "/repeats", "/deliveries", "/shifts", "/compliance", "/branches",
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
  let tables = 0;
  let rows = 0;

  for (const path of PAGES) {
    await page.goto(UI + path, { waitUntil: "domcontentloaded" });
    await page.waitForTimeout(3000);

    const got = await page.evaluate((plant) => {
      document.querySelectorAll(".ax,.ax-dock").forEach((n) => n.remove());
      if (plant) {
        // THE REPORTED BUG, put back: a cell holding a chip stops holding its
        // line, so the prose in it wraps and the row grows round it.
        const css = document.createElement("style");
        css.textContent =
          ".dt td:has(> .badge), .dt td:has(> .chip), .dt td:has(> .pill)"
          + " { white-space: normal !important; }";
        document.head.appendChild(css);
      }
      const out = [];
      let seenTables = 0;
      let seenRows = 0;

      for (const table of document.querySelectorAll("table")) {
        const body = table.tBodies[0];
        if (!body) continue;
        const trs = [...body.rows].filter((tr) => {
          const r = tr.getBoundingClientRect();
          // A spanning row - an expanded detail, an "add a line" row, a
          // message where the body would be - is not a record and has no
          // neighbours to match.
          const cells = [...tr.cells];
          const spans = cells.some((td) => (td.colSpan || 1) > 1);
          return r.height > 4 && !spans && cells.length > 1;
        });
        if (trs.length < 4) continue;      // too few to have a common height
        seenTables++;
        seenRows += trs.length;

        const heights = trs.map((tr) =>
          Math.round(tr.getBoundingClientRect().height));
        // THE COMMONEST HEIGHT, NOT THE AVERAGE. An average is dragged up by
        // the very rows this is looking for, so a table where a third of the
        // rows are double would quietly raise its own baseline and pass.
        const tally = new Map();
        for (const h of heights) tally.set(h, (tally.get(h) || 0) + 1);
        let usual = heights[0];
        let most = 0;
        for (const [h, n] of tally) if (n > most) { most = n; usual = h; }

        const said = table.className
          ? "." + String(table.className).split(/\s+/).filter(Boolean)[0]
          : "table";
        const over = [];
        for (const tr of trs) {
          const h = Math.round(tr.getBoundingClientRect().height);
          if (h <= usual * 1.33 + 1) continue;
          // Name it by something a person can find on the screen.
          const words = [...tr.cells]
            .map((td) => (td.textContent || "").trim().replace(/\s+/g, " "))
            .filter(Boolean).join(" · ").slice(0, 46);
          over.push(`${h}px against ${usual}px: ${words}`);
        }
        if (over.length) {
          out.push({ said, usual, of: trs.length, over: over.slice(0, 3),
                     n: over.length });
        }
      }
      return { seenTables, seenRows, out };
    }, PLANT);

    tables += got.seenTables;
    rows += got.seenRows;
    for (const o of got.out) {
      faults.push(`${path} ${o.said}: ${o.n} of ${o.of} row(s) taller than `
                  + `the ${o.usual}px the rest of the table is - `
                  + o.over.join(" | "));
    }
  }

  return {
    said: faults.length
      ? `${faults.length} table(s) with rows taller than their neighbours.`
      : `${rows} row(s) in ${tables} table(s) across ${PAGES.length} page(s): `
        + `no record row stands more than a third taller than the rest of `
        + `its own table.`,
    planted: PLANT,
    faults: faults.slice(0, 30),
  };
}
