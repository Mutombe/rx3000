"""The pairing link's address is resolved narrowest first.

    python qa/a-phone-is-sent-to-an-address-it-can-reach.py

WHY THIS ONE FUNCTION IS WORTH A GUARD

`scanner_link.address` decides where a phone goes when somebody points a
camera at a counter. Every way of getting it wrong fails the same way, which
is the worst way: the symbol draws, the camera reads it, the phone opens
something, and nothing happens. There is no error anywhere — not on the
counter, not on the handset, not in the server log — because the request that
would have failed was never made to this deployment at all.

THE FOUR ANSWERS, AND WHY THERE ARE FOUR

  1. `scanner.base_url` on the pharmacy, for a shop running RX5000 on its own
     machine, whose phones must reach it by its address on the LAN.
  2. `SCANNER_BASE_URL` in the deployment's environment, for a deployment
     nobody has written down that serves the page from an address of its own.
  3. `FAST_PAGES`, for a deployment this product DOES know: the hosted service
     has a far smaller scanner page on the marketing site, and both halves of
     that pair are already stated elsewhere in the product, so it is known
     rather than asked for. This tier exists because the version before it
     needed an environment variable set by hand, and a deployment where nobody
     had set it drew a QR of the application's own route.
  4. Derived from `portal.base_url`, the one public web address a pharmacy
     already keeps correct, so the feature works with nothing configured.

The order is the whole design and it is the thing that breaks silently. If the
environment ever won over the pharmacy's own setting, a shop on a private
network would have its phones sent to rx5000.com — a page that talks to the
hosted API, about codes that exist only inside their building.

ITS OWN DATABASE, AND THAT IS NOT TIDINESS

The first version of this guard read and wrote `settings` in whatever database
was configured, and put the values back afterwards. It took the dev API down,
and the way it did so is worth writing out, because nothing about it was
obvious:

  * It built its session with a bare `SessionLocal()`. The tenancy stamp that
    gives a new row its pharmacy is registered PER SESSION, in `get_db` and
    `job_session`, deliberately — the comment there says it is bound to that
    session's identity map. So reads were scoped and writes were not stamped,
    and every row it wrote belonged to nobody.
  * It "restored" an absent setting by writing an empty string, which is not
    absence — it is a row.
  * On the next boot, the migration that gives every setting a pharmacy copied
    those two orphan rows to all thirty-two tenants and then died on the
    unique constraint it had just violated against itself. The API did not
    start. The symptom was a pharmacy that could not open, nowhere near
    anything to do with scanners.

Nothing of value was lost, because both rows were empty and `config.text`
reads empty as unset. The lesson is the one already written in
`background-servers-exhaust-memory`: a guard's own writes reach other things.
So this builds a throwaway database the way `tenant-isolation.py` does, before
the app is imported, and touches no shared state at all.
"""
import os
import pathlib
import sys

SCRATCH = pathlib.Path(os.environ.get("SCRATCH", ".")) / "scanner-address.sqlite"
if SCRATCH.exists():
    SCRATCH.unlink()
# SET BEFORE THE APP IS IMPORTED, which is the whole trick: `app.database`
# reads DATABASE_URL at import time, so a later assignment is ignored and the
# guard runs against the real database without saying so.
os.environ["DATABASE_URL"] = f"sqlite:///{SCRATCH.as_posix()}"
os.environ["SCANNER_BASE_URL"] = ""

BACKEND = pathlib.Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

try:
    from app.config import settings                        # noqa: E402
    from app.database import Base, engine, job_session  # noqa: E402
    from app import models, tenancy                        # noqa: E402
    from app.services import config as config_svc          # noqa: E402
    from app.services import scanner_link                  # noqa: E402
except Exception as e:                                      # pragma: no cover
    print(f"cannot run: the backend would not import ({e})")
    sys.exit(2)

Base.metadata.create_all(engine)

failures: list[str] = []


def check(ok: bool, said: str) -> None:
    print(f"  {'ok  ' if ok else 'FAIL'} {said}")
    if not ok:
        failures.append(said)


