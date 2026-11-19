# Questions for NH263 — the mobile biometric channel

**From:** Care Xpress Pharmacies (AHFoZ 270822), via RX5000
**Spec reviewed:** NH263 Nexus Consolidated API Specification v1.4
**Estate:** `nexus.prd.health263.co.zw` / `iams.prd.health263.co.zw`
**Date:** 19 November 2026

---

Fungi,

We are building the dispensary side of the biometric requirement and have hit
the one part of v1.4 we cannot implement from the document. Five questions,
and the first is the one that blocks us.

## 1. What starts a mobile verification?

§4.5 lists `type: MOB` with `biometricStandard: WEBAUTHN/FIDO2`, and §4.6 gives
us three endpoints — `/api/biometric/enroll`, `/api/biometric/verify` and
`/api/biometric/presign`. For a fingerprint this is complete: we capture at the
counter and post the template to `verify`.

For `MOB` we cannot see where the assertion comes from. A WebAuthn assertion is
produced by the member's own handset in response to a **challenge**, and v1.4
documents no endpoint that issues one. So:

- Is there a call that asks Nexus to prompt the member's handset?
- If so, what is its URL, and what does the dispensary poll or wait on?
- Or does the member start it themselves in a Nexus app, and we simply retry
  `verify` until it succeeds?
- Is `/api/biometric/presign` that call? It is listed in §4.6 but we understood
  it to be withdrawn in v1.4 — please confirm either way.

Without this, `mobileEnrolmentStatus = Y` is a state we can read and cannot act
on.

## 2. How does a member enrol a handset?

We now enrol fingerprints at the counter — §4 puts `BIOMETRIC_ENROLL` behind
the provider's own `ahfozNumber`, so the pharmacy may do it, and we do.

Can a pharmacy enrol a handset the same way? If so, what goes in
`biometricSignature` for `type: MOB` — the device's public key? If not, who
enrols it, and is there anything we should tell the member at the counter?

## 3. Is there any OTP or SMS flow anywhere?

We were asked for one, and we have searched v1.4 twice: the words **OTP, SMS,
one-time, passcode and challenge appear nowhere in the document.** We have told
our client there is no such flow at Nexus and that we will not build a code of
our own, because a code we issued and checked ourselves could not travel in
`biometricPayload` and would prove nothing to a funder.

Please confirm that is right. If any Zimbabwean funder runs an SMS flow outside
Nexus, we would rather know now than discover it in a refusal.

## 4. `bioEnrolmentStatus = A` — what is the correct claim for that member?

§3.3 reads *"Y / N / A — Enrolled / Not enrolled / Amputee (no readable
prints)"*. We have such members on our book.

There is no print to take and nothing to enrol, so what should the claim carry?
Today we send no biometric object, which §6.3.3 reads as the linking mode — but
a member with no readable prints has no verification to link to either. On
**18 November 2026** a claim for exactly this member on **First Mutual Health
(ZWG)** came back `428`, code `161`, *"Claim requires a biometric link"*.

So the question is direct: **what should a provider send for an amputee on a
fund that requires a link?** If the answer is the `WRKFW` override, please say
so, because that brings us to the last question.

## 5. `WRKFW` — which providers, and how is it enabled?

§6.3 says of the token: *"Workflow due to retrospective billing. Must not be
allowed by default and should only be enabled for specific providers."*

We read that as a per-**provider** permission held by you, not something a
provider decides. Two things we need:

- Is Care Xpress Pharmacies (270822) enabled for it, on which funds?
- Is there a field in the member lookup or anywhere else that tells us, so the
  screen can stop promising a dispenser something the funder will refuse?

The reason we are asking rather than just sending it: on **25 October 2026**
Generation Health accepted an override (`NX1222`) while First Mutual Health
refused one with code `143`, *"Biometric overrides not allowed, please resubmit
without selecting an override"* — on a claim whose medicine, member, money and
provider they had all accepted. We cannot tell those two apart before
dispensing, and the cost of guessing lands on the pharmacy after the medicine
has gone.

---

## What we measured, in case it is useful to you

A spread of 60 insured Care Xpress patients against the production estate on
19 November 2026; 39 memberships answered:

| `bioEnrolmentStatus` | |
|---|---|
| ENROLLED | 34 |
| NO_READABLE_PRINTS (`A`) | 1 |
| not returned | 4 |

| `mobileEnrolmentStatus` | |
|---|---|
| ENROLLED | **0** |
| NOT_ENROLLED | 31 |
| not returned | 8 |

So no member of ours has a handset enrolled, which is partly why question 2
matters: if the channel is to be usable, somebody has to enrol them.

Two smaller things we found and worked around, noted in case they are news:

- **The production estate rejects `testIndicator = Y`** with *"Test
  transactions are not allowed in production environment. Please set test
  indicator to 'N'."* Expected, but it is not in the document.
- **`iams.prd.health263.co.zw` does not always resolve.** Six of eight calls in
  one burst failed DNS resolution while the other two reached your validator.
  We retry; you may want to look at it.

Thank you,
Care Xpress Pharmacies / RX5000
