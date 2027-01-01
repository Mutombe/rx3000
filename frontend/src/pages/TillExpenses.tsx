/** What the counter spent, and what is therefore still in the drawer.
 *
 *  WHY THIS IS ITS OWN SCREEN AND NOT A PANEL IN THE CASH OFFICE
 *
 *  It was a panel in the cash office, and two things followed from that.
 *  The capability to use it - `cash.petty` - belonged to the administrator
 *  and the manager, so the person actually spending the money could not
 *  write it down; and the only way in was a screen a till operator has no
 *  other reason to open. Reported from the counter: "they make purchases and
 *  their daily expenses like food and transport and then what happens is
 *  that they get variances in their cashup, because they would have used
 *  some money for expenses that have not been recorded."
 *
 *  The money left the drawer either way. What was optional was the record.
 *
 *  THREE THINGS IN THE ORDER SOMEBODY NEEDS THEM
 *
 *    1. What is in the drawer now - cash taken today, less what was spent.
 *       The figure a cashier is about to be asked for at cash-up, shown
 *       before they are asked rather than after they are wrong.
 *    2. Record a payout, which is the errand they came here for.
 *    3. The week's book, in the shape the pharmacy already keeps by hand.
 *
 *  THE WEEK'S BOOK IS THE SHEET THEY ALREADY KEEP. Date, branch, cash,
 *  swipe and eco, the day's expense, and what is left. Swipe and eco are
 *  deliberately NOT in "cash on hand": a card payment never reached the
 *  drawer, so taking an expense off it would be subtracting real money from
 *  money that is not there. See `services/till_register`.
 */
import { useCallback, useEffect, useState } from "react";
import { Plus, X } from "@phosphor-icons/react";
import PettyCash from "../components/PettyCash";
import PageHead from "../components/PageHead";
import Select from "../components/Select";
import DateField from "../components/DateField";
import Th from "../components/Th";
import RefreshButton from "../components/RefreshButton";
import ExportButton from "../components/ExportButton";
import { Highlights } from "../components/record";
import { Figure, TableSkeleton } from "../components/Skeleton";
import { api, errorText, fmtDate, money } from "../api";
import { useSession } from "../session";

interface Row {
  date: string;
  branch_id: number;
  branch: string;
  branch_code: string;
  cash_usd: number;
  cash_zwg: number;
  swipe_eco_usd: number;
  swipe_eco_zwg: number;
  expense_usd: number;
  cash_on_hand: number;
}
interface Book {
  rows: Row[];
  totals: Omit<Row, "date" | "branch_id" | "branch" | "branch_code">;
  branches: { id: number; name: string; code: string }[];
  since: string;
  until: string;
}

/** `YYYY-MM-DD` for a local date. Never `toISOString`, which is UTC and a
 *  day out for half the world for half the day. */
