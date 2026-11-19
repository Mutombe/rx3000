"""Four digits identify their owner, and the shop is still protected.

    python qa/a-code-names-the-person-who-typed-it.py
    python qa/a-code-names-the-person-who-typed-it.py --plant

WHAT THIS IS ABOUT

A locked till asked two questions for one answer. Press "Someone else is
taking over", find yourself in a grid of staff names, tap your own name, and
then type the four digits that identify you anyway. The second act is the
evidence for the first.

`pins.set_pin` has refused digits an active colleague already uses since the
uniqueness rule went in, and its docstring says exactly what that buys: "four
digits that belong to exactly one person can answer 'who is this' as well as
'is this them'." Nothing had ever read it. `pins.whose` is that read.

WHAT IS GIVEN UP, AND WHAT STANDS IN ITS PLACE

The per-account lockout cannot apply on this path: there is no account to
count against until the code has already matched. Counting a wrong code
against everybody would let one mistyped PIN lock out the whole shop five
keystrokes at a time.

What replaces it already existed and was built for this exact case.
`at_the_counter.confirm`'s own docstring: "`pins.check` locks one ACCOUNT out
after five failures, which does not see four tries on Jane, four on Mary and
four on Tendai. The machine counts too, and pauses itself rather than blaming
whoever happens to be standing there." So a code typed with no name must
count against the TERMINAL, and a till the shop has not vouched for honours
no codes at all.

WHAT IS CHECKED

  * a code with no name attached is tried against the staff, through
    `pins.whose`.
  * `pins.whose` counts no failures against any individual - no `pin_failures`
    and no `pin_locked_until` anywhere in it.
  * a failure on that path is counted against the machine instead.
  * two people on the same digits are SETTLED rather than refused, and
    settled the one way that is not a guess: the person who set those digits
    first keeps them, which is the rule `set_pin` would have applied had it
    existed when they were set, and the later duplicate is cleared so the
    sharing ends at the first use. This replaced a 409 that sent the operator
    to the roster - honest, and a failure at the only job four digits have.
    Reported from the counter: "i dont ever want to see this error ... if i
    use vanessa's code while logged in as another person, it should work,
    period". The behaviour is checked in
    `qa/four-digits-belong-to-one-person.py`; what is checked here is that
    the route still has no way to pick between them arbitrarily.
  * the uniqueness rule that makes a code an identifier is still enforced
    where codes are set. Without it, identifying by code is guessing.
  * and the screen still offers the roster, because a code cannot answer for
    somebody who has not set one.
"""
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
PINS = ROOT / "backend" / "app" / "services" / "pins.py"
ROUTE = ROOT / "backend" / "app" / "routers" / "auth_router.py"
LOCK = ROOT / "frontend" / "src" / "components" / "TillLock.tsx"
STEPUP_ROUTE = ROOT / "backend" / "app" / "routers" / "periods_router.py"
#: The third prompt. It had its own refusal for a shared code and was the one
#: nobody thought of when the till lock's was removed.
STEPUP = ROOT / "backend" / "app" / "services" / "stepup.py"


def only_the_code(text: str) -> str:
    """The file with its `#` comment lines taken out.

    WHY THIS IS NEEDED. The checks below look for refusal SENTENCES as text,
    wherever somebody puts them, which is the right way round: what must not
    come back is the refusal, not one particular spelling of the call that
    raises it. But a comment explaining a refusal that was REMOVED quotes it
    verbatim, and should - that is how the next person learns why it went. So
    the first run of this check failed on the explanation of its own fix.

    Only whole-line comments are dropped. A trailing `#` on a line of code
    would need the tokenizer, and nothing here puts a refusal in one.
    """
    return "\n".join(line for line in text.split("\n")
                      if not line.lstrip().startswith("#"))


