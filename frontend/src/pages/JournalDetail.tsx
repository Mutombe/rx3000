/** One journal entry, in full.
 *
 *  The page an accountant reaches by clicking a figure that looked wrong. It
 *  shows every line, what caused the entry, and — where the cause was a sale or
 *  a credit note — links straight back to it, so the trail runs both ways:
 *  ledger → transaction as readily as transaction → ledger.
 *
 *  Reversal is the only edit. A posted entry is never changed, so the button
 *  says "Reverse", not "Edit", and asks for a reason that goes on the record.
 */
import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { api, fmtDate, fmtDateTime, money, errorText  , sentence} from "../api";
import ModalClose from "../components/ModalClose";
import RecordPage from "../components/RecordPage";
import { EntityLink } from "../components/Filters";
import { FormSkeleton, TableSkeleton } from "../components/Skeleton";
import { useToast } from "../components/Toast";
import Th from "../components/Th";
import { ArrowUDownLeft, BookOpen, X } from "@phosphor-icons/react";

interface Line {
  account_code: string; debit: number; credit: number;
  description: string; party_type: string; party_id: number | null;
}
interface Entry {
  id: number; reference: string; period_code: string; entry_date: string;
  description: string; source: string; source_id: number | null;
  status: string; reverses_id: number | null; created_by: string;
  lines: Line[]; total: number;
}

export default function JournalDetail() {
  const { id } = useParams();
  const [entry, setEntry] = useState<Entry | null>(null);
  const [loading, setLoading] = useState(true);
  const [reversing, setReversing] = useState(false);
  const [reason, setReason] = useState("");
  const toast = useToast();

  function load() {
    setLoading(true);
    api.get<Entry>(`/api/ledger/entries/${id}`)
      .then(setEntry)
      .catch((e) => toast.error(errorText(e)))
      .finally(() => setLoading(false));
  }
  useEffect(load, [id]);

  async function reverse() {
    const res = await api
      .post<{ reversal: Entry }>(`/api/ledger/entries/${id}/reverse`, { reason })
      .catch((e) => { toast.error(errorText(e)); return null; });
    if (!res) return;
    toast.ok(`Reversed by ${res.reversal.reference}.`);
    setReversing(false);
    setReason("");
    load();
  }

  if (loading && !entry) {
    return (
      <div className="page">
        <FormSkeleton fields={3} />
        <TableSkeleton cols={5} />
      </div>
    );
  }
  if (!entry) return <div className="page"><p className="muted pad">Not found.</p></div>;

  const debits = entry.lines.reduce((n, l) => n + l.debit, 0);
  const credits = entry.lines.reduce((n, l) => n + l.credit, 0);

  return (
    <RecordPage
      trail={[{ label: "Dashboard", to: "/" },
              { label: "General ledger", to: "/ledger" },
              { label: entry.reference }]}
      eyebrow="Journal"
      title={<span className="mono">{entry.reference}</span>}
      subtitle={entry.description}
      meta={[
        // A POSTED ENTRY IS NOT EDITED. It is reversed, which is what the
        // button in the corner does, and that is not a limitation of this
        // screen — it is the whole of double entry: an entry that can be
        // changed after posting is a ledger that cannot be relied on, and
        // every period close and every audit downstream assumes it cannot.
        //
        // Said out loud rather than left as a value that looks like all the
        // others and refuses when you reach for it.
        { label: "Entry date", value: fmtDate(entry.entry_date),
          edit: {
            label: "Entry date", current: entry.entry_date,
            refuse: entry.status === "posted"
              ? "This entry is posted. A posted entry is reversed rather than "
                + "changed, which is what the Reverse button does."
              : "The date an entry falls on is set when it is drafted, from "
                + "the journal it belongs to.",
          } },
        { label: "Period", value: entry.period_code, mono: true,
          edit: {
            label: "Period", current: entry.period_code,
            refuse: "The period follows the entry date, so that every entry "
                    + "dated in a month lands in that month's accounts.",
          } },
        { label: "Standing",
          value: entry.status === "posted"
            ? <span className="badge ok">posted</span>
            : <span className="badge warn">{sentence(entry.status)}</span> },
        ...(entry.created_by
          ? [{ label: "Posted by", value: entry.created_by }] : []),
      ]}
      actions={
        entry.status === "posted" ? (
          <button className="btn danger" onClick={() => setReversing(true)}><ArrowUDownLeft size={14} weight="bold" /> 
            Reverse
          </button>
        ) : undefined
      }
    >

      {/* The trail runs both ways: from the ledger back to what caused it. */}
      {entry.source === "sale" && entry.source_id && (
        <p className="muted">
          Raised by <EntityLink to={`/sales/${entry.source_id}`}>this sale</EntityLink>.
        </p>
      )}
      {entry.reverses_id && (
        <p className="alert warn">
          This entry reverses{" "}
          <EntityLink to={`/ledger/entries/${entry.reverses_id}`}>
            journal {entry.reverses_id}
          </EntityLink>
          .
        </p>
      )}

      <div className="dt-scroll">
        <table className="dt">
          <thead>
            <tr>
              <Th>Account</Th><Th>Description</Th><Th>Party</Th>
              <Th className="num">Debit</Th><Th className="num">Credit</Th>
            </tr>
          </thead>
          <tbody>
            {entry.lines.map((l, i) => (
              <tr key={i}>
                <td className="mono">{l.account_code}</td>
                <td>{l.description || <span className="muted">None</span>}</td>
                <td>
                  {l.party_type ? (
                    <>
                      {l.party_type}
                      {l.party_id ? ` #${l.party_id}` : ""}
                    </>
                  ) : (
                    /* An unattributed line on a control account is what makes a
                       subledger stop reconciling — worth naming, not blanking. */
                    <span className="muted">Unattributed</span>
                  )}
                </td>
                <td className="num">{l.debit ? money(l.debit) : "none"}</td>
                <td className="num">{l.credit ? money(l.credit) : "none"}</td>
              </tr>
            ))}
            <tr className="total-row">
              <td colSpan={3}>Totals</td>
              <td className="num">{money(debits)}</td>
              <td className="num">{money(credits)}</td>
            </tr>
          </tbody>
        </table>
      </div>

      {reversing && (
        <div className="modal-backdrop" onClick={() => setReversing(false)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <ModalClose onClose={() => setReversing(false)} />
            <h2>Reverse {entry.reference}</h2>
            <p className="muted">
              A posted entry is never edited or deleted. Reversing posts its mirror
              with today's date, so the correction is visible as a correction rather
              than history being rewritten.
            </p>
            <label>
              Reason
              <input
                value={reason}
                autoFocus
                onChange={(e) => setReason(e.target.value)}
                placeholder="Keyed twice"
              />
            </label>
            <div className="modal-actions">
              <button className="btn ghost" onClick={() => setReversing(false)}><X size={14} weight="bold" /> 
                Cancel
              </button>
              <button className="btn danger" onClick={reverse}><BookOpen size={14} weight="bold" /> 
                Post the reversal
              </button>
            </div>
          </div>
        </div>
      )}
    </RecordPage>
  );
}
