/** The X that shuts a dialog, in the corner where every window keeps one.
 *
 *  WHY THIS EXISTS RATHER THAN A CANCEL BUTTON
 *
 *  "In all our modals, there should be no 'Cancel' button, we should have an
 *  X in the top right corner, that's what people are used to."
 *
 *  And the reason it reads better is worth writing down, because it is not
 *  only familiarity. A dialog's button row presented two things as equal
 *  choices — *Cancel* and *Take payment* — when only one of them is a
 *  decision. Shutting a window is not an act on the pharmacy's records; it is
 *  leaving. Putting it in the corner leaves the row holding exactly what
 *  somebody opened the dialog to do, so there is one thing to read instead of
 *  two, and nobody has to decide which button is the safe one.
 *
 *  IT KEEPS A NAME.
 *
 *  An icon-only button with no accessible name is announced as "button" and
 *  is unusable without sight. The default says what pressing it does rather
 *  than what it looks like, and a caller whose dialog is mid-way through
 *  something says so instead ("Stop the count").
 *
 *  IT IS THREE WAYS OUT, AND NOW REALLY IS.
 *
 *  This comment said for a long time that "Escape and a press on the backdrop
 *  still shut the dialog, and they were already there". The backdrop was.
 *  Escape was not: about a dozen dialogs had written their own key handler and
 *  the other fifty had none, so the sentence was false on most of the product
 *  and unfalsifiable by reading a page, because it was written here rather
 *  than where the dialogs are.
 *
 *  Mounting an X is now mounting Escape, so the two cannot disagree again.
 *
 *  The mechanism is in `modalEscape.ts` rather than inlined here, because a
 *  plain listener in this file is the obvious move and the wrong one — it
 *  fires before the menus and pickers INSIDE the dialog and shuts the whole
 *  thing while somebody is closing a dropdown. What it takes to be safe is
 *  written there, and driven in a real browser by
 *  qa/escape-shuts-one-thing.mjs.
 */
import { useCallback, useRef } from "react";

import { X } from "@phosphor-icons/react";

import { useEscapeShuts } from "../modalEscape";

export default function ModalClose({
  onClose, label = "Close without doing it", escape = true,
}: {
  /** WHAT SHUTS THE DIALOG, AND IT MUST BE THE CALLER'S OWN.
   *
   *  Two dialogs passed `onClose={close}` with no `close` in scope, so it
   *  resolved to `window.close` — which a page the user navigated to is not
   *  permitted to call. Both Xs did nothing at all and nothing threw, because
   *  a bare global is a perfectly valid identifier: neither TypeScript nor
   *  the console had a word to say. Both were on the cash office.
   *  See qa/a-dialog-can-be-shut.py. */
  onClose: () => void;
  /** What a screen reader announces, where leaving means something more
   *  specific than "close". */
  label?: string;
  /** Set false for a dialog that must not be left by a stray keypress — a
   *  count being committed, a signature half drawn. The X and the backdrop
   *  are still there; only the key is withheld, and the caller then says so
   *  deliberately rather than by omission. */
  escape?: boolean;
}) {
  /* WHICH DIALOG THIS IS, so Escape can tell a nested one from the one
     behind it by looking at the page rather than by trusting the order the
     effects happened to run in. See `inFront` in modalEscape.ts: with the X
     written after a nested dialog instead of before it, the order inverts
     and Escape shut the wrong one. */
  const me = useRef<HTMLButtonElement | null>(null);
  const within = useCallback(
    () => me.current?.closest(".modal, .modal-backdrop, [role=\"dialog\"]")
          ?? me.current?.parentElement
          ?? null,
    []);

  useEscapeShuts(onClose, escape, within);
  return (
    <button
      ref={me}
      type="button"
      className="modal-shut"
      aria-label={label}
      title={label}
      onClick={onClose}
    >
      <X size={16} weight="bold" />
    </button>
  );
}