def faults() -> list[str]:
    bad: list[str] = []
    for f in (PINS, ROUTE, LOCK, STEPUP_ROUTE, STEPUP):
        if not f.exists():
            return [f"`{f.name}` is gone, so nothing here can be judged."]
    pins = PINS.read_text(encoding="utf-8", errors="replace")
    route = ROUTE.read_text(encoding="utf-8", errors="replace")
    lock = LOCK.read_text(encoding="utf-8", errors="replace")
    prompt = STEPUP_ROUTE.read_text(encoding="utf-8", errors="replace")
    stepup = STEPUP.read_text(encoding="utf-8", errors="replace")

    # ---- the code identifies ---------------------------------------------
    whose = re.search(r"def whose\(db: Session, pin: str\)[\s\S]*?(?=\ndef |\Z)",
                      pins)
    if not whose:
        bad.append(
            "`pins.whose` is gone. A code can then only confirm a name "
            "somebody already tapped, so a pharmacist stepping up to a "
            "cashier's till is back to answering two questions - the name "
            "from a grid, and then the code that identifies them anyway.")
    else:
        body = whose.group(0)
        # IT MUST NOT PUNISH ANYBODY. Nobody has been named yet, so a wrong
        # code is not evidence against any particular person.
        for column in ("pin_failures", "pin_locked_until"):
            if column in body:
                bad.append(
                    f"`pins.whose` touches `{column}`. Nobody has been named "
                    f"on that path, so counting a wrong code against an "
                    f"account lets one cashier's fat finger lock out a "
                    f"colleague - or, across the list, the whole shop.")
        if "User.active" not in body:
            bad.append(
                "`pins.whose` does not restrict itself to active staff, so a "
                "code belonging to somebody who has left would still name "
                "them at a till.")
        # THE SAME PEOPLE THE ROSTER OFFERS, which is also what keeps this
        # affordable: on production every account holding a code at the two
        # busiest pharmacies - 152 and 72 of them - is a demonstration
        # visitor, against 7 real staff at the live one.
        if "is_demo" not in body:
            bad.append(
                "`pins.whose` does not exclude demonstration visitors. The "
                "staff list does, so a code could name somebody the screen "
                "would never have offered - and at ~35 ms a comparison, "
                "scanning 152 visitors is five seconds of CPU per attempt "
                "with a patient at the counter.")
        if "MAX_IDENTIFY" not in body:
            bad.append(
                "`pins.whose` has no ceiling on how many people a code is "
                "tried against, so it becomes slow again the moment somebody "
                "hires - and a till that waits seconds for a code is itself "
                "a reason people start sharing codes.")

    # ---- ONE DOOR, AND EVERY PROMPT GOES THROUGH IT ----------------------
    #
    # THE FAULT THIS CHECK EXISTS FOR. Three prompts identify by code - the
    # till lock, the authorisation prompt and the period prompt - and each had
    # grown its own answer to "what if two people hold these digits": a 409, a
    # refusal sentence, and silently giving up. So the rule was changed in the
    # till lock and the counter met the old behaviour in the other two. Any
    # prompt reading `pins.whose` directly is that fault returning.
    door = re.search(r"def identify\(db: Session, pin: str[\s\S]*?"
                     r"(?=\ndef |\Z)", pins)
    if not door:
        bad.append(
            "`pins.identify` is gone, so each prompt is back to deciding for "
            "itself what a code that two people hold means - which is how "
            "one of them got fixed and the other two did not.")
    else:
        inside = door.group(0)
        if "TooManyToIdentify" not in inside:
            bad.append(
                "`pins.identify` does not handle `pins.TooManyToIdentify`, "
                "so hitting the ceiling raises at a locked till instead of "
                "falling back to the staff list.")
        if "whose(" not in inside:
            bad.append(
                "`pins.identify` never asks who a code belongs to, so typing "
                "one with no name chosen cannot identify anybody.")
        if "the_one_who_had_it_first" not in inside:
            bad.append(
                "Two people on the same digits are not settled by "
                "`pins.the_one_who_had_it_first`. Either the code is refused "
                "- which is the one job four digits have, failing - or one of "
                "the two is picked with no rule behind the choice, which "
                "writes a confident wrong name onto every record that "
                "follows.")

    for where, text in (("the unlock route", route),
                        ("the period prompt", prompt),
                        ("the authorisation prompt", stepup)):
        if "pins.identify(" not in text:
            bad.append(
                f"{where} does not go through `pins.identify`, so it has an "
                f"opinion of its own about a code two people hold. That is "
                f"the fault that produced the one door: the rule was changed "
                f"in one prompt and left in the others.")
        if "pins.whose(" in text:
            bad.append(
                f"{where} reads `pins.whose` directly. `whose` returns a "
                f"LIST and does not guess; a caller holding that list decides "
                f"for itself what two people mean, which is exactly what "
                f"stopped being each prompt's business.")

    # ---- the machine counts instead --------------------------------------
    # THE ROUTE NO LONGER CALLS THIS ITSELF, AND THAT IS NOT A LOSS.
    #
    # It used to, in the branch that refused an ambiguous code. That branch
    # settles the pair now instead of refusing it, so there is no refusal left
    # on this path for the route to count - every remaining one goes through
    # `at_the_counter.confirm`, which counts it against the machine itself.
    # This check used to pass on a mention of the name in a COMMENT, which is
    # how it survived the call being removed, so it is pointed at the line
    # that does the work.
    counter = (ROOT / "backend" / "app" / "services"
               / "at_the_counter.py").read_text(encoding="utf-8")
    if "terminals.code_refused" not in counter:
        bad.append(
            "A refused code is not counted against the terminal. That "
            "counter is the only thing that ever saw guessing ACROSS names, "
            "and with the per-account lockout unavailable on the identify "
            "path it is the whole of the protection.")

    # ---- and nothing refuses a shared code any more -----------------------
    #
    # Each of these sentences was a real refusal in one of the three prompts.
    # They are matched as text rather than by structure because what must not
    # come back is the REFUSAL, wherever somebody puts it.
    for said in ("belong to more than one person",
                 "use that code. Choose the name",
                 "cannot say who is at this till"):
        for where, text in (("the unlock route", only_the_code(route)),
                            ("the authorisation prompt", only_the_code(stepup)),
                            ("the period prompt", only_the_code(prompt))):
            if said in text:
                bad.append(
                    f"{where} still refuses a code two people hold "
                    f"({said!r}). The pair exists because the uniqueness "
                    f"rule arrived after those codes did, and the person "
                    f"typing it has done nothing wrong - this is the one job "
                    f"four digits have, failing.")

    # ---- and the SAME rule at the authorisation prompt -------------------
    #
    # The rule has to hold in both places or it holds in neither. The prompt
    # identified the APPROVER and stopped, so a pharmacist typing her code at
    # a cashier's screen produced a grant REQUESTED BY the cashier - and the
    # grant is what the act is spent against, so the price, the sale and the
    # trail all named the wrong person while every screen looked right.
    if "pins.identify(" not in prompt:
        bad.append(
            "The authorisation prompt never asks whose code was typed, so a "
            "colleague acting on somebody else's screen is recorded as the "
            "person who happens to be signed in. The lock screen identifies "
            "them; this must agree with it or four digits mean two different "
            "things two seconds apart.")
    else:
        at = prompt.find("pins.identify(")
        mint = prompt.find("stepup.request(")
        if 0 <= mint < at:
            bad.append(
                "The authorisation prompt identifies the person AFTER the "
                "grant is minted. A grant is redeemed against whoever is at "
                "the keyboard, so one minted against somebody else is refused "
                "on the very next request - the identification has to happen "
                "before it.")
        # THE CODE, NOT THE COMMENT EXPLAINING IT. A first version read the
        # raw 700 characters before the call, and the comment there says
        # "`self_approval` still is required" - so the guard passed its own
        # plant by reading its own prose. A comment is a claim; the condition
        # is the fact.
        window = "\n".join(
            line for line in prompt[max(0, at - 1200):at].splitlines()
            if not line.lstrip().startswith("#"))
        if "self_approval" not in window:
            bad.append(
                "The prompt identifies by code without checking "
                "`self_approval`, so on an act that needs two people the "
                "second person's code would make them the actor as well. One "
                "person would then be both, which is the control removing "
                "itself.")

    # ---- and the rule that makes it possible still holds -----------------
    # ANCHORED ON THE RULE, NOT ON ITS WORDING. This read the refusal
    # sentence, so shortening that sentence - asked for from the counter, and
    # right - reported the uniqueness rule as removed when it had not moved.
    # What matters is that `set_pin` compares against colleagues and refuses.
    if not re.search(r"def set_pin[\s\S]*?verify_pin\(pin, other\.pin_hash",
                     pins):
        bad.append(
            "`set_pin` no longer refuses digits a colleague already uses. "
            "Identifying somebody by their code is then guessing between "
            "whoever happens to share it.")

    # ---- the screen still has a way round --------------------------------
    if "Someone else is taking over" not in lock:
        bad.append(
            "The till screen has no way to tap a name any more. A code "
            "cannot answer for somebody who has not set one yet, and that "
            "person is left at a locked till with nothing to type.")
    # NOTHING ON THE SCREEN REACTS TO AMBIGUITY, BECAUSE NOTHING ARRIVES.
    #
    # This used to require a `status === 409` branch that opened the roster.
    # The server settles the pair itself now, so that branch would be a
    # reaction to a refusal that cannot happen - and a reaction nothing has
    # ever tested is not insurance. It is a fault if it comes back, because
    # its presence would mean the server started refusing again.
    if "status === 409" in lock:
        bad.append(
            "The till screen still reacts to a 409 on unlock. The server "
            "settles a shared code rather than refusing it, so either this "
            "is dead code on the one screen that must not surprise anybody, "
            "or the refusal is back.")
    return bad


