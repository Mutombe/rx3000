/**
 * EVERY NOTE THIS SHOP IS AT ONE END OF, AND THE ONE THING EACH NEEDS.
 *
 * The parts of a transfer each had a screen and the transfer itself had
 * none. Raising one was a page, counting one in was a page, the differences
 * were a page - and to find out whether anything was in flight you opened
 * Branches and read two tables that answered neighbouring questions. A note
 * somebody asked for and nobody looked at was invisible until it aged into a
 * stocktake.
 *
 * So this is the list, from the shop you are standing in, with the status in
 * words and the action beside it. Nothing here is a second way to do the
 * work: every row sends you to the screen that does it.
 *
 * WHY THE DIRECTION IS A TAB AND NOT A FILTER ROW
 *
 * "Coming to us" and "going out from us" are two different jobs done by two
 * different people at two different times of day. The server already reads
 * direction from where somebody works rather than from a branch they type,
 * so the tab is the whole query.
 */
import { useCallback, useEffect, useMemo, useState } from "react";

import { Link, useNavigate } from "react-router-dom";
import BulkAction from "../components/BulkAction";
import Proportions from "../components/Proportions";
import { TableSkeleton } from "../components/Skeleton";
import ModalClose from "../components/ModalClose";
import Th from "../components/Th";
import { useRowPicker } from "../hooks/useRowPicker";
import {
  Check, ClipboardText, FilePdf, HandArrowDown, Prohibit, Receipt, Scales,
  Truck,
} from "@phosphor-icons/react";

import { api, errorText, fmtDate } from "../api";

/** One width per column, in column order. The tick and the action column
 *  are furniture and say so in rem; the rest share what is left. */
const COLUMNS = ["4rem", "18ch", "26ch", "22ch", "5ch", "15ch", "11rem"];
import BusyButton from "../components/BusyButton";
import InfoHint from "../components/InfoHint";
import PageHead from "../components/PageHead";
import PageTabs from "../components/PageTabs";
import Pagination, { Paged } from "../components/Pagination";
import { useToast } from "../components/Toast";
import type { TransferDocument } from "../transferDocuments";
import { documentsFor, noteFileCalled, noteFileFallback, noteFilePath }
  from "../transferDocuments";
import { useDownloads } from "../downloads";
import { useCan } from "../session";

type Line = { id: number; product: string; sent: number;
              counted: number | null;
              // WHAT WENT ON THE SHELF, which the feed has had all along:
              // `/notes` returns the whole of `_shape`, lines included, and
              // this type was simply narrower than the payload. Named now
              // because the goods received voucher turns on it - a note
              // counted with nothing arriving has no stock to voucher, and
              // guessing "true" there would offer a document the server is
              // right to refuse.
              on_shelf?: number };

type Note = {
  id: number;
  reference: string;
  status: string;
  from_branch_id: number;
  from_branch: string;
  to_branch_id: number;
  to_branch: string;
  notes: string;
  despatched_at: string | null;
  counted_at: string | null;
  raised_by: string;
  counted_by: string;
  paper_document_id?: number | null;
  /** WHERE THIS NOTE CAME FROM. The server has sent both of these since
   *  requests were built and no screen read either, so a transfer that
   *  began as another shop asking for it looked exactly like one this shop
   *  decided to send - which is the question somebody asks first when a van
   *  turns up: did we offer this, or did they ask? `origin` is the server's
   *  own sentence, taken rather than rewritten, so the two cannot drift. */
  came_from_a_request?: boolean;
  origin?: string;
  lines: Line[];
};

type Way = "in" | "out";

/** What is actually true of this note, in the words a branch would use.
 *
 *  Deliberately not the status word. `despatched` is a state machine's name
 *  for it; "on its way to you" is what somebody at a counter needs to know,
 *  and the difference between the two is the difference between a screen
 *  that gets read and one that gets ignored.
 */
/** The one word for the card's corner, and the shade it wears.
 *
 *  The sentence below it says what to do; this says, at a glance down a
 *  column of cards, which ones are not moving. Rendered and looked at
 *  before this existed: a note waiting on somebody and a note long closed
 *  drew identically, so the only way to find the one that needed a person
 *  was to read every sentence on the page.
 */
