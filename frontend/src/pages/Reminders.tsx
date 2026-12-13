import { FormEvent, useEffect, useState } from "react";
import { useToast } from "../components/Toast";
import ModalClose from "../components/ModalClose";
import RowLink, { RowActions } from "../components/RowLink";
import { api, fmtDateTime, errorText, prefetchRoute } from "../api";
import { usePatientSearch } from "../hooks/usePatientSearch";
import { Message, Patient } from "../types";
import Pagination, { Paged } from "../components/Pagination";
import Select from "../components/Select";
import { ArrowsClockwise, ChatCircleText, EnvelopeSimple, PaperPlaneTilt,
         Plus, WhatsappLogo } from "@phosphor-icons/react";
import BusyButton from "../components/BusyButton";
import { EntityLink } from "../components/Filters";
import { Refreshable, TableSkeleton } from "../components/Skeleton";
import { TabStrip } from "../components/PageTabs";
import Person from "../components/Person";
import PageHead from "../components/PageHead";
import Th from "../components/Th";
import { useRowPicker } from "../hooks/useRowPicker";
import Proportions from "../components/Proportions";
import { BulkOnce } from "../components/BulkAction";
import PickPatients, { PickedPatient } from "../components/PickPatients";

/** The columns, and how much each of them holds.
 *
 *  The message is what anybody reads this screen for, so it gets the room; the channel is one word.
 *
 *  ONE LIST, READ BY BOTH THE GHOST AND THE TABLE. These figures were here
 *  already and only the placeholder could see them, so it was drawn in this
 *  shape and the table beside it divided itself into equal columns — the
 *  shape change a reader sees as the screen settling. The leading figure is
 *  the column of ticks, which is a column whether or not it has a heading,
 *  and which nothing was counting.
 */
/** The three ways this pharmacy reaches a patient, in the order they are
 *  reached for. WhatsApp is first because it is what Zimbabwe actually
 *  uses, and the production queue already carries 134 of them. */
const CHANNELS = [
  { value: "whatsapp", label: "WhatsApp", icon: WhatsappLogo },
  { value: "sms", label: "SMS", icon: ChatCircleText },
  { value: "email", label: "Email", icon: EnvelopeSimple },
];

const COLUMNS = ["4rem", "18ch", "10ch", "8ch", "26ch", "10ch", "12ch"];

