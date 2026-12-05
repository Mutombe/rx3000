"""The member lookup pads a dependant code, and says which pair answered.

TWO FAULTS FOUND BY READING THE WALK, GUARDED TOGETHER BECAUSE THEY ARE THE
SAME QUESTION FROM EITHER END: which beneficiary did we actually ask about?

ONE. THE SUFFIX WAS PADDED IN ONE CODE PATH AND NOT THE OTHER.

`nexus_member.split_membership` pads a suffix it lifts off the end of a
membership number to two digits, and says why in its own comment: "their
platform answers on 00, 01, 02. A bare 4 is dependant 04."

`member_standing` read the dependant code COLUMN raw:

    tries = list(dict.fromkeys([filed, "01", "00"]))

So the same code was padded when it arrived glued to the number and not
padded when it arrived in its own field. One product, two rules about one
field, and only the other one was right. A record holding "3" was asked under
"3", "01" and "00", and never under "03" - the one form that is actually the
patient's. Three round trips, a blank, and a counter told the funder has no
beneficiary on a membership the funder knows perfectly well.

The fix ADDS, it does not reorder: `filed` is still asked first and the blind
guesses still last, so no lookup that answers today answers any differently.

TWO. A SUCCESSFUL LOOKUP DID NOT SAY WHAT IT TOOK TO GET THERE.

Every refusal narrated the walk in its sentence. The success payload had
twenty keys and not one of them was the trail, so a green mark that answered
on the card's own code could not be told apart from one that answered on the
third blind guess. `dependant_code_corrected` and
`membership_number_corrected` report a DIFFERENCE, which means the ordinary
case - the record was right - left the console with no record of what was
sent at all.

That is the first question when the funder then refuses a fingerprint for no
stated reason, because their vault holds a print for the member and a refusal
with no score usually means the print and the beneficiary are two different
people. Until this it was answerable only out of NH263's own switch log.

WHAT IS GUARDED.

  1. A one-digit code is asked in its two-digit form as well.
  2. And the walk is not reordered: what is on file is still asked first and
     the blind guesses still last.
  3. A code already two digits is asked EXACTLY as it was before, so no
     working lookup gains a round trip.
  4. The success payload states the pair that answered, always.
  5. So does a refusal that got far enough to have a trail.
  6. So does a blank, as empty values - a missing key and "nothing was asked"
     must not be two shapes.
  7. The console can read it: on the schema, on the Standing type, and said
     in words on the panel.

    python -E qa/a-lookup-says-which-beneficiary-it-asked-about.py [--plant N]
"""
from __future__ import annotations

import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
STANDING = ROOT / "backend" / "app" / "services" / "member_standing.py"
SPLIT = ROOT / "backend" / "app" / "services" / "nexus_member.py"
SCHEMA = ROOT / "backend" / "app" / "schemas.py"
PANEL = ROOT / "frontend" / "src" / "components" / "MemberStanding.tsx"

TRAIL = ("asked_under", "asked_number", "codes_asked", "numbers_asked")

#: Each plant is (file, from, to, what it breaks).
PLANTS = {
    "1": (STANDING,
          '    padded = filed.zfill(2) if len(filed) == 1 and filed.isdigit() else ""',
          '    padded = ""',
          "the one-digit code is never padded, which is the original bug"),
    "2": (STANDING,
          '    tries = [filed] + ([padded] if padded and padded != filed else [])',
          '    tries = ([padded] if padded and padded != filed else []) + [filed]',
          "the padded form is asked BEFORE what is on file, reordering the walk"),
    "3": (STANDING,
          '        "asked_under": answered_under,\n',
          "",
          "a success stops saying which pair answered"),
}


def _tries(filed: str) -> list[str]:
    """The walk's own rule, re-implemented from the source it is guarding."""
    body = STANDING.read_text(encoding="utf-8")
    pad = re.search(r"^    padded = (.+)$", body, re.M)
    build = re.search(r"^    tries = (\[filed\].+|\(.+)$", body, re.M)
    joined = re.search(r'^    tries = list\(dict\.fromkeys\((.+)\)\)$', body, re.M)
    if not (pad and build and joined):
        raise SystemExit("  the attempt list is no longer built the way this "
                         "guard reads it; re-read member_standing.\nFAILED.")
    scope: dict = {"filed": filed}
    exec(f"padded = {pad.group(1)}", {}, scope)                 # noqa: S102
    exec(f"tries = {build.group(1)}", {}, scope)                # noqa: S102
    exec(f"tries = list(dict.fromkeys({joined.group(1)}))", {}, scope)  # noqa: S102
    return list(scope["tries"])


