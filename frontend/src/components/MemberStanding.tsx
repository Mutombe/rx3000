/** What the funder says about the member, and the mark that shows it.
 *
 *  NH263 ASK TO BE ASKED FIRST. Their section 8.2 runs token, member lookup,
 *  biometric, claim. This console went straight to the claim: choosing a
 *  patient fired nothing at the switch, so a membership that had been
 *  terminated looked exactly like one in force until the claim came back —
 *  after the medicine had gone out.
 *
 *  The answer arrives while the dispenser is still reading the script, so by
 *  the time anybody reaches Pay & dispense the mark has settled. It never
 *  blocks: a funder that cannot be reached is not a reason to refuse somebody
 *  their medicine.
 *
 *  WHY A FAILURE IS A RETRY AND NOT JUST A COLOUR. Not because the funder
 *  equivocates — measured on 23 October 2026 against six memberships, three
 *  asks each, their answer is identical every time — but because the network
 *  between here and them does not share that virtue. A timeout is the one
 *  case a second press genuinely settles, so the mark IS the retry.
 *
 *  AND WHY "NO BENEFICIARY" IS STILL NOT THE PATIENT'S FAULT. What decides
 *  that answer is the dependant code, and this pharmacy's imported records
 *  carry 00 where their platform wants 01, or the reverse, member by member.
 *  So the sentence points at the card's dependant code, never at the person.
 *
 *  AND WHY THERE ARE FOUR COLOURS AND NOT THREE. "The funder says this
 *  membership is terminated" and "the funder could not be reached" are
 *  different facts about different people, and only the first is about the
 *  patient. Painting the second red puts an accusation beside somebody's name
 *  that their funder never made, so it is amber — the same retry, the same
 *  sentence on the hover, a different claim about whose problem it is.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { ArrowClockwise, ShieldCheck, ShieldWarning }
  from "@phosphor-icons/react";
import { api, fmtDate, fmtDateTime } from "../api";
import { Block } from "./Skeleton";
import TheirWords from "./TheirWords";
import { useToast } from "./Toast";

export type Standing = {
  /** "ok" in force · "bad" their verdict on this member · "warn" nothing known
   *  · "none" no card on file. "looking" is this screen's own, while asking. */
  state: "ok" | "bad" | "warn" | "none" | "looking";
  standing: string;
  said: string;
  funder_name: string;
  product_name: string;
  fund_code: string;
  currency: string;
  benefits_said: string;
  /** THE FUNDER'S OWN RECORD OF THE BENEFICIARY THAT WAS ASKED ABOUT.
   *
   *  Empty where nobody was asked or nobody answered. Every field is theirs
   *  as it arrived, never this pharmacy's copy: the point of showing it is
   *  that it can be read against the card in somebody's hand, and a panel
   *  that quietly fell back to our own record would agree with itself and
   *  prove nothing. */
  member?: {
    policy_number?: string; dependent_code?: string; is_principal?: boolean;
    first_name?: string; last_name?: string; initials?: string; title?: string;
    gender?: string; date_of_birth?: string;
    id_number?: string; id_type?: string;
    joined_on?: string; benefits_from?: string; terminated_on?: string;
    suspended_from?: string; suspended_to?: string;
  };
  biometric: Record<string, unknown>;
  /** WHICH OF NH263'S THREE CLAIM MODES THIS DISPENSING WILL USE, decided by
   *  the server from their own answer about this beneficiary rather than from
   *  a tick on a scheme row. "sign" asks for a print, "link" and "bypass" do
   *  not and say why, "none" is a claim no funder will see. Their §6.3.
   *
   *  "phone" is the sixth. The funder has no fingerprint for this member but
 *  does have their HANDSET enrolled - their §4.5 `type: MOB`, standard
 *  WEBAUTHN/FIDO2 - so the claim is approved on the member's own phone with
 *  that phone's own biometric.
 *
 *  IT IS NOT AN OTP. There is no OTP anywhere in NH263: the whole of v1.4
 *  contains no OTP, SMS, one-time, passcode or challenge. A code this product
 *  sent and checked itself could not travel in `biometricPayload`, so it
 *  would prove nothing to a funder and no claim would be paid for it.
 *
 *  "enrol" is the fifth and the only one with something to do before the
   *  claim can go: the funder has no print on record for this member AND
   *  will not take a claim that bypasses one, which their §6.3.2 says is the
   *  correct default - "must not be allowed by default and should only be
   *  enabled for specific providers". Their §4 order of operations answers
   *  it: enrol the beneficiary once, then verify on every claim. */
  biometric_mode?: {
    mode: "sign" | "link" | "bypass" | "none" | "enrol" | "phone";
    why: string;
    enrolment: string;
    bypass_reason: string;
    linked_at: string;
    window_hours: number;
    /** Whether a claim with NO print on it would actually be taken by this
     *  funder: their own `accepts_override` AND this pharmacy's permission
     *  for that fund. Only meaningful in "sign" - the other five modes do not
     *  ask for a print, so there is nothing to carry on without. */
    can_bypass: boolean;
    /** Whether this beneficiary is a child under the funder's age bar.
     *
     *  A child is NOT_ENROLLED in the funder's vault and always will be, so
     *  the enrolment state alone cannot tell "nobody has enrolled them yet"
     *  from "there is nothing to enrol". Only this can. */
    child?: boolean;
  };
  beneficiaries_on_policy: number;
  /** The dependant code the funder answered under, where it differed from the
   *  one on file and the record was corrected to it. Empty the rest of the
   *  time, which is most of the time. */
  dependant_code_corrected?: string;
  /** The membership number the funder answered on, where it differed from the
   *  one on file and the record was corrected to it — the dependant code
   *  taken off the end of a glued "2015582351-00". Empty the rest of the
   *  time. */
  membership_number_corrected?: string;
  /** THE PAIR THEY ANSWERED ON, said always and not only on a difference.
   *
   *  The lookup asks per (membership number, dependant code) and tries
   *  several of each, so "which beneficiary did we actually ask about" is a
   *  real question. It is the first thing worth knowing when the funder then
   *  refuses a fingerprint for no stated reason, and until now it was
   *  answerable only out of NH263's own switch log. */
  asked_under?: string;
  asked_number?: string;
  /** Every pair put to them, in order, ending with the one that answered. A
   *  single entry is a clean first-try lookup. */
  codes_asked?: string[];
  numbers_asked?: string[];
  checked_at: string;
  transaction_id: string;
  /** Whether asking again could answer differently. False where nothing was
   *  asked of anybody - no fund code on the scheme, no membership number on
   *  the patient - because a retry there returns the identical sentence and
   *  reads as the software nagging about its own configuration. */
  retry?: boolean;
  /** WHAT THEIR PLATFORM ITSELF WROTE, unedited.
   *
   *  `said` above is this product's sentence about their answer, chosen from
   *  a table off their one-letter status. Their own messages - "Transaction
   *  received in test environment", "No beneficary(ies) found for lookup
   *  criteria", their spelling - were parsed on every lookup, used to decide
   *  a colour, and dropped. NH263 answer a conformance test with their words
   *  and not with ours, so the hover leads with theirs wherever they sent
   *  any. Empty on a call that never reached them. */
  their_message?: string;
  /** THE BENEFICIARIES THEY NAMED, where their reply named any.
   *
   *  Not every administrator refuses in words. Asked a dependant code their
   *  policy does not hold, First Mutual answer with nobody and a 411;
   *  Generation Health and Alliance answer with the whole policy and no
   *  message at all. On those funders this roster IS their answer, and it is
   *  the only thing of theirs a screen can show. Theirs, never filled in
   *  from this pharmacy's own records. */
  policy?: {
    suffix?: string;
    first_name?: string;
    last_name?: string;
    status?: string;
  }[];
  /** Whether this lookup was put to them exactly as it was typed.
   *
   *  NH263's four negative member checks are answered by this client before
   *  their platform is asked: the membership number is trimmed, a blank
   *  dependant code is re-asked under 01 and 00, and the roster that comes
   *  back with a refusal is matched by name. Under `nexus.conformance` none
   *  of that happens, so their refusal is the result - which is the only way
   *  to photograph one. It says so on the panel, because a mode that makes
   *  the lookup worse at its job must never do it silently. */
  conformance?: boolean;
};

