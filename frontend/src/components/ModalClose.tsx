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
 *  IT IS ONE OF TWO WAYS OUT, NOT THREE.
 *
 *  This comment used to say "Escape and a press on the backdrop still shut the
 *  dialog, and they were already there". The backdrop is. Escape is not:
 *  about a dozen dialogs wrote their own key handler and the rest — the cash
 *  office's two among them — have none, so that sentence was false on most of
 *  the product and unfalsifiable by reading a page, because it was written
 *  here rather than where the dialogs are.
 *
 *  It is deliberately NOT fixed by putting a document listener in here, which
 *  is the obvious move and the wrong one. A menu, a suggestion list and a
 *  date panel inside a dialog register their own Escape when they OPEN, which
 *  is always after the dialog mounted — and document listeners run in the
 *  order they were added, so this component's would fire first and shut the
 *  whole dialog while somebody was only trying to close a dropdown inside it.
 *  Making that safe means every inner control spending the key
 *  (`e.preventDefault()`, the convention `hooks/useHotkeys` already relies
 *  on), and thirteen of them do not. That is a piece of work, not a line
 *  here, so the promise is withdrawn until it is done.
 */
import { X } from "@phosphor-icons/react";

export default function ModalClose({
  onClose, label = "Close without doing it",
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
}) {
  return (
    <button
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
