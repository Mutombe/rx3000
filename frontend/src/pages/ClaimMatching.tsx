/** Money already in the bank, and the claim it belongs to.
 *
 *  THE MOST ANSWERABLE QUEUE IN THE PRODUCT. Every other recovery problem is
 *  somebody else's to fix — the scheme has to pay, the patient has to come in.
 *  This one is entirely ours: the pharmacy has been paid, the money is in the
 *  bank, and what is missing is only the sentence saying which claim it
 *  settles. Until that sentence exists the claim still reads as unpaid, so it
 *  sits on the chase list and somebody telephones a funder that has paid.
 *
 *  BIGGEST FIRST, because the queue is worked in the time somebody has rather
 *  than to the end. Twenty minutes spent on the four largest lines is worth
 *  more than twenty minutes spent alphabetically.
 *
 *  NO CONFIDENCE SCORE, ON PURPOSE. "84% confident" invites somebody to accept
 *  everything above a line without reading it, which is the opposite of what
 *  this queue is for. Each candidate shows what AGREES and what does not — the
 *  membership number, the amount, the date, the funder — and a person who can
 *  see that the member number differs will not match it, whatever a number
 *  said.
 */
import { useCallback, useEffect, useState } from "react";
import { ArrowRight, Check, CheckCircle, Link as LinkIcon, UploadSimple, X } from "@phosphor-icons/react";
import { api, errorText, fmtDate } from "../api";
import BusyButton from "../components/BusyButton";
import { EntityLink } from "../components/Filters";
import PageHead from "../components/PageHead";
import { Figure, GhostRows } from "../components/Skeleton";
import { useToast } from "../components/Toast";

interface Line {
  line_id: number;
  remittance_id: number;
  remittance_number: string;
  currency: string;
  paid: number;
  claimed: number;
  reference: string;
  member_number: string;
  member_name: string;
  service_date: string | null;
  reason: string;
}

interface Evidence { what: string; agrees: boolean; said: string }

interface Matched {
  line_id: number;
  claim_id: number;
  claim_number: string;
  patient: string;
  member_number: string;
  currency: string;
  paid: number;
  advice_name: string;
  advice_member: string;
  remittance_number: string;
  matched_how: string;
  /** 0 is "we did not record how", 1 is a surname and a date, 4 is our own
   *  claim number. The queue is ordered by this, weakest first. */
  trust: number;
  status: string;
}

interface Candidate {
  claim_id: number;
  claim_number: string;
  patient: string;
  member_number: string;
  scheme: string;
  amount: number;
  raised: string | null;
  agreeing: number;
  evidence: Evidence[];
}

function inCurrency(code: string, n: number): string {
  const amount = n.toLocaleString("en-ZW", { minimumFractionDigits: 2,
                                             maximumFractionDigits: 2 });
  return code === "USD" ? `US$${amount}` : `${code} ${amount}`;
}