const COULD_NOT_ASK: Standing = {
  state: "warn", standing: "", funder_name: "", product_name: "",
  fund_code: "", currency: "", benefits_said: "", biometric: {},
  beneficiaries_on_policy: 0, checked_at: "", transaction_id: "",
  asked_under: "", asked_number: "", codes_asked: [], numbers_asked: [],
  retry: true,
  said: "This pharmacy could not put the question just now, so nothing is "
      + "known either way. Press to ask again. Dispensing is not affected.",
};

export type Asked = { standing: Standing | null; again: () => void };

/** Ask the moment a patient is chosen, and again when a card is added.
 *
 *  Keyed on the patient AND the scheme, which is the second of NH263's two
 *  moments: a private patient given a card at the counter is a membership
 *  arriving without the patient changing, and keying on the id alone would
 *  never ask about it.
 */
export function useMemberStanding(
  patientId: number | null | undefined,
  medicalAidId: number | null | undefined,
  memberNumber?: string,
): Asked {
  const [standing, setStanding] = useState<Standing | null>(null);
  const asked = useRef("");
  const toast = useToast();

  const ask = useCallback((announce: boolean) => {
    if (!patientId || !medicalAidId) return;
    setStanding((held) => ({
      ...(held || ({} as Standing)),
      state: "looking",
      said: "Asking the funder about this membership…",
    }) as Standing);
    // A PRESS ASKS; THE SCREEN OPENING MAY BE TOLD WHAT WAS SAID A MOMENT AGO.
    // The server holds an answer the funder gave for a couple of minutes, so
    // picking a patient up again does not pay for the enquiry twice. Somebody
    // pressing the mark is asking a question and gets a real one put.
    api.get<Standing>(`/api/gateway/member-standing/${patientId}`
      + (announce ? "?fresh=1" : ""))
      .then((d) => {
        setStanding(d);
        // ONLY WHEN SOMEBODY PRESSED. A toast on every patient chosen is a
        // toast at every counter all day, and the mark already says it. A
        // retry is different: somebody asked a question and is waiting.
        if (!announce) return;
        // AND IN THEIR WORDS WHERE THEY WROTE ANY. A press is a question put
        // to the funder, so the answer that comes back on the screen is the
        // funder's where there is one. Ours is the fallback, not the lead.
        if (d.state === "ok") toast.ok(leadSentence(d));
        else toast.error(leadSentence(d));
      })
      .catch(() => {
        // The endpoint answers every case with a state of its own, so a throw
        // here is the browser or the session rather than the funder. Saying
        // "the funder refused" would be putting words in their mouth.
        setStanding(COULD_NOT_ASK);
        if (announce) toast.error(COULD_NOT_ASK.said);
      });
  }, [patientId, medicalAidId, toast]);

  useEffect(() => {
    if (!patientId || !medicalAidId) { setStanding(null); asked.current = ""; return; }
    const key = `${patientId}|${medicalAidId}|${memberNumber || ""}`;
    if (asked.current === key) return;
    asked.current = key;
    ask(false);
  }, [patientId, medicalAidId, memberNumber, ask]);

  return { standing, again: () => ask(true) };
}

