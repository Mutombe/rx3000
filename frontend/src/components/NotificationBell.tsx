/**
 * The bell in the top bar, and what drops out of it.
 *
 * WHY A PANEL AND A PAGE, AND NOT ONE OR THE OTHER
 *
 * The panel answers "is anything waiting for me?" without leaving the screen
 * somebody is working on - which is the whole reason a bell beats a page. The
 * page answers "what happened this week?", which is a different question and
 * needs room. Building only the panel means a notification scrolls out of
 * reach and is gone; only the page means nobody looks.
 *
 * THE INDICATOR IS A DOT WITH A NUMBER IN IT, NOT A DOT
 *
 * A bare dot says "something", which makes opening it the only way to find
 * out whether it was worth opening. Two is a glance; twenty is a decision to
 * sit down. Capped at the server's `most` with a plus sign, because an exact
 * count of sixty is a number nobody acts on.
 *
 * WHAT IT DOES NOT DO
 *
 * It does not mark anything read by being opened. Opening a drawer is not
 * reading what is in it, and a bell that clears itself on a glance is a bell
 * that loses the one thing somebody meant to come back to. Reading is a
 * press: a row, the row's own "mark as opened", or "mark all read".
 *
 * THE PANEL HOLDS ONLY WHAT IS STILL WAITING
 *
 * Reported: "once the notification is opened, there is no need to show it in
 * that dropdown". Right, and it is the division the two surfaces were built
 * on anyway - the panel answers "is anything waiting for me?", so something
 * already dealt with is the one thing it should not be holding. It asks for
 * the unread feed, and a row leaves the moment it is read, by whichever of
 * the three ways read it.
 *
 * Nothing is lost by that: the page behind it keeps everything, read or not,
 * which is what the page is for.
 */
