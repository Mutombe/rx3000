/** A button that shows it is working.
 *
 *  A control that fires a request and then sits there looking exactly as it did
 *  before is the single most common way software feels broken. On a counter it
 *  is worse than untidy: the operator presses it again, and again, and now three
 *  identical requests are in flight while a customer waits.
 *
 *  So the busy state is not something each call site remembers to add. Hand this
 *  an async `onClick` and it holds the promise: while it is unresolved a second
 *  press does nothing, the control says `aria-busy`, and it pulses. Nothing
 *  else to wire up, and nothing to forget.
 *
 *  NOTHING ROTATES, AND NOTHING IS SWAPPED OUT. Two deliberate decisions:
 *
 *  A control that swaps its text for a spinner changes width, which moves the
 *  buttons beside it, and the row jumps under a hand already reaching for the
 *  next one. The label stays exactly where it was.
 *
 *  And the spinner itself is gone. This product already has a loading
 *  language: wherever a value is on its way, a skeleton stands in its place
 *  at its size and pulses. A rotating glyph is that same statement in a
 *  second dialect, and two dialects on one screen is how an interface stops
 *  looking designed. A busy button now takes the skeletons' own pulse, on the
 *  same beat — if it is breathing, it is not ready.
 *
 *  The caller's icon stays put while that happens. It used to be replaced by a
 *  spinner, so a button's meaning changed the moment it was pressed.
 */
import { ReactNode, useCallback, useRef, useState } from "react";
import { type Icon } from "@phosphor-icons/react";

export default function BusyButton({
  onClick, icon: Glyph, iconSize = 14, children, busyLabel, className = "", ...rest
}: {
  /** May return a promise. While it is pending the button is busy. */
  onClick: () => unknown | Promise<unknown>;
  /** Drawn beside the label, and left alone while the action runs. */
  icon?: Icon;
  iconSize?: number;
  children?: ReactNode;
  /** Shown in place of the label while working, when there is a label. */
  busyLabel?: string;
} & Omit<React.ButtonHTMLAttributes<HTMLButtonElement>, "onClick">) {
  const [busy, setBusy] = useState(false);
  /* Unmounting mid-request is ordinary here: half these buttons reload a list,
     and the reload can navigate away. Setting state afterwards would be a
     warning in development and a leak in a long shift. */
  const alive = useRef(true);

  const run = useCallback(async () => {
    if (busy) return;                    // a second press is not a second request
    setBusy(true);
    try {
      await onClick();
    } finally {
      if (alive.current) setBusy(false);
    }
  }, [busy, onClick]);

  return (
    <button
      {...rest}
      type={rest.type ?? "button"}
      className={`${className}${busy ? " is-busy" : ""}`.trim()}
      // Not `disabled`: a disabled button loses its tooltip and its focus ring,
      // and a keyboard user tabbing through the row would find it simply gone.
      // aria-busy says what is happening, and the guard above says no twice.
      aria-busy={busy}
      onClick={run}
      ref={(el) => { if (el) alive.current = true; }}
    >
      {/* The caller's icon, unchanged, busy or not. The control pulsing is
          what says it is working — see `.is-busy` — and that is the same
          thing every skeleton on the page is doing. */}
      {Glyph && <Glyph size={iconSize} weight="bold" />}
      {busy && busyLabel ? busyLabel : children}
    </button>
  );
}
