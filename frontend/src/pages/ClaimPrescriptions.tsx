/** The paper behind each claim: photographed, filed against it, sent on.
 *
 *  A prescription comes into the pharmacy on paper and goes into a box. The
 *  claim built from it is with the funder in two seconds; the page the doctor
 *  wrote on is filed by nothing anybody can search. When a funder holds a
 *  claim back eighteen months later and asks to see the script, the pharmacy
 *  is turning over boxes for a page it cannot prove it ever had.
 *
 *  So this screen is a list of claims with the amount of paper filed against
 *  each, and one press to put more there. The switch is told at the same
 *  moment, where the switch takes documents at all — NH263 do, and they
 *  reverse an undocumented claim after an hour.
 *
 *  THE LIST LEADS WITH WHAT IS MISSING. "Only the ones with nothing attached"
 *  is the pile that loses an argument with a funder, and it is the reason
 *  anybody opens this screen rather than a patient's record.
 */
import { useCallback, useEffect, useState } from "react";
import { ArrowClockwise, ArrowSquareOut, Check, FileArrowUp, LinkSimple,
  Paperclip, Warning, X } from "@phosphor-icons/react";

import { api, errorText, fmtDateTime } from "../api";
import { EntityLink } from "../components/Filters";
import FileDrop from "../components/FileDrop";
import PageHead from "../components/PageHead";
import PageTabs, { usePageTabs } from "../components/PageTabs";
import Person from "../components/Person";
import Select from "../components/Select";
import { TableSkeleton } from "../components/Skeleton";
import Th from "../components/Th";
import BusyButton from "../components/BusyButton";
import { useToast } from "../components/Toast";

type Row = {
  claim_id: number;
  claim_number: string;
  at: string;
  patient: string;
  patient_id: number | null;
  member_number: string;
  scheme: string;
  sale_number: string;
  status: string;
  documents: number;
  upload_state: string;
  upload_said: string;
};

type Tab = "claims" | "history";

const TABS = [
  { key: "claims" as Tab, label: "Claims",
    hint: "What is filed against each claim, and what is missing" },
  /* THE LINKING HISTORY. A per-claim list answers "what is on this claim";
     this answers "what did we attach on Tuesday", which is the question
     asked when a batch comes back queried. */
  { key: "history" as Tab, label: "Linking history",
    hint: "What was filed against what, by whom, and whether it was sent" },
];

type Link = {
  id: number;
  claim_id: number;
  claim_number: string;
  document_id: number;
  file_name: string;
  at: string;
  by: string;
  removed_at: string | null;
  removed_by: string;
  removed_reason: string;
  upload_state: string;
  upload_said: string;
  uploaded_at: string | null;
  /* Only on the history, where a row stands on its own and has to say who it
     is about without a claim beside it. */
  patient?: string;
  patient_id?: number | null;
  kind_said?: string;
};

type Document = {
  id: number;
  kind: string;
  kind_said: string;
  file_name: string;
  mime_type: string;
  bytes: number;
  sha256: string;
  note: string;
  at: string;
  by: string;
  prescription_id: number | null;
  patient_id: number | null;
  cannot_send: string;
  links?: Link[];
  link?: Link;
};

const WINDOWS: [string, string][] = [
  ["7", "The last week"], ["30", "The last month"],
  ["90", "The last three months"], ["365", "The last year"],
];

const KINDS: [string, string][] = [
  ["prescription", "The doctor's prescription"],
  ["authorisation", "An authorisation from the funder"],
  ["identity", "The member's card or identity"],
  ["other", "Something else"],
];

/** What the switch has done with an upload, in words rather than its own. */
const UPLOAD_WORDS: Record<string, string> = {
  uploaded: "The funder has it",
  waiting: "Queued, not sent yet",
  missed: "The hour ran out before it went",
  unsendable: "Cannot be sent in this format",
};

