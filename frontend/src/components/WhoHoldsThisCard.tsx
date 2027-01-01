/** Ask a medical aid who holds a membership number nobody here has.
 *
 *      "If we don't have the patient with that medical aid number, then
 *       it's going to do a lookup of that patient directly from NH263 ...
 *       the result would be the name of the patient, the medical aid
 *       number, and the medical aid. Once we select it, it's already
 *       looked up. There's no need for lookup anymore."
 *
 *  WHY IT ASKS WHICH MEDICAL AID FIRST, which is the one thing the idea
 *  cannot have for free. Their platform answers ONE ADMINISTRATOR AT A
 *  TIME - `nexus_member.request` takes a funderCode or a fundCode and
 *  refuses both-or-neither - and there are sixteen. "Who holds 14305110?"
 *  is not a question NH263 accept. Asking all sixteen is sixteen calls at
 *  the measured one to three seconds each, in front of a patient, and a
 *  poor neighbour on somebody else's switch. So: one tap on a list of
 *  sixteen names, then one call.
 *
 *  Guessing the administrator from the number's shape was the alternative
 *  and is not offered. Some prefixes are distinctive and most are not, and
 *  a wrong guess is a question put to the wrong society about somebody
 *  else's member.
 *
 *  NOTHING IS WRITTEN UNTIL SOMEBODY TAPS ADD. Asking is free and leaves
 *  only the gateway record of having asked; the register is not touched
 *  until a person says that is who is standing there.
 */
import { useEffect, useState } from "react";
import { api, errorText } from "../api";
import { Patient } from "../types";
// THE SHAPE `societyOptions` ALREADY ASKS FOR, rather than the full
// MedicalAid. The console holds a narrower scheme row than the register
// does, and widening this prop to the model would have meant a cast at
// the call site - which is a type error written down rather than fixed.
import { societyOptions, SchemeForPicking } from "../schemeLabel";
import { useToast } from "./Toast";
import { Plus } from "@phosphor-icons/react";

/** What the funder already knows about one beneficiary.
 *
 *  Their reply carries far more than a name. Spec 2.5 gives every dependant
 *  a birth date, an identity number, a telephone number, an email and an
 *  address, and `_theirs_to_keep` passes through the ones the patient form
 *  asks for. Eleven of its twelve boxes can be filled from a lookup; the
 *  twelfth is allergies, which no medical aid holds.
 */
type TheyKnow = {
  first_name?: string; last_name?: string; title?: string;
  date_of_birth?: string; id_number?: string;
  phone?: string; email?: string; address?: string;
};

type Who = {
  code: string;
  name: string;
  standing: string;
  enrolment: string;
  is_this_person: boolean;
  they_know?: TheyKnow;
};

type Answer = {
  administrator_name: string;
  fund_code: string;
  /** What the fund the medical aid NAMED for this membership is called.
   *
   *  Not the row that was tapped. A card held on a row called "… ZWG"
   *  whose membership the funder places on a US dollar fund is a US
   *  dollar card, and the claim already goes there - but every word here
   *  came off the row, so it read as the system choosing ZWG. */
  fund_name?: string;
  /** The rows of this pharmacy's register that carry the fund the medical
   *  aid named. One and the patient is filed there without asking;
   *  several and the counter picks, because choosing between two rows
   *  that both carry the fund is a decision about the register. */
  fund_aids?: { id: number; name: string; currency_code: string }[];
  found: Who[];
  matched: string;
  said: string;
};

/** Whether what was typed could be a membership number at all.
 *
 *  Deliberately loose - cards here read "14305110", "C11500046N",
 *  "2015582351-00" and "328303004N" - but not so loose that a surname
 *  offers to call a funder. Four digits is the floor; no card in this book
 *  has fewer.
 */
export function couldBeACard(text: string): boolean {
  const tidy = (text || "").trim();
  if (tidy.length < 5) return false;
  return (tidy.match(/\d/g) || []).length >= 4;
}

