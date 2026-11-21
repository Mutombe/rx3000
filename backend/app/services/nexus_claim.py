"""Turning one of our claims into one of theirs, and their answer back again.

The gateway's own payload is flat: a patient, a diagnosis, and a list of lines.
NH263's is a tree of nineteen numbered record types, and a pharmacy claim is a
particular shape of that tree. This module is the translation, and nothing else
in the gateway needs to know their shape exists.

THE THING TO GET RIGHT BEFORE ANYTHING ELSE: EVERY NUMBER IS AN INTEGER

Money is sent in cents and quantities are sent multiplied by a hundred. Their
section 2.1 types money as "2 implied decimal places"; the clincher is in their
own samples, where a single consultation is `chargeableQuantity: 100` and a $20
fee is `grossAmount: 2000`.

This is the most expensive mistake available here, and it fails silently in the
worse direction: sending 24.00 where 2400 is meant claims twenty-four cents for
a twenty-four dollar item, the funder pays twenty-four cents, and the shortfall
turns up weeks later as an unexplained write-off. Sending 240000 for 2400 would
at least be refused. So every amount and every quantity goes through `cents()`,
and the records in section 5.20 are typed "Decimal" in their own dictionary
while being integers in their own examples — a contradiction worth one question
to them, resolved here in favour of the examples.

A PHARMACY CLAIM IS ONE SERVICE WITH MEDICINES UNDERNEATH IT

Not a list of lines. A dispensing is a single service of type S, "script fill",
whose own money is zero, carrying one consumable per medicine, each with its
own quantity, days' supply, dispensed date, diagnosis and money. A line with a
tariff code and no NAPPI is a service in its own right, type T, which is how a
dispensing fee or a consultation travels. One claim can hold both.

THREE WAYS A CLAIM PROVES WHO IT WAS FOR

Their section 6.3, and a vendor is required to support all three:

  biometric   a print on this claim, type FPI
  bypass      type BR carrying the literal WRKFW, allowed per provider, logged
  link        no biometric object at all, which the funder resolves against a
              verification in the last 12, 24 or 36 hours, or against the
              beneficiary being a child or having no readable prints

Which one is used is decided by what the caller supplied and never guessed:
a print makes it the first, a stated reason makes it the second, and neither
makes it the third.
"""
from __future__ import annotations

from datetime import date, datetime

#: Record 01 field 1. Their dictionary says 2.1; every sample they supply sends
#: 2.2, including the pharmacy one. The samples are what has been run.
WIRE_VERSION = "2.2"

#: Record 01 field 2. Their section 6.5 and their Record 01 dictionary: a
#: claim, a reversal, and the two ways a claim already filed can be changed
#: rather than cancelled and refiled.
#:
#: WHY AM AND ADD ARE WORTH HAVING. Without them the only way to correct a
#: filed claim is to reverse it and send a new one, which leaves two documents
#: at the funder for one dispensing and a gap in between where a pharmacy that
#: has handed over medicine is owed nothing. Their own format has one message
#: for it, linked to the original by `transactionLink`.
CLAIM = "CL"
REVERSAL = "RV"
AMENDED = "AM"
ADDED_LINES = "ADD"

#: The types that must name the claim they are about. A reversal with no
#: original is a reversal of nothing; an amendment with no original is just a
#: second claim wearing a different word.
ABOUT_AN_EARLIER_CLAIM = (REVERSAL, AMENDED, ADDED_LINES)

#: Their section 5.21. What the funder decided, and what it means for the money.
#:
#: The distinction that matters to a pharmacy is between a claim that will not
#: be paid and one that has not been paid yet. D is pended: a human at the
#: funder has to look at it, the amount is zero today and may not be tomorrow,
#: and treating it as a rejection writes off money that is still coming.
RESPONSE = {
    "A": ("APPROVED", "Accepted in full"),
    "P": ("PARTIAL", "Accepted in part"),
    "D": ("PENDED", "Held for a person at the funder to look at"),
    "S": ("SETTLED", "Settled in a payment run"),
    "R": ("REJECTED", "Rejected"),
    "Z": ("REVERSED", "Reversed off the funder's system"),
    "Y": ("REVERSAL_FAILED", "The funder could not reverse it"),
}

#: What we put in place of a biometric template, so the record says that
#: something was taken out rather than that there was nothing there.
TAKEN_OUT = "(a print was here and is not kept)"

#: Their 4.5: "biometricSignature | B64 600 | Base64-encoded biometric data".
PRINT_FIELD = "biometricSignature"
#: Their 9.9 echoes the one we sent back inside `patient.biometricData`, and
#: `_biometric` above is what puts it there in the first place.
PRINT_HOLDER = "biometricData"
#: `biometricData.type` values that are NOT a print.
#:
#: BR is the bypass, and its `data` carries the literal "WRKFW" - five
#: characters, and the evidence that an override was sent. First Mutual
#: refuse claims over exactly that, so removing it would delete the record of
#: the thing being argued about.
NOT_A_PRINT = ("BR",)
#: The literal their switch reads as "retrospective billing, allowed for this
#: provider". Not an abbreviation to fill in, and five characters long.
BYPASS_TOKEN = "WRKFW"
#: Longer than any token they use and far shorter than any template.
LONGEST_TOKEN = 40


def without_prints(value):
    """The same structure with every biometric template taken out of it.

    WHY THE REPLY IS KEPT AT ALL, AND WHY NOT ALL OF IT

    A funder's answer used to be summarised into a status, a figure and a
    sentence, and the reply itself dropped. So when the per-line verdict
    turned out to be wrong - three medicines stored as PAID on a claim that
    was rejected whole - the claims already answered could not be read again,
    because what survived was our reading of them and not their words. A
    dispute with a funder is argued from what the funder said.

    A PRINT IS THE ONE PART THAT IS NOT KEPT. It exists for the length of one
    request and is never written down, which is why there is nowhere to fetch
    one from. Their reply echoes the print we sent, and our own request
    carries it, so both directions are put through this before anything is
    stored. The row then says a print was there, which is itself worth
    knowing, without holding the print.

    Returns a new structure; the original is not touched.
    """
    if isinstance(value, dict):
        out = {}
        for key, item in value.items():
            if key == PRINT_FIELD and _looks_like_a_print(item):
                out[key] = TAKEN_OUT
            elif key == PRINT_HOLDER and isinstance(item, dict):
                out[key] = _without_the_print(item)
            else:
                out[key] = without_prints(item)
        return out
    if isinstance(value, list):
        return [without_prints(item) for item in value]
    return value


def _looks_like_a_print(value) -> bool:
    """Whether this is a template rather than one of their short tokens."""
    return isinstance(value, str) and len(value) > LONGEST_TOKEN


def _without_the_print(block: dict) -> dict:
    """One `biometricData` object, with the template out and the rest kept.

    The type, the override indicator and the override reason all stay: they
    are how anybody later tells a bypassed claim from a signed one, and that
    is the distinction funders refuse claims over.
    """
    if str(block.get("type") or "").strip().upper() in NOT_A_PRINT:
        return dict(block)
    data = block.get("data")
    if _looks_like_a_print(data):
        return {**block, "data": TAKEN_OUT}
    return dict(block)


#: Record 09 field 9. A dispensary line.
DISPENSARY = "D"
#: Record 06 field 6 and Record 09: units rather than days or kilometres.
UNITS = "U"
#: Their default, and a pharmacy's: the funder pays the pharmacy.
PROVIDER = "P"


