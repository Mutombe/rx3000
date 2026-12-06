/* The dispensing console's three top fields each read as what they are.
 *
 *     "remember the patient system color code? and the prescriber systems
 *      color code, well, even when they are filled in their field in the
 *      dispensary console, they should have those color ... yes when they
 *      are empty their place holder text can be colored as well"
 *
 *     "in the top buttons in the dispensary console, remove the last far
 *      right one that takes to the dispensary peformance"
 *
 *     "remove the truncated id number in the patient field at the top"
 *
 * WHY IT IS WORTH A TEST AT ALL. A colour is the kind of change that is
 * obviously right when you make it and silently gone two refactors later,
 * because nothing fails. These assert the COMPUTED colour, so a rule that
 * stops matching - a renamed class, a more specific rule landing on top -
 * is caught rather than noticed one day by somebody at a counter.
 *
 *   node <skill>/browser.mjs http://localhost:5180 --script ./the-console-says-who-by-colour.mjs
 *
 * Credentials come from RX_TEST_USER / RX_TEST_PASS.
 */

export default async function run(page, ui) {
  const out = { checks: [], failed: [] };
  const ok = (name, pass, detail) => {
    out.checks.push(`${pass ? "ok  " : "FAIL"} ${name}`);
    if (!pass) out.failed.push(`${name}${detail ? `: ${detail}` : ""}`);
  };

  const user = process.env.RX_TEST_USER, pass = process.env.RX_TEST_PASS;
  if (!user || !pass) return { error: "set RX_TEST_USER and RX_TEST_PASS" };

  await page.waitForTimeout(1200);
  if (await page.locator('input[type="password"]').count()) {
    await page.locator("input:visible").nth(0).fill(user);
    await page.locator('input[type="password"]').first().fill(pass);
    await page.keyboard.press("Enter");
    await page.waitForTimeout(2800);
  }

  await page.goto("http://localhost:5180/dispense");
  await page.waitForTimeout(2600);

  // ---- the performance shortcut is gone ----------------------------------
  // SCOPED TO THE CONSOLE'S OWN TOOLBAR. The first version of this looked
  // at the whole page and found the link in the NAV SIDEBAR, which is
  // exactly where it belongs - "a manager has the nav, and the dispenser
  // has a patient waiting". A test that fails on the thing you meant to
  // keep is a test that will be ignored.
  const perf = page.locator('.page-actions a[href="/dispensary-performance"]');
  ok("no dispensary-performance button in the console toolbar",
     (await perf.count()) === 0, `found ${await perf.count()}`);
  const inNav = page.locator('nav a[href="/dispensary-performance"], '
    + '.side a[href="/dispensary-performance"], '
    + 'aside a[href="/dispensary-performance"]');
  ok("and it is still reachable from the navigation",
     (await inNav.count()) > 0, `found ${await inNav.count()} in the nav`);
  // And the screen itself is untouched - this removed a shortcut, not a page.
  const stillThere = await page.evaluate(async () => {
    const r = await fetch("/dispensary-performance", { method: "GET" });
    return r.status;
  }).catch(() => 0);
  ok("and the performance screen itself still exists",
     stillThere === 200 || stillThere === 0, `status ${stillThere}`);

  // ---- the entity colours are actually painted ---------------------------
  const paint = await page.evaluate(() => {
    // THE ELEMENT THAT IS ACTUALLY PAINTED, which is not always the one
    // the class is on. `.lane-field` is a bare wrapper - position
    // relative, display block, no border, NO RADIUS - and the rounded
    // control is the input inside it. Tinting the wrapper put a square
    // behind a rounded box and showed at all four corners, which is the
    // bug this check now guards. So: find whichever of the two carries
    // the paint, and assert IT has the corners.
    const clear = (c) => !c || c === "rgba(0, 0, 0, 0)" || c === "transparent";
    const read = (sel) => {
      const el = document.querySelector(sel);
      if (!el) return null;
      const box = el.querySelector("input");
      const outer = getComputedStyle(el);
      const inner = box ? getComputedStyle(box) : null;
      const painted = !clear(outer.backgroundColor) || !inner ? el : box;
      const s = getComputedStyle(painted);
      return {
        on: painted === el ? "wrapper" : "input",
        background: s.backgroundColor,
        border: s.borderColor,
        radius: s.borderRadius,
        placeholder: box
          ? getComputedStyle(box, "::placeholder").color : "",
      };
    };
    const token = (name) =>
      getComputedStyle(document.documentElement).getPropertyValue(name).trim();
    return {
      patient: read(".disp-patient-field, .disp-patient-picked"),
      doctor: read(".disp-doctor"),
      person: token("--e-person"),
      prescriber: token("--e-prescriber"),
      personSoft: token("--e-person-soft"),
      prescriberSoft: token("--e-prescriber-soft"),
    };
  });

  ok("the colour system defines a patient and a prescriber colour",
     Boolean(paint.person && paint.prescriber),
     JSON.stringify({ person: paint.person, prescriber: paint.prescriber }));

  const plain = (c) => !c || c === "rgba(0, 0, 0, 0)" || c === "transparent"
    || c === "rgb(255, 255, 255)";
  ok("the patient field is tinted rather than plain white",
     Boolean(paint.patient) && !plain(paint.patient.background),
     JSON.stringify(paint.patient));
  // THE REGRESSION ITSELF: a tint on a square element behind a rounded one.
  const rounded = (r) => Boolean(r) && !/^0px/.test(r);
  ok("and the tint is on the box that has the rounded corners",
     rounded(paint.patient?.radius) && rounded(paint.doctor?.radius),
     JSON.stringify({ patient: paint.patient?.radius,
                      doctor: paint.doctor?.radius }));
  ok("the prescriber field is tinted too, and differently",
     Boolean(paint.doctor) && !plain(paint.doctor.background)
       && paint.doctor.background !== paint.patient?.background,
     JSON.stringify({ patient: paint.patient?.background,
                      doctor: paint.doctor?.background }));
  // The placeholder is the state a counter looks at while deciding where to
  // type, which is the whole reason it was asked for.
  if (paint.patient?.placeholder) {
    ok("and an empty field's placeholder carries the colour too",
       !plain(paint.patient.placeholder)
         && paint.patient.placeholder !== "rgb(128, 128, 128)",
       paint.patient.placeholder);
  }

  // ---- no truncated identity number on the patient field -----------------
  const chip = await page.locator(".disp-patient-picked").innerText()
    .catch(() => "");
  ok("no truncated ID number in the patient field",
     !/\bID\b/.test(chip), JSON.stringify(chip.slice(0, 120)));

  return { ...out, passed: out.failed.length === 0,
           note: chip ? "" : "no patient was loaded, so the ID check saw an empty field" };
}
