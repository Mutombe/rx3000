"""Who the funder says this member is, asked when the patient is chosen.

NH263'S OWN SEQUENCE PUTS THIS FIRST AND WE WERE SKIPPING IT.

Their section 8.2 runs token, member lookup, biometric verify, claim. This
software went straight to the biometric and the claim: opening Pay & dispense
fired one request, `/api/claim-estimate`, which is a reading of this
pharmacy's own tables and never touches their platform. The only member lookup
in the product ran inside claim submission, and only for a patient with no date
of birth on file.

So nobody was asking the one question the funder answers for free and answers
before anything is dispensed: is this membership in force. Tested on 23 October
2026, the membership on the counter's own test script came back TERMINATED -
after the medicine had gone out, under the old order of things, because nothing
had asked.

WHEN IT IS ASKED. The moment a patient is chosen, and again the moment a
private patient is given a card, which is the other way a membership arrives at
a counter. Both are moments where the answer still changes what happens, and
both are before anybody has counted a tablet.

WHAT IT COSTS. One call, against a switch that answers in under ten seconds by
their own section 6.2, while the dispenser is still reading the script. A
failure is never allowed to stop a dispensing: this reports and the counter
carries on, because a funder being unreachable is not a reason to refuse
somebody their medicine.
"""
from __future__ import annotations

import logging
import time
from datetime import datetime

from sqlalchemy.orm import Session

from . import claim_switch, gateway, nexus

log = logging.getLogger(__name__)

#: Their verdicts ON THE MEMBER, as opposed to a failure to reach them. These
#: are answers, and they are the ones worth stopping for.
THEIR_VERDICT = {"MEMBER_NOT_COVERED", "MEMBER_SUSPENDED"}

#: Refusals that say nothing about the member: the switch was unreachable, the
#: credentials are not in place, this pharmacy is not enabled. A red mark for
#: these would accuse a patient of something their funder never said.
NOT_THE_MEMBER = {"SWITCH_UNAVAILABLE", "SWITCH_NOT_CONFIGURED",
                  "CONFIG_MISSING", "TIMEOUT"}


def _blank(state: str, said: str, **extra) -> dict:
    return {
        "state": state,
        # WHETHER ASKING AGAIN COULD POSSIBLY ANSWER DIFFERENTLY.
        #
        # Most amber here is not a failed call - it is a call that was never
        # made, because the scheme has no fund code or the patient has no
        # membership number. Pressing a retry on those asks nobody anything
        # and returns the identical sentence, so offering one is an invitation
        # to be told the same thing twice. Default false; the paths that did
        # reach their platform turn it on.
        "retry": False,
        "standing": "",
        "said": said,
        "funder_name": "",
        "product_name": "",
        "fund_code": "",
        "currency": "",
        "benefits_said": "",
        "biometric": {},
        "beneficiaries_on_policy": 0,
        "checked_at": datetime.utcnow().isoformat(),
        "transaction_id": "",
    } | extra