class Short(ValueError):
    """A claim that cannot be sent because something compulsory is absent.

    Carries the field in the words a dispenser would use, not the words NH263
    uses, because the person who has to supply it is looking at a patient
    record and not at a specification.
    """


def cents(amount) -> int:
    """Money or a quantity, as the integer they expect. See the note above."""
    return int(round(float(amount or 0) * 100))


def stamp(when) -> str:
    """Their Timestamp: yyyymmddhhmmss."""
    if isinstance(when, str):
        return when
    if isinstance(when, datetime):
        return when.strftime("%Y%m%d%H%M%S")
    if isinstance(when, date):
        return when.strftime("%Y%m%d") + "000000"
    return datetime.now().strftime("%Y%m%d%H%M%S")


def day(when) -> str:
    """Their Date: yyyymmdd."""
    if isinstance(when, str):
        # An ISO date from JSON. Their own member lookup replies in this form
        # while their dictionary asks for the other, so both are accepted and
        # only one is ever sent.
        return when.replace("-", "")[:8]
    if isinstance(when, (datetime, date)):
        return when.strftime("%Y%m%d")
    return ""


def gender(value: str) -> str:
    """Record 15 field 5: M, F or U, and U is a real answer rather than a gap."""
    first = (value or "").strip().upper()[:1]
    return first if first in ("M", "F") else "U"


def _diagnosis(code: str) -> list:
    code = (code or "").strip().upper()
    return [{"stage": "P", "codeSet": "ICD", "code": code}] if code else []


# ---------------------------------------------------------------------------
# Our claim into theirs
# ---------------------------------------------------------------------------

def build(payload: dict, funder, *, transaction_number: str,
          system_identifier: str, software_identifier: str,
          test_indicator: str, destination_code: str = "",
          kind: str = CLAIM, reverses: str = "") -> dict:
    """The whole request body, ready to be posted to /api/claim/process."""
    header = payload.get("transaction_header") or {}
    provider = payload.get("provider_details") or {}
    patient = payload.get("patient_details") or {}
    clinical = payload.get("clinical_data") or {}
    prescribed_by = payload.get("prescriber_details") or {}
    totals = payload.get("totals") or {}
    lines = payload.get("claim_lines") or []
    currency = (totals.get("currency") or funder.currency_code or "USD").upper()

    practice = str(provider.get("ahfoz_number") or "").strip()
    if not practice:
        raise Short("the pharmacy's own AHFoZ provider number, which every "
                    "claim is filed under. It goes on the company profile, "
                    "beside the registration and VAT numbers, or on a branch "
                    "that has one of its own")
    if not patient.get("first_name"):
        raise Short("the patient's first name")
    if not patient.get("date_of_birth"):
        raise Short("the patient's date of birth, which the funder matches "
                    "the beneficiary on. It is not on the patient's record "
                    "here, and the funder's own member lookup did not supply "
                    "one either - so either the membership number is wrong or "
                    "the date has to go on the patient")
    if not lines:
        raise Short("at least one line to claim for")
    # A REVERSAL OR AN AMENDMENT WITHOUT ITS ORIGINAL IS A NEW CLAIM. Their
    # field 8 is what ties one to the other, and a funder that receives an AM
    # linked to nothing has been sent a second claim for the same medicine.
    # Caught here rather than at their end, because their answer to it is a
    # paid duplicate and not an error.
    if kind in ABOUT_AN_EARLIER_CLAIM and not str(reverses or "").strip():
        raise Short(f"the claim number this {kind} is about - their field 8 "
                    f"links it to the claim already filed, and without it the "
                    f"funder would read this as a second claim for the same "
                    f"medicine")

    fund = (funder.switch_fund_code or "").strip()
    submission = (getattr(funder, "switch_submission_code", "") or "").strip()
    if not fund:
        raise Short(f"the fund code NH263 knows {funder.name} by, which is not "
                    f"recorded against this funder")

    services, consumables = _services(lines, clinical, currency,
                                      referring=_referring(prescribed_by))
    when = stamp(header.get("timestamp"))

    request = {
        "transaction": {
            "versionNumber": WIRE_VERSION,
            "type": kind,
            "number": transaction_number,
            # THEIR FIELD 4, AND IT IS THE SUBMISSION CODE
            #
            # "A predefined code provided by NH263", and their own pharmacy
            # sample puts the fund code here, which is what this software sent
            # until 18 October 2026. Their switch refuses it: NX0102 "Invalid
            # destination code: 'ALHUZW'". Asked with every code we hold for
            # the same fund and with the obvious names for the switch itself -
            # AHA the funder, ALHMZW another fund, NEXUS, HEALTH263, NH263,
            # RX5000, ZW, and null - exactly one was accepted:
            #
            #   ALHUZWA  the SUBMISSION code, and the claim pended
            #
            # So the route is what goes here, not the fund. The fund still
            # travels on the claim; it is the submission code that says where
            # to send it, which is also why their member lookup and their
            # documents API ask for the submission code and not the fund.
            "destinationCode": destination_code or submission or fund,
            "softwareIdentifier": software_identifier,
            "originalSoftwareIdentifier": None,
            "dateTime": when,
            # Field 8, and only on an amendment or a reversal: the claim being
            # undone. Sending it on an ordinary claim would link it to nothing.
            "transactionLink": reverses or None,
            "testClaimIndicator": test_indicator,
            "countryISOCode": "ZW",
            "timeZone": "Africa/Harare",
        },
        "provider": {
            "role": "SP",
            "practiceNumber": practice,
            # Their field 3, optional, and null where the pharmacy is not part
            # of a group. Sent as null rather than "" on purpose: their own
            # sample writes null for a provider with no group, and an empty
            # string in a field typed AN 13 has been read as a value by at
            # least one of their validators before - see the idType note in
            # `claim_switch.FROM_THE_FUNDER`.
            "groupPracticeNumber": (str(provider.get("group_practice_number")
                                        or "").strip() or None),
            "practiceName": provider.get("facility_name") or "",
            "contact": None,
            "country": None,
        },
        "member": {
            "medicalSchemeNumber": str(patient.get("policy_number") or "").strip(),
            # Their Record 03 field 2 is compulsory and we do not ask a caller
            # for it: the funder row already knows what the scheme is called,
            # and asking twice is how the two come to disagree.
            "medicalSchemeName": funder.name,
            "medicalSchemePlan": None,
            "medicalSchemeOption": None,
            "personal": None,
        },
        "patient": {
            "dependantCode": str(patient.get("dependent_code") or "00").strip(),
            "newBornIndicator": "N",
            "personal": {
                "title": patient.get("title") or None,
                "surname": patient.get("last_name") or None,
                "firstName": patient.get("first_name"),
                "initials": (patient.get("initials")
                             or (patient.get("first_name") or " ")[:1].upper()),
                "gender": gender(patient.get("gender")),
                "idNumber": patient.get("id_number") or None,
                "idType": patient.get("id_type") or None,
                "dateOfBirth": day(patient.get("date_of_birth")),
            },
        },
        "claimHeader": {
            "claimNumber": (payload.get("claim_number") or transaction_number),
            "claimDateTime": when,
            "totalServices": len(services),
            # Their Record 05 field 4 says consumables excluding the
            # ingredients of a mixture, which is why this counts what was sent
            # rather than what was dispensed.
            "totalConsumables": consumables,
            "whomToPay": PROVIDER,
            "inHospitalIndicator": "N",
            "mvaIndicator": None,
            "iodIndicator": None,
            "accidentIndicator": None,
            "emergencyIndicator": None,
            "dateOfAccident": None,
            "wcaNo": None,
            "batchNumber": None,
            "batchDateTime": None,
            "authorisation": _authorisation(clinical),
            "admission": None,
            "discharge": None,
            "message": [],
            "totalValues": _money(totals.get("gross_amount"), currency),
        },
        "service": services,
    }

    biometric = _biometric(payload)
    if biometric is not None:
        request["patient"]["biometricData"] = biometric

    return {"request": request}


