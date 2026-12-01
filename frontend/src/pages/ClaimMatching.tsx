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
import { ArrowRight, Check, CheckCircle, Link as LinkIcon, MagicWand, UploadSimple, X } from "@phosphor-icons/react";
import { inCurrency } from "../money";
import { api, errorText, fmtDate } from "../api";
import BusyButton from "../components/BusyButton";
import { EntityLink } from "../components/Filters";
import PageHead from "../components/PageHead";
import CurrencySwitch from "../components/CurrencySwitch";
import Pager from "../components/Pager";
import { CardListSkeleton, useFillRows }
  from "../components/Skeleton";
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

interface SheetReport {
  sheet: string;
  header_row: number;
  mapping: Record<string, string>;
  currency: string;
  lines: number;
  skipped: number;
  why_skipped: string;
  total_paid: number;
  total_claimed: number;
}

interface Preview { sheets: SheetReport[]; lines: number; total_paid: number }

/** What the server sends for the waiting queue, now that it pages it.
 *
 *  It used to send a hundred rows and a total of three and a half thousand,
 *  and the screen paged through the hundred — so three thousand three hundred
 *  and eighty one payments sat behind a control that looked like it worked.
 *  `page`, `pages` and `total` come from the server and mean what they say. */
/** Why the queue is waiting, counted by reason. */
interface Why {
  considered: number;
  actionable: number;
  says: string;
  reasons: { reason: string; words: string; lines: number; amount: number;
             example: string }[];
}

/** A payment one funder made against another funder's claim. */
interface Crossed {
  line_id: number;
  claim_id: number;
  claim_number: string;
  patient: string;
  patient_id: number | null;
  paid: number;
  claimed: number;
  currency: string;
  paid_by: string;
  claimed_from: string;
  claimed_from_id: number | null;
  remittance_id: number;
  remittance_number: string;
  payment_date: string | null;
  /** The facts that agree, so a person can see why it is being offered. */
  agrees: string[];
  says: string;
}

interface Crossing {
  considered: number;
  total: number;
  books: { currency: string; lines: number; amount: number }[];
  payments: Crossed[];
  says: string;
}

interface Queue {
  total: number;
  shown: number;
  lines: Line[];
  page: number;
  pages: number;
  per_page: number;
  currencies: string[];
  currency: string;
}

interface Sweep {
  considered: number;
  would_match?: number;
  matched?: number;
  amount: number;
  across_schemes: number;
  by_rule: { rule: string; how: string; lines: number; amount: number }[];
}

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
  patient_id: number;
  member_number: string;
  scheme: string;
  amount: number;
  raised: string | null;
  agreeing: number;
  evidence: Evidence[];
}