def main() -> int:
    bad: list[str] = []
    standing = STANDING.read_text(encoding="utf-8")
    split = SPLIT.read_text(encoding="utf-8")
    schema = SCHEMA.read_text(encoding="utf-8")
    panel = PANEL.read_text(encoding="utf-8")

    # ---- the rule this is all measured against still exists --------------
    if ".zfill(2)" not in split:
        bad.append("nexus_member no longer pads a glued suffix to two digits, "
                   "so the rule this guard holds member_standing to has "
                   "changed. Re-read both before trusting either.")

    # ---- 1. a one-digit code is asked two-digit too ----------------------
    for filed, want in (("3", "03"), ("4", "04"), ("0", "00")):
        got = _tries(filed)
        if want not in got:
            bad.append(f"a record holding dependant code {filed!r} is never "
                       f"asked under {want!r}, which is the form their "
                       f"platform answers on. Asked: {got}.")
        # ---- 2. and what is on file still goes first -------------------
        if got and got[0] != filed:
            bad.append(f"the walk was reordered: {filed!r} is on the record "
                       f"and {got[0]!r} is asked first. Adding a form is safe; "
                       "changing which question is put first is not.")
        if got and got[-1] not in ("01", "00"):
            bad.append(f"the blind guesses no longer come last for {filed!r}: "
                       f"{got}.")

    # ---- 3. a two-digit code is untouched --------------------------------
    for filed, want in (("00", ["00", "01"]), ("01", ["01", "00"]),
                        ("", ["", "01", "00"]), ("12", ["12", "01", "00"])):
        got = _tries(filed)
        if got != want:
            bad.append(f"dependant code {filed!r} used to be asked as {want} "
                       f"and is now asked as {got}. This fix was supposed to "
                       "add a form to one-digit codes and change nothing "
                       "else; a working lookup must not gain a round trip.")

    # ---- 4, 5, 6. the trail is reported on every shape -------------------
    success = standing[standing.rindex("    return {"):]
    for field in TRAIL:
        if f'"{field}"' not in success:
            bad.append(f"the success payload does not state {field}, so a "
                       "lookup that answered first try reads exactly like one "
                       "that answered on the third blind guess.")

    blank = standing[standing.index("def _blank"):standing.index("def _hold_key")]
    for field in TRAIL:
        if f'"{field}"' not in blank:
            bad.append(f"the blank answer does not carry {field}; a missing "
                       "key and 'nothing was asked' must not be two shapes.")

    if "trail = {" not in standing:
        bad.append("a refusal carries no trail, so the one answer that is "
                   "wanted when a print is then refused is in prose only.")
    else:
        refusals = standing[standing.index("        trail = {"):]
        refusals = refusals[:refusals.index("    except Exception as exc:")]
        blanks = refusals.count("return _blank(")
        passed = refusals.count("**trail")
        if blanks and passed < blanks:
            bad.append(f"{blanks - passed} of {blanks} refusal(s) in the "
                       "gateway handler return without the trail.")

    # ---- 7. and the console can read it ----------------------------------
    for field in TRAIL:
        if f"{field}: " not in schema:
            bad.append(f"{field} is not on the MemberStanding schema, so it "
                       "is dropped on the way out.")
        if field not in panel:
            bad.append(f"{field} is not on the Standing type, so no screen "
                       "can read it without casting round the compiler.")
    if "whatWasAsked" not in panel:
        bad.append("the panel never says which beneficiary was asked about, "
                   "so the field is published and shown to nobody.")
    elif panel.count("whatWasAsked") < 2:
        bad.append("whatWasAsked is defined and never called.")

    for line in bad:
        print(f"  {line}")
    if bad:
        print(f"\nFAILED: {len(bad)} problem(s).")
        return 1
    print("  a one-digit dependant code is asked in their two-digit form too.")
    print("  what is on file is still asked first; nothing was reordered.")
    print("  every answer says which pair it put to them.")
    print("\nok")
    return 0


if __name__ == "__main__":
    if "--plant" in sys.argv:
        # Bare --plant runs every one of them. Naming one runs only it.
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
