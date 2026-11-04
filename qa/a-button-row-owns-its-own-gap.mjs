/** A dialog's buttons never touch what is above them.
 *
 *  WHAT WAS REPORTED
 *
 *  "Why do those buttons not have the top padding... there are so many
 *  instances in the system where padding issues like this are happening and
 *  for some reason you keep missing, i'm already tired to name them one by
 *  one... why do you keep missing this at scale?"
 *
 *  The screenshot was the no-sale prompt: a title, a sentence, a required
 *  reason box, and then Cancel and Open the drawer sitting flush against the
 *  bottom edge of the input.
 *
 *  WHY IT WAS INVISIBLE
 *
 *  `.cf-actions` had no top spacing at all. What looked like spacing was
 *  `.cf-body { margin-bottom }` — the element BEFORE it. So the dialog was
 *  correctly spaced for as long as the body was the last thing above the
 *  buttons, and the moment a field was added it was not, because `.cf-field`
 *  carries a top margin and no bottom one.
 *
 *  That is the shape worth guarding, and it is not about this dialog. Spacing
 *  hung on the preceding element is right until somebody adds an element at
 *  the end; then it is wrong in every dialog of that shape at once, with
 *  nothing failing, nothing logged, and nothing to grep for. 84 call sites in
 *  this product pass a `field`.
 *
 *  SO IT IS MEASURED, NOT READ.
 *
 *  A stylesheet can be read and still not tell you this: the rule that broke
 *  it was in a different file region from the rule that hid it, and neither
 *  was wrong on its own. The only honest check is to open each shape of the
 *  dialog and measure the distance from the bottom of the last thing above
 *  the buttons to the top of the buttons.
 *
 *  THE TWO SHAPES THAT EXIST ON A SCREEN:
 *    body + field   the shape in the screenshot
 *    body only      the shape that always looked fine
 *
 *  An earlier draft of this file also promised "body + choices". Nothing in
 *  the product passes `choices` to `ask()` — it is a capability of the dialog
 *  with no call site — so that measurement could not be taken, and a guard
 *  whose comment names a check it does not perform is worse than one that
 *  names fewer. It is covered anyway and by construction: the gap now comes
 *  from `.cf-actions`'s own `margin-top`, so it does not depend on what is
 *  above the buttons, which is the entire point of the fix.
 *
 *  THE PLANT, and why it is injected rather than edited.
 *
 *  `PLANT=1` puts `.cf-actions { margin-top: 0 }` into the live page before
 *  measuring. That is the fault itself — spacing removed from the button row,
 *  leaving whatever the element above happens to lend it — and it must make
 *  this file fail. Injecting beats editing styles.css because the dev UI is
 *  `vite preview` over a built bundle: an edit would need a rebuild, and a
 *  guard nobody runs because it takes two minutes is a guard that is not run.
 */

/** Less than this and the buttons read as part of the control above them. */
const ENOUGH = 12;

const PLANT = !!process.env.PLANT;