def _authorisation(clinical: dict) -> list:
    """Record 16. A referral number is the authorisation a pharmacy holds."""
    number = (clinical.get("referral_number") or "").strip()
    if not number:
        return []
    return [{"preAuthorisationNumber": None, "authorisationNumber": number,
             "authorisationDate": None}]


def carried_the_bypass(body: dict) -> bool:
    """Whether the request that was sent actually carried their override.

    READ BEFORE AN ANSWER IS TAKEN AS BEING ABOUT THE OVERRIDE. Their NX1222,
    "the claim was allowed without biometrics", is also what a linking claim
    carrying no override at all is answered with. So a funder cannot be
    recorded as having enabled a bypass for this pharmacy on the strength of
    that code alone - the claim it answered has to have had one on it.

    Takes the whole body `request_body` builds, print and all; reads one field
    and keeps nothing.
    """
    request = (body or {}).get("request")
    if not isinstance(request, dict):
        return False
    patient = request.get("patient")
    block = patient.get(PRINT_HOLDER) if isinstance(patient, dict) else None
    if not isinstance(block, dict):
        return False
    return (str(block.get("type") or "").strip().upper() in NOT_A_PRINT
            and str(block.get("data") or "").strip().upper() == BYPASS_TOKEN)


def _biometric(payload: dict) -> dict | None:
    """Which of their three claim modes this claim is, per section 6.3.

    Returns None for the linking rule, which is expressed by sending no
    biometric object at all rather than by sending an empty one.
    """
    reason = (payload.get("bypass_reason") or "").strip()
    block = payload.get("biometric") or {}
    template = (block.get("template") or "").strip() if isinstance(block, dict) else ""

    if template:
        return {
            # Their pharmacy and GP samples both send FPI for a fingerprint on
            # a claim, which is not one of the five codes their biometric API
            # lists (FIP, FIM, FIF, IIF, MOB). The claim API and the biometric
            # API are not using the same vocabulary; this follows the claim
            # samples, because this is a claim.
            "type": "FPI",
            "data": template,
            "overrideIndicator": "N",
            "overrideReason": "",
        }
    if reason and not payload.get("no_override"):
        # WRKFW is a literal, not an abbreviation to fill in: it is the token
        # their switch recognises as "retrospective billing, allowed for this
        # provider". The pharmacy's own reason travels beside it so the bypass
        # can be accounted for at this end too.
        return {"type": "BR", "data": BYPASS_TOKEN,
                "overrideIndicator": "Y", "overrideReason": reason[:40]}

    # A FUNDER THAT REFUSES OVERRIDES IS NOT SENT ONE.
    #
    # The bypass is not universally accepted and this was sending it
    # universally. Generation Health answer NX1222, "allowed without
    # biometrics, but may be checked by the funder"; First Mutual Health
    # answer code 143, "Biometric overrides not allowed, please resubmit
    # without selecting an override", and refuse the claim. On 25 October 2026
    # claim CLM261000038 was refused for exactly that and for nothing else -
    # the medicine, the member, the money and the provider were all accepted.
    #
    # Their message is an instruction and it says RESUBMIT WITHOUT IT, not
    # "take a print". So the claim goes with no biometric object, which is
    # their 6.3 linking mode. This is deliberately NOT the same thing as a
    # funder that verifies by fingerprint: that one refuses the dispensing at
    # the counter until a print is taken, which for a member their own funder
    # has never enrolled is a dead end rather than a fix.
    return None


def _money(gross, currency: str, *, nett=None, patient_pays=0) -> dict:
    """Record 19. Every field present, because a missing one reads as zero."""
    return {
        "grossAmount": cents(gross),
        "nettAmount": cents(nett) if nett is not None else None,
        "receiptAmount": None,
        "levyAmount": None,
        "discountAmount": None,
        "genericSurchargeAmount": None,
        "patientPayAmount": cents(patient_pays),
        "overChargeAmount": None,
        "containerFeeAmount": None,
        "dispensingFeeAmount": None,
        "professionalFeeAmount": None,
        "varianceAmount": None,
        "currency": currency,
    }


def _referring(prescribed_by: dict) -> list:
    """Record 02 for the practitioner who wrote the script, or no record.

    THE FIELD THEIR SPECIFICATION HAS NOT GOT, AND THE PROBE THAT HID IT

    On 18 October 2026 their claim endpoint answered every claim with NX0308
    "ReferralProviderNumber is required for claim.", and `ReferralProviderNumber`
    appears nowhere in their consolidated v1.4. For twenty attempts the message
    would not move: every spelling, every placement, five claim shapes and
    eight funds, the same sentence byte for byte.

    The invariance was the probe's own fault. Each attempt put an extra
    `ReferralProviderNumber` key inside the provider record it was testing, and
    their deserialiser silently discards a Record 02 carrying a property their
    schema does not define. The record was being thrown away before it was
    read, so of course nothing changed. Sent with their documented fields and
    nothing else, this is read and NX0308 goes away.

    What the field means was never in doubt. Referral on a claim is clinical,
    not commercial: their Record 02 Role list is SP service provider, DP
    dispensing, PR prescribing, RF referring, and on a pharmacy claim the
    referring practitioner is whoever wrote the prescription. Nothing in their
    format describes who introduced a vendor to NH263, and their switch has no
    concept of one.

    The header provider stays a single object - as a list their platform
    answers "Malformed JSON request" - so the prescriber goes under the
    service, which is the one place their format lets a provider repeat.

    A number their register does not know is answered NX0309, a warning, and
    the claim adjudicates anyway. So an out-of-date number on a doctor's record
    costs a message and not a claim; no number at all is the case this returns
    no record for, because the pharmacy's own number in the prescriber's place
    would be a false statement about who wrote the script.
    """
    number = str(prescribed_by.get("ahfoz_number") or "").strip()
    if not number:
        return []
    return [{
        "role": "RF",
        "practiceNumber": number,
        "practiceName": prescribed_by.get("name") or "",
        "contact": None,
        "country": None,
    }]


