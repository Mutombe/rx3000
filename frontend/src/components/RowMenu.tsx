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
 *  hover nobody waits for behind a queue. A menu has room for the words.
 *
 *  TWO OR THREE OF THEM, THOUGH, NOT A SENTENCE EACH. The first draft put
 *  the label and a second explanatory line on every item, and four of those
 *  is a wall of grey prose that has to be read through every single time to
 *  find the one thing somebody came to press. The sentence moved to the
 *  `title`; the label is what a dispenser would say out loud.
 */
import { ReactNode, useCallback, useEffect, useRef, useState }
  from "react";
import { createPortal } from "react-dom";
import { DotsThreeVertical } from "@phosphor-icons/react";

export interface RowAction {
  key: string;
  label: string;
  /** The longer reading, ON THE HOVER rather than under the label.
   *
   *  It used to be drawn beneath every item, which turned a four-item menu
   *  into nine lines of prose - and by the tenth visit a dispenser is
   *  reading past all of it to reach the one word that tells them which row
   *  of the menu to press. The words are kept because the first visit is
   *  real; they are just no longer in the way of the hundredth. */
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
  /** The list itself, which is NOT inside `box` - see the portal below. */
  const list = useRef<HTMLDivElement>(null);
  /** Where the list is pinned, in viewport coordinates. See `place`. */
  const [at, setAt] = useState<{ top: number; right: number } | null>(null);

  /** Pin the list to the trigger, IN THE VIEWPORT.
   *
   *  WHY THE LIST LEAVES THE TABLE ALTOGETHER
   *
   *  Three ancestors each make a menu inside the row unusable, and the
   *  first two are deliberate:
   *
   *    - `td.actions` is `overflow: hidden`, with a comment saying why: an
   *      action column too narrow for its buttons must look wrong rather
   *      than paint out over the page background.
   *    - `.dt-scroll` is `overflow-x: auto, overflow-y: hidden`.
   *    - `.dt tbody tr` animates in with `animation: row-in ... both`, and
   *      `both` persists the `to` keyframe. `to { transform: none }`
   *      computes as the IDENTITY MATRIX, not the keyword `none` - measured:
   *      `matrix(1, 0, 0, 1, 0, 0)`, on every row, for ever. Any transform
   *      other than `none` makes an element the containing block for a
   *      fixed-position descendant.
   *
   *  So `position: absolute` is clipped to the cell and `position: fixed` is
   *  positioned against the ROW rather than the viewport - measured, its
   *  right edge landed on the table's edge instead of the screen's, and
   *  nothing of the bottom item was painted at all. Neither is a bug in any
   *  of those three rules; the menu simply cannot live inside them.
   *
   *  Portalled to `document.body`, where there is no transform above it and
   *  nothing clips it. The cost is that its place has to be measured rather
   *  than declared, and re-measured when anything moves - which is what the
   *  listeners below are for.
   */
  const place = useCallback(() => {
    const trigger = box.current?.querySelector("button");
    if (!trigger) return;
    const r = trigger.getBoundingClientRect();
    /* RIGHT-ALIGNED TO THE BUTTON, because this is the last column of a
       table: aligned on its left edge the menu opens off the right of the
       screen. Measured from the right of the viewport so the browser does
       not need the menu's own width to place it. */
    /* FLIPPED ABOVE THE BUTTON NEAR THE FOOT OF THE SCREEN. The last rows
       of a long table are the ones at the bottom of the window, so a menu
       that only ever opens downward is unusable on exactly the rows a
       dispenser scrolls to. 230px is the tallest this menu gets. */
    const tall = list.current?.getBoundingClientRect().height || 230;
    const room = window.innerHeight - r.bottom;
    setAt({
      top: room < tall + 12 ? Math.max(8, r.top - tall - 4) : r.bottom + 4,
      right: Math.max(8, window.innerWidth - r.right),
    });
  }, []);

