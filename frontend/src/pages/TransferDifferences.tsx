/**
 * Lines where the two counts disagree, and how they end.
 *
 * WHY IT IS ONE PAGE FOR EVERYBODY
 *
 * The user's sentence was that the receiving branch notices the difference
 * "but might get in trouble". The answer to that is not softer wording on a
 * screen only they can see - it is that both shops and head office read the
 * SAME row with the SAME sentence on it. A difference one side can see and
 * the other cannot is a difference the other side finds out about at
 * stocktake, which is where the trouble actually comes from.
 *
 * So the server sends each row with a `says` line it built from the two
 * numbers, and this page prints that line rather than composing its own. Two
 * screens that describe the same disagreement differently are how an
 * argument starts.
 *
 * THREE STATES, AND THEY ARE DIFFERENT ACTS
 *
 *   open       nobody has said anything yet
 *   answered   the sending branch has said what they think happened
 *   settled    somebody decided which count stands and where it goes
 *
 * Answering is not settling. The sending branch explaining a difference does
 * not get to close it, and whoever settles it sees the explanation first.
 */
import {
  ArrowsLeftRight, CheckCircle, Scales,
} from "@phosphor-icons/react";
import React, { useCallback, useEffect, useState } from "react";

import { useToast } from "../components/Toast";
import { api, errorText, money } from "../api";
import { useSession } from "../session";
import InfoHint from "../components/InfoHint";

type Difference = {
  id: number;
  note_id: number;
  reference: string;
  from_branch: string;
  to_branch: string;
  from_branch_id: number | null;
  to_branch_id: number | null;
  product: string;
  sent: number;
  counted: number;
  difference: number;
  kind: string;
  status: string;
  counted_note: string;
  answer: string;
  settlement: string;
  raised_at: string;
  worth: number;
  /** Built by the server from the two numbers. Both sides see this sentence. */
  says: string;
};