def _services(lines: list, clinical: dict, currency: str,
              *, referring: list | None = None) -> tuple[list, int]:
    """Our flat lines as their tree: medicines under one script fill, tariffs beside it."""
    fallback = clinical.get("primary_icd10") or ""
    medicines = [ln for ln in lines if (ln.get("nappi_code") or "").strip()]
    tariffs = [ln for ln in lines if not (ln.get("nappi_code") or "").strip()]

    services: list = []
    number = 0

    if medicines:
        number += 1
        consumables = []
        for position, line in enumerate(medicines, start=1):
            consumables.append(_consumable(line, position, fallback, currency))
        gross = sum(float(ln.get("total_price") or 0) for ln in medicines)
        services.append({
            "type": "S",                     # script fill
            "number": number,
            "codeSet": "OTHER",
            "code": None,
            "codeDescription": None,
            "chargeableUnit": UNITS,
            "chargeableQuantity": cents(1),
            "sectionType": None,
            # Their dictionary marks these compulsory and their own pharmacy
            # sample sends null for both. A real date cannot be wrong
            # information where a null is documented as not allowed, so the
            # date is sent. If their switch refuses it this is the one line to
            # change, and it is worth asking them which they meant.
            "serviceStartDateTime": stamp(_first_date(medicines)),
            "serviceEndDateTime": stamp(_first_date(medicines)),
            "externalReferenceNumber": None,
            "benefitCode": None,
            "benefitDescription": None,
            "numberOfConsumables": len(consumables),
            "identifier": None,
            "numberOfLaboratoryRecords": 0,
            "numberOfToothRecords": 0,
            "numberOfDentalLaboratoryRecords": 0,
            "numberOfOptometryRecords": 0,
            "whomToPay": PROVIDER,
            "updateIndicator": None,
            "authorisation": [],
            "procedure": [],
            "provider": list(referring or []),
            "diagnosis": _diagnosis(fallback),
            # The script fill itself holds no money: it is all on the medicines
            # underneath, which is how their own sample carries it and how the
            # funder adjudicates line by line.
            "subTotalValues": _money(0, currency, nett=0),
            "consumable": consumables,
            "laboratory": [],
            "toothDetail": [],
            "dentalLaboratory": [],
            "optometry": [],
            "message": [],
            "totalValues": _money(gross, currency, nett=gross),
        })

    for line in tariffs:
        number += 1
        amount = float(line.get("total_price") or 0)
        # A LINE WITH NO CODE AT ALL TAKES THE WHOLE CLAIM DOWN.
        #
        # A medicine with no NAPPI number is sent here as a tariff, and their
        # schema types a tariff's code as string15 with a minimum length of
        # one. An empty string is not a short code to them, it is a document
        # that does not parse - so their platform answers NX5000 "Unable to
        # parse the request message ... minLength '1' for type 'string15'",
        # and every other medicine on that claim is refused along with it,
        # for a reason that names no medicine and reads as a fault at their
        # end. Observed 24 October 2026 on a claim whose second line was a
        # product with no NAPPI number on its record.
        #
        # So it is refused here, before anything is sent, naming the medicine
        # and the field to put right. The catalogue is where that is fixed,
        # and the dispensary can take the line off and claim for the rest.
        if not str(line.get("tariff_code") or "").strip():
            # Written without a nested quote inside the braces: that is a
            # 3.12 grammar and this runs wherever the server is deployed.
            named = str(line.get("description") or "").strip()
            named = named or "one of the medicines"
            raise Short(f"a NAPPI number on {named}, or a tariff code in its "
                        f"place. Their claim gives every line a code and "
                        f"refuses the whole claim where one has none, so the "
                        f"other medicines on this script cannot go either "
                        f"until it is put right on the product's record.")
        services.append({
            "type": "T",                     # a tariff in its own right
            "number": number,
            "codeSet": "OTHER",
            "code": str(line.get("tariff_code") or "").strip(),
            "codeDescription": line.get("description") or None,
            "chargeableUnit": UNITS,
            "chargeableQuantity": cents(line.get("quantity") or 1),
            "sectionType": None,
            "serviceStartDateTime": stamp(line.get("service_date")),
            "serviceEndDateTime": stamp(line.get("service_date")),
            "externalReferenceNumber": None,
            "benefitCode": None,
            "benefitDescription": None,
            "numberOfConsumables": 0,
            # Their field 15, "could be used for internal mapping at provider",
            # and that is exactly what it is used for: the line number comes
            # back on the response and is how a funder's answer is put against
            # the right line of ours.
            "identifier": line.get("line_number"),
            "numberOfLaboratoryRecords": 0,
            "numberOfToothRecords": 0,
            "numberOfDentalLaboratoryRecords": 0,
            "numberOfOptometryRecords": 0,
            "whomToPay": PROVIDER,
            "updateIndicator": None,
            "authorisation": [],
            "procedure": [],
            "provider": list(referring or []),
            "diagnosis": _diagnosis(line.get("icd10_code") or fallback),
            "subTotalValues": _money(amount, currency, nett=amount),
            "consumable": [],
            "laboratory": [],
            "toothDetail": [],
            "dentalLaboratory": [],
            "optometry": [],
            "message": [],
            "totalValues": _money(amount, currency, nett=amount),
        })

    return services, sum(s["numberOfConsumables"] for s in services)


def _consumable(line: dict, position: int, fallback_icd: str, currency: str) -> dict:
    """Record 09. One dispensed medicine."""
    code = (line.get("nappi_code") or "").strip()
    amount = float(line.get("total_price") or 0)
    return {
        "type": "L",                         # a line, not a mixture ingredient
        "number": position,
        "codeSet": "N",                      # NAPPI
        "code": code,
        "description": line.get("description") or "",
        "ingredientNumber": None,
        "quantity": cents(line.get("quantity") or 0),
        # Their field 8 is compulsory. Zero here means nobody said, and saying
        # nothing is better than inventing thirty days: a funder reads this to
        # decide whether a repeat is early, and a wrong number is the kind of
        # refusal that takes a fortnight to understand.
        "daysSupply": int(line.get("supply_days") or 0),
        "sectionType": DISPENSARY,
        "benefitCode": None,
        "benefitDescription": None,
        "dispensedDate": day(line.get("service_date")),
        "whomToPay": PROVIDER,
        "identifier": line.get("line_number"),
        "updateIndicator": None,
        "authorisation": None,
        "diagnosis": _diagnosis(line.get("icd10_code") or fallback_icd),
        "message": None,
        "totalValues": _money(amount, currency, nett=amount),
    }


def _first_date(lines: list):
    for line in lines:
        if line.get("service_date"):
            return line["service_date"]
    # local time on purpose: a service date is the local day the medicine was
    # handed over, not an instant. Their claim carries `timeZone:
    # Africa/Harare` beside it, so Harare is what they are expecting - and at
    # 01:00 local, UTC would file the claim against yesterday.
    return datetime.now()


# ---------------------------------------------------------------------------
# Their answer into ours
# ---------------------------------------------------------------------------