export default function WhoHoldsThisCard({
  number, aids, alsoHere = 0, onAdded, onAdding, onDraft,
}: {
  number: string;
  aids: SchemeForPicking[];
  /** How many on this card are already listed above, so the offer reads as
   *  "and the rest of them" rather than as "nobody is here". One
   *  membership is a household: the principal can be on file while the
   *  dependant at the counter is not. */
  alsoHere?: number;
  /** The patient that now exists, for the screen to put on the script. */
  onAdded: (p: Patient) => void;
  /** Their name, the instant somebody taps Add and before the server has
   *  been asked. The screen shows it while the record is being made. */
  onAdding?: (name: string) => void;
  /** What the funder said about them, the moment they are chosen.
   *
   *  Asked for as "when the 'add it' button is clicked the patient adding
   *  modal should open together with all lookup details including phone
   *  number if possible and the user can add other details that wont be
   *  in" - so the form opens on what is known and the counter types only
   *  what the funder could not say. */
  onDraft?: (draft: TheyKnow & {
    code: string; number: string;
    /** THE AID THAT WAS TAPPED, carried rather than left to the caller.
     *
     *  The console has its own idea of which scheme is selected, and when
     *  somebody searches a number for a patient who does not exist yet it
     *  is empty. The draft was built with that one, so the form opened
     *  with no medical aid and saving wrote the blank over the record this
     *  component had just created correctly - and the patient came out as
     *  a private one. The aid is chosen HERE, so it is sent from here. */
    aid_id: number;
  }) => void;
}) {
  const toast = useToast();
  /** THE LIST, FETCHED HERE IF THE CONSOLE HAS NOT GOT IT YET.
   *
   *  `Dispense` loads the schemes only once a patient with a medical aid
   *  is on the script - `if (payHow !== "aid" || schemes.length) return` -
   *  which is deliberate and right: the console should not pay for a list
   *  it usually does not need. At the moment this component exists there
   *  is no patient at all, so that list is empty and the offer rendered
   *  with no medical aids on it at all.
   *
   *  The same laziness, moved to the place that needs the list: one GET,
   *  only when somebody has typed a card nobody here holds. */
  const [list, setList] = useState<SchemeForPicking[]>(aids);
  useEffect(() => {
    if (aids.length) { setList(aids); return; }
    let gone = false;
    api.get<SchemeForPicking[]>("/api/medical-aids")
      .then((rows) => { if (!gone) setList(rows); })
      .catch(() => { if (!gone) setList([]); });
    return () => { gone = true; };
  }, [aids]);
  const [asking, setAsking] = useState("");
  const [answer, setAnswer] = useState<Answer | null>(null);
  const [aidId, setAidId] = useState<number | null>(null);
  /** The row that was tapped, kept so the answer can say when the funder
   *  put this membership on a different fund. */
  const [aidLabel, setAidLabel] = useState("");
  const [failed, setFailed] = useState("");

  const societies = societyOptions(list);

  async function ask(id: number, label: string) {
    setAsking(label); setFailed(""); setAnswer(null); setAidId(id);
    setAidLabel(label);
    try {
      const got = await api.post<Answer>(
        "/api/claiming/which-dependant-code",
        { medical_aid_id: id, member_number: number.trim() });
      setAnswer(got);
      if (!got.found?.length) {
        setFailed(got.said || `${label} hold nobody on that number.`);
      }
    } catch (could_not) {
      setFailed(errorText(could_not, `${label} could not be asked just now.`));
    } finally {
      setAsking("");
    }
  }

  function add(who: Who) {
    if (!aidId) return;
    const aid = answer?.administrator_name || "their medical aid";

    // THE LIST GOES AND THE NAME ARRIVES, BEFORE THE SERVER IS ASKED.
    //
    //     "its takes some time loading in that buttons and yet its
    //      supposed to immediately close the results put the added
    //      patient name in the patient field while is adding in the BG"
    //
    // The wait is real and it is not ours to remove: the server puts the
    // question to the medical aid AGAIN rather than trust this browser
    // with a name, a date of birth and an identity number. What can go is
    // the person watching it. The decision has been made - they tapped a
    // name - so the screen acts on the decision and reconciles afterwards.
    setAnswer(null);
    onAdding?.(who.name);
    // AND THE FORM OPENS ON WHAT THEY ALREADY TOLD US, now, not when the
    // server comes back. The record is still built from the funder's own
    // reply server-side; this is the same answer, already on this screen,
    // used so the counter can be filling in allergies while that happens.
    onDraft?.({ ...(who.they_know || {}), code: who.code,
                number: number.trim(), aid_id: aidId });
    toast.ok(`Adding ${who.name} from ${aid}…`);

    // NOT AWAITED, ON PURPOSE. Nothing after this blocks the counter.
    api.post<Patient>("/api/patients/from-a-card", {
      // Only the card and the code. Never the name, the date of birth or
      // the identity number this is showing - the server asks the funder
      // again and builds the record from their reply, so nothing holding
      // a session can file a person the funder did not describe.
      medical_aid_id: aidId,
      member_number: number.trim(),
      dependent_code: who.code,
    }).then((made) => {
      toast.ok(`${made.first_name} ${made.last_name} added from ${aid}, `
        + `dependant code ${made.dependent_code}`);
      onAdded(made);
    }).catch((could_not) => {
      // IT FAILED AFTER THE SCREEN MOVED ON, so the message has to carry
      // the name: the counter is somewhere else by now and "that patient
      // could not be added" names nobody.
      toast.error(errorText(
        could_not, `${who.name} could not be added. Nothing was saved.`));
      onAdding?.("");
    });
  }

  return (
    <div className="card-ask">
      {!answer && !asking && (
        <>
          <span className="card-ask-lead">
            {alsoHere > 0
              ? "Somebody else on this membership? Ask their medical aid:"
              : "That looks like a membership number. Ask a medical aid "
                + "who holds it:"}
          </span>
          <div className="card-ask-aids">
            {societies.map((s) => (
              <button key={s.value} type="button" className="btn secondary small"
                      onClick={() => void ask(Number(s.value), s.label)}>
                {s.label}
              </button>
            ))}
          </div>
        </>
      )}

      {asking && (
        <span className="card-ask-lead">Asking {asking} about {number}…</span>
      )}

      {failed && <p data-said className="hint is-warn">{failed}</p>}

      {answer && (answer.found?.length ?? 0) > 0 && (
        <>
          <span className="card-ask-lead">
            {/* TWO ROWS CARRY IT, SO THE COUNTER CHOOSES. Filing a card
                under one of them silently is how a patient ends up
                somewhere nobody expects. Tapping one asks again under it,
                which is also how it gets saved. */}
            {(answer.fund_aids?.length ?? 0) > 1 && (
              <div className="wd-fund-pick">
                <span>
                  {answer.fund_name || "That fund"} is on more than one of
                  your medical aid rows. Which is this card?
                </span>
                <div className="wd-fund-row">
                  {(answer.fund_aids || []).map((a) => (
                    <button key={a.id} type="button"
                            className="btn secondary small"
                            onClick={() => void ask(a.id, a.name)}>
                      {a.name}{a.currency_code ? ` (${a.currency_code})` : ""}
                    </button>
                  ))}
                </div>
              </div>
            )}
            {!!answer.fund_name && !!aidLabel
              && (answer.fund_aids?.length ?? 0) <= 1
              && answer.fund_name.toUpperCase() !== aidLabel.toUpperCase() && (
              <span className="wd-fund">
                Answered on {answer.fund_name}, not {aidLabel}. The claim
                goes to {answer.fund_name}.
              </span>
            )}
            {answer.administrator_name || "They"} hold
            {(answer.found.length === 1) ? "s" : ""} this membership. Add
            whoever is collecting:
          </span>
          {answer.found.map((who) => (
            /* THE WHOLE ROW ADDS THEM, not the button alone.
               Every other `.product-pick` in this product is clickable -
               the patient rows directly above this list are - and this one
               carried the same class, the same pointer and the same hover
               while doing nothing until the eight-pixel button at the far
               end was hit. A row that looks pressable and is not is worse
               than one that looks inert.
               THE BUTTON STILL WINS ITS OWN PRESS, which is the rule
               `RowLink` enforces on a table row: a click that lands on a
               control is that control's. Here they do the same thing, so
               the guard is about not firing `add` twice. */
            <div key={who.code} className="product-pick pick-person"
                 onClick={(e) => {
                   if ((e.target as HTMLElement)?.closest("button")) return;
                   void add(who);
                 }}>
              <span>
                <b>{who.name || "somebody they did not name"}</b>
                <span className="muted mono"> {who.code}</span>
                {/* WHAT IS KNOWN ABOUT THEM, AND IN WORDS WHERE NOTHING IS.
                    A row drew its standing where there was one and NOTHING
                    where there was not - and the two cases look identical to
                    a reader, so a dependant the sweep never got round to
                    asking about read exactly like one whose lookup had
                    failed. That is what "their lookup is failing" was: the
                    principal is asked and comes back active, the rest come
                    off the policy list the funder volunteered, and a policy
                    line names who is on the membership without saying
                    whether their subscription is paid.
                    See `never-a-dash-for-missing-data`: say which kind of
                    nothing it is. */}
                {who.standing ? (
                  <span className="muted"> · {who.standing.toLowerCase()}</span>
                ) : (
                  <span className="muted"
                        title={"Their medical aid listed this person on the "
                               + "membership but was not asked about them "
                               + "separately. Add them and the mark beside "
                               + "their name asks."}>
                    {" "}· not asked yet
                  </span>
                )}
              </span>
              <button type="button" className="btn secondary small"
                      onClick={() => void add(who)}>
                <Plus size={14} weight="bold" />
                Add
              </button>
            </div>
          ))}
          {/* SAID, BECAUSE THE RECORD WILL NOT HAVE IT. A medical aid sends
              a name, a date of birth, an identity number and a telephone
              number. It does not send allergies or chronic conditions, and
              the dispensing check at Finish reads exactly those. A patient
              created here is clinically blank and the person adding them is
              the only one who will ever know that. */}
          <span className="card-ask-note">
            Their medical aid does not send allergies or chronic conditions.
            Add those to the patient before dispensing.
          </span>
        </>
      )}
    </div>
  );
}
