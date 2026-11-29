"""Does an exported report actually carry a chart, or only a table? READ ONLY.

`report_charts.pick` chooses a chart from a report's own column kinds, so no
report declares one and almost all of them could have one. "Could" is not
"does": pick returns nothing when there are no rows, no measure, or nothing
honest to draw, and the only way to know which reports come out as a wall of
figures is to run them against real data and look.

Run:  python -E backend/scripts/report_shape.py [--live] [--limit N]
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent.parent))

if "--live" in sys.argv:
    from dotenv import load_dotenv
    load_dotenv(HERE.parent.parent / ".env")
    live = os.environ.get("SEED_TARGET_URL", "")
    if not live:
        raise SystemExit("SEED_TARGET_URL is not set.")
    os.environ["DATABASE_URL"] = live

from app import tenancy                                       # noqa: E402
from app.database import job_session                          # noqa: E402
from app.models import Pharmacy                               # noqa: E402
from app.services import report_charts                        # noqa: E402
from app.services.reports import engine                       # noqa: E402


def main() -> int:
    limit = 0
    if "--limit" in sys.argv:
        limit = int(sys.argv[sys.argv.index("--limit") + 1])

    db = job_session()
    with tenancy.unscoped():
        shops = db.query(Pharmacy).all()
        # The busiest shop, because an empty one proves nothing either way.
        shop = max(shops, key=lambda p: p.id) if shops else None
        if not shop:
            raise SystemExit("no pharmacy in this database")
    if not shop:
        return 1
    tenancy.set_current_pharmacy(shop.id)
    print(f"against {shop.name}\n")

    charted, tabled, empty, broke = [], [], [], []
    keys = sorted(engine.REGISTRY)
    if limit:
        keys = keys[:limit]
    for key in keys:
        report = engine.REGISTRY[key]
        try:
            _r, _params, rows = engine._all_rows(db, key, {})
        except Exception as exc:                            # noqa: BLE001
            broke.append((key, f"{type(exc).__name__}: {exc}"[:90]))
            continue
        if not rows:
            empty.append(key)
            continue
        try:
            picked = report_charts.pick(report, rows, noun="report")
        except Exception as exc:                            # noqa: BLE001
            broke.append((key, f"chart: {type(exc).__name__}: {exc}"[:90]))
            continue
        drew = bool(getattr(picked, "bars", None)
                    or getattr(picked, "parts", None))
        (charted if drew else tabled).append(key)

    ran = len(charted) + len(tabled)
    print(f"{ran} report(s) returned rows")
    print(f"  with a chart:  {len(charted)}")
    print(f"  table only:    {len(tabled)}")
    print(f"  no rows here:  {len(empty)}")
    print(f"  errored:       {len(broke)}")
    if tabled:
        print("\nTABLE ONLY - these export as a wall of figures:")
        for key in tabled:
            print(f"  {key}")
    if broke:
        print("\nERRORED:")
        for key, why in broke[:12]:
            print(f"  {key}: {why}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