def read(reply: dict, payload: dict) -> dict:
    """What the funder decided, in the gateway's own vocabulary.

    Returns the pieces `SwitchResult` is made of. Building the dataclass is left
    to the adapter so this module does not import the gateway that imports it.
    """
    body = _unwrap(reply)
    response = body.get("response") or {}
    head = response.get("claimHeaderResponse") or {}
    code = str(head.get("responseCode") or "").strip().upper()
    known = code in RESPONSE
    status, meaning = RESPONSE.get(
        code, ("REJECTED", f"Nexus answered with response code "
                           f"{code or 'nothing at all'}, which this software does "
                           f"not recognise. Treated as a rejection, and worth "
                           f"asking NH263 about."))

    totals = head.get("totalValues") or {}
    # Nett is what the funder will pay. On a pended claim it is nought and that
    # is not a rejection: see the note on RESPONSE above.
    approved = _amount(totals.get("nettAmount"))

    # BOTH PLACES THEY PUT MESSAGES, AND EACH SENTENCE ONCE. See `_once`:
    # BonVie sends its refusal in the header and in the transaction both.
    messages = _once(_messages(head.get("message"))
                     + _messages(response.get("message")), _one_sentence)
    said = "; ".join(m for m in messages if m)
    # AND THE SAME SENTENCES WITH NOTHING OF OURS MIXED INTO THEM.
    #
    # `said` has been through `_messages`, which rewrites a refusal into words
    # somebody at a counter can act on and keeps theirs in brackets behind it.
    # That is the right text for a dispenser and the wrong text for a screen
    # whose whole job is to show what NH263 sent: a conformance pack cannot
    # quote a sentence this software wrote. So their descriptions are kept
    # beside it, exactly as they arrived and in their order, said once each.
    their_message = "; ".join(_once(
        [str(m.get("description") or "").strip()
         for m in list(head.get("message") or [])
         + list(response.get("message") or [])
         if isinstance(m, dict) and str(m.get("description") or "").strip()],
        _one_sentence))
    # WHY A REJECTION IS NOT TOLD IN EVERY WORD THEY SENT.
    #
    # Their messages carry a type: R is a refusal they have decided, W a
    # warning, I something informational. Every test claim comes back carrying
    # "Transaction processed in test environment", and a rejection reason that
    # opens with that buries the one sentence a dispenser has to act on. So the
    # reason prefers their refusals and warnings, and `message` still carries
    # everything they said.
    #
    # AND A WARNING IS NEVER WHAT STOPPED A CLAIM. Taken in arrival order, a
    # reply whose first message was a W about the prescriber opened the
    # rejection reason with a sentence that ends "The claim went on" - above a
    # red Rejected badge, with the refusal itself four clauses later. Their R
    # is the decision; their W is something they did anyway. So the refusals
    # come first and the warnings follow them.
    pointed = "; ".join(_once(
        _messages(head.get("message"), kinds=("R",))
        + _messages(response.get("message"), kinds=("R",))
        + _messages(head.get("message"), kinds=("W",))
        + _messages(response.get("message"), kinds=("W",)), _one_sentence))
    # AN UNRECOGNISED CODE IS SAID OUT LOUD, even where the funder sent words of
    # its own. Their words describe the claim; the unknown code describes their
    # platform having moved, and that is the part somebody here has to act on.
    # Letting the funder's sentence stand alone hides it completely.
    if not known:
        said = f"{meaning} It also said: {said}" if said else meaning

    transaction = response.get("transactionResponse") or {}
    # THE CLAIM'S VERDICT GOES DOWN TO THE LINES. `pointed` is their
    # refusals first and warnings after, which is the sentence a line
    # with nothing of its own should carry.
    lines = _lines(response, payload, outcome=status,
                   claim_said=pointed or said or meaning)

    return {
        "capture": capture(body, payload, head, lines, meaning),
        "reference": str(transaction.get("number") or "").strip(),
        # Their referenceNumber is per consumable rather than per claim, so the
        # claim's own funder reference is the authorisation number where there
        # is one and the first line's reference where there is not. A pharmacy
        # chasing a payment quotes whichever the funder's own letter quotes.
        "funder_reference": (str(head.get("authorisationNumber") or "").strip()
                             or _first_reference(lines)),
        "status": status,
        "approved": approved,
        "lines": lines,
        "message": said or meaning,
        #: Their own sentences and nothing else, empty where they sent none.
        #: `message` above falls back to our wording for the response code,
        #: and a screen cannot tell the two apart from that field alone.
        "their_message": their_message,
        "rejection_reason": (pointed or said or meaning) if status in (
            "REJECTED", "REVERSAL_FAILED") else None,
        "response_code": code,
    }