export default function ClaimMatching() {
  const toast = useToast();
  const [data, setData] = useState<Queue | null>(null);
  const [failed, setFailed] = useState(false);
  /** Which line is open, and what it might belong to. */
  const [open, setOpen] = useState<number | null>(null);
  const [candidates, setCandidates] = useState<Candidate[] | null>(null);
  /** Which half of the work: money with no claim, or money already against
   *  one that may be against the wrong one. */
  const [tab, setTab] = useState<"waiting" | "done" | "crossing">("waiting");
  /** The payments one funder made against another's claim.
   *
   *  The sweep counted these and said so in a sentence, then offered no way to
   *  see them. A number nobody can open is a number nobody acts on, so the
   *  money sat there being counted every morning. */
  const [crossing, setCrossing] = useState<Crossing | null>(null);
  const [done, setDone] = useState<{ total: number; lines: Matched[] } | null>(null);
  /** A schedule read but not yet imported, and what it was read as. */
  const [preview, setPreview] = useState<{ file: File; report: Preview } | null>(null);
  /** What a sweep would do, before it does it. */
  const [sweepPlan, setSweep] = useState<Sweep | null>(null);
  /** Which page of the waiting list, and which money. Both are asked of the
   *  server: the backlog is three and a half thousand payments and paging a
   *  hundred of them in the browser is how three thousand of them became
   *  unreachable. */
  const [page, setPage] = useState(1);
  const [perPage, setPerPage] = useState(50);
  const [currency, setCurrency] = useState("");
  /** The diagnosis. Asked once: it reads the whole backlog, which is the
   *  point of it, and it does not change as somebody pages through. */
  const [why, setWhy] = useState<Why | null>(null);
  /** How many ghost cards reach the bottom of the screen. One `.cm-line` is
   *  92px measured, not guessed. */
  // Paged: the page size is known before the data is, so the placeholder is
  // exactly as long as the answer and the page does not move when it lands.
  const waiting = useFillRows(92, 250, perPage);
  /** A settled match card measures 84px. */
  const settled = useFillRows(84);

  useEffect(() => {
    if (tab !== "done" || done) return;
    api.get<{ total: number; lines: Matched[] }>("/api/claiming/matched")
      .then(setDone)
      .catch((e) => toast.error(errorText(e,
        "The matched payments could not be read.")));
  }, [tab, done, toast]);

  /** Read a funder's advice straight out of the file they sent.
   *
   *  A PDF is read and imported in one go, because it checks itself against
   *  the funder's own stated total and either adds up or is refused.
   *
   *  A SPREADSHEET IS SHOWN FIRST. It has whatever layout the person who built
   *  it chose, and the failure that matters is not a crash — it is a column
   *  read as the wrong thing, which imports a file that looks perfectly
   *  sensible and is wrong in every row. So the preview says which sheets it
   *  found, what it took each column to mean and the totals it read, and
   *  somebody says yes.
   */
  async function importAdvice(file: File) {
    const excel = /\.xlsx?$/i.test(file.name);
    const form = new FormData();
    form.append("file", file);
    try {
      if (!excel) {
        const r = await api.post<{ lines: number; matched: number }>(
          "/api/claiming/advice/pdf", form);
        toast.ok(`${r.lines} payments read, ${r.matched} matched to a claim.`);
      } else {
        const seen = await api.post<Preview>("/api/claiming/advice/excel", form);
        setPreview({ file, report: seen });
        return;
      }
      setDone(null);
      load();
    } catch (e) {
      // The refusal from the server is the useful sentence here — it says what
      // did not add up, or which column it could not find — so it is shown
      // rather than replaced with something vaguer.
      toast.error(errorText(e, "That advice could not be read."));
    }
  }

  /** Having looked at the mapping, import it. */
  async function confirmImport() {
    if (!preview) return;
    const form = new FormData();
    form.append("file", preview.file);
    form.append("apply", "true");
    try {
      const r = await api.post<{ lines: number; matched: number }>(
        "/api/claiming/advice/excel", form);
      toast.ok(`${r.lines} payments read, ${r.matched} matched to a claim.`);
      setPreview(null);
      setDone(null);
      load();
    } catch (e) {
      toast.error(errorText(e, "That schedule could not be imported."));
    }
  }

  /** Run the strategies over what is already here. Shows what it would do. */
  async function sweep() {
    try {
      const r = await api.post<Sweep>("/api/claiming/sweep", { apply: false });
      if (!r.would_match) {
        toast.ok("Nothing here can be matched by rule. "
                 + "What is left needs somebody to look.");
        return;
      }
      setSweep(r);
    } catch (e) {
      toast.error(errorText(e, "That could not be worked out."));
    }
  }

  async function confirmSweep() {
    try {
      const r = await api.post<Sweep>("/api/claiming/sweep", { apply: true });
      toast.ok(`${r.matched ?? 0} payments matched.`);
      setSweep(null);
      setDone(null);
      load();
    } catch (e) {
      toast.error(errorText(e, "Those could not be matched."));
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
    const q = new URLSearchParams({ page: String(page), limit: String(perPage) });
    // Empty means both, which the server reads as no narrowing.
    if (currency) q.set("currency", currency);
    api.get<Queue>(`/api/claiming/unmatched?${q}`)
      .then((d) => {
        setData(d);
        // The server clamps a page past the end to the last real one, so the
        // control follows it rather than arguing with it.
        if (d.page !== page) setPage(d.page);
      })
      .catch((e) => {
        setFailed(true);
        toast.error(errorText(e, "The unmatched payments could not be read."));
      });
  }, [toast, page, perPage, currency]);
  useEffect(load, [load]);

  useEffect(() => {
    api.get<Crossing>("/api/claiming/crossing")
      .then(setCrossing)
      .catch(() => { /* the queue is the page; this sits beside it */ });
  }, []);

  useEffect(() => {
    api.get<Why>("/api/claiming/unmatched/why")
      .then(setWhy)
      .catch(() => { /* the queue is the page; the diagnosis is beside it */ });
  }, []);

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

  /** Say yes to one funder settling another's claim.
   *
   *  Sent with `across_schemes` because the server refuses it otherwise, and
   *  rightly: a payment landing on the wrong funder's claim settles somebody
   *  else's debt and takes the money off the wrong patient's balance. This is
   *  the screen where both names are in front of a person, which is the only
   *  place that decision can honestly be made. */
  async function authorise(row: Crossed) {
    try {
      await api.post(`/api/claiming/unmatched/${row.line_id}/attach`,
                     { claim_id: row.claim_id, across_schemes: true });
      toast.ok(`${inCurrency(row.currency, row.paid)} from ${row.paid_by} is `
        + `against ${row.claim_number}, which is ${row.claimed_from}'s.`);
      const fresh = await api.get<Crossing>("/api/claiming/crossing");
      setCrossing(fresh);
      load();
    } catch (e) {
      toast.error(errorText(e, "That could not be authorised."));
    }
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
        title="Payments to Match"
        hint="Money that has arrived and is against no claim, so the claim still reads as unpaid"
        count={data ? data.total : undefined}
        take={
          /* THE ADVICE ARRIVES AS A PDF ON WHATSAPP. A pharmacy that can only
             consume feeds keys four hundred lines by hand every month and
             makes four hundred chances to mistype a figure money depends on.
             Refused where the lines do not add up to the funder's own stated
             total, because a short read is worse than no read. */
          <>
            {/* THE SWEEP, WHICH HAD NO WAY IN. The strategies run on import,
                so adding one improves every future advice and nothing already
                on the books. It previews first: attaching a payment moves a
                claim's settled figure and takes it off the chase list, and
                doing that to three thousand rows unseen is not recoverable. */}
            <BusyButton className="btn secondary" busyLabel="Looking…"
                        onClick={sweep}>
              <MagicWand size={14} weight="bold" /> Match what is here
            </BusyButton>
            <label className="btn secondary cm-upload">
              <UploadSimple size={14} weight="bold" /> Import an advice
              <input type="file" hidden
                     accept="application/pdf,.xlsx,.xls,
                             application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                     onChange={(e) => {
                       const chosen = e.target.files?.[0];
                       e.target.value = "";
                       if (chosen) void importAdvice(chosen);
                     }} />
            </label>
          </>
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
        {/* ONLY WHEN THERE ARE ANY. A tab that is always empty is a tab
            somebody stops looking at, and then does not look at it on the day
            it is not. */}
        {crossing && crossing.total > 0 && (
          <button type="button" role="tab" aria-selected={tab === "crossing"}
                  className={tab === "crossing" ? "on" : ""}
                  onClick={() => setTab("crossing")}>
            One scheme paying another ({crossing.total})
          </button>
        )}
      </div>

      {/* WHAT A SWEEP WOULD DO, BEFORE IT DOES IT. Broken down by the
          strategy that would have matched each, because "patient name and
          date" is a very different claim from "our own claim number" and
          somebody authorising three thousand of them should see which. */}
      {sweepPlan && (
        <div className="card cm-plan">
          <div className="cm-plan-said">
            <b>
              {sweepPlan.would_match} of {sweepPlan.considered} payments can be
              matched by rule, worth {sweepPlan.amount.toLocaleString()}.
            </b>
            <ul className="cm-plan-rules">
              {sweepPlan.by_rule.map((r) => (
                <li key={r.rule}>
                  <b>{r.lines}</b> by {r.how}
                  <span className="muted"> · {r.amount.toLocaleString()}</span>
                </li>
              ))}
            </ul>
            {sweepPlan.across_schemes > 0 && (
              <p className="muted">
                {sweepPlan.across_schemes} more look right but are one scheme
                paying another's claim. Those are left for a person, one at a
                time, where both names are in front of them.
              </p>
            )}
          </div>
          <div className="cq-acts">
            <button className="btn secondary" onClick={() => setSweep(null)}>
              <X size={14} weight="bold" /> Leave them
            </button>
            <BusyButton className="btn primary" busyLabel="Matching…"
                        onClick={confirmSweep}>
              <Check size={14} weight="bold" /> Match them
            </BusyButton>
          </div>
        </div>
      )}

      {/* WHAT A SPREADSHEET WAS READ AS, BEFORE A PENNY OF IT IS SAVED. */}
      {preview && (
        <div className="card cm-plan">
          <div className="cm-plan-said">
            <b>
              {preview.report.lines} payments read from {preview.file.name},
              worth {preview.report.total_paid.toLocaleString()}.
            </b>
            <ul className="cm-plan-rules">
              {preview.report.sheets.map((s) => (
                <li key={s.sheet}>
                  {s.lines > 0 ? (
                    <>
                      <b>{s.sheet}</b>: {s.lines} lines
                      {s.currency ? ` in ${s.currency}` : ""}, claimed
                      {" "}{s.total_claimed.toLocaleString()}, paid
                      {" "}{s.total_paid.toLocaleString()}
                      <div className="muted">
                        read as: {[...new Set(Object.values(s.mapping))]
                          .join(", ")}
                      </div>
                    </>
                  ) : (
                    <>
                      <b>{s.sheet}</b>
                      <div className="muted">skipped — {s.why_skipped}</div>
                    </>
                  )}
                </li>
              ))}
            </ul>
          </div>
          <div className="cq-acts">
            <button className="btn secondary" onClick={() => setPreview(null)}>
              <X size={14} weight="bold" /> Not this
            </button>
            <BusyButton className="btn primary" busyLabel="Importing…"
                        onClick={confirmImport}>
              <Check size={14} weight="bold" /> Import them
            </BusyButton>
          </div>
        </div>
      )}

      {tab === "done" && (
        <>
          {done === null && (
            <div ref={settled.anchor}>
              {/* Cards, because that is what a settled match is drawn as — a
                  figure, the claim it went to, and how it was matched. */}
              <CardListSkeleton rows={settled.rows} lines={1} />
            </div>
          )}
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

      {tab === "crossing" && crossing && (
        <>
          <div className="alert">
            <b>{crossing.says}</b>
            <p className="muted">
              These are not mistakes. A group pays for its subsidiary's
              members, a scheme settles its own ZiG arm's claims out of the USD
              account, two funders share an administrator and one pays for
              both. The reconciler treats a different funder as evidence
              against a match, which is right as a default and wrong as a rule
              — the money is real and the claim is real.
            </p>
          </div>

          {crossing.payments.map((row) => (
            <section className="card cm-line" key={row.line_id}>
              <div className="cm-head">
                <div className="cm-said">
                  <b className="cm-amount">
                    {inCurrency(row.currency, row.paid)}
                  </b>
                  <span className="muted">
                    {row.paid_by} paid it
                    {row.payment_date ? ` on ${fmtDate(row.payment_date)}` : ""}
                  </span>
                  <EntityLink to={`/remittances/${row.remittance_id}`}>
                    {row.remittance_number || "the advice"}
                  </EntityLink>
                </div>
                <BusyButton className="btn" onClick={() => authorise(row)}>
                  Yes, it settles this claim
                </BusyButton>
              </div>

              <table className="dt sub">
                <tbody>
                  <tr>
                    <td>The claim</td>
                    <td>
                      <EntityLink kind="claim" id={row.claim_id}>
                        {row.claim_number}
                      </EntityLink>
                      {" for "}
                      {row.patient_id ? (
                        <EntityLink kind="patient" id={row.patient_id}>
                          {row.patient}
                        </EntityLink>
                      ) : row.patient}
                    </td>
                    <td className="num">
                      {inCurrency(row.currency, row.claimed)}
                    </td>
                  </tr>
                  <tr>
                    <td>Claimed from</td>
                    <td>
                      {row.claimed_from_id ? (
                        <EntityLink kind="scheme" id={row.claimed_from_id}>
                          {row.claimed_from}
                        </EntityLink>
                      ) : row.claimed_from}
                    </td>
                    <td className="num">
                      <span className="badge warn">{row.says}</span>
                    </td>
                  </tr>
                </tbody>
              </table>

              {/* WHY IT IS BEING OFFERED, so the decision is made on evidence
                  rather than on the screen's say-so. */}
              <ul className="cm-plan-rules">
                {row.agrees.map((said, i) => <li key={i}>{said}</li>)}
              </ul>
            </section>
          ))}
        </>
      )}

      {tab === "waiting" && (<>

      {/* WHY THE QUEUE IS WAITING, which is the thing the count could not say.
          "3,481 waiting" tells a pharmacist to start clicking. This tells them
          which pile is theirs and which is somebody else's problem — and on
          this pharmacy's data the answer is that none of it is theirs, which
          is worth one line rather than three thousand clicks. */}
      {why && why.considered > 0 && (
        <div className={`alert ${why.actionable ? "info" : "warn"}`}>
          {/* ONE CHILD, BECAUSE AN ALERT IS A ROW.
              `.alert` lays its children out in a row, so that an icon and a
              sentence sit beside each other. The sentence and this table were
              two children, so they became two columns - and the table, being
              full-width, was drawn straight through the sentence. The words
              "0 of 2 waiting payments are worth somebody's time" were printed
              on top of a column of figures. Stacked in one child, they are a
              sentence and the table under it, which is what they are. */}
          <div className="cm-why-said">
          <b>{why.says}</b>
          <table className="dt cm-why">
            <tbody>
              {why.reasons.map((r) => (
                <tr key={r.reason}>
                  <td className="num">{r.lines.toLocaleString()}</td>
                  <td>{r.words}</td>
                  <td className="num">{r.amount.toLocaleString()}</td>
                  <td>
                    <span className="clip-2" title={r.example}>
                      {r.example}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          </div>
        </div>
      )}

      {/* WHICH MONEY. The backlog holds USD and ZWG payments and the two are
          never summed; worse, sorting a mixed list by amount puts every ZWG
          line above every USD one because the number is bigger, so "worst
          first" stopped meaning anything. Drawn only where there is more than
          one currency to choose between. */}
      {data && data.currencies.length > 1 && (
        <div className="toolbar">
          <CurrencySwitch currencies={data.currencies} value={currency}
                          onChange={(c) => { setCurrency(c); setPage(1); }} />
          <span className="muted">
            {currency
              ? `${data.total.toLocaleString()} ${currency} payments waiting`
              : `${data.total.toLocaleString()} payments waiting, in `
                + `${data.currencies.length} currencies`}
          </span>
        </div>
      )}

      {/* THE SHAPE THAT IS COMING, AND ENOUGH OF IT.
          This was a four column table skeleton standing in front of a stack of
          cards — a different shape, not a close one. And it asked for six rows
          in front of a list that returns fifty, so the page tripled in height
          the moment the answer landed, which is the surprise a skeleton exists
          to prevent. `.cm-line` measures 92px, so the count comes from the
          space between here and the bottom of the window. */}
      {data === null && !failed && (
        <div ref={waiting.anchor}>
          <CardListSkeleton rows={waiting.rows} lines={1} />
        </div>
      )}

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

      {(data?.lines ?? []).map((line) => (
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
              {candidates === null && (
                // Bounded on purpose: `candidates_for` returns at most a
                // handful of suggestions, so three stands in for all of them.
                <CardListSkeleton rows={3} lines={1} head={false} />
              )}
              {candidates?.length === 0 && (
                <p data-said className="muted">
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
                    <EntityLink kind="patient" id={c.patient_id}>
                      {c.patient}
                    </EntityLink>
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
      {tab === "waiting" && data && (
        <Pager page={data.page} pageCount={data.pages}
               from={(data.page - 1) * data.per_page + (data.total ? 1 : 0)}
               to={Math.min(data.page * data.per_page, data.total)}
               total={data.total} perPage={data.per_page} noun="payments"
               onPage={setPage}
               onPerPage={(n) => { setPerPage(n); setPage(1); }} />
      )}
      </>)}
    </>
  );
}
