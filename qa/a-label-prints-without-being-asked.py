"""A dispensing label is never a question put to somebody at a counter.

WHAT HAPPENED.

Printing straight to the roll was built, and worked, and almost nobody ever
saw it. Three screens asked `labelsGoStraightToRoll()` before printing, which
read the SETTING: the printer somebody had chosen under This till, Printers.
On a fresh install nobody has chosen one, so the answer was no, and the answer
stayed no until somebody went looking for a settings screen they had no reason
to know about.

What happened instead was that every script dispensed opened a Windows print
dialog, in front of a patient, with a queue behind them, for every item on
every script. The shell could print without a dialog the whole time.

The fix is not a better setting. It is that the machine already knows: Windows
names a label printer after its driver and the driver names the make, so a
roll announces itself, and where it does not the printer the DIALOG would have
pre-selected is the Windows default, which the shell can be asked for.

WHAT THIS CHECKS.

Three rules, each of which is a way the fault came back.

  1. One route. Nothing outside `labelRun.ts` sends a label to a printer:
     not `printLabelsDirect`, not `printLabelsOnAgent`, and not `printLabels`,
     the browser dialog. A screen decides WHEN to print and what to say
     afterwards; it has no opinion about how a label reaches paper. Two routes
     is how a reprint screen came to tell a pharmacy it had printed labels
     that a Zebra had accepted and thrown away.

  2. Nothing asks the setting. The question "will this print without a dialog"
     may not be answered from stored settings, because that is the fault
     itself. `labelRun.labelRoute` answers it by asking the machine.

  3. Every command the shell defines is registered. `default_printer` is
     reached over the bridge by name; a command defined in Rust and left out
     of `generate_handler!` compiles, ships, and throws at the till the first
     time a label is printed. The caller swallows that failure on purpose, so
     the only thing that would report it is this.

Run by exit code. Nought is a pass.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "frontend" / "src"
SHELL = ROOT / "desktop" / "src-tauri" / "src"

#: The one module allowed to send a label anywhere.
ROUTER = "labelRun.ts"

#: And the one screen allowed to go round it.
#:
#: "Print a test label" exists to prove THIS printer, loaded with THIS paper,
#: before anything real is dispensed on it. It is the one place where the
#: question is the printer rather than the label, so falling through to a
#: device agent or a browser dialog would answer a question nobody asked.
ALSO = {"PrinterRoutes.tsx"}

#: Where each of these is defined, and so allowed to name itself.
#:
#: The receipt is here for the same reason the label is. The till asked the
#: shell, then the agent, then the dialog; the dispensary's script path asked
#: the shell and gave up to the dialog; and the dispensary's COUNTER path
#: asked nothing at all, so a pharmacy with a receipt roll got a Windows print
#: dialog every time somebody bought a packet of paracetamol.
DEFINED_IN = {
    "printLabelsDirect": "shellPrinter.ts",
    "printLabelsOnAgent": "deviceAgent.ts",
    "printLabels": "print.ts",
    "printReceiptDirect": "shellPrinter.ts",
    "printReceiptOnAgent": "deviceAgent.ts",
    "printReceipt": "print.ts",
}

#: Reading a setting to decide whether printing will work. The name is gone
#: from the codebase and must not come back, under this name or by hand.
#:
#: Only a BOOLEAN reading is a fault. `chosenPrinter()` as the starting value
#: of the settings dropdown is the setting being displayed, which is the one
#: thing it is for; the fault is treating its emptiness as "this till cannot
#: print".
ASKS_THE_SETTING = re.compile(
    r"labelsGoStraightToRoll"
    r"|(?:Boolean\(\s*)?chosenPrinter\(\)\s*(?:\?|&&|\|\||\)\s*\?)"
    r"|!\s*chosenPrinter\(\)"
)


def frontend_files():
    for pattern in ("*.ts", "*.tsx"):
        for path in sorted(SRC.rglob(pattern)):
            if "node_modules" in path.parts:
                continue
            yield path


def one_route() -> list:
    """Nobody but the router prints a label."""
    faults = []
    for path in frontend_files():
        if path.name == ROUTER or path.name in ALSO:
            continue
        text = path.read_text(encoding="utf-8")
        # Comments are where the history of this fault is written down, and a
        # guard that cannot tell a warning from a call makes the comment
        # unwritable. Lines that are comments are skipped.
        for number, line in enumerate(text.splitlines(), start=1):
            bare = line.strip()
            if bare.startswith(("*", "//", "/*")):
                continue
            for name, home in DEFINED_IN.items():
                if path.name == home:
                    continue
                # `printLabels(` also matches the start of `printLabelsDirect(`,
                # and `printReceipt(` matches both of its longer cousins, so
                # the two bare names are required not to be a prefix match.
                if not re.search(rf"\b{name}\s*\(", line):
                    continue
                if name in ("printLabels", "printReceipt") and re.search(
                        rf"\b{name}(Direct|OnAgent)\s*\(", line):
                    continue
                faults.append((path, number, name, bare))
    return faults


#: The same fault with a different name on it.
#:
#: `goesStraightToPrinter` reads `printerFor`, which can only return what this
#: till has already worked out - a variable held in memory, empty until
#: adoption has run and emptied again by `forgetPrinters` every time the
#: Printers screen is opened. Deciding WHETHER TO PRINT on that answer is how
#: "No printer is set for the dispensing label on this till" was reported from
#: a counter with the printer named on the screen above it.
#:
#: Displaying it is fine and is why the function still exists: a line of help
#: text that says "Print dialog" instead of a printer name is a cosmetic lie
#: for a few hundred milliseconds. A job that is not sent is a label that never
#: comes off the roll. So the ban is on the deciding form only - an `if`,
#: or a `&&` guarding a call - and not on a ternary that produces a string.
DECIDES_ON_MEMORY = re.compile(
    r"if\s*\(\s*!?\s*(?:await\s+)?(?:roll\.)?goesStraightToPrinter\s*\("
    r"|(?:roll\.)?goesStraightToPrinter\s*\([^)]*\)\s*&&"
)


def nothing_decides_on_memory() -> list:
    """Nothing decides whether to print by reading what is already known."""
    faults = []
    for path in frontend_files():
        if path.name == "shellPrinter.ts":
            continue
        text = path.read_text(encoding="utf-8")
        for number, line in enumerate(text.splitlines(), start=1):
            bare = line.strip()
            if bare.startswith(("*", "//", "/*")):
                continue
            if DECIDES_ON_MEMORY.search(line):
                faults.append((path, number, bare))
    return faults


def nothing_asks_the_setting() -> list:
    faults = []
    for path in frontend_files():
        if path.name == "shellPrinter.ts":
            continue
        text = path.read_text(encoding="utf-8")
        for number, line in enumerate(text.splitlines(), start=1):
            bare = line.strip()
            if bare.startswith(("*", "//", "/*")):
                continue
            if ASKS_THE_SETTING.search(line):
                faults.append((path, number, bare))
    return faults


def every_command_is_registered() -> list:
    """A Rust command the bridge cannot reach is a button that throws."""
    if not SHELL.exists():
        return []
    defined = {}
    for path in sorted(SHELL.rglob("*.rs")):
        text = path.read_text(encoding="utf-8")
        for match in re.finditer(
                r"#\[tauri::command\]\s*(?:pub\s+)?fn\s+(\w+)", text):
            defined[match.group(1)] = path

    main = SHELL / "main.rs"
    if not main.exists():
        return []
    handlers = main.read_text(encoding="utf-8")
    listed = re.search(r"generate_handler!\[(.*?)\]", handlers, re.S)
    registered = set(re.findall(r"(\w+)\s*,", listed.group(1))) if listed else set()

    return [(path, name) for name, path in sorted(defined.items())
            if name not in registered]


def main() -> int:
    bad_route = one_route()
    bad_setting = nothing_asks_the_setting()
    bad_memory = nothing_decides_on_memory()
    unregistered = every_command_is_registered()

    if not bad_route and not bad_setting and not bad_memory and not unregistered:
        print("A label takes one route, nothing asks a setting or a cached "
              "reading\nwhether printing works, and every command the shell "
              "defines can be reached.")
        return 0

    if bad_route:
        print("\nA screen is sending labels to a printer itself.\n")
        for path, number, name, line in bad_route:
            print(f"    {path.relative_to(ROOT).as_posix()}:{number}  {name}")
            print(f"      {line[:120]}")
        print("\n  Call labelRun.sendLabels, or labelRun.sendReceipt. Those "
              "decide between\n  the shell, the device agent and the dialog, "
              "fall through when one of them\n  refuses, and write the reprint "
              "down.")

    if bad_setting:
        print("\nSomething is asking a stored setting whether printing will "
              "work.\n")
        for path, number, line in bad_setting:
            print(f"    {path.relative_to(ROOT).as_posix()}:{number}")
            print(f"      {line[:120]}")
        print("\n  A till where nobody has opened the settings screen still "
              "has a printer\n  plugged into it. Ask labelRun.labelRoute, "
              "which asks the machine.")

    if bad_memory:
        print("\nSomething is deciding whether to print on a cached reading.\n")
        for path, number, line in bad_memory:
            print(f"    {path.relative_to(ROOT).as_posix()}:{number}")
            print(f"      {line[:120]}")
        print("\n  `goesStraightToPrinter` answers from memory, which is empty "
              "until this\n  till has asked Windows and is emptied again every "
              "time the Printers\n  screen is opened. Await "
              "`roll.willPrintDirectly(kind)`, which asks.\n  Displaying its "
              "answer is fine; deciding on it is not.")

    if unregistered:
        print("\nThe shell defines a command the front end cannot reach.\n")
        for path, name in unregistered:
            print(f"    {path.relative_to(ROOT).as_posix()}  {name}")
        print("\n  Add it to generate_handler! in main.rs. Until then the "
              "call throws at\n  the till, and the caller swallows that on "
              "purpose.")

    return 1


if __name__ == "__main__":
    sys.exit(main())
