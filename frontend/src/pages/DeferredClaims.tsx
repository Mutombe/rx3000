/** Claims held at the counter and not yet sent.
 *
 *  Every row here is money the pharmacy has already dispensed against and not
 *  yet asked anybody for. That is the whole reason the screen exists: a claim
 *  held because the switch was down is invisible until somebody looks, and what
 *  is invisible does not get sent.
 *
 *  "Send everything held" is the action a pharmacy runs when the switch comes
 *  back. One failure does not abort the run — a claim that cannot be sent stays
 *  held and is reported by name, because a batch that stops halfway leaves the
 *  queue in a state nobody can reason about.
 */
import { useEffect, useMemo, useState } from "react";
import SectionNav from "../components/SectionNav";
import { CLAIMING_TABS } from "../reconTabs";
import { api, fmtDateTime, errorText, prefetchRoute } from "../api";
import { inCurrency } from "../money";
import { EntityLink , TableSearch, useSearch } from "../components/Filters";
import RowLink, { RowActions } from "../components/RowLink";
import { useToast } from "../components/Toast";
import { Figure, Refreshable, TableSkeleton } from "../components/Skeleton";
import PageHead from "../components/PageHead";
import ExportButton from "../components/ExportButton";
import Th from "../components/Th";
import { EmptyRow } from "../components/Empty";
import { useRowPicker } from "../hooks/useRowPicker";
import BulkAction from "../components/BulkAction";
import { PaperPlaneTilt } from "@phosphor-icons/react";

interface Deferred {
  id: number;
  claim_number: string;
  sale_id: number;
  sale_number: string;
  patient_id: number | null;
  patient_name: string;
  medical_aid: string;
  amount_claimed: number;
  /** The money the claim is in. Without it the screen can only
   *  guess, and guessing means the base currency. */
  currency?: string;
  patient_liable: number;
  status: string;
  deferred_reason: string;
  deferred_at: string | null;
  created_at: string;
}

interface Summary {
  held: number;
  value_held: number;
  /** Held money, split the way it is actually held. See the router: one
   *  sum across every currency was a figure that could only be read as
   *  dollars. */
  held_by_currency?: { currency: string; held: number; value: number }[];
  oldest_held_at: string | null;
  message: string;
}

interface BatchResult {
  attempted: number;
  submitted: number;
  still_held: number;
  failed: { claim_number: string; reason: string }[];
}

