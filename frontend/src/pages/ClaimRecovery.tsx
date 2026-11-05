/** How much this pharmacy is owed on its claims, and what to chase first.
 *
 *  WHY THIS SCREEN EXISTS WHEN EVERY FIGURE ON IT ALREADY DID
 *
 *  `claims_by_scheme` knew what each funder had been claimed and paid.
 *  `claims_outstanding` knew what was old. The remittance lines knew what had
 *  arrived and could not be matched. Getting from those to "how much am I
 *  owed, by whom, and what do I chase first" meant knowing which of six
 *  reports to run and holding the subtraction in your head.
 *
 *  A number nobody can reach is a number nobody acts on, and unrecovered claim
 *  money is the largest sum in a pharmacy here that nobody is looking at.
 *
 *  TWO CURRENCIES, NEVER ADDED
 *
 *  A pharmacy in this market bills in USD and in ZiG, and the two do not sum —
 *  not loosely, not at today's rate, not for a headline. So each currency gets
 *  its own complete set of figures and nothing on this page crosses between
 *  them. The larger book is drawn first, because somebody billing mostly in
 *  USD should not scroll past ZiG to reach the number they came for.
 *
 *  WHAT "REMITTED" MEANS HERE
 *
 *  That money has arrived, not that a claim was approved. An approval is what
 *  a funder said it would pay. "Six of twenty-four schemes remitted" is the
 *  line on this page that should keep somebody awake, and it would read quite
 *  differently — and uselessly — if it counted promises.
 */
import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ArrowRight, Coins, MicrosoftExcelLogo, Warning } from "@phosphor-icons/react";
import CurrencySwitch from "../components/CurrencySwitch";
import { inCurrency } from "../money";
import { EntityLink } from "../components/Filters";
import { api, errorText } from "../api";
import { useDownloads } from "../downloads";
import BusyButton from "../components/BusyButton";
import { BarList, ColumnChart, Donut, useSeries }
  from "../components/charts";
import ExportButton from "../components/ExportButton";
import PageHead from "../components/PageHead";
import Select from "../components/Select";
import { Highlights } from "../components/record";
import RowLink from "../components/RowLink";
import { Figure, TableSkeleton } from "../components/Skeleton";
import Th from "../components/Th";
import { useToast } from "../components/Toast";
import InfoHint from "../components/InfoHint";

interface SchemeRow {
  scheme_id: number;
  scheme: string;
  scripts: number;
  claimed: number;
  paid: number;
  outstanding: number;
  status: "remitted" | "awaiting";
}

interface Book {
  currency: string;
  claimed: number;
  paid: number;
  outstanding: number;
  scripts: number;
  schemes: number;
  remitted: number;
  rows: SchemeRow[];
  rest: { schemes: number; scripts: number; claimed: number;
          outstanding: number } | null;
}

interface Recovery {
  from: string;
  until: string;
  books: Book[];
  unallocated: { currency: string; lines: number; amount: number }[];
  /** Every currency the pharmacy trades in, not only those with a book. */
  currencies: string[];
}

/** Money, in the currency it is actually in.
 *
 *  Not `money()` from api: that formats in the base currency and would print
 *  a ZiG figure with a dollar sign in front of it, which on this screen is not
 *  a cosmetic error — it is a number somebody would act on.
 */
const WINDOWS: [string, string][] = [
  ["90", "Last 3 months"],
  ["180", "Last 6 months"],
  ["270", "Last 9 months"],
  ["365", "Last year"],
];

