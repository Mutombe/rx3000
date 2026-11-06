/** Paging controls that always say how much there is.
 *
 *  The count is the point. A pager that only offers Next and Previous tells you
 *  nothing about whether you are looking at most of the data or a tenth of it,
 *  and a list quietly cut short is the failure this component exists to prevent:
 *  it looks complete, so nobody goes looking for the rest.
 *
 *  Hence "Showing 1–50 of 159" is not a nicety here, it is the primary content,
 *  and the buttons are secondary to it.
 *
 *  THE PAGES ARE NUMBERED, AND THAT IS NOT DECORATION.
 *
 *  This offered one step in each direction and a "Page 4 of 13" caption, which
 *  makes every page but the next one unreachable without repeated clicking —
 *  thirteen presses to see the oldest records in a register, and no way at all
 *  to go back to where you were after wandering. A numbered pager is also the
 *  only one that says, at a glance, HOW MUCH more there is: "of 13" is a
 *  number to read, and a row of thirteen buttons is a size to see.
 *
 *  First and Last are there because the two ends of an ordered list are the two
 *  places people actually want. The oldest sale, the newest stocktake, the
 *  bottom of an alphabetical list — each was thirteen clicks away and is now
 *  one.
 *
 *  THERE IS ONE PAGER IN THIS PRODUCT.
 *
 *  There were two: this, and a second one written inside `DataTable` with its
 *  own markup, its own class names and its own page-size list, so a register
 *  built on the governed table and a register built by hand were paged by
 *  controls that neither looked nor behaved alike. `DataTable` now renders this
 *  one, which is why it has to handle a client-paged table as readily as a
 *  server-paged one.
 */
import {
  CaretDoubleLeft, CaretDoubleRight, CaretLeft, CaretRight,
} from "@phosphor-icons/react";
import Select from "./Select";

export interface Paged<T> {
  items: T[];
  total: number;
  page: number;
  per_page: number;
  pages: number;
  has_more: boolean;
  showing_from: number;
  showing_to: number;
}

/** THE PAGE SIZES THIS PRODUCT OFFERS, and there is one list of them.
 *
 *  There were three — 25/50/100/200 here, 10/25/50/100 in `DataTable`, and
 *  25/50/100/250 in `Pager` — so the same question got a different set of
 *  answers depending on which screen asked it. Two of those lists were also
 *  wrong rather than merely different: the server clamps a page at 200
 *  (`services/paging.MAX_PER_PAGE`), so "250 per page" silently gave 200, and
 *  10 is fewer rows than fit on any screen this runs on.
 */
export const SIZES = [25, 50, 100, 200];

/** Which page buttons to draw, with gaps where the run is broken.
 *
 *  Always the first page, always the last, and a window around where you are,
 *  because those are the three things somebody paging a long list reaches for.
 *  A gap is a marker rather than a button: it is not a page, and making it
 *  clickable ("jump ten") is a control nobody recognises.
 *
 *  Seven or fewer pages are all drawn, since seven buttons is smaller than the
 *  machinery for hiding some of them.
 */
export function pageList(page: number, pages: number): (number | "gap")[] {
  if (pages <= 7) {
    return Array.from({ length: pages }, (_, i) => i + 1);
  }
  const out: (number | "gap")[] = [1];
  if (page > 3) out.push("gap");
  for (let n = Math.max(2, page - 1); n <= Math.min(pages - 1, page + 1); n += 1) {
    out.push(n);
  }
  if (page < pages - 2) out.push("gap");
  out.push(pages);
  return out;
}