export default function ClaimMatching() {
  const toast = useToast();
  const [data, setData] = useState<{ total: number; shown: number; lines: Line[] } | null>(null);
  const [failed, setFailed] = useState(false);
  /** Which line is open, and what it might belong to. */
  const [open, setOpen] = useState<number | null>(null);
  const [candidates, setCandidates] = useState<Candidate[] | null>(null);
  /** Which half of the work: money with no claim, or money already against
   *  one that may be against the wrong one. */
  const [tab, setTab] = useState<"waiting" | "done">("waiting");
  const [done, setDone] = useState<{ total: number; lines: Matched[] } | null>(null);

  useEffect(() => {
    if (tab !== "done" || done) return;
    api.get<{ total: number; lines: Matched[] }>("/api/claiming/matched")
      .then(setDone)
      .catch((e) => toast.error(errorText(e,
        "The matched payments could not be read.")));
  }, [tab, done, toast]);

  /** Read a funder's advice straight out of the file they sent. */
  async function importAdvice(file: File) {
    const form = new FormData();
    form.append("file", file);
    try {
      const r = await api.post<{ lines: number; matched: number; paid: number }>(
        "/api/claiming/advice/pdf", form);
      toast.ok(`${r.lines} payments read, ${r.matched} matched to a claim.`);
      setDone(null);
      load();
    } catch (e) {
      // The refusal from the server is the useful sentence here — it says what
      // did not add up — so it is shown rather than replaced.
      toast.error(errorText(e, "That advice could not be read."));
    }
  }

  async function undo(m: Matched) {
    try {
      await api.post(`/api/claiming/matched/${m.line_id}/detach`,
                     { why: "Reviewed and taken off" });
      toast.ok(`Taken off ${m.claim_number}.`);
      setDone(null);
      load();
    } catch (e) {
      toast.error(errorText(e, "That could not be taken off."));
    }
  }

  const load = useCallback(() => {
    setData(null);
    setFailed(false);
    api.get<{ total: number; shown: number; lines: Line[] }>("/api/claiming/unmatched")
      .then(setData)
      .catch((e) => {
        setFailed(true);
        toast.error(errorText(e, "The unmatched payments could not be read."));
      });
  }, [toast]);
  useEffect(load, [load]);

  function look(line: Line) {
    if (open === line.line_id) { setOpen(null); return; }
    setOpen(line.line_id);
    setCandidates(null);
    api.get<{ candidates: Candidate[] }>(
      `/api/claiming/unmatched/${line.line_id}/candidates`)
      .then((r) => setCandidates(r.candidates))
      .catch((e) => {
        setCandidates([]);
        toast.error(errorText(e, "The possible claims could not be read."));
      });
  }

  async function attach(line: Line, c: Candidate) {
    try {
      await api.post(`/api/claiming/unmatched/${line.line_id}/attach`,
                     { claim_id: c.claim_id });
      toast.ok(`${inCurrency(line.currency, line.paid)} is against ${c.claim_number}.`);
      setOpen(null);
      load();
    } catch (e) {
      toast.error(errorText(e, "That could not be matched."));
    }
  }

  return (
    <>
      <PageHead
        title="Payments to match"
        sub="Money that has arrived and is against no claim, so the claim still reads as unpaid"
        count={data ? data.total : undefined}
        take={
          /* THE ADVICE ARRIVES AS A PDF ON WHATSAPP. A pharmacy that can only
             consume feeds keys four hundred lines by hand every month and
             makes four hundred chances to mistype a figure money depends on.
             Refused where the lines do not add up to the funder's own stated
             total, because a short read is worse than no read. */
          <label className="btn secondary cm-upload">
            <UploadSimple size={14} weight="bold" /> Import an advice
            <input type="file" accept="application/pdf" hidden
                   onChange={(e) => {
                     const chosen = e.target.files?.[0];
                     e.target.value = "";
                     if (chosen) void importAdvice(chosen);
                   }} />
          </label>
        } />

      {failed && (
        <div className="alert error">
          The unmatched payments could not be read.{" "}
          <button className="linkish" onClick={load}>Try again</button>.
        </div>
      )}

      {/* TWO HALVES OF ONE JOB. Money with no claim, and money already against
          a claim that may be against the wrong one. The second only became
          necessary when matching became automatic: four strategies attach
          payments on import, one of them on a surname and a date, and a system
          that can match but not unmatch is one where every mistake is kept. */}
      <div className="seg cm-tabs" role="tablist" aria-label="Which work">
        <button type="button" role="tab" aria-selected={tab === "waiting"}
                className={tab === "waiting" ? "on" : ""}
                onClick={() => setTab("waiting")}>
          Waiting to be matched
        </button>
        <button type="button" role="tab" aria-selected={tab === "done"}
                className={tab === "done" ? "on" : ""}
                onClick={() => setTab("done")}>
          Already matched
        </button>
      </div>

      {tab === "done" && (
        <>
          {done === null && <div className="card"><GhostRows cols={4} rows={5} /></div>}
          {done && done.lines.length === 0 && (
            <div className="card cc-clear">
              <CheckCircle size={20} weight="fill" />
              <div><b>Nothing matched in this window.</b></div>
            </div>
          )}
          {done && done.lines.length > 0 && (
            <p className="muted cm-more">
              Weakest matches first. The ones found by our own claim number
              need no review; the ones found by a patient's name and a date are
              where a mistake would be.
            </p>
          )}
          {done?.lines.map((m) => (
            <section key={m.line_id}
                     className={`card cm-line${m.trust <= 1 ? " is-weak" : ""}`}>
              <div className="cm-head">
                <div className="cm-said">
                  <b className="cm-amount">{inCurrency(m.currency, m.paid)}</b>
                  <EntityLink kind="claim" id={m.claim_id}>
                    {m.claim_number}
                  </EntityLink>
                  <span>{m.patient}</span>
                  <span className={`badge ${m.trust <= 1 ? "warn" : "muted"}`}>
                    matched by {m.matched_how}
                  </span>
                </div>
                <BusyButton className="btn secondary" busyLabel="Taking off…"
                            onClick={() => undo(m)}>
                  <X size={14} weight="bold" /> Not this claim
                </BusyButton>
              </div>
              {/* What the advice said, beside who the claim is for. On a weak
                  match these two are the whole of the evidence, and a reader
                  can see at a glance whether they describe one person. */}
              {(m.advice_name || m.advice_member) && (
                <p className="cm-against muted">
                  The advice named {m.advice_name || "nobody"}
                  {m.advice_member ? ` · ${m.advice_member}` : ""}; the claim is
                  for {m.patient}
                  {m.member_number ? ` · ${m.member_number}` : ""}.
                </p>
              )}
            </section>
          ))}
        </>
      )}

      {tab === "waiting" && (<>

      {data === null && !failed && <div className="card"><GhostRows cols={5} rows={6} /></div>}

      {data && data.total === 0 && (
        <div className="card cc-clear">
          <CheckCircle size={20} weight="fill" />
          <div>
            <b>Every payment is against a claim.</b>
            <div className="muted">
              Nothing has arrived that cannot be accounted for, so nothing on
              the chase list is money you already have.
            </div>
          </div>
        </div>
      )}

      {data && data.shown < data.total && (
        <p className="muted cm-more">
          The {data.shown} largest are shown, of {data.total} waiting. Working
          them biggest first is worth more than working them in order.
        </p>
      )}

      {data?.lines.map((line) => (
        <section key={line.line_id}
                 className={`card cm-line${open === line.line_id ? " is-open" : ""}`}>
          <div className="cm-head">
            <div className="cm-said">
              <b className="cm-amount">{inCurrency(line.currency, line.paid)}</b>
              <span className="muted">
                {line.member_name || "no name on the advice"}
                {line.member_number ? ` · ${line.member_number}` : ""}
                {line.service_date ? ` · ${fmtDate(line.service_date)}` : ""}
              </span>
              <EntityLink to={`/remittances/${line.remittance_id}`}>
                {line.remittance_number}
              </EntityLink>
            </div>
            <button className="btn secondary" onClick={() => look(line)}>
              {open === line.line_id
                ? <><X size={14} weight="bold" /> Close</>
                : <><LinkIcon size={14} weight="bold" /> Find its claim</>}
            </button>
          </div>

          {open === line.line_id && (
            <div className="cm-candidates">
              {candidates === null && <GhostRows cols={3} rows={2} />}
              {candidates?.length === 0 && (
                <p className="muted">
                  No claim here looks like this payment. It may be for a claim
                  outside the window, or for a branch this one cannot see — the
                  advice itself is the place to check next.
                </p>
              )}
              {candidates?.map((c) => (
                <div key={c.claim_id} className="cm-candidate">
                  <div className="cm-candidate-said">
                    <EntityLink kind="claim" id={c.claim_id}>
                      <b>{c.claim_number}</b>
                    </EntityLink>
                    <span>{c.patient}</span>
                    <span className="muted">
                      {c.scheme} · {inCurrency(line.currency, c.amount)}
                      {c.raised ? ` · ${fmtDate(c.raised)}` : ""}
                    </span>
                  </div>
                  {/* WHAT AGREES AND WHAT DOES NOT, rather than a score. A
                      person who can see the member number differs will not
                      match it, whatever a percentage said. */}
                  <ul className="cm-evidence">
                    {c.evidence.map((e) => (
                      <li key={e.what} className={e.agrees ? "is-yes" : "is-no"}>
                        {e.agrees ? <Check size={12} weight="bold" />
                                  : <X size={12} weight="bold" />}
                        {e.said}
                      </li>
                    ))}
                  </ul>
                  {/* SOLID ONLY WHEN EVERYTHING AGREES.
                      Rendered the same on every candidate, the strongest
                      invitation on the screen sat on the one whose member
                      number did not match — the reader is told it is wrong in
                      words and shown a button that says press me. A candidate
                      with a disagreement can still be chosen, because a person
                      knows things the evidence does not; it simply stops
                      asking to be. */}
                  <BusyButton
                    className={`btn small ${c.evidence.every((e) => e.agrees)
                      ? "primary" : "secondary"}`}
                    busyLabel="Matching…"
                    onClick={() => attach(line, c)}>
                    <ArrowRight size={13} weight="bold" /> This one
                  </BusyButton>
                </div>
              ))}
            </div>
          )}
        </section>
      ))}
      </>)}
    </>
  );
}
