/** What the dispensary has to do, beside the screen where it gets done.
 *
 *  This sits down the right of the dispensary rather than on a page of its own,
 *  because a queue you have to navigate to is a queue you check twice a day. The
 *  whole point is that it is in view while the work is happening.
 *
 *  Three panels, in the order a dispenser needs them: what is waiting and how
 *  urgent, which chronic patients are drifting, and who is due a repeat. Every
 *  row is truncated at the source — a name that pushes the quantity out of a
 *  narrow column makes the panel useless at exactly the width it has to live at.
 */
import { useCallback, useEffect, useState } from "react";
import { api, errorText } from "../api";
import { useToast } from "./Toast";
import { ArrowClockwise, ArrowsClockwise, Phone, ShieldCheck, XCircle }
  from "@phosphor-icons/react";
import BusyButton from "./BusyButton";
import RepeatValue from "./RepeatValue";
import { DRAFT_SCRIPT_PLURAL } from "../terms";
import { Block, Figure } from "./Skeleton";
import { useScheduleCodes } from "../schedules";

interface QueueRow {
  item_id: number; prescription_id: number; rx_number: string;
  patient_id: number | null; patient: string; product: string;
  quantity: number; band: number; band_label: string; reason: string;
  booked_for: string; waiting_days: number; schedule: number; chronic: boolean;
  /** On a scheme, with a membership number on file. It changes what the
   *  dispensing is before it starts - a card to check, a claim to raise, a
   *  shortfall to explain - and the rail said nothing, so a dispenser found
   *  out on the Finish dialog with the script already built. */
  insured?: boolean;
  /** How many times this script has been tried and refused without going
   *  out. The counter had no way of knowing, so the next dispenser repeated
   *  the last one's attempt word for word in front of the same patient. */
  refused?: number;
  value: number; value_remaining: number;
  /** Whether this line has gone out before, and how much of the script is left.
   *  A repeat is checked differently from a first dispensing, and the queue used
   *  to say nothing — you had to open the script to find out. */
  is_repeat: boolean; repeats_used: number; repeats_allowed: number; repeats_left: number;
  /** Put down on purpose, and why. Held rows come after every workable one. */
  hold?: { reason: string; since: string | null } | null;
}
interface ChronicRow {
  patient_id: number; patient: string; conditions: string;
  next_due: string; days_to_due: number | null; state: string;
  call: string; phone: string;
  /** What this patient's repeat book is worth each cycle. */
  value: number;
}
export interface ReminderRow {
  patient_id: number; patient: string; product: string; due: string;
  days: number; overdue: boolean; call: string; phone: string;
  value: number; value_remaining: number;
  repeats_left: number;
  /** Enough to open the line rather than only read it. */
  item_id: number; prescription_id: number; product_id: number;
  doctor_id: number | null; quantity: number; dosage_instructions: string;
  schedule: number;
}
/** A patient has asked for a repeat from the app. See services/repeat_requests. */
export interface AskedRow {
  id: number;
  patient: string;
  patient_id: number;
  product: string;
  quantity: number | null;
  repeats_left: number;
  want: "collect" | "deliver";
  deliver_to: string;
  note: string;
  asked_at: string;
  phone: string;
}

/** A question, or a correction a patient says their record needs. */
export interface SaidRow {
  id: number;
  kind: "question" | "detail";
  patient: string;
  patient_id: number;
  phone: string;
  body: string;
  field: string;
  field_said: string;
  proposed: string;
  /** What the proposal would replace, so a change can be seen as a change. */
  current: string;
  asked_at: string;
}

interface Worklist {
  requests: AskedRow[];
  messages: SaidRow[];
  queue: QueueRow[];
  bands: Record<string, number>;
  chronics: ChronicRow[];
  reminders: ReminderRow[];
  counts: { asked?: number; waiting: number; showing: number;
            time_critical: number;
            /** The whole repeat book; `reminders` is a page of it. */
            due?: number; overdue_repeats: number };
}

export type WorklistPanel =
  | "queue" | "asked" | "chronics" | "due" | "drafts";
