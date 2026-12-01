/** One certificate: what it permits, when it lapses, and what it replaced.
 *
 *  THE QUESTION THIS PAGE ANSWERS THAT THE REGISTER DOES NOT
 *
 *  A register answers "are we licensed today". The other question — the one an
 *  inspection actually asks — is **were we licensed in March**. A pharmacy
 *  renews every year, and last year's certificate is the proof it traded
 *  lawfully last year. Nothing here is ever deleted for that reason: a
 *  superseded document keeps its dates, its file and its uploader, and simply
 *  stops being the current one.
 *
 *  So the chain is the point of the page, and it is walked both ways. From a
 *  lapsed number an inspector has read out, you can reach the one that replaced
 *  it without knowing which of eight rows is live.
 *
 *  WHAT IT COSTS AND WHO ISSUES IT
 *
 *  Stated, because a renewal is rarely difficult and is almost always late.
 *  Knowing it is due, who to ask, and what to budget is the whole job — and
 *  every pharmacy currently does it out of a lever-arch file and somebody's
 *  memory.
 */
import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { ArrowCounterClockwise, CloudArrowUp, DownloadSimple, HandArrowDown, Warning } from "@phosphor-icons/react";
import { api, errorText, fmtDate, fmtDateTime, money } from "../api";
import RecordPage, { Fact, Panel } from "../components/RecordPage";
import { Figure, GhostRows } from "../components/Skeleton";
import BusyButton from "../components/BusyButton";
import { useConfirm } from "../components/Confirm";
import { useToast } from "../components/Toast";
import Th from "../components/Th";
import { useRowPicker } from "../hooks/useRowPicker";
import { useOpenDocument } from "../openDocument";

interface Row {
  id: number | null;
  reference: string;
  issuer: string;
  issued_on: string | null;
  expires_on: string | null;
  renewal_cost: number;
  has_file: boolean;
  file_name: string;
  notes: string;
  uploaded_by: string;
  uploaded_at: string | null;
  state?: string;
}
interface Doc extends Row {
  kind: string;
  name: string;
  title: string;
  expected_issuer: string;
  renewal_months: number;
  critical: boolean;
  why: string;
  state: string;
  days_left: number | null;
  active: boolean;
  is_current: boolean;
  file_type: string;
  file_bytes: number;
  branch_id: number;
  branch: string;
  branch_code: string;
  replaced: Row[];
  replaced_by: Row | null;
}

/** How each state should read at a glance. `missing` cannot occur here — you
 *  are looking at a document, so one exists. */
const TONE: Record<string, string> = {
  expired: "bad", urgent: "warn", expiring: "warn",
  undated: "warn", valid: "ok",
};
const SAYS: Record<string, string> = {
  expired: "This has lapsed",
  urgent: "Renew this now",
  expiring: "Renewal is due",
  undated: "No expiry recorded",
  valid: "Current",
};

function bytes(n: number): string {
  if (!n) return "";
  return n < 1024 ? `${n} B`
    : n < 1024 * 1024 ? `${Math.round(n / 1024)} KB`
      : `${(n / (1024 * 1024)).toFixed(1)} MB`;
}

