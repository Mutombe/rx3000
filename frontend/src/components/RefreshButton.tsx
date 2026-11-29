/** Reload what is on screen, and say that it happened.
 *
 *  WHY THIS EXISTS, AND IT IS NOT TIDINESS.
 *
 *  Twenty-eight screens had a Refresh button and every one was written again
 *  from scratch. Measured across them: some spun an icon for 350ms, some
 *  spun nothing, most said nothing at all when the data came back, and none
 *  of them stopped a second press landing on top of the first.
 *
 *  The report was "I click Refresh on the Stock department page and it
 *  doesn't do anything". It did. It reloaded the departments, got the same
 *  departments back, and moved nothing on screen - which from the counter is
 *  indistinguishable from a dead button, and the reasonable response is to
 *  press it again.
 *
 *  THREE THINGS A REFRESH HAS TO DO, and the whole point is that it is one
 *  component so it cannot do two of them on one screen and three on another:
 *
 *  1. SAY IT WAS PRESSED, at once. The icon turns the instant the press
 *     lands, before the request is even sent.
 *
 *  2. SAY WHEN IT STOPPED. Held for a minimum, because a reload that returns
 *     in 40ms is a spinner nobody sees. A spin shorter than the eye can
 *     catch is the same as no spin.
 *
 *  3. SAY WHAT HAPPENED. A toast, every time - including when nothing
 *     changed, because "nothing changed" is the answer the person was
 *     looking for and the one they currently cannot tell from a fault. And
 *     the failure says why, rather than leaving the old figures on screen
 *     looking current.
 *
 *  It also refuses a second press while the first is in flight. Two reloads
 *  racing means whichever answers last wins, and the one that answers last
 *  is not reliably the one that was asked last.
 */
import { useCallback, useRef, useState } from "react";
import { ArrowClockwise } from "@phosphor-icons/react";
import { errorText } from "../api";
import { useToast } from "./Toast";

/** How long the turning icon stays up, however fast the answer came back.
 *
 *  450ms: long enough to register as a thing that happened, short enough
 *  that it never feels like the screen is waiting on it. Below about 300 the
 *  eye reads it as a flicker and above about 700 it reads as slow. */
const SEEN_FOR = 450;

export default function RefreshButton({
  onRefresh, what, className = "btn secondary", label = "Refresh",
  title, iconOnly = false,
}: {
  /** Reload. Whatever it resolves to is ignored; whatever it throws is said. */
  onRefresh: () => unknown | Promise<unknown>;
  /** What was reloaded, in words, for the toast: "departments", "the
   *  worklist", "today's takings". Lower case - it lands mid-sentence. */
  what: string;
  className?: string;
  label?: string;
  title?: string;
  /** Just the icon, for a rail that has no room for the word. The accessible
   *  name still carries it. */
  iconOnly?: boolean;
}) {
  const [working, setWorking] = useState(false);
  // A ref as well as state: the state is for drawing, this is for refusing a
  // second press, and reading state in the handler would read the value from
  // the render that created it.
  const inFlight = useRef(false);
  const toast = useToast();

  const go = useCallback(async () => {
    if (inFlight.current) return;
    inFlight.current = true;
    setWorking(true);
    const started = Date.now();
    let failed: unknown = null;
    try {
      await onRefresh();
    } catch (e) {
      failed = e;
    }
    const left = SEEN_FOR - (Date.now() - started);
    if (left > 0) await new Promise((r) => window.setTimeout(r, left));
    inFlight.current = false;
    setWorking(false);
    /* THE NOUN IS WRITTEN MID-SENTENCE AND THIS IS THE START OF ONE.
       Each caller passes "the departments", "the dashboard", "what is owed
       to suppliers" - lower case, because they also read as "reload the
       departments" on the button's own title. A toast opens a sentence, so
       the first letter is lifted here rather than asking seventeen callers
       to write their noun twice. */
    const said = what.charAt(0).toUpperCase() + what.slice(1);
    if (failed) {
      // NOT A SILENT FAILURE. The old figures are still on screen and they
      // now look current, which is worse than an empty screen.
      toast.error(`${said} could not be reloaded: ${errorText(failed)}`);
    } else {
      toast.ok(`${said} reloaded`);
    }
  }, [onRefresh, what, toast]);

  return (
    <button
      type="button"
      className={className}
      onClick={() => void go()}
      disabled={working}
      aria-busy={working}
      aria-label={iconOnly ? `Reload ${what}` : undefined}
      title={title ?? `Reload ${what}`}>
      <ArrowClockwise size={15} className={working ? "spin" : ""} />
      {!iconOnly && <> {working ? "Reloading…" : label}</>}
    </button>
  );
}
