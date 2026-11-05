import { FormEvent, useEffect, useState } from "react";
import { Figure } from "../components/Skeleton";
import RecordPage from "../components/RecordPage";
import { Link, useParams } from "react-router-dom";
import { api, errorText, fmtDateTime } from "../api";
import DraftEditor from "../components/DraftEditor";
import { EntityLink } from "../components/Filters";
import { Highlights, Path } from "../components/record";
import { Ticket, User } from "../types";
import Checkbox from "../components/Checkbox";
import Select from "../components/Select";
import ClaudeIcon from "../components/ClaudeIcon";
import AiPhase from "../components/AiPhase";
import { useAiDraft } from "../hooks/useAiStream";
import { ArrowLeft } from "@phosphor-icons/react";
import { useRowWork } from "../hooks/useRowWork";

const PRIORITIES: [string, string][] = [
  ["low", "Low"], ["normal", "Normal"], ["high", "High"], ["urgent", "Urgent"],
];
const PATH_STAGES = [
  { key: "open", label: "Open" },
  { key: "pending", label: "Pending" },
  { key: "resolved", label: "Resolved" },
  { key: "closed", label: "Closed" },
];

function slaBadge(t: Ticket) {
  if (!t.due_at) return <span className="badge muted">No SLA</span>;
  if (t.first_response_at) return <span className="badge ok">Responded</span>;
  const late = new Date(t.due_at).getTime() < Date.now();
  return late
    ? <span className="badge danger">SLA breached</span>
    : <span className="badge warn">due {fmtDateTime(t.due_at)}</span>;
}