HOSTED = "https://rx5000.com/scanner/"
ON_THE_LAN = "http://192.168.1.14:5180/scanner"

# One pharmacy, and a tenant in force for every write below. Settings are
# scoped per pharmacy — that is the reason this setting is not where the
# address for a whole deployment belongs — so a write with no pharmacy makes
# an orphan rather than a setting.
with tenancy.unscoped():
    db = job_session()
    shop = models.Pharmacy(name="Mbare Chemists")
    db.add(shop)
    db.commit()
    shop_id = shop.id
    db.close()

tenancy.set_current_pharmacy(shop_id)
# `job_session`, not `SessionLocal`. See the note above: the stamp that gives
# a new row its pharmacy is installed on the session, not on the class.
db = job_session()

try:
    print("\n  a pharmacy hosting its own copy, with nothing configured\n")
    settings.SCANNER_BASE_URL = ""
    config_svc.put(db, "portal.base_url", "https://books.example.co.zw")
    db.commit()

    plain = scanner_link.address(db, "A2C4EF")
    check(plain == "https://books.example.co.zw/scanner?pair=A2C4EF",
          f"the address is derived from the public web address ({plain})")
    check("rx5000.com" not in plain,
          "a shop hosting its own copy is not sent to the marketing site, "
          "which talks to the hosted API about codes it has never heard of")

    print("\n  the hosted deployment, also with nothing configured\n")
    # THE CHECK THAT ANSWERS "WHY DID IT STILL SEND ME TO THE APPLICATION".
    #
    # This used to need an environment variable set by hand, and a deployment
    # where nobody had set it drew a QR of the application's own route — which
    # works, and downloads the whole dispensary to show one viewfinder. The
    # pairing of these two addresses is a fact the product already states in
    # two other files, so it is known rather than asked for.
    for public in (scanner_link.rfq.DEFAULT_PORTAL_BASE,
                   scanner_link.rfq.DEFAULT_PORTAL_BASE + "/"):
        config_svc.put(db, "portal.base_url", public)
        db.commit()
        hosted = scanner_link.address(db, "A2C4EF")
        check(hosted == "https://rx5000.com/scanner/?pair=A2C4EF",
              f"{public} reaches the small page with nothing set ({hosted})")

    print("\n  with the deployment pointed at the marketing site\n")
    settings.SCANNER_BASE_URL = HOSTED
    hosted = scanner_link.address(db, "A2C4EF")
    check(hosted == f"{HOSTED}?pair=A2C4EF",
          f"the environment is used ({hosted})")
    check("/scanner/?" in hosted,
          "the trailing slash survives, which is the one address every phone "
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

    print("\n  and a setting emptied again falls through every tier\n")
    # THE SHAPE OF THE MISTAKE THAT TOOK THE API DOWN.
    #
    # A row holding "" is not an unset setting, and a resolver that treated
    # the two differently would send a phone to "?pair=CODE" with no host in
    # front of it. The environment is cleared here as well, so this is the
    # whole chain falling through to the derived address rather than one step
    # of it — the first version of this check left the environment set, read
    # the correct answer from the tier below, and called it a failure.
    settings.SCANNER_BASE_URL = ""
    config_svc.put(db, "scanner.base_url", "")
    # And back to a shop hosting its own copy, so the bottom tier is the
    # derived address rather than the known fast page. Twice now this check
    # has read a correct answer from a tier left set by the block above it and
    # called it a failure; the state a check depends on is worth stating in
    # the check rather than inheriting.
    config_svc.put(db, "portal.base_url", "https://books.example.co.zw")
    db.commit()
    emptied = scanner_link.address(db, "A2C4EF")
    check(emptied == "https://books.example.co.zw/scanner?pair=A2C4EF",
          f"an emptied setting falls all the way through rather than sending "
          f"a phone to nowhere ({emptied})")
finally:
    db.close()
    tenancy.set_current_pharmacy(None)

print()
if failures:
    print(f"{len(failures)} check(s) failed.")
    sys.exit(1)
print("A phone is sent to the narrowest address anybody has named for it.")
