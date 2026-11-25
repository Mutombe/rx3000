# -*- coding: utf-8 -*-
"""A payment logo sits on the key that chooses it, not on the category above.

WHAT WAS REPORTED, FROM A COUNTER

"Make sure that the logos are placed in their respective places, not the top
categories. eg Innbucks is supposed to be positioned where innbucks is, not
being positioned at the top."

In the till's awaiting-payment modal the first question is "How is the patient
paying?" - Cash, Card, Mobile money - and the wallet is the question after it.
All three wallet marks were drawn together on the MOBILE MONEY key. So the
InnBucks logo sat at the top of the panel, as far from the InnBucks button as
the panel is tall, and the InnBucks button itself was a bare word.

WHY THAT IS A FAULT AND NOT A STYLE

`paymentLogos.ts` says what a logo is for: a cashier does not look for "the
card one", they look for the mark printed on the thing in the customer's hand.
A mark can only answer that where the thing is being chosen. On the category
it answers a question nobody asked - the cashier has already decided it is
mobile money - and it is absent from the moment they do have to choose.

WHAT THIS HOLDS

  1. mobile money does NOT carry its wallets' marks on the category key
  2. each wallet's own key does, keyed by wallet id
  3. the mark is the key's FACE, with the name as its `alt` - these are
     wordmarks, and drawn beside the label every key said its name twice
  4. where a card network is named, it carries its mark too
  5. `Choice` and `Select` both draw a mark, so moving a list between them
     does not silently drop it

CARD IS DELIBERATELY STILL ON ITS CATEGORY, and that is not an oversight. The
card network is part of the slip details, which are folded away and optional
and off the critical path, so there is no step where a network is chosen in
the ordinary course of taking a card payment. "Which cards do you take" has
nowhere else to be answered. Where a network IS named, inside those details,
rule 4 puts its mark on it.

VERIFIED IN THE BROWSER, not only here: driven through the real modal on
INV261100006, the Mobile money key carries 0 logos, each of the three wallet
keys carries its own at 16px, inside the key, and the keys are 32px - the one
control height the rest of the product holds to.

    python -E qa/a-mark-sits-where-its-thing-is-chosen.py
    python -E qa/a-mark-sits-where-its-thing-is-chosen.py --plant
"""
import os
import re
import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "frontend" / "src"
LOGOS = SRC / "paymentLogos.ts"
TENDERS = SRC / "components" / "Tenders.tsx"
CHOICE = SRC / "components" / "Choice.tsx"
SELECT = SRC / "components" / "Select.tsx"

findings: list[str] = []


def report(ok: bool, said: str) -> None:
    print(f"  {'ok  ' if ok else 'FAIL'}  {said}")
    if not ok:
        findings.append(said)