export default function TransferDifferences() {
  const toast = useToast();
  const { can } = useSession();
  const [rows, setRows] = useState<Difference[] | null>(null);
  const [showSettled, setShowSettled] = useState(false);
  const [open, setOpen] = useState<number | null>(null);
  const [words, setWords] = useState("");
  const [carrier, setCarrier] = useState<"sender" | "receiver">("sender");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const got = await api.get<{ discrepancies: Difference[] }>(
        `/api/transfers/discrepancies${showSettled ? "?settled=true" : ""}`);
      setRows(got.discrepancies ?? []);
    } catch {
      setRows([]);
    }
  }, [showSettled]);

  useEffect(() => { load(); }, [load]);

  function begin(row: Difference) {
    setOpen(row.id);
    // NEVER prefilled with the previous answer, and never with a suggestion.
    // A box that already contains words is a box people press past.
    setWords("");
    setCarrier("sender");
  }

  async function answer(row: Difference) {
    if (!words.trim() || busy) return;
    setBusy(true);
    try {
      await api.post(`/api/transfers/discrepancies/${row.id}/answer`,
                     { said: words.trim() });
      toast.ok("Recorded, and both shops can see it.");
      setOpen(null);
      load();
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  async function settle(row: Difference) {
    if (!words.trim() || busy) return;
    setBusy(true);
    try {
      const got = await api.post<{ message: string }>(
        `/api/transfers/discrepancies/${row.id}/settle`,
        {
          settlement: words.trim(),
          // The server defaults to the sending branch when this is left out,
          // so "sender" sends nothing rather than restating the default.
          ...(carrier === "receiver" && row.to_branch_id
            ? { carried_by_branch_id: row.to_branch_id }
            : {}),
        });
      toast.ok(got.message || "Settled.");
      setOpen(null);
      load();
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  const maySettle = can("stock.settle_transfer");

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>
            <Scales size={22} /> Differences between branches
            <InfoHint label="What this page is">
              Lines where what one shop recorded as sent and what the other
              counted do not match. Both shops see every row here.
            </InfoHint>
          </h1>
        </div>
        <button
          className={`btn ghost${showSettled ? " is-on" : ""}`}
          onClick={() => setShowSettled((o) => !o)}
        >
          {showSettled ? "Showing settled too" : "Show settled too"}
        </button>
      </div>

      {rows === null ? (
        <div className="card">
          {[0, 1].map((i) => (
            <div className="diff-row" key={i}>
              <span className="sk sk-line" style={{ width: "60%" }} />
              <span className="sk sk-line" style={{ width: "38%" }} />
            </div>
          ))}
        </div>
      ) : rows.length === 0 ? (
        <div className="card">
          <div className="empty">
            <CheckCircle size={30} />
            <h3>Nothing is in disagreement</h3>
            <p>
              Every transfer that has been counted in matched what the sending
              branch recorded.
            </p>
          </div>
        </div>
      ) : (
        rows.map((row) => (
          <section className="card diff" key={row.id}>
            <header className="diff-head">
              <div>
                <h2>{row.product}</h2>
                {/* The server's sentence, not one composed here. */}
                <p className="diff-says">{row.says}</p>
              </div>
              <div className="diff-figures">
                <span className={`diff-gap${row.difference < 0 ? " short" : " over"}`}>
                  {row.difference > 0 ? "+" : ""}{row.difference}
                </span>
                <span className="muted">{money(row.worth)}</span>
              </div>
            </header>

            <div className="diff-meta">
              <span><b>Note</b> {row.reference}</span>
              <span><b>From</b> {row.from_branch}</span>
              <span><b>To</b> {row.to_branch}</span>
              <span>
                <b>Status</b>{" "}
                {row.status === "open" ? "Nobody has said anything yet"
                  : row.status === "answered" ? `${row.from_branch} has answered`
                    : "Settled"}
              </span>
            </div>

            {row.counted_note && (
              <p className="diff-said">
                <b>What the counter noted</b> {row.counted_note}
              </p>
            )}
            {row.answer && (
              <p className="diff-said">
                <b>What {row.from_branch} said</b> {row.answer}
              </p>
            )}
            {row.settlement && (
              <p className="diff-said">
                <b>Decision</b> {row.settlement}
              </p>
            )}

            {row.status !== "settled" && (
              open === row.id ? (
                <div className="diff-act">
                  <label>
                    {row.status === "open"
                      ? "What do you think happened?"
                      : "Which count stands, and why?"}
                    <textarea
                      rows={2}
                      value={words}
                      onChange={(e) => setWords(e.target.value)}
                      placeholder=""
                    />
                  </label>

                  {maySettle && (
                    <label className="diff-carrier">
                      Which branch carries the difference
                      <span className="btn-row">
                        <button
                          className={`btn ghost${carrier === "sender" ? " is-on" : ""}`}
                          onClick={() => setCarrier("sender")}
                        >
                          {row.from_branch}
                        </button>
                        <button
                          className={`btn ghost${carrier === "receiver" ? " is-on" : ""}`}
                          onClick={() => setCarrier("receiver")}
                        >
                          {row.to_branch}
                        </button>
                      </span>
                      <small className="muted">
                        A hub picking for a dozen shops carries its own picking
                        errors, so this starts on the sending branch. A loss on
                        the road is a reason to move it.
                      </small>
                    </label>
                  )}

                  <div className="btn-row">
                    <button className="btn ghost" onClick={() => setOpen(null)}>
                      Cancel
                    </button>
                    <button
                      className="btn"
                      disabled={!words.trim() || busy}
                      onClick={() => answer(row)}
                    >
                      Record what I think happened
                    </button>
                    {maySettle && (
                      <button
                        className="btn primary"
                        disabled={!words.trim() || busy}
                        onClick={() => settle(row)}
                      >
                        <ArrowsLeftRight size={14} weight="bold" /> Settle it
                      </button>
                    )}
                  </div>
                </div>
              ) : (
                <div className="btn-row">
                  <button className="btn ghost" onClick={() => begin(row)}>
                    {row.status === "open" ? "Say what happened" : "Settle it"}
                  </button>
                </div>
              )
            )}
          </section>
        ))
      )}
    </div>
  );
}
