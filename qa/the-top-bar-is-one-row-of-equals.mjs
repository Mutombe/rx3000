/**
 * THE TOP BAR IS ONE ROW OF EQUALS.
 *
 * Asked for from the counter: "i think we have been here before but i need us
 * to perfect the top nav, equality, intuitiveness, good design of components".
 * "We have been here before" is the important half - the bar has been tidied
 * at least twice, and the comments in `styles.css` record both rounds: one
 * about five heights in a 56px strip (40, 38, 34, 32, 26) and one about a
 * pill radius that was "the same too little to look deliberate and too much
 * to look right".
 *
 * A thing that has been fixed twice and drifted twice is not a tidying job,
 * it is a missing rule. See `symmetry-is-a-rule-not-a-polish`: measure the
 * offset and guard it, never nudge one screen. This is that guard.
 *
 * WHAT IT MEASURES, and why each one is the thing and not a proxy:
 *
 *  1. ONE HEIGHT. Every control the bar offers stands at the same height. A
 *     control nested inside another is measured against its own container,
 *     not against the bar, because an input inside a bordered box is
 *     correctly two pixels shorter than the box - that is not a fault and a
 *     flat "all heights equal" test would call it one.
 *  2. ONE VERTICAL CENTRE. Every control shares a mid-line, to half a pixel.
 *     Two controls of equal height sitting one pixel apart vertically is the
 *     fault nobody can name but everybody sees.
 *  3. ONE RADIUS FAMILY. A top-level control wears the bar's radius. An inner
 *     segment wears the track's radius less its padding, which is a
 *     different number by construction - so segments are checked against
 *     their own track rather than against the bar.
 *  4. EQUAL GAPS. The spaces between neighbours are equal, except across a
 *     separator, which is allowed its own wider gap but must be SYMMETRIC
 *     about itself. A separator with 16px on one side and 4px on the other
 *     is the fault; 16 and 16 is the design.
 *  5. NOTHING ROUND BUT A PERSON. `border-radius: 50%` means a face here -
 *     `.me-avatar` and `Blobatar` are the only circles in the product. A
 *     round scanner button beside a square bell was how this one was found.
 *
 * Run: node qa/the-top-bar-is-one-row-of-equals.mjs
 * Plant: --plant, which sets one control two pixels taller and re-checks in
 *        a fresh browser - `a-guard-on-a-proxy-is-not-a-guard`, so the plant
 *        has to move the real measured thing.
 */
const UI = process.env.RX_UI || "http://127.0.0.1:5180";
const PAGES = ["/stock", "/", "/dispense", "/scripts", "/system"];
const PLANT = process.argv.includes("--plant");

