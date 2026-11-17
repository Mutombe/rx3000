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
import { ArrowClockwise, Check, Paperclip, Warning }
  from "@phosphor-icons/react";

import { api, errorText, fmtDateTime } from "../api";
/* THE DIALOG IS NOT THIS SCREEN'S ANY MORE. It opens from the captured
   claims history, from the claim itself and from the dispensing console the
   moment a funder asks for the script — see components/ClaimPaper. This page
   is now one door onto it rather than the only one. */
import ClaimPaper, { fileItAgainstTheClaim, paperWords, PaperLink,
  UPLOAD_WORDS } from "../components/ClaimPaper";
import { EntityLink } from "../components/Filters";
import PageHead from "../components/PageHead";
import { PaperFileRow } from "../components/PaperFile";
import PageTabs, { usePageTabs } from "../components/PageTabs";
import Person from "../components/Person";
import Select from "../components/Select";
import { TableSkeleton } from "../components/Skeleton";
import Th from "../components/Th";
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

const WINDOWS: [string, string][] = [
  ["7", "The last week"], ["30", "The last month"],
  ["90", "The last three months"], ["365", "The last year"],
];

export default function ClaimPrescriptions() {
  const [rows, setRows] = useState<Row[] | null>(null);
  const [failed, setFailed] = useState("");
  const [days, setDays] = useState("30");
  const [q, setQ] = useState("");
  const toast = useToast();
  const [bare, setBare] = useState(false);
  /* THE FUNDER, which is the third of the three fields their own screen
     searches on and the one a pharmacy uses most: a funder writes about its
     own claims, never about somebody else's. */
  const [scheme, setScheme] = useState("0");
  const [schemes, setSchemes] = useState<{ id: number; name: string }[]>([]);
  const [open, setOpen] = useState<Row | null>(null);
  /** The claim whose file is going up, so only its own button says so. */
  const [filing, setFiling] = useState<number | null>(null);

  /** Choose a file for this claim and send it, with no dialog in between.
   *
   *  The picker is made and thrown away per press rather than kept as a
   *  hidden <input> in the table: one input would have to be moved between
   *  rows, and a file chosen for the wrong claim is the one mistake this
   *  screen must not make easy.
   *
   *  Cancelling the picker is not a failure and says nothing. The browser
   *  gives no event for it, which is why the pending state is set after a
   *  file exists rather than on the press - a button stuck on "Linking…"
   *  because somebody changed their mind would be worse than no feedback.
   */
  function pickAndFile(row: Row) {
    const picker = document.createElement("input");
    picker.type = "file";
    // Everything, as the dialog does: NH263 take PDF and JPEG, and anything
    // else is kept here and says so rather than being refused at the door.
    picker.accept = "";
    picker.onchange = () => {
      const file = picker.files?.[0];
      if (!file) return;
      setFiling(row.claim_id);
      fileItAgainstTheClaim(row.claim_id, file)
        .then((r) => {
          toast.ok(r.said
            || `Filed against ${row.claim_number || "the claim"}.`);
          // The row is redrawn from the server, so what it then says about
          // its paper is the server's answer and not this screen's hope.
          return load();
        })
        .catch((e) => toast.error(errorText(
          e, `${file.name} could not be linked to `
             + `${row.claim_number || "that claim"}.`)))
        .finally(() => setFiling(null));
    };
    picker.click();
  }
  const [tab, setTab] = usePageTabs<Tab>(TABS, "claims");
  const [links, setLinks] = useState<PaperLink[] | null>(null);

  const load = useCallback(() => {
    setRows(null);
    const params = new URLSearchParams({
      days, limit: "200", ...(bare ? { only: "none" } : {}),
      ...(q.trim() ? { q: q.trim() } : {}),
      ...(scheme !== "0" ? { scheme_id: scheme } : {}),
    });
    api.get<{ rows: Row[] }>(`/api/claiming/to-link?${params}`)
      .then((r) => { setRows(r.rows); setFailed(""); })
      .catch((e) => {
        setRows([]);
        setFailed(errorText(e, "The claims could not be loaded."));
      });
  }, [days, bare, q, scheme]);

  const loadLinks = useCallback(() => {
    setLinks(null);
    api.get<{ rows: PaperLink[] }>(`/api/claiming/document-links?days=${days}&limit=200`)
      .then((r) => { setLinks(r.rows); setFailed(""); })
      .catch((e) => {
        setLinks([]);
        setFailed(errorText(e, "The linking history could not be read."));
      });
  }, [days]);

  useEffect(() => {
    api.get<{ id: number; name: string }[]>("/api/medical-aids")
      .then(setSchemes)
      /* The list is a convenience, not the screen. Losing it costs the
         funder filter and nothing else, so it fails to an empty list rather
         than to an error over the claims. */
      .catch(() => setSchemes([]));
  }, []);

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
                        <PaperFileRow file={{
                          id: l.document_id,
                          file_name: l.file_name
                            || `Document ${l.document_id}`,
                        }} />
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
              <Select value={scheme} onChange={setScheme} ariaLabel="Funder"
                      options={[{ value: "0", label: "Every funder" },
                                ...schemes.map((x) => ({ value: String(x.id),
                                                         label: x.name }))]} />
            </span>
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
                            {" "}{paperWords(r.documents)}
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
                        {/* ONE PRESS, NOT FIVE.
                            A claim with nothing on it wants one thing done to
                            it: a file chosen and sent. That used to be open
                            the dialog, find the drop zone, choose, press
                            Upload, close - four pieces of furniture around one
                            act, repeated down a list of claims.

                            So the button IS the file picker, and the dialog is
                            kept for the second press, when there is something
                            to look at: what is attached, what the funder said
                            about it, and the chance to link a page that is
                            already here instead of sending it again. */}
                        {r.documents ? (
                          <button className="btn small"
                                  onClick={() => setOpen(r)}>
                            View and link
                          </button>
                        ) : (
                          <button className="btn small"
                                  disabled={filing === r.claim_id}
                                  onClick={() => pickAndFile(r)}>
                            {filing === r.claim_id ? "Linking…" : "Link"}
                          </button>
                        )}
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
        <ClaimPaper
          claim={{ claimId: open.claim_id, claimNumber: open.claim_number,
                   patient: open.patient, memberNumber: open.member_number,
                   scheme: open.scheme, at: open.at }}
          onClose={() => setOpen(null)}
          onChanged={load} />
      )}
    </div>
  );
}
