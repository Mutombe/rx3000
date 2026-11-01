/** Moving through a list that is longer than a screen.
 *
 *  WHY THIS IS NOT INSIDE `DataTable`
 *
 *  `DataTable` pages the tables it builds itself. The claims screens do not use
 *  it: their rows carry evidence lists, confirmation panels and per-row actions
 *  that a generic table cannot express, so they are written by hand — and were
 *  therefore showing the first hundred of three thousand with nothing saying
 *  so, which is the worst of both: it looks complete and is not.
 *
 *  So a hand-written list gets a pager of its own, and that remains right.
 *
 *  WHAT IT IS NOW: THE SAME CONTROL, TAKING THE NUMBERS A PAGE ALREADY HAS.
 *
 *  It used to DRAW its own, which meant the product had three pagers — this,
 *  `Pagination`, and a third inside `DataTable` — with three sets of markup,
 *  three page-size lists and three behaviours. The claims screens stepped one
 *  page at a time with no way to reach the end; the registers had numbered
 *  pages. Same product, same job, two different controls, and improving either
 *  left the other behind.
 *
 *  This is now an adapter and nothing else. Seven screens call it with the
 *  numbers they hold — `page`, `pageCount`, `from`, `to` — and it hands them to
 *  the one pager in the shape that one expects. Nothing at those call sites
 *  changed, and all seven gained numbered pages and the two ends of the list.
 *
 *  SERVER OR CLIENT, SAID THE SAME WAY
 *
 *  A caller that holds every row pages in the browser; one that asks the
 *  server for a window reports what the server said. The reader cannot tell
 *  and should not have to — "1 to 100 of 3,480" means the same thing either
 *  way, and it is the sentence that stops somebody believing they have seen
 *  everything.
 */
import Pagination, { SIZES } from "./Pagination";

/** The sizes a person actually picks. More than this is a scroll, not a page.
 *
 *  Re-exported rather than declared, because it was declared: this file said
 *  25/50/100/250 while `Pagination` said 25/50/100/200 and `DataTable` said
 *  10/25/50/100. Two of those were wrong in a way nobody could see — the
 *  server clamps a page to 200 (`services/paging.MAX_PER_PAGE`), so "250 per
 *  page" was an option that quietly gave you 200, and a list reporting 200 of
 *  3,480 while its own control said 250 is the lie this whole component exists
 *  to prevent.
 */
export const PAGE_SIZES = SIZES;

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
    <Pagination
      noun={noun}
      meta={{
        total,
        page,
        pages: Math.max(1, pageCount),
        per_page: perPage,
        showing_from: from,
        showing_to: to,
      }}
      onPage={onPage}
      onPerPage={onPerPage}
    />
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
