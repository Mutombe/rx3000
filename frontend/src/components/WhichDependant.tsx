/** Work the dependant code out by asking the medical aid, rather than
 *  asking the person at the counter to guess it.
 *
 *  WHAT THIS REPLACES, REPORTED FROM THE DISPENSARY OVER SEVERAL MONTHS:
 *  users pick a medical aid, type a membership number and a dependant code,
 *  are told nobody is found, and then try other scheme rows and other codes
 *  by hand - "swapping funders to see which one scores". Every attempt is a
 *  funder round trip with somebody waiting at a counter.
 *
 *  WHY THE SCHEME ROW WAS NEVER THE PROBLEM. Every fund a society runs shares
 *  one administrator code, and the administrator is who answers a lookup. For
 *  9 of the 11 routed schemes the choice between sibling rows CANNOT change
 *  who answers, so that hunt could not have worked. The fund - the part that
 *  does decide the verdict and the currency - is the one thing only the
 *  funder can tell us, and it is now asked rather than guessed.
 *
 *  WHY IT NEEDED NO NEW LOOKUP, ONLY A SCREEN. The one member lookup wired to
 *  anything needed a SAVED patient, so all the help arrived after the form
 *  was submitted: save, read a red mark, go back, edit, save again. This asks
 *  while the form is still open, from what has been typed into it, and writes
 *  nothing - an abandoned form leaves no record behind.
 *
 *  THE NAME ABOVE IS WHAT MAKES IT AUTOMATIC. A form is filled top down, so
 *  the patient's name is already sitting above the medical aid by the time
 *  anybody reaches it. Given one, this finishes by itself the moment the
 *  funder names that person. Given none, it says who each code turned out to
 *  be and the counter taps the right one.
 *
 *  AND IT IS A PROPOSAL, NEVER A SILENT WRITE. It fills the field and says
 *  whose answer that was, because a code changing under somebody with no
 *  explanation is its own kind of fault.
 */
import { useEffect, useRef, useState } from "react";

import { api, errorText } from "../api";
import { useDebounced } from "../hooks/useDebounced";
import { useToast } from "./Toast";

type Who = {
  code: string;
  number: string;
  name: string;
  standing: string;
  state: string;
  enrolment: string;
  is_this_person: boolean;
  /** True where this one's name is a typo away from the one typed. */
  nearly_this_person?: boolean;
  /** What the medical aid holds about this person: their spelling of the
   *  name, the date of birth, the national id, the telephone number. Tapping
   *  a name has to be able to fill the form, which means carrying more than
   *  a label. */
  they_know?: Known;
};

type Answer = {
  administrator: string;
  administrator_name: string;
  fund_code: string;
  /** What the fund the medical aid NAMED for this membership is called.
   *
   *  Not the row somebody picked. A card on FIRST MUTUAL HEALTH ZWG whose
   *  membership the funder places on FMGUZW is a US dollar card, and the
   *  claim already goes there - but every word on the screen used to come
   *  off the picked row, so it read as the system choosing ZWG. */
  fund_name?: string;
  found: Who[];
  blanks: string[];
  policy: { suffix?: string; first_name?: string; last_name?: string;
            status?: string }[];
  matched: string;
  complete: boolean;
  said: string;
  /** True where the code was settled on a name one typo off the typed one.
   *  Their spelling and ours differ, and only the person holding the card
   *  can say which is right - so it is said, not hidden. */
  approximate?: boolean;
  /** WHAT THE FUNDER ALREADY KNOWS ABOUT THIS PERSON. Their reply carries
   *  the date of birth, the national id and the telephone number; the
   *  counter used to read those off one screen and type them into another.
   *  Identity only - never a balance, which is stale by the next claim. */
  person?: Known;
};

export type Known = {
  first_name?: string;
  last_name?: string;
  title?: string;
  gender?: string;
  date_of_birth?: string;
  id_number?: string;
  id_type?: string;
  phone?: string;
  email?: string;
  /** Where they live, flattened from the funder's address list.
   *
   *  Spec 2.5 gives every beneficiary an `address` list and 2.7 gives each
   *  entry line1-3, suburb, city, province, country and postalCode.
   *  Nothing read it for the life of the product, so a counter retyped an
   *  address that had arrived in the same reply that named them. */
  address?: string;
};

