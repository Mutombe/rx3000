/** The uncoded shelf, decided in one sitting.
 *
 *  WHY THIS IS A PAGE AND NOT THE FIELD IN THE DISPENSARY
 *
 *  `SchemeCode` already offers the book's answer on the line being dispensed,
 *  which is right for a dispenser with the box in their hand. It cannot clear a
 *  backlog: at Care Xpress 1,605 medicines carry a code no funder can identify
 *  or none at all, and reaching them through the dispensary means waiting for
 *  each one to be dispensed and interrupting somebody mid-script to decide it.
 *
 *  WHY SEVERAL CANDIDATES ARE TAPPABLE HERE AND NOT THERE
 *
 *  That field deliberately refuses to offer a choice: mid-script, "several
 *  codes" is four lines of prose in a 130px column and the dispenser should be
 *  reading the box, not a list. Here somebody has sat down to do exactly this,
 *  with the funders' own description under each candidate — "ACYCLOVIR 200MG
 *  TABS 30S" against "...100S" is the pack size, and read side by side it is a
 *  decision rather than a guess. So the candidates are shown and each one is a
 *  button.
 *
 *  THE ORDER IS THE WHOLE VALUE
 *
 *  A code is worth nothing on a medicine that never leaves the shelf and worth
 *  most on one a funder has already answered. The server ranks claimed first,
 *  then busiest, so the first few rows are the ones failing claims today. A
 *  list in catalogue order would bury them behind fourteen thousand items that
 *  have never been sold.
 *
 *  SKIPPING IS NOT STORED
 *
 *  A skip hides the row for this sitting and no longer. Storing it would need a
 *  column and a migration to record "somebody looked and could not say", which
 *  is not a fact about the medicine — it is a fact about an afternoon. The box
 *  is still the authority, and the row comes back next time for whoever has it.
 */
import { useCallback, useEffect, useState } from "react";
import { ArrowClockwise, Check, Eye, EyeSlash } from "@phosphor-icons/react";

import { api, errorText } from "../api";
import PageHead from "../components/PageHead";
import { TableSkeleton } from "../components/Skeleton";
import { useToast } from "../components/Toast";

interface Says {
  code: string;
  descriptions: string[];
  listed_by: string[];
}

interface Row {
  product_id: number;
  name: string;
  has: string;
  /** What it carries now, in words. Never blank: a column of nothing reads as
   *  a page that failed to load. */
  has_said: string;
  category: string;
  sales: number;
  claims: number;
  confidence: string;
  codes: string[];
  says: Says[];
  said: string;
  matched_on: string;
}

interface Progress {
  products: number;
  usable: number;
  waiting: number;
  decidable: number;
  offset: number;
}

const PAGE = 40;

