/* The patient modal asks the medical aid and fills itself in.
 *
 *     "these fields should come just after [firstname and lastname] ...
 *      make sure the medical aid field does not flicker ... if the first
 *      name matches even a little we should match and correct the first
 *      name and last name automatically ... if there is no % of matching
 *      then you put the field below the first name and last name that says
 *      'belongs to {}' ... we still allow the patient to do their things
 *      manually if they want to"
 *
 * THE FUNDER IS INTERCEPTED, ON PURPOSE. What is under test is what the
 * SCREEN does with an answer, and routing a browser test through NH263
 * would make it fail for their reasons - an estate having a bad minute, a
 * membership that moved - and pass for the wrong ones. The two answers
 * below are copied from real replies this product has had.
 *
 *   node <skill>/browser.mjs http://localhost:5180 --script ./a-card-fills-the-patient-in.mjs
 *
 * Credentials come from RX_TEST_USER / RX_TEST_PASS; nothing is typed here.
 */

// AN INVENTED NUMBER. The funder is intercepted, so nothing here is
// ever sent - but a real membership number in a test file is a real
// person's identifier in the repository, and it does not need to be.
const CARD = "90000001";

/** Their answer when the name we hold matches one of the family. */
const MATCHED = {
  administrator: "FMH", administrator_name: "FIRST MUTUAL HEALTH",
  fund_code: "FMGUZW", blanks: [], policy: [], complete: true,
  matched: "01", approximate: true,
  said: "FIRST MUTUAL HEALTH have one person on this card whose name is "
      + "nearly the one typed - PRISCA MASANGO - under dependant code 01.",
  person: { first_name: "PRISCA", last_name: "MASANGO",
            date_of_birth: "1990-04-11", id_number: "00-000000-X-00",
            phone: "+263700000000" },
  found: [
    { code: "00", number: CARD, name: "TAKUDZWA MASANGO", standing: "ACTIVE",
      state: "", enrolment: "ENROLLED", is_this_person: false,
      they_know: { first_name: "TAKUDZWA", last_name: "MASANGO" } },
    { code: "01", number: CARD, name: "PRISCA MASANGO", standing: "ACTIVE",
      state: "", enrolment: "ENROLLED", is_this_person: false,
      nearly_this_person: true,
      they_know: { first_name: "PRISCA", last_name: "MASANGO",
                   date_of_birth: "1990-04-11",
                   id_number: "00-000000-X-00",
                   phone: "+263700000000" } },
  ],
};

/** Their answer when nobody on the card resembles the name we hold. */
const NO_MATCH = {
  ...MATCHED, matched: "", approximate: false, person: {},
  said: "FIRST MUTUAL HEALTH answered about 2 people on this membership. "
      + "None of them is the name typed above, so choose the one who is "
      + "collecting, or check the name.",
};