def capture(body: dict, payload: dict, head: dict, lines: list,
            meaning: str) -> dict:
    """The claim capture result, whole, the way a funder's own screen shows it.

    WHY THIS EXISTS BESIDE `read`

    `read` answers the gateway's question - did it go through, how much, and
    what do I tell the dispenser. One status, one figure, one sentence. The
    pharmacist's questions come half an hour later and none of them fit in
    that shape: which line was cut, by how much, what the warning on it was,
    what transaction number to quote on the telephone, whether this funder is
    the one that wants the prescription linked within the hour.

    Every one of those arrived in the same reply and was dropped on the floor,
    so the only way to see a capture result was to open the funder's own
    portal and find the claim again - on a different machine, in a browser,
    while a patient waited.

    THE REQUEST IS HALF OF IT. The reply names amounts and codes; what those
    codes ARE - this medicine, this member, this practice - is in what we
    sent. Both halves are read here so the screen never has to join them, and
    so a claim can still be shown when the funder's row is all that survives.

    Nothing here is required. A funder that answers with a bare response code
    produces a capture with empty sections, and the screen says which of them
    is empty in words rather than drawing a blank table.
    """
    response = body.get("response") or {}
    transaction = response.get("transactionResponse") or {}
    provider = payload.get("provider_details") or {}
    patient = payload.get("patient_details") or {}
    totals = head.get("totalValues") or {}
    sent = {int(row["line_number"]): row
            for row in (payload.get("claim_lines") or [])
            if str(row.get("line_number") or "").strip().isdigit()
            or isinstance(row.get("line_number"), int)}

    out = []
    for line in lines:
        row = sent.get(line.get("line_number")) or {}
        # Their figure for the patient's share, and ours where the refusal
        # settles it without them. See the note on `patient_pays` below.
        theirs_to_pay = line.get("patient_pays")
        ours_to_pay = (row.get("total_price")
                       if (line.get("status") == "REJECTED"
                           and not line.get("approved_amount"))
                       else None)
        # THEIR NOUGHT IS AN ANSWER ON A LINE THEY PAID, AND NOT ON ONE THEY
        # REFUSED.
        #
        # Read as merely falsy, their nought fell through to `ours_to_pay` -
        # which is None on a line they paid - and the Patient pays column
        # said "not said" about a medicine the funder had just covered in
        # full. Observed on CLM261100024, 10 November 2026: Alliance approved
        # the ciprofloxacin and the cannula, sent patientPayAmount nought
        # against both, and the screen reported that nobody had been told who
        # pays for them. Nought to pay is precisely what they said.
        #
        # A refusal is the one place the old reading was right. A funder that
        # allows nothing on a line and then puts nought against the patient
        # has not answered the question the till is asking, so this
        # pharmacy's own price stands there and is marked as ours below.
        theirs_said = theirs_to_pay is not None and not (
            ours_to_pay is not None and not theirs_to_pay)
        out.append({
            "line_number": line.get("line_number"),
            "code": row.get("nappi_code") or "",
            "description": row.get("description") or "",
            "icd10": row.get("icd10_code") or "",
            # WHAT THE LABEL SAID, from what we sent and not from their reply.
            # This screen is the last place the basket exists, and a basket
            # copied off it used to come back wordless.
            "directions": row.get("directions") or "",
            "quantity": row.get("quantity"),
            "gross": row.get("total_price"),
            # WHAT THEY PRICED IT AT, where that is not what was asked for.
            # Their gross is the amount they adjudicated against; ours is the
            # amount billed. Equal on almost every line and the whole story on
            # the one that was cut.
            "their_gross": line.get("gross"),
            "nett": line.get("approved_amount"),
            # WHO PAYS FOR A MEDICINE THE FUNDER REFUSED, WHICH IS NOT A
            # QUESTION THEY ANSWER.
            #
            # Observed on CLM261000058, 26 October 2026. First Mutual refused
            # the claim whole and sent no patientPayAmount against either
            # line, so this column read "not said" on both of them while the
            # till in front of the patient was collecting USD 1.56. Their
            # silence is about what THEY will pay. What the patient pays
            # follows from the refusal and from this pharmacy's own price,
            # and both of those are known here.
            #
            # SAID AS OURS, NOT SMUGGLED INTO THEIRS. `patient_pays_is_ours`
            # is what marks it, so the screen can show a figure without
            # attributing it to a funder who never gave one - which is the
            # same mistake in the other direction as quoting their nought.
            "patient_pays": theirs_to_pay if theirs_said else ours_to_pay,
            "patient_pays_is_ours": bool(ours_to_pay is not None
                                         and not theirs_said),
            "status": line.get("status") or "",
            "said": line.get("msg") or "",
            # WHETHER THE FUNDER ANSWERED THIS LINE, and whether the sentence
            # against it is its own or the claim's. A screen that cannot tell
            # those apart has to choose between saying nothing and saying
            # something it cannot stand behind, and it said PAID.
            "answered": bool(line.get("answered")),
            "said_is_about_the_claim": bool(line.get("msg_is_about_the_claim")),
            "funder_reference": line.get("funder_reference") or "",
            # The rest of their Total Values for this line, under our labels.
            # Zeroes included: the screen decides what to draw, and a funder
            # that answered zero levy has answered.
            "values": [
                {"name": label, "amount": (line.get("values") or {}).get(name, 0.0)}
                for name, _, label in LINE_VALUES
            ],
        })

    # AND THE SAME AT THE HEADER, where the figure is the whole claim.
    #
    # Their nought was being printed as "Patient pays 0.00" under a refusal,
    # which reads as nobody owing anything on a dispensing the patient is
    # paying for in full. `asked_for` is what this pharmacy billed - the sum
    # of the lines as they were sent - and it is the patient's share exactly
    # when the funder has refused and named no share of their own.
    outcome = RESPONSE.get(str(head.get("responseCode") or "").strip().upper(),
                           ("REJECTED", ""))[0]
    refused = outcome in ("REJECTED", "REVERSAL_FAILED")
    asked_for = round(sum(float(row.get("total_price") or 0)
                          for row in (payload.get("claim_lines") or [])), 2)
    their_share = _amount(totals.get("patientPayAmount"))
    ours_at_the_till = bool(refused and not their_share and asked_for)

    return {
        # Their General panel, in their own order, because a pharmacist
        # reading this beside the funder's portal is comparing two screens.
        # THE KEY IS `ahfoz_number`. This read `practice_number`, which
        # `claim_switch.provider_at` has never returned, so the Practice line
        # on every capture result was empty - on the one screen whose job is
        # to be read beside NH263's own, where the practice number is the
        # first thing the two are matched on.
        "provider_number": str(provider.get("ahfoz_number") or "").strip(),
        "group_practice_number": str(provider.get("group_practice_number")
                                     or "").strip(),
        "claim_number": str((head.get("claimNumber")
                             or payload.get("claim_number") or "")).strip(),
        "captured_at": str(transaction.get("dateTime")
                           or head.get("claimDateTime") or "").strip(),
        "member_number": str(patient.get("policy_number") or "").strip(),
        "suffix": str(patient.get("dependent_code") or "").strip(),
        "transaction_number": str(transaction.get("number") or "").strip(),
        "response_code": str(head.get("responseCode") or "").strip().upper(),
        "response_said": meaning,
        "authorisation": str(head.get("authorisationNumber") or "").strip(),
        "totals": {
            "currency": str(totals.get("currency") or "").strip(),
            "gross": _amount(totals.get("grossAmount")),
            "nett": _amount(totals.get("nettAmount")),
            "patient_pays": (asked_for if ours_at_the_till
                             else their_share),
            #: Whether the line above is this pharmacy's figure rather than
            #: the funder's. See `ours_at_the_till`.
            "patient_pays_is_ours": ours_at_the_till,
            #: What was billed, which is what "Claimed" means. Their echo of
            #: it is nought on a refusal, and a claim screen that says
            #: nothing was claimed is wrong about the one figure it is
            #: certain of.
            "asked_for": asked_for,
            "levy": _amount(totals.get("levyAmount")),
            "dispensing_fee": _amount(totals.get("dispensingFeeAmount")),
            "professional_fee": _amount(totals.get("professionalFeeAmount")),
            "discount": _amount(totals.get("discountAmount")),
        },
        # ALL TWELVE OF THEIR HEADER VALUES, UNDER THE SAME LABELS THE LINES
        # USE, and only the ones they actually filled in.
        #
        # Four of the twelve were read and the other eight thrown away, so a
        # claim cut at the header had nowhere to say what took the money off
        # it - no levy, no overcharge, no generic surcharge, no variance -
        # and the screen showed a smaller number than was asked for with no
        # account of the difference anywhere on it. Where the funder does
        # explain the cut, this is where the explanation is.
        "header_values": [
            {"name": label, "amount": _maybe_amount(totals.get(field))}
            for _, field, label in LINE_VALUES
        ],
        # WHETHER THEIR MONEY COMES BACK PER MEDICINE AT ALL.
        #
        # Alliance Health Options answer line by line; BonVie adjudicate the
        # service and send noughts beneath it. The screen cannot tell those
        # apart from the rows alone - both look like a table of blanks - and
        # a dispenser reading blanks under a claim that was paid assumes the
        # software lost something. It is said once, in words, instead.
        "money_per_line": any(line.get("approved_amount") is not None
                              or line.get("gross") is not None
                              for line in lines),
        # WHICH OF THEIR THREE CLAIM MODES THIS CLAIM WENT ON.
        #
        # Their own claim print carries "Bio Status: Patient (Biometrically
        # Signed)" at the top, and it is the first thing a funder looks at
        # when they dispute one. It is ours to say rather than theirs: it is
        # decided by what the counter supplied - see `_biometric` - so it is
        # read off what was sent rather than inferred from what came back.
        # Blank is their linking mode, and a funder that refuses overrides is
        # sent on it however good a bypass reason this dispensary has - so the
        # reason alone no longer says the claim was bypassed.
        "biometric": ("signed" if (payload.get("biometric") or {}).get("template")
                      else "bypass" if ((payload.get("bypass_reason") or "").strip()
                                        and not payload.get("no_override"))
                      else ""),
        "messages": _once(_message_rows(head.get("message"))
                          + _message_rows(response.get("message")),
                          _one_message),
        "lines": out,
    }


#: What their message types mean to somebody reading the screen. Their R is a
#: refusal they have already decided and W is a warning they have acted on -
#: an amount cut to a tariff is a W - so the two are not the same colour.
MESSAGE_KIND = {"R": "refused", "W": "warning", "I": "information"}


def _message_rows(block) -> list:
    """Their messages as rows rather than as one joined sentence.

    `_messages` exists for the one line a toast carries. This keeps the code
    beside the words, because the code is what a pharmacy quotes to NH263 and
    what tells one "please link the prescription" apart from another.
    """
    from . import nexus

    if isinstance(block, str):
        said = block.strip()
        return [{"code": "", "kind": "information", "said": said,
                 "theirs": said}] if said else []
    if not isinstance(block, list):
        return []

    rows = []
    for entry in block:
        if not isinstance(entry, dict):
            said = str(entry).strip()
            if said:
                rows.append({"code": "", "kind": "information",
                             "said": said, "theirs": said})
            continue
        code = str(entry.get("code") or "").strip()
        theirs = str(entry.get("description") or "").strip()
        kind = str(entry.get("type") or "").strip().upper()
        known = nexus.MESSAGES.get(code) or nexus.MESSAGES.get(code.upper())
        ours = known[1] if known else ""
        rows.append({
            "code": code,
            "kind": MESSAGE_KIND.get(kind, "information"),
            # Ours for the two kinds somebody has to act on, theirs for the
            # rest - the same rule `_messages` follows, and for the same
            # reason: our table explains their codes to whoever maintains this
            # software, which is not what a counter needs to read.
            "said": (ours if kind in ("R", "W") and ours else theirs) or ours,
            "theirs": theirs,
        })
    return rows


