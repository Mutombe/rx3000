"""The dependant code is asked of the funder, from the form, before saving.

WHAT THIS IS ABOUT, in the user's own words:

  "sometimes it fails to do the lookup because the funder selected is
   incorrect or the suffix is 01 instead of 02 ... we want is for the user to
   just select the correct medical aid and the system will figure out the
   correct funder beneath it ... BECAUSE I HAVE ASKED YOU THIS IN SO MANY
   SESSIONS FOR THE PAST MONTHS BUT MY USERS ARE STILL STRUGGLING WITH
   SWAPPING FUNDERS TO SEE WHICH ONE SCORES"

WHY THAT HUNT COULD NEVER HAVE WORKED. Every fund a society runs shares one
`switch_funder_code`, and the ADMINISTRATOR is who answers a lookup. In the
loaded register, 9 of the 11 routed schemes share their administrator with a
sibling scheme row - so for those, swapping rows cannot change who answers.
Users were being made to agonise over a field that does not matter. The fund,
which does decide the verdict and the currency, is the one thing only NH263
can say, and `fund_discovery.the_fund_they_answer_on` has been able to ask it
without a patient for some time.

WHY NONE OF IT REACHED A COUNTER. The only member lookup wired to a screen
was `GET /api/gateway/member-standing/{patient_id}`, which needs a saved
patient. So every improvement landed AFTER the form was submitted: save, read
a red mark, go back, edit, save again. `POST /api/claiming/who-is-on-this-card`
could already drive the whole machinery with no patient row and had NO CALLER
anywhere in the repo - and read `firstName`/`surname` off a dict that
`nexus_member._person` had already normalised to `first_name`/`last_name`, so
the one route built to answer "who is this" returned a blank name on every
call. Built, broken, and never once invoked.

WHAT IS GUARDED.

 1. A service that identifies a beneficiary with NO patient row, and writes
    nothing.
 2. It reuses `member_standing.look_up` rather than rebuilding the walk - a
    second implementation of the thing this product has got wrong most often
    would drift from the first.
 3. The administrator is resolved from the scheme's own fund, THEN a sibling
    scheme's, THEN the register by name. The middle step is the one that
    matters: 27 of 38 schemes carry no fund row at all.
 4. A one-digit code typed off a card is swept in its two-digit form too.
 5. The code that is recorded is the one that ANSWERED, not the one asked.
 6. The sweep is bounded by the funder budget and says when it stopped early.
 7. A name match ends the sweep, so relatives are not asked after.
 8. `/api/claiming/which-dependant-code` exists and the frontend calls it.
 9. The control is on BOTH surfaces the user named - the patient modal and
    the dispensary console - and taking its answer in the console ends the
    claim event.
10. The blank-name bug in the older route is fixed.

    python -E qa/a-dependant-code-is-worked-out-not-guessed.py [--plant N]
"""
from __future__ import annotations

import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SERVICE = ROOT / "backend" / "app" / "services" / "member_identify.py"
ROUTER = ROOT / "backend" / "app" / "routers" / "claiming_router.py"
CONTROL = ROOT / "frontend" / "src" / "components" / "WhichDependant.tsx"
FORM = ROOT / "frontend" / "src" / "components" / "PatientForm.tsx"
CONSOLE = ROOT / "frontend" / "src" / "pages" / "Dispense.tsx"
CSS = ROOT / "frontend" / "src" / "styles.css"

PLANTS = {
    "1": (SERVICE,
          "        at = str(answer.get(\"asked_under\") or code).strip()",
          "        at = code",
          "the code asked is recorded instead of the code that answered"),
    "2": (SERVICE,
          "        if time.monotonic() - started >= gateway.LOOKUP_BUDGET_SECONDS:",
          "        if False:",
          "the sweep loses its ceiling and can hold a counter indefinitely"),
    "3": (SERVICE,
          "    name = str(getattr(scheme, \"name\", \"\") or \"\").strip()",
          "    name = \"\"",
          "the sibling-scheme step dies, stranding the 27 unrouted schemes"),
    "4": (CONTROL,
          "        onPick(got.matched);",
          "        /* dropped */",
          "the funder's answer is never put into the field"),
    "5": (SERVICE,
          "                medical_aid_id=asking_through.id,",
          "                medical_aid_id=scheme.id,",
          "the enquiry is raised on the row somebody picked, which may have "
          "no route, so nothing is sent and the silence is blamed on the card"),
    "6": (SERVICE,
          "    if _can_reach_the_switch(db, scheme):\n        return scheme",
          "    if True:\n        return scheme",
          "the sibling fallback dies, so an unrouted scheme asks nothing"),
}


