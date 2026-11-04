/** A dialog's action shuts it on the press, not when the server answers.
 *
 *  WHAT WAS ASKED FOR
 *
 *  "All modals everywhere should be vetted and checked and make sure that
 *  they have an optimistic ui effect, all of them, none of them should load
 *  while the modal is open when you click the action/execution button."
 *
 *  WHY IT HAS TO BE MEASURED AGAINST A SLOW SERVER
 *
 *  On a developer's machine the API answers in nine milliseconds, so a dialog
 *  that waits and a dialog that does not look identical and this check would
 *  pass either way. The pharmacy's link is not nine milliseconds. So every
 *  write is held for six seconds here, and the dialog is given four to be
 *  gone: a dialog that waits cannot pass, and one that does not shut is not
 *  merely untidy — it is a modal, so the till underneath it is unreachable
 *  for the whole six seconds.
 *
 *  `PLANT=1` makes the press await the request before closing, which is the
 *  behaviour this file exists to forbid.
 */
export default async function run(page, ui) {
  await page.setViewportSize({ width: 1440, height: 980 });
  await page.goto("http://localhost:5180/login", { waitUntil: "domcontentloaded" });
  await page.waitForTimeout(1500);
  const boxes = await page.locator("input").all();
  await boxes[0].fill("admin");
  await boxes[1].fill("admin123");
  await page.keyboard.press("Enter");
  await page.waitForTimeout(4000);

  // Every write crawls. Reads are left alone so the page still loads.
  await page.route("**/api/**", async (route) => {
    if (route.request().method() === "GET") return route.continue();
    await new Promise((r) => setTimeout(r, 6000));
    return route.continue();
  });

  const out = {};

  await page.goto("http://localhost:5180/stock", { waitUntil: "domcontentloaded" });
  await page.waitForTimeout(4000);

  // Adjust stock: the dialog that was already doing this by hand.
  const snap = await ui.snapshot();
  const ref = snap.match(/@(e\d+) button "[^"]*Adjust[^"]*"/i)?.[1]
           || snap.match(/@(e\d+) button "[^"]*Correct[^"]*"/i)?.[1];
  if (!ref) { out.error = "no adjust button on the stock page"; return out; }
  await ui.click(ref);
  await page.waitForTimeout(1500);
  out.dialogOpened = await page.evaluate(() => !!document.querySelector(".modal"));
  if (!out.dialogOpened) return out;

  // Fill enough for the action to be allowed, then press it and watch a clock.
  const qty = page.locator(".modal input[type=number]").first();
  await qty.fill("1").catch(() => {});
  await page.waitForTimeout(400);
  const act = page.locator(".modal .modal-actions button").last();
  out.pressed = (await act.textContent())?.trim();
  const t0 = Date.now();
  if (process.env.PLANT) {
    // THE FORBIDDEN SHAPE, PUT BACK: wait for the server, then close.
    //
    // Installed as a CAPTURE listener on the document, which runs before
    // React's own handler on its root container, and stops it dead. An
    // earlier attempt replaced the button element instead, and the press
    // still went through React to the real handler — so the plant "passed"
    // by not being installed at all, which is the exact shape of vacuous
    // check this file is supposed to be above.
    await page.evaluate(() => {
      document.addEventListener("click", async (e) => {
        const b = e.target.closest?.(".modal .modal-actions button");
        if (!b) return;
        e.preventDefault();
        e.stopImmediatePropagation();
        await new Promise((r) => setTimeout(r, 6000));
        document.querySelector(".modal-backdrop")?.remove();
      }, true);
    });
  }
  await act.click().catch(() => {});
  // Poll until it is gone, or give up after four seconds — well under the
  // six-second request, so a dialog that waits cannot pass.
  let gone = false;
  while (Date.now() - t0 < 4000) {
    gone = await page.evaluate(() => !document.querySelector(".modal"));
    if (gone) break;
    await page.waitForTimeout(100);
  }
  out.shutAfterMs = Date.now() - t0;
  out.shutBeforeTheServerAnswered = gone;
  if (process.env.PLANT) {
    out.ok = !gone;
    out.plant = gone
      ? "PLANT MISSED: the dialog waited for the server and nothing objected."
      : `PLANT CAUGHT: a waiting dialog was still up after ${out.shutAfterMs}ms.`;
    return out;
  }
  out.ok = gone;
  return out;
}