export default function CaseDetail() {
  const { id } = useParams();
  const work = useRowWork();
  const [ticket, setTicket] = useState<Ticket | null>(null);
  const [users, setUsers] = useState<User[]>([]);
  const [reply, setReply] = useState("");
  const [internal, setInternal] = useState(false);
  const [error, setError] = useState("");

  function load() {
    api.get<Ticket>(`/api/helpdesk/tickets/${id}`).then(setTicket).catch((e) => setError(e.message));
  }
  useEffect(() => {
    load();
    // Said in this page's own error banner, which is how it reports
    // everything else. An assignment box that is silently empty reads as a
    // feature that does not work.
    api.get<User[]>("/api/auth/roster").then(setUsers)
      .catch((e) => setError(errorText(e, "The list of colleagues could not be loaded.")));
  }, [id]);

  async function patch(body: any) {
    const updated = await work.run(Number(id), "Updating the case…",
      () => api.put<Ticket>(`/api/helpdesk/tickets/${id}`, body),
      { failed: "That case was not changed." });
    if (updated) setTicket(updated);
  }

  async function sendReply(e: FormEvent) {
    e.preventDefault();
    if (!reply.trim()) return;
    // The box empties on the keystroke and the words come back if it fails,
    // rather than sitting there looking unsent while the request is out.
    const body = reply;
    const note = internal;
    setReply("");
    const sent = await work.run(Number(id), "Sending your reply…",
      () => api.post<Ticket>(`/api/helpdesk/tickets/${id}/messages`,
                             { body, internal_note: note, from_customer: false }),
      { failed: "That reply was not sent. Nothing was recorded." });
    if (sent) setTicket(sent); else setReply(body);
  }

  /* The draft lands in the box as it is written, so the staff member can start
     reading, and start disagreeing, before it has finished. */
  const ai = useAiDraft(setReply);
  const draftReply = () => ai.draft(`/api/ai/ticket-reply/${id}/stream`, undefined);

  if (error)
    return (
      <div className="page">
        {/* A page that could not load says so in place. A toast over a
            blank screen tells nobody what they were looking at. */}
        <div className="alert error">{error}</div>
        <p data-said className="muted pad">
          Nothing was loaded for this record. Check the connection and try again.
        </p>
      </div>
    );
  /* A `DetailSkeleton` used to replace the whole case with two grey cards
   * while it loaded, and with it went the trail, the word Case, the Case
   * number, Opened and Account labels, the four chevrons Open, Pending,
   * Resolved and Closed, the five figure labels, the three field labels and
   * the Conversation heading with its reply box. A help desk case has the
   * same anatomy every time and none of it comes back from the server, so it
   * is all drawn at once and only the case's own words wait. */

  return (
    <RecordPage
      loading={!ticket}
      trail={[{ label: "Dashboard", to: "/" },
              { label: "Help desk", to: "/helpdesk" },
              { label: ticket ? ticket.ticket_number : "Opening the case" }]}
      eyebrow="Case"
      title={ticket ? ticket.subject : null}
      meta={[
        // TWO THAT ARE FINISHED, AND SAY SO WHEN ASKED.
        // A case number is issued by the register and quoted back by the
        // customer; an opened time is when something happened. Neither is a
        // mistake somebody can correct, and leaving them looking like every
        // other value — editable until you try — is worse than saying it.
        { label: "Case number", value: ticket?.ticket_number ?? "", mono: true,
          edit: ticket && {
            label: "Case number", current: ticket.ticket_number,
            refuse: "The case number is issued when the case is opened and is "
                    + "quoted back by the customer, so it cannot change.",
          } || undefined },
        { label: "Opened", value: ticket ? fmtDateTime(ticket.created_at) : "",
          edit: ticket && {
            label: "Opened", current: ticket.created_at,
            refuse: "This is when the case was opened. It is a record of "
                    + "something that happened rather than a detail about it.",
          } || undefined },
        { label: "Account",
          value: !ticket ? ""
            : ticket.company
            ? <EntityLink to={`/accounts/${ticket.company.id}`}>
                {ticket.company.name}
              </EntityLink>
            : <span className="muted">None</span> },
      ]}
    >

      <div className="card record-hero">
        {/* The four stages are what a case can be, not what this one is, so
            the chevrons are there from the first frame with nothing lit. */}
        <Path stages={PATH_STAGES} current={ticket?.status ?? ""}
              onPick={ticket ? (s) => patch({ status: s }) : undefined} />
        <Highlights items={!ticket ? [
          { label: "Priority", value: <Figure ready={false} w="7ch">{null}</Figure> },
          { label: "Category", value: <Figure ready={false} w="12ch">{null}</Figure> },
          { label: "Assigned to", value: <Figure ready={false} w="16ch">{null}</Figure> },
          { label: "Replies", value: <Figure ready={false} w="3ch">{null}</Figure> },
          { label: "CSAT", value: <Figure ready={false} w="4ch">{null}</Figure> },
        ] : [
          { label: "Priority", value: ticket.priority, hint: slaBadge(ticket) },
          { label: "Category", value: ticket.category.replace(/_/g, " "), hint: ticket.channel || "none" },
          { label: "Assigned to", value: ticket.assigned_to?.full_name ?? "Unassigned",
            hint: ticket.assigned_to?.role ?? "route with an automation rule" },
          { label: "Replies", value: String(ticket.messages.length),
            hint: ticket.first_response_at ? `first reply ${fmtDateTime(ticket.first_response_at)}` : "No reply yet" },
          { label: "CSAT", value: ticket.satisfaction ? `${ticket.satisfaction}/5` : "none",
            hint: "customer rating" },
        ]} />
        <div className="form-row" style={{ marginTop: 14 }}>
          <div className="field">
            <label>Priority</label>
            <Select
              value={String(ticket?.priority ?? "")}
              disabled={!ticket}
              onChange={(__value) => patch({ priority: __value })}
              options={[...PRIORITIES.map(([v, l]) => ({ value: String(v), label: l }))]}
            />
          </div>
          <div className="field">
            <label>Assigned to</label>
            <Select
              value={ticket?.assigned_to ? String(ticket.assigned_to.id) : ""}
              disabled={!ticket}
              onChange={(__value) => patch({ assigned_to_id: __value ? Number(__value) : null })}
              options={[{ value: "", label: "Unassigned" }, ...users.map((u) => ({ value: String(u.id), label: u.full_name }))]}
            />
          </div>
          {(ticket?.status === "resolved" || ticket?.status === "closed") && (
            <div className="field">
              <label>Customer satisfaction</label>
              <Select
                value={String(ticket.satisfaction)}
                onChange={(__value) => patch({ satisfaction: Number(__value) })}
                options={[{ value: "", label: "Rate CSAT…" }, ...[1, 2, 3, 4, 5].map((n) => ({ value: String(n), label: `${n} / 5` }))]}
              />
            </div>
          )}
        </div>
      </div>

      <div className="card">
        <h3>Conversation</h3>
        <div className="thread">
          {/* "No messages yet" is a claim about a conversation, and it waits
              until the conversation has actually been read. */}
          {!ticket ? (
            <div className="msg staff">
              <Figure ready={false} w="34ch">{null}</Figure>
            </div>
          ) : ticket.messages.map((m) => (
            <div key={m.id} className={`msg ${m.internal_note ? "note" : m.from_customer ? "customer" : "staff"}`}>
              <div className="who">
                {m.internal_note ? "Internal note" : m.from_customer ? "Customer" : m.author?.full_name ?? "Staff"}
                {" · "}{fmtDateTime(m.created_at)}
              </div>
              {m.body}
            </div>
          ))}
          {ticket?.messages.length === 0 && <div className="empty">No messages yet</div>}
        </div>

        <form onSubmit={sendReply}>
          <div className="field">
            <label>Reply</label>
            <DraftEditor rows={4} value={reply} onChange={setReply}
                  audience="the customer" placeholder="Type your response to the customer…" />
          </div>
          <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
            {/* Stops rather than sits disabled: a draft that is going the wrong
                way should be interruptible, not waited out. */}
            {ai.streaming && <AiPhase phase={ai.phase} />}
            <button type="button" className="secondary"
                    onClick={ai.streaming ? ai.stop : draftReply}>
              {ai.streaming ? "Stop" : <><ClaudeIcon size={14} /> Draft reply</>}
            </button>
            <Checkbox checked={internal} onChange={setInternal}>Internal note (not sent to customer)</Checkbox>
            <button type="submit" disabled={!reply.trim() || !ticket}>Send</button>
          </div>
        </form>
      </div>
    </RecordPage>
  );
}
