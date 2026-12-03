"""A dispensing can be taken back after the dispenser has walked away from it.

WHAT WAS ASKED FOR, IN THE COUNTER'S OWN WORDS

    "we are having challenges with accessing the reverse button... I'm just
    thinking about creative ways or places that we can put it after the
    pharmacist has finished dispensing, and maybe they have moved on to
    another page... (because the dispense result page just disappears when
    they leave that page). I'm thinking that the reverse button should go
    into that toast, and of course it should be red... Remember, once the
    claim is reversed, or that dispenser is reversed, the toast should
    disappear. It should retire."

    "for a claim dispense it can be 'Reverse' for a cash payment/ or
    dispensary whtought medical aid it can be 'Non-Dispense'"

WHAT THIS FILE GUARDS

Four things, and each of them is a way the feature could ship looking right
and be useless:

  * The offer EXISTS on the chip, which is the only part of a dispensing that
    outlives the route change. Put it on the result bar and it is the button
    they already could not reach.

  * It does not CLOSE THE CHIP WHEN PRESSED. The press opens a dialog asking
    why; a dispenser who then cancels must still have the offer. A chip that
    vanished on the press takes the one reachable reverse button away from
    the person who hesitated.

  * The WORD MATCHES THE ACT. A bag with a funder behind it is reversed; a
    bag nobody was billed for has no claim to reverse and is withdrawn. One
    word for both means a dispenser presses Reverse on a cash sale and is
    told by the server that there is nothing to reverse.

  * IT RETIRES WHEN THE THING IS UNDONE, from whichever screen undid it. A
    chip still offering "Go to till" for a sale that has been withdrawn is an
    offer to collect money nobody owes.

HOW IT IS CHECKED

By reading the source, and by rewriting that source IN MEMORY to put each
fault back. A check that cannot be made to fail is not a check; every plant
below is the shape this file exists to forbid, and each one must take at
least one assertion down with it.

    python -E qa/a-reversal-outlives-the-page-it-was-done-on.py
    python -E qa/a-reversal-outlives-the-page-it-was-done-on.py --plant
"""
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SRC = ROOT / "frontend" / "src"

DOING = "components/Doing.tsx"
BACKER = "components/TakeItBack.tsx"
CONSOLE = "pages/Dispense.tsx"
ROOTED = "Staff.tsx"
CLAIM = "pages/ClaimDetail.tsx"
BAG = "pages/DispensingDetail.tsx"
HISTORY = "pages/DispensingHistory.tsx"
DIALOG = "components/NotDispensed.tsx"

FILES = [DOING, BACKER, CONSOLE, ROOTED, CLAIM, BAG, HISTORY, DIALOG]


def read() -> dict:
    return {rel: (SRC / rel).read_text(encoding="utf-8") for rel in FILES}


def block(text: str, opener: str) -> str:
    """The lines from `opener` to the end of the JSX expression it opens.

    Brace counting rather than a fixed line span, so adding a comment inside
    the button does not silently shrink what is being read.
    """
    at = text.find(opener)
    if at < 0:
        return ""
    depth = 0
    for i in range(at, len(text)):
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
            if depth == 0:
                return text[at:i + 1]
    return text[at:]