export default function ClaimRecovery() {
  const navigate = useNavigate();
  const toast = useToast();
  /** The chart palette, so the ring and its list agree. */
  const series = useSeries();
  const { fetchFile } = useDownloads();
  const [data, setData] = useState<Recovery | null>(null);
  const [days, setDays] = useState("270");
  /** Which book is being read.
   *
   *  A card per currency was already right arithmetic — the books are never
   *  summed — and it was still the wrong screen. Eleven schemes in USD and
   *  eleven in ZWG is twenty two rows down one scroll, and somebody chasing a
   *  USD debt reads past a ZWG book to get to it. The switch picks one; "Both"
   *  is still there for when the question is how many schemes owe anything at
   *  all. */
  const [onlyBook, setOnlyBook] = useState("");
  /** Which currencies are showing only the funders that have not paid.
   *
   *  "Six of twenty-four schemes have paid" was a badge and nothing else, so
   *  the eighteen it is really about could not be put on screen by themselves
   *  — which is the list somebody actually wants, because it is the one they
   *  are going to ring. Per book, because USD and ZWG are chased separately
   *  by different people on different days. */
  const [awaitingOnly, setAwaitingOnly] = useState<Record<string, boolean>>({});
  /** Which shape the chart takes.
   *
   *  Three, because they answer different questions and the same rows cannot
   *  answer all three at once. Bars rank the funders against each other.
   *  Columns put claimed beside paid for every funder, which is the shape of
   *  a shortfall. A ring shows one funder's weight in the whole book, which
   *  is the question "how much of this is CIMAS". */
  const [shape, setShape] = useState<"bars" | "columns" | "share">("bars");
  /** Which shop, or all of them. A group with three branches has one claims
   *  office and three sets of claims, and "which of my shops is not getting
   *  paid" is the question that finds the branch quietly failing to collect
   *  membership numbers. */
  const [branch, setBranch] = useState("");
  const [branches, setBranches] = useState<{ id: number; name: string }[]>([]);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    api.get<{ id: number; name: string }[]>("/api/branches")
      .then((all) => setBranches(Array.isArray(all) ? all : []))
      // A branch list that will not load leaves the picker showing every
      // shop, which is the honest default rather than an empty control.
      .catch(() => undefined);
  }, []);

  const load = useCallback(() => {
    setData(null);
    setFailed(false);
    api.get<Recovery>(`/api/claiming/recovery?days=${days}`
      + (branch ? `&branch_id=${branch}` : ""))
      .then(setData)
      .catch((e) => {
        setFailed(true);
        toast.error(errorText(e, "The recovery position could not be read."));
      });
  }, [days, branch, toast]);
  useEffect(load, [load]);

  /** Download the reconciliation workbook for what is on screen. */
  async function reconSheet() {
    try {
      await fetchFile(`/api/claiming/recon-sheet?days=${days}`,
                      "The claims reconciliation workbook",
                      "claims-reconciliation.xlsx");
    } catch (e) {
      toast.error(errorText(e, "The workbook could not be built."));
    }
  }

  /** Unmatched money in one currency, or nothing. */
  const loose = (currency: string) =>
    data?.unallocated.find((u) => u.currency === currency)?.amount ?? 0;

  return (
    <>
      <PageHead
        title="Claim recovery"
        hint="What each funder has been claimed, what has actually arrived, and what is still to chase"
        /* The product's own Select, not a native one. A bare `<select>` is
           `width: 100%` in this stylesheet, so in the header's action group it
           took the whole row and pushed Export onto a second line — measured,
           select at y24 and the button at y70. `.page-actions .sel` exists
           precisely to size this one. */
        also={
          <>
            {branches.length > 1 && (
              <Select value={branch} onChange={setBranch} ariaLabel="Branch"
                      options={[{ value: "", label: "All branches" },
                                ...branches.map((b) => ({ value: String(b.id),
                                                          label: b.name }))]} />
            )}
            <Select value={days} onChange={setDays} ariaLabel="Window"
                    options={WINDOWS.map(([value, label]) => ({ value, label }))} />
          </>
        }
        take={
          <>
            {/* THE FILE THIS PHARMACY ALREADY SENDS. Two sheets, a
                per-currency summary and a line for every script, in the shape
                that already travels to schemes and to the back office — so it
                drops into a habit nobody has to change. */}
            <BusyButton className="btn secondary" busyLabel="Building…"
                        onClick={reconSheet}>
              <MicrosoftExcelLogo size={14} weight="bold" /> Reconciliation
            </BusyButton>
            <ExportButton dataset="claims" label="Export" />
          </>
        } />

      {failed && (
        <div className="alert error">
          The recovery position could not be read, so nothing below is the
          current picture. <button className="linkish" onClick={load}>Try
          again</button>.
        </div>
      )}

      {/* MONEY THAT IS ALREADY YOURS AND IS SITTING IN A FILE.
          First, above the books, because it is the most answerable number on
          the screen: every line of it is a claim somebody is still chasing
          while the payment for it has already arrived. */}
      {data?.unallocated.length ? (
        <div className="card cr-loose">
          <div className="cr-loose-said">
            <Warning size={18} weight="fill" />
            <div>
              <b>
                {data.unallocated.reduce((n, u) => n + u.lines, 0)} payments
                that are not against a claim
              </b>
              <div className="muted">
                {data.unallocated
                  .map((u) => inCurrency(u.currency, u.amount)).join(" · ")}
                {" "}has arrived and has not been matched. Until it is, those
                claims still read as unpaid and somebody is chasing them.
              </div>
            </div>
          </div>
          <button className="btn secondary"
                  onClick={() => navigate("/claim-matching")}>
            Match them <ArrowRight size={14} weight="bold" />
          </button>
        </div>
      ) : null}

      {/* WHAT A BOOK ACTUALLY IS, which is not a bare table.
          This stood in for a six column table and the real thing is a card
          holding four figures, a chart of every scheme and a table of the top
          ten — so the page grew 728px when the answer landed, measured. The
          placeholder carries the same three compartments in the same order,
          and the table ghosts the ten rows it is going to get. */}
      {data === null && !failed && (
        <section className="card cr-book">
          <div className="card-head">
            <h3><span className="sk" style={{ width: "4rem" }} /></h3>
            <span className="sk" style={{ width: "11rem" }} />
          </div>
          <div className="cr-part">
            <div className="sk-card-head">
              <span className="sk sk-amount" />
              <span className="sk sk-amount" />
              <span className="sk sk-amount" />
            </div>
          </div>
          <div className="cr-part">
            <div className="cr-part-head">
              <h4>Claimed against paid, by scheme</h4>
            </div>
            {/* The chart's own shape: a label, a track, a figure, ten times. */}
            <div className="barlist">
              {Array.from({ length: 10 }, (_, i) => (
                <div className="barlist-row" key={i}>
                  <span className="sk" style={{ width: "80%" }} />
                  <span className="sk" style={{ height: 11 }} />
                  <span className="sk" style={{ width: "70%" }} />
                </div>
              ))}
            </div>
          </div>
          <div className="cr-part">
            <div className="cr-part-head">
              <h4>Every scheme in this book</h4>
            </div>
            <TableSkeleton cols={6} rows={10} rowHeight={41}
              widths={["22ch", "9ch", "12ch", "12ch", "13ch", "12ch"]}
              headers={["Medical aid", "Scripts", "Claimed", "Paid",
                        "Outstanding", "Standing"]} />
          </div>
        </section>
      )}

      {data?.books.length === 0 && (
        <div className="card">
          <p data-said className="muted">
            Nothing has been claimed in this window. That is not the same as
            nothing being owed — widen the window above to see further back.
          </p>
        </div>
      )}

      {/* WHICH BOOK. Drawn only where there is more than one, because a
          pharmacy claiming solely in USD should not be asked to choose. */}
      {data && data.currencies.length > 1 && (
        <div className="toolbar">
          <CurrencySwitch currencies={data.currencies}
                          value={onlyBook} onChange={setOnlyBook}
                          counts={Object.fromEntries(data.currencies.map((c) => [
                            c, data.books.find((b) => b.currency === c)?.schemes ?? 0,
                          ]))} />
          <span className="muted">
            {onlyBook
              ? data.books.some((b) => b.currency === onlyBook)
                ? `${onlyBook} only`
                // NOT A BLANK SCREEN, A SENTENCE. Picking a currency the
                // pharmacy trades in but has no claims in this window is a
                // real answer and worth saying out loud.
                : `Nothing claimed in ${onlyBook} in this window`
              : `${data.books.length} of ${data.currencies.length} `
                + `currencies have claims, kept apart`}
          </span>
        </div>
      )}

      {(data?.books ?? [])
        .filter((b) => !onlyBook || b.currency === onlyBook)
        .map((book) => (
        <section key={book.currency} className="card cr-book">
          <div className="card-head">
            <h3><Coins size={16} weight="bold" /> {book.currency}</h3>
            {/* THE LINE THAT SHOULD KEEP SOMEBODY AWAKE. Not approvals —
                payments. */}
            {/* THE BADGE IS THE FILTER. It already counts the funders that
                have not paid; clicking it is the shortest way from that
                number to the list it describes. */}
            <button type="button"
                    className={`badge as-filter ${
                      book.remitted === book.schemes ? "ok"
                      : book.remitted === 0 ? "danger" : "warn"}${
                      awaitingOnly[book.currency] ? " is-on" : ""}`}
                    aria-pressed={!!awaitingOnly[book.currency]}
                    title={awaitingOnly[book.currency]
                      ? "Show every funder again"
                      : "Show only the funders that have not paid"}
                    onClick={() => setAwaitingOnly((was) => ({
                      ...was, [book.currency]: !was[book.currency] }))}>
              {book.remitted} of {book.schemes} schemes have paid
            </button>
          </div>

          {/* WHEN THE UNMATCHED MONEY DWARFS THE MATCHED, SAY SO.
              Run against the real book this screen reported "0 of 11 schemes
              have paid" and $3,576 outstanding, while $412,766 sat in
              remittances nobody had linked to a claim. Every figure was
              arithmetically right and the story they told was false: the
              funders HAD paid, and the pharmacy's own records did not know.
              A screen that reports nothing received, while holding the
              evidence that a fortune was, is worse than one that says it
              cannot tell. */}
          {loose(book.currency) > book.paid && (
            <p className="cr-caveat">
              <Warning size={14} weight="fill" />
              {inCurrency(book.currency, loose(book.currency))} has arrived in
              {" "}{book.currency} and is against no claim — more than the
              {" "}{inCurrency(book.currency, book.paid)} matched below. Until
              those are matched, <b>everything here understates what has been
              paid</b>.
            </p>
          )}

          {/* Each part of the book is wrapped, so the hairline between them
              says where one ended and the next began. Stacked on margins
              alone the figures ran into the chart and the chart into the
              table, and the card read as one block of page. */}
          <div className="cr-part">
          <Highlights items={[
            { label: "Claimed",
              value: <Figure ready w="10ch">{inCurrency(book.currency, book.claimed)}</Figure>,
              hint: `${book.scripts.toLocaleString()} scripts` },
            { label: "Paid",
              value: <Figure ready w="10ch">{inCurrency(book.currency, book.paid)}</Figure>,
              hint: book.claimed > 0
                ? `${Math.round((book.paid / book.claimed) * 100)}% recovered`
                : "nothing claimed yet" },
            { label: "Outstanding",
              tone: book.outstanding > 0 ? "bad" : "ok",
              value: <Figure ready w="10ch">{inCurrency(book.currency, book.outstanding)}</Figure>,
              hint: "still to chase" },
          ]} />

          </div>

          {book.rows.length > 0 && (
            <div className="cr-part">
              <div className="cr-part-head">
                <h4>Claimed against paid, by scheme
                  {/* SAID, BECAUSE A SCALE NOBODY IS TOLD ABOUT IS A LIE.
                      A square root keeps the order and the gaps while leaving
                      the small schemes readable - on this book the largest is
                      twenty times the tenth, and linear draws the tenth as a
                      sliver nobody can compare to the sliver under it. But it
                      understates how much bigger the big one is, and a reader
                      who assumes linear misreads it. The figures are in the
                      table underneath for anyone who needs the ratio rather
                      than the shape. */}
                  <InfoHint>
                    Bar lengths use a square-root scale, so one large scheme
                    does not flatten the rest. The figures below are exact.
                  </InfoHint>
                </h4>
                <span className="cr-shape">
                  <span className="muted">
                    {book.rows.length} of {book.schemes} schemes
                  </span>
                  {/* THREE SHAPES, BECAUSE THEY ANSWER THREE QUESTIONS.
                      Bars rank the funders against each other; columns put
                      claimed beside paid, which is the shape of a shortfall;
                      the ring shows one funder's weight in the whole book. */}
                  <span className="seg" role="group" aria-label="Chart shape">
                    {([["bars", "Ranked"], ["columns", "Side by side"],
                       ["share", "Share"]] as const).map(([key, said]) => (
                      <button key={key} type="button"
                              className={shape === key ? "on" : ""}
                              aria-pressed={shape === key}
                              onClick={() => setShape(key)}>{said}</button>
                    ))}
                  </span>
                </span>
              </div>

              {shape === "bars" && (
                <BarList
                  rows={book.rows.map((r) => ({
                    label: r.scheme,
                    // THE NAME ON THE CHART IS THE WAY TO THE FUNDER. A chart
                    // of eleven funders where none of the names opens
                    // anything is a picture; this makes it a way in.
                    shown: (
                      <EntityLink to={`/claim-receivables/${r.scheme_id}`}>
                        {r.scheme}
                      </EntityLink>
                    ),
                    sub: `${r.scripts.toLocaleString()} scripts`,
                    primary: r.claimed,
                    secondary: r.paid,
                  }))}
                  format={(n) => inCurrency(book.currency, n)}
                  labels={["Claimed", "Paid"]}
                  scale="root" />
              )}

              {shape === "columns" && (
                <ColumnChart
                  columns={book.rows.map((r) => ({
                    label: r.scheme,
                    shown: (
                      <EntityLink to={`/claim-receivables/${r.scheme_id}`}>
                        {r.scheme}
                      </EntityLink>
                    ),
                    // The same two colours as the ranked bars use for the
                    // same two measures, so switching shape does not also
                    // change what the colours mean.
                    segments: [
                      { key: "Paid", value: r.paid, colour: series[1] },
                      { key: "Still owed", value: Math.max(0, r.outstanding),
                        colour: series[0] },
                    ],
                  }))}
                  format={(n) => inCurrency(book.currency, n)} />
              )}

              {shape === "share" && (
                <div className="cr-share">
                  <Donut
                    slices={book.rows.map((r, i) => ({
                      key: r.scheme,
                      value: Math.max(0, r.outstanding),
                      colour: series[i % series.length],
                    }))}
                    format={(n) => inCurrency(book.currency, n)}
                    centreLabel="still owed"
                    empty="Every funder in this book has settled." />
                  {/* The legend is the list, and every name on it opens. */}
                  <ul className="cr-share-key">
                    {book.rows.map((r, i) => (
                      <li key={r.scheme_id}>
                        <span className="cr-dot" style={{
                          background: series[i % series.length] }} />
                        <EntityLink to={`/claim-receivables/${r.scheme_id}`}>
                          {r.scheme}
                        </EntityLink>
                        <span className="num">
                          {inCurrency(book.currency, r.outstanding)}
                        </span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          )}

          <div className="cr-part">
          <div className="cr-part-head">
            <h4>Every scheme in this book</h4>
          </div>
          <table className="dt cr-table">
            <thead>
              <tr>
                <Th>Medical aid</Th>
                <Th className="num">Scripts</Th>
                <Th className="num">Claimed</Th>
                <Th className="num">Paid</Th>
                <Th className="num">Outstanding</Th>
                <Th>Standing</Th>
              </tr>
            </thead>
            <tbody>
              {book.rows
                .filter((r) => !awaitingOnly[book.currency]
                               || r.status !== "remitted")
                .map((r) => (
                <RowLink key={r.scheme_id}
                         to={`/claiming?scheme=${r.scheme_id}`}>
                  <td>
                    <b><EntityLink kind="scheme" id={r.scheme_id}>
                      {r.scheme}
                    </EntityLink></b>
                  </td>
                  <td className="num">{r.scripts.toLocaleString()}</td>
                  <td className="num">{inCurrency(book.currency, r.claimed)}</td>
                  <td className="num">{inCurrency(book.currency, r.paid)}</td>
                  <td className="num">
                    {r.outstanding > 0
                      ? <b>{inCurrency(book.currency, r.outstanding)}</b>
                      : <span className="muted">nothing</span>}
                  </td>
                  <td>
                    <span className={`badge ${r.status === "remitted" ? "ok" : "warn"}`}>
                      {r.status === "remitted" ? "has paid" : "awaiting"}
                    </span>
                  </td>
                </RowLink>
              ))}
            </tbody>
          </table>
          {awaitingOnly[book.currency] && (
            <p className="muted">
              Showing only the {book.schemes - book.remitted} funder
              {book.schemes - book.remitted === 1 ? "" : "s"} that have not
              paid. The badge above shows all of them again.
            </p>
          )}

          {/* THE REMAINDER, SAID RATHER THAN DROPPED. A table showing ten of
              twenty-four and stopping leaves a reader wondering whether the
              other fourteen are nothing or are simply not shown. Saying so is
              what makes the ten trustworthy. */}
          {book.rest && (
            <p className="cr-rest muted">
              The other {book.rest.schemes} scheme{book.rest.schemes === 1 ? "" : "s"}
              {" "}account for {inCurrency(book.currency, book.rest.claimed)} across
              {" "}{book.rest.scripts.toLocaleString()} scripts, with
              {" "}{inCurrency(book.currency, book.rest.outstanding)} outstanding.
            </p>
          )}
          </div>
        </section>
      ))}
    </>
  );
}
