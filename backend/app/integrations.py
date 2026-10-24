"""The register of external integrations, and the guard that keeps simulators out of production.

RX5000 is sold to pharmacies, not installed once in-house, so two failure modes
matter more here than in a bespoke system:

* **A simulator reaching a live counter.** Every simulator in this codebase
  approves things. A pharmacy running live on one would be handing out medicine
  against fake adjudications and filing nothing with the revenue authority, and
  would not find out until a funder or ZIMRA asked. `require_live()` makes that
  impossible rather than unlikely: in production a simulator refuses to act.

* **An integration finished from guesswork.** Where a counterparty has not
  published their wire format, the adapter is declared blocked here and says
  exactly which document unblocks it. Nothing is invented to make a demo pass.

This module is the single source of truth for both. It is published at
`GET /api/integrations`, so what is real and what is pretended is visible in
the product rather than buried in comments.
"""
from dataclasses import dataclass, field

from .config import settings


class NotLiveError(RuntimeError):
    """Raised when a simulated or blocked integration is used in production."""


@dataclass(frozen=True)
class Integration:
    """One external dependency, and how far it actually is.

    The four states are deliberately not three. `unproven` is the one that is
    easy to leave out and expensive to omit: code written correctly from a
    counterparty's published specification, which has never exchanged a packet
    with them. It looks finished, it reviews as finished, and it is the state in
    which integrations most often turn out to be wrong — a field the docs did
    not mention, a sandbox that behaves differently, a credential that grants
    less than expected. Calling that `live` is how a pharmacy discovers it at a
    counter with a customer waiting.

        live       proven end to end against the real counterparty
        unproven   implemented from their specification, never actually run
        simulated  a stand-in that fabricates plausible answers
        blocked    declared but not implemented; waiting on a document
    """

    key: str
    name: str
    category: str                    # switch | fiscal | payment | device
    state: str                       # live | unproven | simulated | blocked
    module: str                      # where the remaining work is
    blocked_on: tuple = ()           # exactly what is needed to finish it
    unblocks: str = ""               # what becomes possible once it lands
    notes: str = ""

    @property
    def production_safe(self) -> bool:
        # Only a proven integration. `unproven` deliberately fails this: the
        # first real transaction should happen because someone chose to run it,
        # not because a customer was standing at the till.
        return self.state == "live"


REGISTRY: dict[str, Integration] = {}


def register(integration: Integration) -> Integration:
    REGISTRY[integration.key] = integration
    return integration


def get(key: str) -> Integration | None:
    return REGISTRY.get(key)


def require_live(key: str) -> None:
    """Refuse to use a simulated or blocked integration on a live installation.

    Called at the point of action, not at startup, so the message names the
    thing that was actually attempted and the pharmacy is told what to do about
    it — rather than the server simply failing to boot with a stack trace.
    """
    integration = REGISTRY.get(key)
    if integration is None or integration.production_safe:
        return
    if not settings.is_production:
        return
    needed = "; ".join(integration.blocked_on) or "a real driver"
    raise NotLiveError(
        f"{integration.name} is {integration.state} and this installation is "
        f"configured as production (RX5000_ENV={settings.ENVIRONMENT}). It will "
        f"not be used for live transactions. To finish it: {needed}."
    )


def unfinished() -> list[Integration]:
    """Everything that is not yet real, worst first."""
    order = {"blocked": 0, "simulated": 1, "live": 2}
    return sorted((i for i in REGISTRY.values() if not i.production_safe),
                  key=lambda i: (order.get(i.state, 9), i.name))


def production_readiness() -> dict:
    """Whether this installation could lawfully take money and dispense today."""
    blocking = unfinished()
    return {
        "environment": settings.ENVIRONMENT,
        "is_production": settings.is_production,
        "ready": not blocking,
        "live": [i.key for i in REGISTRY.values() if i.production_safe],
        "blocking": [{"key": i.key, "name": i.name, "state": i.state,
                      "blocked_on": list(i.blocked_on)} for i in blocking],
    }


# ---------------------------------------------------------------------------
# The register itself
# ---------------------------------------------------------------------------

register(Integration(
    key="switch.simulator", name="Claims switch simulator", category="switch",
    state="simulated", module="app/services/gateway.py:SimulatorSwitch",
    blocked_on=("route the funder to a real switch instead",),
    unblocks="Claims adjudicated by a funder rather than by this machine.",
    notes="Adjudicates locally. Every approval it returns is fictional.",
))

