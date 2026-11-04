import os
import sys
from pathlib import Path

# Minimal .env loader (no external dependency)
#
# TWO FILES, AND THE ONE OUTSIDE THE CHECKOUT WINS.
#
# `backend/.env` is the ordinary one: ports, flags, a local database. It is
# ignored by git and it lives inside the working tree, which is fine for a
# setting and wrong for a credential. A secret in the working tree is one
# `git add -f`, one zip of the folder or one screen share away from being
# published, and a switch credential cannot be un-published: it has to be
# rotated by telephone with the counterparty while claims do not go out.
#
# So credentials belong in `~/.rx5000/secrets.env`, outside every checkout,
# beside the updater signing key that lives there for the same reason. It is
# read FIRST, so the one copy of a rotated secret takes effect even where an
# old checkout still carries the previous one in its own .env.
#
# A real environment variable still beats both: that is how the hosted
# deployment supplies them, and nothing here overwrites what is already set.
_env_files = (
    Path.home() / ".rx5000" / "secrets.env",
    Path(__file__).resolve().parent.parent / ".env",
)
for _env_path in _env_files:
    if not _env_path.exists():
        continue
    for line in _env_path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        # Quotes are stripped because a password with a space in it has to be
        # quotable, and a value that arrives with its quotes still on fails
        # authentication in a way nothing explains.
        os.environ.setdefault(key.strip(), value.strip().strip("'\""))


def env(name: str, default: str = "") -> str:
    """Read RX5000_<name>, falling back to the RX3000_<name> it used to be.

    The product was renamed. Every pharmacy that already runs this has RX3000_*
    variables in a .env file, a systemd unit or a Render dashboard, and a rename
    that only accepted the new spelling would silently revert each of them to a
    default — RX3000_ENV=production quietly becoming development, a licence key
    quietly becoming absent. Reading both costs nothing and breaks nobody; new
    installations only ever see the new name.
    """
    value = os.getenv("RX5000_" + name)
    if value is None:
        value = os.getenv("RX3000_" + name)
    return default if value is None else value


def _data_dir() -> Path:
    """Where a pharmacy's own data lives.

    Running from a source checkout this is `backend/`, which is what every
    developer and every existing install already expects.

    Running as the executable bundled inside the desktop app it cannot be:
    that lives in `Program Files`, which is read-only for the person at the
    till, and a database that cannot be written is a pharmacy that cannot
    dispense. So a frozen build keeps its data in the per-user application
    data directory instead, which is also where a backup tool would look for
    it and where it survives reinstalling the app.
    """
    override = env("DATA_DIR")
    if override:
        return Path(override).expanduser()

    if getattr(sys, "frozen", False):          # PyInstaller
        if sys.platform == "win32":
            base = Path(os.getenv("APPDATA") or Path.home() / "AppData" / "Roaming")
        elif sys.platform == "darwin":
            base = Path.home() / "Library" / "Application Support"
        else:
            base = Path(os.getenv("XDG_DATA_HOME") or Path.home() / ".local" / "share")
        return base / "RX5000"

    return Path(__file__).resolve().parent.parent


def _default_database_url() -> str:
    """Prefer rx5000.db, but adopt an existing rx3000.db rather than ignore it.

    Defaulting straight to the new filename would start a pharmacy on an empty
    database while their real one sat in the same folder — the data is not lost,
    but it is gone from their point of view, which is the same emergency.
    """
    here = _data_dir()
    here.mkdir(parents=True, exist_ok=True)
    legacy = here / "rx3000.db"
    if legacy.exists() and not (here / "rx5000.db").exists():
        return f"sqlite:///{(here / 'rx3000.db').as_posix()}"
    return f"sqlite:///{(here / 'rx5000.db').as_posix()}"


