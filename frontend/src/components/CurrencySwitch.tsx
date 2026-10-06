/** Which money a claims screen is showing.
 *
 *  WHY EVERY CLAIMS SCREEN NEEDS ONE
 *
 *  A pharmacy here claims in USD and in ZWG, and the two are never summed —
 *  the backend has computed per currency since the recovery work went in. The
 *  screens then showed the biggest book and said nothing about the other,
 *  which is the worst possible reading of correct arithmetic: the figures were
 *  right and the page implied they were everything.
 *
 *  It also breaks "worst first". A list of payments sorted by amount with two
 *  currencies in it puts every ZWG line above every USD one, because the
 *  number is larger. The biggest number is not the biggest debt.
 *
 *  WHAT IT OFFERS IS WHAT EXISTS
 *
 *  The currencies come from the data, not from a fixed pair. A pharmacy that
 *  has never taken a ZWG claim is not asked to choose between two things when
 *  it only has one, and one that starts taking ZAR tomorrow gets the option
 *  without anybody editing a list.
 *
 *  AND IT LOOKS LIKE EVERY OTHER CHOICE OF TWO OR THREE THINGS HERE, because
 *  `.seg` already exists and a second segmented control with its own tokens is
 *  how two controls that mean the same thing end up looking different on
 *  neighbouring screens.
 */

export default function CurrencySwitch({
  currencies, value, onChange, counts,
}: {
  /** The currencies present in the data, as the server found them. */
  currencies: string[];
  /** The chosen one, or "" for all of them together. */
  value: string;
  onChange: (currency: string) => void;
  /** How many rows sit in each, where the screen knows. */
  counts?: Record<string, number>;
}) {
  // Nothing to switch between. A pharmacy claiming only in USD should not be
  // shown a control with one option in it, which reads as a question.
  if (currencies.length < 2) return null;

  return (
    <div className="seg" role="group" aria-label="Which currency">
      {/* "All" is offered but is not the default anywhere, because adding two
          currencies is the mistake this control exists to prevent. It is here
          for counting rows, not for reading money. */}
      {currencies.map((code) => (
        <button key={code} type="button"
                className={value === code ? "on" : ""}
                aria-pressed={value === code}
                onClick={() => onChange(code)}>
          {code}
          {counts?.[code] !== undefined && (
            <span className="muted"> {counts[code].toLocaleString()}</span>
          )}
        </button>
      ))}
      <button type="button"
              className={value === "" ? "on" : ""}
              aria-pressed={value === ""}
              title="Every currency at once. Counts only: the amounts belong to
                     different money and must not be added."
              onClick={() => onChange("")}>
        Both
      </button>
    </div>
  );
}
