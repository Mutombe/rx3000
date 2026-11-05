/** The bank statement against the ledger.
 *
 *  This was a tab inside the ledger page, which is where an accountant looks
 *  for it and nowhere near where anybody else does. It is one of five things a
 *  pharmacy reconciles, and the other four were in four other places. Same
 *  screen, lifted out, so it can appear under Reconciliation as well as where
 *  it has always been.
 *
 *  Nothing here posts anything. A bank charge the ledger has never seen is a
 *  real transaction, and inventing a journal entry for it without somebody
 *  looking is how a ledger acquires figures nobody can explain. The output is
 *  a list of things to chase.
 */
import { useState } from "react";
import { api, errorText, fmtDate, money } from "../api";
import BusyButton from "./BusyButton";
import { useToast } from "./Toast";
import { TableSearch, useSearch } from "./Filters";
import { Figure, GhostRows } from "./Skeleton";
import Th from "./Th";
import InfoHint from "./InfoHint";

/** What comes back from `/api/ledger/bank-reconciliation`.
 *
 *  Declared beside the screen that renders it rather than in the shared types
 *  file, because it is the only consumer and one more entry in a 900-line
 *  barrel is a worse place to find it.
 */
export interface BankRecon {
  account_code: string; account_name: string; from: string; to: string;
  statement_lines: number; statement_total: number; matched_count: number;
  matched_total: number; ledger_balance: number;
  unreconciled_difference: number; reconciled: boolean; message: string;
  matched: { line_number: number; date: string; description: string;
             amount: number; matched_by: string; entry_id: number;
             entry_reference: string }[];
  on_statement_only: { line_number: number; date: string; description: string;
                       amount: number; reference: string; suggestion: string }[];
  in_ledger_only: { entry_id: number; entry_reference: string;
                    entry_date: string; description: string; amount: number }[];
}


