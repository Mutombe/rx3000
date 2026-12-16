/* THE COUNT'S FINISH LINE.
 *
 * Four counts were opened at this pharmacy and one line was ever counted.
 * The page could open a count and take an entry, and at no point could
 * anybody see how far through it they were - so a count over a department
 * was a walk with no end in sight, and every one of them was abandoned.
 * "i see nothing practical in it" is the report, and it was fair.
 *
 * A count is a job with a finish line, and this is the finish line: every
 * product in scope, which are counted, which are not, what disagreed and
 * what that is worth. The three filters are the three questions actually
 * asked at a shelf - what is left, what disagreed, and what has been done -
 * rather than a filter for every column.
 *
 * SHELF ORDER, NOT ALPHABETICAL. Somebody is walking a room. The server
 * orders by bin and the table does not re-sort, because a list that reads
 * in a different order from the shelves is a list that makes people walk
 * twice.
 */
import { useCallback, useEffect, useState } from "react";
import { api, errorText, money } from "../api";
import { useToast } from "../components/Toast";
import { Figure, TableSkeleton } from "../components/Skeleton";
import Th from "../components/Th";

export type SheetRow = {
  product_id: number;
  name: string;
  code: string;
  bin: string;
  per_pack: number;
  unit_cost: number;
  selling_price: number;
  here: number;
  counted: number | null;
  expected: number | null;
  variance: number | null;
  at_stake: number | null;
  note: string;
  /** What somebody said the prices ought to be, still pending. Null where
   *  nobody proposed a change, which is not the same as proposing nought. */
  new_cost_price: number | null;
  new_unit_price: number | null;
  first_counted: number | null;
  counted_at: string | null;
  batches: {
    rows: number; counted: number; gap: number; says: string;
    expired_units: number; short_dated_units: number;
    unrecorded_units: number;
  } | null;
};

type Sheet = {
  reference: string;
  status: string;
  scope: string;
  rows: SheetRow[];
  page: number; pages: number; per_page: number; matching: number;
  standing: {
    in_scope: number; counted: number; left: number;
    disagreed: number; at_stake: number; says: string;
  };
};

const SHOWS = [
  { key: "left", label: "Left to count" },
  { key: "variance", label: "Disagreed" },
  { key: "counted", label: "Counted" },
  { key: "all", label: "Everything" },
] as const;