export default function Reminders() {
  const [messages, setMessages] = useState<Message[]>([]);
  const [meta, setMeta] = useState<Paged<Message> | null>(null);
  const [page, setPage] = useState(1);
  const [typeFilter, setTypeFilter] = useState("");
  const [showCompose, setShowCompose] = useState(false);
  // One hook for all seven screens that look a patient up by name: it
  // catches the failure and drops answers that arrive out of order.
  const { q: patientQ, setQ: setPatientQ, hits: patients,
          failed: patientsFailed, clear: clearPatients } = usePatientSearch();
  /** MANY PATIENTS, NOT ONE. The question this screen is opened with is
   *  "everybody whose repeat is due", so the compose box holds a list and
   *  the single-name search became a door to the patient list proper. */
  const [chosen, setChosen] = useState<PickedPatient[]>([]);
  const [picking, setPicking] = useState(false);
  /** AND MANY CHANNELS. A message row carries one channel, so choosing
   *  two makes two messages - which is what a pharmacy means by "text her
   *  and email her", and is the only way the delivery of each can be
   *  reported separately. */
  const [channels, setChannels] = useState<string[]>(["sms"]);
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);

  function load() {
    api.get<Paged<Message>>(
      `/api/messages/paged?message_type=${typeFilter}&page=${page}&per_page=25`)
      .then((res) => {
        setMessages(res.items);
        setMeta(res);
        if (res.page !== page) setPage(res.page);
      })
      .catch((e) => toast.error(errorText(e)))
      .finally(() => setLoading(false));
  }

  useEffect(load, [typeFilter, page]);

  // Changing the filter changes the set, so the page number no longer means
  // anything — page 40 of the birthdays is not page 40 of everything.
  useEffect(() => { setPage(1); }, [typeFilter]);

  async function runJobs() {
    setBusy(true);
    try {
      const res = await api.post<any>("/api/messages/run-jobs");
      toast.ok(`${res.repeat_reminders_queued + res.birthday_messages_queued} queued, ${res.messages_sent} sent`);
      load();
    } catch (e: any) {
      toast.error(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  async function send(e: FormEvent) {
    e.preventDefault();
    if (!chosen.length || !channels.length) return;
    setBusy(true);
    try {
      // ONE MESSAGE PER PATIENT PER CHANNEL, and each is its own row, so
      // a text that arrives and an email that bounces are two outcomes
      // rather than one averaged verdict.
      const made = await Promise.allSettled(
        chosen.flatMap((p) => channels.map((ch) =>
          api.post("/api/messages", {
            patient_id: p.id, channel: ch, subject, body,
            message_type: "custom",
          }))));
      const failed = made.filter((r) => r.status === "rejected").length;
      if (failed) {
        toast.error(`${made.length - failed} queued, ${failed} could not be`);
      } else {
        toast.ok(`${made.length} message${made.length === 1 ? "" : "s"} queued`);
      }
      setShowCompose(false);
      setChosen([]); setSubject(""); setBody("");
      load();
    } catch (err: any) {
      toast.error(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  /** Send, or send again, whatever is ticked in the table. */
  async function deliver(rows: Message[]) {
    const res = await api.post<{ asked: number; sent: number; failed: number;
                                 reasons: { said: string; count: number }[] }>(
      "/api/messages/deliver", { ids: rows.map((r) => r.id) });
    // THE REASON, NOT JUST THE TALLY. A message can be marked sent on an
    // estate with no gateway configured, and "12 sent" reads identically
    // to twelve texts arriving. Where the delivery said anything about
    // itself, that is what the counter is told.
    const said = res.reasons.map((r) => r.said).filter(Boolean)[0];
    const how = said ? ` - ${said}` : "";
    load();
    return res.failed
      ? `${res.sent} sent, ${res.failed} failed${how}`
      : `${res.sent} sent${how}`;
  }

  const badge = (s: string) => (s === "sent" ? "ok" : s === "failed" ? "danger" : "warn");

  /* Ticks, the bar and the export. The rows passed are the ones ON
     SCREEN, so a filter or a page turn drops the ticks for anything
     that left; see hooks/useRowPicker.tsx. */
  /* THE BUTTON SAYS WHAT WILL HAPPEN TO WHAT IS TICKED.
     A message that has never gone is SENT; one that has is sent AGAIN,
     and saying "Send" over a row that already went would hide that a
     second text is about to reach the same patient. Where the ticks are
     mixed the word is "Send again" for the lot, because that is the
     stronger claim and the one that is true of some of them.

     "Due" is the state, not the verb: it is what the rows ARE, so it is
     said in the count beside the button rather than printed on it. */
  const pick = useRowPicker(messages ?? [], (m) => m.id, {
    noun: "message",
    actions: (rows, { clear }) => {
      const gone = rows.filter((r) => r.status === "sent").length;
      const due = rows.length - gone;
      return (
        <>
          {due > 0 && gone > 0 && (
            <span className="bulk-note">{due} due, {gone} already sent</span>
          )}
          {due > 0 && gone === 0 && (
            <span className="bulk-note">{due} due</span>
          )}
          {/* BulkOnce, not BulkAction: this is ONE request for the whole
              selection, so a hundred ticked messages are a hundred rows
              in one call rather than a hundred calls. */}
          <BulkOnce rows={rows} label={gone === 0 ? "Send" : "Send again"}
                    icon={<PaperPlaneTilt size={13} weight="bold" />}
                    run={async (chosenRows) => {
                      const said = await deliver(chosenRows);
                      clear();
                      return said;
                    }} />
        </>
      );
    },
  });
  return (
    <>
      <PageHead
        title="Patient Adherence"
        hint="SMS and email for repeat prescriptions, birthdays and free-type messages"
        /* The glyph was a literal in the label. It is an icon now, and it turns
           while the jobs are actually running. */
        also={
          <BusyButton className="btn secondary" onClick={runJobs}
                      icon={ArrowsClockwise} busyLabel="Running…">
            Run reminder jobs now
          </BusyButton>
        }
        primary={
          <button className="btn primary" onClick={() => setShowCompose(true)}>
            <Plus size={14} weight="bold" /> Compose message
          </button>
        }
      />

      <TabStrip>
        {[["", "All"], ["repeat", "Repeat reminders"], ["birthday", "Birthdays"], ["custom", "Free-type"]].map(([v, l]) => (
          <button key={v} className={typeFilter === v ? "active" : ""} onClick={() => setTypeFilter(v)}>{l}</button>
        ))}
      </TabStrip>

      <div className="card">
        <Refreshable
          loading={loading}
          hasData={messages.length > 0}
          skeleton={<TableSkeleton cols={COLUMNS.length}
            headers={["", "Patient", "Type", "Channel", "Message", "Status",
                      "When"]}
            widths={COLUMNS} />}
        >
        <table>
          <Proportions widths={COLUMNS} />
          <thead><tr>
              {pick.head}<Th>Patient</Th><Th>Type</Th><Th>Channel</Th><Th>Message</Th><Th>Status</Th><Th>When</Th></tr></thead>
          <tbody>
            {messages.map((m) => (
              <RowLink key={m.id} to={`/messages/${m.id}`}
                       prefetch={prefetchRoute}>
                {pick.cell(m)}
                <td><EntityLink kind="patient" id={m.patient_id}>
                  <Person className="strong"
                          name={m.patient ? `${m.patient.first_name} ${m.patient.last_name}` : ""}
                          absent={`Patient ${m.patient_id}`} />
                </EntityLink></td>
                <td><span className="badge muted">{m.message_type.replace("_", " ")}</span></td>
                <td>{m.channel.toUpperCase()}</td>
                {/* The whole text of an SMS wants 871px and there is not
                    871px. Cut at the cell edge it stopped mid-word, which
                    reads as a broken screen rather than as a long message.
                    Two lines, visibly shortened, and the whole of it on
                    hover. */}
                <td className="msg-cell">
                  <div className="clamp-2"
                       title={`${m.subject ? m.subject + ". " : ""}${m.body}`}>
                    {m.subject && <b>{m.subject}. </b>}{m.body}
                  </div>
                </td>
                <td>
                  <span className={`badge ${badge(m.status)}`}>{m.status}</span>
                  {m.detail && <div className="muted small">{m.detail}</div>}
                </td>
                <td className="muted">{fmtDateTime(m.sent_at ?? m.scheduled_for)}</td>
              </RowLink>
            ))}
          </tbody>
              {pick.bar}
      </table>
        {meta && <Pagination meta={meta} onPage={setPage} noun="reminders" />}
        </Refreshable>
        {!loading && messages.length === 0 && (
          <div className="empty">No messages yet, run the reminder jobs or compose one.</div>
        )}
      </div>

      {showCompose && (
        <div className="modal-backdrop" onClick={() => setShowCompose(false)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <ModalClose onClose={() => setShowCompose(false)} />
            <h2>Compose message</h2>
            <form onSubmit={send} className="compose">
              {/* ONE COLUMN, ONE RHYTHM. Every row is a label over its
                  control at the same width, so the eye runs straight down
                  the left edge instead of hunting for where each field
                  begins. The two that belong together - who, and how -
                  sit at the top, because they decide how many messages
                  this becomes. */}
              <div className="field">
                <label>Patients</label>
                <button type="button" className="compose-door"
                        onClick={() => setPicking(true)}>
                  {chosen.length === 0 ? (
                    <span className="muted">Choose patients…</span>
                  ) : (
                    <span className="compose-who">
                      <b>{chosen.length.toLocaleString()}</b>{" "}
                      {chosen.length === 1 ? "patient" : "patients"}
                      <span className="muted compose-names">
                        {chosen.slice(0, 3)
                          .map((x) => `${x.first_name} ${x.last_name}`.trim())
                          .join(", ")}
                        {chosen.length > 3
                          ? ` and ${chosen.length - 3} more` : ""}
                      </span>
                    </span>
                  )}
                  <span className="compose-door-go">Change</span>
                </button>
                {/* THE ONES IT CANNOT REACH, SAID BEFORE SENDING rather
                    than discovered as failures afterwards. */}
                {chosen.some((x) => !x.phone && !x.email) && (
                  <p data-said className="hint is-warn">
                    {chosen.filter((x) => !x.phone && !x.email).length} of
                    these have no phone or email on file and cannot be
                    reached.
                  </p>
                )}
              </div>

              <div className="field">
                <label>Channels</label>
                {/* CHIPS, AND MORE THAN ONE. A pharmacy saying "text her
                    and email her" is two messages, so the control is a
                    set rather than a dropdown - and each chip colours
                    when it is on, so what is selected is legible without
                    opening anything. */}
                <div className="chip-set" role="group"
                     aria-label="How to send it">
                  {CHANNELS.map((c) => {
                    const on = channels.includes(c.value);
                    return (
                      <button key={c.value} type="button" aria-pressed={on}
                              className={`chip chip--${c.value}${on ? " on" : ""}`}
                              onClick={() => setChannels((was) => on
                                ? was.filter((x) => x !== c.value)
                                : [...was, c.value])}>
                        <c.icon size={14} weight={on ? "fill" : "regular"} />
                        {c.label}
                      </button>
                    );
                  })}
                  <button type="button"
                          className="btn ghost small chip-set-all"
                          onClick={() => setChannels(
                            channels.length === CHANNELS.length
                              ? ["sms"] : CHANNELS.map((c) => c.value))}>
                    {channels.length === CHANNELS.length ? "Just SMS" : "All three"}
                  </button>
                </div>
                {channels.length === 0 && (
                  <p data-said className="hint is-warn">
                    Pick at least one way to send it.
                  </p>
                )}
              </div>

              {channels.includes("email") && (
                <div className="field">
                  <label>Subject</label>
                  <input value={subject}
                         onChange={(e) => setSubject(e.target.value)} />
                </div>
              )}

              <div className="field">
                <label>Message</label>
                <textarea rows={5} value={body}
                          onChange={(e) => setBody(e.target.value)} required />
              </div>

              {/* WHAT PRESSING IT WILL ACTUALLY DO, in figures, because
                  patients times channels is not a sum anybody should be
                  asked to do in their head before sending. */}
              <div className="modal-actions compose-actions">
                <span className="compose-sum">
                  {chosen.length > 0 && channels.length > 0 ? (
                    <>
                      <b>{(chosen.length * channels.length).toLocaleString()}</b>{" "}
                      message{chosen.length * channels.length === 1 ? "" : "s"}
                      {channels.length > 1
                        ? ` — ${chosen.length} × ${channels.length} channels`
                        : ""}
                    </>
                  ) : <span className="muted">Nothing to send yet</span>}
                </span>
                <button type="button" className="btn ghost"
                        onClick={() => setShowCompose(false)}>Cancel</button>
                <button type="submit" className="btn primary"
                        disabled={!chosen.length || !channels.length || busy}>
                  {busy ? "Queueing…" : "Send now"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
      {/* THE DOOR'S OTHER SIDE. Above the compose modal, because it was
          opened from it and Cancel must put you back where you were with
          nothing changed. */}
      {picking && (
        <PickPatients
          already={chosen}
          onCancel={() => setPicking(false)}
          onDone={(who) => { setChosen(who); setPicking(false); }} />
      )}
    </>
  );
}
