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
import { useState } from "react";

import { api } from "../api";
import { useToast } from "./Toast";

type Who = {
  code: string;
  number: string;
  name: string;
  standing: string;
  state: string;
  enrolment: string;
  is_this_person: boolean;
};

type Answer = {
  administrator: string;
  administrator_name: string;
  fund_code: string;
  found: Who[];
  blanks: string[];
  policy: { suffix?: string; first_name?: string; last_name?: string;
            status?: string }[];
  matched: string;
  complete: boolean;
  said: string;
};

export default function WhichDependant({
  schemeId, memberNumber, dependentCode, firstName, lastName, onPick,
}: {
  schemeId: string | number;
  memberNumber: string;
  dependentCode: string;
  firstName?: string;
  lastName?: string;
  /** Called with the code the funder answered under. */
  onPick: (code: string) => void;
}) {
  const toast = useToast();
  const [asking, setAsking] = useState(false);
  const [answer, setAnswer] = useState<Answer | null>(null);

  const scheme = String(schemeId || "").trim();
  const member = (memberNumber || "").trim();
  // NOT OFFERED WHERE IT CANNOT WORK. A control that is always there and
  // fails half the time teaches people to stop pressing it.
  const canAsk = Boolean(scheme && member);

  async function ask() {
    setAsking(true);
    setAnswer(null);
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
        toast.ok(got.said);
        // NOTHING LEFT ON SCREEN WHEN THERE IS NOTHING LEFT TO CHOOSE. The
        // field now holds the answer and the toast has said whose it was.
        setAnswer(null);
      } else if (!got.found.length) {
        toast.error(got.said);
      }
    } catch (could_not: any) {
      // Their sentence where there is one: every refusal from this route is
      // something the person can act on - a scheme nobody has routed, a
      // number not typed in yet.
      toast.error(could_not?.message
        || "The medical aid could not be asked just now.");
    } finally {
      setAsking(false);
    }
  }

  // Whom to offer: the people the funder actually named, and failing that
  // the roster where they sent one instead.
  const offers: { code: string; label: string; standing?: string }[] =
    answer?.found.length
      ? answer.found.map((f) => ({
          code: f.code,
          label: f.name || "somebody they did not name",
          standing: f.standing,
        }))
      : (answer?.policy || []).map((p) => ({
          code: String(p.suffix || "").trim(),
          label: [p.first_name, p.last_name].filter(Boolean).join(" ")
                 || "somebody they did not name",
          standing: p.status,
        })).filter((o) => o.code);

  return (
    <>
      <button type="button" className="btn ghost sm" disabled={!canAsk || asking}
              onClick={ask}
              title={canAsk
                ? "Ask the medical aid which dependant code this person is"
                : "Choose the medical aid and type the membership number first"}>
        {asking ? "Asking the medical aid…" : "Work out the code"}
      </button>

      {answer && !answer.matched && (
        <div data-said className="hint">
          {answer.said}
          {offers.length > 0 && (
            <ul className="wd-offers">
              {offers.map((o) => (
                <li key={o.code}>
                  <button type="button" className="btn-link small"
                          onClick={() => {
                            onPick(o.code);
                            setAnswer(null);
                          }}>
                    {o.code} — {o.label}
                    {o.standing ? ` (${o.standing.toLowerCase()})` : ""}
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </>
  );
}
