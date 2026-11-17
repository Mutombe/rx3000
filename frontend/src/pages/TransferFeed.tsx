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
import { Link } from "react-router-dom";
import {
  Check, ClipboardText, Prohibit, Scales,
} from "@phosphor-icons/react";

import { api, errorText, fmtDate } from "../api";
import BusyButton from "../components/BusyButton";
import InfoHint from "../components/InfoHint";
import PageHead from "../components/PageHead";
import PageTabs from "../components/PageTabs";
import { useToast } from "../components/Toast";
import { useCan } from "../session";

type Line = { id: number; product: string; sent: number;
              counted: number | null };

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
  const [way, setWay] = useState<Way>("in");
  const [notes, setNotes] = useState<Note[] | null>(null);
  const [failed, setFailed] = useState("");
  const maySend = useCan("stock.transfer");
  const mayCount = useCan("stock.count_in");

  const load = useCallback(async (which: Way) => {
    setFailed("");
    try {
      const got = await api.get<{ notes: Note[] }>(
        `/api/transfers/notes?direction=${which}&open_only=false`);
      setNotes(got.notes ?? []);
    } catch (e) {
      // Null stays null on a failure, because an empty list is a claim -
      // "nothing is moving" - and this page has not earned the right to
      // make it.
      setFailed(errorText(e, "That list could not be loaded."));
    }
  }, []);

  useEffect(() => { void load(way); }, [load, way]);

  async function decide(note: Note, how: "agree" | "turn-down") {
    try {
      const said = await api.post<{ said: string }>(
        `/api/transfers/notes/${note.id}/${how}`, {});
      toast.ok(said.said);
      void load(way);
    } catch (e) {
      toast.error(errorText(e, how === "agree"
        ? "That note could not be sent."
        : "That note could not be turned down."));
    }
  }

  /** Waiting on somebody first, then moving, then done. */
  const sorted = useMemo(() => {
    const rank: Record<string, number> = {
      requested: 0, counted: 1, despatched: 2, closed: 3, cancelled: 4 };
    return [...(notes ?? [])].sort(
      (a, b) => (rank[a.status] ?? 9) - (rank[b.status] ?? 9) || b.id - a.id);
  }, [notes]);

  const waiting = sorted.filter((n) => n.status === "requested").length;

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

      {notes === null && failed === "" && (
        <p className="muted">Opening the list…</p>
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

      {sorted.map((note) => (
        <div className="card feed-note" key={note.id}>
          <div className="feed-note-head">
            <div>
              <Link to={`/branches/transfers/${note.id}`} className="mono">
                {note.reference}
              </Link>
              <p className="feed-note-standing">{standing(note, way)}</p>
              {note.notes && <p className="muted small">{note.notes}</p>}
            </div>
            <div className="feed-note-when">
              {note.counted_at
                ? `Counted ${fmtDate(note.counted_at)}`
                : note.despatched_at
                  ? `Sent ${fmtDate(note.despatched_at)}`
                  : note.raised_by
                    ? `Asked for by ${note.raised_by}`
                    : "Not sent yet"}
            </div>
          </div>

          <ul className="feed-note-lines">
            {note.lines.map((line) => (
              <li key={line.id}>
                <span>{line.product}</span>
                <span className="mono">
                  {line.counted === null
                    ? `${line.sent} sent`
                    : line.counted === line.sent
                      ? `${line.sent} sent, ${line.counted} counted`
                      : `${line.sent} sent, ${line.counted} counted - `
                        + "these two disagree"}
                </span>
              </li>
            ))}
          </ul>

          <div className="btn-row">
            {/* The shop being asked decides, and only that shop sees this. */}
            {note.status === "requested" && way === "out" && maySend && (
              <>
                <BusyButton className="btn sm primary"
                            busyLabel="Sending it…"
                            onClick={() => decide(note, "agree")}>
                  <Check size={14} weight="bold" /> Agree and send
                </BusyButton>
                <BusyButton className="btn sm ghost"
                            busyLabel="Turning it down…"
                            onClick={() => decide(note, "turn-down")}>
                  <Prohibit size={14} weight="bold" /> Turn down
                </BusyButton>
              </>
            )}
            {note.status === "despatched" && way === "in" && mayCount && (
              <Link className="btn sm primary"
                    to={`/branches/transfers/${note.id}`}>
                <ClipboardText size={14} /> Count it in
              </Link>
            )}
            {note.status === "counted" && (
              <Link className="btn sm ghost" to="/branches/differences">
                <Scales size={14} /> Where the counts disagree
              </Link>
            )}
            {note.paper_document_id ? (
              <span className="muted small">The signed sheet is on file.</span>
            ) : null}
          </div>
        </div>
      ))}
    </div>
  );
}
