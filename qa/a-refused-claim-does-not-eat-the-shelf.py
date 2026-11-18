"""The shelf is touched once, and it is touched where the money is.

    python qa/a-refused-claim-does-not-eat-the-shelf.py
    python qa/a-refused-claim-does-not-eat-the-shelf.py --plant

WHAT THIS IS ABOUT

Two faults reported from a counter in the same breath, and they turned out to
be one chain.

  THE SHELF WAS EATEN BY A REFUSAL. Dispensing took the medicine off the
  shelf the moment the button was pressed and nothing ever looked back. A
  claim the funder then REFUSED left the deduction standing: the sale sat at
  the till unpaid, the patient was asked for a bill they thought their scheme
  was paying, and a good share of those bags came back by hand. The software
  was wrong about what the pharmacy held until somebody counted it.

      "stop deducting stock when the claim is rejected, unless it gets BILLED
      at the till, note that i said 'billed' not 'sent', because sometimes
      things can be sent there and because they are wrong they wont be billed"

  A CARD ON FILE OVERRULED THE DISPENSER. The screen sends a claim only when
  the pharmacist chose the medical aid at Finish - that part was always
  right. The server then had `elif patient.medical_aid_id: submit_claim(...)`,
  so choosing cash, card, mobile money or an account raised a claim anyway
  against a scheme nobody had picked, because the patient's record carried one
  from an earlier visit.

      "as long as the patient has medical aid you seem to go the claims routes
      instead of following what the user has selected"

  And the second caused the third thing reported - that a cash dispensing
  showed a medical-aid claim result. It showed one because a claim had been
  raised.

WHAT IS CHECKED

  1. nothing raises a claim off `patient.medical_aid_id` alone. The dispenser's
     choice arrives as `body.claim` and that is the only thing that may start
     one.
  2. a refused claim puts the stock back, and says so on the sale.
  3. every path that marks a sale paid bills the stock - the till, a split
     payment, a scheme settling in full, and a driver handing in.
  4. `stock_at_the_till` is the only place `stock_taken` is turned on, so the
     deduction can happen once and only once.
  5. a deferred claim does NOT put stock back: nobody has refused it and the
     patient has usually walked out with the medicine.
"""
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
APP = ROOT / "backend" / "app"
RX = APP / "routers" / "prescriptions_router.py"
POS = APP / "routers" / "pos_router.py"
DRIVER = APP / "services" / "driver_account.py"
SERVICE = APP / "services" / "stock_at_the_till.py"


def faults() -> list[str]:
    bad: list[str] = []
    for path in (RX, POS, DRIVER, SERVICE):
        if not path.exists():
            bad.append(f"`{path.name}` is gone.")
    if bad:
        return bad

    rx = RX.read_text(encoding="utf-8", errors="replace")
    pos = POS.read_text(encoding="utf-8", errors="replace")
    driver = DRIVER.read_text(encoding="utf-8", errors="replace")
    service = SERVICE.read_text(encoding="utf-8", errors="replace")

    # 1 -- a card on file is not an instruction.
    if re.search(r"elif[^\n]*patient\.medical_aid_id[^\n]*:\s*\n\s*try:\s*\n"
                 r"\s*claims_engine\.submit_claim", rx):
        bad.append(
            "A claim is raised because the patient has a card on file, not "
            "because the dispenser chose the medical aid. That overrules the "
            "person at the counter with a field from an earlier visit - and "
            "it is why a cash script came back showing a claim result.")

    # 2 -- a refusal puts it back.
    if "put_the_stock_back" not in rx:
        bad.append(
            "Nothing puts the shelf back when a funder refuses. The medicine "
            "came off when it was dispensed, and a refused claim is the case "
            "where the bag most often comes back.")
    if "stock_taken" not in service or "def put_the_stock_back" not in service:
        bad.append("`stock_at_the_till` no longer records what it put back.")
    # Real movements, never a balance edited in place.
    putter = re.search(r"def put_the_stock_back\([\s\S]*?\ndef ", service)
    if putter and "restore_allocations" not in putter.group(0):
        bad.append(
            "Stock is put back without writing a movement. A shelf that "
            "changes with no row behind it is where every stock "
            "investigation founders.")

    # 3 -- every billing takes it off.
    paid_lines = len(re.findall(r'sale\.status = "paid"', pos))
    billed = len(re.findall(r"bill_the_stock\(", pos))
    if billed < paid_lines:
        bad.append(
            f"The till marks a sale paid in {paid_lines} place(s) and bills "
            f"the stock in {billed}. A sale whose stock was held back and is "
            f"then settled through the path that was missed keeps medicine on "
            f"the shelf that has left the building.")
    if "bill_the_stock(" not in driver:
        bad.append(
            "A driver handing in what they collected does not bill the "
            "stock, so a delivered sale settles with its medicine still on "
            "the shelf.")

    # 4 -- one place turns it on.
    turns_on = [p.name for p, text in ((RX, rx), (POS, pos), (DRIVER, driver))
                if re.search(r"stock_taken\s*=\s*True", text)]
    if turns_on:
        bad.append(
            f"`stock_taken` is set to True outside the service, in "
            f"{', '.join(turns_on)}. One door, or the deduction happens twice "
            f"and the shelf is short by exactly one script.")

    # 5 -- a held claim is not a refused one.
    spec = re.search(r"REFUSED = \(([^)]*)\)", service)
    listed = {s.strip().strip('"\'')
              for s in (spec.group(1).split(",") if spec else []) if s.strip()}
    if listed != {"rejected"}:
        bad.append(
            f"What counts as a refusal is now {sorted(listed)}. A `deferred` "
            f"claim is one nobody has answered yet and the patient has "
            f"usually taken the medicine, so putting that stock back would "
            f"make the shelf claim to hold what is in somebody's bag.")
    return bad


def report(bad: list[str]) -> int:
    if not bad:
        print("ok   a refused claim does not eat the shelf, and a card on "
              "file does not raise a claim")
        return 0
    print(f"\nFAIL  {len(bad)} thing(s) wrong between the shelf and the money\n")
    for line in bad:
        print("  " + line)
    return 1


def plant() -> int:
    """Let a card on file raise a claim again - the quiet one of the two.

    Nothing looks broken: the script dispenses, a claim appears, the figures
    add up. The only sign is that the pharmacist's choice was ignored.
    """
    was = RX.read_text(encoding="utf-8", newline="")
    nl = "\r\n" if "\r\n" in was else "\n"
    anchor = "    # WHAT THE COUNTER WILL BE ASKED FOR, ROUNDED."
    if anchor not in was:
        print("PLANT could not find the place to put it back.")
        return 1
    bad = ("    elif patient is not None and patient.medical_aid_id:" + nl
           + "        try:" + nl
           + "            claims_engine.submit_claim(db, sale, patient)" + nl
           + "        except Exception:  # noqa: BLE001" + nl
           + "            pass" + nl + nl)
    broken = was.replace(anchor, bad + anchor, 1)
    try:
        RX.write_text(broken, encoding="utf-8", newline="")
        done = subprocess.run([sys.executable, "-E", str(__file__)],
                              capture_output=True, text=True, cwd=str(ROOT))
        if done.returncode == 0:
            print("PLANT NOT CAUGHT - a card on file raises a claim again")
            return 1
        print("plant caught:")
        for line in done.stdout.splitlines():
            if "card on file" in line:
                print("   " + line.strip()[:140])
                break
        return 0
    finally:
        RX.write_text(was, encoding="utf-8", newline="")


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report(faults()))