export default function CodesToDecide() {
  const toast = useToast();
  const [rows, setRows] = useState<Row[] | null>(null);
  const [progress, setProgress] = useState<Progress | null>(null);
  const [error, setError] = useState("");
  const [unknownToo, setUnknownToo] = useState(false);
  const [busy, setBusy] = useState<number | null>(null);
  const [typed, setTyped] = useState<Record<number, string>>({});
  /** Decided or skipped in this sitting. Held here rather than refetching the
   *  whole queue after every decision: the queue costs a read of the fifteen
   *  thousand row code book, and a pharmacist deciding forty of these would
   *  pay for it forty times. */
  const [done, setDone] = useState<Set<number>>(new Set());

  const load = useCallback(() => {
    setRows(null);
    setError("");
    api.get<{ rows: Row[]; progress: Progress }>(
      `/api/code-review/queue?limit=${PAGE}&include_unknown=${unknownToo}`)
      .then((said) => {
        setRows(said.rows ?? []);
        setProgress(said.progress ?? null);
        setDone(new Set());
      })
      .catch((e) => setError(errorText(e)));
  }, [unknownToo]);

  useEffect(() => { load(); }, [load]);

  async function take(row: Row, code: string) {
    const want = (code || "").trim();
    if (!want || busy !== null) return;
    setBusy(row.product_id);
    try {
      await api.put(`/api/code-review/${row.product_id}`, { code: want });
      toast.ok(`${row.name} is ${want} from now on, on every script and for `
               + `every funder.`);
      setDone((was) => new Set(was).add(row.product_id));
      setProgress((was) => was && { ...was, usable: was.usable + 1,
                                    waiting: Math.max(0, was.waiting - 1),
                                    decidable: Math.max(0, was.decidable - 1) });
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy(null);
    }
  }

  const left = (rows ?? []).filter((r) => !done.has(r.product_id));
  const decided = done.size;

  return (
    <>
      <PageHead
        eyebrow="Claiming"
        title="Codes to decide"
        sub={"A medicine a funder cannot identify is a claim refused in full, "
             + "with every other medicine on the script. These are the ones "
             + "waiting, the ones a funder has already answered first."}
        count={progress
          ? `${left.length} of ${progress.decidable.toLocaleString()} on this page`
          : undefined}
        also={
          <button type="button" className="btn ghost"
                  onClick={() => setUnknownToo((was) => !was)}>
            {unknownToo ? <EyeSlash size={15} /> : <Eye size={15} />}
            {unknownToo ? "Hide the ones not in the book"
                        : "Show the ones not in the book"}
          </button>
        }
        primary={
          <button type="button" className="btn" onClick={load}>
            <ArrowClockwise size={15} /> Start again
          </button>
        }
      />

      {/* The shelf, counted. Drawn as soon as the numbers arrive and not
          before: the labels are fixed and the figures are not. */}
      <div className="cd-progress">
        <p>
          {progress ? (
            <>
              <strong>{progress.usable.toLocaleString()}</strong> of{" "}
              {progress.products.toLocaleString()} medicines carry a code a
              funder can use.{" "}
              <strong>{progress.waiting.toLocaleString()}</strong> are waiting,
              and the national book offers something for{" "}
              <strong>{progress.decidable.toLocaleString()}</strong> of those.
            </>
          ) : (
            "Counting the shelf."
          )}
        </p>
        {decided > 0 && (
          <p className="cd-tally">
            {decided === 1 ? "One decided in this sitting."
                           : `${decided} decided in this sitting.`}
          </p>
        )}
      </div>

      {error && <div className="alert error">{error}</div>}

      {rows === null ? (
        <TableSkeleton cols={3} rows={6} />
      ) : left.length === 0 ? (
        <div className="empty">
          <p>
            {decided > 0
              ? "That is this page decided. Start again for the next forty."
              : unknownToo
                ? "Nothing on this shelf is waiting for a code."
                : "Nothing the book can offer for is waiting. Show the ones "
                  + "not in the book to see what is left, though those need "
                  + "the code off the box."}
          </p>
        </div>
      ) : (
        <ul className="cd-list">
          {left.map((row) => (
            <li key={row.product_id} className="cd-row">
              <div className="cd-what">
                <h3>{row.name}</h3>
                <p className="cd-has">{row.has_said}</p>
                <p className="cd-moves">
                  {row.claims > 0 && (
                    <strong>
                      {row.claims === 1 ? "On 1 claim already"
                                        : `On ${row.claims} claims already`}
                      {". "}
                    </strong>
                  )}
                  {row.sales > 0
                    ? `Dispensed ${row.sales.toLocaleString()} times.`
                    : "Never dispensed."}
                  {row.category ? ` Filed under ${row.category}.` : ""}
                </p>
                <p className="cd-rests">{row.said}</p>
              </div>

              <div className="cd-offers">
                {row.says.length > 0 ? (
                  row.says.map((said) => (
                    <button key={said.code} type="button" className="cd-take"
                            disabled={busy !== null}
                            onClick={() => void take(row, said.code)}>
                      <span className="cd-code">{said.code}</span>
                      <span className="cd-desc">
                        {said.descriptions[0] ?? "in the national code book"}
                      </span>
                      <span className="cd-who">
                        {said.listed_by.length > 0
                          ? `listed by ${said.listed_by.join(", ")}`
                          : "listed in the national book"}
                      </span>
                    </button>
                  ))
                ) : (
                  <p data-said className="cd-none">
                    No funder list names this one. The code is on the box.
                  </p>
                )}

                <div className="cd-type">
                  <label htmlFor={`cd-${row.product_id}`}>
                    Off the box
                  </label>
                  <input id={`cd-${row.product_id}`} inputMode="numeric"
                         className="mono" placeholder="020852"
                         value={typed[row.product_id] ?? ""}
                         onChange={(e) => setTyped((was) => ({
                           ...was, [row.product_id]: e.target.value }))}
                         onKeyDown={(e) => {
                           if (e.key === "Enter") {
                             void take(row, typed[row.product_id] ?? "");
                           }
                         }} />
                  <button type="button" className="btn small"
                          disabled={busy !== null
                                    || !(typed[row.product_id] ?? "").trim()}
                          onClick={() => void take(row,
                                                   typed[row.product_id] ?? "")}>
                    <Check size={14} /> Take it
                  </button>
                  <button type="button" className="btn ghost small"
                          disabled={busy !== null}
                          onClick={() => setDone((was) =>
                            new Set(was).add(row.product_id))}>
                    Skip
                  </button>
                </div>
              </div>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