const TONE: Record<string, string> = {
  ok: "is-ok", bad: "is-bad", warn: "is-warn",
  looking: "is-looking", none: "is-none",
};

/** Whether this state is one a press can do anything about.
 *
 *  THE SERVER DECIDES, not the colour. Most amber at this counter is a scheme
 *  with no fund code - nothing was asked of anybody, so a retry asks nobody
 *  again and comes back word for word. Offering one there turns a statement
 *  into a button that nags.
 */
/** WHICH BENEFICIARY WAS ACTUALLY ASKED ABOUT, in words.
 *
 *  The lookup asks their platform per (membership number, dependant code)
 *  and will try up to four codes against up to two forms of the number,
 *  because a suffix their policy does not hold answers "No beneficary(ies)
 *  found" rather than naming the right one. Every refusal narrated that walk
 *  in its sentence. A SUCCESS said nothing at all, so a green mark that
 *  answered on the card's own code read identically to one that answered on
 *  the third blind guess.
 *
 *  That is the first question when the funder then refuses a fingerprint
 *  with no reason given: their vault holds a print for the member, so a
 *  refusal with no score usually means the print and the beneficiary are two
 *  different people. Until now it was answerable only out of NH263's switch
 *  log, which meant asking the pharmacy to go and fetch it.
 *
 *  Said in words rather than as a code beside a label, because a lone "01"
 *  on a panel is furniture; a sentence is read once and understood. */