export default async function run(page, ui) {
  const out = { checks: [], failed: [] };
  const ok = (name, pass, detail) => {
    out.checks.push(`${pass ? "ok  " : "FAIL"} ${name}`);
    if (!pass) out.failed.push(`${name}${detail ? `: ${detail}` : ""}`);
  };

  // What the funder "says". Flipped between the two shapes per phase.
  let reply = MATCHED;
  let asks = 0;
  await page.route("**/api/claiming/which-dependant-code", async (route) => {
    asks += 1;
    await route.fulfill({ status: 200, contentType: "application/json",
                          body: JSON.stringify(reply) });
  });

  // ---- sign in -----------------------------------------------------------
  const user = process.env.RX_TEST_USER, pass = process.env.RX_TEST_PASS;
  if (!user || !pass) return { error: "set RX_TEST_USER and RX_TEST_PASS" };
  await page.waitForTimeout(1200);
  if (await page.locator('input[type="password"]').count()) {
    const boxes = page.locator("input:visible");
    await boxes.nth(0).fill(user);
    await page.locator('input[type="password"]').first().fill(pass);
    await page.keyboard.press("Enter");
    await page.waitForTimeout(2500);
  }

  // ---- open the patient modal -------------------------------------------
  await page.goto("http://localhost:5180/patients");
  await page.waitForTimeout(1500);

  // NO FLICKER. The hint must never appear, not merely be gone by the end -
  // so the DOM is sampled hard from the moment the modal opens.
  const add = page.getByRole("button", { name: /add patient|new patient/i });
  if (!(await add.count())) return { error: "no add-patient button", out };
  const flashes = [];
  const watching = (async () => {
    for (let i = 0; i < 40; i += 1) {
      const text = await page.locator("body").innerText().catch(() => "");
      if (/No schemes are on file yet/i.test(text)) flashes.push(i);
      await page.waitForTimeout(50);
    }
  })();
  await add.first().click();
  await watching;
  ok("the medical aid field does not flash 'no schemes'", flashes.length === 0,
     `seen on ${flashes.length} sample(s)`);

  await page.waitForTimeout(600);

  // ---- the card sits directly under the name -----------------------------
  const order = await page.evaluate(() => {
    const labels = [...document.querySelectorAll(".modal label, dialog label")]
      .map((l) => (l.textContent || "").trim().toLowerCase());
    return labels;
  });
  const at = (want) => order.findIndex((l) => l.startsWith(want));
  const last = at("last name"), aid = at("medical aid"),
        member = at("member number"), dep = at("dep"), id = at("id number");
  ok("medical aid comes straight after the last name",
     last >= 0 && aid === last + 1, `labels: ${order.slice(0, 8).join(" | ")}`);
  ok("member number and dep. follow it",
     member === aid + 1 && dep === member + 1, `aid ${aid} member ${member} dep ${dep}`);
  ok("and the card comes before the ID number", id > dep,
     `id at ${id}, dep at ${dep}`);

  // ---- a near-miss name is corrected, not refused ------------------------
  const fill = async (label, value) => {
    const box = page.getByLabel(new RegExp(`^${label}$`, "i"));
    if (await box.count()) { await box.first().fill(value); return true; }
    return false;
  };
  const names = page.locator(".modal input, dialog input");
  await names.nth(0).fill("MASANGO");        // boxes swapped, on purpose
  await names.nth(1).fill("PRISCCA");        // and misspelt
  await fill("member number", CARD);

  // The aid picker is a combobox, not a <select>.
  const picker = page.getByRole("combobox", { name: /medical aid/i });
  if (await picker.count()) {
    await picker.first().click();
    await page.waitForTimeout(400);
    const option = page.getByRole("option").nth(1);
    if (await option.count()) await option.click();
  }
  await page.waitForTimeout(2600);           // the 900ms debounce, then the ask

  ok("the medical aid is asked without anybody pressing anything", asks >= 1,
     `asked ${asks} time(s)`);

  // THE FIELD'S OWN LABEL, NOT THE ELEMENT BEFORE IT. The date of birth is
  // a DateField, so its input has no label as a previous sibling and the
  // first version of this read it as absent - which looked exactly like the
  // product failing to fill it.
  const values = async () => page.evaluate(() => {
    const got = {};
    for (const el of document.querySelectorAll(".modal input, dialog input")) {
      const field = el.closest(".field");
      const name = (field?.querySelector("label")?.textContent
                    || el.getAttribute("aria-label")
                    || el.getAttribute("placeholder") || "").trim().toLowerCase();
      if (name) got[name] = el.value;
    }
    return got;
  });
  const after = await values();
  const all = JSON.stringify(after);
  ok("the misspelt name is corrected to the funder's spelling",
     /PRISCA/i.test(all) && !/PRISCCA/i.test(all), all.slice(0, 220));
  ok("the dependant code is filled from their answer", /"01"/.test(all)
     || Object.values(after).includes("01"), all.slice(0, 220));
  ok("their ID number is filled in", /00-000000-X-00/.test(all),
     all.slice(0, 240));
  const dob = after["date of birth"] ?? "";
  ok("and their date of birth is too", dob.trim() !== "",
     `date of birth read as ${JSON.stringify(dob)}`);

  // ---- no match at all: the people are offered by name -------------------
  reply = NO_MATCH;
  await names.nth(0).fill("SOMEBODY");
  await names.nth(1).fill("ELSE");
  await fill("member number", CARD + "9");
  // THE CODE IS NOW 01, SO NOTHING WILL ASK BY ITSELF - and that is the
  // product being right, not wrong: a dependant code somebody has settled
  // is not re-asked behind their back. The button is how a counter asks
  // again, so the button is what this presses.
  await fill("dep.", "00");
  const again = page.getByRole("button", { name: /work out the code/i });
  if (await again.count()) await again.first().click();
  await page.waitForTimeout(2600);

  const body = await page.locator("body").innerText();
  ok("it says whose membership it is", /this membership belongs to/i.test(body),
     body.slice(0, 200));
  ok("and names them", /TAKUDZWA MASANGO/.test(body) && /PRISCA MASANGO/.test(body));

  const tap = page.getByRole("button", { name: /01 — PRISCA MASANGO/i });
  ok("each one is tappable", (await tap.count()) > 0);
  if (await tap.count()) {
    await tap.first().click();
    await page.waitForTimeout(700);
    const picked = JSON.stringify(await values());
    ok("tapping a name fills that person in",
       /PRISCA/i.test(picked) && /MASANGO/i.test(picked), picked.slice(0, 220));
  }

  // ---- nobody has to press anything --------------------------------------
  const button = page.getByRole("button", { name: /work out the code/i });
  ok("there is no 'Work out the code' button to find",
     (await button.count()) === 0,
     `found ${await button.count()}`);

  // ---- Enter walks the fields instead of saving --------------------------
  await names.nth(0).click();
  const startedAt = asks;
  await page.keyboard.press("Enter");
  await page.waitForTimeout(400);
  const moved = await page.evaluate(() => {
    // PLAIN JAVASCRIPT. This file is .mjs and node parses it directly, so
    // a TypeScript cast here is a SyntaxError at import and the whole run
    // reports nothing at all - which reads exactly like the page failing.
    const el = document.activeElement;
    const field = el?.closest(".field");
    return (field?.querySelector("label")?.textContent || "").trim();
  });
  ok("Enter moves to the next field rather than submitting",
     /last name/i.test(moved), `focus landed on ${JSON.stringify(moved)}`);
  ok("and nothing was sent by pressing it", asks === startedAt);

  // ---- leaving the membership number puts the question -------------------
  reply = MATCHED;
  const before = asks;
  const memberBox = page.getByLabel(/^member number$/i).first();
  await memberBox.click();
  await memberBox.fill(CARD + "7");
  // The ask must come from LEAVING the field, well inside the old debounce.
  await page.keyboard.press("Tab");
  await page.waitForTimeout(900);
  ok("leaving the membership number asks straight away", asks > before,
     `asks went ${before} -> ${asks}`);

  // ---- and a person may still type over all of it ------------------------
  await names.nth(0).fill("MANUAL");
  await page.waitForTimeout(300);
  const typed = await names.nth(0).inputValue();
  ok("a person can still type over what was filled in", typed === "MANUAL",
     typed);

  return { ...out, passed: out.failed.length === 0 };
}
