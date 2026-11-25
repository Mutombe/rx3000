/** A short list of options, shown as a row of keys rather than a dropdown.
 *
 *  WHY THIS EXISTS
 *
 *  A dropdown costs two actions to answer: open it, then pick. That is the
 *  right trade when the list is long, because the alternative is a wall of
 *  options nobody reads. It is the wrong trade when the list is three things,
 *  and it is badly wrong at a till, where the same three things are answered
 *  a few hundred times a day with somebody standing at the counter.
 *
 *  So: three or four options are laid out and tapped once. More than that and
 *  this hands straight back to `Select`, which searches, groups and scrolls.
 *  The switch is here rather than at each call site so that a currency list
 *  that grows from two to nine does the right thing on its own, instead of
 *  turning into nine buttons across a 330px panel because the screen that
 *  chose the segmented control was written when there were two.
 *
 *  THE PROPS ARE `Select`'S PROPS. `onChange` is handed a bare string, the
 *  same as Select, so swapping one for the other at a call site is the import
 *  line and nothing else.
 */
import Select from "./Select";

export interface ChoiceOption {
  value: string;
  label: string;
  /** A second line under the label. Shown by `Select`; a key row has no room
   *  for it, which is itself a reason to hand over to Select when a list
   *  leans on hints. */
  hint?: string;
  disabled?: boolean;
  /** The mark this option's own thing carries — a wallet's logo. Drawn on the
   *  key, above the label, which is the whole point: a mark belongs where the
   *  thing it names is chosen, not on the category above it.
   *
   *  Passed straight through to `Select` when the list is too long to lay
   *  out, where it is drawn beside the label instead.
   */
  mark?: { src: string; name: string };
}

/** More than this and a row of keys is a wall, so the dropdown is better.
 *  Four rather than five: four keys of real words - "Mobile money", "Medical
 *  aid" - already wrap to two lines in the till's own payment column. */
export const TOO_MANY_TO_LAY_OUT = 4;

export default function Choice({
  value, onChange, options, id, disabled, ariaLabel, placeholder, className = "",
}: {
  value: string;
  onChange: (value: string) => void;
  options: ChoiceOption[];
  id?: string;
  disabled?: boolean;
  ariaLabel?: string;
  /** Only reaches `Select`: a key row shows every option, so there is no
   *  empty state for a placeholder to describe. */
  placeholder?: string;
  className?: string;
}) {
  /* An option carrying a hint has something to say that a key cannot show,
     and an empty-valued option ("Which wallet?") is a placeholder rather than
     an answer. Either one means this wants to be a dropdown. */
  const hinted = options.some((o) => o.hint);
  const prompts = options.some((o) => o.value === "");

  if (options.length > TOO_MANY_TO_LAY_OUT || hinted || prompts) {
    return (
      <Select
        value={value}
        onChange={onChange}
        options={options}
        id={id}
        disabled={disabled}
        ariaLabel={ariaLabel}
        placeholder={placeholder}
      />
    );
  }

  return (
    <div
      className={`seg choice ${className}`.trim()}
      role="radiogroup"
      aria-label={ariaLabel}
      id={id}
    >
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          role="radio"
          aria-checked={o.value === value}
          className={o.value === value ? "on" : ""}
          disabled={disabled || o.disabled}
          onClick={() => onChange(o.value)}
        >
          {/* THE MARK IS THE KEY'S FACE, NOT AN ORNAMENT BESIDE IT.
              Drawn beside the word first, and that was wrong on sight: these
              marks are WORDMARKS. "EcoCash EcoCash", "InnBucks InnBucks" -
              every key said its own name twice, which reads as a mistake
              rather than as a logo.
              So where there is a mark it stands in for the label, and the
              label becomes the mark's `alt`. That is what alt is for: it is
              the accessible name, it is what a screen reader announces, and
              it is what is drawn if the image does not load - so a key can
              never come up blank. A key with no mark is unchanged.
              A single mark also fits the one control height (32px) that every
              segmented control in this product holds to, which a logo stacked
              over a word does not.
              This is the house pattern rather than a new idea: the wallet
              picker in `MobileMoney.tsx` already draws its wordmarks this
              way, down to the fallback for a wallet with no logo on file. */}
          {o.mark ? (
            <span className="choice-mark">
              <img src={o.mark.src} alt={o.mark.name || o.label} />
            </span>
          ) : (
            <span className="choice-label">{o.label}</span>
          )}
        </button>
      ))}
    </div>
  );
}
