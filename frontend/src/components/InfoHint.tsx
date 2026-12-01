/** The sentence under a heading, moved behind an icon.
 *
 *  WHY
 *
 *  Nearly every panel in this product carries a heading and then a sentence
 *  explaining it. Each one was worth writing — they say things a person
 *  genuinely needs once — and together they are the reason a screen reads as
 *  noise. Somebody who does a cash-up every evening has read "count what is
 *  physically there" four hundred times, and it now costs them two lines of
 *  vertical space and a moment's scanning on every visit to find the numbers
 *  underneath.
 *
 *  So the sentence stays and stops being always-on. The heading carries a
 *  small icon; the explanation is one hover or one press away.
 *
 *  HOVER *AND* PRESS, because one of them is always wrong somewhere. A till
 *  is a touchscreen and hover does not exist on it; a desk is a mouse and a
 *  press is slower than a glance. The application already has a global
 *  tooltip that adopts anything carrying `data-tip`, so hover costs nothing
 *  here — see components/Tooltips. The press opens a small panel that stays
 *  until it is dismissed, which is also what somebody reading a longer
 *  explanation actually wants.
 *
 *  WHAT DOES NOT GO IN HERE
 *
 *  Anything a person needs in order to not make a mistake. A warning, a
 *  consequence, a figure that is missing and why — those belong on the screen
 *  where they cannot be missed. This is for the explanation that helps the
 *  first time and is furniture by the tenth.
 */
import { Info, X } from "@phosphor-icons/react";
import { isValidElement, useEffect, useRef, useState } from "react";

/** The words inside a hint, whatever it is made of.
 *
 *  A hint carrying a single `<b>` stopped being a string and so lost its
 *  hover, which is the half of this that a desk actually uses. The text is
 *  read out of the markup instead of being asked for a second time: a hint
 *  written once and described again for the tooltip is two sentences that
 *  drift apart. */
function words(node: React.ReactNode): string {
  if (node === null || node === undefined || typeof node === "boolean") return "";
  if (typeof node === "string" || typeof node === "number") return String(node);
  if (Array.isArray(node)) return node.map(words).join("");
  if (isValidElement(node)) return words((node.props as any)?.children);
  return "";
}

/** Longer than this and a tooltip is a wall that follows the pointer, so the
 *  press is the only sensible way to read it. */
const TOO_LONG_TO_HOVER = 420;

export default function InfoHint({
  children, label = "What this is",
}: {
  /** The explanation. Plain text, or a little markup for a longer one. */
  children: React.ReactNode;
  /** What a screen reader announces for the button itself. */
  label?: string;
}) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLSpanElement>(null);

  // `data-tip` takes a string, so the hint's own words are read back out of
  // whatever it is made of. See `words` above.
  const said = words(children).replace(/\s+/g, " ").trim();
  const plain = said && said.length <= TOO_LONG_TO_HOVER ? said : undefined;

  useEffect(() => {
    if (!open) return;
    function away(e: MouseEvent) {
      if (!box.current?.contains(e.target as Node)) setOpen(false);
    }
    function key(e: KeyboardEvent) {
      // SPENT, so the dialog this may be inside does not close too.
      if (e.key === "Escape") { e.preventDefault(); setOpen(false); }
    }
    document.addEventListener("mousedown", away);
    document.addEventListener("keydown", key);
    return () => {
      document.removeEventListener("mousedown", away);
      document.removeEventListener("keydown", key);
    };
  }, [open]);

  return (
    <span className="ih" ref={box}>
      <button
        type="button"
        className="ih-btn"
        aria-label={label}
        aria-expanded={open}
        data-tip={plain}
        onClick={(e) => { e.preventDefault(); e.stopPropagation(); setOpen((o) => !o); }}
      >
        <Info size={15} weight={open ? "fill" : "regular"} />
      </button>
      {open && (
        <span className="ih-panel" role="note">
          <span className="ih-text">{children}</span>
          <button type="button" className="ih-shut" aria-label="Close"
                  onClick={() => setOpen(false)}>
            <X size={11} weight="bold" />
          </button>
        </span>
      )}
    </span>
  );
}

/** A heading with its explanation tucked behind the icon.
 *
 *  Exists so the pattern is one import and one shape rather than a heading
 *  and an icon assembled by hand on every panel — assembled by hand, the gap,
 *  the alignment and the heading level drift immediately.
 */
export function HintedHeading({
  children, hint, as: Tag = "h3", right, className = "",
}: {
  children: React.ReactNode;
  hint?: React.ReactNode;
  as?: "h2" | "h3" | "h4";
  /** Anything that belongs on the same line, at the far end. */
  right?: React.ReactNode;
  /** Whatever the heading being replaced already wore. Without this, swapping
   *  a styled heading for one of these silently drops its styling and the
   *  section label goes from a label to body text. */
  className?: string;
}) {
  return (
    <div className="hh">
      <Tag className={`hh-title ${className}`.trim()}>
        {children}
        {hint && <InfoHint>{hint}</InfoHint>}
      </Tag>
      {right && <div className="hh-right">{right}</div>}
    </div>
  );
}