def sweep() -> None:
    print("A mark sits where its thing is chosen")
    logos = LOGOS.read_text(encoding="utf-8", errors="replace")
    tenders = TENDERS.read_text(encoding="utf-8", errors="replace")
    choice = CHOICE.read_text(encoding="utf-8", errors="replace")
    select = SELECT.read_text(encoding="utf-8", errors="replace")

    # ---- 1. the category does not wear its members' marks ---------------
    table = re.search(r"export const METHOD_LOGOS[^=]*=\s*\{(.*?)\n\};",
                      logos, re.S)
    body = table.group(1) if table else ""
    report(table is not None, "METHOD_LOGOS can be read")
    report("mobile_money" not in body,
           "mobile money does not carry its wallets' marks on the category "
           "key - the wallet is the next question, and that is where they go")
    report("card:" in body,
           "card keeps its marks, which is deliberate: no network is chosen "
           "on the critical path, so there is nowhere else to answer it")

    # ---- 2. each wallet's own key carries its own -----------------------
    wallets = re.search(r"export const WALLET_LOGO[^=]*=\s*\{(.*?)\n\};",
                        logos, re.S)
    ids = re.findall(r"^\s*(\w+):", wallets.group(1), re.M) if wallets else []
    report(len(ids) >= 3, f"the wallets with a mark on file are {ids}")
    report("mark: WALLET_LOGO[w.id]" in tenders,
           "the wallet picker hands each option its own wallet's mark, by id")

    # ---- 3. the mark is the key's face, and names itself ----------------
    #
    # Beside the label these said their own name twice - every one of these
    # marks is a wordmark - so the mark stands in for the label and the name
    # moves into `alt`, where a screen reader reads it and a failed image
    # still draws it.
    face = re.search(r"\{o\.mark \? \(.*?<img src=\{o\.mark\.src\} "
                     r"alt=\{o\.mark\.name \|\| o\.label\} />", choice, re.S)
    report(face is not None,
           "on a key the mark stands in for the label, carrying the name as "
           "its alt so the key can never come up blank or unreadable")
    report('alt=""' not in choice,
           "and no key draws a mark with no accessible name at all")

    # ---- 4. a named card network carries its mark -----------------------
    report("mark: cardLogo(c)" in tenders,
           "a card network named in the slip details carries its own mark")
    report("cardLogo" in logos and "CARD_LOGO" in logos,
           "and the marks are looked up in one place, by network name")

    # ---- 5. both controls can draw one ----------------------------------
    #
    # `Choice` hands a long list straight to `Select`. A mark the one drew
    # and the other dropped would vanish the day a fourth wallet is added.
    report("mark?:" in choice and "mark?:" in select,
           "both the key row and the dropdown accept a mark, so a list that "
           "outgrows one and moves to the other keeps its marks")
    report("sel-option-mark" in select,
           "the dropdown draws it beside the option")
    report("sel-value-mark" in select,
           "and keeps it on the closed field once one is chosen")

    # ---- 6. big enough on a key to actually be read ---------------------
    #
    # A mark that stands in for a word has to be legible, or the key is a
    # coloured dot. The size is not a taste question and it was already
    # answered in this stylesheet, above `.mm-wallet-logo`: Omari's file is
    # nearly square, so at the 16px a method row uses, its wordmark is a few
    # pixels tall. That picker draws these same three files at 24px.
    #
    # 16px was tried here anyway and looked exactly as that comment said it
    # would. 24px in a 2px chip is 28px, inside the 32px control height, so
    # legibility costs no room.
    sheet = (SRC / "styles.css").read_text(encoding="utf-8", errors="replace")
    key_mark = re.search(r"\.choice-mark img \{([^}]*)\}", sheet)
    report(key_mark is not None and "height: 24px" in key_mark.group(1),
           "a mark standing in for a word is 24px, the size the other wallet "
           "picker proved these same files need")


PLANTS = [
    (LOGOS,
     "export const METHOD_LOGOS: Record<string, PaymentLogo[]> = {\n  card: [",
     "export const METHOD_LOGOS: Record<string, PaymentLogo[]> = {\n"
     "  mobile_money: [{ src: innbucks, name: \"InnBucks\" }],\n  card: [",
     "the wallet marks go back onto the Mobile money category key"),
    (TENDERS,
     "value: w.id, label: w.name, mark: WALLET_LOGO[w.id],",
     "value: w.id, label: w.name,",
     "the wallet keys lose their marks and become bare words again"),
    (CHOICE,
     "alt={o.mark.name || o.label}",
     'alt=""',
     "a key becomes a logo with no name, unreadable aloud and blank if the "
     "image fails"),
    (TENDERS,
     "value: c, label: c, mark: cardLogo(c),",
     "value: c, label: c,",
     "a named card network stops carrying its own mark"),
    (SELECT,
     'className="sel-value-mark"',
     'className="sel-value-gone"',
     "the chosen option's mark leaves the closed field"),
    (SRC / "styles.css",
     ".choice-mark img {\n  display: block; height: 24px;",
     ".choice-mark img {\n  display: block; height: 16px;",
     "a key's mark shrinks to the size that made Omari a coloured dot"),
]


def plant() -> int:
    bad = 0
    for path, anchor, broken, says in PLANTS:
        original = path.read_bytes()
        text = original.decode("utf-8").replace("\r\n", "\n")
        if text.count(anchor) != 1:
            print(f"  PLANT  {says}: the source has moved, cannot plant")
            bad += 1
            continue
        path.write_text(text.replace(anchor, broken, 1), encoding="utf-8")
        try:
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            done = subprocess.run(
                [sys.executable, "-E", str(Path(__file__).resolve())],
                capture_output=True, text=True, env=env, cwd=str(ROOT))
            caught = done.returncode != 0
        finally:
            path.write_bytes(original)
        print(f"  {'bites ' if caught else 'MISSED'}  {says}")
        if not caught:
            bad += 1
    return bad


if __name__ == "__main__":
    if "--plant" in sys.argv:
        print("Planting each fault and checking the guard bites")
        raise SystemExit(1 if plant() else 0)
    sweep()
    if findings:
        print(f"\n{len(findings)} finding(s)")
        raise SystemExit(1)
    print("\nclean")
