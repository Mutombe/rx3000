"""Clear the linking window no funder ever approved.

    python -E tools/no_funder_approved_a_linking_rule.py <database-url>
    python -E tools/no_funder_approved_a_linking_rule.py <database-url> --apply

WHAT THIS IS FOR

NH263's 6.3.3 lets a claim go with no biometric object at all "if the funder
has approved the 12/24/36 Hour Linking Rule", in which case it links to a
verification received inside that window. The approval is paperwork this
product cannot see, so `Funder.linking_hours` records it per funder rather
than assuming it - and `biometric_mode` says as much in its own comment: "a
funder recorded as having no approved rule does not link at all."

The column defaulted to 24 and nothing has ever written to it. So every
active route recorded an approval that nobody has given, which is the
assumption the column exists to avoid, and the default quietly won.

First Mutual then proved it wrong in their own words. CLM261000058 went up
forty-six seconds after a verification they had themselves answered
"Biometric matched to beneficiary" (code 130, 17:34:10 on 26 October 2026),
and came back NX1233: "Claim has no biometric data, no authorisation, and no
matching biometric verification on record." Their platform does not link,
whatever their document allows a funder to approve.

Being wrong this way round costs a print taken again at the counter. Being
wrong the other way costs a refused claim on medicine that has already gone
out of the door, found weeks later.

WHY A TOOL AND NOT A MIGRATION

A migration runs at every boot. "24 because nobody set it" and "24 because a
funder approved the middle window" are the same integer, so a statement that
repeats would wipe the first approval anybody ever records. This runs once,
says what it changed, and is not wired into start-up. `migrate.py` carries
the same note beside the column.

WHAT IT LEAVES ALONE

A 12 or a 36 could only have been typed by a person, so it stays. Only 24 is
touched, because only 24 can be the old default - and once this has run, a 24
in that column means somebody meant it.
"""
from __future__ import annotations

import sys

from sqlalchemy import create_engine, text

#: The old column default, and the only value this clears.
WAS_THE_DEFAULT = 24


def main(url: str, apply: bool) -> int:
    # `future=True` so the connection behaves the same way the application's
    # does; no pooling worth the name is needed for one statement.
    engine = create_engine(url, future=True)
    with engine.begin() as conn:
        rows = conn.execute(text(
            "SELECT funder_id, name, linking_hours, active FROM funders "
            "ORDER BY name")).fetchall()
        if not rows:
            print("No funders on this database; nothing to do.")
            return 0

        standing: dict[object, int] = {}
        for row in rows:
            standing[row.linking_hours] = standing.get(row.linking_hours, 0) + 1
        print(f"{len(rows)} funder route(s), by recorded linking window:")
        for hours in sorted(standing, key=lambda h: (h is None, h)):
            said = ("nothing recorded" if hours is None
                    else "no linking" if hours == 0
                    else f"{hours} hours")
            print(f"   {standing[hours]:>4}  {said}")

        due = [r for r in rows if r.linking_hours == WAS_THE_DEFAULT]
        kept = [r for r in rows
                if r.linking_hours not in (None, 0, WAS_THE_DEFAULT)]
        for row in kept:
            print(f"  left alone: {row.name} at {row.linking_hours} hours, "
                  f"which nobody could have typed by accident")
        if not due:
            print("\nNothing is at the old default. Nothing to change.")
            return 0

        if not apply:
            print(f"\nWould clear {len(due)} route(s) from {WAS_THE_DEFAULT} "
                  f"to 0, so a verification no longer stands in for a print "
                  f"at any of them.")
            print("Run again with --apply to do it.")
            return 0

        changed = conn.execute(text(
            "UPDATE funders SET linking_hours = 0 WHERE linking_hours = :was"),
            {"was": WAS_THE_DEFAULT}).rowcount or 0
        print(f"\nCleared {changed} route(s). Every funder now links for "
              f"nought hours until somebody records that it may.")
        print("A dispensing inside a day of a verification will ask for the "
              "print again, which is what their platform answers as though "
              "it had.")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = [a for a in sys.argv[1:] if a != "--apply"]
    if len(args) != 1:
        print(__doc__)
        sys.exit(2)
    sys.exit(main(args[0], "--apply" in sys.argv[1:]))
