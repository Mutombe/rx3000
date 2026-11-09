/** What NH263 sent back, word for word, on the screen that asked them.
 *
 *  WHY ONE COMPONENT AND NOT FIVE TREATMENTS
 *
 *  Five screens answer a call to NH263 - the member lookup beside a patient's
 *  name, the fingerprint row in Finish, a document filed against a claim, a
 *  reversal, and the claim result. Every one of them wrote its own sentence
 *  about what happened, and a sentence written for a counter is the right
 *  thing to put in front of somebody holding medicine. It is the wrong thing
 *  to put in front of NH263: a conformance test is answered with what their
 *  platform returned, and a paraphrase of it proves nothing about the call
 *  that was made. Their text was arriving on every one of these calls and
 *  being read, used and dropped.
 *
 *  So their words are drawn by one component, in one shape, everywhere -
 *  which is also the only way five screens stay in step when a sixth is
 *  added.
 *
 *  IT IS NOT FOLDED AWAY. The house rule is that standing prose goes behind
 *  an info mark, and this is the exception that rule is for: it is not prose
 *  about the screen, it is the answer the screen went and got. Folding it
 *  would mean a tester presses a caret before every screenshot, and a
 *  dispenser never discovers the funder said anything at all.
 *
 *  THE TWO THINGS IT REFUSES TO DRAW
 *
 *  Nothing, when they said nothing - an empty quotation is a claim that they
 *  answered in words, and on some calls they do not. And nothing, when their
 *  sentence is already the one on the screen beside it: several of these
 *  surfaces fall back to the funder's own text when they have it, so the
 *  honest result there is one sentence rather than the same sentence twice.
 */
import { CaretRight } from "@phosphor-icons/react";
import { useState } from "react";

/** Whether two sentences are the same thing said twice.
 *
 *  Case, inner runs of space and trailing punctuation only. Nothing cleverer:
 *  two texts that differ by a word are two texts, and quietly collapsing them
 *  would hide the difference this component exists to show.
 */
export function sameSentence(a: string, b: string): boolean {
  const flat = (s: string) =>
    (s || "").replace(/\s+/g, " ").trim().replace(/[.;:\s]+$/, "").toLowerCase();
  const left = flat(a);
  return left.length > 0 && left === flat(b);
}

/** How long a quotation is before it is worth folding the tail of it away.
 *
 *  NH263 answer a document upload with four messages joined into one string,
 *  which runs past two hundred characters and would push the button a
 *  dispenser is reaching for off the bottom of a dialog. Everything shorter
 *  stands in full, which is almost everything.
 */
const LONG = 180;

export default function TheirWords({
  who, said, reference, ours = "", className = "",
}: {
  /** Whose words these are. The funder where one is known, because a claim is
   *  answered by a funder through NH263 rather than by NH263 itself. */
  who?: string;
  /** Their text, exactly as it arrived. Never edited, never rewritten. */
  said: string;
  /** The transaction or claim number the answer came under, which is what a
   *  test report is read against and what NH263 ask for on the telephone. */
  reference?: string;
  /** A sentence already beside this one, so the same words are never printed
   *  twice. */
  ours?: string;
  className?: string;
}) {
  const [whole, setWhole] = useState(false);
  const text = (said || "").trim();
  if (!text || sameSentence(text, ours)) return null;
  const whose = (who || "").trim() || "the funder";
  const long = text.length > LONG;
  const shown = long && !whole ? `${text.slice(0, LONG).trimEnd()}…` : text;

  return (
    <div className={`tw ${className}`.trim()}>
      <span className="tw-who">{whose} sent back</span>
      <blockquote className="tw-said">
        {shown}
        {long && (
          <button type="button" className="tw-more"
                  aria-expanded={whole}
                  onClick={(e) => { e.stopPropagation(); setWhole((on) => !on); }}>
            <CaretRight size={10} weight="bold" className="tw-caret" />
            {whole ? "Less" : "The rest of it"}
          </button>
        )}
        {/* THEIR REFERENCE, UNDER THEIR WORDS. The two are one piece of
            evidence: a quotation nobody can tie to a call is an anecdote, and
            this is the string the switch log is searched on. */}
        {(reference || "").trim() && (
          <span className="tw-ref">Under {reference}</span>
        )}
      </blockquote>
    </div>
  );
}