def checks(src: dict) -> list:
    """Every assertion, as (passed, sentence). Nothing here writes."""
    out = []
    doing = src[DOING]
    backer = src[BACKER]
    console = src[CONSOLE]

    # ---- 1. the chip can carry a second offer, and it is the red one
    red = block(doing, "{job.back && (")
    out.append((
        'className="doing-act is-danger"' in red and "job.back!.go()" in red,
        "the work chip draws a red second offer, and pressing it runs it",
    ))

    # ---- 2. and pressing it does not take the chip away
    out.append((
        bool(red) and "setJobs" not in red,
        "pressing the red one leaves the chip up, so a cancelled dialog does "
        "not cost the dispenser the offer",
    ))

    # ---- 3. an offer waits rather than expiring, the red one included
    out.append((
        "if (!next && !back) forget(job.id, 2600);" in doing,
        "a chip with a way back out of it waits instead of fading",
    ))

    # ---- 3b. but the corner does not fill up with them
    out.append((
        "const STANDING = 3;" in doing
        and 'j.state === "done" && (j.next || j.back)' in doing
        and "setJobs((all) => trim(" in doing,
        "standing offers are capped oldest-first, so thirty scripts before "
        "lunch do not stack thirty chips up the side of the screen",
    ))

    # ---- 4. the chip can be retired by name, from anywhere
    out.append((
        "retire: (about: string) => void;" in doing
        and "all.filter((j) => j.about !== about)" in doing,
        "a chip can be retired by what it is about, by a screen that has "
        "never heard of it",
    ))

    # ---- 5. the console's dispensing offers it, and carries the bag
    offer = block(console, "      back: (sale: any) => {")
    out.append((
        "takeItBack({" in offer and "saleId: sale.id" in offer,
        "the dispensing the console raises offers a way to take the bag back",
    ))
    out.append((
        "about: (sale: any) => bagName(sale?.id)," in console,
        "and names the bag, so undoing it elsewhere retires the chip",
    ))

    # ---- 6. the word matches the act
    said = re.search(r'label:\s*(\w+)\s*\?\s*"([^"]+)"\s*:\s*"([^"]+)"', offer)
    out.append((
        bool(said) and said.group(2) == "Reverse"
        and said.group(3) == "Non-Dispense",
        'a bag with a claim on it says "Reverse" and one without says '
        '"Non-Dispense"',
    ))
    out.append((
        bool(said) and said.group(1) == "claimed"
        and "const claimed: number | null = sale.claim?.id ?? null;" in offer,
        "and which word it is comes off the sale's own claim, not off how "
        "the dispenser said it would be paid",
    ))

    # ---- 7. the dialog is at the ROOT, which is the whole point
    out.append((
        "<TakeItBackHost />" in src[ROOTED]
        and "TakeItBackHost" not in console,
        "the dialog is mounted at the root and not on the console, because "
        "the console is what has unmounted by the time it is wanted",
    ))

    # ---- 8. nothing here decides whether a bag may come back
    out.append((
        "/api/dispensing/for-sale/" in backer
        and "/reverse`" in backer
        and "may_cancel" in backer,
        "whether a bag may come back is asked of the server, never worked "
        "out here",
    ))

    # ---- 9. every screen that undoes one retires the chip
    for rel, how in ((CONSOLE, "the console"),
                     (CLAIM, "the claim's own page"),
                     (BAG, "the dispensing's own page"),
                     (HISTORY, "the dispensing history"),
                     (BACKER, "the chip's own dialog")):
        out.append((
            "doing.retire(bagName(" in src[rel],
            f"a reversal from {how} retires the chip that offers it",
        ))

    # ---- 9a. and so does starting the next patient
    out.append((
        "if (doneSale?.id) doing.retire(bagName(doneSale.id));" in console
        and "if (lastSaleId) doing.retire(bagName(lastSaleId));" in console,
        "pressing New script retires the offer, because it belongs to the "
        "patient who has just left and the next press of it would be a "
        "reversal nobody meant",
    ))

    # ---- 9b. and the withdrawal dialog says WHICH bag came back, rather
    #          than leaving each caller to work it out again
    out.append((
        "onDone: (said: string, saleId: number) => void;" in src[DIALOG]
        and "onDone(res.said, plan?.sale_id ?? 0);" in src[DIALOG],
        "the withdrawal dialog names the sale it withdrew, so no caller has "
        "to work out which bag it was",
    ))

    # ---- 10. the console retires on BOTH of its ways out, and on the claim
    out.append((
        console.count("doing.retire(bagName(") >= 3,
        "the console retires it whichever of its three ways back out was "
        "taken - the claim reversal, the void and the withdrawal",
    ))

    # ---- 11. one spelling of a chip's name
    out.append((
        'return saleId ? `sale:${saleId}` : "";' in backer
        and all('`sale:${' not in src[rel] for rel in FILES if rel != BACKER),
        "a chip's name is spelled in one place, so the screen that retires "
        "it and the screen that raised it cannot disagree",
    ))

    return out


PLANTS = [
    ("the red offer is simply not drawn",
     DOING, "{job.back && (", "{false && ("),
    ("pressing the red one closes the chip, so a cancelled dialog loses it",
     DOING, "onClick={() => job.back!.go()}",
     "onClick={() => { setJobs((all) => all.filter((j) => j.id !== job.id));"
     " job.back!.go(); }}"),
    ("a chip with a way back out fades on a timer like any other",
     DOING, "if (!next && !back) forget(job.id, 2600);",
     "if (!next) forget(job.id, 2600);"),
    ("one word for both acts, so a cash bag offers to reverse a claim "
     "nobody raised",
     CONSOLE, 'label: claimed ? "Reverse" : "Non-Dispense",',
     'label: "Reverse",'),
    ("the dialog is hung on the console, which is what has unmounted",
     ROOTED, "<TakeItBackHost />", ""),
    ("the claim's own page reverses and leaves the chip offering to do it "
     "again",
     CLAIM, "doing.retire(bagName(d.sale_id));", ""),
    ("the landing branch forgets to trim, so the corner fills with offers",
     DOING, "setJobs((all) => trim(all.map((j) => (",
     "setJobs((all) => (all.map((j) => ("),
    ("New script leaves the last patient's offer standing over the next "
     "patient's script",
     CONSOLE, "if (doneSale?.id) doing.retire(bagName(doneSale.id));", ""),
    ("the withdrawal dialog does not say which bag it withdrew",
     DIALOG, "onDone(res.said, plan?.sale_id ?? 0);", "onDone(res.said, 0);"),
    ("the chip is named one way here and another way there",
     BACKER, 'return saleId ? `sale:${saleId}` : "";',
     'return saleId ? `bag:${saleId}` : "";'),
]


def main() -> int:
    src = read()
    missing = [rel for rel in FILES if not src[rel].strip()]
    if missing:
        print(f"FAIL  these files are empty or unreadable: {missing}")
        return 1

    results = checks(src)
    for ok, said in results:
        print(f"  {'ok  ' if ok else 'FAIL'}  {said}")
    bad = [s for ok, s in results if not ok]
    print(f"\n{len(results) - len(bad)}/{len(results)} checks pass")

    if "--plant" not in sys.argv:
        return 1 if bad else 0
    if bad:
        print("\nNot planting: the honest run already fails.")
        return 1

    print("\n--plant: putting each fault back, in memory, one at a time")
    caught = 0
    for said, rel, old, new in PLANTS:
        hurt = dict(src)
        if old not in hurt[rel]:
            print(f"  PLANT NOT APPLIED  {said}")
            print(f"                     nothing in {rel} matched {old[:48]!r}")
            continue
        hurt[rel] = hurt[rel].replace(old, new, 1)
        fell = [s for ok, s in checks(hurt) if not ok]
        if fell:
            caught += 1
            print(f"  caught   {said}")
            print(f"           by: {fell[0]}")
        else:
            print(f"  ESCAPED  {said}")
    print(f"\n{caught}/{len(PLANTS)} plants caught")
    return 0 if caught == len(PLANTS) else 1


if __name__ == "__main__":
    raise SystemExit(main())
