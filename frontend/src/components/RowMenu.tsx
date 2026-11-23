/** The actions on a row that are not the ones people came for.
 *
 *  WHY A ROW NEEDS ONE
 *
 *  A table grows actions the way a drawer grows keys. Every one of them was
 *  right to add - add to this bill, correct what is outstanding, the patient
 *  walked away, print the claim form - and each arrived as one more small
 *  square in the last column. Six squares of 13px icons, in an order nobody
 *  chose, is not a set of choices: it is a wall, and the two things a
 *  dispenser actually does on this screen are somewhere inside it.
 *
 *  So the row shows what it is FOR and hides what it merely allows. What is
 *  for is decided per screen, not here.
 *
 *  WHY NOT A DROPDOWN COMPONENT WE ALREADY HAVE
 *
 *  `PrintMenu` is a split button: a primary action with a caret beside it,
 *  built around a keystroke a dispensary already knew. This is the other
 *  shape - no primary, no letters, just the overflow - and bending that one
 *  into this would give every row a button that looks pressable and does
 *  nothing.
 *
 *  THE ITEMS SAY WHAT THEY DO IN WORDS. The squares they replace were icons
 *  with a `title`, which is a tooltip nobody sees on a touch screen and a
 *  hover nobody waits for behind a queue. A menu has room for the sentence.
 */
import { ReactNode, useEffect, useRef, useState } from "react";
import { DotsThreeVertical } from "@phosphor-icons/react";

export interface RowAction {
  key: string;
  label: string;
  /** Said under the label where the outcome is not obvious from the name. */
  hint?: string;
  icon?: ReactNode;
  run: () => void;
  /** Greyed WITH THE REASON rather than hidden.
   *
   *  A menu whose contents change per row teaches nobody where anything is:
   *  the item that was third last time is second now, and the one somebody
   *  wanted has simply gone with no indication of why. An item that cannot
   *  be used says so. */
  unavailable?: string;
  /** A rule above this item. */
  separated?: boolean;
}

export default function RowMenu({ actions, label = "More actions" }: {
  actions: RowAction[];
  label?: string;
}) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    function away(e: MouseEvent) {
      if (!box.current?.contains(e.target as Node)) setOpen(false);
    }
    function key(e: KeyboardEvent) {
      if (e.key === "Escape") { setOpen(false); }
    }
    /* Capture, because a row is usually itself clickable - this list sits
       inside a `RowLink` - and letting the event reach it would close the
       menu by navigating away from the row the menu belongs to. */
    document.addEventListener("mousedown", away, true);
    document.addEventListener("keydown", key);
    return () => {
      document.removeEventListener("mousedown", away, true);
      document.removeEventListener("keydown", key);
    };
  }, [open]);

  if (!actions.length) return null;

  return (
    <div className="rowmenu" ref={box}
         /* THE ROW UNDERNEATH MUST NOT FIRE. Every one of these cells sits
            in a row that navigates somewhere, so without this, opening the
            menu leaves the screen before anything can be chosen from it. */
         onClick={(e) => { e.stopPropagation(); e.preventDefault(); }}>
      <button
        type="button"
        className="btn small secondary rowmenu-open"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={label}
        title={label}
        onClick={() => setOpen(!open)}
      >
        <DotsThreeVertical size={15} weight="bold" />
      </button>
      {open && (
        <div className="rowmenu-list" role="menu">
          {actions.map((a) => (
            <button
              key={a.key}
              type="button"
              role="menuitem"
              className={a.separated ? "sep" : undefined}
              disabled={!!a.unavailable}
              title={a.unavailable || undefined}
              onClick={() => { setOpen(false); a.run(); }}
            >
              {a.icon && <span className="rowmenu-icon">{a.icon}</span>}
              <span className="rowmenu-words">
                <span className="rowmenu-label">{a.label}</span>
                {(a.unavailable || a.hint) && (
                  <span className="rowmenu-hint">{a.unavailable || a.hint}</span>
                )}
              </span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
