"""The doctor's writing is kept against the script, not against the claim.

    python qa/a-script-keeps-its-paper-whoever-paid.py
    python qa/a-script-keeps-its-paper-whoever-paid.py --plant

WHAT THIS IS ABOUT

`script_documents.prescription_id` has pointed straight at the script since
the table was written. Nothing ever read it back. Every way of reaching a
filed page went through `ClaimDocumentLink` - `for_claim`, the
`/claims/{id}/documents` endpoint, `ClaimPaper` - so a prescription paid in
cash, by card or on an account had nowhere to keep the page at all, and most
prescriptions are paid that way.

That is the wrong way round. A pharmacy keeps the doctor's writing because an
inspector may ask, because a dispute about what was handed over is settled by
the page and not by our typing, and because a cash patient claims it back
from their own society and comes to us for the paperwork months later. A
claim is ONE reason to keep the page; it was treated as the only one.

The same reasoning applies to the claim form itself. It was drawn only where
this pharmacy had raised a claim - "on a cash sale there is no funder and the
form would be a spoiled sheet of stationery" - which is true of our claim and
false of the patient's. `claim-form.pdf` needs the SALE and already falls back
to the sale total where no claim exists, so the figure is right for somebody
paying it themselves.

WHAT IS CHECKED

  * a script's own documents can be listed, attached and taken off without a
    claim anywhere in it.
  * `for_script` does not read `ClaimDocumentLink`, because a cash script has
    none and a reading that goes through it answers nothing.
  * taking a page off a script does not destroy it. A page filed against the
    wrong script is a filing mistake; the page is still the page.
  * the console offers the paper and the claim form on a dispensing that
    raised no claim.
"""
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
SERVICE = ROOT / "backend" / "app" / "services" / "script_documents.py"
ROUTES = ROOT / "backend" / "app" / "routers" / "claiming_router.py"
DIALOG = ROOT / "frontend" / "src" / "components" / "ScriptPaper.tsx"
CONSOLE = ROOT / "frontend" / "src" / "pages" / "Dispense.tsx"
SCRIPT_PAGE = ROOT / "frontend" / "src" / "pages" / "PrescriptionDetail.tsx"


def _code_only(block: str) -> str:
    """A function's code, with its docstring and comments taken out.

    WHY THIS IS NEEDED AND NOT FUSSINESS. The check below looks for
    `ClaimDocumentLink` in `for_script`, and `for_script`'s own docstring
    explains that `ClaimDocumentLink` is what `for_claim` reads - so the first
    version of this guard failed on the prose describing the fix. A comment is
    a claim about the code; only the code is the fact. The same mistake made
    `a-code-names-the-person-who-typed-it` pass its own plant.
    """
    without = re.sub(r'"""[\s\S]*?"""', "", block, count=1)
    return "\n".join(line for line in without.splitlines()
                     if not line.lstrip().startswith("#"))


