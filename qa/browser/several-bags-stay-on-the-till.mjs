/**
 * SEVERAL BAGS STAY ON THE TILL. NONE OF THEM REPLACES ANOTHER.
 *
 * Reported twice, which is why this exists rather than a comment.
 *
 *   "if I search a script and then I select it, it appears in the table. When
 *    I search another one so that I can add it into the list, into that bucket
 *    for me to make a sale, it doesn't allow me to do that. It actually ends
 *    the session."
 *
 * The first fix was a confirmation before swapping, and it was the wrong fix:
 * it only asked when the BASKET had goods at risk, so with an empty basket the
 * first bag still vanished in silence. Reported again:
 *
 *   "it seems like the first rx in the table is replace by the second one even
 *    though the user may intent to add them all, why is that, we need
 *    flexibility"
 *
 * The right answer was that there was nothing to confirm. `addingTo` held one
 * `Sale`; it holds a list now, every bag is a row with its own figure and its
 * own remove, and one payment settles them - "in most cases if the cashier is
 * putting all those items together, 3 rx bags and OTC items like chocolate, it
 * means the person thats paying is the same".
 *
 * WHAT IS CHECKED, AND WHY EACH ONE WOULD HAVE CAUGHT THE BUG:
 *
 *  1. three bags are three rows. One row is the bug itself.
 *  2. each row shows ITS OWN figure. A row showing the total is a row that
 *     lies about itself, and three rows of 13.50 would read as 40.50.
 *  3. the figures ADD UP to what the till asks for. This is the only check
 *     here about money, and it is the one that matters: a customer hands over
 *     one figure for three bags.
 *  4. every row has a remove. It had none - the cell was literally
 *     `<span className="right" />` - so the only way off the till was a bar
 *     above the table. Found BY ITS OWN CLASS and not by being the only
 *     button in the cell: a Round button was later added ahead of it, and a
 *     `.right button` selector then found that instead, counted it as a
 *     remove and clicked it. Every check here would still have passed.
 *  4b. and every row can be rounded where it stands, with the dialog the row
 *     in Awaiting payment opens rather than a confirmation of its own.
 *  5. the "Adding to RX..." bar is gone. It named ONE bag, which is a thing
 *     that cannot be said about three, and its only remaining job was the way
 *     out that the rows now carry.
 *  6. taking one off leaves the others, and the address follows. The address
 *     IS the state here, so a reload has to put the same bags back.
 *
 * DRIVEN BY THE ADDRESS, not by pressing Add three times: `?add=a,b,c` is
 * exactly what three presses produce, and going in that way does not depend on
 * the search box finding anything, so the guard tests the till rather than the
 * fixtures behind it.
 *
 * Credentials from RX_TEST_USER / RX_TEST_PASS. The bags come from whatever is
 * awaiting payment, so nothing is seeded and no sale is settled - this guard
 * takes no money and writes nothing.
 */