class Settings:
    SECRET_KEY: str = os.getenv("SECRET_KEY", "dev-secret-change-me")
    DATABASE_URL: str = os.getenv("DATABASE_URL") or _default_database_url()
    # Whether an empty deployment loads the demonstration pharmacy on first boot.
    # On for the hosted demo, and the first thing a real pharmacy turns off:
    # nobody wants a hundred and eighty invented patients in their register.
    SEED_DEMO_DATA: bool = os.getenv("SEED_DEMO_DATA", "1") not in ("0", "false", "False")

    # Whether anybody can hand THEMSELVES a four hour account.
    #
    # Off, and off by default, which is the whole point of the flag. The
    # self-service demonstration was a real way in: name yourself on the
    # sign-in page and be inside the demonstration pharmacy, admin, nothing
    # switched off, for four hours. It is tabled rather than deleted, because
    # `services/demo` works and the capability is wanted again later. What is
    # not wanted is it answering while nothing offers it.
    #
    # DEFAULT CLOSED, NOT DEFAULT OPEN WITH PRODUCTION TURNING IT OFF.
    #
    # The other way round, every deployment that nobody remembers to configure
    # goes on minting admin accounts in a shared tenant. A flag that is only
    # safe when somebody remembers an environment variable is not a closed
    # door. Set DEMOS_OPEN=1 on the deployment that is actually demonstrating.
    DEMOS_OPEN: bool = os.getenv("DEMOS_OPEN", "0") not in ("0", "false", "False")

    PHARMACY_NAME: str = os.getenv("PHARMACY_NAME", "RX5000 Pharmacy")
    PHARMACY_REG_NO: str = os.getenv("PHARMACY_REG_NO", "Y123456")
    # Printed at the foot of every dispensing label. A patient holding a box of
    # tablets and a question needs the address and the number on the sticker,
    # not in a system somebody else can log into.
    PHARMACY_ADDRESS: str = os.getenv("PHARMACY_ADDRESS", "")
    PHARMACY_PHONE: str = os.getenv("PHARMACY_PHONE", "")

    # Where the pairing QR sends a phone, for a deployment that serves the
    # scanner page from somewhere of its own.
    #
    # USUALLY NOTHING, AND THAT IS THE POINT.
    #
    # The hosted product does not need this set. `scanner_link.FAST_PAGES`
    # already knows that the deployment at rx3000-app.onrender.com has a much
    # smaller scanner page at rx5000.com/scanner/, because the product asserts
    # both of those addresses elsewhere without asking anybody, and making an
    # administrator type a fact the software already knows is the thing this
    # product does not do. A pharmacy hosting its own copy needs it even less:
    # it falls through to its own /scanner route, which is correct.
    #
    # So this is for the case neither of those covers — a deployment nobody
    # has written down, serving the page from a third address. It is scoped to
    # the whole deployment rather than kept in `Setting`, which is per
    # pharmacy, because a row there would fix one tenant and leave every other
    # one, and every future signup, pointing elsewhere.
    #
    # One shop whose phones must reach one machine on a LAN overrides it
    # anyway, with `scanner.base_url` on that pharmacy. See
    # services/scanner_link.address for the order.
    SCANNER_BASE_URL: str = os.getenv("SCANNER_BASE_URL", "")

    # Which regulatory pack this installation runs under (see jurisdictions.py).
    # VAT and currency default to the pack; set them only to override it.
    JURISDICTION: str = os.getenv("JURISDICTION", "ZW")
    _VAT_OVERRIDE: str = os.getenv("VAT_RATE", "")
    _CURRENCY_OVERRIDE: str = os.getenv("CURRENCY", "")

    # development | production. Simulators are the default everywhere because
    # they let the whole system be built and demonstrated before any merchant
    # agreement exists, but a pharmacy running live on a simulator would be
    # approving fake adjudications and filing nothing with the revenue
    # authority. In production every simulator refuses to act. See integrations.py.
    ENVIRONMENT: str = env("ENV", "development")

    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT.strip().lower() in ("production", "prod", "live")

    ANTHROPIC_API_KEY: str = os.getenv("ANTHROPIC_API_KEY", "")

    SMTP_HOST: str = os.getenv("SMTP_HOST", "")
    SMTP_PORT: int = int(os.getenv("SMTP_PORT", "587"))
    SMTP_USER: str = os.getenv("SMTP_USER", "")
    SMTP_PASSWORD: str = os.getenv("SMTP_PASSWORD", "")
    SMTP_FROM: str = os.getenv("SMTP_FROM", "pharmacy@example.com")

    SMS_GATEWAY_URL: str = os.getenv("SMS_GATEWAY_URL", "")

    #: How long a sign-in lasts, in hours.
    #:
    #: Env-overridable like every other setting in this file, which it was
    #: not: it was the one literal here, so a pharmacy that wanted a shorter
    #: session had no way to ask for one short of a rebuild. Twelve hours is
    #: about a trading day, which is the right default for a till that is
    #: signed in when the shop opens - it is not a security control, and was
    #: never doing that job. Who is standing at the keyboard is answered by
    #: the acting person (see services/at_the_counter.py), not by the clock.
    TOKEN_TTL_HOURS: int = int(os.getenv("TOKEN_TTL_HOURS", "12"))
    #: How long a session lasts for somebody who can reach past their own
    #: counter - change who may do what, stop a branch trading, or sign in as
    #: somebody else. Shorter than the ordinary one on purpose: the cost of a
    #: forgotten session is proportional to what it holds, and these hold the
    #: most. See `auth.session_hours`.
    TOKEN_TTL_GUARDED_HOURS: int = int(os.getenv("TOKEN_TTL_GUARDED_HOURS", "4"))
    #: How long the shop's own session lasts on an enrolled till.
    #:
    #: Long, because the whole point is that nobody types a password on a till
    #: again after it is installed - but NOT unlimited. A token with no expiry
    #: is a bearer that is valid for ever if it is ever copied, and the thing
    #: that makes this one safe is not its length: it names its terminal and is
    #: re-checked against that row on every request, so withdrawing the machine
    #: from head office stops it within one request. The expiry is the backstop
    #: behind that, and a till in daily use re-mints from its own enrolment
    #: long before it is reached.
    TOKEN_TTL_TILL_DAYS: int = int(os.getenv("TOKEN_TTL_TILL_DAYS", "30"))

    @property
    def jurisdiction(self):
        from . import jurisdictions
        return jurisdictions.get(self.JURISDICTION)

    @property
    def VAT_RATE(self) -> float:
        return float(self._VAT_OVERRIDE) if self._VAT_OVERRIDE else self.jurisdiction.vat_rate

    @property
    def CURRENCY(self) -> str:
        return self._CURRENCY_OVERRIDE or self.jurisdiction.base_currency.symbol


settings = Settings()
