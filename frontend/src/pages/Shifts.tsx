import { FormEvent, useEffect, useState } from "react";
import Pagination from "../components/Pagination";
import { useToast } from "../components/Toast";
import ModalClose from "../components/ModalClose";
import TillReading from "../components/TillReading";
import RowLink, { RowActions } from "../components/RowLink";
import { CaretDown, ListNumbers, Warning } from "@phosphor-icons/react";
import PettyCash from "../components/PettyCash";
import CashUp from "../components/CashUp";
import OpenDrawer from "../components/OpenDrawer";
import InfoHint, { HintedHeading } from "../components/InfoHint";
import { api, countedSaid, expectedSaid, fmtDateTime, floatSaid, money,
         errorText, prefetchRoute, varianceSaid } from "../api";
import { Shift, ShiftTakings } from "../types";
import { EntityLink } from "../components/Filters";
import { Figure, GhostRows, Refreshable, TableSkeleton } from "../components/Skeleton";
import Person from "../components/Person";
import PageHead from "../components/PageHead";
import { useSession } from "../session";
import ReportsPicker from "../components/ReportsPicker";
import CashUpSlipButton from "../components/CashUpSlipButton";
import ExportButton from "../components/ExportButton";
import Th from "../components/Th";
import { useRowPicker } from "../hooks/useRowPicker";
import { useOpenDocument } from "../openDocument";

/** Drawers still open from earlier days, and the sentence about them.
 *
 *  The sentence comes from the server because the threshold does. Eighteen
 *  hours is `services/till.STANDING_FOR_HOURS` and it already decides whether
 *  an open drawer means somebody is at a counter; a second copy of the number
 *  on this screen is two answers about the same drawer.
 */
interface StandingDrawer {
  id: number; user: string; till_no: string; run_number: number;
  opened_at: string; days: number;
}
interface Standing {
  after_hours: number; drawers: StandingDrawer[]; says: string;
  /** The explanation, which the banner keeps behind an icon. */
  says_why?: string;
}

/** The words a teller uses, not the words the database uses. */
const METHOD_LABEL: Record<string, string> = {
  cash: "Cash", card: "Card / swipe", mobile_money: "Mobile money",
  medical_aid: "Medical aid", loyalty: "Loyalty points",
};

/** A run as one interval: "03 Nov, 08:44 to 08:45".
 *
 *  The closing time repeats only the part of the date that changed, because a
 *  run almost always ends on the day it started and printing the date twice is
 *  four columns of noise for the one case in fifty where it does not.
 */
function runSpan(s: Shift): React.ReactNode {
  const opened = thisYearShort(fmtDateTime(s.opened_at));
  if (!s.closed_at) {
    return <>{opened} <span className="badge">still open</span></>;
  }
  const closed = thisYearShort(fmtDateTime(s.closed_at));
  // Same day: "03 Nov, 08:44" and "03 Nov, 08:51" share everything up to the
  // time, so only the time is said twice.
  const cut = opened.lastIndexOf(", ");
  if (cut > 0 && closed.slice(0, cut) === opened.slice(0, cut)) {
    return <>{opened} to {closed.slice(cut + 2)}</>;
  }
  return <>{opened} to {closed}</>;
}

/** A date in the year we are in, without the year.
 *
 *  THE YEAR IS SIX CHARACTERS THIS COLUMN CANNOT AFFORD.
 *
 *  Printed on both ends of a run that crossed midnight it cost the column
 *  twelve, which is what clipped "01 Nov, 2026, 08:39 to 03 Nov, ..." and
 *  took the room the cashier's name needed. A shift history is read within
 *  weeks of the shift, so the year is the one part of the date nobody is
 *  reading it for — and a run from an earlier year keeps it, because there it
 *  is the whole point.
 */
function thisYearShort(when: string): string {
  const year = String(new Date().getFullYear());
  return when.replace(`, ${year},`, ",");
}