export default function BankReconcile() {
  const [statement, setStatement] = useState("");
  const [bank, setBank] = useState<BankRecon | null>(null);
  /** Whether a statement has been handed over at all.
   *
   *  Not the same question as whether the answer is back, and the difference is
   *  the whole of the loading behaviour here. Before anybody pastes anything
   *  there is genuinely nothing to show and no frame to draw. From the moment
   *  the file goes up the shape of the answer is known: two lists and four
   *  readings, with their captions and column heads already written below. So
   *  this raises the frame and `bank` fills the figures in. */
  const [asked, setAsked] = useState(false);
  /* The statement lines nothing in the ledger accounts for. This is the list
     somebody works down with the bank statement beside them, looking up one
     description or one amount at a time. */
  const { q, setQ, shown } = useSearch(bank?.on_statement_only ?? [], (l) =>
    [l.description, l.reference, l.suggestion]);
  const toast = useToast();

  async function reconcileBank() {
    setAsked(true);
    setBank(null);
    try {
      setBank(await api.post<BankRecon>("/api/ledger/bank-reconciliation", {
        account_code: "1010", content: statement,
      }));
    } catch (e) {
      // The frame comes back down: a reconciliation that failed has no lists to
      // hold open, and leaving them pulsing would promise an answer that is not
      // coming.
      setAsked(false);
      toast.error(errorText(e, "That statement could not be read."));
    }
  }

  return (
    <>
      <div className="card">
        <div className="card-head">
          <h3>Reconcile the bank
            <InfoHint>
              Paste the statement your bank exported, or open the file. Money
              in and out may be two columns or one signed one. Both are read,
              because asking a pharmacy to reformat a file their own bank
              generated is not a reconciliation procedure.
            </InfoHint>
          </h3>
          <span className="muted small">
            Nothing is posted. This produces a list of things to chase.
          </span>
        </div>
        <div className="field">
          <label>Statement file</label>
          <input type="file" accept=".csv,text/csv,text/plain"
                 onChange={(e) => {
                   const file = e.target.files?.[0];
                   if (!file) return;
                   // Reading the file can fail, and an empty box after choosing
                   // one looks exactly like a file that had nothing in it.
                   file.text()
                     .then(setStatement)
                     .catch(() => toast.error(
                       "That file could not be read. Nothing was loaded. Try "
                       + "saving it again as CSV, or paste it below."));
                 }} />
        </div>
        <div className="field">
          <label>Or paste it</label>
          <textarea rows={6} className="mono" value={statement}
                    onChange={(e) => setStatement(e.target.value)}
                    placeholder="date,description,reference,amount" />
        </div>
        <div className="modal-actions">
          <BusyButton disabled={statement.trim().length < 10}
                      onClick={reconcileBank}>
            Reconcile it
          </BusyButton>
        </div>
      </div>

      {asked && (
        <>
          <div className={`alert ${!bank ? "" : bank.reconciled ? "ok" : "warn"}`}>
            <Figure ready={!!bank} w="46ch">{bank?.message}</Figure>
          </div>
          {/* The four captions are written here and are the same for every
              statement anybody ever pastes, so they are drawn the moment the
              file goes up. Only the money waits. */}
          <div className="wc-bands">
            <div className="wl-stat">
              <b><Figure ready={!!bank} w="9ch">{bank && money(bank.statement_total)}</Figure></b>
              <span>On the statement</span>
            </div>
            <div className="wl-stat">
              <b><Figure ready={!!bank} w="9ch">{bank && money(bank.ledger_balance)}</Figure></b>
              <span>In the ledger</span>
            </div>
            <div className="wl-stat">
              <b>
                <Figure ready={!!bank} w="7ch">
                  {bank && <>{bank.matched_count}/{bank.statement_lines}</>}
                </Figure>
              </b>
              <span>Lines tied up</span>
            </div>
            <div className={`wl-stat${bank && Math.abs(bank.unreconciled_difference) > 0.005 ? " wc-stale" : ""}`}>
              <b><Figure ready={!!bank} w="9ch">{bank && money(bank.unreconciled_difference)}</Figure></b>
              <span>Unreconciled</span>
            </div>
          </div>

          {/* The two lists are the whole point. Anything the bank knows
              about and the ledger does not is money that moved without
              being recorded; anything the ledger knows and the bank does
              not has not cleared, or never will. */}
          <div className="card">
            <div className="card-head">
              <h3>On the statement, not in the ledger</h3>
              <span className="muted small">
                <Figure ready={!!bank} w="3ch">{bank?.on_statement_only.length}</Figure>
                {" to account for"}
              </span>
            </div>
            {/* "Every line is accounted for" is a finding, not a placeholder, so
                it sits after the test for an answer rather than before it. */}
            {bank && bank.on_statement_only.length === 0 ? (
              <div className="empty">
                Every line on the statement is accounted for.
              </div>
            ) : (
              <>
              <TableSearch value={q} onChange={setQ}
                           placeholder="Find a description or a reference…"
                           ready={!!bank}
                           shown={shown.length} total={bank?.on_statement_only.length ?? 0} />
              <table className="dt">
                <thead>
                  <tr>
                    <Th>Date</Th><Th>What the bank calls it</Th>
                    <Th className="num">Amount</Th><Th>Likely</Th>
                  </tr>
                </thead>
                {!bank ? (
                  <GhostRows cols={4} rows={5} secondLine={[1]}
                             widths={["60%", "80%", "50%", "70%"]} />
                ) : (
                <tbody>
                  {shown.map((l) => (
                    <tr key={l.line_number}>
                      <td>{l.date ? fmtDate(l.date) : "No date"}</td>
                      <td>
                        {l.description}
                        {l.reference && (
                          <div className="muted small mono">{l.reference}</div>
                        )}
                      </td>
                      <td className="num">{money(l.amount)}</td>
                      <td className="muted small wrap">{l.suggestion}</td>
                    </tr>
                  ))}
                </tbody>
                )}
              </table>
              </>
            )}
          </div>

          <div className="card">
            <div className="card-head">
              <h3>In the ledger, not on the statement</h3>
              <span className="muted small">
                <Figure ready={!!bank} w="3ch">{bank?.in_ledger_only.length}</Figure>
                {" not cleared"}
              </span>
            </div>
            {bank && bank.in_ledger_only.length === 0 ? (
              <div className="empty">Nothing is outstanding.</div>
            ) : (
              <table className="dt">
                <thead>
                  <tr>
                    <Th>Entry</Th><Th>Dated</Th><Th>Description</Th>
                    <Th className="num">Amount</Th>
                  </tr>
                </thead>
                {!bank ? (
                  <GhostRows cols={4} rows={4}
                             widths={["60%", "60%", "80%", "50%"]} />
                ) : (
                <tbody>
                  {bank.in_ledger_only.map((l) => (
                    <tr key={l.entry_id}>
                      <td className="mono">{l.entry_reference}</td>
                      <td>{fmtDate(l.entry_date)}</td>
                      <td>{l.description}</td>
                      <td className="num">{money(l.amount)}</td>
                    </tr>
                  ))}
                </tbody>
                )}
              </table>
            )}
          </div>

          {(!bank || bank.matched_count > 0) && (
            <div className="card">
              <h3>Tied up</h3>
              <table className="dt">
                <thead>
                  <tr>
                    <Th>Date</Th><Th>Description</Th><Th className="num">Amount</Th>
                    <Th>Entry</Th><Th>Matched on</Th>
                  </tr>
                </thead>
                {!bank ? (
                  <GhostRows cols={5} rows={4}
                             widths={["60%", "80%", "50%", "60%", "50%"]} />
                ) : (
                <tbody>
                  {bank.matched.map((m) => (
                    <tr key={m.line_number}>
                      <td>{m.date ? fmtDate(m.date) : "No date"}</td>
                      <td>{m.description}</td>
                      <td className="num">{money(m.amount)}</td>
                      <td className="mono small">{m.entry_reference}</td>
                      <td>
                        {/* Which rule made the match. A reference is
                            evidence; an amount that happens to agree on a
                            nearby date is a guess, and the difference
                            matters to whoever is checking one. */}
                        <span className={`badge ${m.matched_by === "reference" ? "ok" : "warn"}`}>
                          {m.matched_by === "reference"
                            ? "reference" : "amount and date"}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
                )}
              </table>
            </div>
          )}
        </>
      )}
    </>
  );
}