export default function WhichDependant({
  schemeId, memberNumber, dependentCode, firstName, lastName, onPick,
  onKnown, askNow = 0, onBusy, auto = false, aidName = "",
}: {
  schemeId: string | number;
  /** What the picked medical-aid row is called, so the answer can say when
   *  the funder placed this membership on a DIFFERENT fund. Optional: a
   *  caller that does not pass it simply gets no such line. */
  aidName?: string;
  memberNumber: string;
  dependentCode: string;
  firstName?: string;
  lastName?: string;
  /** Called with the code the funder answered under. */
  onPick: (code: string) => void;
  /** Bumped by the caller to put the question NOW - when the membership
   *  number is left, or Enter is pressed in it. A debounce is a guess at
   *  when somebody has finished typing; leaving the field is them saying
   *  so, and it is the moment the answer is wanted. */
  askNow?: number;
  /** Told whenever a question is in flight, so the field that is about to
   *  fill itself can show that it is working. The spinner belongs ON the
   *  dependant code, which is the thing being worked out - not down here
   *  beside a button, which is where it was and which is invisible to
   *  somebody looking at the field they just tabbed into. */
  onBusy?: (busy: boolean) => void;
  /** Offered what the funder knows about that person, and returns the names
   *  of the fields it actually filled - which is what gets said out loud.
   *
   *  THE CALLER DECIDES, NOT THIS CONTROL. It owns the form, so it is the
   *  only thing that can tell a blank field from one somebody has typed in,
   *  and nothing here may write over the second kind. */
  onKnown?: (person: Known) => string[];
  /** ASK WITHOUT BEING ASKED, once a whole card has been typed.
   *
   *  A button is still a thing somebody has to know about, and the complaint
   *  was about user work - so where the dependant code is nobody's considered
   *  opinion yet, this fires by itself a moment after the typing stops. One
   *  call per card, never one per keystroke, and never again for the same
   *  number.
   *
   *  OFF IN THE DISPENSARY CONSOLE, on purpose. There the code comes off a
   *  record and a dispenser may have deliberately typed one; a question put
   *  behind their back that then rewrites their field is a different and
   *  worse problem than the one being fixed. There it waits to be pressed. */
  auto?: boolean;
}) {
  const toast = useToast();
  const [asking, setAsking] = useState(false);
  const [answer, setAnswer] = useState<Answer | null>(null);
  /** Why the last attempt did not work, for the line under the field. Kept
   *  separately from `answer` because a funder that could not be reached and
   *  a funder that answered about nobody are different sentences. */
  const [failed, setFailed] = useState("");
  /** Which cards have already been asked about, so neither the debounce nor
   *  a re-render can put the same question to a funder twice. */
  const already = useRef<Set<string>>(new Set());

  const scheme = String(schemeId || "").trim();
  const member = (memberNumber || "").trim();
  const canAsk = Boolean(scheme && member);

  // THE WHOLE CARD, SETTLED. Keyed on the scheme and the number because
  // those are what change the question; the dependant code is the answer and
  // must not re-ask when it is filled in.
  const card = canAsk ? `${scheme}|${member}` : "";
  const settled = useDebounced(card, 900);

  // LEAVING THE FIELD IS THE SIGNAL, and it beats the timer to it. The
  // debounce below stays as the fallback for somebody who types the number
  // and then sits still without tabbing out.
  useEffect(() => {
    if (!askNow || !canAsk || asking) return;
    void ask(false);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [askNow]);

  useEffect(() => {
    if (!auto || !settled || asking) return;
    if (already.current.has(settled)) return;
    // ONLY WHERE THE CODE IS NOT YET ANYBODY'S ANSWER. "00" is the form's own
    // default rather than a decision, so it counts as unanswered; anything
    // else was typed off a card by somebody looking at it and is left alone.
    const typed = (dependentCode || "").trim();
    if (typed && typed !== "00") return;
    void ask(false);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [auto, settled]);

  async function ask(pressed: boolean) {
    setAsking(true);
    onBusy?.(true);
    setAnswer(null);
    setFailed("");
    if (card) already.current.add(card);
    try {
      const got = await api.post<Answer>("/api/claiming/which-dependant-code", {
        medical_aid_id: Number(scheme),
        member_number: member,
        dependent_code: (dependentCode || "").trim(),
        first_name: (firstName || "").trim(),
        last_name: (lastName || "").trim(),
      });
      setAnswer(got);
      if (got.matched) {
        onPick(got.matched);
        // AND THE REST OF WHAT THEY SAID, INTO THE FIELDS NOBODY HAS FILLED.
        // The funder's reply already holds the date of birth, the national
        // id and the telephone number. Reading them off this screen and
        // typing them into the one behind it is the work being complained
        // about, and there is nothing to check: they are the medical aid's
        // own record of their own member.
        const filled = (onKnown && got.person) ? onKnown(got.person) : [];
        // SAID OUT LOUD EITHER WAY. A code that changes under somebody with
        // no explanation is its own kind of fault, and that is true whether
        // they pressed for it or it happened by itself - more so when it
        // happened by itself. The filled fields are named for the same
        // reason: they appeared without being typed.
        toast.ok(got.said + (filled.length
          ? ` Filled in from their answer: ${filled.join(", ")}.`
          : ""));
        // NOTHING LEFT ON SCREEN WHEN THERE IS NOTHING LEFT TO CHOOSE. The
        // field now holds the answer and the toast has said whose it was.
        setAnswer(null);
      } else if (!got.found.length) {
        // Nobody to offer, so the sentence is the whole answer. A toast only
        // where somebody pressed and is waiting on it; otherwise the line
        // under the field, which does not interrupt the typing.
        if (pressed) toast.error(got.said);
      }
    } catch (could_not) {
      // THE HOUSE HELPER, NOT A HAND-ROLLED `.message`. `errorText` knows
      // ApiError, Said and Refused, and logs anything else as the defect it
      // is rather than showing a person "undefined".
      const why = errorText(could_not,
        "The medical aid could not be asked just now.");
      // A FAILURE THIS ASKED FOR ITSELF IS NOT WORTH A TOAST. Nobody pressed
      // anything, so a red box over the form is the software interrupting
      // somebody to report on a question they never put. It goes in the line
      // under the field, where a press would also have put it.
      setFailed(why);
      if (pressed) toast.error(why);
    } finally {
      setAsking(false);
      onBusy?.(false);
    }
  }

  // Whom to offer: the people the funder actually named, and failing that
  // the roster where they sent one instead. Each carries what the aid holds
  // about them, because tapping one has to fill the form and not merely set
  // a two-digit code.
  const offers: { code: string; label: string; standing?: string;
                  they_know?: Known }[] =
    answer?.found.length
      ? answer.found.map((f) => ({
          code: f.code,
          label: f.name || "somebody they did not name",
          standing: f.standing,
          they_know: f.they_know,
        }))
      : (answer?.policy || []).map((p) => ({
          code: String(p.suffix || "").trim(),
          label: [p.first_name, p.last_name].filter(Boolean).join(" ")
                 || "somebody they did not name",
          standing: p.status,
          they_know: { first_name: p.first_name, last_name: p.last_name },
        })).filter((o) => o.code);

  // NOTHING AT ALL UNTIL IT CAN WORK.
  //
  // This was a disabled button with the reason in a `title`, which is a
  // tooltip - invisible on the touchscreen this is used on, and a dead
  // control teaches people to stop pressing. The button appearing IS the
  // signal that there is now enough on screen to ask.
  if (!canAsk) return null;

  return (
    <>
      {/* NO BUTTON WHERE NOBODY HAS TO PRESS ANYTHING.
          On the patient form the question is put the moment the membership
          number is left, and the spinner sits on the dependant code
          itself - so a button here is a second way to do a thing that has
          already happened, and a control that teaches people the automatic
          one cannot be trusted. The dispensary console keeps it: there the
          code comes off a record somebody may have set on purpose, so it
          is asked for rather than assumed. */}
      {!auto && (
        <button type="button" className="btn ghost sm" disabled={asking}
                onClick={() => void ask(true)}
                title="Ask the medical aid which dependant code this person is">
          {asking ? "Asking the medical aid…" : "Work out the code"}
        </button>
      )}
      {failed && <p data-said className="hint is-warn">{failed}</p>}

      {answer && !answer.matched && (
        <div data-said className="hint">
          {/* THE NAMES, NOT AN APOLOGY ABOUT THE NAMES.
              A lookup that cannot match the typed name has still succeeded
              at the only hard part: the medical aid has said who holds this
              card. Leading with the refusal buried that under a sentence
              nobody can act on. So the people come first and the
              explanation goes under them. */}
          {offers.length > 0 ? (
            <>
              <strong>This membership belongs to:</strong>
              <ul className="wd-offers">
                {offers.map((o) => (
                  <li key={o.code}>
                    <button type="button" className="btn-link small"
                            onClick={() => {
                              // EVERYTHING ABOUT THEM, NOT JUST THE CODE.
                              // Tapping a name is the counter saying "this
                              // is who is here", so their spelling of the
                              // name, their date of birth and their
                              // telephone number are theirs to supply - the
                              // whole point of the list.
                              onPick(o.code);
                              const filled = (onKnown && o.they_know)
                                ? onKnown(o.they_know) : [];
                              toast.ok(
                                `Set to ${o.label}, dependant code ${o.code}`
                                + (filled.length
                                   ? `. Filled in: ${filled.join(", ")}.`
                                   : "."));
                              setAnswer(null);
                            }}>
                      {o.code} — {o.label}
                      {o.standing ? ` (${o.standing.toLowerCase()})` : ""}
                    </button>
                  </li>
                ))}
              </ul>
              <span className="wd-why">{answer.said}</span>
            </>
          ) : answer.said}
          {/* WHICH FUND ANSWERED, where it is not the one on the row.
              The claim is routed to the fund the medical aid named for
              this membership, and that is frequently a different fund of
              the same society - frequently in a different currency. Said
              here because this is the moment somebody is looking at the
              card and can tell us we have the wrong row. */}
          {!!answer.fund_name && !!aidName
            && answer.fund_name.toUpperCase() !== aidName.toUpperCase() && (
            <span className="wd-fund">
              Answered on {answer.fund_name}, not {aidName}. The claim goes
              to {answer.fund_name}.
            </span>
          )}
        </div>
      )}
    </>
  );
}