register(Integration(
    key="switch.dispensary_rule", name="A claim nobody was asked",
    category="switch", state="blocked",
    module="app/services/claims_engine.py:_not_sent",
    blocked_on=("Point the scheme at the fund NH263 names for the member, in "
                "the currency the sale is in, and the claim goes to the "
                "funder instead of waiting here",),
    unblocks="A dispensing at the counter claimed from the funder rather than "
             "held in this software until somebody can send it.",
    notes="THIS WAS THE SECOND SIMULATOR, and the one a counter used all day. "
          "A claim for a scheme with no fund link was adjudicated against a "
          "house constant - medicine covered in full - and recorded as "
          "approved by a scheme that had never heard of it, so the sale took "
          "nothing at the till. Eight of them at CareXpress by 24 October "
          "2026, 381.89 of stock against a promise no funder had made. "
          "The adjudication is gone. Nothing is worked out here now: where "
          "the pharmacy has recorded a scheme's terms the bill is split by "
          "them, where it has not the patient owes the whole amount, and "
          "either way the claim is HELD, never settled and never dated as "
          "sent. It remains registered because a held claim is still a claim "
          "nobody has been asked, which is a gap in the integration and not "
          "a finished arrangement.",
))

register(Integration(
    key="switch.health263", name="Health 263 claims switch", category="switch",
    state="unproven", module="app/services/gateway.py:Health263Switch",
    blocked_on=(
        "The pharmacy's own AHFoZ provider number, entered on the company "
        "profile. Every claim is adjudicated against it and nothing in this "
        "product recorded it until claims started leaving the building",
        "NH263 enabling that provider number for each fund it claims from. "
        "They call it a soft launch, no section of their specification "
        "mentions it, and until they do every call for that fund is refused: "
        "\"Provider not launched for soft-launch fund/funder\"",
        "The authKey NH263 issues. Record 01 carries it on a claim, so a claim "
        "will not go without it; a member lookup is not refused for want of it "
        "and does not wait. The systemIdentifier is no longer waited for: "
        "their own 9.13 sample puts the vendor name in that field and the "
        "token they issue says the vendor is RX5000",
        "One claim actually sent, with NEXUS_LIVE_CLAIMS left off so it is "
        "adjudicated in their test mode",
        "Their message code list, and a reason on a refused claim. NX5000 is "
        "the only code observed. Their member lookup says what it refused; "
        "their claim endpoint answers every rejection with that one code and "
        "\"There was a problem processing the request on Nexus\", including "
        "for a fund code their own lookup names precisely - so the one call a "
        "counter makes is the one that cannot say what is wrong",
    ),
    unblocks="Real-time claims and reversals for the sixty-one funds in their "
             "register, which is most of the medical aid money in the country.",
    notes="Written from their consolidated specification v1.4 of 18 August "
          "2026 and never run against them, which is what unproven means here. "
          "Claim submission and reversal are mapped and tested against their "
          "own published pharmacy example, including the detail that every "
          "amount and quantity is an integer of hundredths. Member lookup "
          "answers three questions rather than one: whether the membership is "
          "in force, which beneficiary a dependant code is, and whether a "
          "fingerprint can be asked for at all. It reports a balance for each "
          "benefit, which is the only shape they publish, and says in words "
          "that there is no overall limit instead of adding up balances that "
          "cannot be added. The one-hour supporting document "
          "window is built: the obligation is queued with its deadline as the "
          "claim is filed, uploaded immediately, retried while the hour lasts "
          "and recorded in words when it runs out, because a claim that misses "
          "the window is reversed by them automatically and silently. What is "
          "still missing there is a first real claim, not more code: the "
          "dispensary now claims through the gateway wherever a funder is "
          "routed to this switch, so a dispensing at the counter reaches NH263 "
          "and its claim copy is queued for their hour. The token itself is "
          "proven against them; nothing else has been.",
))