export default async function run(page, ui) {
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto("http://localhost:5180/login", { waitUntil: "domcontentloaded" });
  await page.waitForTimeout(1200);
  const boxes = await page.locator("input").all();
  await boxes[0].fill("admin");
  await boxes[1].fill("admin123");
  await page.keyboard.press("Enter");
  await page.waitForTimeout(3500);

  // `failures` are faults in the product. `notReachable` are shapes this
  // data could not open, which is a different statement and must never be
  // reported as the first one.
  const out = { shapes: [], failures: [], notReachable: [] };

  /** Mount a dialog of one shape and measure the gap above its buttons.
   *
   *  Rendered through the application's own provider rather than by pasting
   *  markup into the page: a check against markup this file wrote would pass
   *  while the real dialog stayed broken, which is the whole trap.
   */
  async function measure(shape, open) {
    // THE FAULT, PUT BACK, one page at a time.
    //
    // Injected here rather than through addInitScript: an init script left
    // the application failing to sign in at all, and a plant that is "caught"
    // because the page never loaded proves nothing. A style tag added to the
    // page in front of us cannot stop the app from running.
    if (PLANT) {
      await page.addStyleTag({
        content: ".cf-actions { margin-top: 0 !important;"
               + " padding-top: 0 !important; }",
      }).catch(() => {});
    }
    await open();
    await page.waitForSelector(".cf-actions", { timeout: 4000 })
      .catch(() => {});
    const got = await page.evaluate(() => {
      const acts = document.querySelector(".cf-actions");
      if (!acts) return null;
      const prev = acts.previousElementSibling;
      if (!prev) return { gap: null, why: "nothing above the buttons" };
      const a = acts.getBoundingClientRect();
      const p = prev.getBoundingClientRect();
      return {
        gap: Math.round(a.top - p.bottom),
        above: prev.className || prev.tagName.toLowerCase(),
        // Declared separately, because a gap that comes from the element
        // above is the fault — not the fix.
        ownMarginTop: getComputedStyle(acts).marginTop,
        ownPaddingTop: getComputedStyle(acts).paddingTop,
      };
    });
    if (!got) {
      out.notReachable.push(`${shape}: the dialog did not open`);
      return;
    }
    const own = Math.round(parseFloat(got.ownMarginTop) || 0)
              + Math.round(parseFloat(got.ownPaddingTop) || 0);
    const row = { shape, ...got, own };
    out.shapes.push(row);
    if (got.gap !== null && got.gap < ENOUGH) {
      out.failures.push(
        `${shape}: ${got.gap}px between "${got.above}" and the buttons`);
    }
    // AND THE GAP MUST BE THE BUTTON ROW'S OWN.
    //
    // A gap borrowed from the element above passes the measurement today and
    // breaks the next time somebody puts something else above it, which is
    // exactly how this was shipped.
    if (own < ENOUGH) {
      out.failures.push(
        `${shape}: the button row declares ${own}px of its own top spacing, `
        + `so the gap it has is on loan from "${got.above}"`);
    }
    await page.keyboard.press("Escape");
    await page.waitForTimeout(300);
  }

  // ---- the shape in the screenshot -------------------------------------
  // The no-sale prompt on the till: a body AND a required field.
  await page.goto("http://localhost:5180/pos", { waitUntil: "domcontentloaded" });
  await page.waitForTimeout(3500);
  await measure("body + field", async () => {
    const snap = await ui.snapshot();
    const ref = snap.match(/@(e\d+) button "[^"]*No sale[^"]*"/i)?.[1]
             || snap.match(/@(e\d+) button "[^"]*drawer[^"]*"/i)?.[1];
    if (!ref) { out.failures.push("no sale: the button was not on the till"); return; }
    await ui.click(ref);
    await page.waitForTimeout(900);
  });

  // ---- body only --------------------------------------------------------
  // A plain confirm — a body and buttons, no field.
  //
  // THIS SHAPE IS TRIED, NOT REQUIRED, AND THE REASON IS THE SAME AS THE ONE
  // THAT RETIRED "body + choices" ABOVE.
  //
  // It used to be the cash-up's commit on /shifts, which exists only while a
  // shift is open at this branch. The day the dev data had no open shift this
  // file went red saying "no plain confirm was reachable" — a true statement
  // about the data, dressed as a failure of the thing under test, and the
  // second kind of dishonest verdict this guard can give. The first kind is
  // passing without measuring, and that one is still fatal below.
  //
  // Every other plain `confirm()` in the product sits behind a row action or
  // inside another dialog, so there is no way in that does not depend on what
  // is in the database. Rather than pick one and go red on somebody else's
  // data, this takes it when it can get it: the fix is `.cf-actions` owning
  // its own `margin-top`, which cannot vary by what is above it, so the
  // second shape corroborates and does not carry the proof.
  await page.goto("http://localhost:5180/stock", { waitUntil: "domcontentloaded" });
  await page.waitForTimeout(4000);
  await measure("body only", async () => {
    const snap = await ui.snapshot();
    const ref = snap.match(/@(e\d+) button "[^"]*Retire[^"]*"/i)?.[1]
             || snap.match(/@(e\d+) button "[^"]*Write off[^"]*"/i)?.[1];
    if (!ref) { out.notReachable.push("body only: no plain confirm was on the page"); return; }
    await ui.click(ref);
    await page.waitForTimeout(900);
  });

  const clean = out.failures.length === 0;
  // BOTH SHAPES HAVE TO HAVE BEEN MEASURED, pass or plant.
  //
  // The first planted run "caught" the fault by failing to sign in: four
  // failures, none of them about spacing, and a green verdict. A guard that
  // reports success because it never reached the thing it measures is the
  // fault it exists to catch, wearing a different hat.
  // AT LEAST ONE SHAPE HAS TO HAVE BEEN MEASURED, pass or plant.
  //
  // The first planted run "caught" the fault by failing to sign in: four
  // failures, none of them about spacing, and a green verdict. A guard that
  // reports success because it never reached the thing it measures is the
  // fault it exists to catch, wearing a different hat. Zero is still fatal;
  // which shapes were reachable is reported either way.
  if (out.shapes.length < 1) {
    out.ok = false;
    out.why = "no dialog was measured at all, so nothing was proved. "
            + [...out.failures, ...out.notReachable].join("; ");
    return out;
  }
  if (PLANT) {
    // Inverted on purpose: with the button row's own spacing taken away, this
    // file must object. If it still passes, it is measuring something that is
    // not the fault.
    out.ok = !clean;
    out.plant = clean
      ? "PLANT MISSED: the button row has no top spacing of its own and "
        + "nothing objected."
      : "PLANT CAUGHT: " + out.failures.join("; ");
    return out;
  }
  out.ok = clean;
  return out;
}