def _unwrap(reply: dict) -> dict:
    """Find the claim inside however many envelopes it arrived in.

    Their replies come wrapped three different ways across their own examples:
    bare, inside `data`, and inside `body.data`. All three are unwrapped,
    because a pharmacy should not see "no response code" because a gateway in
    front of theirs added a layer.
    """
    if not isinstance(reply, dict):
        return {}
    seen = reply
    for _ in range(4):
        if "response" in seen:
            return seen
        for key in ("body", "data"):
            inner = seen.get(key)
            if isinstance(inner, dict):
                seen = inner
                break
        else:
            return seen
    return seen


def _amount(value) -> float:
    """One of their integers back into money. Absent reads as nought.

    For arithmetic. Anything that is going to be SHOWN wants `_maybe_amount`
    instead, because nought and "they did not say" are different answers and
    only one of them is about this pharmacy's money.
    """
    if value in (None, ""):
        return 0.0
    try:
        return round(float(value) / 100.0, 2)
    except (TypeError, ValueError):
        return 0.0


def _maybe_amount(value):
    """The same, except that a field they left out stays missing.

    THE SCREEN READS THIS ONE. A funder that sends no levy has not charged a
    levy of nought - it has said nothing about levies - and the difference is
    the whole of what a dispenser is trying to work out when a claim comes
    back short. Null travels to the screen, which says "not said" rather than
    printing a figure nobody ever gave.
    """
    if value in (None, ""):
        return None
    try:
        return round(float(value) / 100.0, 2)
    except (TypeError, ValueError):
        return None


def _once(items: list, key) -> list:
    """The same list with anything already said dropped.

    A FUNDER SAYS THE SAME THING IN TWO PLACES AND MEANS IT ONCE.

    BonVie's refusal of CLM261000045 on 25 October 2026 carried code 100,
    "Claim has been rejected, suspected for duplicate request", in
    `claimHeaderResponse.message` AND again in the transaction's own `message`.
    Both are read, because either one alone would miss a funder that uses the
    other, and the two were then joined: the claim panel said "suspected for
    duplicate request.; ...suspected for duplicate request." and the refusal
    appeared twice in the list beneath it. A pharmacist reading that counts two
    problems and goes looking for the second one.

    Judged on the code and on their own words rather than on ours, so the same
    refusal written out by our own table is still only said once.
    """
    seen = set()
    out = []
    for item in items:
        mark = key(item)
        if not mark or mark in seen:
            continue
        seen.add(mark)
        out.append(item)
    return out


def _one_sentence(said: str) -> str:
    """A message's own text, as the thing to compare two messages on."""
    return " ".join((said or "").split()).strip().lower()


def _one_message(row: dict) -> tuple:
    """A message row's identity: their code and their own words."""
    if not isinstance(row, dict):
        return ("", _one_sentence(str(row)))
    return ((row.get("code") or "").strip().upper(),
            _one_sentence(row.get("theirs") or row.get("said")))


def _messages(block, *, kinds=()) -> list:
    """Their message descriptions, optionally only the types asked for.

    An entry with no type at all is kept whatever is asked for: several of
    their own samples send a bare string, and a message that does not say what
    kind it is cannot be ruled out of a rejection.

    IN OUR WORDS WHERE WE HAVE THEM, AND THEIRS WHERE WE DO NOT.

    `nexus.MESSAGES` is a table of their codes written out as the thing to go
    and do, built from what their platform actually answered rather than from
    their specification. None of it was reaching anybody: this took their
    `description` verbatim, so the sentence that arrived at a counter was
    "ReferralProviderNumber is required for claim." - a field name from a
    document the pharmacist has never seen, naming nothing they can fill in.
    What the table says for the same code is that the claim did not name the
    practitioner who prescribed the medicine, and that the number is on the
    doctor's record.

    Their own text is kept alongside, in brackets, and never dropped: it is
    what a pharmacy quotes back to NH263 on the telephone, and a support call
    where the two sides cannot say the same sentence is a long one.
    """
    from . import nexus

    def say(code: str, description: str, kind: str = "") -> str:
        code = (code or "").strip()
        description = (description or "").strip()
        known = nexus.MESSAGES.get(code) or nexus.MESSAGES.get(code.upper())
        if not known:
            return description
        ours = known[1]
        # ONLY WHERE SOMEBODY HAS TO DO SOMETHING.
        #
        # A refusal and a warning are the messages that cost a pharmacy money
        # and name a thing to go and fix, and those are worth rewriting: "the
        # claim did not name the practitioner who prescribed the medicine"
        # against "ReferralProviderNumber is required for claim".
        #
        # An informational message is not. Their own text is used for those,
        # because this table was written to explain their codes to whoever
        # maintains this software and some of it reads as exactly that - the
        # entry for APID glosses what the code is for, which is useful in a
        # source file and no use at all on a counter screen. Their text is at
        # least literally what the switch said.
        if kind not in ("R", "W"):
            return description or ours
        if not description or description.lower() in ours.lower():
            return ours
        # Theirs in brackets, never dropped: it is what a pharmacy quotes back
        # to NH263 on the telephone, and a support call where the two sides
        # cannot say the same sentence is a long one.
        return f"{ours} ({description})"

    if isinstance(block, list):
        out = []
        for entry in block:
            if not isinstance(entry, dict):
                out.append(str(entry).strip())
                continue
            kind = str(entry.get("type") or "").strip().upper()
            if kinds and kind and kind not in kinds:
                continue
            out.append(say(str(entry.get("code") or ""),
                           str(entry.get("description") or ""), kind))
        return out
    if isinstance(block, str):
        return [block.strip()]
    return []


def _lines(response: dict, payload: dict, *, outcome: str = "",
           claim_said: str = "") -> list:
    """Their nested answer, flattened back onto the lines we sent.

    Matched on their own line number, then on `identifier`, then on position
    where a funder echoed neither. Without that the money comes back correct
    in total and attached to the wrong medicines, which is worse than not
    attaching it at all.

    `outcome` and `claim_said` are the CLAIM's verdict and the claim's own
    refusal, carried down so a line the funder did not answer separately can
    say what happened to it instead of claiming to have been paid. Their 6.2
    says the funder "may accept, partially accept, or reject", so a line is
    the unit a pharmacy argues about and it has to be able to speak.
    """
    sent = {int(ln["line_number"]): ln for ln in (payload.get("claim_lines") or [])
            if str(ln.get("line_number") or "").strip().isdigit()
            or isinstance(ln.get("line_number"), int)}
    out: list = []
    position = 0

    for service in response.get("serviceResponse") or []:
        consumables = service.get("consumableResponse") or []
        if consumables:
            for entry in consumables:
                position += 1
                out.append(_line(entry, sent, position,
                                 outcome=outcome, claim_said=claim_said))
        else:
            position += 1
            out.append(_line(service, sent, position,
                             outcome=outcome, claim_said=claim_said))
    return out


#: Their Total Values record, which is the SAME twelve fields on a claim
#: header, a service and a consumable. Read whole because a line that was cut
#: says WHY in these figures - a levy, a discount, a surcharge for dispensing
#: the brand, an overcharge above their SEP - and keeping two of the twelve
#: meant the screen could show that a line was short paid and never what took
#: the money off it. See their Record 14, section 6.4.
#:
#: Named here in their order and in our words, and the pair is what a screen
#: draws, so a figure cannot be shown under a label nothing agrees with.
LINE_VALUES = (
    ("levy", "levyAmount", "Levy"),
    ("discount", "discountAmount", "Discount"),
    ("generic_surcharge", "genericSurchargeAmount", "Generic surcharge"),
    ("overcharge", "overChargeAmount", "Over their price"),
    ("container_fee", "containerFeeAmount", "Container fee"),
    ("dispensing_fee", "dispensingFeeAmount", "Dispensing fee"),
    ("professional_fee", "professionalFeeAmount", "Professional fee"),
    ("variance", "varianceAmount", "Variance"),
    ("receipt", "receiptAmount", "Already paid"),
)