register(Integration(
    key="switch.health263.biometric",
    name="Health 263 fingerprint verification", category="switch",
    state="unproven",
    module="app/services/nexus_biometric.py + /api/claiming/biometric/verify",
    blocked_on=(
        "One verify actually answered by NH263, against a member they have "
        "enrolled. Nothing short of that proves the vault accepts the "
        "template a SecuGen reader produces",
        "Their answer on the two vocabularies: this call types a fingerprint "
        "FIM, as their biometric API's own table does, while a claim carrying "
        "the same print types it FPI, as their claim samples do. Neither "
        "document mentions the other",
        "Whether a verify is required before a biometric claim or merely "
        "allowed. Their section 4 says to call it for every claim event; "
        "their section 6.3 describes a claim that carries the print and says "
        "nothing about a prior verify",
    ),
    unblocks="Knowing at the counter that a claim will be accepted, instead "
             "of finding out from a rejection weeks after the medicine went.",
    notes="Their section 4, BIOMETRIC_VERIFY, asked between the scan and the "
          "dispensing. A print on a claim is read after the patient has gone, "
          "so a wrong card, a wrong finger or a wrong person comes back as a "
          "rejection with the medicine off the shelf; a verify answers in "
          "seconds while all three are still fixable. Their section 8 says "
          "the pre-sign call 'triggers the claim', which would make a scan "
          "submit the claim by itself - but v1.4's own change log removed "
          "pre-sign, and what is left of it in 4.6, 4.7 and 9.7 is residue. "
          "Nothing here submits anything. The call is built to their 4.2 with "
          "their 9.6 sample's spellings where the two differ: both "
          "practiceNumber and ahfozNumber, exactly one fund identifier "
          "because their live validator refused both on the member lookup, "
          "and the finger indicator their 4.5 requires and their own sample "
          "omits. It never blocks a dispensing and never signs anybody out: "
          "a funder that refuses and a switch that cannot be reached are "
          "reported as two different sentences at the counter, and the "
          "medicine is the pharmacist's decision either way. "
          "RUN AGAINST THEM, 21 OCTOBER 2026, and it took three answers to "
          "get the call right, none of which any document predicted. A "
          "fragment of a template: 'Invalid fingerprint minutiae format "
          "(ISO_19794_2 expected)' - so their vault does parse what is sent. "
          "A structurally valid ISO record: 'Time Zone is a required field', "
          "for a request carrying `timeZone` exactly as their section 4.2 "
          "field 11 spells it; their member API's `timezone` is what it "
          "reads, so both now go. And with both: 'Verify operation failed: "
          "Member not found with package code: First Mutual Health and member "
          "number: 00000000', which is the vault answering about the card. "
          "The call, the credentials, the fund code and the request shape are "
          "therefore proven; what is untried is a real print from the reader "
          "against a member they have enrolled. Their refusals arrive at a "
          "4xx carrying the whole of their own section 4.7 answer, which is "
          "why `nexus.call` now reads a body for the operation it asked "
          "about rather than reporting their answer as a broken request.",
))

register(Integration(
    key="era.csv", name="Remittance advice by spreadsheet", category="switch",
    state="live", module="app/services/era.py",
    notes="Funders without a switch integration send a CSV. Parsing, matching "
          "against submitted claims, and shortfall reconciliation are complete "
          "and need nothing from anyone.",
))

register(Integration(
    key="switch.mediswitch", name="Mediswitch / Altron SwitchOn", category="switch",
    state="blocked", module="app/services/gateway.py:MediswitchSwitch",
    blocked_on=("The WSDL, the SOAP envelope shape, and the fault-code vocabulary",),
    unblocks="Claims to funders that settle through Mediswitch.",
))

register(Integration(
    key="biometric.health263", name="Health 263 fingerprint reader", category="device",
    state="unproven", module="desktop/src-tauri/src/reader.rs + frontend/src/reader.ts",
    blocked_on=("One capture on the reader itself, which no document can stand in for",),
    unblocks="Member verification at the counter for funders that require it.",
    notes="The hardware arrived and answered the question: it is a SecuGen "
          "Hamster Pro, model HUPx-AP, 500 dpi optical USB, badged by New "
          "Health 263 and supplied on connection. It is read through SecuGen's "
          "own WebAPI service on the till, not through a guessed-at binding "
          "to their DLL. Templates are ISO_19794_2 "
          "minutiae, which is what their specification's own sample claim "
          "carries; enrolment needs six prints. Driven end to end against the "
          "simulator - the dialog captures, the gateway validates the quality, "
          "and the print rides inside claim.biometric - and never yet against "
          "the reader, which is the whole of what `unproven` means here. "
          "The desktop app makes that call itself, through reader.rs: the "
          "first attempt went through the Python device agent, which an "
          "installer does not put on a till, so a pharmacy with the reader "
          "plugged in and SecuGen's own demo page scanning fingers was told "
          "by RX5000 that there was no reader. The agent's driver remains for "
          "a browser tab in development. A till therefore needs SecuGen's "
          "driver and their SgiBioSrv and nothing of ours; This Till reports "
          "whether the reader answers, holds the per-machine licence key, and "
          "will take a test print. "
          "Two further faults were ours and were found against the running "
          "service, both of which looked exactly like a dead reader. THE "
          "PORT: their manual says 8000 and the build they ship today binds "
          "8443, so one hard-coded port reported that their service was not "
          "running while their own demo page scanned a finger on the same "
          "machine; both ports are now tried and the one that answers is "
          "remembered. THE ORIGIN HEADER: their licence is per domain, so the "
          "service refuses a request that carries no Origin with ErrorCode "
          "10004 and never reads the sensor - a browser sends one for free "
          "and a program does not. Their SgiBioSrv is also not a Windows "
          "service but a program in the machine's Run key, so it starts at "
          "logon and Get-Service finds nothing. The service has now answered "
          "RX5000's own call on a development machine, with its own code 55, "
          "no reader attached - which is what SecuGen's demo page says in the "
          "same state. The sensor itself is still the one thing untried.",
))

