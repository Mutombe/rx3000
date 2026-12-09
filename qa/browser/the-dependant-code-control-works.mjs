/** Drive the add-patient modal and prove the dependant-code control works.
 *
 *    RX_TEST_USER=... RX_TEST_PASS=...  *      node ~/.claude/skills/browser-automation/browser.mjs  *      http://localhost:5180  *      --script qa/browser/the-dependant-code-control-works.mjs
 *
 *  THE DEV UI SERVES frontend/dist, so run `npm run build` FIRST or this
 *  tests the previous bundle. That cost two runs: `#pt-aid-member` came back
 *  "not found" while sitting in the source, because the browser was reading
 *  a build made before it existed.
 *
 *  WHAT IT CANNOT CHECK HERE. The local database has no AHFoZ number and no
 *  NH263 credentials, so the funder is never reached - the route answers 400
 *  with "This pharmacy has no AHFoZ number on file". That is a real pass for
 *  the FAILURE path (the sentence is readable, the control recovers, nothing
 *  leaks) and no evidence at all about a successful lookup.
 *
 *  AND ONE TRAP PAID FOR ONCE: the placeholder check was /NaN/i, which
 *  matches "pre-teNANcy" in this product's own branch name and reported a
 *  leak that was not there. Word-bounded now, and NaN case-sensitive.
 */
export default async function run(page, ui) {
  const steps = [];
  const say = (k, v) => steps.push(`${k} :: ${v}`);

  await page.waitForTimeout(1500);
  let snap = await ui.snapshot();
  if (/textbox/.test(snap)) {
    const boxes = [...snap.matchAll(/@(e\d+) textbox "([^"]*)"/g)];
    // FROM THE ENVIRONMENT, NEVER FROM THIS FILE. A seeded dev password
    // committed to a repo is that password on every laptop that clones it,
    // and it reads to whoever finds it as a real one. Run it as:
    //   RX_TEST_USER=... RX_TEST_PASS=... node .../browser.mjs ...
    const who = process.env.RX_TEST_USER;
    const pw = process.env.RX_TEST_PASS;
    if (!who || !pw) {
      return { error: "Set RX_TEST_USER and RX_TEST_PASS to sign in; "
                    + "they are deliberately not kept in this file." };
    }
    if (boxes[0]) await ui.fill(`@${boxes[0][1]}`, who);
    if (boxes[1]) await ui.fill(`@${boxes[1][1]}`, pw);
    const go = snap.match(/@(e\d+) button "Sign in"/i);
    if (go) await ui.click(`@${go[1]}`);
    await page.waitForTimeout(5000);
  }

  await page.goto("http://localhost:5180/patients", { waitUntil: "load" });
  await page.waitForTimeout(4000);

  const neu = page.getByRole("button", { name: "New patient", exact: true });
  if (!(await neu.count())) return { error: "no New patient button", steps };
  await neu.first().click();
  await page.waitForTimeout(1500);

  // ---- 1. absent until there is a card to ask about ----------------------
  const work = page.getByRole("button", { name: /Work out the code/i });
  say("1 hidden before a card is typed",
      (await work.count()) === 0 ? "PASS" : "FAIL - already on screen");

  // ---- 2. labels are now real labels ------------------------------------
  const member = page.locator("#pt-aid-member");
  const dep = page.locator("#pt-aid-dep");
  say("2 member/dep fields found by id",
      (await member.count()) && (await dep.count()) ? "PASS" : "FAIL");
  say("2b member number has an accessible name",
      (await page.getByLabel("Member number").count()) ? "PASS" : "FAIL");

  // ---- 3. type a card ---------------------------------------------------
  const names = page.locator(".modal input, dialog input");
  await names.nth(0).fill("Vanessa");
  await names.nth(1).fill("Tokonyai");

  const aid = page.getByRole("combobox", { name: "Medical aid" });
  if (await aid.count()) {
    await aid.first().click();
    await page.waitForTimeout(800);
    const opts = page.getByRole("option");
    const n = await opts.count();
    let chosen = "";
    for (let i = 0; i < n; i += 1) {
      const t = (await opts.nth(i).innerText()).trim();
      if (t && !/private/i.test(t)) { await opts.nth(i).click(); chosen = t; break; }
    }
    say("3 medical aid chosen", chosen || `FAIL - ${n} options, none usable`);
  } else {
    say("3 medical aid chosen", "FAIL - no combobox named 'Medical aid'");
  }

  await page.waitForTimeout(600);
  await member.fill("2015582351");
  say("3b membership number typed", "2015582351");

  // ---- 4. the control appears -------------------------------------------
  await page.waitForTimeout(900);
  const appeared = await work.count();
  say("4 appears once the card is complete", appeared > 0 ? "PASS" : "FAIL");

  // ---- 5. the auto-ask fires with nobody pressing -----------------------
  await page.waitForTimeout(6000);
  const body = await page.locator("body").innerText();
  const LEAK = /\bundefined\b|\[object Object\]|Traceback|\bNaN\b/;
  const leaked = LEAK.test(body);
  say("5 no placeholder leaked to screen", leaked ? "FAIL" : "PASS");

  const said = [...new Set(body.split("\n").map((l) => l.trim())
    .filter((l) => l.length > 28
      && /medical aid|administrator|funder|credential|NH263|membership|dependant|AHFoZ/i.test(l)))];

  // ---- 6. and pressing it says the same kind of thing -------------------
  if (appeared > 0) {
    await work.first().click();
    await page.waitForTimeout(6000);
    const after = await page.locator("body").innerText();
    say("6 pressed without throwing",
        LEAK.test(after) ? "FAIL" : "PASS");
    said.push(...new Set(after.split("\n").map((l) => l.trim())
      .filter((l) => l.length > 28
        && /medical aid|administrator|funder|credential|NH263|AHFoZ/i.test(l))));
  }

  return {
    steps,
    depFieldNow: await dep.inputValue().catch(() => "(unreadable)"),
    sentencesOnScreen: [...new Set(said)].slice(0, 8),
  };
}