function whatWasAsked(standing: Standing): string {
  const code = (standing.asked_under || "").trim();
  const number = (standing.asked_number || "").trim();
  if (!code && !number) return "";
  const who = code
    ? `dependant code ${code}${number ? ` on ${number}` : ""}`
    : `membership number ${number}`;
  const codes = standing.codes_asked || [];
  const numbers = standing.numbers_asked || [];
  // The pairs put before the one that answered. Named only where there were
  // any: on a clean first-try lookup this sentence would be noise.
  const before: string[] = [];
  for (let i = 0; i < codes.length; i += 1) {
    const pair = `${(codes[i] || "").trim()}`;
    const on = (numbers[i] || "").trim();
    if (pair === code && (!on || on === number)) break;
    before.push(pair ? `${pair}${on && on !== number ? ` on ${on}` : ""}`
                     : "a blank code");
  }
  if (!before.length) return `They answered about ${who}.`;
  return `They answered about ${who}, after `
    + `${before.join(", ")} drew `
    + (before.length === 1 ? "a blank" : "blanks") + ".";
}

function retryable(standing: Standing) {
  return standing.retry === true
    && (standing.state === "bad" || standing.state === "warn");
}

/** What the hover says: their words where they sent any, ours where they
 *  did not.
 *
 *  THEIR SENTENCE IS NOT A WORSE VERSION OF OURS - it is the only one that
 *  answers NH263, who are shown this screen as evidence that their member
 *  lookup was called and what it returned. Ours remains the fallback for the
 *  calls that never reached them: a scheme with no fund code, a patient with
 *  no membership number, a switch that was down. Nobody wrote anything about
 *  those, so there is nothing of theirs to quote.
 *
 *  "Press to ask again" stays on either, because it is an instruction about
 *  the button and not a paraphrase of a funder.
 */
/** Parts of their text that are on every reply and so answer nothing.
 *
 *  Their rehearsal service stamps each reply "Transaction received in test
 *  environment" - a success, a refusal and an unknown membership alike. It is
 *  a true thing they wrote and it belongs on the panel, where the whole of
 *  their answer is shown for a conformance pack. It does not belong as the
 *  first words under a standing mark: a dispenser hovering a red icon was
 *  being told which estate answered and nothing whatever about the member.
 */
/*  TWO VERBS, ONE STAMP. The member lookup says "received" and the claim
 *  endpoint says "processed" - observed on CLM261100024, 10 November 2026,
 *  where their claimHeaderResponse carried code NX0950 "Transaction processed
 *  in test environment". Matching only the first let the stamp through on
 *  every claim and reversal, which is the same sentence leading the same
 *  screens for the same reason. */
const ENVELOPE = [
  /transaction\s+(received|processed)\s+in\s+test\s+environment/i,
];

/** Their text with the envelope stamps taken out; empty if that was all. */
export function theirSubstance(said: string): string {
  return (said || "")
    .split(";")
    .map((part) => part.trim())
    .filter((part) => part && !ENVELOPE.some((stamp) => stamp.test(part)))
    .join("; ")
    .trim();
}

/** One beneficiary as the funder sent them: code, name, their status word. */
function asTheySentThem(one: NonNullable<Standing["policy"]>[number]): string {
  const name = [one.first_name, one.last_name]
    .map((s) => (s || "").trim()).filter(Boolean).join(" ");
  const code = (one.suffix || "").trim();
  const status = (one.status || "").trim();
  return [code, name || "no name given", status && `· ${status}`]
    .filter(Boolean).join(" ");
}

/** What they said, where they said something; ours where they did not.
 *
 *  WHERE THEY SENT NO SENTENCE THEY MAY STILL HAVE SENT AN ANSWER. Generation
 *  Health, asked a dependant code their policy does not hold, reply with
 *  `messages: null` and both people on the membership. Reading that roster
 *  out loud is quoting them; a sentence of ours summarising it is not, and it
 *  was all a screen had. Their rows come first, and ours is the last resort.
 */