function mark(note: Note, way: Way): { word: string; tone: string } {
  if (note.status === "requested") {
    return way === "out"
      ? { word: "Waiting on you", tone: "warn" }
      : { word: "Asked for", tone: "waiting" };
  }
  if (note.status === "despatched") {
    return way === "in"
      ? { word: "To count in", tone: "waiting" }
      : { word: "On its way", tone: "waiting" };
  }
  if (note.status === "counted") return { word: "Counts disagree", tone: "danger" };
  if (note.status === "cancelled") return { word: "Turned down", tone: "bad" };
  return { word: "Closed", tone: "ok" };
}

function standing(note: Note, way: Way): string {
  if (note.status === "requested") {
    return way === "in"
      ? `Asked of ${note.from_branch}. Nothing has left their shelf yet.`
      : `${note.to_branch} is asking you for this. Nothing has left yours.`;
  }
  if (note.status === "despatched") {
    return way === "in"
      ? `On its way from ${note.from_branch}. Count it in when it arrives.`
      : `Sent to ${note.to_branch}. They count it in at their end.`;
  }
  if (note.status === "counted") {
    return "Counted, and some of it does not match what was sent.";
  }
  if (note.status === "cancelled") return "Turned down. Nothing moved.";
  return "Closed.";
}

export default function TransferFeed() {
  const toast = useToast();
  // The download provider, which owns the job list, the toast and the save
  // into the desktop shell's own downloads folder. See `downloads.tsx`.
  const { fetchFile } = useDownloads();
  const [way, setWay] = useState<Way>("in");
  const [notes, setNotes] = useState<Note[] | null>(null);
  const [meta, setMeta] = useState<Paged<Note> | null>(null);
  const [page, setPage] = useState(1);
  /** Fifty, matching every other register in the product. A transfer note is
   *  a row with a status and an action, not a document to read here. */
  const [perPage, setPerPage] = useState(50);
  const [failed, setFailed] = useState("");
  const maySend = useCan("stock.transfer");
  const mayCount = useCan("stock.count_in");
  /** ASKING IS NOT SENDING, AND A TILL OPERATOR NEEDS THE FIRST.
   *
   *  Somebody at a till with a patient in front of them and an empty shelf
   *  can see that another branch has six. `stock.request_transfer` is the
   *  capability for doing something about it - it moves nothing, it raises a
   *  note the holding branch approves - and `permissions.py` grants it to
   *  every role down to cashier and assistant for exactly that reason.
   *
   *  Until now this page offered neither act. `RaiseTransferNote` already
   *  handles both and picks the right one from these same two capabilities,
   *  and the only route to it was a button on the Branches screen - which is
   *  a manager's screen. So the people the request capability was written
   *  for could not reach the page that uses it. */
  const mayAsk = useCan("stock.request_transfer");

  const load = useCallback(async (which: Way, at: number, size: number) => {
    setFailed("");
    try {
      // ASKED FOR A PAGE, WHICH IS ALSO WHAT ASKS FOR THE ENVELOPE. The
      // route answers an un-paged caller exactly as it always did, so a till
      // on an older build is unaffected by this screen learning to page -
      // see the note on `list_notes`.
      const got = await api.get<Paged<Note> & { notes: Note[] }>(
        `/api/transfers/notes?direction=${which}&open_only=false`
        + `&page=${at}&per_page=${size}`);
      setNotes(got.notes ?? []);
      setMeta(got);
    } catch (e) {
      // Null stays null on a failure, because an empty list is a claim -
      // "nothing is moving" - and this page has not earned the right to
      // make it.
      setFailed(errorText(e, "That list could not be loaded."));
      // The count goes with the list. Leaving a stale "1-50 of 1,671" over
      // a list that failed to load describes something nobody is looking at.
      setMeta(null);
    }
  }, []);

  useEffect(() => { void load(way, page, perPage); },
            [load, way, page, perPage]);
  // CHANGING TAB GOES BACK TO THE FIRST PAGE. "Coming to us" and "going out
  // from us" are different lists of different lengths; keeping page 14 across
  // the switch lands on page 14 of something else, or past its end.
  useEffect(() => { setPage(1); }, [way]);

  /** WHICH NOTE IS BEING CUT DOWN, and to what.
   *
   *  The holding shop usually has SOME of what was asked for. Before this
   *  their only answers were to send all of it or to turn the whole thing
   *  down - and the server's own refusal told them to "reduce the note",
   *  through a route that did not exist. Opening this fills every line with
   *  what was asked, so the common case is "change the one I am short of
   *  and send".
   */
  const [cutting, setCutting] = useState<number | null>(null);
  const [picks, setPicks] = useState<Record<number, string>>({});
  const nav = useNavigate();

  function startCutting(note: Note) {
    setCutting(note.id);
    setPicks(Object.fromEntries(
      (note.lines ?? []).map((l) => [l.id, String(l.sent ?? 0)])));
  }

  async function decide(note: Note, how: "agree" | "turn-down",
                        only?: { line_id: number; quantity: number }[]) {
    try {
      const said = await api.post<{ said: string }>(
        `/api/transfers/notes/${note.id}/${how}`,
        only ? { lines: only } : {});
      setCutting(null);
      toast.ok(said.said);
      // Reloads the page somebody is STANDING ON, not the first one. Acting
      // on a note eleven pages in and being thrown back to the top is the
      // list losing your place as a reward for doing the work.
      void load(way, page, perPage);
    } catch (e) {
      toast.error(errorText(e, how === "agree"
        ? "That note could not be sent."
        : "That note could not be turned down."));
    }
  }

  /** One of the note's two documents, fetched and put on paper.
   *
   *  The list carries four fields a line - an id, a name, sent and counted -
   *  and the paper needs the stock code, the pack size, the cost and the
   *  retail on every one of them, plus the driver and the two signatures at
   *  the foot. Sending all of that down with the list would be a van's worth
   *  of pricing fetched to draw a summary nobody has asked to print. So the
   *  list stays thin and the document is fetched on the click.
   */
  async function take(note: Note, which: TransferDocument) {
    // DOWNLOADED, NOT PRINTED. See `transferDocuments.noteFilePath`: the file
    // is what the two branches actually need, and `fetchFile` is the one
    // route that works inside the desktop shell as well as a browser tab -
    // the shell has no downloads folder of its own, so a bare anchor lands
    // and does nothing at all.
    await fetchFile(noteFilePath(note.id, which), noteFileCalled(which),
                    noteFileFallback(note.reference, which));
  }

  /** Waiting on somebody first, then moving, then done. */
  const sorted = useMemo(() => {
    const rank: Record<string, number> = {
      requested: 0, counted: 1, despatched: 2, closed: 3, cancelled: 4 };
    return [...(notes ?? [])].sort(
      (a, b) => (rank[a.status] ?? 9) - (rank[b.status] ?? 9) || b.id - a.id);
  }, [notes]);

  const waiting = sorted.filter((n) => n.status === "requested").length;
  const cuttingNote = sorted.find((n) => n.id === cutting) ?? null;

  /** TICKING SEVERAL NOTES, and the one act that honestly covers all of
   *  them.
   *
   *  The test `useRowPicker` sets for a bulk action is whether ONE decision
   *  covers every ticked row. Agreeing a request does: the shop is saying
   *  "send all of what each of these asked for", which is the same sentence
   *  whatever is on them. Sending PART of one does not, which is why that
   *  stays the row's own control and opens a dialog.
   *
   *  Offered only on notes that are actually waiting on this shop - a
   *  ticked note that has already gone cannot be agreed, and a bulk action
   *  that silently skips half its rows is worse than one that is absent. */
  const pick = useRowPicker(sorted, (n) => n.id, {
    noun: "note",
    columns: [
      { header: "Reference", value: (n) => n.reference },
      { header: "Between", value: (n) => n.origin || "" },
      { header: "Standing", value: (n) => n.status },
      { header: "Lines", value: (n) => n.lines.length },
    ],
    actions: (picked) => {
      const askable = picked.filter((n) => n.status === "requested");
      if (!maySend || way !== "out" || askable.length === 0) return null;
      return (
        <BulkAction
          rows={askable}
          label={`Agree ${askable.length}`}
          icon={<Check size={14} weight="bold" />}
          plan={{
            ask: {
              title: `Agree ${askable.length} request`
                + (askable.length === 1 ? "" : "s") + "?",
              body: "All of what each one asked for leaves your shelf now. "
                + "To send part of a note, use Some\u2026 on its own row.",
              confirmLabel: "Agree and send",
            },
            each: (note) => api.post(
              `/api/transfers/notes/${note.id}/agree`, {}),
            name: (note) => note.reference,
            ok: (n) => `${n} note${n === 1 ? "" : "s"} agreed and sent.`,
            refused: "could not be sent",
            after: () => { void load(way, page, perPage); },
            settle: (refused) => pick.keepOnly(refused),
          }} />
      );
    },
  });

  return (
    <div className="page">
      <PageHead
        title="Stock between branches"
        hint={
          <InfoHint>
            Every note your shops are at one end of. A transfer has two sides:
            one shop says what it sent and the other says what it counted, and
            where those disagree the difference is its own record rather than
            somebody being short.
          </InfoHint>
        }
        /** THE ACT THIS PAGE WAS MISSING.
         *
         *  The list, the approvals, the counting and the paper were all
         *  here, and starting one was not - so the screen named "Stock
         *  between branches" was the one place in the product where stock
         *  could not be sent between branches. The only route to
         *  `RaiseTransferNote` was a button on the Branches screen, which a
         *  cashier does not open and in most pharmacies cannot.
         *
         *  THE LABEL IS THE ACT, NOT THE PAGE. Whoever holds
         *  `stock.transfer` is about to draw stock off their own shelf and
         *  claim what left; whoever holds only `stock.request_transfer` is
         *  about to ask another shop to do that. Those are two different
         *  things and the button says which one this person is doing, rather
         *  than a neutral "New transfer" that means whichever of the two the
         *  server decides afterwards.
         */
        /* BOTH ACTS, BECAUSE ALMOST EVERYBODY MAY DO BOTH.
         *
         * This read `maySend ? send : ask`, and `permissions.py` grants
         * `stock.transfer` to every role in the product - cashier and
         * assistant included. So the ask button was unreachable: nobody has
         * ever seen it, which is why asking for stock looked like a feature
         * that did not exist. Sending stays the primary act because it is
         * the one the shop holding the stock performs; asking sits beside
         * it as the second thing somebody would start here. */
        primary={maySend ? (
          <Link className="btn primary" to="/branches/transfers/new">
            <Truck size={16} weight="bold" /> Send stock to a branch
          </Link>
        ) : mayAsk ? (
          <Link className="btn primary" to="/branches/transfers/new?ask=1">
            <HandArrowDown size={16} weight="bold" /> Ask a branch for stock
          </Link>
        ) : undefined}
        also={(maySend && mayAsk) ? (
          <Link className="btn" to="/branches/transfers/new?ask=1">
            <HandArrowDown size={16} weight="bold" /> Ask a branch for stock
          </Link>
        ) : undefined}
      />

      <PageTabs
        tab={way}
        setTab={setWay}
        // NO COUNTS ON THESE TABS. Only one direction is loaded at a
        // time, so a chip on the other one would be this direction's
        // number wearing the other direction's label - and a tab that
        // says 3 when the page behind it holds 11 is worse than a tab
        // that says nothing.
        tabs={[
          { key: "in", label: "Coming to us" },
          { key: "out", label: "Going out" },
        ]}
      />

      {failed !== "" && <div className="alert error">{failed}</div>}

      {/* SCOPED, which is this product's rule: everything that is OURS is
          already drawn - the heading, the hint, the two tabs, the button
          that starts a transfer - and only the notes, which are the fetched
          part, are ghosted. "Opening the list…" stood here instead: one line
          of grey text where a column of cards was about to appear, so the
          page arrived twice and the second arrival moved everything.

          Four cards, because a shop with any traffic has more than that and
          a ghost shorter than the content it stands in for still jumps. The
          note cards are genuinely variable height - a note carries as many
          lines as it carries - so this reserves a typical one rather than
          claiming an exactness it cannot have. */}
      {notes === null && failed === "" && (
        /* SCOPED, AND IN THE SHAPE OF THE TABLE IT STANDS IN FOR.
           It was a ghost of the card list this page no longer draws, so
           the page would have settled from cards into a table. */
        <TableSkeleton cols={7}
          headers={["", "Note", "Between", "Standing", "Lines", "When", ""]}
          widths={COLUMNS} />
      )}

      {notes !== null && sorted.length === 0 && (
        <p className="muted">
          {way === "in"
            ? "No stock is on its way to your shops, and nothing is waiting "
              + "to be counted in."
            : "Nothing has gone out from your shops, and nobody is asking "
              + "you for stock."}
        </p>
      )}

      {waiting > 0 && way === "out" && (
        <div className="alert warn">
          {waiting === 1
            ? "One note is waiting on you."
            : `${waiting} notes are waiting on you.`}{" "}
          Nothing has left your shelf until you agree it.
        </div>
      )}

      {/* A TABLE, NOT A WALL OF CARDS.
          Each note was a card carrying its own heading, its own sentence,
          a bulleted list of every line on it and a row of buttons, so ten
          notes were ten different heights and nothing could be compared
          down a column - which is the only thing a list of transfers is
          for. Asked for: "the items should be displayed in a table manner
          with their action buttons and other displayed metadata and all the
          rows should be clickable to go to the detail page ... with our
          standard table row height and multi-select options".

          THE LINES MOVED TO THE COLUMN THAT COUNTS THEM. A note's medicines
          are what the detail page is for; on a list, what is wanted is how
          many and whether any of them disagree, and both fit in a cell.

          THE WHOLE ROW OPENS THE NOTE, with the controls inside it still
          winning their own press - the rule `RowLink` enforces on a table
          row. `RowLink` itself is a `<tr>` that navigates, which is exactly
          this; it is not used only because these rows also carry a tick. */}
      {notes !== null && sorted.length > 0 && (
      <div className="table-wrap">
        <table className="dt tf-table">
          <Proportions widths={COLUMNS} />
          <thead>
            <tr>
              {pick.head}
              <Th>Note</Th>
              <Th>Between</Th>
              <Th>Standing</Th>
              <Th className="num">Lines</Th>
              <Th>When</Th>
              <th className="actions" />
            </tr>
          </thead>
          <tbody>
            {sorted.map((note) => {
              return (
                <tr key={note.id}
                    onClick={(e) => {
                      if (e.defaultPrevented || e.button !== 0) return;
                      const hit = e.target as HTMLElement | null;
                      if (hit?.closest("a, button, input, label")) return;
                      nav(`/branches/transfers/${note.id}`);
                    }}>
                  {pick.cell(note)}
                  <td className="mono">
                    <Link to={`/branches/transfers/${note.id}`}>
                      {note.reference}
                    </Link>
                  </td>
                  {/* WHICH TWO SHOPS, which is the first thing asked of a
                      transfer and was only ever in the prose. */}
                  {/* CLIPPED WITH THE WHOLE OF IT ON THE HOVER, which is
                      what this product does with a long name rather than
                      wrap the row to two lines - "Asked for by Main branch
                      (pre-tenancy, unused)" is 44 characters and a row
                      that grows for it is a row of a different height. */}
                  <td title={note.origin || undefined}>
                    {note.origin || (
                      <span className="muted">Not recorded</span>
                    )}
                  </td>
                  <td title={[mark(note, way).word, note.notes]
                               .filter(Boolean).join(" \u00b7 ")}>
                    <span className={`badge ${mark(note, way).tone}`}>
                      {mark(note, way).word}
                    </span>
                    {note.notes && (
                      <div className="muted small tf-aside"
                           title={note.notes}>{note.notes}</div>
                    )}
                  </td>
                  {/* JUST THE COUNT. A "disagree" mark lived here for one
                      rendering and was taken out again: `mark()` already
                      puts "Counts disagree" in the Standing column beside
                      it, so this was the same fact twice - and the second
                      one did not fit, clipping the figure to "1…" on the
                      only rows that had something to say. */}
                  <td className="num">{note.lines.length}</td>
                  <td className="small">
                    {/* A DATE, OR THE WORDS FOR NOT HAVING ONE. The card
                        put "Asked for by <whoever>" here when there was no
                        date, which is a name in a column of dates and far
                        too long for one - and who asked is already in
                        Between. */}
                    {note.counted_at
                      ? `Counted ${fmtDate(note.counted_at)}`
                      : note.despatched_at
                        ? `Sent ${fmtDate(note.despatched_at)}`
                        : "Not sent yet"}
                  </td>
                  <td className="actions">
                    {/* The shop being asked decides, and only that shop
                        sees this. "Send only some" opens the note, which
                        is where a quantity per line belongs - it was an
                        inline editor inside the card, and a card is what
                        this list no longer is. */}
                    {note.status === "requested" && way === "out" && maySend && (
                      <>
                        <BusyButton className="btn sm primary"
                                    busyLabel="Sending it\u2026"
                                    onClick={() => decide(note, "agree")}>
                          <Check size={14} weight="bold" /> Agree
                        </BusyButton>
                        <BusyButton className="btn sm ghost"
                                    busyLabel="Turning it down\u2026"
                                    onClick={() => decide(note, "turn-down")}>
                          <Prohibit size={14} weight="bold" /> Turn down
                        </BusyButton>
                        {/* SOME OF IT IS AN ANSWER, and the shop usually
                            has some. A quantity per line needs room, so it
                            opens where there is room instead of growing
                            the row - which is the whole reason this list
                            is a table now. */}
                        <button type="button" className="btn sm ghost"
                                title="Send only part of what was asked for"
                                onClick={() => startCutting(note)}>
                          Some\u2026
                        </button>
                      </>
                    )}
                    {note.status === "despatched" && way === "in" && mayCount && (
                      <Link className="btn sm primary"
                            to={`/branches/transfers/${note.id}`}>
                        <ClipboardText size={14} /> Count it in
                      </Link>
                    )}
                    {documentsFor(note).sent && (
                      <BusyButton className="btn sm ghost" busyLabel="\u2026"
                                  title="Download the IBT note"
                                  aria-label={`IBT note for ${note.reference}`}
                                  onClick={() => take(note, "sent")}>
                        <FilePdf size={14} />
                      </BusyButton>
                    )}
                    {documentsFor(note).received && (
                      <BusyButton className="btn sm ghost" busyLabel="\u2026"
                                  title="Download the receipt"
                                  aria-label={`Receipt for ${note.reference}`}
                                  onClick={() => take(note, "received")}>
                        <Receipt size={14} />
                      </BusyButton>
                    )}
                    {documentsFor(note).grv && (
                      <BusyButton className="btn sm ghost" busyLabel="\u2026"
                                  title="Download the GRV"
                                  aria-label={`GRV for ${note.reference}`}
                                  onClick={() => take(note, "grv")}>
                        <Scales size={14} />
                      </BusyButton>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
          {pick.bar}
        </table>
      </div>
      )}
      {/* HOW MUCH THERE IS, WHICH IS THE POINT OF IT.
          This list was capped at two hundred with nothing said, and
          Chinamano's own history from their old system is 1,671 notes - so
          everything before the newest two hundred was unreachable from a
          screen that looked complete. The pager's count is the fix; its
          buttons are secondary. */}
      {/* SENDING PART OF WHAT WAS ASKED FOR. It was an editor that grew
          inside the note's card; the card is gone, and a quantity per line
          is a dialog's worth of work rather than a table row's. */}
      {cuttingNote && (
        <div className="modal-backdrop" onClick={() => setCutting(null)}>
          <div className="modal modal-narrow"
               role="dialog" aria-modal="true"
               aria-label={`Send part of ${cuttingNote.reference}`}
               onClick={(e) => e.stopPropagation()}>
            <ModalClose onClose={() => setCutting(null)} />
            <h3>Send what you have</h3>
            <p className="muted small">
              Every line opens at what was asked for. Change the ones you
              are short of. Nought leaves a line behind, and the note tells
              them which.
            </p>
            <table className="dt tf-cut">
              <thead>
                <tr><Th>Medicine</Th><Th className="num">Asked</Th>
                    <Th className="num">Sending</Th></tr>
              </thead>
              <tbody>
                {cuttingNote.lines.map((line) => (
                  <tr key={line.id}>
                    {/* A MEDICINE, IN THE COLOUR A MEDICINE WEARS. */}
                    <td className="ent-medicine">{line.product}</td>
                    <td className="num mono">{line.sent}</td>
                    <td className="num">
                      <input className="feed-line-pick" type="number" min={0}
                             max={line.sent ?? undefined}
                             aria-label={`How many ${line.product} to send`}
                             value={picks[line.id] ?? ""}
                             onChange={(e) => setPicks((was) => ({
                               ...was, [line.id]: e.target.value }))} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <div className="modal-actions">
              <BusyButton className="btn primary" busyLabel="Sending it\u2026"
                onClick={() => decide(cuttingNote, "agree",
                  (cuttingNote.lines ?? []).map((l) => ({
                    line_id: l.id,
                    quantity: Math.max(0, Number(picks[l.id]) || 0),
                  })).filter((x) => x.quantity > 0))}>
                <Check size={14} weight="bold" /> Send what I have
              </BusyButton>
              <button type="button" className="btn secondary"
                      onClick={() => setCutting(null)}>Never mind</button>
            </div>
          </div>
        </div>
      )}

      {meta && meta.total > 0 && (
        <Pagination
          meta={meta}
          onPage={setPage}
          onPerPage={(n) => { setPerPage(n); setPage(1); }}
          noun="transfer note"
        />
      )}
    </div>
  );
}
