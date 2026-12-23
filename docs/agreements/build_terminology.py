"""The non-glitch terminology agreement, on RX5000 letterhead.

Built through `build_pack`'s own machinery rather than a second renderer,
so it carries the same letterhead, type scale, heading spacing and footer
as the twenty-four onboarding documents. A document that looks nearly like
the others is worse than one that looks nothing like them.

    python -E build_terminology.py
"""
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "onboarding"))

import build_pack                                             # noqa: E402

OUT = pathlib.Path(r"C:\Users\PC\Downloads") / "RX5000 - Non-glitch terminology agreement.pdf"

#: The parties are left as fields rather than filled in. This is signed by
#: two people and only one of them is known here.
BLOCKS = [
    # NO MARKUP IN THESE STRINGS. `clean()` escapes < and > -
    # correctly, since most of the pack comes out of a Word
    # document where an angle bracket is just a character - so a
    #  renders as the four characters . The first build of
    # this page printed "Between: RX5000" on the letterhead.
    ("p", "Between: RX5000 and [PARTNER'S NAME]"),
    ("p", "Effective date: [DATE]"),

    ("h2", "1. Purpose"),
    ("p", "The parties acknowledge that the word \u201cglitches\u201d "
          "has been identified as an undesirable term in the business "
          "environment, and agree to eliminate its use in all professional "
          "communications, discussions, meetings and operational "
          "activities."),

    ("h2", "2. Prohibited terminology"),
    ("p", "The Partner hereby undertakes not to use the word "
          "\u201cglitches\u201d, in singular or plural form, when "
          "describing software behaviour, technical issues, system errors, "
          "bugs or unexpected system outcomes."),

    ("h2", "3. Approved alternatives"),
    ("p", "Where applicable, the following terminology shall be used "
          "instead:"),
    ("bullets", [
        "Software defects",
        "Technical issues",
        "System inconsistencies",
        "Unexpected behaviour",
        "Functional discrepancies",
        "Items requiring investigation",
        "Bugs, subject to context",
    ]),

    ("h2", "4. Breach of agreement"),
    ("p", "Any unauthorised use of the prohibited terminology shall "
          "constitute a breach of this agreement. The offending party shall "
          "be required to:"),
    ("numbers", [
        "Immediately acknowledge the breach.",
        "Withdraw the offending terminology.",
        "Restate the sentence using approved technical terminology.",
        "Pay a penalty of one (1) coffee to the other party.",
    ]),

    ("h2", "5. Scope"),
    ("p", "This agreement applies to verbal conversations, WhatsApp "
          "messages, emails, meetings, presentations and all other "
          "business-related communications."),

    ("h2", "6. Duration"),
    ("p", "This agreement shall remain in force indefinitely unless "
          "mutually terminated in writing by both parties."),

    ("h2", "7. Mutual understanding"),
    ("p", "Both parties acknowledge that this agreement is entered into "
          "voluntarily, in good faith, and with the shared objective of "
          "maintaining professional technical vocabulary and preserving the "
          "sanity of everyone involved."),

    ("sign", ["Partner", "Simbarashe Mutombe \u2014 Director, RX5000",
              "Witness"]),
]


def main() -> int:
    build_pack.build(
        OUT, number="", title="Non-glitch terminology agreement",
        kind="AGREEMENT", blocks=BLOCKS,
        subtitle="Between RX5000 and the Partner named below",
        footer="RX5000 \u2014 non-glitch terminology agreement")
    print(f"  written: {OUT}")
    print(f"  {OUT.stat().st_size // 1024} KB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