def report(bad: list[str]) -> int:
    if not bad:
        print("ok   a code names its owner, a shared one is settled by the "
              "first setter rather than refused, and the machine counts "
              "the failures")
        return 0
    for line in bad:
        print(f"FAIL {line}")
    return 1


def plant() -> int:
    """Make `whose` punish an account, and prove this notices.

    The dangerous direction, rather than simply deleting the function: a
    `whose` that counts failures passes every test about identifying people
    and quietly locks the shop out one colleague at a time.
    """
    was = PINS.read_bytes()
    broken = was.replace(
        b"        ok, _ = verify_pin(pin, other.pin_hash or \"\")\n"
        b"        if ok:\n            found.append(other)",
        b"        ok, _ = verify_pin(pin, other.pin_hash or \"\")\n"
        b"        if ok:\n            found.append(other)\n"
        b"        else:\n"
        b"            other.pin_failures = (other.pin_failures or 0) + 1")
    if broken == was:
        # CRLF, if this file is stored that way.
        broken = was.replace(b"            found.append(other)",
                             b"            found.append(other)\r\n"
                             b"        else:\r\n"
                             b"            other.pin_failures = 1")
    if broken == was:
        print("PLANT could not find the body of `whose` to spoil.")
        return 1
    try:
        PINS.write_bytes(broken)
        done = subprocess.run([sys.executable, "-E", str(__file__)],
                              capture_output=True, text=True)
        if done.returncode == 0:
            print("PLANT NOT CAUGHT - the guard passed with the fault back in")
            return 1
        print("plant caught:")
        print("   " + done.stdout.strip().splitlines()[0])
        return 0
    finally:
        PINS.write_bytes(was)


def plant_the_prompt() -> int:
    """Drop `self_approval` from the prompt's condition.

    The dangerous direction: everything keeps working, every screen is right,
    and an act that needs two people can be performed and approved by one.
    """
    was = STEPUP_ROUTE.read_bytes()
    broken = was.replace(b"and protected is not None and protected.self_approval):",
                         b"and protected is not None):")
    if broken == was:
        print("PLANT could not find the prompt's `self_approval` condition.")
        return 1
    try:
        STEPUP_ROUTE.write_bytes(broken)
        done = subprocess.run([sys.executable, "-E", str(__file__)],
                              capture_output=True, text=True)
        if done.returncode == 0:
            print("PLANT NOT CAUGHT - a two-person act can be taken over")
            return 1
        print("plant caught:")
        for line in done.stdout.splitlines():
            if "self_approval" in line:
                print("   " + line.strip()[:150])
                break
        return 0
    finally:
        STEPUP_ROUTE.write_bytes(was)


if __name__ == "__main__":
    if "--plant" in sys.argv:
        sys.exit(plant() or plant_the_prompt())
    sys.exit(report(faults()))