function sizeOf(bytes: number): string {
  if (!bytes) return "size not recorded";
  if (bytes < 1024) return `${bytes} bytes`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / 1048576).toFixed(1)} MB`;
}

export default function ClaimPrescriptions() {
  const toast = useToast();
  const [rows, setRows] = useState<Row[] | null>(null);
  const [failed, setFailed] = useState("");
  const [days, setDays] = useState("30");
  const [q, setQ] = useState("");
  const [bare, setBare] = useState(false);
  const [open, setOpen] = useState<Row | null>(null);
  const [tab, setTab] = usePageTabs<Tab>(TABS, "claims");
  const [links, setLinks] = useState<Link[] | null>(null);

  const load = useCallback(() => {
    setRows(null);
    const params = new URLSearchParams({
      days, limit: "200", ...(bare ? { only: "none" } : {}),
      ...(q.trim() ? { q: q.trim() } : {}),
    });
    api.get<{ rows: Row[] }>(`/api/claiming/to-link?${params}`)
      .then((r) => { setRows(r.rows); setFailed(""); })
      .catch((e) => {
        setRows([]);
        setFailed(errorText(e, "The claims could not be loaded."));
      });
  }, [days, bare, q]);

  const loadLinks = useCallback(() => {
    setLinks(null);
    api.get<{ rows: Link[] }>(`/api/claiming/document-links?days=${days}&limit=200`)
      .then((r) => { setLinks(r.rows); setFailed(""); })
      .catch((e) => {
        setLinks([]);
        setFailed(errorText(e, "The linking history could not be read."));
      });
  }, [days]);

  useEffect(() => { if (tab === "claims") load(); }, [tab, load]);
  useEffect(() => { if (tab === "history") loadLinks(); }, [tab, loadLinks]);

  const withNothing = (rows || []).filter((r) => !r.documents).length;

  return (
    <div className="page">
      <PageHead
        title="Prescriptions on claims"
        sub={"The paper each claim was built from, kept where the claim is. "
          + "Photograph it once and file it against every claim raised off it."}
        count={tab === "history"
          ? (links ? links.length : undefined)
          : (rows ? rows.length : undefined)}
      />

      <PageTabs tabs={TABS} tab={tab} setTab={setTab} />

      {tab === "history" && (
        <div className="card">
          <div className="filter-bar">
            <span className="filter-dim">
              <Select value={days} onChange={setDays} ariaLabel="Period"
                      options={WINDOWS.map(([v, l]) => ({ value: v, label: l }))} />
            </span>
            <button className="btn small ghost" onClick={loadLinks}>
              <ArrowClockwise size={14} /> Refresh
            </button>
          </div>

          {failed && <div className="alert error">{failed}</div>}

          {links === null && (
            <TableSkeleton cols={4} rowHeight={58}
              headers={["When", "Document", "Claim", "What happened to it"]}
              widths={["14ch", "22ch", "18ch", "30ch"]}
              secondLine={[1, 2, 3]} />
          )}

          {links !== null && links.length === 0 && (
            <div className="empty">
              <b>Nothing has been filed against a claim in this period.</b>
              <p>
                Every link made from this screen is kept here with who made
                it, so "who attached the prescription, and when" has an answer
                a year later.
              </p>
            </div>
          )}

          {links !== null && links.length > 0 && (
            <div className="dt-scroll">
              <table className="dt">
                <thead>
                  <tr>
                    <Th>When</Th><Th>Document</Th><Th>Claim</Th>
                    <Th>What happened to it</Th>
                  </tr>
                </thead>
                <tbody>
                  {links.map((l) => (
                    <tr key={l.id} className={l.removed_at ? "row-warn" : ""}>
                      <td>
                        {fmtDateTime(l.at)}
                        <div className="muted small">
                          {l.by || "Who filed it was not recorded"}
                        </div>
                      </td>
                      <td>
                        <a href={`/api/claiming/documents/${l.document_id}/file`}
                           target="_blank" rel="noreferrer">
                          {l.file_name || `Document ${l.document_id}`}
                        </a>
                        <div className="muted small">
                          {l.kind_said || "What it is was not recorded"}
                        </div>
                      </td>
                      <td className="mono">
                        <EntityLink kind="claim" id={l.claim_id}>
                          {l.claim_number || `Claim ${l.claim_id}`}
                        </EntityLink>
                        <div className="muted small">
                          <Person name={l.patient || ""}
                                  absent="No patient on the claim" />
                        </div>
                      </td>
                      <td>
                        {l.removed_at ? (
                          <span className="neg">
                            Taken off {fmtDateTime(l.removed_at)}
                            {l.removed_by ? ` by ${l.removed_by}` : ""}
                          </span>
                        ) : l.upload_state === "uploaded" ? (
                          <span className="ok">
                            <Check size={13} weight="bold" /> The funder has it
                          </span>
                        ) : l.upload_state ? (
                          <span className="warn">
                            {UPLOAD_WORDS[l.upload_state] || l.upload_state}
                          </span>
                        ) : (
                          <span>Filed here only</span>
                        )}
                        <div className="muted small">
                          {l.removed_at
                            ? (l.removed_reason || "No reason was recorded")
                            : (l.upload_said
                              || "This claim went to no switch that takes documents")}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {tab === "claims" && (
        <div className="card">
          <div className="filter-bar">
            <input type="search" className="filter-search"
                   placeholder="Claim number, member number, patient or sale…"
                   value={q} onChange={(e) => setQ(e.target.value)} />
            <span className="filter-dim">
              <Select value={days} onChange={setDays} ariaLabel="Period"
                      options={WINDOWS.map(([v, l]) => ({ value: v, label: l }))} />
            </span>
            <button className={`btn small ${bare ? "" : "ghost"}`}
                    onClick={() => setBare(!bare)}>
              Only the ones with nothing attached
            </button>
            <button className="btn small ghost" onClick={load}>
              <ArrowClockwise size={14} /> Refresh
            </button>
          </div>

          {failed && <div className="alert error">{failed}</div>}

          {rows !== null && rows.length > 0 && !bare && withNothing > 0 && (
            <p className="muted small cp-note">
              {withNothing === 1
                ? "One of these claims has no paper behind it."
                : `${withNothing} of these claims have no paper behind them.`}
            </p>
          )}

          {rows === null && (
            <TableSkeleton cols={6} rowHeight={58}
              headers={["When", "Claim", "Patient", "Scheme", "Paper", ""]}
              widths={["13ch", "14ch", "18ch", "16ch", "18ch", "10ch"]}
              secondLine={[1, 2, 4]} />
          )}

          {rows !== null && rows.length === 0 && (
            <div className="empty">
              <b>No claims in this period.</b>
              <p>
                Claims appear here as they are captured. The paper behind one can
                be uploaded from the moment it exists — and the funder's own
                window for a supporting document is an hour, so the counter is
                where most of it should happen.
              </p>
            </div>
          )}

          {rows !== null && rows.length > 0 && (
            <div className="dt-scroll">
              <table className="dt">
                <thead>
                  <tr>
                    <Th>When</Th><Th>Claim</Th><Th>Patient</Th>
                    <Th>Scheme</Th><Th>Paper</Th><Th> </Th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r) => (
                    <tr key={r.claim_id} className={r.documents ? "" : "row-warn"}>
                      <td>
                        {fmtDateTime(r.at)}
                        <div className="muted small">
                          {r.sale_number || "No sale number"}
                        </div>
                      </td>
                      <td className="mono">
                        <EntityLink kind="claim" id={r.claim_id}>
                          {r.claim_number || `Claim ${r.claim_id}`}
                        </EntityLink>
                        <div className="muted small">{r.status || "Not recorded"}</div>
                      </td>
                      <td>
                        <EntityLink kind="patient" id={r.patient_id ?? 0}>
                          <Person name={r.patient} absent="No patient on the claim" />
                        </EntityLink>
                        <div className="muted small">
                          {r.member_number || "No member number on file"}
                        </div>
                      </td>
                      <td>{r.scheme || "The scheme was not recorded"}</td>
                      <td>
                        {r.documents ? (
                          <span className="cp-have">
                            <Paperclip size={13} weight="bold" />
                            {r.documents === 1
                              ? " One document" : ` ${r.documents} documents`}
                          </span>
                        ) : (
                          <span className="neg">
                            <Warning size={13} weight="bold" /> Nothing attached
                          </span>
                        )}
                        {r.upload_state && (
                          <div className="muted small">
                            {UPLOAD_WORDS[r.upload_state] || r.upload_state}
                          </div>
                        )}
                      </td>
                      <td className="right">
                        <button className="btn small"
                                onClick={() => setOpen(r)}>
                          View and link
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {open && (
        <ClaimPaper row={open} onClose={() => setOpen(null)}
                    onChanged={() => { load(); }}
                    say={(said: string) => toast.ok(said)} />
      )}
    </div>
  );
}

/** One claim's paper: what is on it, what else is on file, and a way to add. */
function ClaimPaper({ row, onClose, onChanged, say }: {
  row: Row;
  onClose: () => void;
  onChanged: () => void;
  say: (said: string) => void;
}) {
  const [documents, setDocuments] = useState<Document[] | null>(null);
  const [onFile, setOnFile] = useState<Document[]>([]);
  const [failed, setFailed] = useState("");
  const [file, setFile] = useState<File | null>(null);
  /* THE DROP ZONE KEEPS ITS OWN NAME AND SIZE, so after a successful upload
     it still showed the file that had just gone while the button beside it
     was disabled - the screen saying "a file is chosen" and "choose a file"
     at the same time. Remounting it is the whole reset. */
  const [slot, setSlot] = useState(0);
  const [kind, setKind] = useState("prescription");
  const [note, setNote] = useState("");

  const load = useCallback(() => {
    api.get<{ documents: Document[]; on_file: Document[] }>(
      `/api/claiming/claims/${row.claim_id}/documents`)
      .then((r) => { setDocuments(r.documents); setOnFile(r.on_file); })
      .catch((e) => {
        setDocuments([]);
        setFailed(errorText(e, "That claim's documents could not be read."));
      });
  }, [row.claim_id]);

  useEffect(() => { load(); }, [load]);

  /* What is on this claim now, as against what was taken off it again. Both
     are shown: "this was attached and then removed on Tuesday" is the answer
     somebody is looking for, and leaving it out would say there was never
     anything there. */
  const here = (documents || []).filter((d) => !d.link?.removed_at);
  const gone = (documents || []).filter((d) => d.link?.removed_at);
  const linked = new Set(here.map((d) => d.id));
  const spare = onFile.filter((d) => !linked.has(d.id));

  async function upload() {
    if (!file) {
      setFailed("Choose a photograph or a scan first.");
      return;
    }
    const form = new FormData();
    form.append("file", file);
    form.append("kind", kind);
    form.append("note", note);
    /* The claim is all this sends. Which script it was dispensed from and
       which patient it is about are both facts about the claim, and the
       server reads them off it rather than trusting a screen to agree. */
    form.append("claim_id", String(row.claim_id));
    try {
      const r = await api.post<{ said?: string }>(
        "/api/claiming/documents", form);
      setFile(null);
      setSlot((n) => n + 1);
      setNote("");
      setFailed("");
      say(r.said || "Filed against the claim.");
      load();
      onChanged();
    } catch (e) {
      setFailed(errorText(e, "That file could not be uploaded."));
    }
  }

  async function linkExisting(id: number) {
    try {
      const r = await api.post<{ said?: string }>(
        `/api/claiming/documents/${id}/link`, { claim_id: row.claim_id });
      say(r.said || "Filed against the claim.");
      load();
      onChanged();
    } catch (e) {
      setFailed(errorText(e, "That document could not be linked."));
    }
  }

  async function remove(link: Link) {
    try {
      await api.post(`/api/claiming/documents/links/${link.id}/remove`,
        { reason: "" });
      say("Taken off the claim. What the funder already has, it keeps.");
      load();
      onChanged();
    } catch (e) {
      setFailed(errorText(e, "That document could not be taken off."));
    }
  }

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal modal-wide cp-modal"
           role="dialog" aria-modal="true"
           aria-label={`Paper on claim ${row.claim_number || row.claim_id}`}
           onClick={(e) => e.stopPropagation()}>
        <div className="cp-head">
          <div>
            <h3>{row.claim_number || `Claim ${row.claim_id}`}</h3>
            <p className="muted small">
              <Person name={row.patient} absent="No patient on the claim" />
              {row.member_number ? ` · ${row.member_number}` : ""}
              {row.scheme ? ` · ${row.scheme}` : ""}
              {` · ${fmtDateTime(row.at)}`}
            </p>
          </div>
          <button className="icon-btn" onClick={onClose} aria-label="Close">
            <X size={16} />
          </button>
        </div>

        {failed && <div className="alert error">{failed}</div>}

        <div className="cp-grid">
          <section className="cp-side">
            <h4>Add the paper</h4>
            <FileDrop
              key={slot}
              raw
              accept=""
              label="photograph or scan"
              hint={"A photograph, a scan, a PDF — anything. NH263 take PDF "
                + "and JPEG; anything else is kept here and says so."}
              maxMb={16}
              onFile={(_text, _name, chosen) => setFile(chosen || null)}
            />
            <label className="field">
              <span>What it is</span>
              <Select value={kind} onChange={setKind} ariaLabel="What it is"
                      options={KINDS.map(([v, l]) => ({ value: v, label: l }))} />
            </label>
            <label className="field">
              <span>A note, if it needs one</span>
              <input value={note} maxLength={300}
                     onChange={(e) => setNote(e.target.value)}
                     placeholder="Page 2 of 2, or who handed it in" />
            </label>
            <BusyButton className="btn primary" icon={FileArrowUp}
                        onClick={upload} busyLabel="Uploading…"
                        disabled={!file}>
              File it against this claim
            </BusyButton>

            {spare.length > 0 && (
              <>
                <h4 className="cp-spare">Already on file for this patient</h4>
                <p className="muted small">
                  Photographed on an earlier visit. A repeat is linked to the
                  same page rather than photographed again.
                </p>
                <ul className="cp-list">
                  {spare.map((d) => (
                    <li key={d.id}>
                      <a href={`/api/claiming/documents/${d.id}/file`}
                         target="_blank" rel="noreferrer">
                        {d.file_name} <ArrowSquareOut size={12} />
                      </a>
                      <div className="muted small">
                        {d.kind_said} · {fmtDateTime(d.at)}
                      </div>
                      <BusyButton className="btn small ghost" icon={LinkSimple}
                                  onClick={() => linkExisting(d.id)}>
                        Link to this claim
                      </BusyButton>
                    </li>
                  ))}
                </ul>
              </>
            )}
          </section>

          <section className="cp-main">
            <h4>On this claim</h4>
            {documents === null && <p className="muted">Reading…</p>}
            {documents !== null && here.length === 0 && (
              <div className="empty small">
                <b>Nothing is filed against this claim.</b>
                <p>
                  A funder querying it would be told the prescription is in a
                  box in the storeroom.
                </p>
              </div>
            )}
            {here.map((d) => (
              <article key={d.id} className="cp-doc">
                <div className="cp-doc-head">
                  <a href={`/api/claiming/documents/${d.id}/file`}
                     target="_blank" rel="noreferrer" className="cp-doc-name">
                    {d.file_name} <ArrowSquareOut size={12} />
                  </a>
                  <button className="btn small ghost"
                          onClick={() => d.link && remove(d.link)}>
                    Take it off
                  </button>
                </div>
                <p className="muted small">
                  {d.kind_said} · {sizeOf(d.bytes)} · {fmtDateTime(d.at)}
                  {d.by ? ` · ${d.by}` : ""}
                </p>
                {d.note && <p className="cp-doc-note">{d.note}</p>}
                {d.link?.upload_state === "uploaded" ? (
                  <p className="ok small">
                    <Check size={13} weight="bold" /> The funder has it
                    {d.link.uploaded_at
                      ? `, sent ${fmtDateTime(d.link.uploaded_at)}` : ""}
                  </p>
                ) : d.link?.upload_state ? (
                  <p className="warn small">
                    <Warning size={13} weight="bold" />{" "}
                    {UPLOAD_WORDS[d.link.upload_state] || d.link.upload_state}
                    {d.link.upload_said ? `: ${d.link.upload_said}` : ""}
                  </p>
                ) : (
                  <p className="muted small">
                    Filed here. This claim was not sent to a switch that takes
                    documents, so there was nowhere to upload it to.
                  </p>
                )}
                {d.cannot_send && (
                  <p className="warn small">
                    The switch would not take this file: {d.cannot_send}.
                  </p>
                )}
              </article>
            ))}

            {gone.length > 0 && (
              <>
                <h4>Taken off again</h4>
                <ul className="cp-list cp-gone">
                  {gone.map((d) => (
                    <li key={d.id}>
                      <b>{d.file_name}</b>
                      <div className="muted small">
                        Linked {fmtDateTime(d.link?.at || "")}
                        {d.link?.by ? ` by ${d.link.by}` : ""}, taken off{" "}
                        {fmtDateTime(d.link?.removed_at || "")}
                        {d.link?.removed_by ? ` by ${d.link.removed_by}` : ""}
                        {d.link?.removed_reason
                          ? ` · ${d.link.removed_reason}`
                          : " · no reason was recorded"}
                      </div>
                    </li>
                  ))}
                </ul>
              </>
            )}
          </section>
        </div>
      </div>
    </div>
  );
}