export default function CountWorksheet(
  { takeId, reloadKey, onCount, onPrice }: {
    takeId: number;
    /** Bumped by the page whenever a count is recorded, so the sheet
        follows the work instead of being refreshed by hand. */
    reloadKey: number;
    onCount: (row: SheetRow) => void;
    onPrice: (row: SheetRow) => void;
  }) {
  const [sheet, setSheet] = useState<Sheet | null>(null);
  const [loading, setLoading] = useState(true);
  const [show, setShow] = useState<string>("left");
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const toast = useToast();

  const load = useCallback(() => {
    setLoading(true);
    const ask = new URLSearchParams({
      q, show, page: String(page), per_page: "50" });
    api.get<Sheet>(`/api/stock-takes/${takeId}/worksheet?${ask}`)
      .then((r) => setSheet(r))
      .catch((e) => toast.error(errorText(e)))
      .finally(() => setLoading(false));
  }, [takeId, q, show, page]);

  // The search waits for typing to stop. A count's scope is thousands of
  // lines and a query per keystroke is a query per keystroke.
  useEffect(() => {
    const t = setTimeout(load, q ? 250 : 0);
    return () => clearTimeout(t);
  }, [load, reloadKey]);

  useEffect(() => { setPage(1); }, [q, show]);

  const s = sheet?.standing;
  // NOUGHT IS A PROPORTION TOO. A bar that is absent until the first line is
  // counted hides the one thing somebody wants to see at the start, which is
  // how much there is to do.
  const through = !s || !s.in_scope ? 0
    : Math.round((s.counted / s.in_scope) * 100);

  return (
    <div className="card cw">
      <div className="cw-head">
        <div className="cw-said">
          <h3>Where this count has got to</h3>
          {/* SAID IN WORDS, not left as a pair of figures to be read as a
              score. The sentence is the server's, because the same sentence
              has to appear on the variance sheet. */}
          <p className="cw-sentence">
            <Figure ready={!!s} w="34ch">{s?.says}</Figure>
          </p>
        </div>
        <div className="cw-tallies">
          <div className="cw-tally">
            <span className="cw-n"><Figure ready={!!s} w="4ch">
              {s?.counted?.toLocaleString()}</Figure></span>
            <span className="cw-what">counted</span>
          </div>
          <div className="cw-tally">
            <span className="cw-n"><Figure ready={!!s} w="4ch">
              {s?.left?.toLocaleString()}</Figure></span>
            <span className="cw-what">to go</span>
          </div>
          <div className={`cw-tally${s && s.disagreed ? " is-off" : ""}`}>
            <span className="cw-n"><Figure ready={!!s} w="4ch">
              {s?.disagreed?.toLocaleString()}</Figure></span>
            <span className="cw-what">disagreed</span>
          </div>
          <div className={`cw-tally${s && s.at_stake ? " is-off" : ""}`}>
            <span className="cw-n"><Figure ready={!!s} w="7ch">
              {s ? money(s.at_stake) : ""}</Figure></span>
            <span className="cw-what">at cost</span>
          </div>
        </div>
      </div>

      <div className="cw-bar" role="img"
           aria-label={s ? `${through} per cent counted` : "counting"}>
        <span className="cw-bar-done" style={{ width: `${through}%` }} />
      </div>

      <div className="cw-tools">
        <span className="cw-shows" role="tablist" aria-label="Show">
          {SHOWS.map((one) => (
            <button key={one.key} type="button" role="tab"
                    aria-selected={show === one.key}
                    className={`cw-show${show === one.key ? " is-on" : ""}`}
                    onClick={() => setShow(one.key)}>{one.label}</button>
          ))}
        </span>
        <input type="search" className="cw-find" value={q}
               aria-label="Find a product in this count"
               placeholder="Name, shop code, or scan a barcode"
               onChange={(e) => setQ(e.target.value)} />
      </div>

      {loading && !sheet ? (
        <TableSkeleton cols={6}
          headers={["Shelf", "Medicine", "System", "Counted", "Difference", ""]}
          shapes={["code", "text", "money", "money", "money", "actions"]} />
      ) : !sheet || sheet.rows.length === 0 ? (
        /* NEVER A DASH, AND NEVER "no results". What is empty and why it is
           empty are different sentences, and the second is the useful one. */
        <p className="cw-none">
          {q.trim()
            ? `Nothing in this count matches "${q.trim()}". It may be outside the scope: ${sheet?.scope ?? "this count"}.`
            : show === "left"
            ? "Every line in scope has been counted. Close the count to post the differences."
            : show === "variance"
            ? "Nothing counted so far disagrees with the system."
            : show === "counted"
            ? "Nothing has been counted yet. Find a product below, or print the sheet and walk the shelf."
            : `This count covers nothing: ${sheet?.scope ?? ""}.`}
        </p>
      ) : (
        <>
        <table className="dt cw-table">
          <thead><tr>
            <Th className="cw-bin-col">Shelf</Th>
            <Th>Medicine</Th>
            <Th className="num">System</Th>
            <Th className="num">Counted</Th>
            <Th className="num">Difference</Th>
            <th className="actions" />
          </tr></thead>
          <tbody>
            {sheet.rows.map((r) => {
              const off = r.variance !== null && r.variance !== 0;
              return (
                <tr key={r.product_id}
                    className={off ? "cw-row is-off" : "cw-row"}>
                  <td className="cw-bin">
                    {r.bin || <span className="muted">no shelf recorded</span>}
                  </td>
                  <td>
                    <b>{r.name}</b>
                    {r.code && <span className="muted small"> · {r.code}</span>}
                    {/* The boxes, where they were counted, and whether they
                        accounted for the total. Said on the row rather than
                        hidden behind it, because an expiry found during a
                        count is the finding, not a detail of it. */}
                    {r.batches && r.batches.rows > 0 && (
                      <span className="cw-batchline">
                        {r.batches.rows} batch{r.batches.rows === 1 ? "" : "es"}
                        {r.batches.expired_units > 0 &&
                          <b className="cw-expired">
                            {" · "}{r.batches.expired_units} out of date</b>}
                        {r.batches.short_dated_units > 0 &&
                          <b className="cw-short">
                            {" · "}{r.batches.short_dated_units} short dated</b>}
                        {r.batches.unrecorded_units > 0 &&
                          <b className="cw-unknown">
                            {" · "}{r.batches.unrecorded_units} not on file</b>}
                        {r.batches.says && <i className="cw-gap">
                          {" · "}{r.batches.says}</i>}
                      </span>
                    )}
                    {/* WHAT THE COMMIT WILL DO TO THE PRICE, on the row
                        rather than behind the dialog that set it. A count
                        that quietly changes what the till charges on nine
                        products is a count somebody discovers at the next
                        sale; this is the only screen where it can be seen
                        before it happens, and taken back. */}
                    {(r.new_cost_price !== null
                      || r.new_unit_price !== null) && (
                      <span className="cw-repricing">
                        on commit:
                        {r.new_cost_price !== null && (
                          <> cost {money(r.unit_cost)} {"\u2192"}{" "}
                          <b>{money(r.new_cost_price)}</b></>
                        )}
                        {r.new_cost_price !== null
                          && r.new_unit_price !== null && ","}
                        {r.new_unit_price !== null && (
                          <> price {money(r.selling_price)} {"\u2192"}{" "}
                          <b>{money(r.new_unit_price)}</b></>
                        )}
                      </span>
                    )}
                    {r.note && <span className="cw-note">{r.note}</span>}
                  </td>
                  <td className="num">{r.counted === null ? r.here : r.expected}</td>
                  <td className="num">
                    {r.counted === null
                      ? <span className="muted">not counted</span>
                      : r.counted}
                  </td>
                  <td className="num">
                    {/* A LINE THAT AGREED SAYS SO, IN A WORD.
                        A nought here is indistinguishable at a glance from
                        an empty cell, and an empty cell is what an
                        uncounted line has - so the one row somebody can
                        stop thinking about looked exactly like the rows
                        they still have to walk to. */}
                    {r.variance === null ? (
                      <span className="muted small">not counted yet</span>
                    ) : r.variance === 0 ? (
                      <span className="cw-agrees">agrees</span>
                    ) : (
                      <>
                        <span className={r.variance > 0 ? "cw-up" : "cw-down"}>
                          {r.variance > 0 ? "+" : ""}{r.variance}
                        </span>
                        {!!r.at_stake && <span className="cw-cost">
                          {money(r.at_stake)}</span>}
                      </>
                    )}
                  </td>
                  <td className="actions">
                    <button type="button" className="linkish small"
                            onClick={() => onCount(r)}>
                      {r.counted === null ? "Count" : "Recount"}
                    </button>
                    {/* THE PRICE IS PART OF THE JOB. A count is when somebody
                        is holding the box and reading the label, which is the
                        one moment the cost and the price can be corrected
                        without a second trip to another screen. */}
                    <button type="button"
                            className={`linkish small${
                              r.new_cost_price !== null
                              || r.new_unit_price !== null
                                ? " is-pending" : ""}`}
                            title={r.counted === null
                              ? "Correct the shelf location now. Count it "
                                + "first to have a price ride the count."
                              : "Correct the cost, the price or the shelf. "
                                + "Prices are applied when the count is "
                                + "committed."}
                            onClick={() => onPrice(r)}>
                      {r.new_cost_price !== null || r.new_unit_price !== null
                        ? "Repricing" : "Price"}
                    </button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
        {sheet.pages > 1 && (
          <span className="till-pager">
            <button type="button" className="linkish small"
                    disabled={sheet.page <= 1}
                    onClick={() => setPage((n) => Math.max(1, n - 1))}>
              Back
            </button>
            <span className="muted small">
              Page {sheet.page} of {sheet.pages}
              {" · "}{sheet.matching.toLocaleString()} line
              {sheet.matching === 1 ? "" : "s"}
            </span>
            <button type="button" className="linkish small"
                    disabled={sheet.page >= sheet.pages}
                    onClick={() => setPage((n) => n + 1)}>
              Next shelf
            </button>
          </span>
        )}
        </>
      )}
    </div>
  );
}