import { Bell, CheckCircle, X } from "@phosphor-icons/react";
import React, { useCallback, useEffect, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";

import { api, errorText } from "../api";
import { seriousClass } from "../notificationTone";
import { useSession } from "../session";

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

/** Where a notification's row takes you when it is pressed. */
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

/**
 * "4 minutes ago" rather than a timestamp, because the question a bell
 * answers is how stale this is, not when it happened. Past a day it becomes a
 * date, where the actual day starts mattering more than the gap.
 */
function howLongAgo(iso: string): string {
  const then = new Date(iso.endsWith("Z") ? iso : iso + "Z").getTime();
  if (!Number.isFinite(then)) return "";
  const mins = Math.floor((Date.now() - then) / 60000);
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins} minute${mins === 1 ? "" : "s"} ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs} hour${hrs === 1 ? "" : "s"} ago`;
  const days = Math.floor(hrs / 24);
  if (days < 7) return `${days} day${days === 1 ? "" : "s"} ago`;
  return new Date(then).toLocaleDateString(undefined,
    { day: "numeric", month: "short" });
}

/** How often the bell asks. Deliberately slow - see the comment on the poll. */
const EVERY = 90_000;

export default function NotificationBell() {
  const { me } = useSession();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [unread, setUnread] = useState(0);
  const [most, setMost] = useState(20);
  const [notes, setNotes] = useState<Note[] | null>(null);
  const box = useRef<HTMLDivElement>(null);

  /**
   * Only the count, on a timer. Ninety seconds, not five: a notification is
   * not a chat message, and the thing it is usually about - a van at the door
   * - announces itself in the room before any screen does. A tight poll on
   * every till in a group is a lot of traffic bought for nothing.
   */
  const refreshCount = useCallback(async () => {
    try {
      const got = await api.get<{ unread: number; most: number }>(
        "/api/notifications/count");
      setUnread(got.unread ?? 0);
      setMost(got.most ?? 20);
    } catch {
      // A bell that cannot reach the server shows what it last knew. An
      // error here is not worth a message: whatever broke the poll will
      // have broken something the person was actually doing, and that
      // screen will say so.
    }
  }, []);

  /** AND ON EVERY CHANGE OF SCREEN, not only on the ninety-second tick.
   *
   *  A notification is now cleared for everybody when the work it was about
   *  is done - the branch counts the transfer in and it stops being
   *  outstanding. Reported alongside that: "i go there click it and go to
   *  the action page and do the action, then i think the indication in the
   *  nav should reduce the number".
   *
   *  On the poll alone it does reduce, up to a minute and a half later,
   *  which reads as the badge being wrong rather than slow. Doing the work
   *  almost always means leaving the screen afterwards, so the route change
   *  is the cheapest honest signal there is: one request, on a navigation
   *  that was already fetching a page.
   */
  const where = useLocation();
  useEffect(() => {
    if (!me) return;
    refreshCount();
    const t = window.setInterval(refreshCount, EVERY);
    return () => window.clearInterval(t);
  }, [me, refreshCount, where.pathname]);

  // The rows, only once somebody opens it. Sixty rows fetched every ninety
  // seconds to render one digit is the mistake the separate count endpoint
  // exists to avoid.
  //
  // `unread_only`, so the panel and the badge above it are always describing
  // the same set. Before this the badge said 2 over a list of eleven, nine of
  // which had been dealt with days ago - which makes the number look wrong
  // rather than the list look long.
  useEffect(() => {
    if (!open) return;
    let alive = true;
    (async () => {
      try {
        const got = await api.get<{ notifications: Note[]; unread: number }>(
          "/api/notifications?unread_only=true");
        if (!alive) return;
        setNotes(got.notifications ?? []);
        setUnread(got.unread ?? 0);
      } catch {
        if (alive) setNotes([]);
      }
    })();
    return () => { alive = false; };
  }, [open]);

  // Any click away, and Escape, put it away - the same rule as the profile
  // menu it sits beside.
  useEffect(() => {
    if (!open) return;
    function onDown(e: MouseEvent) {
      if (!box.current?.contains(e.target as Node)) setOpen(false);
    }
    function onKey(e: KeyboardEvent) {
      // SPENT, so the dialog this may be inside does not close too.
      if (e.key === "Escape") { e.preventDefault(); setOpen(false); }
    }
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  async function markAll() {
    try {
      const got = await api.post<{ unread: number }>(
        "/api/notifications/seen", {});
      setUnread(got.unread ?? 0);
      // EMPTIED, not flagged. This list is what is still waiting, and after
      // this nothing is: leaving eleven greyed rows behind would say the
      // opposite of what the press just did.
      setNotes([]);
    } catch { /* see the note on refreshCount */ }
  }

  /** Read it, and take it off this list. Shared by the row and the X. */
  async function read(n: Note) {
    try {
      const got = await api.post<{ unread: number }>(
        "/api/notifications/seen", { ids: [n.id] });
      setUnread(got.unread ?? 0);
    } catch {
      // Still drop the row. The alternative is a row that refuses to go on a
      // press, which reads as a broken control; the count puts itself right
      // on the next poll or the next change of screen either way.
    }
    setNotes((was) => (was ?? []).filter((r) => r.id !== n.id));
  }

  async function press(n: Note) {
    const to = pathFor(n);
    if (!n.read) await read(n);
    if (to) {
      setOpen(false);
      navigate(to);
    }
  }

  /** "Mark as opened": I have seen this, and I am not going anywhere.
   *
   *  Deliberately NOT "done". `settled_at` - the fact that the work itself is
   *  finished - clears a notification for everybody in the group, and only
   *  the work can set it. This is one person saying they have looked, which
   *  is `NotificationSeen` and is theirs alone. Conflating the two would let
   *  anybody tidying their own bell hide an unsettled difference from the
   *  whole branch.
   */
  async function dismiss(e: React.MouseEvent, n: Note) {
    e.stopPropagation();
    await read(n);
  }

  if (!me) return null;
  const shown = unread > most ? `${most}+` : String(unread);

  return (
    <div className="bell-wrap" ref={box}>
      <button
        className={`bell${unread ? " bell-live" : ""}`}
        // `true`, not `menu`: what opens is a labelled group of records with
        // a second control in each row, which the panel's own role now says.
        // A reader announcing "menu" promises arrow-key navigation that is
        // not there.
        aria-haspopup="true"
        aria-expanded={open}
        aria-label={unread
          ? `Notifications, ${unread} unread`
          : "Notifications, nothing unread"}
        onClick={() => setOpen((o) => !o)}
      >
        <Bell size={18} weight={unread ? "fill" : "regular"} />
        {unread > 0 && <span className="bell-count">{shown}</span>}
      </button>

      {open && (
        /* `role="group"`, not `menu`. A menu promises a list of commands with
           arrow-key navigation, and these rows are records with their own
           second control inside each one - which is not a menu item. It also
           made the wrapper divs below invalid children. */
        <div className="bell-panel" role="group" aria-label="Notifications">
          <div className="bell-head">
            <strong>Notifications</strong>
            {unread > 0 && (
              <button className="linkish" onClick={markAll}>
                Mark all read
              </button>
            )}
          </div>

          {notes === null ? (
            /* Only the rows are a skeleton. The heading above is already
               drawn and does not come from the server. */
            <div className="bell-list">
              {[0, 1, 2].map((i) => (
                <div className="bell-item" key={i}>
                  <div className="bell-row">
                    <span className="sk sk-line" style={{ width: "72%" }} />
                    <span className="sk sk-line" style={{ width: "45%" }} />
                  </div>
                </div>
              ))}
            </div>
          ) : notes.length === 0 ? (
            <div className="bell-empty">
              <CheckCircle size={22} />
              <p>Nothing waiting for you.</p>
              <small>
                Stock arriving at your branch, and counts that do not match
                what was sent, will show up here.
              </small>
            </div>
          ) : (
            <div className="bell-list">
              {notes.map((n) => (
                /* The wrapper exists so the X can be a SIBLING of the row
                   rather than a child: a <button> inside a <button> is
                   invalid markup and never reaches its handler. */
                <div
                  key={n.id}
                  className={`bell-item ${seriousClass(n.urgency)}`}
                >
                  <button
                    className={`bell-row${n.read ? "" : " bell-unread"}`}
                    onClick={() => press(n)}
                  >
                    <span className="bell-title">{n.title}</span>
                    {n.body && <span className="bell-body">{n.body}</span>}
                    <span className="bell-when">{howLongAgo(n.at)}</span>
                  </button>
                  <button
                    className="bell-dismiss"
                    title="Mark as opened, and take it off this list"
                    aria-label={`Mark as opened: ${n.title}`}
                    onClick={(e) => dismiss(e, n)}
                  >
                    <X size={13} />
                  </button>
                </div>
              ))}
            </div>
          )}

          <div className="bell-foot">
            <button
              className="linkish"
              onClick={() => { setOpen(false); navigate("/notifications"); }}
            >
              See everything
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
