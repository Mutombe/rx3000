import { FormEvent, useEffect, useState } from "react";
import { useToast } from "../components/Toast";
import ModalClose from "../components/ModalClose";
import RowLink, { RowActions } from "../components/RowLink";
import { api, fmtDateTime, errorText, prefetchRoute } from "../api";
import { usePatientSearch } from "../hooks/usePatientSearch";
import { Message, Patient } from "../types";
import Pagination, { Paged } from "../components/Pagination";
import Select from "../components/Select";
import { ArrowsClockwise, Plus } from "@phosphor-icons/react";
import BusyButton from "../components/BusyButton";
import { EntityLink } from "../components/Filters";
import { Refreshable, TableSkeleton } from "../components/Skeleton";
import { TabStrip } from "../components/PageTabs";
import Person from "../components/Person";
import PageHead from "../components/PageHead";
import Th from "../components/Th";
import { useRowPicker } from "../hooks/useRowPicker";
import Proportions from "../components/Proportions";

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
  const [patient, setPatient] = useState<Patient | null>(null);
  const [channel, setChannel] = useState("sms");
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
    if (!patient) return;
    setBusy(true);
    try {
      await api.post("/api/messages", {
        patient_id: patient.id, channel, subject, body, message_type: "custom",
      });
      setShowCompose(false);
      setPatient(null); setSubject(""); setBody("");
      load();
    } catch (err: any) {
      toast.error(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  const badge = (s: string) => (s === "sent" ? "ok" : s === "failed" ? "danger" : "warn");

  /* Ticks, the bar and the export. The rows passed are the ones ON
     SCREEN, so a filter or a page turn drops the ticks for anything
     that left; see hooks/useRowPicker.tsx. */
  const pick = useRowPicker(messages ?? [], (m) => m.id, { noun: "message" });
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
          skeleton={<TableSkeleton cols={COLUMNS.length} rowHeight={49}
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
                  {m.detail && <div className="muted" style={{ fontSize: 11 }}>{m.detail}</div>}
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
            <form onSubmit={send}>
              <div className="field">
                <label>Patient</label>
                {patient ? (
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                    <b>{patient.first_name} {patient.last_name}</b>
                    <button type="button" className="ghost small" onClick={() => setPatient(null)}>Change</button>
                  </div>
                ) : (
                  <>
                    <input type="search" placeholder="Search patient…" value={patientQ} onChange={(e) => setPatientQ(e.target.value)} />
                    {patients.map((p) => (
                      <div key={p.id} className="product-pick" onClick={() => { setPatient(p); clearPatients(); setPatientQ(""); }}>
                        <span>{p.last_name}, {p.first_name}</span>
                        <span className="muted">{p.phone || p.email || "no contact"}</span>
                      </div>
                    ))}
                    {patientsFailed && (
                      <p className="hint is-warn">
                        That lookup could not be run, so this says nothing about
                        whether they are on file. Type the name again.
                      </p>
                    )}
                  </>
                )}
              </div>
              <div className="form-row">
                <div className="field">
                  <label>Channel</label>
                  <Select
                    value={String(channel ?? "")}
                    onChange={(__value) => setChannel(__value)}
                    options={[{ value: "sms", label: "SMS" }, { value: "email", label: "Email" }]}
                  />
                </div>
                {channel === "email" && (
                  <div className="field"><label>Subject</label><input value={subject} onChange={(e) => setSubject(e.target.value)} /></div>
                )}
              </div>
              <div className="field">
                <label>Message</label>
                <textarea rows={4} value={body} onChange={(e) => setBody(e.target.value)} required />
              </div>
              <div className="modal-actions">
                <button type="button" className="secondary" onClick={() => setShowCompose(false)}>Cancel</button>
                <button type="submit" disabled={!patient || busy}>{busy ? "Sending…" : "Send now"}</button>
              </div>
            </form>
          </div>
        </div>
      )}
    </>
  );
}