  useEffect(() => {
    if (!open) return;
    place();
    function away(e: MouseEvent) {
      /* BOTH BOXES. The list is portalled out of `box`, so checking the
         trigger's wrapper alone treats a click on a menu ITEM as a click
         outside - the menu closes and the action never runs. */
      const t = e.target as Node;
      if (!box.current?.contains(t) && !list.current?.contains(t)) {
        setOpen(false);
      }
    }
    function key(e: KeyboardEvent) {
      // SPENT, so the dialog this row may be inside does not close too.
      if (e.key === "Escape") { e.preventDefault(); setOpen(false); }
    }
    /* Capture, because a row is usually itself clickable - this list sits
       inside a `RowLink` - and letting the event reach it would close the
       menu by navigating away from the row the menu belongs to. */
    document.addEventListener("mousedown", away, true);
    document.addEventListener("keydown", key);
    /* A FIXED BOX DOES NOT TRAVEL WITH WHAT IT POINTS AT. The row scrolls,
       the menu stays where it was, and it ends up labelling a different
       row - so it is re-placed on anything that moves. Capture, because the
       scroll happens on `.dt-scroll` rather than on the window. */
    window.addEventListener("scroll", place, true);
    window.addEventListener("resize", place);
    return () => {
      document.removeEventListener("mousedown", away, true);
      document.removeEventListener("keydown", key);
      window.removeEventListener("scroll", place, true);
      window.removeEventListener("resize", place);
    };
  }, [open, place]);

  if (!actions.length) return null;

  return (
    <div className="rowmenu" ref={box}
         /* THE ROW UNDERNEATH MUST NOT FIRE. Every one of these cells sits
            in a row that navigates somewhere, so without this, opening the
            menu leaves the screen before anything can be chosen from it. */
         onClick={(e) => { e.stopPropagation(); e.preventDefault(); }}>
      <button
        type="button"
        /* `.icon-btn`, not `.btn small secondary`: this sits in a row of
           action icons and has to be as quiet as the two beside it. It also
           ends the specificity fight - `.btn.small` is two classes and beat
           every rule `.rowmenu-open` tried to set, so `padding-inline: 0`
           never applied and the trigger rendered 41x32 instead of square. */
        className="icon-btn rowmenu-open"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={label}
        title={label}
        onClick={() => setOpen(!open)}
      >
        <DotsThreeVertical size={15} weight="bold" />
      </button>
      {open && createPortal(
        <div className="rowmenu-list" role="menu" ref={list}
             /* The row it was opened from navigates somewhere; out here the
                menu is no longer a descendant of it, so a click cannot
                reach the row - but a stray one must not reach the page
                behind either. */
             onClick={(e) => { e.stopPropagation(); }}
             style={at
               ? { top: at.top, right: at.right }
               /* Off-screen until it has been measured, so nothing is ever
                  painted in the top-left corner for one frame. */
               : { top: -9999, right: -9999 }}>
          {actions.map((a) => (
            <button
              key={a.key}
              type="button"
              role="menuitem"
              className={a.separated ? "sep" : undefined}
              disabled={!!a.unavailable}
              /* THE SENTENCE IS ON THE HOVER, NOT UNDER THE LABEL.
                 "the options button is showing clustured shitty UI, why not
                 just put 2-3 word buttons". Four items, each a sentence with
                 a second sentence under it, is nine lines of prose in a menu
                 somebody opened to press one thing. The reason an item is
                 GREYED still shows under it - that one is not furniture,
                 because without it the item has simply gone dim for no
                 stated reason. */
              title={a.unavailable || a.hint || undefined}
              onClick={() => { setOpen(false); a.run(); }}
            >
              {a.icon && <span className="rowmenu-icon">{a.icon}</span>}
              <span className="rowmenu-words">
                <span className="rowmenu-label">{a.label}</span>
                {a.unavailable && (
                  <span className="rowmenu-hint">{a.unavailable}</span>
                )}
              </span>
            </button>
          ))}
        </div>,
        document.body)}
    </div>
  );
}