export default function Pagination({
  meta,
  onPage,
  onPerPage,
  noun = "records",
  sizes = SIZES,
}: {
  meta: Pick<Paged<unknown>,
             "total" | "page" | "pages" | "per_page" | "showing_from" | "showing_to">;
  onPage: (page: number) => void;
  onPerPage?: (size: number) => void;
  /** What is being counted, so the sentence reads properly.
   *
   *  Given in the singular, and pluralised here. The tables name their rows
   *  in the singular already — `select={{ noun: "sale" }}` is what the bulk
   *  bar needs for "1 sale selected" — so a pager taking the same word printed
   *  "4,292 sale", which is the sort of thing that makes a screen look
   *  unfinished however correct the figure beside it is. */
  noun?: string;
  /** The page sizes this list offers. Defaults to 25 / 50 / 100 / 200. */
  sizes?: number[];
}) {
  // One page of results needs no controls, but it still needs the count — that
  // is what confirms nothing is hidden.
  const single = meta.pages <= 1;

  /* AN EMPTY LIST HAS ALREADY SAID SO.
   *
   * Every table in this product draws its own empty state - "No counter
   * notices", "No sales yet" - in the middle of the space the rows would have
   * filled. The pager then printed "No notices" underneath it, so Counter
   * notices showed the same fact twice, forty rows apart, in two different
   * voices. The table's own line is the better of the two: it is where
   * somebody is already looking, and it is the one written for that screen. */
  if (meta.total === 0) return null;
  /* Enough English for the nouns this product counts: sale, record, patient,
     delivery, query, dispensing, claim, box. Anything already plural is left
     alone, so a caller that passes "records" still reads properly. */
  const many = /s$|^$/.test(noun) ? noun
    : /(s|x|z|ch|sh)$/.test(noun) ? `${noun}es`
    : /[^aeiou]y$/.test(noun) ? `${noun.slice(0, -1)}ies`
    : `${noun}s`;
  const step = (to: number) => () => onPage(Math.max(1, Math.min(to, meta.pages)));

  return (
    <div className="pager">
      <div className="pager-count">
        {meta.total === 0 ? (
          `No ${many}`
        ) : (
          <>
            Showing <b>{meta.showing_from} to {meta.showing_to}</b> of{" "}
            <b>{meta.total.toLocaleString()}</b>{" "}
            {meta.total === 1 ? noun : many}
          </>
        )}
      </div>

      <div className="pager-controls">
        {onPerPage && (
          <label className="pager-size">
            Rows
            <Select
              value={String(meta.per_page ?? "")}
              onChange={(__value) => onPerPage(Number(__value))}
              options={sizes.map((n) => ({ value: String(n), label: String(n) }))}
            />
          </label>
        )}
        {!single && (
          <>
            <button className="ghost small" onClick={step(1)}
                    disabled={meta.page <= 1} aria-label="First page">
              <CaretDoubleLeft size={13} weight="bold" />
            </button>
            <button className="ghost small" onClick={step(meta.page - 1)}
                    disabled={meta.page <= 1} aria-label="Previous page">
              <CaretLeft size={13} weight="bold" />
            </button>
            {/* The numbers, which on a phone are the first thing to go: the
                count sentence and the four arrows still say where you are and
                get you anywhere, and eleven buttons in a 390px row do not. */}
            <span className="pager-pages">
              {pageList(meta.page, meta.pages).map((n, i) => (
                n === "gap"
                  ? <span key={`gap${i}`} className="pager-gap" aria-hidden="true">…</span>
                  : (
                    <button key={n} onClick={step(n)}
                            className={`ghost small${n === meta.page ? " is-here" : ""}`}
                            aria-label={`Page ${n}`}
                            aria-current={n === meta.page ? "page" : undefined}>
                      {n}
                    </button>
                  )
              ))}
            </span>
            {/* Kept for the narrow screens that hide the numbers, where it is
                the only thing saying how far through the list you are. */}
            <span className="pager-pos">
              Page {meta.page} of {meta.pages}
            </span>
            <button className="ghost small" onClick={step(meta.page + 1)}
                    disabled={meta.page >= meta.pages} aria-label="Next page">
              <CaretRight size={13} weight="bold" />
            </button>
            <button className="ghost small" onClick={step(meta.pages)}
                    disabled={meta.page >= meta.pages} aria-label="Last page">
              <CaretDoubleRight size={13} weight="bold" />
            </button>
          </>
        )}
      </div>
    </div>
  );
}