export default function DeferredClaims() {
  const [rows, setRows] = useState<Deferred[]>([]);
  /* A held claim is chased one at a time: a scheme rings, or a patient does,
     and the question is about that claim. The list only grows until each one
     is resolved. */
  const { q, setQ, shown } = useSearch(rows, (c) =>
    [c.claim_number, c.patient_name, c.medical_aid, c.sale_number]);
  const [loading, setLoading] = useState(true);
  const [summary, setSummary] = useState<Summary | null>(null);
  const [summaryUnknown, setSummaryUnknown] = useState(false);
  const toast = useToast();
  const [busy, setBusy] = useState<number | "all" | null>(null);
  const [failures, setFailures] = useState<BatchResult["failed"]>([]);

  function load() {
    api.get<Deferred[]>("/api/claims/deferred").then(setRows)
      .catch((e) => toast.error(errorText(e)))
      .finally(() => setLoading(false));
    api.get<Summary>("/api/claims/deferred/summary")
      .then((s) => { setSummary(s); setSummaryUnknown(false); })
      .catch(() => { setSummary(null); setSummaryUnknown(true); });
  }

  useEffect(load, []);

  async function submit(claim: Deferred) {
    setBusy(claim.id);
        try {
      const sent = await api.post<Deferred>(`/api/claims/${claim.id}/submit`);
      toast.ok(
        `${claim.claim_number} sent. ${sent.status}, `
        + `${inCurrency(claim.currency || "USD", sent.amount_claimed)} claimed.`,
      );
      load();
    } catch (e: any) {
      toast.error(errorText(e));
    } finally {
      setBusy(null);
    }
  }

  async function submitAll() {
    setBusy("all");
        setFailures([]);
    try {
      const res = await api.post<BatchResult>("/api/claims/deferred/submit-all", {
        limit: 200,
      });
      toast.ok(
        `${res.submitted} of ${res.attempted} sent.` +
          (res.still_held ? ` ${res.still_held} could not be sent and stay held.` : ""),
      );
      setFailures(res.failed);
      load();
    } catch (e: any) {
      toast.error(errorText(e));
    } finally {
      setBusy(null);
    }
  }

  const headline = useMemo(() => {
    // Blank rather than "Every claim has been sent", which is what the line
    // below would otherwise assert about money nobody has claimed.
    if (summaryUnknown) return "What is held could not be read.";
    if (!summary) return "";
    if (!summary.held) return "Nothing is held. Every claim has been sent.";
    return summary.message;
  }, [summary, summaryUnknown]);

  /* Ticks, the bar and the export. The rows passed are the ones ON
     SCREEN, so a filter or a page turn drops the ticks for anything
     that left; see hooks/useRowPicker.tsx. */
  /* "Send everything held" is the run for when the switch comes back. This is
     the other half of it: one scheme is answering and three are not, so the
     claims for that scheme get ticked and sent, and the rest stay held. The
     page already knew how to send one and how to send the lot, and had no way
     to say which ones. */
  const pick = useRowPicker(shown ?? [], (c) => c.id, {
    noun: "deferred claim",
    actions: (picked, picker) => (
      <BulkAction rows={picked} label="Send now"
                  icon={<PaperPlaneTilt size={14} weight="bold" />}
                  plan={{
                    each: (c) => api.post(`/api/claims/${c.id}/submit`),
                    name: (c) => c.claim_number,
                    ok: (n) => `${n} claim${n === 1 ? "" : "s"} sent.`,
                    refused: "could not be sent and stay held",
                    after: load,
                    settle: picker.keepOnly,
                  }} />
    ),
  });
  return (
    <div className="page">
      <PageHead
        title="Claims held"
        sub={headline}
        count={<><Figure ready={!loading} w="3ch">{!loading && rows.length}</Figure>{" "}held</>}
        // What is stuck and why, which is what a pharmacy takes to the funder
        // when the same rejection keeps arriving.
        take={<ExportButton dataset="claims" />}
        primary={rows.length ? (
          <button className="btn primary" disabled={busy !== null} onClick={submitAll}>
            {busy === "all" ? "Sending…" : `Send everything held (${rows.length})`}
          </button>
        ) : undefined}
      />

      {/* The family this page belongs to. It used to sit in the
          page's action slot beside a primary button, and on Authorisations
          beside a search box as well, so three different kinds of control
          shared one corner and wrapped the header to 176px against 76 on an
          ordinary page. Navigation is not an action. */}
      <SectionNav tabs={CLAIMING_TABS} end="/claiming" />

      {failures.length > 0 && (
        <div className="alert warn">
          <strong>Still held:</strong>
          <ul>
            {failures.map((f) => (
              <li key={f.claim_number}>
                {f.claim_number}: {f.reason}
              </li>
            ))}
          </ul>
        </div>
      )}

      {/* Only once the list is actually in hand. Held claims are money nobody
          has asked for yet, and telling a pharmacy there are none while the
          request is still out is the one wrong answer this screen can give. */}
      {!loading && !rows.length ? (
        <p data-said className="muted pad">
          Nothing held. Claims land here when the switch is unreachable or a member's
          card is not present. The medicine goes out, and the claim waits.
        </p>
      ) : (
        <div className="dt-scroll">
          {/* The search comes before the ghost table rather than inside
              it: the field and its placeholder are the same on every visit
              and can be typed into before a row has landed. Only the count
              beside them is fetched. */}
          <TableSearch ready={!loading} value={q} onChange={setQ}
                       placeholder="Find a claim, a patient or a scheme…"
                       shown={shown.length} total={rows.length} />
          <Refreshable
            loading={loading}
            hasData={rows.length > 0}
            skeleton={<TableSkeleton cols={8}
              headers={["", "Claim", "Sale", "Patient", "Scheme", "Value",
                        "Why it is held", ""]} />}
          >
          <table className="dt dt-wider">
            <thead>
              <tr>
              {pick.head}
                <Th>Claim</Th>
                <Th>Sale</Th>
                <Th>Patient</Th>
                <Th>Scheme</Th>
                <Th className="num">Value</Th>
                <Th className="col-why wrap-cell">Why it is held</Th>
                <th className="actions" />
              </tr>
            </thead>
            <tbody>
              {shown.map((c) => (
                <RowLink key={c.id} to={`/claims/${c.id}`}
                         prefetch={prefetchRoute}>
                {pick.cell(c)}
                  <td className="mono"><EntityLink kind="claim" id={c.id}>{c.claim_number}</EntityLink></td>
                  <td>
                    <EntityLink to={`/sales/${c.sale_id}`}>{c.sale_number}</EntityLink>
                  </td>
                  <td>
                    {c.patient_id ? (
                      <EntityLink to={`/patients/${c.patient_id}`}>
                        {c.patient_name}
                      </EntityLink>
                    ) : (
                      <span className="muted">None</span>
                    )}
                  </td>
                  <td>{c.medical_aid || <span className="muted">None</span>}</td>
                  {/* IN THE MONEY IT IS IN. `money()` falls back to the
                      BASE symbol when it is not told one, so a held ZWG
                      claim of 6,370.00 rendered as "$6,370.00" on a list
                      beside USD claims of forty dollars - which is the
                      "ZiG figures displaying as USD" the dispensary
                      reported. `inCurrency` writes US$1,234.56 or
                      ZWG 6,370.00 and never guesses. */}
                  <td className="num">
                    {inCurrency(c.currency || "USD", c.amount_claimed)}
                  </td>
                  <td>
                    {c.deferred_reason}
                    {c.deferred_at && (
                      <div className="muted small">held {fmtDateTime(c.deferred_at)}</div>
                    )}
                  </td>
                  <RowActions>
                    <button
                      className="btn secondary sm"
                      disabled={busy !== null}
                      onClick={() => submit(c)}
                    >
                      {busy === c.id ? "Sending…" : "Send now"}
                    </button>
                  </RowActions>
                </RowLink>
              ))}
              {shown.length === 0 && (
                <EmptyRow cols={6} title="No claim is waiting to be sent">
                  A claim lands here when the scheme could not be reached at
                  the counter. An empty list means every one of them has gone.
                </EmptyRow>
              )}
            </tbody>
                {pick.bar}
      </table>
          </Refreshable>
        </div>
      )}
    </div>
  );
}
