/** How a day went, in one slim bar.
 *
 *  WHAT IT IS FOR. The medical-aid tile says "10 answered · 5 refused". Those
 *  are the right numbers and they are read one at a time: a third of the
 *  day's claims came back refused, and nothing on the tile says so until
 *  somebody divides. The bar says it before it is read.
 *
 *  THE RULES IT IS BUILT TO, and each one is a thing that goes wrong without
 *  it:
 *
 *    * COLOUR IS NEVER THE ONLY ENCODING. Red against green is the pair a
 *      deuteranope cannot read - the badge hues measure 5.0 apart where the
 *      method asks for 8 - so every segment carries a word in the readout
 *      beneath, and the bar is never the only place a figure appears. The
 *      tile's own counts stay exactly where they were.
 *    * A 2px GAP OF SURFACE BETWEEN SEGMENTS. Two fills that touch read as
 *      one fill with a colour change in the middle, and the eye puts the
 *      boundary in the wrong place.
 *    * ROUNDED DATA-ENDS, SQUARE JOINS. The bar's outer ends are rounded
 *      because that is where the data stops; the inner edges are not,
 *      because a rounded inner edge invents a gap that is not in the data.
 *    * NOTHING IS DRAWN FOR A DAY WITH NO CLAIMS. An empty bar is a claim
 *      about proportion, and there is no proportion of nothing. It says so in
 *      words instead - never a dash.
 *
 *  `muted` is deliberately not a segment. A cancelled claim left the question
 *  rather than answering it, so it is not a share of the answers.
 */
import { useChartPalette } from "../chartPalette";

export interface Verdicts {
  /** Answered in full. */
  ok?: number;
  /** Answered in part, or needing somebody to look. */
  warn?: number;
  /** Asked, not yet answered. */
  waiting?: number;
  /** Refused. */
  bad?: number;
}

interface Props {
  counts: Verdicts;
  /** What the things being counted are, for the readout: "claims", "lines". */
  noun?: string;
  /** Hide the words under the bar where the caller already prints them. */
  bare?: boolean;
}

const ORDER: { key: keyof Verdicts; word: string }[] = [
  { key: "ok", word: "answered in full" },
  { key: "warn", word: "answered in part" },
  { key: "waiting", word: "still waiting" },
  { key: "bad", word: "refused" },
];

export default function VerdictBar({ counts, noun = "claims", bare }: Props) {
  const pal = useChartPalette();
  const parts = ORDER
    .map(({ key, word }) => ({
      key, word, n: Math.max(0, Math.round(counts[key] ?? 0)),
      colour: pal.status[key as "ok" | "warn" | "waiting" | "bad"],
    }))
    .filter((p) => p.n > 0);
  const total = parts.reduce((sum, p) => sum + p.n, 0);

  // NO PROPORTION OF NOTHING. Said in words, because a bar of nothing and a
  // bar that has not loaded look identical.
  if (total === 0) {
    return (
      <p className="verdict-bar-empty">
        No {noun} were sent, so there is nothing to answer for.
      </p>
    );
  }

  return (
    <div className="verdict-bar-wrap">
      <div
        className="verdict-bar"
        role="img"
        aria-label={parts
          .map((p) => `${p.n} ${p.word}`)
          .join(", ") + ` of ${total} ${noun}`}
      >
        {parts.map((p, i) => (
          <span
            key={p.key}
            className="verdict-seg"
            title={`${p.n} of ${total} ${noun} ${p.word}`}
            style={{
              // The share of the whole, less nothing: the gap is drawn as a
              // border so it never steals width from a one-claim segment.
              flexGrow: p.n,
              background: p.colour,
              borderTopLeftRadius: i === 0 ? 4 : 0,
              borderBottomLeftRadius: i === 0 ? 4 : 0,
              borderTopRightRadius: i === parts.length - 1 ? 4 : 0,
              borderBottomRightRadius: i === parts.length - 1 ? 4 : 0,
            }}
          />
        ))}
      </div>
      {!bare && (
        <div className="verdict-bar-says">
          {parts.map((p, i) => (
            <span key={p.key} className="verdict-key">
              {i > 0 && <span className="verdict-sep" aria-hidden="true">·</span>}
              <span className="verdict-dot" style={{ background: p.colour }}
                    aria-hidden="true" />
              {p.n} {p.word}
            </span>
          ))}
        </div>
      )}
    </div>
  );
}