def look_up(db: Session, patient, provider: dict) -> dict:
    """Ask the funder who this member is. Never raises.

    The four states are what an icon can honestly show:

      "ok"      the funder answered and the membership is in force
      "bad"     the funder answered, and the answer is about this member -
                no such beneficiary, suspended, terminated
      "warn"    nothing was asked, or the asking failed for a reason that is
                not about the member at all
      "none"    there is no card on this patient, so there is no question
    """
    scheme = getattr(patient, "medical_aid", None)
    if scheme is None or not getattr(patient, "medical_aid_id", None):
        return _blank("none", "This patient has no medical aid on file.")

    policy = str(getattr(patient, "medical_aid_number", "") or "").strip()
    national = str(getattr(patient, "id_number", "") or "").strip()
    if not (policy or national):
        return _blank(
            "warn",
            f"{scheme.name} matches a member on a membership number or a "
            f"national identity number, and this patient has neither on file. "
            f"Nothing was asked.")

    # ROUTING FIRST, because an unrouted scheme is the commonest case by far
    # and the sentence for it is already written, already short, and already
    # names the one press that fixes it.
    way = claim_switch.route_in(db, patient, "")
    if not way.usable:
        return _blank("warn", way.said, funder_name=scheme.name)

    adapter = gateway.ADAPTERS.get((way.funder.switch_id or "").upper())
    if adapter is None or adapter.switch_id == "SIMULATOR":
        return _blank(
            "warn",
            f"{scheme.name} is not on a switch that answers member enquiries, "
            f"so nothing was asked. The claim is worked out here.",
            funder_name=scheme.name)

    enquiry = {
        "member": {
            "policy_number": policy,
            "dependent_code": str(getattr(patient, "dependent_code", "") or "").strip(),
            "national_id": national,
        },
        "provider": provider,
    }

    txn = gateway.new_transaction_id()
    started = time.monotonic()
    try:
        answer = adapter.eligibility(enquiry, way.funder)
    except gateway.GatewayError as exc:
        gateway.record(db, transaction_id=txn, kind="eligibility",
                       funder_id=way.funder.funder_id,
                       switch_id=way.funder.switch_id or "",
                       status="REJECTED" if exc.answered else "FAILED",
                       http_status=getattr(exc, "http_status", 0),
                       error_code=exc.code, request=enquiry,
                       response={"error": exc.detail}, started=started)
        db.commit()
        # A CALL WAS MADE AND IT CAME BACK, so asking again is a real
        # question. Not because their platform equivocates - measured on 23
        # October 2026 it does not, three identical asks give three identical
        # answers - but because the thing between here and it does: a timeout
        # or a dropped connection is exactly the case a second press settles.
        if exc.code in THEIR_VERDICT:
            return _blank("bad", exc.detail, funder_name=scheme.name,
                          transaction_id=txn, retry=True)
        if exc.code in NOT_THE_MEMBER:
            return _blank("warn", exc.detail, funder_name=scheme.name,
                          transaction_id=txn, retry=True)
        # ANYTHING ELSE IS AMBER, NOT RED. A refusal this software has not met
        # before might be about the member and might be about the request, and
        # a red mark beside somebody's name is an accusation to be sure of.
        return _blank("warn", exc.detail, funder_name=scheme.name,
                      transaction_id=txn, retry=True)
    except Exception as exc:                                   # noqa: BLE001
        log.exception("The member lookup for patient %s failed", patient.id)
        return _blank(
            "warn",
            f"{scheme.name} could not be asked about this membership just now, "
            f"so nothing is known either way. Dispensing is not affected.",
            funder_name=scheme.name, retry=True)

    gateway.record(db, transaction_id=txn, kind="eligibility",
                   funder_id=way.funder.funder_id,
                   switch_id=adapter.switch_id, status=answer.get("status", ""),
                   http_status=200, request=enquiry, response=answer,
                   started=started)
    db.commit()

    said_by_them = answer.get("member_standing") or {}
    benefits = answer.get("benefit_details") or {}
    standing = said_by_them.get("standing") or ""
    state = "ok" if standing == "ACTIVE" else "warn"

    name = said_by_them.get("funder_name") or scheme.name
    product = (said_by_them.get("product_name") or "").strip()
    says = said_by_them.get("said") or ""
    if state == "ok":
        says = (f"{name} confirms this membership is in force"
                + (f", on {product}" if product else "") + ".")

    return {
        "state": state,
        # Their platform answered the same lookup differently minutes apart on
        # 23 October 2026, so even a good answer is worth being able to repeat.
        "retry": True,
        "standing": standing,
        "said": says,
        "funder_name": name,
        "product_name": product,
        # THEIR FUND AND THEIR CURRENCY, which `gateway.eligibility` now
        # passes through rather than discarding. On this screen it is how a
        # dispenser sees that the scheme on file and the fund the funder
        # answered on are two different pockets.
        "fund_code": said_by_them.get("fund_code") or "",
        "currency": said_by_them.get("currency") or "",
        "benefits_said": benefits.get("said") or "",
        "biometric": said_by_them.get("biometric") or {},
        "beneficiaries_on_policy": said_by_them.get("beneficiaries_on_policy") or 0,
        "checked_at": datetime.utcnow().isoformat(),
        "transaction_id": txn,
    }