type Panel = WorklistPanel;

/** Band colour. Only the top band is loud — if everything is red, nothing is. */
const BAND_CLASS: Record<number, string> = {
  1: "wl-band-1", 2: "wl-band-2", 3: "wl-band-3", 4: "wl-band-4", 5: "wl-band-5",
};

export default function DispensaryWorklist({
  onPick,
  onPickDraft,
  onPickRepeat,
  onCancel,
  leaving = [],
  panel: panelProp,
  onPanelChange,
  reloadOn,
}: {
  /** Changes when the page has done something the queue should reflect.
   *  Without it the rail refreshed on a two-minute timer, so dispensing a line
   *  left the count unchanged for up to two minutes — after the one action that
   *  should visibly move it. */
  reloadOn?: number;
  /** Segment to show. Optional: the rail governs itself unless told otherwise,
   *  which is what lets a keyboard shortcut on the page open "Due". */
  panel?: Panel;
  onPanelChange?: (panel: Panel) => void;
  /** Called when a dispenser opens an N-Repeat — a script captured but not
   *  yet finished, so it holds no Rx number. */
  onPickDraft?: (draft: any) => void;
  /** Called when a dispenser clicks a queued line, so the page can open it. */
  onPick?: (row: QueueRow) => void;
  /** Cancel the script a queued line belongs to, without opening it. Absent for
   *  people who may not, and then no control is drawn. `lines` is how many
   *  queued lines that script has, since cancelling takes all of them. */
  onCancel?: (row: QueueRow, lines: number) => void;
  /** Scripts on their way off the rail — cancelled a moment ago, the server
   *  still being told. Shown going rather than vanishing, so the eye follows
   *  what happened and a failure putting one back is not a surprise. */
  leaving?: number[];
  /** Called when a dispenser clicks a repeat that is due. */
  onPickRepeat?: (row: ReminderRow) => void;
}) {
  const schedCode = useScheduleCodes();
  const toast = useToast();
  const [data, setData] = useState<Worklist | null>(null);
  /** Scripts somebody started and did not finish.
   *
   *  Its endpoint says it plainly, oldest first, the stalest is the risk, and
   *  nothing showed them. A draft is a patient who was served halfway: the
   *  medicine is not dispensed, the queue does not know about it because it has
   *  no Rx number yet, and the only person who knows is whoever walked away
   *  from it. */
  const [drafts, setDrafts] = useState<any[]>([]);
  const [draftsUnknown, setDraftsUnknown] = useState(false);
  const [ownPanel, setOwnPanel] = useState<Panel>("queue");
  const panel = panelProp ?? ownPanel;
  const setPanel = (next: Panel) => { setOwnPanel(next); onPanelChange?.(next); };
  const [failed, setFailed] = useState("");

  /* Returns the promise rather than dropping it.
     Without the `return` the refresh button had nothing to wait on: it resolved
     the instant it was pressed, so the spin lasted one frame and the control was
     back to looking idle while the request was still in flight. Anything that
     wants to know when a load has finished, a busy control, a test, needs the
     promise handed back, not started and forgotten. */
  const load = useCallback(() => {
    // The drafts are read alongside the queue rather than only when their tab
    // is opened: the count is on the tab, and a tab that says nothing until
    // you press it is a tab nobody presses.
    api.get<any[]>("/api/prescriptions/queue/unfinished?limit=50")
      .then((d) => { setDrafts(d); setDraftsUnknown(false); })
      // A half-captured script is somebody still waiting. Saying every one
      // was finished, on a read that failed, is how they keep waiting.
      .catch(() => { setDrafts([]); setDraftsUnknown(true); });
    return api.get<Worklist>("/api/dispensary/worklist")
      .then((w) => { setData(w); setFailed(""); })
      .catch((e) => setFailed(errorText(e, "The worklist could not be loaded.")));
  }, []);

  /**
   * Answer one of the app's repeat requests.
   *
   * The reason is asked for ONLY on a refusal, and it is required there. A
   * patient who is told no and not told why rings the shop, which is the call
   * this whole feature exists to save.
   */
  const answer = useCallback(async (row: AskedRow,
                                    verdict: "ready" | "declined") => {
    let reason = "";
    if (verdict === "declined") {
      reason = (window.prompt(
        `Why can ${row.product} not be done for ${row.patient}?`) || "").trim();
      if (!reason) return;
    }
    try {
      await api.post(
        `/api/dispensary/repeat-requests/${row.id}/${verdict}`,
        verdict === "declined" ? { reason } : {});
      // Gone from the list the moment it is answered, so two people working
      // the same rail do not both act on it.
      setData((was) => was && {
        ...was,
        requests: was.requests.filter((r) => r.id !== row.id),
        counts: { ...was.counts,
                  asked: Math.max(0, (was.counts.asked ?? 1) - 1) },
      });
    } catch (e) {
      setFailed(errorText(e, "That answer did not go through."));
    }
  }, []);

  /**
   * Answer a question, or decide a proposed correction.
   *
   * A reply is always asked for, and on a refusal it is required: a patient
   * told nothing is a patient ringing to find out, which is the call these
   * features exist to save. Applying a correction is the ONE path by which
   * the app can change an address or a number, and a person is standing here.
   */
  const answerSaid = useCallback(async (row: SaidRow, accept: boolean) => {
    const asking = row.kind === "detail"
      ? (accept
          ? `Change ${row.patient}'s ${row.field_said.toLowerCase()} to "${row.proposed}"? Add a note if you like.`
          : `Why is ${row.patient}'s ${row.field_said.toLowerCase()} not being changed?`)
      : `Reply to ${row.patient}:`;
    const reply = (window.prompt(asking) || "").trim();
    if (!reply && !(row.kind === "detail" && accept)) return;
    try {
      await api.post(`/api/dispensary/patient-messages/${row.id}/reply`,
                     { reply, accept });
      setData((was) => was && {
        ...was,
        messages: was.messages.filter((m) => m.id !== row.id),
        counts: { ...was.counts,
                  asked: Math.max(0, (was.counts.asked ?? 1) - 1) },
      });
    } catch (e) {
      setFailed(errorText(e, "That reply did not go through."));
    }
  }, []);

  useEffect(() => {
    load();
    // Refreshed rather than left stale: a queue that was right an hour ago is
    // worse than an empty one, because it reads as current.
    const timer = window.setInterval(load, 120_000);
    return () => window.clearInterval(timer);
  }, [load]);

  // And immediately when the page says something changed.
  useEffect(() => { if (reloadOn) load(); }, [reloadOn, load]);

  if (failed) {
    return (
      <aside className="wl">
        <div className="wl-head"><span>Worklist</span></div>
        <p className="wl-empty">{failed}</p>
        <BusyButton className="btn ghost small" onClick={load} icon={ArrowsClockwise} busyLabel="Trying…"><ArrowClockwise size={14} weight="bold" /> 
          Try again
        </BusyButton>
      </aside>
    );
  }

  /* SCOPED LOADING.
   *
   * There was a branch here that returned the rail with the word Worklist and
   * six grey bars. So on arrival there was no refresh button, no Waiting tile,
   * no Queue tab: the reader was shown a panel that did not say what it was
   * for, and then a different panel. None of that furniture is fetched. The
   * three tiles are labelled in this file and they are also the panel's
   * filters, so withholding them withheld controls as well as words.
   *
   * The frame is unconditional now and `counts` is read through `data?`, so
   * the labels and the tabs are there from the first frame and only the
   * figures pulse. */
  const counts = data?.counts;

  return (
    <aside className="wl">
      <div className="wl-head">
        <span>Worklist</span>
        {/* Turns while it is loading. A refresh that looks identical before and
            after the press is why people press it four times. */}
        <BusyButton
          className="btn ghost small"
          onClick={load}
          icon={ArrowsClockwise}
          title="Refresh"
          aria-label="Refresh the worklist"
        />
      </div>

      {/* The three numbers a dispenser acts on, before any list. */}
      <div className="wl-stats">
        <button
          className={`wl-stat${panel === "queue" ? " is-on" : ""}`}
          onClick={() => setPanel("queue")}
        >
          <b><Figure ready={!!counts} w="3ch">{counts?.waiting}</Figure></b>
          <span>Waiting</span>
        </button>
        <button
          className={`wl-stat${panel === "queue" ? "" : ""}${counts?.time_critical ? " is-urgent" : ""}`}
          onClick={() => setPanel("queue")}
        >
          <b><Figure ready={!!counts} w="3ch">{counts?.time_critical}</Figure></b>
          <span>Time-Critical</span>
        </button>
        <button
          className={`wl-stat${panel === "due" ? " is-on" : ""}${counts?.overdue_repeats ? " is-urgent" : ""}`}
          onClick={() => setPanel("due")}
        >
          <b><Figure ready={!!counts} w="3ch">{counts?.overdue_repeats}</Figure></b>
          <span>Overdue</span>
        </button>
      </div>

      {/* Label and count as separate elements rather than one string.
          The count is the half that changes and the half worth reading, and
          keeping them apart lets the number stay legible when the rail is
          narrow enough to clip the word. */}
      <div className="wl-tabs">
        {/* The four names are written here and the four counts are not, so the
            names are drawn and the counts wait. A tab whose word is a grey bar
            is a tab nobody can decide to press. */}
        {([["queue", "Queue", counts?.waiting],
           // What patients have asked for themselves. First after the queue
           // because somebody is waiting on an answer to each one.
           ["asked", "Asked", counts?.asked ?? data?.requests?.length],
           ["chronics", "Chronic", data?.chronics.length],
           // The whole repeat book, not the page of it that was sent.
           ["due", "Due", counts ? counts.due ?? data?.reminders.length : undefined],
           ["drafts", DRAFT_SCRIPT_PLURAL, drafts.length]] as
             [Panel, string, number | undefined][])
          .map(([key, label, n]) => (
          <button
            key={key}
            className={panel === key ? "on" : ""}
            onClick={() => setPanel(key)}
            title={n === undefined ? label : `${label}: ${n}`}
          >
            <span>{label}</span>
            <span className="wl-tab-n">
              <Figure ready={n !== undefined} w="2ch">{n}</Figure>
            </span>
          </button>
        ))}
      </div>

      {panel === "drafts" && (
        <div className="wl-list">
          {draftsUnknown && (
            <p className="wl-empty">
              What was left half-captured could not be read, so this is not a
              statement that every script was finished.
            </p>
          )}
          {!draftsUnknown && drafts.length === 0 && (
            <p className="wl-empty">
              Nothing was left half-captured. Every script started has been
              finished or cancelled.
            </p>
          )}
          {drafts.map((d) => (
            <button
              key={d.id}
              className="wl-row"
              onClick={() => onPickDraft?.(d)}
              title="Started and never finished"
            >
              <span className="wl-row-top">
                <span className="wl-patient">
                  {d.patient
                    ? `${d.patient.first_name} ${d.patient.last_name}`
                    : "No patient yet"}
                </span>
                <span className="wl-qty">
                  {(d.items?.length ?? 0)} item{(d.items?.length ?? 0) === 1 ? "" : "s"}
                </span>
              </span>
              <span className="wl-row-sub">
                {d.draft_ref || "draft"}
                {d.updated_at && ` · last touched ${new Date(d.updated_at).toLocaleDateString()}`}
              </span>
            </button>
          ))}
        </div>
      )}

      {panel === "queue" && (
        <div className="wl-list">
          {/* The rail's shape while the queue is on its way. Rows are the one
              genuinely fetched thing in this panel, so rows are what pulse,
              at the count the rail usually holds. */}
          {!data && Array.from({ length: 6 }).map((_, i) => (
            <div key={`sk-${i}`} className="wl-row wl-row-ghost" aria-hidden="true">
              <Block w="62%" h={13} />
              <Block w="40%" h={11} />
            </div>
          ))}
          {data && data.queue.length === 0 && <p className="wl-empty">Nothing waiting to be dispensed.</p>}
          {data?.queue.map((row) => (
            // One wrapper per line: the row opens the script, and the cancel
            // control beside it cannot live inside it — a button inside a
            // button is not allowed, and the click would open the script too.
            <div key={row.item_id}
                 className={`wl-row-wrap${onCancel ? " has-cancel" : ""}`
                   + (leaving.includes(row.prescription_id) ? " is-leaving" : "")}>
            <button
              className={`wl-row ${BAND_CLASS[row.band]}`}
              onClick={() => onPick?.(row)}
              title={`${row.reason} · booked ${row.booked_for}`}
            >
              <span className="wl-row-top">
                {/* The name first and the shield hard against the end of it,
                    one unit: a glyph set out on the left edge reads as a
                    column of its own and pushes every name along, and the
                    name is what is being looked for. The pair is one flex
                    child so the free space in the row falls between it and
                    the money, not between the name and its own badge. The
                    same glyph the rest of the product uses for a scheme, so
                    there is nothing to learn. */}
                <span className="wl-who">
                  <span className="wl-patient">{row.patient}</span>
                  {row.insured && (
                    <ShieldCheck className="wl-insured" size={13} weight="fill"
                                 aria-label="On a medical scheme" />
                  )}
                </span>
                {/* Beside the quantity, where the eye already goes for a
                    number. The rail listed two hundred names and no money, so
                    it could not be worked in the order that pays, which on a
                    short-staffed morning is the only question. */}
                <span className="wl-qty">
                  <RepeatValue value={row.value} size="chip" />
                  {" "}×{row.quantity}
                </span>
              </span>
              <span className="wl-row-mid">{row.product}</span>
              <span className="wl-row-foot">
                {/* First, so a held patient is not called to the counter. */}
                {row.hold && (
                  <span className="wl-tag wl-tag-held" title={`On hold: ${row.hold.reason}`}>
                    on hold
                  </span>
                )}
                <span className="wl-tag">{row.band_label}</span>
                {row.is_repeat && (
                  <span className="wl-tag wl-tag-repeat"
                        title={`Repeat ${row.repeats_used} of ${row.repeats_allowed}`
                               + (row.value_remaining
                                  ? ` · ${row.repeats_left} left, worth `
                                    + row.value_remaining.toFixed(2)
                                  : "")}>
                    repeat {row.repeats_used}/{row.repeats_allowed}
                  </span>
                )}
                {row.schedule >= 5 && <span className="wl-tag wl-tag-sched">{schedCode(row.schedule)}</span>}
                {/* ALREADY TRIED, AND REFUSED. Not a hold - nobody decided
                    this; the dispensing was attempted and the server said no.
                    Worth a tag because the work is different: something has
                    to be put right before it is worth calling this patient to
                    the counter, and the reason is in the dispensing history
                    under "Did not go through". */}
                {!!row.refused && row.refused > 0 && (
                  <span className="wl-tag wl-tag-held"
                        title={`Tried ${row.refused} time`
                               + (row.refused === 1 ? "" : "s")
                               + " and refused. The dispensing history says why."}>
                    refused {row.refused > 1 ? `×${row.refused}` : ""}
                  </span>
                )}
                {/* Days waiting, not the date. "8 days" is actionable; a date
                    means arithmetic. */}
                <span className={`wl-wait${row.waiting_days > 14 ? " is-stale" : ""}`}
                      title={row.waiting_days <= 0
                        ? "Booked in today"
                        : `Waiting ${row.waiting_days} days`}>
                  {row.waiting_days <= 0 ? "today" : `${row.waiting_days}d`}
                </span>
              </span>
            </button>
            {onCancel && (
              <button type="button" className="wl-row-cancel"
                      title={`Cancel ${row.rx_number}`}
                      aria-label={`Cancel ${row.rx_number} for ${row.patient}`}
                      onClick={() => onCancel(row, data!.queue.filter(
                        (q) => q.prescription_id === row.prescription_id).length)}>
                <XCircle size={16} />
              </button>
            )}
            </div>
          ))}
          {counts && counts.showing < counts.waiting && (
            // Said plainly. A list that quietly shows 200 of 258 is the same
            // lie as a total that reports its own cap.
            <p className="wl-empty">
              Showing the {counts.showing} most urgent of {counts.waiting}.
            </p>
          )}
        </div>
      )}

      {/* WHAT PATIENTS HAVE ASKED FOR THEMSELVES.
          The app lets somebody tap a repeat that is due. Nothing is dispensed
          by that tap: it writes a request, and this is where a pharmacist
          reads it. Two answers, and a refusal must carry a reason, because a
          "no" with nothing after it is a phone call to the shop to find out
          why. See backend services/repeat_requests.py. */}
      {panel === "asked" && (
        <div className="wl-list">
          {data && data.requests.length === 0 && data.messages.length === 0 && (
            <p className="wl-empty">Nobody has asked for anything.</p>
          )}

          {/* QUESTIONS AND CORRECTIONS, above the repeat requests because a
              person is waiting on a reply to each and a reply takes longer
              to write than a repeat takes to answer.

              A correction shows what it would REPLACE beside what is
              proposed. Applying one is the only path in this system by which
              the app can change a patient's address or number, and it is
              reached from here, by a person. */}
          {data?.messages.map((row) => (
            <div key={`m${row.id}`} className="wl-row">
              <span className="wl-row-top">
                <span className="wl-patient">{row.patient}</span>
                <span className="wl-tag">
                  {row.kind === "detail" ? row.field_said : "Question"}
                </span>
              </span>
              {row.kind === "detail" ? (
                <span className="wl-row-mid">
                  {row.current ? `${row.current} → ` : ""}{row.proposed}
                </span>
              ) : (
                <span className="wl-row-mid">{row.body}</span>
              )}
              <span className="wl-row-foot">
                {row.phone
                  ? <a href={`tel:${row.phone}`} className="wl-call">
                      <Phone size={11} weight="fill" /> {row.phone}
                    </a>
                  : null}
                <button className="wl-go" onClick={() => answerSaid(row, true)}>
                  {row.kind === "detail" ? "Change it" : "Reply"}
                </button>
                <button
                  className="wl-go wl-go-quiet"
                  onClick={() => answerSaid(row, false)}
                >
                  {row.kind === "detail" ? "Leave it" : "Cannot answer"}
                </button>
              </span>
            </div>
          ))}
          {data?.requests.map((row) => (
            <div key={row.id} className="wl-row">
              <span className="wl-row-top">
                <span className="wl-patient">{row.patient}</span>
                <span className="wl-tag">
                  {row.want === "deliver" ? "Deliver" : "Collect"}
                </span>
              </span>
              <span className="wl-row-mid">
                {row.product}
                {row.quantity ? ` · ${row.quantity}` : ""}
                {` · ${row.repeats_left} repeat(s) left`}
              </span>
              {row.want === "deliver" && row.deliver_to && (
                <span className="wl-row-mid">{row.deliver_to}</span>
              )}
              {row.note && <span className="wl-row-mid">{row.note}</span>}
              <span className="wl-row-foot">
                {row.phone
                  ? <a href={`tel:${row.phone}`} className="wl-call">
                      <Phone size={11} weight="fill" /> {row.phone}
                    </a>
                  : null}
                <button className="wl-go" onClick={() => answer(row, "ready")}>
                  It is ready
                </button>
                <button
                  className="wl-go wl-go-quiet"
                  onClick={() => answer(row, "declined")}
                >
                  Cannot do it
                </button>
              </span>
            </div>
          ))}
        </div>
      )}

      {panel === "chronics" && (
        <div className="wl-list">
          {/* The rail's shape while the queue is on its way. Rows are the one
              genuinely fetched thing in this panel, so rows are what pulse,
              at the count the rail usually holds. */}
          {!data && Array.from({ length: 6 }).map((_, i) => (
            <div key={`sk-${i}`} className="wl-row wl-row-ghost" aria-hidden="true">
              <Block w="62%" h={13} />
              <Block w="40%" h={11} />
            </div>
          ))}
          {data && data.chronics.length === 0 && <p className="wl-empty">No chronic patients on file.</p>}
          {data?.chronics.map((row) => (
            <div key={row.patient_id} className={`wl-row wl-state-${row.state.replace(/\s+/g, "-")}`}>
              <span className="wl-row-top">
                <span className="wl-patient">{row.patient}</span>
                {/* A chronic list ordered by name treats a patient worth four
                    dollars a month and one worth ninety exactly alike. */}
                <RepeatValue value={row.value} size="chip" />
                <span className="wl-tag">{row.state}</span>
              </span>
              <span className="wl-row-mid">{row.conditions}</span>
              <span className="wl-row-foot">
                {/* Who to ring, which for a chronic patient is often not them. */}
                {row.phone
                  ? <a href={`tel:${row.phone}`} className="wl-call"><Phone size={11} weight="fill" /> {row.call}</a>
                  : <span className="wl-wait">no number on file</span>}
                {row.next_due && <span className="wl-wait">due {row.next_due}</span>}
              </span>
            </div>
          ))}
        </div>
      )}

      {panel === "due" && (
        <div className="wl-list">
          {/* The rail's shape while the queue is on its way. Rows are the one
              genuinely fetched thing in this panel, so rows are what pulse,
              at the count the rail usually holds. */}
          {!data && Array.from({ length: 6 }).map((_, i) => (
            <div key={`sk-${i}`} className="wl-row wl-row-ghost" aria-hidden="true">
              <Block w="62%" h={13} />
              <Block w="40%" h={11} />
            </div>
          ))}
          {data && data.reminders.length === 0 && (
            <p className="wl-empty">No repeats due in the next fortnight.</p>
          )}
          {/* A button, like every other row in this rail. These were <div>s: the
              panel told a dispenser a repeat was due and then gave them no way
              to act on it, so the only route to the work was to go and find the
              patient by hand. Clicking now loads the line into the form, where
              the checking pharmacist's initials are captured, which is why the
              old shortcut button could never have worked. */}
          {data?.reminders.map((row, i) => (
            <button
              key={`${row.patient_id}-${i}`}
              className={`wl-row${row.overdue ? " wl-band-1" : ""}`}
              onClick={() => onPickRepeat?.(row)}
              title={`Open ${row.product} for ${row.patient}`}
            >
              <span className="wl-row-top">
                <span className="wl-patient">{row.patient}</span>
                {/* What this collection is worth. A call sheet without money
                    cannot be worked in the order that pays, and a
                    short-staffed morning is exactly when that order matters. */}
                <span className="wl-qty">
                  <RepeatValue value={row.value} size="chip" />
                  {" "}{row.repeats_left} left
                </span>
              </span>
              <span className="wl-row-mid">{row.product}</span>
              <span className="wl-row-foot">
                {/* Named with the same word the queue uses. A panel headed "Due"
                    and a tag reading "repeat" are the same thing said twice in
                    two vocabularies; one word, used everywhere, is how somebody
                    learns the screen once. */}
                <span className="wl-tag wl-tag-repeat"
                      title={row.value_remaining
                        ? `${row.repeats_left} repeat(s) left, worth `
                          + row.value_remaining.toFixed(2)
                          + " if this patient keeps coming back"
                        : "A repeat"}>
                  repeat
                </span>
                {row.phone
                  ? (
                    // The row opens the work; the number rings the patient.
                    // Two destinations in one row, so the call must not also
                    // navigate.
                    <a href={`tel:${row.phone}`} className="wl-call"
                       onClick={(e) => e.stopPropagation()}><Phone size={11} weight="fill" /> {row.call}</a>
                  )
                  : <span className="wl-wait">no number on file</span>}
                <span className={row.overdue ? "wl-tag" : "wl-wait"}>
                  {row.overdue ? `${Math.abs(row.days)}d overdue` : `in ${row.days}d`}
                </span>
              </span>
            </button>
          ))}
        </div>
      )}
    </aside>
  );
}
