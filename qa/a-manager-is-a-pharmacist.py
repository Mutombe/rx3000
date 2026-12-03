"""A manager may do anything a pharmacist may do.

WHAT WAS WRONG

The product split the person running an independent pharmacy from the person
answerable for its dispensary, and in Zimbabwe they are the same person. A
manager could dispense an ordinary prescription and was refused a scheduled
one; could clear a hold on a script and could not open the register of what
had been handed over; was counted as somebody who must have a PIN "because
they sign for controlled medicines" and was told on the next line of the same
function that they do not.

It was never only the dispensary. Twenty-three role lists - across claims,
payables, price rules, the ledger, campaigns and the step-ups - named a
pharmacist and stopped there, each written on its own day and none of them
wrong on that day. Reported from the counter: "all of them are pharmacists",
and then "managers need to be able to do anything the pharmacist can".

WHAT THIS GUARDS

  one list, not six            `auth.REGISTERED_TO_DISPENSE` is the answer to
                               "may this person hand a medicine over", and
                               every place that asks must read it. The fault
                               being guarded is not the answer, it is the
                               copies: role tuples that agreed until one of
                               them was edited.

  the law and the matrix agree A capability granted to a role the law refuses
                               is a tick on a screen that the dispensing then
                               rejects, which reads as a broken system.

  the rule, swept             Every role tuple in the whole backend that
                               admits a pharmacist must admit a manager. Swept
                               rather than listed, because listing the
                               dispensing sites by name is exactly how the
                               other eighteen were missed in the first place.

  who is NOT a pharmacist      supervisor, cashier, assistant, accountant and
                               sales. If that ever stopped being true the rule
                               would be gone and every other check here would
                               still pass.

    python qa/a-manager-is-a-pharmacist.py
    python qa/a-manager-is-a-pharmacist.py --plant
"""
import pathlib
import re
import sys

BACKEND = pathlib.Path(__file__).resolve().parents[1]/"backend"
sys.path.insert(0, str(BACKEND))

from app import auth                                         # noqa: E402
from app.services import permissions, stepup                 # noqa: E402

PLANT = "--plant" in sys.argv
failures = []


def check(condition, message):
    print(f"  {'ok  ' if condition else 'FAIL'} {message}")
    if not condition:
        failures.append(message)


if PLANT:
    # THE FAULT: the law's list goes back to what it was, while the
    # permission matrix keeps the manager. One tick on a screen, and a
    # dispensing that refuses the person holding it.
    auth.REGISTERED_TO_DISPENSE = ("admin", "pharmacist")
    print("planted: the law forgets the manager, the matrix does not\n")

print("one list, and the manager is on it")
check("manager" in auth.REGISTERED_TO_DISPENSE,
      f"a manager is registered to dispense (got "
      f"{auth.REGISTERED_TO_DISPENSE})")
check("pharmacist" in auth.REGISTERED_TO_DISPENSE
      and "admin" in auth.REGISTERED_TO_DISPENSE,
      "beside the pharmacist and the administrator, who always were")

print("\nwho is NOT a pharmacist")
for role in ("supervisor", "cashier", "assistant", "accountant", "sales"):
    check(role not in auth.REGISTERED_TO_DISPENSE,
          f"a {role} is not registered to dispense")

print("\nthe law and the matrix agree")
by_key = {key: roles for key, _label, roles in permissions.CAPABILITIES}
for key in ("dispense.prescription", "dispense.controlled", "dispense.otc",
            "dispense.reverse", "dispense.cancel", "script.manage"):
    missing = set(auth.REGISTERED_TO_DISPENSE) - set(by_key.get(key, ()))
    check(not missing,
          f"{key} is offered to everybody the law allows "
          f"(missing {sorted(missing) or 'none'})")

print("\nno capability lets a pharmacist past and stops a manager")
short = [key for key, _label, roles in permissions.CAPABILITIES
         if "pharmacist" in roles and "manager" not in roles]
check(not short,
      f"every capability a pharmacist is offered is offered to a manager "
      f"({short[:4] if short else 'none'})")

print("\nnor does any step-up")
behind = [key for key, action in stepup.ACTIONS.items()
          if "pharmacist" in action.approvers
          and "manager" not in action.approvers]
check(not behind,
      f"every step-up a pharmacist may approve, a manager may approve "
      f"({behind[:4] if behind else 'none'})")
# And the ones that were never a pharmacist's remain what they were: a rule
# about one role is not a licence to widen another.
check("manager" not in stepup.ACTIONS["payroll.approve"].approvers,
      f"a payroll is still the administrator's alone "
      f"({stepup.ACTIONS['payroll.approve'].approvers})")

print("\nthe rule, swept over the whole backend")
#: "Managers need to be able to do anything the pharmacist can" is not a
#: statement about dispensing alone, and checking the dispensing sites by
#: name would have passed over the eighteen gates on claims, payables, price
#: rules, the ledger and campaigns that said the same thing somewhere else.
#: So every role tuple in the source is read.
#:
#: The skipped files each have a reason, not a convenience: the seeds invent
#: staff, `reports/definitions` declares a column CALLED "pharmacist",
#: `reports/engine` lists column names, `schedule_sheet` puts the word in a
#: sentence, and `recall` builds a row. None is a rule about who may act.
SOURCE = (BACKEND/"app")
SKIP = {"seed.py", "realseed.py", "zimdata.py", "definitions.py",
        "engine.py", "schedule_sheet.py", "recall.py"}
TUPLE = re.compile(r'\(([^()]*"pharmacist"[^()]*)\)')
strays = []
for path in sorted(SOURCE.rglob("*.py")):
    if path.name in SKIP:
        continue
    text = path.read_text(encoding="utf-8")
    for m in TUPLE.finditer(text):
        if '"manager"' in m.group(1):
            continue
        strays.append(f"{path.relative_to(SOURCE)}:"
                      f"{text[:m.start()].count(chr(10)) + 1}")
check(not strays,
      f"every role list that admits a pharmacist admits a manager "
      f"({strays[:4] if strays else 'none'})")

print("\nthe role is described as what it does")
check("ispens" in auth.ROLE_NOTES["manager"],
      f"a manager's description says so, where somebody choosing a role "
      f"reads it ({auth.ROLE_NOTES['manager'][:58]}...)")

print("\nthe PIN report gives one answer")
#: `pin_report` counted a manager as somebody who must have a PIN and then
#: told the screen they do not sign for controlled medicines.
src = (SOURCE/"services"/"user_types.py").read_text(encoding="utf-8")
check(src.count("auth.REGISTERED_TO_DISPENSE") == 2,
      "both halves of the PIN report read the one list")

print()
if failures:
    print(f"{len(failures)} failure(s):")
    for f in failures:
        print(f"  - {f}")
    sys.exit(1)
print("A manager is a pharmacist, everywhere that asks.")
