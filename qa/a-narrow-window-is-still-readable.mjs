/**
 * THE PRODUCT AT EVERY WIDTH IT IS ACTUALLY USED AT.
 *
 * The ask was "make the screen responsive to smaller screens... top nav, side
 * bar, pages, tables". Measured first, because "responsive" is four different
 * faults and three of them were not happening:
 *
 *   the shell      already collapses - the nav is 56px at every width tested
 *   page overflow  nothing overflowed the viewport on 20 pages x 6 widths
 *   the tab rail   already scrolls, with a visible hairline saying so
 *   THE TABLES     wanted 476px more than they had at 430px, behind a
 *                  sideways scroll nothing on screen mentioned
 *
 * So this holds the four things that were actually wrong, and keeps holding
 * the one that was already right:
 *
 *  1. NOTHING OVERFLOWS THE VIEWPORT. A page that scrolls sideways is the
 *     single most common way an application feels broken.
 *  2. NO TABLE SCROLLS SIDEWAYS. It drops its least important columns
 *     instead, and says which.
 *  3. NO COLUMN HEADING IS CUT. A clipped value can be widened to or hovered;
 *     a clipped heading is a column nobody can identify, so there is nothing
 *     to decide to widen. The inventory was headed "SCHED..." at 430px.
 *  4. NO FIGURE IS TRUNCATED. "$189..." is not a shortened price, it is a
 *     wrong one, and nothing on screen says so. Checked on money cells
 *     specifically, because the defence for a clipped name - hover it - does
 *     not exist for a number somebody is about to read aloud.
 *
 * Run through the browser skill, like the other .mjs guards.
 */
const PAGES = ["/", "/stock", "/patients", "/scripts", "/orders", "/suppliers",
               "/quotations", "/targets", "/payables", "/money-owed"];
const WIDTHS = [1280, 1024, 860, 720, 560, 430];

export default async function run(page, ui) {
  await page.setViewportSize({ width: 1600, height: 950 });
  await page.goto("http://127.0.0.1:5180/login", { waitUntil: "domcontentloaded" });
  await page.waitForTimeout(2500);
  const s = await ui.snapshot();
  const f = [...s.matchAll(/@(e\d+) (textbox|password)/g)].map((m) => m[1]);
  if (f.length < 2) return { error: "no sign-in fields" };
  await ui.fill("@" + f[0], "admin");
  await ui.fill("@" + f[1], "admin123");
  await ui.click("@" + (s.match(/@(e\d+) button "Sign in"/)?.[1]
                        || s.match(/@(e\d+) button/)?.[1]));
  await page.waitForTimeout(9000);

  const faults = [];
  let combos = 0;

  for (const path of PAGES) {
    for (const w of WIDTHS) {
      combos++;
      await page.setViewportSize({ width: w, height: 900 });
      await page.goto("http://127.0.0.1:5180" + path, { waitUntil: "domcontentloaded" });
      await page.waitForTimeout(2400);
      const r = await page.evaluate((vw) => {
        document.querySelectorAll(".ax,.ax-dock").forEach((n) => n.remove());
        const said = [];

        // 1. the page itself
        const de = document.documentElement;
        const over = de.scrollWidth - de.clientWidth;
        if (over > 1) said.push(`the page scrolls sideways by ${over.toFixed(0)}px`);

        /* 2. a table that scrolls instead of narrowing.
              A COLUMN BEHIND A SCROLL, NOT A FEW PIXELS OF PADDING. Measured:
              a table sized to exactly its container still reports 8px of
              scroll extent, from a header cell's own padding and sort caret
              overflowing a cell that clips them anyway - nothing is hidden
              and nothing can be scrolled to. A column that is actually off
              the edge is hundreds of pixels, not eight.
              The small ones are still reported, as `a table overflows by`,
              so they are visible here and cannot quietly grow; they do not
              fail the guard, because failing on an artefact teaches the next
              person to ignore it. */
        for (const sc of document.querySelectorAll(".dt-scroll")) {
          const off = sc.scrollWidth - sc.clientWidth;
          if (off > 24) {
            said.push(`a table scrolls sideways by ${off.toFixed(0)}px, `
                      + `which is a column nobody can see`);
          } else if (off > 2) {
            said.push(`NOTE a table overflows by ${off.toFixed(0)}px `
                      + `(nothing hidden)`);
          }
        }

        /** How many pixels of this element's content are cut off.
         *
         *  MEASURED, NOT A BOOLEAN. The first version asked only whether
         *  `scrollWidth > clientWidth`, and reported a cell holding "0" as a
         *  truncated figure - a header's leading icon and a sort caret each
         *  overflow a cell that clips them by a pixel or two while every
         *  character of the text is on screen. A pixel is not a truncation;
         *  it is sub-pixel layout. Four is about one narrow character at this
         *  size, which is the smallest cut a reader could actually be misled
         *  by. The amount is printed so the line is checkable rather than
         *  taken on trust. */
        const cutBy = (el) => el.scrollWidth - el.clientWidth;

        // 3. headings
        for (const th of document.querySelectorAll(".dt thead th")) {
          const text = (th.innerText || "").trim();
          if (!text) continue;
          const inner = th.firstElementChild || th;
          const by = Math.max(cutBy(th), cutBy(inner));
          if (by > 4) {
            said.push(`the heading "${text.slice(0, 18)}" is cut off `
                      + `by ${by.toFixed(0)}px`);
          }
        }

        /* 4. figures.
              A NUMBER, not merely a right-aligned cell. The first version of
              this matched anything right-aligned and reported "26 repeats
              lef" as a truncated figure - which is a truncated SENTENCE, and
              those are allowed here: a clipped word is visibly clipped and
              shows in full on hover. The distinction this guard is about is
              that a clipped number has neither of those defences, so it is
              only a fault when the cell actually holds one. */
        const NUMBER = /^[^A-Za-z]*[\d][\d.,\s%$-]*$/;
        for (const td of document.querySelectorAll(".dt tbody td.num, .dt tbody td[align='right']")) {
          const text = (td.innerText || "").trim();
          if (!text || !NUMBER.test(text)) continue;
          const inner = td.firstElementChild || td;
          const by = Math.max(cutBy(td), cutBy(inner));
          if (by > 4) {
            said.push(`a figure is cut off by ${by.toFixed(0)}px: `
                      + `"${text.slice(0, 14)}"`);
          }
        }
        return said;
      }, w);

      // Collapse repeats: fifty rows with the same cut column is one fault.
      const seen = new Map();
      for (const line of r) seen.set(line, (seen.get(line) || 0) + 1);
      for (const [line, n] of seen) {
        faults.push(`${path} @${w}: ${line}${n > 1 ? `  (x${n})` : ""}`);
      }
    }
  }

  /* A NOTE IS NOT A FAULT, and both are printed. */
  const notes = faults.filter((f) => f.includes("NOTE "));
  const real = faults.filter((f) => !f.includes("NOTE "));
  if (real.length) {
    return {
      failed: true,
      notes: notes.slice(0, 10),
      said: `${real.length} fault(s) across ${combos} page-and-width `
            + `combinations.`,
      faults: real.slice(0, 40),
    };
  }
  return {
    ok: true,
    said: `${combos} page-and-width combinations: no column is hidden behind `
          + `a scroll, no heading is cut and no figure is truncated.`,
    notes: notes.slice(0, 10),
  };
}