export function leadSentence(standing: Standing): string {
  const whose = (standing.funder_name || "").trim() || "The funder";
  const theirs = theirSubstance(standing.their_message || "");
  if (theirs) return `${whose} sent back: ${theirs}`;
  // THE ROSTER IS NOT THE LEAD ON A GOOD ANSWER.
  //
  // `policy` used to arrive only where the name disagreed, so listing it was
  // always the most useful thing to say. The funder's family is no longer
  // withheld on an ordinary lookup, and on a membership that is in force the
  // thing to say is that it is in force - the beneficiaries are drawn in the
  // panel underneath either way. As a lead sentence the roster belongs where
  // the standing itself does not answer, which is what it was written for: a
  // wrong dependant code, or a membership that turns out to be somebody
  // else's.
  const roster = standing.policy || [];
  if (roster.length && standing.state !== "ok")
    return `${whose} sent back ${roster.length} `
      + (roster.length === 1 ? "beneficiary" : "beneficiaries")
      + ` on this membership: ${roster.map(asTheySentThem).join("; ")}.`;
  return standing.said;
}

function hoverText(standing: Standing): string {
  const lead = leadSentence(standing);
  return retryable(standing) ? `${lead} Press to ask again.` : lead;
}

function Glyph({ state, size, can }: { state: string; size: number; can: boolean }) {
  // NOTHING IS KNOWN YET, so a skeleton stands where the mark will be, at
  // the mark's own size. Not a turning glyph: a glyph is a statement about
  // the member, and there is nothing to state until the funder answers.
  if (state === "looking")
    return <Block w={size} h={size} round="pill" />;
  if (state === "ok")
    return <ShieldCheck size={size} weight="fill" />;
  // A RETRY GLYPH ONLY WHERE A RETRY IS REAL. Where nothing was asked, the
  // mark is a warning and not a button dressed as one.
  return can ? <ArrowClockwise size={size} weight="bold" />
             : <ShieldWarning size={size} weight="fill" />;
}

/** The mark itself, sized to sit beside the shield it accompanies. */
export function StandingMark({ asked, size = 15 }: {
  asked: Asked;
  size?: number;
}) {
  const { standing, again } = asked;
  if (!standing || standing.state === "none") return null;
  const can = retryable(standing);
  const said = hoverText(standing);
  return (
    <button type="button"
            className={`ms-mark ${TONE[standing.state] || ""}`}
            data-tip={said} data-tip-sticky="" aria-label={said}
            disabled={!can}
            onClick={(e) => { e.stopPropagation(); if (can) again(); }}>
      <Glyph state={standing.state} size={size} can={can} />
    </button>
  );
}

/** The same verdict as a round mark, for a control with less room.
 *
 *  Still the retry, because the pharmacist who reaches Pay & dispense is the
 *  one who most wants to ask again before committing to a claim — and this is
 *  the last place before the medicine goes where asking still changes
 *  anything.
 */
export function StandingDot({ asked }: { asked: Asked }) {
  const { standing, again } = asked;
  if (!standing || standing.state === "none") return null;
  const can = retryable(standing);
  const said = hoverText(standing);
  return (
    <span className={`ms-dot ${TONE[standing.state] || ""}`}
          data-tip={said} data-tip-sticky="" aria-label={said} role="img"
          onClick={(e) => { if (can) { e.stopPropagation(); again(); } }}>
      <Glyph state={standing.state} size={9} can={can} />
    </span>
  );
}

/** The funder's own record of this beneficiary, as they returned it.
 *
 *  WHY A SCREEN FOR SOMETHING THE SOFTWARE ALREADY CHECKS. `is_the_same_person`
 *  compares their name against ours on every lookup and the mark goes amber
 *  when they disagree — but the check a counter actually performs is the other
 *  way round: is the card in this person's hand theirs? That needs the funder's
 *  record visible to the person holding the card, and until now every field of
 *  it was read, used and discarded.
 *
 *  Nothing here is this pharmacy's copy. The whole value of it is that it can
 *  disagree with our record, so a panel that filled a gap from our own patient
 *  row would agree with itself and prove nothing.
 *
 *  WHAT IS DELIBERATELY NOT HERE: the other beneficiaries on the policy, and
 *  this one's telephone number and email. The policy's roster appears only
 *  when a wrong dependant code makes it the answer to something; contact
 *  details came back because they come back, and a till that displays
 *  somebody's number because it arrived is a record turning into a liability.
 */