export default async function run(page, ui) {
  const out = { said: [], failed: [] };
  const ok = (what, passed, detail = "") => {
    out.said.push(`${passed ? "OK  " : " X  "} ${what}${detail ? ` (${detail})` : ""}`);
    if (!passed) out.failed.push(what);
  };
  const money = (t) => {
    const m = /([0-9][0-9,]*\.[0-9]{2})/.exec(t || "");
    return m ? Number(m[1].replace(/,/g, "")) : null;
  };

  const user = process.env.RX_TEST_USER;
  const pass = process.env.RX_TEST_PASS;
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
  }
  const base = new URL(page.url()).origin;

  /* THREE BAGS THAT ARE REALLY WAITING, found WITHOUT guessing the API's
     address. The first version of this built a URL from the page's origin
     with the port stripped off and fetched `http://localhost/api/...`, which
     is not where the API is: the front end is served on one port and talks to
     another. It failed as a connection refusal and the guard reported
     "skipped" - which is the honest outcome of a broken probe, but it would
     have reported the same thing if the till were broken, and those must not
     look alike.
     So the ids come off the SCREEN, from the awaiting-payment list the till
     itself drew with whatever base it is configured with. `RX_TEST_BAGS` is
     for a dev API too old to serve that list, so the guard can still be run
     against a till by hand. */
  let ids = (process.env.RX_TEST_BAGS || "")
    .split(",").map((n) => Number(n.trim()) || 0).filter((n) => n > 0);
  if (ids.length < 3) {
    await page.goto(`${base}/pos`);
    await page.waitForTimeout(1200);
    const toPending = (await ui.snapshot())
      .match(/@(e\d+) button "[^"]*Awaiting payment[^"]*"/i)?.[1];
    if (toPending) { await ui.click(`@${toPending}`); await page.waitForTimeout(2000); }
    ids = await page.evaluate(() => {
      const found = [...document.querySelectorAll('a[href^="/sales/"]')]
        .map((a) => Number(a.getAttribute("href").split("/").pop()))
        .filter((n) => n > 0);
      return [...new Set(found)].slice(0, 3);
    });
  }
  if (ids.length < 3) {
    // Said as a SKIP and not a pass: three bags awaiting payment is a
    // precondition, and a guard that returns `passed: true` having checked
    // nothing is the thing this whole file is suspicious of.
    return { skipped: "fewer than three bags are awaiting payment on this "
                      + "till, so there was nothing to put on the counter. "
                      + "Set RX_TEST_BAGS=id,id,id to name them.", ids };
  }

  await page.goto(`${base}/pos?add=${ids.join(",")}`);
  await page.waitForFunction(
    () => document.querySelectorAll(".till-row.is-rx").length > 0
          || document.body.innerText.includes("could not be opened"),
    { timeout: 20000 },
  ).catch(() => {});
  await page.waitForTimeout(1500);

  const look = () => page.evaluate(() => {
    const grab = (t) => {
      const m = /([0-9][0-9,]*\.[0-9]{2})/.exec(t || "");
      return m ? Number(m[1].replace(/,/g, "")) : null;
    };
    const rows = [...document.querySelectorAll(".till-row.is-rx")];
    const btn = [...document.querySelectorAll("button")]
      .find((b) => /^Complete/.test(b.textContent.trim()));
    // The figure the customer is asked for, found by its own label rather
    // than by position: a total identified by being "the last money on the
    // screen" is a total that moves when anything is added below it.
    const due = [...document.querySelectorAll(".pos-page *")]
      .filter((el) => el.children.length === 0)
      .map((el) => ({ own: grab(el.textContent),
                      label: (el.parentElement?.textContent || "") }))
      .find((x) => x.own !== null && /\bDue\b/.test(x.label));
    return {
      bag_rows: rows.length,
      numbers: rows.map((r) => (r.querySelector(".tone-script") || {}).textContent || ""),
      each: rows.map((r) => {
        const cells = r.querySelectorAll(".num");
        return grab(cells[cells.length - 1].textContent);
      }),
      // THE REMOVE, BY WHAT IT IS, not by being the only button in the cell.
      // It was `.right button`, which was true while remove was the only
      // control there - and then a Round button was added to the row AHEAD of
      // it, so the selector started finding Round, counted it as a remove,
      // and the click below opened the rounding dialog instead of taking a
      // bag off. Every check in this file would still have passed.
      removes: rows.filter(
        (r) => r.querySelector(".right .icon-btn.is-danger")).length,
      // And the row's own rounding, which is the real dialog rather than a
      // confirmation sheet: a bag moved to the counter could not be rounded
      // without being taken off it again.
      rounds: rows.filter((r) => [...r.querySelectorAll(".right button")]
        .some((b) => /^Round/.test(b.textContent.trim()))).length,
      green_bar: document.querySelectorAll(".adding-to").length,
      complete: btn ? btn.textContent.replace(/\s+/g, " ").trim() : null,
      due: due ? due.own : null,
    };
  });

  const three = await look();
  out.three = three;
  ok("three bags are three rows, none replacing another", three.bag_rows === 3,
     `${three.bag_rows}: ${three.numbers.join(", ")}`);
  ok("each row carries its own figure", !three.each.includes(null),
     three.each.join(" | "));
  const sum = Math.round(three.each.reduce((a, b) => a + (b || 0), 0) * 100) / 100;
  ok("and they add up to what the till asks for",
     three.due !== null && Math.abs(sum - three.due) < 0.005,
     `rows ${sum}, due ${three.due}`);
  ok("every bag row has a remove button", three.removes === 3,
     `${three.removes} of ${three.bag_rows}`);
  ok("and every bag row can be rounded where it stands", three.rounds === 3,
     `${three.rounds} of ${three.bag_rows}`);
  ok("the Adding-to bar is gone", three.green_bar === 0, `${three.green_bar} found`);
  ok("the Complete button counts the bags", /3 bags/.test(three.complete || ""),
     three.complete);

  // ---- and one comes off, leaving the rest --------------------------------
  await page.evaluate(() => {
    const row = document.querySelector(".till-row.is-rx");
    const b = row && row.querySelector(".right .icon-btn.is-danger");
    if (b) b.click();
  });
  await page.waitForTimeout(1500);
  const two = await look();
  out.afterRemove = two;
  ok("removing one leaves the other two", two.bag_rows === 2,
     `${two.bag_rows}: ${two.numbers.join(", ")}`);
  const left = new URL(page.url()).searchParams.get("add") || "";
  ok("and the address followed, so a reload puts the same bags back",
     !left.split(",").includes(String(ids[0])) && left.split(",").length === 2,
     left);
  const sum2 = Math.round(two.each.reduce((a, b) => a + (b || 0), 0) * 100) / 100;
  ok("the figure asked for came down with it",
     two.due !== null && Math.abs(sum2 - two.due) < 0.005,
     `rows ${sum2}, due ${two.due}`);

  return { ...out, passed: out.failed.length === 0 };
}