def faults() -> list[str]:
    bad: list[str] = []
    for f in (SERVICE, ROUTES, DIALOG, CONSOLE, SCRIPT_PAGE):
        if not f.exists():
            return [f"`{f.name}` is gone, so nothing here can be judged."]
    service = SERVICE.read_text(encoding="utf-8", errors="replace")
    routes = ROUTES.read_text(encoding="utf-8", errors="replace")
    console = CONSOLE.read_text(encoding="utf-8", errors="replace")
    page = SCRIPT_PAGE.read_text(encoding="utf-8", errors="replace")

    # ---- the script's own reading exists, and is its own ------------------
    whole = re.search(r"def for_script\(db: Session[\s\S]*?(?=\ndef |\Z)",
                      service)
    if not whole:
        bad.append(
            "`script_documents.for_script` is gone, so a script's paper is "
            "reachable only through a claim again - and a cash script has no "
            "claim, which is most of them.")
    elif "ClaimDocumentLink" in _code_only(whole.group(0)):
        bad.append(
            "`for_script` reads `ClaimDocumentLink`. A cash script has no "
            "link row, so it would answer 'no paper on file' for every page "
            "ever photographed against it.")

    for name, why in (
            ("attach_to_script",
             "a page already on file cannot be filed against a script, so a "
             "repeat is photographed again and a funder's query has two "
             "copies of one page to be answered from"),
            ("detach_from_script",
             "a page filed against the wrong script cannot be taken off, "
             "which is a filing mistake with no correction")):
        if f"def {name}(" not in service:
            bad.append(f"`script_documents.{name}` is gone, so {why}.")

    # OFF, NOT DELETED.
    off = re.search(r"def detach_from_script\([\s\S]*?(?=\ndef |\Z)", service)
    if off and re.search(r"\bdb\.delete\(", off.group(0)):
        bad.append(
            "`detach_from_script` deletes the document. Taking a page off the "
            "wrong script is a filing correction, and destroying the "
            "photograph to make it loses the only copy the pharmacy has.")

    # ---- and is reachable without a claim --------------------------------
    if '"/prescriptions/{rx_id}/documents"' not in routes:
        bad.append(
            "There is no endpoint for a script's own documents, so the only "
            "door to a filed page is a claim's.")
    if '"/documents/{document_id}/off-script"' not in routes:
        bad.append(
            "There is no endpoint to take a page off a script.")

    # ---- the console offers both on a cash dispensing --------------------
    #
    # The gate that was here read `doneRxId && !!doneSale.claim`, so the form
    # was refused on exactly the dispensings whose patient has to claim it
    # back themselves.
    # LOOKING BACK FROM THE BUTTON'S OWN WORDS, not forward from the gate.
    # The title between them runs to a couple of hundred characters, so a
    # fixed forward window stepped straight over the thing being looked for.
    #
    # ANCHORED ON THE BUTTON, NOT ON THE WORDS. "Claim form" appears five
    # times in this file - a comment about the four Claim form buttons, two
    # toast sentences and two shortcut labels - and the first of them is three
    # thousand lines above the button, so looking back from it read code that
    # has nothing to do with the gate and the plant walked straight through.
    found = re.search(r"<Receipt size=\{13\} /> Claim form", console)
    at = found.start() if found else -1
    gate = console[max(0, at - 1200):at] if at >= 0 else ""
    if at < 0:
        bad.append("The console has no `Claim form` button at all, so a cash "
                   "patient cannot be given the form they submit themselves.")
    elif re.search(r"doneSale\.claim\s*&&", gate):
        bad.append(
            "The console draws `Claim form` only where this pharmacy raised a "
            "claim. A cash patient claims it back from their own society and "
            "the form is what they submit - refusing to print it sends them "
            "away to ask again when the script is off everybody's screen.")
    if "ScriptPaper" not in console:
        bad.append(
            "The dispensing console has no door to a script's paper, so the "
            "page is photographed only when a claim was raised - which is the "
            "one moment it is still in the dispenser's hand.")
    if "ScriptPaper" not in page:
        bad.append(
            "The script's own page has no paper on it. That is the screen "
            "somebody is on when a funder, an inspector or a patient asks "
            "what the doctor wrote.")

    # A COUNT THAT CANNOT LIE BY DEFAULT. "No paper on file" and "we could not
    # look" are different answers.
    if re.search(r"\.catch\(\(\)\s*=>\s*setPaperCount\(0\)\)", page):
        bad.append(
            "The script page reports zero pages when the count could not be "
            "read, so a failed request tells somebody to photograph a page "
            "that is already on file.")
    return bad


def report(bad: list[str]) -> int:
    if not bad:
        print("ok   a script keeps its paper and prints its form whoever paid")
        return 0
    print(f"\nFAIL  {len(bad)} thing(s) that make the paper a claim's "
          f"property\n")
    for line in bad:
        print("  " + line)
    return 1


def plant() -> int:
    """Put the claim gate back on the form, and prove this notices.

    The dangerous direction: it looks completely normal, and the only people
    who see the consequence are cash patients at the counter.
    """
    # NEWLINE-AGNOSTIC AND READ AS TEXT. This file is stored CRLF, and a byte
    # pattern written with "\n" matches nothing in it - which reports itself
    # as "PLANT NOT CAUGHT" and sends somebody looking for a fault in a guard
    # that is perfectly good. It cost two runs here.
    was = CONSOLE.read_text(encoding="utf-8", newline="")
    hit = re.search(
        r"\{doneRxId && \((\r?\n\s*<button type=\"button\" "
        r"className=\"linkish\"\r?\n\s*title=\{doneSale\.claim)", was)
    if hit is None:
        print("PLANT could not find the claim-form button to gate.")
        return 1
    broken = (was[:hit.start()] + "{doneRxId && !!doneSale.claim && ("
              + hit.group(1) + was[hit.end():])
    try:
        CONSOLE.write_text(broken, encoding="utf-8", newline="")
        done = subprocess.run([sys.executable, "-E", str(__file__)],
                              capture_output=True, text=True, cwd=str(ROOT))
        if done.returncode == 0:
            print("PLANT NOT CAUGHT - the guard passed with the gate back on")
            return 1
        print("plant caught:")
        for line in done.stdout.splitlines():
            if "Claim form" in line:
                print("   " + line.strip()[:150])
                break
        return 0
    finally:
        CONSOLE.write_text(was, encoding="utf-8", newline="")


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report(faults()))