export function MemberRecord({ asked }: { asked: Asked }) {
  const { standing } = asked;
  const them = standing?.member;
  const theirs = (standing?.their_message || "").trim();
  const held = !!them
    && Object.values(them).some((v) => v !== "" && v != null);

  // A REFUSAL IS STILL AN ANSWER, AND IT IS STILL THEIRS.
  //
  // This panel existed only where the funder returned a beneficiary. So on
  // the one set of lookups NH263 ask to be REFUSED - an unknown membership, a
  // wrong dependant code, a number with a space in it - there was no record
  // of theirs, this returned null, and the only words on the screen were this
  // product's. Their text arrived on every one of those refusals and had
  // nowhere to be drawn: the backend carried `their_message` the whole way up
  // and the component that renders it was behind a gate none of them pass.
  //
  // Nothing is invented to fill the panel. Where they sent no record there is
  // no record shown - only their sentence, under their name, with the
  // transaction it came back on.
  if (!standing || (!held && !theirs)) return null;

  /** The mode, then their sentence. The only part of this NH263 recognise. */
  const theirAnswer = (
    <>
      {/* THE MODE, WHERE IT IS ON. One line, above their answer, because
          their answer is only what it is on account of the mode. */}
      {standing.conformance && (
        <p className="ms-conformance">
          Asked exactly as typed, for NH263 conformance: no trimming, and no
          second dependant code tried. Their refusal below is the result.
        </p>
      )}
      {/* AND WHAT THEY WROTE ABOUT IT, which is the only part of this panel
          NH263 recognise as an answer. Every field above is their record put
          into this product's labels; this is their sentence. */}
      <TheirWords who={standing.funder_name || "The funder"}
                  said={standing.their_message || ""}
                  reference={standing.transaction_id}
                  ours={standing.said} />
      {/* AND THE PEOPLE THEY NAMED, WHERE THEY NAMED ANY AND WROTE NOTHING.
          On the administrators that answer a wrong dependant code with the
          policy instead of a refusal, this roster is the whole of their
          answer. Their codes, their spellings, their status words - nothing
          here is translated into this product's vocabulary, because the
          point of it is that it is theirs. */}
      {(standing.policy || []).length > 0 && (
        <ul className="ms-theirs">
          {(standing.policy || []).map((one, i) => (
            <li key={`${one.suffix || i}`}>{asTheySentThem(one)}</li>
          ))}
        </ul>
      )}
    </>
  );

  if (!held)
    return (
      <section className="ms-record">
        <h4>What {standing.funder_name || "the funder"} answered</h4>
        {theirAnswer}
      </section>
    );

  const named = [them.title, them.first_name, them.last_name]
    .map((s) => (s || "").trim()).filter(Boolean).join(" ");
  const rows: [string, string][] = [
    ["Name", named || "Their reply carried no name for this beneficiary."],
    ["Date of birth", fmtDate(them.date_of_birth, "Not on their record")],
    ["Identity number", (them.id_number || "").trim()
      || "Not on their record"],
    ["Dependant code", (them.dependent_code || "").trim()
      ? `${them.dependent_code}${them.is_principal ? " · the member themselves" : ""}`
      : "Their reply did not say which code this is."],
    ["Membership", standing.standing || "They did not say."],
    ["Fingerprint", String((standing.biometric as { said?: string })?.said
      || "They did not say whether this member has enrolled one.")],
  ];

  return (
    <section className="ms-record">
      <h4>
        What {standing.funder_name || "the funder"} hold
        {standing.product_name ? ` · ${standing.product_name}` : ""}
      </h4>
      <dl>
        {rows.map(([label, value]) => (
          <div key={label}>
            <dt>{label}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
      {theirAnswer}
      {/* THE CALL THIS CAME OUT OF, so that what is on this screen can be read
          back against what came off the wire. It is the switch log's own
          reference: Admin → Switch log, kind Fingerprint enrolment or
          Eligibility, and this string in the Transaction column. */}
      {standing.transaction_id && (
        <p className="muted small">
          Their answer of {fmtDateTime(standing.checked_at, "a moment ago")},
          under {standing.transaction_id}.
          {" "}{whatWasAsked(standing)}
        </p>
      )}
    </section>
  );
}