export default function ComplianceDocument() {
  const { id } = useParams();
  const navigate = useNavigate();
  const [doc, setDoc] = useState<Doc | null>(null);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState("");
  const toast = useToast();
  const openDocument = useOpenDocument();
  const confirm = useConfirm();

  const load = useCallback(() => {
    api.get<Doc>(`/api/compliance/documents/${id}`)
      .then((d) => { setDoc(d); setFailed(""); })
      /* A CAUSE ASSERTED FROM A FAILURE.
          A 500, a refusal and a dead connection were all told the licence does
          not exist, which sends somebody looking for a document that is
          sitting there. The fallback says what is true of every one of them:
          it could not be read. */
      .catch((e) => setFailed(errorText(e, "That document could not be read.")))
      .finally(() => setLoading(false));
  }, [id]);
  useEffect(load, [load]);

  /** Fetch the certificate with the session's credentials and open it.
   *
   *  Not an `<a href>`: that cannot carry the Authorization header, and the
   *  usual workaround puts the token in a query string where it lands in every
   *  access log the request passes through — for a file that is, by its
   *  nature, the pharmacy's licence to trade.
   */
  /** Whether the file is being fetched.
   *
   *  There was nothing: the file comes from the server and opens in a tab,
   *  and for that moment the screen did nothing — so the button looked dead
   *  and the reasonable response was to press it again. */
  const [opening, setOpening] = useState(false);

  async function openFile() {
    if (!doc?.has_file) return;
    setOpening(true);
    try {
      /* See pages/Compliance.tsx and openDocument.ts: a blob URL in a new
         window opens nothing in the desktop shell. */
      await openDocument(`/api/compliance/documents/${doc.id}/file`,
                         "that file", doc.file_name || undefined);
    } finally {
      setOpening(false);
    }
  }

  async function retire() {
    if (!doc) return;
    const ok = await confirm({
      title: `Take ${doc.name} off the register?`,
      body: "It stays on file as proof of the period it covered. A certificate "
          + "that was held is evidence the branch held it, and removing the row "
          + "does not un-hold it. It removes the ability to prove it.",
      confirmLabel: "Take it off",
      destructive: true,
    });
    if (!ok) return;
    try {
      await api.delete(`/api/compliance/documents/${doc.id}`);
      toast.ok(`${doc.name} is off the register and still on file.`);
      navigate(`/compliance?branch=${doc.branch_id}`);
    } catch (e) {
      toast.error(errorText(e));
    }
  }

  /* Standing, expiry, reference, renewal: a permit is read for those four
     things whether or not this one has come back yet, so the words stand and
     only the answers pulse. The tone waits with the answer, because a licence
     nobody has read yet is neither in order nor overdue. */
  const facts: Fact[] = [
    { label: "Standing",
      value: <Figure ready={!!doc} w="12ch">{doc && (SAYS[doc.state] ?? doc.state)}</Figure>,
      tone: doc ? TONE[doc.state] : undefined,
      hint: <Figure ready={!!doc} w="13ch">
        {doc && (doc.days_left === null ? "No expiry recorded"
          : doc.days_left < 0 ? `${Math.abs(doc.days_left)} days ago`
            : `${doc.days_left} days left`)}
      </Figure> },
    { label: "Expires",
      value: <Figure ready={!!doc} w="11ch">
        {doc && (doc.expires_on ? fmtDate(doc.expires_on) : "No date")}
      </Figure>,
      hint: doc && doc.renewal_months
        ? `renewed every ${doc.renewal_months} months` : undefined },
    { label: "Reference",
      value: <Figure ready={!!doc} w="12ch">{doc && (doc.reference || "none")}</Figure> },
    { label: "Renewal",
      value: <Figure ready={!!doc} w="9ch">
        {doc && (doc.renewal_cost ? money(doc.renewal_cost) : "none")}
      </Figure>,
      hint: <Figure ready={!!doc} w="16ch">
        {doc && (doc.renewal_cost ? "what it costs to renew" : "No cost recorded")}
      </Figure> },
  ];

  /* Ticks, the bar and the export. The rows passed are the ones ON
     SCREEN, so a filter or a page turn drops the ticks for anything
     that left; see hooks/useRowPicker.tsx. */
  const pick = useRowPicker(doc?.replaced ?? [], (r) => r.id ?? 0, { noun: "version" });
  return (
    <RecordPage
      trail={[{ to: "/branches", label: "Branches" },
              { to: "/compliance", label: "Licences" },
              { label: doc?.name ?? "" }]}
      eyebrow={doc?.critical ? "Licence to trade" : "Permit"}
      title={doc?.name ?? ""}
      subtitle={doc ? (
        <>
          <Link to={`/compliance?branch=${doc.branch_id}`}>{doc.branch}</Link>
          <span className="muted"> · {doc.branch_code}</span>
          {doc.issuer && <> · issued by {doc.issuer}</>}
        </>
      ) : undefined}
      facts={facts}
      loading={loading}
      error={failed}
      actions={doc ? (
        <>
          {doc.has_file && (
            <button className="btn secondary" onClick={openFile}
                    disabled={opening} aria-busy={opening}>
              <DownloadSimple size={15} /> Open the certificate
            </button>
          )}
          {/* Renewing is recording the new one, not editing this one. Editing
              an expiry in place would overwrite the proof of what was held
              before it, which is the one thing this register exists to keep. */}
          <Link className="btn primary"
                to={`/compliance?branch=${doc.branch_id}&renew=${doc.kind}`}>
            <CloudArrowUp size={15} /> Record a renewal
          </Link>
          {doc.active && (
            <BusyButton className="btn ghost" onClick={retire}
                        busyLabel="Taking it off…"><HandArrowDown size={14} weight="bold" /> 
              Take off the register
            </BusyButton>
          )}
        </>
      ) : undefined}
    >
      {/* The gate that stood here kept all three card headings, their eleven
          labels and the head of the chain table off the screen until the
          certificate had been read. Every licence on the register answers the
          same questions — who issued it, when, when it lapses, what it cost —
          and those questions are written here. Only the answers wait.
          The three warnings below stay behind the document, because each of
          them asserts something about a certificate nobody has read yet. */}
      {/* A document opened from an old link, when a newer one exists.
          Said before anything else on the page: somebody reading an expiry
          here and acting on it would be acting on last year's. */}
      {doc?.replaced_by && (
        <div className="alert warn">
          <Warning size={16} weight="fill" />
          <span>
            <b>This is not the current {doc.name}.</b> It was replaced by{" "}
            <Link to={`/compliance/documents/${doc.replaced_by.id}`}>
              {doc.replaced_by.reference || "a later certificate"}
            </Link>
            {doc.replaced_by.expires_on && <>, which expires {fmtDate(doc.replaced_by.expires_on)}</>}.
            It is kept because it is the proof the branch was licensed for
            the period it covered.
          </span>
        </div>
      )}

      {doc && doc.state === "expired" && doc.critical && !doc.replaced_by && (
        <div className="alert error">
          <Warning size={16} weight="fill" />
          <span>
            <b>This has lapsed and nothing has replaced it.</b> {doc.why}
          </span>
        </div>
      )}

      {doc && !doc.has_file && (
        <div className="alert warn">
          <Warning size={16} weight="fill" />
          <span>
            <b>The certificate itself is not on file.</b> The dates here are
            a claim; an inspector asks to see the licence. Record a renewal
            with the scan attached, or add the file to this one.
          </span>
        </div>
      )}

      <div className="grid cols-2">
        <Panel title="What this permits">
          <p className="prose"><Figure ready={!!doc} w="40ch">{doc?.why}</Figure></p>
          <dl className="kv">
            <dt>Issued by</dt>
            <dd>
              <Figure ready={!!doc} w="18ch">
                {doc && (
                  <>
                    {doc.issuer || <span className="muted">Not recorded</span>}
                    {doc.expected_issuer && doc.issuer
                      && doc.issuer !== doc.expected_issuer && (
                      <div className="muted small">
                        usually {doc.expected_issuer}
                      </div>
                    )}
                  </>
                )}
              </Figure>
            </dd>
            <dt>Issued on</dt>
            <dd>
              <Figure ready={!!doc} w="11ch">
                {doc && (doc.issued_on ? fmtDate(doc.issued_on)
                  : <span className="muted">Not recorded</span>)}
              </Figure>
            </dd>
            <dt>Expires</dt>
            <dd>
              <Figure ready={!!doc} w="11ch">
                {doc && (doc.expires_on ? fmtDate(doc.expires_on)
                  : <span className="muted">Does not expire</span>)}
              </Figure>
            </dd>
            <dt>Renewal cost</dt>
            <dd>
              <Figure ready={!!doc} w="9ch">
                {doc && (doc.renewal_cost ? money(doc.renewal_cost)
                  : <span className="muted">Not recorded</span>)}
              </Figure>
            </dd>
          </dl>
        </Panel>

        <Panel title="The document">
          <dl className="kv">
            <dt>File</dt>
            <dd>
              <Figure ready={!!doc} w="20ch">
                {doc && (doc.has_file ? (
                  <>
                    <button className="linkish" onClick={openFile}
                            disabled={opening} aria-busy={opening}>
                      {doc.file_name || "the certificate"}
                    </button>
                    <div className="muted small">
                      {doc.file_type}{doc.file_bytes ? ` · ${bytes(doc.file_bytes)}` : ""}
                    </div>
                  </>
                ) : <span className="cu-diff">nothing attached</span>)}
              </Figure>
            </dd>
            <dt>Recorded by</dt>
            <dd>
              <Figure ready={!!doc} w="16ch">
                {doc && (
                  <>
                    {doc.uploaded_by || <span className="muted">None</span>}
                    {doc.uploaded_at && (
                      <div className="muted small">{fmtDateTime(doc.uploaded_at)}</div>
                    )}
                  </>
                )}
              </Figure>
            </dd>
            <dt>On the register</dt>
            <dd>
              <Figure ready={!!doc} w="12ch">
                {doc && (doc.is_current
                  ? <span className="badge ok">The current one</span>
                  : doc.active
                    ? <span className="badge muted">Held, superseded</span>
                    : <span className="badge muted">Taken off</span>)}
              </Figure>
            </dd>
          </dl>
          {doc && doc.notes.trim() && <p className="prose">{doc.notes.trim()}</p>}
        </Panel>
      </div>

      {/* The chain. This is what makes the page worth opening. The
          register can say what is current, and only this can say what was
          current in March. */}
      <Panel title="What this replaced" count={doc?.replaced.length}
             /* "This is the first of its kind" is a finding about the
                register, so it waits for the register to answer. */
             empty={doc
               ? "Nothing. This is the first of its kind on file for this branch."
               : undefined}>
        <table className="dt">
          <thead>
            <tr>
              {pick.head}
              <Th>Reference</Th><Th>Issued</Th><Th>Expired</Th>
              <Th>Recorded by</Th><Th className="num">Cost</Th><th />
            </tr>
          </thead>
          {!doc ? (
            <GhostRows cols={7} rows={3}
                       widths={["1.25rem", "60%", "55%", "55%", "60%",
                                "40%", "45%"]} />
          ) : (
            <tbody>
              {doc.replaced.map((r) => (
                <tr key={r.id}>
                {pick.cell(r)}
                  <td className="mono">{r.reference || "none"}</td>
                  <td>{r.issued_on ? fmtDate(r.issued_on) : "No date"}</td>
                  <td>{r.expires_on ? fmtDate(r.expires_on) : "No date"}</td>
                  <td className="muted">{r.uploaded_by || "none"}</td>
                  <td className="num">{r.renewal_cost ? money(r.renewal_cost) : "none"}</td>
                  <td>
                    <Link to={`/compliance/documents/${r.id}`}
                          className="muted small">
                      <ArrowCounterClockwise size={12} /> open it
                    </Link>
                  </td>
                </tr>
              ))}
            </tbody>
          )}
              {pick.bar}
      </table>
      </Panel>
    </RecordPage>
  );
}
