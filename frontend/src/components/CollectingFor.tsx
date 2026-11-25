/** Who is collecting this medicine, when it is not the patient.
 *
 *  WHY THIS EXISTS
 *
 *  Asked for from the counter: "any member on a medical aid should be able to
 *  take medicine for the other member. John, who is on suffix 1, and Peter,
 *  who is on suffix 2: when John is sick, Peter should be able to go to the
 *  pharmacy, use John's medical aid card, and, using fingerprint, should be
 *  able to use his own fingerprint to bring John medicine." And the commoner
 *  half of it: "usually in most cases, one member would have enrolled their
 *  fingerprints, but the other would not."
 *
 *  Their vault is keyed on the membership number AND the dependant code, so
 *  matching Peter means asking about Peter's suffix. The card, the claim, the
 *  fund and the patient's own record do not move; only the beneficiary whose
 *  print is being matched does.
 *
 *  WHY IT ASKS THE FUNDER BEFORE IT ASKS FOR A FINGER
 *
 *  A dependant code typed into a box is a number with nobody attached to it,
 *  and a wrong one does not fail - it answers as somebody else. That has
 *  already confused two patients on this product. So the code is put to the
 *  funder and their NAME comes back first. A name match is the only safe
 *  confirmation; a number answering is not evidence it is the right person.
 *
 *  WHAT THEIR DOCUMENT SAYS ABOUT ANY OF THIS
 *
 *  Nothing. Their v1.4 section 6.3 has three claim modes - biometric-signed,
 *  a BioBypass carrying WRKFW which it says "must not be allowed by default",
 *  and a BioLink needing a funder's 12/24/36-hour linking rule that no fund
 *  in this pharmacy's register actually has. The only person it lets collect
 *  for another is a legal guardian of a child under six, in 4.1. It also
 *  nowhere says the suffix on a VERIFY must match the suffix on the claim.
 *  Their running platform has beaten their document four times, so this asks
 *  them rather than deciding for them, and reports whatever they say.
 */
import { useState } from "react";
import { IdentificationCard, Warning } from "@phosphor-icons/react";
import { api } from "../api";
import ModalClose from "./ModalClose";
import InfoHint from "./InfoHint";

interface Person {
  suffix: string;
  name: string;
  standing: string;
  state: string;
  said: string;
  enrolment: string;
  policy?: { suffix?: string; firstName?: string; surname?: string }[];
}

interface Props {
  scheme: string;
  schemeId: number;
  member: string;
  /** The patient's own dependant code — the one the claim will carry. */
  patientCode: string;
  patientName: string;
  patientId: number | null;
  /** A suffix already chosen, so reopening shows what is in force. */
  chosen: string;
  onChosen: (suffix: string) => void;
  onClose: () => void;
}

/** Their 1.4 gives this Y / N / A. The third one matters most here: a
 *  beneficiary with no readable prints can be claimed with no biometric
 *  object at all under their 6.3 mode 3, so somebody standing in for them is
 *  solving a problem they do not have. */
const PRINT: Record<string, string> = {
  Y: "has a fingerprint on file",
  N: "has NO fingerprint on file",
  A: "has no readable fingerprints",
  ENROLLED: "has a fingerprint on file",
  NOT_ENROLLED: "has NO fingerprint on file",
  NO_READABLE_PRINTS: "has no readable fingerprints",
};

