/* A membership number nobody here has finds its owner, and adds them once.
 *
 *     "why don't we make it possible for us to search the patient using
 *      their medical aid number ... if we don't have the patient with that
 *      medical aid number, then it's going to do a lookup of that patient
 *      directly from NH263 ... once we select the patient, we now have
 *      them in our database as well"
 *
 * THE FUNDER AND THE WRITE ARE BOTH INTERCEPTED. What is under test is the
 * screen: that it only offers to ask once the local passes have failed,
 * that it asks the medical aid the counter picked, that it posts only the
 * CARD and never the name it is displaying, and that nothing is written
 * before somebody taps Add.
 *
 * The last of those is the one worth a test. A search that quietly creates
 * patient records is the kind of fault nobody reports, because every
 * individual record looks deliberate.
 *
 *   node <skill>/browser.mjs http://localhost:5180 --script ./a-card-nobody-has-finds-its-owner.mjs
 */

const CARD = "90000002";

const HELD = {
  administrator: "FMH", administrator_name: "FIRST MUTUAL HEALTH",
  fund_code: "FMGUZW", blanks: [], policy: [], complete: true,
  matched: "", approximate: false, person: {},
  said: "FIRST MUTUAL HEALTH answered about 2 people on this membership.",
  found: [
    { code: "00", number: CARD, name: "TAKUDZWA MASANGO", standing: "ACTIVE",
      state: "", enrolment: "ENROLLED", is_this_person: false,
      they_know: { first_name: "TAKUDZWA", last_name: "MASANGO" } },
    { code: "01", number: CARD, name: "PRISCA MASANGO", standing: "ACTIVE",
      state: "", enrolment: "ENROLLED", is_this_person: false,
      they_know: { first_name: "PRISCA", last_name: "MASANGO",
                   date_of_birth: "1990-04-11" } },
  ],
};

export default async function run(page, ui) {
  const out = { checks: [], failed: [] };
  const ok = (name, pass, detail) => {
    out.checks.push(`${pass ? "ok  " : "FAIL"} ${name}`);
    if (!pass) out.failed.push(`${name}${detail ? `: ${detail}` : ""}`);
  };

  const user = process.env.RX_TEST_USER, pass = process.env.RX_TEST_PASS;
  if (!user || !pass) return { error: "set RX_TEST_USER and RX_TEST_PASS" };

  let asks = 0, writes = 0, lastAsk = null, lastWrite = null;
  await page.route("**/api/claiming/which-dependant-code", async (route) => {
    asks += 1;
    lastAsk = JSON.parse(route.request().postData() || "{}");
    await route.fulfill({ status: 200, contentType: "application/json",
                          body: JSON.stringify(HELD) });
  });
  await page.route("**/api/patients/from-a-card", async (route) => {
    writes += 1;
    lastWrite = JSON.parse(route.request().postData() || "{}");
    // HELD OPEN, because the point of this is what the screen does WHILE
    // the server is still thinking. The server re-asks the medical aid
    // before it writes anything, so this is seconds, not milliseconds.
    await new Promise((r) => setTimeout(r, 2500));
    await route.fulfill({ status: 200, contentType: "application/json",
      body: JSON.stringify({ id: 999001, first_name: "PRISCA",
        last_name: "MASANGO", dependent_code: "01",
        medical_aid_number: CARD, id_number: "", phone: "" }) });
  });

  await page.waitForSelector('input[type="password"]', { timeout: 20000 });
  await page.locator("input:visible").nth(0).fill(user);
  await page.locator('input[type="password"]').first().fill(pass);
  await page.getByRole("button", { name: /sign in/i }).first().click();
  await page.waitForFunction(() => !location.pathname.startsWith("/login"),
                             null, { timeout: 30000 });

  await page.goto("http://localhost:5180/dispense");
  await page.waitForSelector(".lane-field", { timeout: 25000 });
  await page.waitForTimeout(800);

  const box = page.locator(".disp-patient-field input").first();

  // ---- a NAME must never offer to telephone a medical aid --------------
  await box.fill("Zzzqqxx");
  await page.waitForTimeout(2200);
  let body = await page.locator("body").innerText();
  ok("a name that matches nobody does not offer to ask a funder",
     !/looks like a membership number/i.test(body));
  ok("and nothing was asked for it", asks === 0, `asked ${asks}`);

  // ---- a card nobody has does ------------------------------------------
  await box.fill(CARD);
  await page.waitForTimeout(2600);
  body = await page.locator("body").innerText();
  ok("a membership number nobody has offers the medical aids",
     /looks like a membership number/i.test(body), body.slice(0, 200));
  ok("still nothing asked until one is picked", asks === 0, `asked ${asks}`);
  ok("and nothing written", writes === 0, `wrote ${writes}`);

  const aid = page.getByRole("button", { name: /^First Mutual Health$/i });
  ok("the sixteen are offered by their medical aid name",
     (await aid.count()) > 0);
  if (!(await aid.count())) return { ...out, passed: false };

  // ---- one tap, one call ------------------------------------------------
  await aid.first().click();
  await page.waitForTimeout(1600);
  ok("picking one asks exactly once", asks === 1, `asked ${asks}`);
  ok("and asks about the card that was typed",
     lastAsk?.member_number === CARD, JSON.stringify(lastAsk));

  body = await page.locator("body").innerText();
  ok("their answer names everybody on the membership",
     /TAKUDZWA MASANGO/.test(body) && /PRISCA MASANGO/.test(body),
     body.slice(0, 240));
  ok("and warns that allergies are not in it",
     /allergies|chronic/i.test(body));
  ok("asking wrote nothing", writes === 0, `wrote ${writes}`);

  // ---- adding is the only thing that writes -----------------------------
  const rows = page.locator(".card-ask .pick-person");
  const addBtn = rows.nth(1).getByRole("button", { name: /^Add$/i });
  ok("each person has their own Add", (await addBtn.count()) > 0);
  if (await addBtn.count()) {
    await addBtn.first().click();
    // Well inside the 2.5s the server is being held for.
    await page.waitForTimeout(600);
    const mid = await page.locator("body").innerText();
    ok("the list closes at once, without waiting for the server",
       !/This membership belongs to/i.test(mid), mid.slice(0, 160));
    ok("and their name is already in the search box",
       (await page.locator(".disp-patient-field input").first()
          .inputValue()).toUpperCase().includes("PRISCA"),
       await page.locator(".disp-patient-field input").first().inputValue());
    ok("while the write is still in flight", writes === 1, `wrote ${writes}`);

    await page.waitForTimeout(2600);
    ok("tapping Add writes exactly once", writes === 1, `wrote ${writes}`);
    // THE POINT OF THE WHOLE DESIGN: the browser has the name on screen
    // and must not be the thing that files it.
    ok("and posts only the card and the code, never the name",
       Boolean(lastWrite) && lastWrite.member_number === CARD
         && lastWrite.dependent_code === "01"
         && !("first_name" in (lastWrite || {}))
         && !("last_name" in (lastWrite || {}))
         && !("id_number" in (lastWrite || {})),
       JSON.stringify(lastWrite));
  }

  return { ...out, passed: out.failed.length === 0 };
}
