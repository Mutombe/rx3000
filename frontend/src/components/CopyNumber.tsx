/** The number on the paper, with a way to take it.
 *
 *  An Rx number is what this product is organised around and what people hand
 *  to each other: read off a bag and typed into a search, read down a
 *  telephone to a prescriber's rooms, pasted into a message. Every screen
 *  showed it and not one of them let you take it, so it was retyped —
 *  thirteen monospace characters in which a 0 and an O look alike, which is
 *  the mistake `.script-id` exists to make visible and this exists to avoid.
 *
 *  IN FRONT OF THE NUMBER, NOT AFTER IT.
 *
 *  The button leads. In a table that makes a column of them one vertical line
 *  of identical affordances at the left edge of the cell, with the numbers
 *  still a left-aligned column beside it. Placed after the value it would
 *  land at a different x on every row, because Rx numbers, draft references
 *  and "none" are not the same length.
 *
 *  THE TICK IS THE RECEIPT, NOT A TOAST.
 *
 *  A toast for a copy notifies somebody of something their own hand just did,
 *  and four of them stack up while one person collects three numbers. The
 *  glyph becomes a tick for a second and a half, in place, moving nothing. A
 *  refusal is said out loud, because that is the case where nothing happened
 *  and the person is about to paste.
 */
import { useEffect, useRef, useState } from "react";
import { Check, Copy } from "@phosphor-icons/react";
import { useToast } from "./Toast";

export default function CopyNumber({ value, what = "number", className }: {
  value?: string | null;
  /** What it is, for the name a screen reader reads and the hover shows:
   *  "Rx number", "script number". Never left to say "Copy". */
  what?: string;
  className?: string;
}) {
  const [done, setDone] = useState(false);
  const timer = useRef(0);
  const toast = useToast();

  useEffect(() => () => window.clearTimeout(timer.current), []);

  const number = (value ?? "").trim();
  // Nothing to take. A disabled button beside "New script" or "none" is an
  // affordance for something that does not exist yet, and it would hold a
  // space in every row of a table where most rows have a number.
  if (!number) return null;

  async function copy(e: React.MouseEvent) {
    // This sits inside rows that navigate on a click. Taking a number is not
    // a request to go anywhere.
    e.stopPropagation();
    e.preventDefault();
    try {
      await navigator.clipboard.writeText(number);
      setDone(true);
      window.clearTimeout(timer.current);
      timer.current = window.setTimeout(() => setDone(false), 1500);
    } catch {
      // Refused on an insecure origin and in some embedded browsers. The
      // number goes in the message, because the next thing this person was
      // going to do is paste it.
      toast.warn(`This browser would not let us copy. The ${what} is ${number} — `
                 + "select it and copy it by hand.");
    }
  }

  const name = done ? `${what} copied` : `Copy the ${what}`;
  return (
    <button type="button" onClick={copy}
            className={`copy-no${done ? " is-done" : ""}`
              + `${className ? ` ${className}` : ""}`}
            aria-label={name} title={name}>
      {done
        ? <Check size={13} weight="bold" aria-hidden="true" />
        : <Copy size={13} aria-hidden="true" />}
      {/* The tick is silent to a screen reader, so the fact is said. */}
      <span className="sr-only" role="status">
        {done ? `${number} copied` : ""}
      </span>
    </button>
  );
}