export default function CollectingFor({
  scheme, schemeId, member, patientCode, patientName, patientId,
  chosen, onChosen, onClose,
}: Props) {
  const [code, setCode] = useState(chosen || "");
  const [asking, setAsking] = useState(false);
  const [found, setFound] = useState<Person | null>(null);
  const [said, setSaid] = useState("");

  const sameAsPatient = code.trim() === patientCode.trim();

  async function askWhoThatIs() {
    const suffix = code.trim();
    if (!suffix) return;
    setAsking(true);
    setSaid("");
    setFound(null);
    try {
      const who = await api.post<Person>("/api/claiming/who-is-on-this-card", {
        medical_aid_id: schemeId,
        member_number: member,
        dependent_code: suffix,
        patient_id: patientId,
      });
      setFound(who);
      if (!who.name) {
        setSaid(who.said
          || `${scheme} answered about ${suffix} without naming anybody, so `
             + "there is no way to tell from here whether that is the person "
             + "at the counter.");
      }
    } catch (e: any) {
      setSaid(e?.message || `${scheme} could not be asked about ${code.trim()}.`);
    } finally {
      setAsking(false);
    }
  }

  const printState = found
    ? PRINT[(found.enrolment || "").toUpperCase()] || ""
    : "";
  /** Only a person the funder named, with a print they hold, can actually
   *  sign anything. The button is still offered where they hold none, because
   *  the counter may want to enrol that person — but the sentence says so
   *  rather than letting a dispenser find out from a refusal. */
  const enrolment = (found?.enrolment || "").toUpperCase();
  const canSign = !!found?.name
    && (enrolment === "Y" || enrolment === "ENROLLED");

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal modal-narrow cfor" onClick={(e) => e.stopPropagation()}>
        <ModalClose onClose={onClose} />
        <h2>
          Who is collecting
          <InfoHint label="What this does">
            The card, the claim and the fund stay {patientName}&rsquo;s. Only
            the person whose fingerprint {scheme} is asked to match changes,
            because their vault files a print against a membership number and
            a dependant code together. {scheme} decide whether they accept it;
            whatever they answer is shown here in their own words.
          </InfoHint>
        </h2>

        <p className="muted small" data-said>
          The script is for <b>{patientName}</b> on {patientCode}. If somebody
          else on the same card is here instead, put their dependant code in.
        </p>

        <label className="rtt-field" htmlFor="cfor-code">
          <span>Their dependant code</span>
          <input id="cfor-code" value={code} maxLength={4}
                 placeholder="02"
                 onChange={(e) => { setCode(e.target.value); setFound(null); }}
                 onKeyDown={(e) => { if (e.key === "Enter") void askWhoThatIs(); }} />
        </label>

        {/* THE ROSTER WHERE THE FUNDER GAVE ONE, AND OFTEN THEY DO NOT.
            Asked on production for one membership, NH263 answered suffix by
            suffix with one person each and nothing at all for 00 - so this
            cannot be a list to pick from. Where they do name the policy it is
            offered, because typing a code somebody can simply tap is the
            kind of work the counter should not be doing. */}
        {!!found?.policy?.length && found.policy.length > 1 && (
          <div className="cfor-roster">
            {found.policy.map((p) => (
              <button type="button" key={p.suffix} className="btn ghost sm"
                      onClick={() => { setCode(String(p.suffix || "")); setFound(null); }}>
                {p.suffix} · {[p.firstName, p.surname].filter(Boolean).join(" ")}
              </button>
            ))}
          </div>
        )}

        {sameAsPatient && !!code.trim() && (
          <p className="muted small" data-said>
            That is {patientName}&rsquo;s own code, which is the ordinary case
            and needs nothing set here.
          </p>
        )}

        <button type="button" className="btn secondary"
                disabled={asking || !code.trim() || sameAsPatient}
                onClick={() => void askWhoThatIs()}>
          {asking ? `Asking ${scheme}…` : `Ask ${scheme} who that is`}
        </button>

        {/* THE NAME, WHICH IS THE WHOLE POINT OF ASKING FIRST. */}
        {found?.name && (
          <p className={`cfor-who${canSign ? " is-ok" : ""}`} data-said>
            <IdentificationCard size={14} weight="fill" />
            <span>
              <b>{found.name}</b> on {found.suffix}
              {found.standing ? `, ${found.standing.toLowerCase()}` : ""}
              {printState ? ` — ${printState} with ${scheme}` : ""}.
            </span>
          </p>
        )}

        {found?.name && !canSign && (
          <p className="alert warn" data-said>
            {scheme} hold no fingerprint for {found.name}, so their print
            cannot be matched either. Enrolling them is the way round that,
            and it is the same six prints as enrolling the patient.
          </p>
        )}

        {!!said && (
          <p className="alert warn" data-said>
            <Warning size={13} weight="fill" /> {said}
          </p>
        )}

        <div className="modal-actions">
          {!!chosen && (
            <button type="button" className="btn secondary modal-note"
                    onClick={() => onChosen("")}>
              The patient is here after all
            </button>
          )}
          <button type="button" className="btn secondary" onClick={onClose}>
            Leave it
          </button>
          <button type="button" className="btn primary"
                  disabled={!found?.name || sameAsPatient}
                  onClick={() => onChosen(found!.suffix)}>
            Take their print
          </button>
        </div>
      </div>
    </div>
  );
}