export default function Shifts() {
  /* WHO MAY SEE WHAT A DRAWER SHOULD HOLD.
   *
   * `cash.reconcile` is admin, manager and accountant - the people who CHECK
   * a drawer. Everyone else counts it, which `cash.count` still allows and
   * which this screen still does.
   *
   * The tiles are hidden here AND the figures are withheld by the server;
   * this is the second of the two, not the control. `CashUp` says it in its
   * own words: "a control that relies on the front end choosing not to
   * display something it was given is not a control, it is an honour system
   * with extra steps." Hiding them alone would leave `/shifts/{id}/takings`
   * answering anybody who asked it. */
  const mayReconcile = useSession().can("cash.reconcile");
  const [current, setCurrent] = useState<Shift | null>(null);
  /* Whether the till has been asked yet, which `current` alone cannot say: a
     null shift before the answer and a null shift after it are the same value
     and opposite statements. */
  const [shiftKnown, setShiftKnown] = useState(false);
  const [history, setHistory] = useState<Shift[]>([]);
  const [historyUnknown, setHistoryUnknown] = useState(false);
  /* WHICH PAGE OF THE HISTORY, AND HOW MANY THERE ARE.
   *
   *  The endpoint used to answer `?limit=50` with a flat list, which is the
   *  failure `services/paging` was written about - "a list endpoint that
   *  silently truncates is worse than one that refuses, because it returns
   *  something that looks complete". Ten weeks of a single till, far less on
   *  a busy one, and the shift before that could not be reached from this
   *  screen at all. Nothing on screen said there was more. */
  const [historyPage, setHistoryPage] = useState(1);
  const [historyPer, setHistoryPer] = useState(25);
  const [historyMeta, setHistoryMeta] = useState<{
    total: number; page: number; pages: number; per_page: number;
    showing_from: number; showing_to: number;
  } | null>(null);
  const [loading, setLoading] = useState(true);
  const [notes, setNotes] = useState("");
  const [takings, setTakings] = useState<ShiftTakings | null>(null);
  /* Same distinction the shift itself makes: a null takings that was never
     answered and one that came back refused are the same value and opposite
     statements, and a card left pulsing for ever is the second pretending to
     be the first. */
  const [takingsUnknown, setTakingsUnknown] = useState(false);
  const [standing, setStanding] = useState<Standing | null>(null);
  /** WHETHER THE LIST OF STANDING DRAWERS IS OPEN. Closed to start.
   *
   *  The sentence already carries the two facts somebody acts on - how many
   *  there are and how old the oldest is - so the list under it is detail
   *  for whoever is going to do something about it today. Left open it put
   *  five rows between the warning and the takings it is warning about. */
  const [standingOpen, setStandingOpen] = useState(false);
  const toast = useToast();
  const openDocument = useOpenDocument();
  const [busy, setBusy] = useState(false);
  const [counting, setCounting] = useState<Shift | null>(null);

  /** A committed cash-up as a sheet. Fetched rather than linked, because the
   *  API needs the session's own header and a bare href carries none.
   *
   *  REPORTED AS DOING NOTHING, and it did nothing: it opened a blob URL in a
   *  new window, which the desktop shell has nowhere to put. See
   *  openDocument.ts — the shell saves the file and asks the machine to open
   *  it, a browser tab still gets its tab, and a blocked pop-up says so
   *  instead of looking like a dead button.
   */
  function sheet(shiftId: number) {
    return openDocument(`/api/shifts/${shiftId}/cashup.pdf`, "that sheet",
                        `cash-up-shift-${shiftId}.pdf`);
  }
  /** Which read is open, and for which shift.
   *
   *  One piece of state for both, because they are the same sheet declared
   *  differently: an X is a question and a Z is the close. */
  const [reading, setReading] =
    useState<{ id: number; kind: "x" | "z" } | null>(null);

  function load() {
    api.get<Shift | null>("/api/shifts/current").then((shift) => {
      setCurrent(shift);
      setShiftKnown(true);
      // Only meaningful once a shift exists; skipped entirely on single-currency tills.
      // Not asked for at all without the capability: the server refuses it,
      // and a refusal this screen went looking for would raise a red toast
      // on a cashier doing nothing wrong.
      if (shift && mayReconcile) {
        api.get<ShiftTakings>(`/api/shifts/${shift.id}/takings`)
          .then((t) => { setTakings(t); setTakingsUnknown(false); })
          .catch((e) => {
            setTakings(null); setTakingsUnknown(true);
            toast.error(errorText(e, "This shift's takings could not be read."));
          });
      } else {
        setTakings(null);
        setTakingsUnknown(false);
      }
    }).catch((e) => { setShiftKnown(true); toast.error(errorText(e)); });
    /* A DRAWER NOBODY CLOSED, WHICH IS NOT THE SAME AS A DRAWER IN USE.
       Read here rather than worked out on this screen, because the hours that
       separate the two are the server's number and the till already uses it
       to decide whether somebody is standing at a counter. Silent on a
       failure: a notice that could not be read must not be shown as "every
       drawer is fine", and nor is it worth a toast on a screen somebody came
       to for something else. */
    api.get<Standing>("/api/shifts/standing")
      .then(setStanding)
      .catch(() => setStanding(null));
    api.get<{
      items: Shift[]; total: number; page: number; pages: number;
      per_page: number; showing_from: number; showing_to: number;
    }>(`/api/shifts?page=${historyPage}&per_page=${historyPer}`)
      .then((r) => {
        /* AN OLDER SERVER STILL ANSWERS WITH A FLAT LIST.
           The app on a till and the API it talks to are updated by two
           different things - the installer and a deploy - so for some
           minutes one of them is newer. Reading `r.items` off an array gives
           `undefined`, which this page would have shown as "No shifts
           recorded yet": a cash-up history that has silently gone blank is
           the worst possible way to be briefly out of step. */
        if (Array.isArray(r)) {
          setHistory(r as unknown as Shift[]);
          setHistoryMeta(null);
        } else {
          setHistory(r.items ?? []);
          setHistoryMeta({
            total: r.total, page: r.page, pages: r.pages,
            per_page: r.per_page, showing_from: r.showing_from,
            showing_to: r.showing_to,
          });
        }
        setHistoryUnknown(false);
      })
      // A `.finally` is not a `.catch`: the skeleton went away and an empty
      // table took its place, saying this till has never been cashed up.
      .catch(() => { setHistory([]); setHistoryMeta(null);
                     setHistoryUnknown(true); })
      .finally(() => setLoading(false));
  }

  /* RELOADED WHEN THE PAGE CHANGES, which is the whole point of the pager.
     `[]` would have left the page number changing and the rows standing
     still - a control that moves and nothing happens, which reads as broken
     rather than as empty. */
  useEffect(load, [historyPage, historyPer]);

  /* Summed from the per-currency takings, in base. The shift row carries a
     card total and a medical aid total and no equivalent for the two a teller
     actually counts out. */
  const cashTaken = (takings?.currencies ?? [])
    .reduce((n: number, c: any) => n + (c.in_base_cash ?? c.cash ?? 0), 0);
  const mobileTaken = (takings?.currencies ?? [])
    .reduce((n: number, c: any) => n + (c.mobile_money ?? 0), 0);



  /** WHICH SHIFT "TODAY'S CASH-UP" MEANS, worked out rather than asked for.
   *
   *  The open shift, if there is one - that is what a cashier standing here
   *  at five o'clock means by it. Where none is open, today's most recent
   *  run, because a teller who has just closed and wants the slip again has
   *  nothing open to point at and would otherwise be told there is no shift.
   *
   *  NOT "the newest shift", which is the tempting version: at eight in the
   *  morning before anybody has opened a till that resolves to yesterday's
   *  run, and a slip headed with yesterday's date handed over with today's
   *  bag is the one mistake this button could make.
   */
  const today = new Date().toDateString();
  const todaysShift = current
    ?? history.find((h) => new Date(h.opened_at).toDateString() === today)
    ?? null;

  /* Ticks, the bar and the export. The rows passed are the ones ON
     SCREEN, so a filter or a page turn drops the ticks for anything
     that left; see hooks/useRowPicker.tsx. */
  const pick = useRowPicker(takings?.currencies ?? [], (c) => c.currency, { noun: "currency" });
  return (
    <>
      <PageHead
        title="Cash Office"
        hint="Opening float, takings by tender and end-of-shift cash-up"
        count={<Figure ready={shiftKnown} w="13ch">
          {shiftKnown && (current ? "A shift is open" : "No shift open")}
        </Figure>}
        /* EVERY CASH-UP, WHICH IS WHERE A SHORTAGE IS FOUND.
           One cash-up on a screen says whether tonight balanced. Forty of them
           in a sheet say which till, and which person, is short every Friday,
           and that is a question no single screen can answer. */
        /* TWO CONTROLS IN A SLOT WHOSE COMMENT SAYS "ONE CONTROL, NOT
           THREE" - and it is the right slot for both. `take` is named for
           "work leaving: export, print", and these are precisely those two:
           one shift on a roll, and every cash-up ever taken as a file. The
           slip is first because the slots run quietest to loudest. */
        take={<>
          <CashUpSlipButton
            shiftId={todaysShift?.id ?? null}
            says={shiftKnown
              ? "No till has been opened today, so there is nothing to cash up"
              : "Still reading today's shift"} />
          <ExportButton dataset="shifts" />
        </>}
        reports={
          <ReportsPicker module="Till" first={[
            "cashup_history", "no_sales", "voids_and_refunds",
            "cashier_performance", "daily_totals"
          ]} />
        }
      />

      {/* ABOVE EVERYTHING, because it is about the figures underneath it.
          A drawer open since last month means every sale taken at that till
          since is keyed to one run, so the takings on this screen are a
          month's trade presented as a shift. Said before the numbers rather
          than after them. */}
      {!!standing && standing.drawers.length > 0 && (
        /* ONE LINE, and the paragraph that used to be here is behind the
           icon. It said four true things, and a reader only needs the first
           one to know not to trust the totals below; the other three are an
           explanation they read once. */
        <div className="st-note is-bad st-standing">
          <Warning size={16} weight="fill" />
          <span className="st-standing-says">
            {/* THE SENTENCE IS THE HANDLE, where there is a list to open.
                A separate "show them" control beside it would be a second
                thing to aim at saying the same thing as the first.

                The hint stays OUTSIDE this button rather than inside it. A
                button within a button is not openable by keyboard and the
                outer one swallows the click - the same fault that took five
                attempts to find when a row was eating the field inside it. */}
            {standing.drawers.length > 1 ? (
              <button type="button" className="st-standing-toggle"
                      aria-expanded={standingOpen}
                      aria-controls="st-standing-list"
                      onClick={() => setStandingOpen((was) => !was)}>
                {standing.says}
                <CaretDown size={11} weight="bold" aria-hidden="true" />
              </button>
            ) : standing.says}
            {standing.says_why && <InfoHint label="Why this matters">
              {standing.says_why}
            </InfoHint>}
          </span>
          {/* ACTIONABLE, which it was not. The one thing to do about a
              drawer open for 67 days is count it, and the button for that
              was eleven columns to the right and far down the page. */}
          {standing.drawers.length === 1 && (
            <button className="btn sm" onClick={() => {
              const d = standing.drawers[0];
              setCounting(history.find((h) => h.id === d.id)
                ?? ({ id: d.id, opened_at: d.opened_at,
                      user: { full_name: d.user } } as any));
            }}>
              <ListNumbers size={14} weight="bold" /> Count it
            </button>
          )}
        </div>
      )}
      {/* Several of them: each named on its own row, because one sentence
          cannot carry four tills and the names are what somebody acts on. */}
      {!!standing && standing.drawers.length > 1 && standingOpen && (
        <div className="st-standing-list" id="st-standing-list">
          {standing.drawers.map((d) => (
            <div className="st-standing-row" key={d.id}>
              <span>
                <b>{d.user || "Somebody"}</b>
                {d.till_no ? ` · till ${d.till_no}` : ""}
                {d.run_number ? ` · run ${d.run_number}` : ""}
              </span>
              <span className="muted">
                open since {fmtDateTime(d.opened_at)}
              </span>
              <button className="btn ghost sm" onClick={() => setCounting(
                history.find((h) => h.id === d.id)
                ?? ({ id: d.id, opened_at: d.opened_at,
                      user: { full_name: d.user } } as any))}>
                Count it
              </button>
            </div>
          ))}
        </div>
      )}

      {/* SCOPED LOADING, AND THE ORDER OF THE ARMS.
       *
       * The whole of this hung on `current`, so six tile labels, two panel
       * headings with their sentences and nine column heads were withheld
       * until the till had answered and then arrived as though they had been
       * fetched. They had not: the labels are written here and say the same
       * thing on every visit, and only the money under them comes from
       * anywhere.
       *
       * So the tiles are the frame, drawn while the answer is still coming,
       * and the offer to start a shift sits after `shiftKnown` — because a
       * screen that has not been told anything must not offer to open a till
       * that is already open. */}
      {!shiftKnown || current ? (
        <>
          {/* SIX TILES IN A FOUR-WIDE GRID put four on one row and two
              on the next, which is the ragged shape this page was
              criticised for. Its own grid, sized for six.

              AND NOT FOR WHOEVER IS COUNTING. The float sits beside the
              takings, and float + cash takings is what the drawer should
              hold - so this row is the expected figure, in the largest type
              on the page, directly above the box the count is typed into.
              Photographed at Chinamano on 19 December 2026: tiles reading a
              $100 float and $362 of cash, and a denomination count
              underneath coming to $462.00 exactly.

              The page keeps everything the person counting needs: the
              drawer to count, the notes and coins, the slip. What goes is
              the answer. */}
          {mayReconcile && (
          <div className="stat-six">
            <div className="card stat hero">
              {/* This was the expected drawer total, in the largest type on the
                  page, directly above the box you type your count into. The
                  float is the useful part and gives nothing away: it is what
                  was in the drawer before trading, not what should be in it
                  now. */}
              <div className="label">Opening float</div>
              <div className="value">
                <Figure ready={!!current} w="11ch">
                  {current && floatSaid(current.opening_float)}
                </Figure>
              </div>
              <div className="hint">
                {current && current.opening_float === null
                  ? "Nobody counted it, so tonight cannot be checked against it"
                  : "Counted in at the start of this shift"}
              </div>
            </div>
            {/* Cash and mobile money were both missing from this row, which
                on a Zimbabwean counter is most of the money: the headline
                showed the card total and the scheme total and left out the two
                the teller actually counts. */}
            <div className="card stat">
              <div className="label">Cash takings</div>
              <div className="value">
                <Figure ready={!!takings} w="9ch">{money(cashTaken)}</Figure>
              </div>
              <div className="hint">net of change given</div>
            </div>
            <div className="card stat">
              <div className="label">Mobile money</div>
              <div className="value">
                <Figure ready={!!takings} w="9ch">{money(mobileTaken)}</Figure>
              </div>
            </div>
            <div className="card stat">
              <div className="label">Card takings</div>
              <div className="value">
                <Figure ready={!!current} w="9ch">
                  {current && money(current.card_total)}
                </Figure>
              </div>
            </div>
            <div className="card stat">
              <div className="label">Medical aid</div>
              <div className="value">
                <Figure ready={!!current} w="9ch">
                  {current && money(current.medical_aid_total)}
                </Figure>
              </div>
            </div>
            <div className="card stat">
              <div className="label">Transactions</div>
              <div className="value">
                <Figure ready={!!current} w="3ch">{current?.sales_count}</Figure>
              </div>
              <div className="hint">
                since{" "}
                <Figure ready={!!current} w="14ch">
                  {current && fmtDateTime(current.opened_at)}
                </Figure>
              </div>
            </div>
          </div>
          )}

          {/* THE COUNT COMES FIRST, under the tiles.
              It used to sit below two tables and the petty cash panel, so
              somebody opening this screen to cash up scrolled past
              everything they did not need to reach the one thing they came
              for. The tables are what you read when the count does not
              agree, which is afterwards. */}
          {current && <CashUp shiftId={current.id} onCounted={load} />}

          {/* AND THE SAME FIGURES IN A TABLE. Gating the tiles and
              leaving these would have moved the answer six inches down
              the page: 'Takings by currency' is cash per drawer, which
              is the half of float-plus-takings that is not the float.

              Also, without this a cashier would be shown "this shift's
              takings could not be read" - the page asks for nothing it
              may not have, so there is nothing to fail. */}
          {mayReconcile && (<>
          <div className="card">
            <HintedHeading hint="Each currency has its own drawer. Cash is shown net of change, because change leaves the drawer in whichever currency it was given.">
              Takings by currency
            </HintedHeading>
            {takingsUnknown ? (
              <div className="empty">
                <b>This shift&rsquo;s takings could not be read</b>
                <p>
                  That is not a statement that no money has come in. Reload the
                  page before counting a drawer against it.
                </p>
              </div>
            ) : takings && takings.currencies.length === 0 ? (
              <div className="empty">
                Nothing has been taken on this shift yet, so every drawer still
                holds what was counted into it.
              </div>
            ) : (
              /* `dt`, which it never had. A bare table is styled by nothing,
                 so this one drew 41px rows beside the 72px rows of every
                 other table in the product - caught by the row-height
                 guard, which is the only way anybody was going to notice. */
              <table className="dt">
                <thead>
                  <tr>
              {pick.head}<Th>Currency</Th><Th className="num">Opening float</Th><Th className="num">Cash (net)</Th>
                    <Th className="num">Card</Th><Th className="num">Mobile money</Th>
</tr>
                </thead>
                {!takings ? (
                  <GhostRows cols={6} rows={2}
                             widths={["1.25rem", "6ch", "8ch", "8ch", "8ch",
                                      "8ch"]} />
                ) : (
                <tbody>
                  {takings.currencies.map((c) => (
                    <tr key={c.currency}>
                {pick.cell(c)}
                      <td>
                        <b>{c.currency}</b>
                        {c.is_base && <span className="badge muted set-beside">base</span>}
                      </td>
                      <td className="num">{c.opening_float === null
                        ? <span className="muted">not counted</span>
                        : c.opening_float.toFixed(2)}</td>
                      <td className="num">{c.cash.toFixed(2)}</td>
                      <td className="num">{c.card.toFixed(2)}</td>
                      <td className="num">{c.mobile_money.toFixed(2)}</td>
                    </tr>
                  ))}
                </tbody>
                )}
                    {pick.bar}
      </table>
            )}
          </div>

          {/* Read against the sheet they fill in by hand, which has a column
              per wallet and per bank rather than one for "mobile money". */}
          <div className="card">
            <HintedHeading hint="EcoCash and Omari settle separately, and so do the banks behind a swipe. This is the same split as the teller sheet.">
              What it came in on
            </HintedHeading>
            {takingsUnknown ? (
              <div className="empty">
                What the money came in on could not be read. Reload the page
                before reading this against a teller sheet.
              </div>
            ) : takings && (takings.instruments?.length ?? 0) === 0 ? (
              <div className="empty">
                No payment on this shift names a wallet or a bank yet.
              </div>
            ) : (
              <table className="dt dt-wide">
                <thead>
                  <tr>
                    <Th>Instrument</Th><Th>Currency</Th>
                    <Th className="num">Payments</Th>
                    <Th className="num">Taken</Th>
                    {/* The base currency is this pharmacy's own setting, so the
                        code waits and the word that makes the column readable
                        does not. */}
                    <th className="num">
                      In <Figure ready={!!takings} w="4ch">{takings?.base_currency}</Figure>
                    </th>
                  </tr>
                </thead>
                {!takings ? (
                  <GhostRows cols={5} rows={3} secondLine={[0]}
                             widths={["14ch", "6ch", "4ch", "8ch", "8ch"]} />
                ) : (
                <tbody>
                  {(takings.instruments ?? []).map((i, n) => (
                    <tr key={n}>
                      <td>
                        {/* THE SERVER'S LABEL, not the instrument's code.
                            This printed `i.instrument`, which is `cash_usd`
                            or `ecocash`, on the one screen a teller reconciles
                            their drawer from. `instrument_totals` has sent the
                            pharmacy's own name for it all along — see
                            `services/cashup` — and it was not being read. */}
                        <b>{i.label || METHOD_LABEL[i.method] || i.method}</b>
                        {i.instrument && (
                          <div className="muted small">
                            {METHOD_LABEL[i.method] ?? i.method}
                          </div>
                        )}
                        {/* Said rather than left blank: a swipe with no bank
                            on it cannot be matched to a settlement. */}
                        {!i.instrument && i.method !== "cash" && (
                          <div className="muted small">not named on the sale</div>
                        )}
                      </td>
                      <td>{i.currency}</td>
                      <td className="num">{i.count}</td>
                      <td className="num">{i.amount.toFixed(2)}</td>
                      <td className="num">{money(i.in_base)}</td>
                    </tr>
                  ))}
                </tbody>
                )}
              </table>
            )}
          </div>
          </>)}

        </>
      ) : (
        <div className="card">
          <h3>Start a shift</h3>
          {/* The form itself is shared with the till, which offers the same
              one in a dialog when somebody is refused a payment for want of a
              drawer. Two copies of this would have drifted the first time
              either was touched, and the one that drifted would be the one
              asking for money. See components/OpenDrawer.tsx. */}
          <OpenDrawer onOpened={() => { load(); }} />
        </div>
      )}

      {/* Sits with the drawer it affects rather than in an admin screen: the
          cash-up counts petty cash into what the till should hold. */}
      <PettyCash />

      <div className="card">
        <HintedHeading hint="Every run that has been opened on a till, and what the drawer came to. Open a row for its sales, its note and the full count. A run with no variance is not necessarily balanced: one whose float was never counted has nothing to be checked against.">
          Shift history
        </HintedHeading>
        <Refreshable
          loading={loading}
          hasData={history.length > 0}
          skeleton={<TableSkeleton cols={7}
            headers={["Cashier", "Run", "When", "Float", "Drawer",
                      "Variance", ""]}
            widths={["14ch", "9ch", "18ch", "8ch", "11ch", "9ch", "9ch"]} />}
        >
        {/* Ten columns wanting 1,128px in a 1,002px card. Everything that
            knows its width says so; the cashier's name and the note take what
            is left, and the table carries a floor so the two of them are not
            squeezed to 45px each. */}
        {/* AND A SCROLLPORT ROUND IT, which is the house idiom every other
            wide table in the product uses and this one never had. Below its
            own floor the table pushed out of the card and the last columns
            were simply clipped, with nothing to say so. Scrolling inside the
            card is the sanctioned answer, and it is what made room to measure
            a third control into the actions column at all. */}
        <div className="dt-scroll">
        <table className="sh-history">
          <thead>
            <tr>
              <Th>Cashier</Th>
              <Th className="sh-run-col">Run</Th>
              <Th className="sh-span">When</Th>
              <Th className="num sh-float">Float</Th>
              {/* Counted over expected. Two columns said "not counted yet"
                  twice, side by side, and both of them truncated. */}
              <Th className="num sh-drawer">Drawer</Th>
              <Th className="num sh-var">Variance</Th>
              <th className="actions sh-acts" />
            </tr>
          </thead>
          <tbody>
            {history.map((s) => (
              <RowLink key={s.id} to={`/shifts/${s.id}`}
                       prefetch={prefetchRoute}>
                <td>
                  <EntityLink kind="staff" id={s.user_id}>
                    <Person className="strong"
                            name={s.user?.full_name ?? String(s.user_id)} />
                  </EntityLink>
                  {/* COUNTED BY SOMEBODY ELSE, SAID ON THE ROW.
                      A till operator may close any drawer at their own shop,
                      so the person who counted is routinely not the person
                      whose drawer it is. That was recorded from the start and
                      reached the printed slip and the detail page - but not
                      this table, which is the one somebody scans to see the
                      day's drawers. A fact kept and not shown is not tracked.

                      Only where the two differ. Repeating the same name under
                      itself on every ordinary row would bury the one row
                      where it matters. */}
                  {s.counted_by && s.counted_by.id !== s.user_id && (
                    <span className="muted small sh-counted-by">
                      counted by{" "}
                      <EntityLink kind="staff" id={s.counted_by.id}>
                        {s.counted_by.full_name}
                      </EntityLink>
                    </span>
                  )}
                </td>
                {/* A run number without its till is meaningless, and every shift
                    opened before runs were numbered has neither. Both absent
                    shows a dash rather than "Till  · run 0". */}
                <td className="mono sh-run">
                  {s.till_no || s.run_number
                    ? [s.till_no && `Till ${s.till_no}`, s.run_number && `run ${s.run_number}`]
                        .filter(Boolean).join(" · ")
                    : "none"}
                </td>
                {/* ONE INTERVAL, NOT TWO DATES.
                    A run has a start and an end, and printing them as two
                    independent columns cost 20rem of a table that had 62 and
                    made the reader subtract one from the other to see how
                    long the drawer was open. The closing time repeats only
                    the part that changed. */}
                <td className="sh-span">{runSpan(s)}</td>
                <td className="num">{floatSaid(s.opening_float)}</td>
                {/* COUNTED OVER EXPECTED, which is the comparison anybody
                    reading this row is making in their head. Separately they
                    were two 6rem columns that both said "not counted yet" and
                    both truncated to "not count...". */}
                <td className="num sh-drawer">
                  {s.counted_cash === null || s.counted_cash === undefined ? (
                    /* ONE SENTENCE FOR ONE ABSENCE. Stacking "not counted
                       yet" over "cannot be checked" said the same fact twice
                       and left the reader looking for the difference between
                       them. */
                    <span className="muted">not counted</span>
                  ) : (
                    <>
                      <span className="sh-counted">{money(s.counted_cash)}</span>
                      <span className="sh-against muted">
                        {s.expected_cash === null || s.expected_cash === undefined
                          ? expectedSaid(s.expected_cash, s.opening_float)
                          : `of ${money(s.expected_cash)}`}
                      </span>
                    </>
                  )}
                </td>
                <td className="num">
                  {s.status === "closed" && (
                    /* A closed drawer with no variance is not a balanced one.
                       It is one whose float nobody counted, so the sum has no
                       opening balance to work from. Amber, and in words:
                       green here told a manager the money was right. */
                    s.variance === null || s.variance === undefined
                      ? <span className="badge warn">{varianceSaid(s.variance)}</span>
                      : <span className={`badge ${Math.abs(s.variance) < 0.005 ? "ok" : "danger"}`}>
                          {s.variance > 0 ? "+" : ""}{money(s.variance)}
                        </span>
                  )}
                </td>
                {/* The sales count and the shift's note were two more
                    columns in a table that already did not fit, and the note
                    was the one being clipped to nothing. Both are on the
                    shift's own page, which this row opens. */}
                {/* EVERY CONTROL FOR THE ROW, IN ONE PLACE AND ONE ORDER.
                    An open run and a closed one get a different pair, so a
                    column is never half empty and never crowded: the act
                    worth doing first is the solid button, the reading behind
                    it is quiet. */}
                <td className="actions sh-acts">
                  {s.closed_at ? (
                    <>
                    {/* THE Z READ: the figure the cash in the bag was checked
                        against, and the one that goes in the book. */}
                    <button className="btn ghost sm"
                            title="The close: what this till owes the safe"
                            onClick={(e) => {
                              e.preventDefault(); e.stopPropagation();
                              setReading({ id: s.id, kind: "z" });
                            }}>Z read</button>
                    {/* THE SAME READ, ON THE ROLL, which is what somebody
                        asking for "Tuesday's cash-up slip" means.

                        Offered for every closed run rather than only a
                        counted one, because the slip IS the Z read and the Z
                        read beside it is offered on exactly that rule. The A4
                        sheet below is the counted sheet and is a different
                        document, which is why its condition is different. */}
                    <CashUpSlipButton shiftId={s.id} compact />
                    {/* AND THE SHEET, for a run that was counted.
                        "Send me Tuesday's cash-up" was answerable only with
                        "log in and look", which is not something a bookkeeper
                        can put in a file. The count itself is unchanged: this
                        prints what was committed, not what the arithmetic
                        would produce against a database that has moved on. */}
                    {s.counted_at && (
                      <button className="btn ghost sm"
                              title="The counted sheet, to file or hand over"
                              onClick={(e) => {
                                e.preventDefault(); e.stopPropagation();
                                void sheet(s.id);
                              }}>Sheet</button>
                    )}
                    </>
                  ) : (
                    <>
                      {/* Counting one of these is a shift that ended without
                          anybody counting the money: somebody went home, the
                          till rolled over, the count was never taken. */}
                      <button className="btn secondary sm"
                              title="Count this drawer now"
                              onClick={(e) => {
                                e.preventDefault(); e.stopPropagation();
                                setCounting(s);
                              }}>
                        <ListNumbers size={14} weight="bold" /> Count
                      </button>
                      {/* A READING BEFORE A CLOSE. A supervisor takes an X
                          before relieving a cashier, or when the drawer looks
                          wrong and nobody wants to close the shift to find
                          out. */}
                      <button className="btn ghost sm"
                              title="What has gone through this till so far"
                              onClick={(e) => {
                                e.preventDefault(); e.stopPropagation();
                                setReading({ id: s.id, kind: "x" });
                              }}>X</button>
                    </>
                  )}
                </td>
              </RowLink>
            ))}
          </tbody>
        </table>
        </div>
        {historyUnknown && !loading && (
          <div className="empty">
            <b>The shift history could not be read</b>
            <p>
              This is not a statement that no till has ever been cashed up.
              Reload the page before checking a cash-up against it.
            </p>
          </div>
        )}
        {/* HOW MANY THERE ARE, AND A WAY TO THE REST.
            Shown whenever there is more than one page: on a till with
            twenty shifts the pager would be a control that does nothing, and
            a dead control is worse than none. The count itself is in the
            pager's own sentence, so this does not repeat it. */}
        {historyMeta && historyMeta.pages > 1 && (
          <Pagination
            meta={historyMeta}
            noun="shift"
            onPage={setHistoryPage}
            onPerPage={(n) => { setHistoryPer(n); setHistoryPage(1); }} />
        )}
        {!historyUnknown && history.length === 0 && !loading && (
          <div className="empty">
            <b>No shifts recorded yet</b>
            <p>
              A shift is opened when somebody takes the till and closed when
              they count it. The history is what a cash-up is checked against.
            </p>
          </div>
        )}
        </Refreshable>
      </div>

      {/* Counting somebody else's shift, in a dialogue that says whose it was.
          A blind count is still a blind count: `CashUp` shows the drawer's
          expected figure only after the count is committed, and the server
          refuses a second one. */}
      {reading && (
        <TillReading shiftId={reading.id} kind={reading.kind}
                     onClose={() => setReading(null)} />
      )}

      {counting && (
        <div className="modal-backdrop" onClick={() => setCounting(null)}>
          <div className="modal modal-wide" onClick={(e) => e.stopPropagation()}>
            {/* See the same correction in components/TillReading.tsx: this
                said `close`, which is `window.close` and does nothing. */}
            <ModalClose onClose={() => setCounting(null)} />
            <div className="imp-head">
              <h2>
                Count {counting.user?.full_name ?? "that"}&rsquo;s drawer
              </h2>
            </div>
            <p className="muted">
              Opened {fmtDateTime(counting.opened_at)} and never counted. The
              count stands on its own: what was expected is shown once it is
              committed, and it cannot be taken twice.
            </p>
            <CashUp shiftId={counting.id}
                    onCounted={() => { setCounting(null); load(); }} />
          </div>
        </div>
      )}
    </>
  );
}