function iso(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`
       + `-${String(d.getDate()).padStart(2, "0")}`;
}

export default function TillExpenses() {
  const session = useSession();
  /* Whether the payout form is open. The page owns it because the page
     owns the button; `PettyCash` still opens it itself when somebody
     presses the pencil on a row, and tells us so. */
  const [recording, setRecording] = useState(false);

  const today = iso(new Date());
  const weekAgo = iso(new Date(Date.now() - 6 * 86400000));

  const [since, setSince] = useState(weekAgo);
  const [until, setUntil] = useState(today);
  const [branch, setBranch] = useState("");
  const [book, setBook] = useState<Book | null>(null);
  const [failed, setFailed] = useState("");
  const [loading, setLoading] = useState(true);

  // The shop they stand in, first, for the same reason the dispensing
  // history asks it first: a counter's question is about their own counter.
  const [placed, setPlaced] = useState(false);
  const mine = session.me?.branch?.id;
  useEffect(() => {
    if (placed || !session.known) return;
    if (mine) setBranch(String(mine));
    setPlaced(true);
  }, [placed, session.known, mine]);

  const load = useCallback(() => {
    const params = new URLSearchParams({
      since, until, ...(branch ? { branch_id: branch } : {}),
    });
    api.get<Book>(`/api/shifts/register?${params}`)
      .then((b) => { setBook(b); setFailed(""); })
      .catch((e) => setFailed(errorText(
        e, "The day book could not be loaded.")))
      .finally(() => setLoading(false));
  }, [since, until, branch]);

  useEffect(() => { load(); }, [load]);

  const canSee = session.me?.branches ?? [];
  const t = book?.totals;
  /* Today's own line, which is the figure a cash-up is about to ask for.
     Summed rather than read off one row: somebody looking at the whole
     group wants the group's drawer. */
  const todays = (book?.rows ?? []).filter((r) => r.date === today);
  const inDrawer = todays.reduce((n, r) => n + r.cash_on_hand, 0);
  const spentToday = todays.reduce((n, r) => n + r.expense_usd, 0);
  const tookToday = todays.reduce((n, r) => n + r.cash_usd, 0);

  return (
    <div className="page">
      <PageHead
        title="Till Expenses"
        hint="What the counter spent out of the drawer, and what is left in it."
        /* THE ONE ACT THIS PAGE EXISTS FOR, WHERE THE PRODUCT PUTS ACTS.
           Reported: "why are there no CRUD buttons in the till expenses
           page, I don't even see where they can add an expense at all."
           There were - a primary button, a pencil and an undo on every
           row - but the button was in the middle of the page inside a card
           headed Petty cash, saying "Record a movement", and the top-right
           of a page is where every other screen here puts the thing you
           came to do. Somebody arriving with the word "expense" in their
           head met it nowhere. */
        primary={
          <button className="btn primary"
                  onClick={() => setRecording((was) => !was)}>
            {/* The plus is the act. With the form open the button closes
                it, and a plus over the word Close is two instructions. */}
            {recording ? <X size={16} weight="bold" />
                       : <Plus size={16} weight="bold" />}
            {recording ? " Close" : " Record an expense"}
          </button>
        }
      />

      {/* WHAT IS IN THE DRAWER NOW, before anybody is asked to count it.
          The labels are written here so they are on the screen before the
          request is answered and only the money waits. */}
      <Highlights items={loading ? [
        { label: "Cash taken today", value: <Figure ready={false} w="9ch">{null}</Figure> },
        { label: "Spent out of the drawer", value: <Figure ready={false} w="9ch">{null}</Figure> },
        { label: "Cash on hand", value: <Figure ready={false} w="9ch">{null}</Figure> },
      ] : [
        { label: "Cash taken today", value: money(tookToday),
          hint: "notes, net of change" },
        { label: "Spent out of the drawer", value: money(spentToday),
          hint: "recorded payouts" },
        { label: "Cash on hand", value: money(inDrawer),
          hint: "cash less expenses - swipe and eco never reached the drawer" },
      ]} />

      {/* THE ERRAND. The button for it is in the page head above, so the
          card does not draw a second one that does the same thing. */}
      <PettyCash open={recording} onOpen={setRecording} hideTrigger />

      {/* THE WEEK, IN THE SHAPE THEY ALREADY KEEP IT. */}
      <section className="card">
        <h3>The day book</h3>
        {/* The house filter bar: one flex row, dropdowns sized to their own
            content, the two dates joined by the word between them rather
            than stacked down the card. `filter-range` and `reg-to` are the
            same pair the controlled register uses, so a date range looks
            like a date range wherever it appears. */}
        <div className="filter-bar">
          {canSee.length > 1 && (
            <span className="filter-dim">
              <Select value={branch} onChange={setBranch} ariaLabel="Branch"
                      options={[
                        { value: "", label: "Every branch I can see" },
                        ...canSee.map((b) => ({ value: String(b.id),
                                                label: b.name })),
                      ]} />
            </span>
          )}
          {/* Named, spaced and with the rail's width used: the shape the
              supplier statement bar settled on. See `.filter-for`. */}
          <span className="filter-for">Period</span>
          <span className="filter-range">
            <DateField value={since} onChange={(e) => setSince(e.target.value)}
                       ariaLabel="From" />
            <span className="muted reg-to">to</span>
            <DateField value={until} onChange={(e) => setUntil(e.target.value)}
                       ariaLabel="To" />
          </span>
          <span className="spacer" />
          <RefreshButton onRefresh={load} what="the day book" />
          {/* THE WEEK'S SHEET, AS A FILE. This is the register a pharmacy
              already keeps by hand and hands to an accountant; being able
              to narrow it on screen and not take it away is most of the
              reason it still gets kept by hand. */}
          <ExportButton dataset="till-register" label="Export"
                        params={{ since, until }} />
        </div>

        {failed && <div className="alert error" role="alert">{failed}</div>}

        {loading ? <TableSkeleton rows={6} cols={7} /> : (
          <table className="table">
            <thead>
              <tr>
                <Th>Date</Th>
                <Th>Branch</Th>
                <Th className="num">Cash USD</Th>
                <Th className="num">Swipe &amp; Eco USD</Th>
                <Th className="num">Swipe &amp; Eco ZWG</Th>
                <Th className="num">Daily expense</Th>
                <Th className="num">Cash on hand</Th>
              </tr>
            </thead>
            <tbody>
              {book?.rows.length ? book.rows.map((r) => (
                <tr key={`${r.date}-${r.branch_id}`}>
                  <td>{fmtDate(r.date)}</td>
                  <td>{r.branch_code || r.branch}</td>
                  <td className="num">{money(r.cash_usd)}</td>
                  <td className="num">{money(r.swipe_eco_usd)}</td>
                  <td className="num">{r.swipe_eco_zwg.toFixed(2)}</td>
                  {/* An expense is money OUT, so it reads as a deduction
                      rather than as another thing the shop took. */}
                  <td className="num neg">
                    {/* NOTHING SPENT IS NOUGHT, NOT A SHRUG. A dash here reads as
                        "not known", and whether the drawer paid anything out
                        is exactly the thing this column is asked. */}
                    {r.expense_usd ? `(${money(r.expense_usd)})`
                      : <span className="muted">{money(0)}</span>}
                  </td>
                  <td className="num strong">{money(r.cash_on_hand)}</td>
                </tr>
              )) : (
                <tr>
                  <td colSpan={7} className="muted pad">
                    Nothing was taken or spent between these dates at this
                    branch. A day with neither is left out rather than shown
                    as a row of noughts.
                  </td>
                </tr>
              )}
            </tbody>
            {t && book!.rows.length > 0 && (
              <tfoot>
                <tr>
                  <td colSpan={2} className="strong">Totals</td>
                  <td className="num strong">{money(t.cash_usd)}</td>
                  <td className="num strong">{money(t.swipe_eco_usd)}</td>
                  <td className="num strong">{t.swipe_eco_zwg.toFixed(2)}</td>
                  <td className="num strong neg">
                    {t.expense_usd ? `(${money(t.expense_usd)})`
                      : <span className="muted">{money(0)}</span>}
                  </td>
                  <td className="num strong">{money(t.cash_on_hand)}</td>
                </tr>
              </tfoot>
            )}
          </table>
        )}
      </section>
    </div>
  );
}
