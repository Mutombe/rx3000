/** Moving through a list that is longer than a screen.
 *
 *  WHY THIS IS NOT INSIDE `DataTable`
 *
 *  `DataTable` already draws exactly this, and for a table it builds itself
 *  that is the right place for it. The claims screens do not use it: their
 *  rows carry evidence lists, confirmation panels and per-row actions that a
 *  generic table cannot express, so they are written by hand — and were
 *  therefore showing the first hundred of three thousand with nothing saying
 *  so, which is the worst of both: it looks complete and is not.
 *
 *  So the control moves here and both use it. One pager, one set of words, one
 *  behaviour, whether the rows were drawn by a component or by a page.
 *
 *  SERVER OR CLIENT, SAID THE SAME WAY
 *
 *  A caller that holds every row pages in the browser; one that asks the
 *  server for a window reports what the server said. The reader cannot tell
 *  and should not have to — "1 to 100 of 3,480" means the same thing either
 *  way, and it is the sentence that stops somebody believing they have seen
 *  everything.
 */
import { CaretLeft, CaretRight } from "@phosphor-icons/react";
import Select from "./Select";

/** The sizes a person actually picks. More than this is a scroll, not a page. */
export const PAGE_SIZES = [25, 50, 100, 250];

export default function Pager({
  page, pageCount, from, to, total, perPage, onPage, onPerPage, noun = "rows",
}: {
  page: number;
  pageCount: number;
  /** The first and last row on screen, counting from one. */
  from: number;
  to: number;
  total: number;
  perPage: number;
  onPage: (page: number) => void;
  onPerPage?: (perPage: number) => void;
  /** What is being counted, for the sentence. */
  noun?: string;
}) {
  // Nothing to move through. Said rather than drawn: a pager under four rows
  // is furniture, and furniture is what makes a screen tiring.
  if (total <= perPage && page <= 1) return null;

  return (
    <div className="dt-pager">
      <span className="muted">
        {from.toLocaleString()} to {to.toLocaleString()} of{" "}
        {total.toLocaleString()} {noun}
      </span>
      <div className="dt-pager-controls">
        {onPerPage && (
          <span className="dt-pagesize">
            <Select value={String(perPage)} ariaLabel="Rows per page"
                    onChange={(v) => onPerPage(Number(v))}
                    options={PAGE_SIZES.map((n) => ({
                      value: String(n), label: `${n} per page` }))} />
          </span>
        )}
        <button type="button" className="ghost small" disabled={page <= 1}
                aria-label="The page before this one"
                onClick={() => onPage(page - 1)}>
          <CaretLeft size={13} weight="bold" />
        </button>
        <span className="muted">Page {page} of {Math.max(1, pageCount)}</span>
        <button type="button" className="ghost small" disabled={page >= pageCount}
                aria-label="The page after this one"
                onClick={() => onPage(page + 1)}>
          <CaretRight size={13} weight="bold" />
        </button>
      </div>
    </div>
  );
}

/**
 * The window of a list a page is currently showing.
 *
 * Kept here so every caller counts from one the same way. Counting from zero
 * in the arithmetic and from one in the sentence is how a list says "0 to 99
 * of 3,480" to somebody who has never counted anything from zero.
 */
export function windowOf<T>(rows: T[], page: number, perPage: number) {
  const total = rows.length;
  const pageCount = Math.max(1, Math.ceil(total / perPage));
  const current = Math.min(Math.max(1, page), pageCount);
  const start = (current - 1) * perPage;
  return {
    page: current,
    pageCount,
    rows: rows.slice(start, start + perPage),
    from: total ? start + 1 : 0,
    to: Math.min(start + perPage, total),
    total,
  };
}
