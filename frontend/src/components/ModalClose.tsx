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
 *  IT IS ONE OF THREE WAYS OUT, NOT THE ONLY ONE.
 *
 *  Escape and a press on the backdrop still shut the dialog, and they were
 *  already there. This is the visible one, for the people who look for a
 *  visible one — which is most people, most of the time.
 */
import { X } from "@phosphor-icons/react";

export default function ModalClose({
  onClose, label = "Close without doing it",
}: {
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