export default async function run(page, ui) {
  await page.setViewportSize({ width: 1600, height: 950 });
  await page.goto(`${UI}/login`, { waitUntil: "domcontentloaded" });
  await page.waitForTimeout(2500);
  const seen = await ui.snapshot();
  const fields = [...seen.matchAll(/@(e\d+) (textbox|password)/g)].map((m) => m[1]);
  if (fields.length < 2) return { fault: "the sign-in form was not drawn", seen };
  await ui.fill("@" + fields[0], "admin");
  await ui.fill("@" + fields[1], "admin123");
  const go = seen.match(/@(e\d+) button "Sign in"/)?.[1]
          ?? seen.match(/@(e\d+) button/)?.[1];
  await ui.click("@" + go);
  await page.waitForTimeout(9000);

  const faults = [];
  let counted = 0;

  for (const path of PAGES) {
    await page.goto(UI + path, { waitUntil: "domcontentloaded" });
    await page.waitForTimeout(2600);

    const got = await page.evaluate((plant) => {
      document.querySelectorAll(".ax,.ax-dock").forEach((n) => n.remove());
      const bar = document.querySelector("header.topbar")
               || document.querySelector(".topbar")
               || document.querySelector("header");
      if (!bar) return { fault: "no top bar on this page" };

      if (plant) {
        // THE REAL MEASURED THING, not a class name: two pixels on one
        // control's height, which is exactly the drift this guard exists for
        // and is invisible to anybody not measuring.
        const victim = bar.querySelector(".bell, .ax-chip, .me");
        if (victim) victim.style.height = "34px";
      }

      const box = (el) => el.getBoundingClientRect();
      const br = box(bar);
      const shown = (el) => {
        const r = box(el);
        return r.width > 1 && r.height > 1 && getComputedStyle(el).visibility !== "hidden";
      };
      const name = (el) =>
        (String(el.className || "").split(/\s+/).filter(Boolean)[0]
         || el.tagName.toLowerCase());

      /* A control the bar itself offers, as against one that lives INSIDE
         another control's chrome.

         "Not inside another interactive element" was the obvious test and it
         was wrong: the search input's box is a `div` and the theme track is a
         `div`, so a text field correctly two pixels shorter than its own
         bordered box, and three segments correctly inset inside a padded
         track, were all reported as controls of the wrong height. Which is
         exactly the shape of `a-guard-on-a-proxy-is-not-a-guard`: the test
         measured a tag name where the thing that matters is whether the
         parent draws a box of its own.

         So: a parent that has a border or a fill is CHROME, and its children
         are segments measured against it. A parent that is only a layout
         wrapper - `position: relative`, a flex row, nothing drawn - is not,
         and its children stand on the bar in their own right. */
      const chrome = (el) => {
        if (!el || el === bar) return null;
        const cs = getComputedStyle(el);
        const bg = cs.backgroundColor;
        const filled = bg && bg !== "transparent"
                       && !/rgba\(\s*0\s*,\s*0\s*,\s*0\s*,\s*0\s*\)/.test(bg);
        const bordered = (parseFloat(cs.borderTopWidth) || 0) > 0
                         && cs.borderTopStyle !== "none";
        return (filled || bordered) ? el : chrome(el.parentElement);
      };
      const all = [...bar.querySelectorAll("button,a,select,input,[role=button]")]
        .filter(shown);
      const hostOf = new Map();
      for (const el of all) {
        const host = chrome(el.parentElement);
        if (host && host !== bar && !all.includes(host)) hostOf.set(el, host);
        else if (host && all.includes(host)) hostOf.set(el, host);
      }
      const outer = all.filter((el) => !hostOf.has(el));
      const inner = all.filter((el) => hostOf.has(el));

      const of = (el) => {
        const r = box(el);
        const cs = getComputedStyle(el);
        return {
          said: name(el),
          text: (el.textContent || "").trim().slice(0, 14),
          h: Math.round(r.height),
          mid: +(r.top + r.height / 2).toFixed(1),
          radius: cs.borderTopLeftRadius,
          round: cs.borderTopLeftRadius === "50%"
                 || parseFloat(cs.borderTopLeftRadius) >= r.height / 2 - 0.6,
          face: Boolean(el.closest(".me-avatar, .blobatar, .avatar"))
                || /avatar|blobatar/i.test(String(el.className || "")),
        };
      };

      /* The gaps along the bar, with the separators marked. A separator is a
         hairline with no content - it is furniture, so it is not a control,
         but the gap either side of it is its own. */
      const strip = [...bar.children].filter((el) => {
        const r = box(el);
        return r.width > 0.5 && getComputedStyle(el).display !== "none";
      }).map((el) => {
        const r = box(el);
        return {
          said: name(el),
          left: +(r.left - br.left).toFixed(1),
          right: +(r.right - br.left).toFixed(1),
          sep: r.width <= 2,
        };
      }).sort((a, b) => a.left - b.left);

      const gaps = [];
      for (let i = 1; i < strip.length; i++) {
        gaps.push({
          after: strip[i - 1].said, before: strip[i].said,
          px: +(strip[i].left - strip[i - 1].right).toFixed(1),
          acrossSep: strip[i - 1].sep || strip[i].sep,
        });
      }

      return {
        barHeight: Math.round(br.height),
        outer: outer.map(of),
        inner: inner.map((el) => {
          const o = of(el);
          const host = hostOf.get(el) || el.parentElement;
          const hr = host ? box(host) : null;
          const hcs = host ? getComputedStyle(host) : null;
          o.inside = host ? name(host) : "?";
          o.hostH = hr ? Math.round(hr.height) : 0;
          o.hostRadius = hcs ? hcs.borderTopLeftRadius : "";
          o.hostPad = hcs ? parseFloat(hcs.paddingTop) || 0 : 0;
          o.hostBorder = hcs ? parseFloat(hcs.borderTopWidth) || 0 : 0;
          return o;
        }),
        gaps,
      };
    }, PLANT);

    if (got.fault) { faults.push(`${path}: ${got.fault}`); continue; }
    counted += got.outer.length + got.inner.length;

    // ---- 1. one height -------------------------------------------------
    const heights = [...new Set(got.outer.map((c) => c.h))];
    if (heights.length > 1) {
      const tally = {};
      for (const c of got.outer) (tally[c.h] ??= []).push(c.said);
      const common = Number(Object.keys(tally)
        .sort((a, b) => tally[b].length - tally[a].length)[0]);
      for (const c of got.outer) {
        if (c.h !== common) {
          faults.push(`${path}: ${c.said} stands ${c.h}px tall where `
                      + `${tally[common].length} other control(s) on the bar `
                      + `stand ${common}px`);
        }
      }
    }

    // ---- 2. one vertical centre ----------------------------------------
    const mids = got.outer.map((c) => c.mid);
    if (mids.length) {
      const lo = Math.min(...mids), hi = Math.max(...mids);
      if (hi - lo > 0.51) {
        const off = got.outer.filter((c) => Math.abs(c.mid - lo) > 0.51);
        for (const c of off) {
          faults.push(`${path}: ${c.said} sits ${(c.mid - lo).toFixed(1)}px `
                      + `below the bar's other controls`);
        }
      }
    }

    // ---- 3. one radius family ------------------------------------------
    const radii = got.outer.filter((c) => !c.face).map((c) => c.radius);
    const rTally = {};
    for (const r of radii) rTally[r] = (rTally[r] ?? 0) + 1;
    const house = Object.keys(rTally).sort((a, b) => rTally[b] - rTally[a])[0];
    for (const c of got.outer) {
      if (!c.face && c.radius !== house) {
        faults.push(`${path}: ${c.said} has ${c.radius} corners where `
                    + `${rTally[house]} other control(s) on the bar have ${house}`);
      }
    }
    /* An inner segment against its own track: the track's radius less its
       padding and border is the only correct answer, and it is not the bar's. */
    for (const c of got.inner) {
      const want = Math.max(0, parseFloat(c.hostRadius) - c.hostPad);
      const has = parseFloat(c.radius);
      if (Number.isFinite(want) && Number.isFinite(has) && Math.abs(has - want) > 1.01) {
        faults.push(`${path}: ${c.said} inside ${c.inside} has ${c.radius} `
                    + `corners where its track's ${c.hostRadius} less `
                    + `${c.hostPad}px of padding asks for ${want}px`);
      }
      const room = c.hostH - 2 * (c.hostPad + c.hostBorder);
      if (room > 0 && Math.abs(c.h - room) > 1.01) {
        faults.push(`${path}: ${c.said} is ${c.h}px tall inside a `
                    + `${c.hostH}px ${c.inside} that leaves ${room}px`);
      }
    }

    // ---- 4. equal gaps, and a symmetric separator ----------------------
    const plain = got.gaps.filter((g) => !g.acrossSep).map((g) => g.px);
    if (plain.length > 1) {
      const lo = Math.min(...plain), hi = Math.max(...plain);
      if (hi - lo > 1.01) {
        faults.push(`${path}: the bar's gaps run from ${lo}px to ${hi}px `
                    + `(${got.gaps.filter((g) => !g.acrossSep)
                        .map((g) => `${g.after}|${g.px}|${g.before}`).join(", ")})`);
      }
    }
    for (let i = 1; i < got.gaps.length; i++) {
      const a = got.gaps[i - 1], b = got.gaps[i];
      // the two gaps that meet at one separator
      if (a.before === b.after && (a.acrossSep && b.acrossSep)) {
        if (Math.abs(a.px - b.px) > 1.01) {
          faults.push(`${path}: the separator ${a.before} has ${a.px}px `
                      + `before it and ${b.px}px after it`);
        }
      }
    }

    // ---- 5. nothing round but a person ---------------------------------
    for (const c of got.outer) {
      if (c.round && !c.face) {
        faults.push(`${path}: ${c.said}${c.text ? ` ("${c.text}")` : ""} is `
                    + `drawn as a circle, and a circle means a person here`);
      }
    }
  }

  return {
    said: faults.length
      ? `${faults.length} fault(s) in the top bar.`
      : `${counted} top-bar control(s) across ${PAGES.length} page(s): one `
        + `height, one centre line, one radius, equal gaps, and nothing round `
        + `but a face.`,
    planted: PLANT,
    faults,
  };
}
