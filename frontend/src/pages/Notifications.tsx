/**
 * Everything this person has been told, grouped by day.
 *
 * The bell answers "is anything waiting for me?". This answers "what
 * happened this week?", which is why it exists as well as rather than
 * instead: a notification that scrolls out of a panel is gone, and the one
 * somebody meant to come back to is always the one that scrolled.
 *
 * Grouped by day because that is how people look for something they half
 * remember - "it was Tuesday" - and a flat list of sixty rows with sixty
 * timestamps makes them read every one.
 */
import {
  Bell, CheckCircle, Envelope, EnvelopeOpen, Funnel,
} from "@phosphor-icons/react";
import React, { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";

import { api, errorText } from "../api";
import { seriousClass } from "../notificationTone";
import Pagination from "../components/Pagination";

type Note = {
  id: number;
  kind: string;
  title: string;
  body: string;
  entity_type: string;
  entity_id: number | null;
  urgency: string;
  at: string;
  read: boolean;
};

function pathFor(n: Note): string | null {
  // A disagreement sends you to where it can be answered or settled; the
  // count that raised it is already done, so the count sheet would be a
  // read-only page with nothing to do on it.
  if (n.kind === "transfer.disagreed") return "/branches/differences";
  if (n.entity_type === "transfer_note" && n.entity_id)
    return `/branches/transfers/${n.entity_id}`;
  if (n.entity_type === "stock_alert") return "/stock/alerts";
  return null;
}

/** "Today", "Yesterday", then the date. A day name alone is ambiguous past a week. */
function dayOf(iso: string): string {
  const when = new Date(iso.endsWith("Z") ? iso : iso + "Z");
  if (!Number.isFinite(when.getTime())) return "Earlier";
  const midnight = (d: Date) =>
    new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const days = Math.round((midnight(new Date()) - midnight(when)) / 86400000);
  if (days === 0) return "Today";
  if (days === 1) return "Yesterday";
  if (days < 7)
    return when.toLocaleDateString(undefined, { weekday: "long" });
  return when.toLocaleDateString(undefined,
    { weekday: "long", day: "numeric", month: "long" });
}

function timeOf(iso: string): string {
  const when = new Date(iso.endsWith("Z") ? iso : iso + "Z");
  if (!Number.isFinite(when.getTime())) return "";
  return when.toLocaleTimeString(undefined,
    { hour: "2-digit", minute: "2-digit" });
}

export default function Notifications() {
  const navigate = useNavigate();
  const [notes, setNotes] = useState<Note[] | null>(null);
  const [unread, setUnread] = useState(0);
  const [unreadOnly, setUnreadOnly] = useState(false);
  /** PAGED, because this page is the archive and an archive grows.
   *
   *  It asked for the feed and drew whatever came back - which the server
   *  capped at 60. So a pharmacy with a busy month had a page that silently
   *  stopped, with nothing saying there was more behind it and no way to
   *  reach it. The bell's panel is still unpaged on purpose: it answers "is
   *  anything waiting", and a pager in a dropdown is a second list to read.
   */
  const [page, setPage] = useState(1);
  const [perPage, setPerPage] = useState(25);
  const [meta, setMeta] = useState<{
    total: number; page: number; pages: number; per_page: number;
    showing_from: number; showing_to: number;
  } | null>(null);

  const load = useCallback(async () => {
    try {
      const ask = new URLSearchParams({
        page: String(page), per_page: String(perPage),
      });
      if (unreadOnly) ask.set("unread_only", "true");
      const got = await api.get<{
        notifications: Note[]; unread: number; total?: number;
        page?: number; pages?: number; per_page?: number;
        showing_from?: number; showing_to?: number;
      }>(`/api/notifications?${ask}`);
      setNotes(got.notifications ?? []);
      setUnread(got.unread ?? 0);
      setMeta(got.total === undefined ? null : {
        total: got.total, page: got.page ?? 1, pages: got.pages ?? 1,
        per_page: got.per_page ?? perPage,
        showing_from: got.showing_from ?? 0,
        showing_to: got.showing_to ?? 0,
      });
    } catch {
      setNotes([]);
    }
  }, [unreadOnly, page, perPage]);

  useEffect(() => { load(); }, [load]);

  // BACK TO THE FIRST PAGE WHEN THE FILTER MOVES. Page 4 of everything is
  // not page 4 of the unread, and landing on an empty page reads as "there
  // is nothing unread" when there are three on page 1.
  useEffect(() => { setPage(1); }, [unreadOnly]);

  async function markAll() {
    try {
      await api.post("/api/notifications/seen", {});
      load();
    } catch { /* nothing here is worth a message of its own */ }
  }

  async function press(n: Note) {
    const to = pathFor(n);
    if (!n.read) {
      try {
        const got = await api.post<{ unread: number }>(
          "/api/notifications/seen", { ids: [n.id] });
        setUnread(got.unread ?? 0);
        setNotes((was) => (was ?? []).map(
          (r) => (r.id === n.id ? { ...r, read: true } : r)));
      } catch { /* reading it is not worth failing the navigation over */ }
    }
    if (to) navigate(to);
  }

  // Grouped in render order, which is already newest first from the server.
  const days: { day: string; rows: Note[] }[] = [];
  for (const n of notes ?? []) {
    const day = dayOf(n.at);
    const last = days[days.length - 1];
    if (last && last.day === day) last.rows.push(n);
    else days.push({ day, rows: [n] });
  }

  return (
    <div className="page">
      {/* The heading and the controls are drawn at once. Only the rows below
          wait on the server, so only they are ever a skeleton. */}
      <div className="page-head">
        <div>
          <h1><Bell size={22} /> Notifications</h1>
          <p className="muted">
            {unread > 0
              ? `${unread} you have not read yet.`
              : "You have read everything here."}
          </p>
        </div>
        <div className="btn-row">
          <button
            className={`btn ghost${unreadOnly ? " is-on" : ""}`}
            onClick={() => setUnreadOnly((o) => !o)}
          >
            <Funnel size={15} /> {unreadOnly ? "Showing unread" : "Unread only"}
          </button>
          {unread > 0 && (
            <button className="btn" onClick={markAll}>Mark all read</button>
          )}
        </div>
      </div>

      {notes === null ? (
        <div className="card">
          {[0, 1, 2, 3].map((i) => (
            <div className="note-row" key={i}>
              <span className="sk sk-line" style={{ width: "58%" }} />
              <span className="sk sk-line" style={{ width: "36%" }} />
            </div>
          ))}
        </div>
      ) : notes.length === 0 ? (
        <div className="card">
          <div className="empty">
            <CheckCircle size={30} />
            <h3>{unreadOnly ? "Nothing unread" : "Nothing yet"}</h3>
            <p>
            {unreadOnly
              ? "You have read everything that has come in."
              : "Stock arriving at your branch, counts that do not match what "
                + "was sent, and differences waiting to be settled will all "
                + "appear here."}
            </p>
          </div>
        </div>
      ) : (
        days.map(({ day, rows }) => (
          <section key={day} className="note-day">
            <h2 className="note-day-head">{day}</h2>
            {/* `note-list`, not a plain card: it drops the card's own 16px
                of padding so each row runs the full width and its seriousness
                bar lands on the card's left edge rather than floating in the
                gutter. */}
            <div className="card note-list">
              {rows.map((n) => (
                <button
                  key={n.id}
                  className={`note-row ${seriousClass(n.urgency)}${
                    n.read ? "" : " note-unread"}`}
                  /* The envelope's fact, said once, where a reader meets
                     the row rather than before its title. */
                  aria-label={`${n.read ? "Read" : "Unread"}: ${n.title}`}
                  onClick={() => press(n)}
                >
                  {/* READ OR NOT, AS A PICTURE AS WELL AS A WEIGHT.
                      The row already said it twice - a bolder title and a
                      full-strength edge - and both are comparisons: they
                      only mean anything beside a row that differs. On a
                      page where everything is read, or everything is not,
                      there is nothing to compare against and the row says
                      nothing at all. A closed envelope says it on its own.

                      `aria-hidden`, with the state in the row's own label:
                      a screen reader announcing "envelope" before every
                      title would make the list unusable to get one fact
                      that belongs on the row rather than in front of it. */}
                  <span className="note-seen" aria-hidden="true">
                    {n.read ? <EnvelopeOpen size={15} />
                            : <Envelope size={15} weight="fill" />}
                  </span>
                  <span className="note-main">
                    <span className="note-title">{n.title}</span>
                    {n.body && <span className="note-body">{n.body}</span>}
                  </span>
                  <span className="note-when">{timeOf(n.at)}</span>
                </button>
              ))}
            </div>
          </section>
        ))
      )}

      {/* THE PAGER, ONLY WHERE THERE IS MORE THAN A PAGE. A pager over
          eleven notifications is furniture: it says "1 of 1" and offers two
          buttons that do nothing. `meta` is absent on a server that predates
          paging, which draws the list exactly as it did before. */}
      {meta && meta.pages > 1 && (
        <Pagination
          meta={meta}
          noun="notification"
          onPage={setPage}
          onPerPage={(size) => { setPerPage(size); setPage(1); }}
        />
      )}
    </div>
  );
}