def _line(entry: dict, sent: dict, position: int, *,
          outcome: str = "", claim_said: str = "") -> dict:
    totals = entry.get("totalValues") or {}
    approved = _amount(totals.get("nettAmount"))
    claimed = _amount(totals.get("grossAmount"))
    said = "; ".join(m for m in _messages(entry.get("message")) if m)

    # THEIR LINE NUMBER IS `number`. `identifier` IS SOMETHING ELSE.
    #
    # In NH263's own sample reply, section 9.9, one service line carries
    # `"number": 1` beside `"identifier": 1048576`. Reading the identifier as
    # the line number matches nothing that was sent and falls through to
    # position - which is right for as long as every line comes back in
    # order, and silently wrong the first time one does not. The money then
    # lands on another medicine, which is worse than not placing it at all.
    #
    # So the candidate that matches a line we actually sent wins, `number` is
    # preferred over `identifier`, and position is the last resort.
    number = None
    for candidate in (entry.get("number"), entry.get("identifier")):
        try:
            value = int(candidate)
        except (TypeError, ValueError):
            continue
        if value in sent:
            number = value
            break
        if number is None:
            number = value
    if number is None or (number not in sent and position in sent):
        number = position

    # WHAT THE CLAIM'S OWN OUTCOME MAKES OF A LINE THAT SETTLES NOTHING.
    #
    # Reached two ways, and the first resubmission proved both are real:
    # BonVie answered each of Shingairai's three lines with grossAmount and
    # nettAmount both nought on a claim it rejected, which is neither silence
    # nor a figure. On a rejected claim the line is refused.
    refused = outcome in ("REJECTED", "REVERSAL_FAILED")
    settled_nothing = ("REJECTED" if refused
                       else "PENDED" if outcome == "PENDED" else "NOT_SAID")

    # WHETHER THEY BROKE THE MONEY DOWN TO THIS MEDICINE AT ALL, which is a
    # different question from what they allowed on it.
    #
    # Both figures absent means no answer came back for this medicine. The
    # test below read `approved <= 0 and claimed > 0`, which a line with no
    # figures fails; it then fails `approved < claimed` too, because nought
    # is not less than nought, and fell through to PAID. BonVie rejected
    # CLM261000043 whole on 25 October 2026 and all three of its lines were
    # stored as PAID with nothing allowed on any of them - including MIRENA
    # at ZWG 9,966.56. A line is never called paid without money again.
    #
    # AND A NOUGHT ON AN ACCEPTED CLAIM IS NOT AN ANSWER EITHER. Observed on
    # CLM261000054, 26 October 2026: BonVie accepted it in part, paid
    # ZWG 1,425.30 of ZWG 1,444.22 at the header, and sent every one of the
    # six consumables back with grossAmount and nettAmount nought and
    # everything else null. The only breakdown in the whole reply is
    # `serviceResponse.subTotalValues`, which is the claim over again - so
    # they adjudicate the SERVICE, not the medicine.
    #
    # Read literally that is six medicines allowed nothing on a claim that
    # was paid, which is a figure the funder never gave, printed three times
    # a row under a verdict that said "Not answered". So a line that carries
    # nothing but noughts on a claim nobody refused has no money of its own,
    # and the screen is told so in the one way it understands: nothing.
    broke_it_down = bool(approved or claimed
                         or _amount(totals.get("patientPayAmount")))
    answered = ((totals.get("nettAmount") is not None
                 or totals.get("grossAmount") is not None)
                and (broke_it_down or refused))
    #: Whether a figure of theirs belongs on this row at all. On a refusal it
    #: does - nought allowed is the finding - and on an accepted claim their
    #: nought is an artefact of adjudicating somewhere else.
    show_money = broke_it_down or refused

    if not answered:
        # Nothing of this line's own to go on, so it takes the claim's
        # outcome and `msg_is_about_the_claim` says that is what happened.
        status = settled_nothing
    elif approved > 0 and approved >= claimed:
        status = "PAID"
    elif approved > 0:
        status = "PART_PAID"
    elif claimed > 0:
        # NOUGHT ALLOWED IS NOT THE SAME AS REFUSED. Their D is pended with
        # "NetAmount = 0" by definition, section 5.21 - a person at the
        # funder has to look at it and the figure may not be nought tomorrow.
        # Calling that rejected writes off money that is still coming.
        status = "PENDED" if outcome == "PENDED" else "REJECTED"
    else:
        status = settled_nothing

    # WHOSE SENTENCE A LINE WITH NOTHING ON IT GETS TO USE.
    #
    # Only a REFUSED claim's. On a partly accepted claim the claim-level
    # sentence is "Accepted in part", and putting that against the one line
    # that was thrown out says the opposite of what happened to it. So the
    # claim speaks for a line only where the claim itself was refused, the
    # line got nothing, and the funder said nothing about the line - which
    # is exactly CLM261000043, refused twice over for a duplicate with not a
    # word against any of its three medicines.
    borrowed = bool(not said and approved <= 0 and refused and claim_said)

    return {
        "line_number": number,
        "status": status,
        "approved_amount": approved if show_money else None,
        # WHY THIS LINE, AND WHOSE SENTENCE IT IS.
        #
        # A funder that attaches its refusal to the claim rather than to the
        # line leaves every line with nothing against it, which is how three
        # medicines were refused without a word on any of them. The claim's
        # reason stands in, and the flag beneath says it is the claim's, so
        # no screen can show it as a finding about this medicine.
        #
        # ONLY WHERE THE LINE SETTLED NOTHING ON A REFUSED CLAIM, though, as
        # `borrowed` works out above. A line paid in full needs no sentence,
        # and a line cut on a partly accepted claim must not be handed one
        # that reads "Accepted in part".
        "msg": said or (claim_said if borrowed else ""),
        "msg_is_about_the_claim": borrowed,
        "answered": answered,
        # Kept because the funder's own reference for a line is what a query
        # about that line is answered with, and it is per line rather than per
        # claim. Nothing else in the gateway carries it yet.
        "funder_reference": str(entry.get("referenceNumber") or "").strip(),
        "authorisation_number": str(entry.get("authorisationNumber") or "").strip(),
        "patient_pays": (_maybe_amount(totals.get("patientPayAmount"))
                         if show_money else None),
        # THEIR GROSS, BESIDE WHAT WE ASKED FOR. The two differ when a funder
        # cuts a line to its tariff, and the claim screen was showing only the
        # amount sent - so a line reduced before adjudication looked like one
        # that had been paid in full.
        "gross": claimed if show_money else None,
        # THE NINE THAT SAY WHY, and `None` for the ones they left out. A
        # funder that answered nought on a dispensing fee has answered; one
        # that sent no dispensing fee at all has not, and the screen draws
        # only what is there.
        "values": {name: _maybe_amount(totals.get(field))
                   for name, field, _ in LINE_VALUES},
    }


def _first_reference(lines: list) -> str:
    for line in lines:
        if line.get("funder_reference"):
            return line["funder_reference"]
    return ""
