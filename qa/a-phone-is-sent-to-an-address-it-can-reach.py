"""The pairing link's address is resolved narrowest first.

    python qa/a-phone-is-sent-to-an-address-it-can-reach.py

WHY THIS ONE FUNCTION IS WORTH A GUARD

`scanner_link.address` decides where a phone goes when somebody points a
camera at a counter. Every way of getting it wrong fails the same way, which
is the worst way: the symbol draws, the camera reads it, the phone opens
something, and nothing happens. There is no error anywhere — not on the
counter, not on the handset, not in the server log — because the request that
would have failed was never made to this deployment at all.

THE THREE ANSWERS, AND WHY THERE ARE THREE

  1. `scanner.base_url` on the pharmacy, for a shop running RX5000 on its own
     machine, whose phones must reach it by its address on the LAN.
  2. `SCANNER_BASE_URL` in the deployment's environment, which is how the
     hosted product sends every tenant to the small page on the marketing
     site rather than the application's whole bundle.
  3. Derived from `portal.base_url`, the one public web address a pharmacy
     already keeps correct, so the feature works with nothing configured.

The order is the whole design and it is the thing that breaks silently. If the
environment ever won over the pharmacy's own setting, a shop on a private
network would have its phones sent to rx5000.com — a page that talks to the
hosted API, about codes that exist only inside their building.

WHAT ELSE IS CHECKED

That the trailing slash is left exactly as it was typed. `rx5000.com/scanner/`
reads its own directory index; `rx5000.com/scanner` is a 301 that some
handsets hold a poisoned permanent cache entry for. The reasoning is in
`ScannerChip.tsx`, it cost a day, and a `.rstrip("/")` in the wrong place
would quietly undo it with every check above still passing.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

try:
    from app.config import settings
    from app.database import SessionLocal
    from app.services import config as config_svc
    from app.services import scanner_link
except Exception as e:                                  # pragma: no cover
    print(f"cannot run: the backend would not import ({e})")
    sys.exit(2)

failures: list[str] = []


def check(ok: bool, said: str) -> None:
    print(f"  {'ok  ' if ok else 'FAIL'} {said}")
    if not ok:
        failures.append(said)


HOSTED = "https://rx5000.com/scanner/"
ON_THE_LAN = "http://192.168.1.14:5180/scanner"

db = SessionLocal()
was_env = settings.SCANNER_BASE_URL
# WRITTEN AND PUT BACK, because this is a real session against a real
# database. `scanner.base_url` is almost always absent and must be absent
# again afterwards: left behind, it would send this machine's own phones
# somewhere invented for the rest of the day.
had_row = config_svc.text(db, "scanner.base_url", "")
had_portal = config_svc.text(db, "portal.base_url", "")

try:
    print("\n  with nothing configured at all\n")
    settings.SCANNER_BASE_URL = ""
    if had_row:
        config_svc.put(db, "scanner.base_url", "")
        db.commit()
    config_svc.put(db, "portal.base_url", "https://books.example.co.zw")
    db.commit()

    plain = scanner_link.address(db, "A2C4EF")
    check(plain == "https://books.example.co.zw/scanner?pair=A2C4EF",
          f"the address is derived from the public web address ({plain})")

    print("\n  with the deployment pointed at the marketing site\n")
    settings.SCANNER_BASE_URL = HOSTED
    hosted = scanner_link.address(db, "A2C4EF")
    check(hosted == f"{HOSTED}?pair=A2C4EF",
          f"the environment is used ({hosted})")
    check("/scanner/?" in hosted,
          "the trailing slash survives, which is the one that every phone "
          "reads and none has cached as a redirect")

    print("\n  with one shop on its own network\n")
    config_svc.put(db, "scanner.base_url", ON_THE_LAN)
    db.commit()
    mine = scanner_link.address(db, "A2C4EF")
    check(mine == f"{ON_THE_LAN}?pair=A2C4EF",
          f"the pharmacy's own setting wins over the deployment's ({mine})")
    check("rx5000.com" not in mine,
          "a shop on a private network is not sent to a page that talks to "
          "the hosted API about codes it has never heard of")

    print("\n  and an address that already carries a query\n")
    config_svc.put(db, "scanner.base_url", "https://shop.example/go?from=qr")
    db.commit()
    joined = scanner_link.address(db, "A2C4EF")
    check(joined == "https://shop.example/go?from=qr&pair=A2C4EF",
          f"the code is added rather than replacing what is there ({joined})")
finally:
    settings.SCANNER_BASE_URL = was_env
    config_svc.put(db, "scanner.base_url", had_row)
    config_svc.put(db, "portal.base_url", had_portal)
    db.commit()
    left = config_svc.text(db, "scanner.base_url", "")
    # Said out loud, because a guard that leaves a pharmacy pointed at
    # 192.168.1.14 has done more harm than the fault it was looking for.
    print(f"\n  put back: scanner.base_url is "
          f"{left or 'unset, as it was'}, portal.base_url is "
          f"{config_svc.text(db, 'portal.base_url', '') or 'unset, as it was'}")
    db.close()

print()
if failures:
    print(f"{len(failures)} check(s) failed.")
    sys.exit(1)
print("A phone is sent to the narrowest address anybody has named for it.")