register(Integration(
    key="fiscal.simulator", name="Fiscal device simulator", category="fiscal",
    state="simulated", module="app/services/fiscal_devices.py:SimulatorFiscalDevice",
    blocked_on=("set FISCAL_DEVICE=cloudesd and supply CloudESD credentials",),
    unblocks="Receipts actually filed with ZIMRA rather than signed locally.",
    notes="Signs receipts plausibly and files nothing. The hash chain it "
          "produces is valid, but no revenue authority has seen it.",
))

# ZIMRA publishes no driver. There are three real routes to the same obligation,
# and a pharmacy picks one before RX5000 is installed, so all three are
# registered, rather than one being treated as "the" integration.
register(Integration(
    key="fiscal.external", name="Approved Supplier fiscal device", category="fiscal",
    state="live", module="app/services/fiscal_devices.py:ExternalFiscalDevice",
    notes="The device fiscalises; RX5000 files nothing and does not pretend to. "
          "Nothing to implement, but the pharmacy must procure and register the "
          "device through a ZIMRA Approved Supplier and declare it with "
          "FISCAL_SUPPLIER and FISCAL_DEVICE_SERIAL, or the record cannot say "
          "which device carries the obligation.",
))

register(Integration(
    key="fiscal.zimra_fdms", name="Virtual fiscalisation direct to ZIMRA",
    category="fiscal", state="blocked",
    module="app/services/fiscal_devices.py:ZimraFdmsDevice",
    blocked_on=("ZIMRA's Fiscal Device Gateway API Specification",
                "Device registration with ZIMRA, and the certificate it issues",
                "Server certificate retrieval and the signature scheme"),
    unblocks="A multi-till operator filing receipts itself, without a device per "
             "counter and without a hosted intermediary.",
    notes="The route for an operator large enough to own the integration. "
          "Smaller pharmacies should use fiscal.external or fiscal.cloudesd "
          "instead, both discharge the same obligation.",
))

register(Integration(
    key="fiscal.cloudesd", name="CloudESD (ZIMRA FDMS)", category="fiscal",
    state="blocked", module="app/services/fiscal_devices.py:CloudEsdDevice",
    blocked_on=("The exact receipt payload CloudESD expects at POST /api/receipt/sign",
                "A tenant id and bearer token from the CloudESD portal"),
    unblocks="Receipts signed and filed with ZIMRA, and lawful VAT invoices.",
    notes="Endpoints, auth header, device gating and QR fields are built from "
          "their published overview; only the receipt body is unknown.",
))

register(Integration(
    key="payment.paynow", name="Paynow (EcoCash / OneMoney)", category="payment",
    state="unproven", module="device-agent/drivers.py:PaynowDriver",
    blocked_on=("A Paynow merchant account, and its integration id and key",
                "PAYNOW_AUTH_EMAIL, Paynow rejects mobile transactions without one",
                "One real end-to-end transaction: push, approve on the handset, "
                "poll to paid, and confirm the money arrived"),
    unblocks="EcoCash and OneMoney taken at the till instead of by hand.",
    notes="Implemented in full from Paynow's published SDK, initiate, poll, "
          "SHA-512 hashing and reply verification. It has never made a request "
          "to paynow.co.zw. The code is finished; the integration is not.",
))

register(Integration(
    key="payment.billpay", name="Paynow BillPay (bill payments at the counter)",
    category="payment", state="blocked",
    module="device-agent/drivers.py, not started",
    blocked_on=("A BillPay vendor account, obtained through support@paynow.co.zw",
                "Their vendor API specification: base URL, endpoints, the List "
                "Billers call, and the payment request/response fields",
                "The webhook contract for biller-config changes and payment "
                "notifications, and the bearer token that authenticates it"),
    unblocks="Customers paying electricity, water, DStv or medical aid "
             "subscriptions at the pharmacy counter, with the pharmacy earning "
             "commission on each.",
    notes="A different product from the Paynow express checkout already built, "
          "not a replacement for it: express checkout takes money FOR the "
          "pharmacy's own sale; BillPay takes money for SOMEONE ELSE'S bill and "
          "pays the pharmacy a commission. A pharmacy would be a BillPay "
          "'vendor'. Neither the endpoints nor the field names are published, "
          "there is no public SDK and the developer hub refuses automated "
          "access. So nothing here is guessed at.",
))

register(Integration(
    key="payment.terminal_sim", name="Card terminal simulator", category="payment",
    state="simulated", module="device-agent/drivers.py:SimulatorTerminal",
    blocked_on=("The acquirer's semi-integration guide, then TERMINAL_DRIVER=tcp",),
    unblocks="Card payments actually taken rather than assumed approved.",
))