def main() -> int:
    bad: list[str] = []
    service = SERVICE.read_text(encoding="utf-8")
    router = ROUTER.read_text(encoding="utf-8")
    control = CONTROL.read_text(encoding="utf-8")
    form = FORM.read_text(encoding="utf-8")
    console = CONSOLE.read_text(encoding="utf-8")
    css = CSS.read_text(encoding="utf-8")

    # ---- 1. no patient, and nothing written -----------------------------
    if "SimpleNamespace" not in service:
        bad.append("the identify service no longer works without a saved "
                   "patient, which was the entire gap: every lookup that "
                   "needs a patient row arrives after the form is submitted.")
    for writes in (r"\.first_name\s*=", r"\.last_name\s*=",
                   r"patient\.dependent_code\s*=",
                   r"\.medical_aid_number\s*="):
        hits = [m for m in re.finditer(writes, service)]
        if hits:
            bad.append(f"the identify service assigns {writes!r}; it is asked "
                       "while somebody is still typing, about a card that may "
                       "be the wrong one, and must write nothing.")
    if "db.commit()" in service or "db.add(" in service:
        bad.append("the identify service commits or adds. An abandoned form "
                   "must leave nothing behind.")

    # ---- 2. one walk, not two -------------------------------------------
    if "member_standing.look_up" not in service:
        bad.append("the sweep no longer goes through member_standing.look_up, "
                   "so the suffix walk, the roster name match and the fund "
                   "discovery are being reimplemented beside the originals.")
    if "adapter.eligibility" in service or "nexus_member.ask(" in service:
        bad.append("the sweep calls the switch directly, which is a second "
                   "copy of the walk and will drift from the first.")

    # ---- 3. the administrator ladder ------------------------------------
    # AND THE SIBLING STEP MUST STILL BE FED. A plant that emptied the
    # scheme name left `MedicalAid.name.ilike` in place and killed the step,
    # so the name has to be asserted to come OFF THE SCHEME.
    if not re.search(r"name\s*=\s*str\(getattr\(scheme,\s*[\"']name",
                     service):
        bad.append("the sibling-scheme step no longer reads the scheme's own "
                   "name, so it can never match and the 27 of 38 schemes "
                   "with no fund row are stranded exactly as before.")
    order = [service.find("Funder.medical_aid_id == scheme.id"),
             service.find("MedicalAid.name.ilike"),
             service.find("fund_discovery._administrator")]
    if -1 in order:
        bad.append("the administrator is not resolved own-fund, then sibling "
                   "scheme, then register by name. The sibling step is what "
                   "reaches the 27 of 38 schemes with no fund row.")
    elif order != sorted(order):
        bad.append("the administrator ladder is out of order. Name matching "
                   "is the only step that can pick the wrong society, so it "
                   "must come last.")

    # ---- 4. a one-digit code is swept two-digit too ---------------------
    if ".zfill(2)" not in service:
        bad.append("a one-digit dependant code typed off a card is not swept "
                   "in the two-digit form their platform answers on.")

    # ---- 5. the code that answered --------------------------------------
    if 'answer.get("asked_under")' not in service:
        bad.append("the sweep records the code it ASKED rather than the one "
                   "that answered. look_up walks several, so those differ, "
                   "and the wrong one would be written to the patient.")

    # ---- 6, 7. bounded, and stops on a match ----------------------------
    # THE EXPRESSION, NOT THE WORD. Asserting the name `LOOKUP_BUDGET_SECONDS`
    # appears let a plant through that replaced the whole condition with
    # `if False:` - the name was still in the docstring.
    if not re.search(r"time\.monotonic\(\)\s*-\s*started\s*>=\s*"
                     r"gateway\.LOOKUP_BUDGET_SECONDS", service):
        bad.append("the sweep is unbounded: nothing compares the elapsed "
                   "time against the funder budget. A search nobody waits "
                   "for is worse than a field they fill in themselves.")
    if '"complete"' not in service:
        bad.append("the sweep does not say when it stopped early, so a "
                   "partial answer reads as a finished one.")
    if "looking_for_a_name and theirs is True" not in service:
        bad.append("the sweep does not stop when the funder names this "
                   "person, so it goes on asking after their relatives.")

    # ---- 8. the route, and a caller for it ------------------------------
    if '"/which-dependant-code"' not in router:
        bad.append("POST /api/claiming/which-dependant-code does not exist.")
    if "which-dependant-code" not in control:
        bad.append("the control does not call the route, which is how the "
                   "last one ended up with no caller at all.")
    # AND THE ANSWER MUST REACH THE FIELD. Calling the route and dropping its
    # answer is the whole bug in a new costume.
    if not re.search(r"onPick\(\s*got\.matched\s*\)", control):
        bad.append("the control asks the funder and never puts the code it "
                   "answered with into the field, so the user is left typing "
                   "the answer they were just given.")

    # ---- 9. on both surfaces the user named -----------------------------
    for where, what in ((form, "the patient add/edit modal"),
                        (console, "the dispensary console")):
        if "WhichDependant" not in where:
            bad.append(f"{what} does not offer it. Both were named: 'most of "
                       "them are in the dispensary console, with the patient "
                       "adding modal'.")
    taking = re.search(r"<WhichDependant[^>]*?onPick=\{\(code\)\s*=>\s*\{(.*?)\}\}",
                       console, re.S)
    if not taking:
        bad.append("the console does not take the answer into aidDep.")
    elif "theClaimEventIsOver" not in taking.group(1):
        bad.append("the console takes a new dependant code and keeps the "
                   "print taken under the old one. It was matched against a "
                   "different beneficiary, so it is not evidence about this "
                   "one - the same rule editing the card by hand follows.")

    # ---- 11. SILENCE IS NOT AN ANSWER ABOUT THE PATIENT -----------------
    #
    # `member_standing.look_up` routes before it asks, so on a scheme with no
    # funder row it returns WITHOUT SENDING. The sweep read six of those as
    # six silences and told the counter the card number was wrong:
    #
    #   "FIRST MUTUAL HEALTH have nobody on this membership number under
    #    00..05. The number itself is what to re-read from the card."
    #
    # There was no gateway transaction for any of the six, and that same
    # card had answered ELIGIBLE on suffix 01 three hours earlier. An
    # accusation about a real patient, invented by our own silence.
    if "_a_row_that_can_ask" not in service:
        bad.append("the sweep no longer chooses a row that can reach the "
                   "switch, so a scheme with no funder asks nothing and "
                   "reports it as the funder having nobody on the card.")
    if not re.search(r"medical_aid_id\s*=\s*asking_through\.id", service):
        bad.append("the stand-in patient is built with the scheme somebody "
                   "picked rather than the row that can ask. look_up routes "
                   "off that field, so the enquiry never leaves and the "
                   "silence is read as an answer.")
    if not re.search(r"asking_through\s+is\s+None:\s*\n\s*raise CannotIdentify",
                     service):
        bad.append("where nothing of that administrator can reach the "
                   "switch, the sweep does not REFUSE - so it sweeps, hears "
                   "nothing, and blames the card.")
    nothing = re.search(r"raise CannotIdentify\([^)]*no NH263 route",
                        service, re.S)
    if nothing and "NOTHING WAS ASKED" not in service:
        bad.append("the refusal does not say that nothing was asked, which "
                   "is the one thing that stops it reading as a finding "
                   "about the patient.")

    # ---- 12. and a sibling is asked through, not just detected ----------
    # THE GATE ITSELF, not merely that the words appear. Replacing
    # `if _can_reach_the_switch(db, scheme):` with `if True:` leaves
    # every name in this file intact while returning the unroutable row
    # every time - and that plant PASSED until this line existed.
    if not re.search(r"if _can_reach_the_switch\(db, scheme\):",
                     service):
        bad.append("the row that can ask is not CHOSEN by whether it can "
                   "reach the switch. Whatever the function is called, it "
                   "hands back the row somebody picked, so an unrouted "
                   "scheme asks nothing and the silence is read as the "
                   "funder having nobody on the card.")

    # EITHER DIRECTION. The sibling scan is written as a `!= code: continue`
    # guard, and a guard that insisted on `==` failed against correct code -
    # which is a guard reporting its own spelling as a defect.
    if not re.search(r"switch_funder_code[^\n]*[!=]=\s*code", service):
        bad.append("the fallback does not match a sibling on the "
                   "ADMINISTRATOR code. Every fund of a society shares one, "
                   "and that is the whole reason picking the tidy name can "
                   "work - on this register the tidy name is usually the "
                   "row with no funder behind it.")

    # ---- 10. the blank name ---------------------------------------------
    if '"firstName", "surname"' in router:
        bad.append("who-is-on-this-card still reads their key names off a "
                   "dict _person has normalised, so it returns a blank name "
                   "- the one thing that route exists to provide.")

    # ---- and the offered list is actually styled ------------------------
    if "wd-offers" in control and ".wd-offers" not in css:
        bad.append("wd-offers is used and styled nowhere, so the funder's "
                   "beneficiaries render as an unstyled list.")

    for line in bad:
        print(f"  {line}")
    if bad:
        print(f"\nFAILED: {len(bad)} problem(s).")
        return 1
    print("  a beneficiary is identified with no patient row, and nothing is")
    print("  written; the administrator is resolved before the user is asked.")
    print("  the code that answered is the code that is kept.")
    print("\nok")
    return 0


if __name__ == "__main__":
    if "--plant" in sys.argv:
        named = [a for a in sys.argv[sys.argv.index("--plant") + 1:]
                 if a in PLANTS]
        failed = []
        for key in (named or list(PLANTS)):
            path, frm, to, what = PLANTS[key]
            original = path.read_text(encoding="utf-8")
            if frm not in original:
                print(f"plant {key}: anchor gone from {path.name}; "
                      "the guard cannot prove itself.")
                raise SystemExit(2)
            print(f"\n--- plant {key}: {what}")
            try:
                path.write_text(original.replace(frm, to, 1), encoding="utf-8")
                code = main()
            finally:
                path.write_text(original, encoding="utf-8")
            if code == 0:
                failed.append(key)
        if failed:
            print(f"\nPLANT(S) {', '.join(failed)} PASSED, "
                  "so the guard proves nothing there.")
            raise SystemExit(1)
        print("\nevery plant was caught, as they must be.")
        raise SystemExit(0)
    raise SystemExit(main())
