/** A screen that needs a code opens the dialog; it never prints the demand.
 *
 *  Reported from the counter: "This register could not be opened: 'Open the
 *  controlled-substances register' needs a password before it can be done.
 *  Re-enter your password to confirm." - with no dialog, and no way to
 *  answer it.
 *
 *  Two faults in that one line.
 *
 *  THE CALL WAS NOT GUARDED. `useStepUp().guarded` exists precisely for
 *  this: it catches the server's 428, raises the code dialog, and retries
 *  with the grant. The drug list called api.get directly, so the 428 came
 *  back as prose. The export on the SAME PAGE was already guarded, which
 *  is how one screen came to have both behaviours.
 *
 *  AND IT SAID PASSWORD. StepUp.tsx leads with a PIN and keeps the
 *  password as the way out for whoever has not set one, because "a
 *  password typed there is a password read over a shoulder". The message
 *  said password anyway, so the counter read it as a demand to retype a
 *  login in the middle of a dispensing.
 */
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const read = (p) => readFileSync(join(ROOT, p), "utf8");
let wrong = 0;
const ok = (s) => console.log(`  OK   ${s}`);
const no = (s) => { console.log(`   X   ${s}`); wrong++; };

// 1. Nothing tells a user to re-enter a password for a step-up.
for (const f of ["backend/app/routers/periods_router.py",
                 "backend/app/services/stepup.py"]) {
  const t = read(f);
  if (/needs a password before it can/.test(t) || /Re-enter your password/.test(t)) {
    no(`${f} still asks for a password where the dialog asks for a code`);
  } else if (/needs your code before it/.test(t)) {
    ok(`${f} asks for a code`);
  } else {
    no(`${f} no longer carries the step-up message at all`);
  }
}

// 2. The dialog still offers the password as the way out - this must not
//    have become "code only", which would lock out anybody without one.
const dialog = read("frontend/src/components/StepUp.tsx");
if (/const \[password, setPassword\]/.test(dialog) && /const \[pin, setPin\]/.test(dialog)) {
  ok("the dialog still takes either, with the code first");
} else {
  no("the dialog no longer offers both a code and a password");
}

// 3. Every step-up-protected call on the register page goes through guarded.
const page = read("frontend/src/pages/Register.tsx");
if (/guarded\("register\.view",/.test(page)) ok("the drug list asks through guarded");
else no("the drug list does not go through guarded, so no dialog can open");
if (/api\.get<\{ drugs: Drug\[\] \}>\(\s*`\/api\/register\/drugs/.test(page)
    && !/guarded\("register\.view",\s*\(token\)/.test(page)) {
  no("the drug list still calls api.get directly");
}
if (/r === CANCELLED/.test(page)) ok("and closing the dialog is not reported as a failure");
else no("cancelling the dialog would be shown as an error");

// 4. The server-side gate is still actually on the list endpoint.
const router = read("backend/app/routers/register_router.py");
if (/require_step_up\("register\.view"\)/.test(router)) ok("the server still demands it");
else no("the endpoint no longer requires step-up at all");

if (wrong) {
  console.log(`\nFAIL a counter is shown a demand it cannot answer (${wrong} wrong)`);
  process.exit(1);
}
console.log("\nok   the dialog opens itself, and it asks for a code");
