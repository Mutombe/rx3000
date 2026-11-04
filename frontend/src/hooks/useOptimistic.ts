/** Shut the dialog on the press, and do the work behind it.
 *
 *  WHAT WAS ASKED FOR
 *
 *  "All modals everywhere should be vetted and checked and make sure that
 *  they have an optimistic ui effect, all of them, none of them should load
 *  while the modal is open when you click the action/execution button."
 *
 *  WHY IT MATTERS AT A COUNTER
 *
 *  A dialog that sits there spinning holds the whole screen hostage for as
 *  long as the network takes, and on a shop link that is sometimes four
 *  seconds. The person pressed the button because they had decided; what they
 *  want next is the next customer, not a spinner. Worse, a modal is a trap
 *  while it is busy — the thing underneath it cannot be reached, so a slow
 *  write stops the till rather than merely delaying one record.
 *
 *  `AdjustStock` has done it the right way round for a while, by hand:
 *  `onClose()` and then `void (async () => …)()`. This is that, named, so it
 *  is one line at each call site and the failure path cannot be forgotten.
 *
 *  THE FAILURE PATH IS THE WHOLE DESIGN
 *
 *  Closing first means a refusal arrives after the form is gone, and the
 *  naive version of this loses what somebody typed — which is worse than the
 *  spinner it replaced, because the spinner at least kept their work. So the
 *  caller says how to put it back, and `restore` runs before the message, so
 *  the dialog is already there when they read why.
 *
 *  Where there is nothing to restore — a one-press act with no form behind
 *  it — the message stands alone and says plainly that nothing happened.
 *
 *  WHEN NOT TO USE THIS
 *
 *  A dialog whose answer the person must read before doing anything else:
 *  a step-up asking for a code, a preview, a file being read into a form.
 *  Those are not fire-and-forget acts, and closing them early would throw
 *  away the thing the dialog exists to show. `StepUp` and `ReturnLines`'
 *  preview are deliberately left as they are.
 */
import { useCallback } from "react";

import { errorText } from "../api";
import { useToast } from "../components/Toast";

export interface Optimistically {
  /** Runs at once, on the press. Shutting the dialog belongs here. */
  shut: () => void;
  /** Runs behind the closed dialog. A rejection is caught. */
  work: () => Promise<unknown>;
  /** What to say if it fails. Written so it is true AFTER the fact, because
   *  that is when it is read: "Nothing was saved", not "Saving…".
   *
   *  Optional, because a good few of these dialogs deliberately show the
   *  server's own words and nothing else — a funder's refusal, a duplicate
   *  invoice number — and a fallback invented here would only be read when
   *  the server said nothing useful anyway. Omitted means exactly what those
   *  handlers already did. */
  failed?: string;
  /** Put the dialog back, with what was typed still in it. Called before the
   *  message, so it is on screen by the time they read why. */
  restore?: () => void;
  /** Said when it worked. Omitted where the screen behind already shows it. */
  ok?: string;
}

export function useOptimistic() {
  const toast = useToast();
  return useCallback(({ shut, work, failed, restore, ok }: Optimistically) => {
    shut();
    // Not awaited by the caller on purpose: the press is finished, and an
    // awaited promise here would put the button back in a busy state inside
    // a dialog that is no longer on the screen.
    void (async () => {
      try {
        await work();
        if (ok) toast.ok(ok);
      } catch (e) {
        restore?.();
        toast.error(failed ? errorText(e, failed) : errorText(e));
      }
    })();
  }, [toast]);
}

export default useOptimistic;
