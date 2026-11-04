/**
 * Counting a transfer in: the screen this whole piece of work exists for.
 *
 * WHAT IT REPLACES
 *
 * A confirm dialog. "Receive 10 x Stopayne?", one button, and a request that
 * said "all of it". Somebody holding nine boxes could confirm ten or do
 * nothing, and both ended with them looking wrong at the next stocktake.
 *
 * THE INPUT IS BLANK, AND THAT IS THE DESIGN
 *
 * It is never prefilled with the sent figure. Prefilling is how a receiver
 * "confirms" a count they never did - the number is already right, the button
 * is already there, and the control becomes a formality. This is the one
 * decision on this screen that determines whether anything else here is worth
 * building.
 *
 * "Same as sent" exists per line and for the whole sheet, so the ordinary
 * case - everything arrived - is one press. But it is an ACT somebody takes,
 * not a default they fail to notice.
 *
 * AND NOTHING ON IT ACCUSES ANYBODY
 *
 * The button says "Record this count". A line that does not match says two
 * counts disagree. There is no word for shortage, missing or discrepancy
 * anywhere a person can see, because the person reading this screen is
 * usually the one who would be blamed.
 */
import {
  ArrowLeft, Check, ClipboardText, Printer, Warning,
} from "@phosphor-icons/react";
import React, { useEffect, useMemo, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";

import { api, errorText, currentCurrency } from "../api";
import { letterhead } from "../letterhead";
import { printReceiptNote, printTransferNote } from "../transferPaper";

type Line = {
  id: number;
  product_id: number;
  product: string;
  stock_code: string;
  pack_size: number;
  sent: number;
  counted: number | null;
  on_shelf: number;
  status: string;
  cost: number | null;
  retail: number | null;
};

type Note = {
  id: number;
  reference: string;
  status: string;
  from_branch: string;
  to_branch: string;
  station_no: string;
  order_no: string;
  notes: string;
  driver_name: string;
  vehicle_registration: string;
  company_reference: string;
  security_signed_by: string;
  despatched_at: string | null;
  counted_at: string | null;
  raised_by: string;
  counted_by: string;
  lines: Line[];
};

export default function CountTransferIn() {
  const { id } = useParams();
  const navigate = useNavigate();
  const [note, setNote] = useState<Note | null>(null);
  const [missing, setMissing] = useState("");
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState("");

  // Kept as strings, not numbers. A number state cannot hold "not counted
  // yet" apart from nought, and that distinction is the point of the screen.
  const [counts, setCounts] = useState<Record<number, string>>({});
  const [whys, setWhys] = useState<Record<number, string>>({});

  useEffect(() => {
    let alive = true;
    (async () => {
      try {
        const got = await api.get<Note>(`/api/transfers/notes/${id}`);
        if (alive) setNote(got);
      } catch (e: any) {
        if (alive) setMissing(errorText(e, "That note could not be opened."));
      }
    })();
    return () => { alive = false; };
  }, [id]);

  const lines = note?.lines ?? [];

  const state = useMemo(() => {
    let entered = 0;
    let disagreeing = 0;
    for (const line of lines) {
      const raw = (counts[line.id] ?? "").trim();
      if (raw === "") continue;
      entered += 1;
      if (Number(raw) !== line.sent) disagreeing += 1;
    }
    return { entered, disagreeing, all: entered === lines.length };
  }, [counts, lines]);

  function set(lineId: number, value: string) {
    // Digits only, and no sign. A negative arrival is not a thing, and a
    // typed minus reaching the server as a count is a stock figure going the
    // wrong way.
    const cleaned = value.replace(/[^0-9]/g, "");
    setCounts((was) => ({ ...was, [lineId]: cleaned }));
  }

  function sameAsSent(line: Line) {
    setCounts((was) => ({ ...was, [line.id]: String(line.sent) }));
  }

  function allSameAsSent() {
    const next: Record<number, string> = {};
    for (const line of lines) next[line.id] = String(line.sent);
    setCounts(next);
  }

  async function record() {
    if (!state.all || busy) return;
    setBusy(true);
    setSaid("");
    try {
      const got = await api.post<{ says: string; disagreements: number }>(
        `/api/transfers/notes/${id}/count`,
        {
          counts: Object.fromEntries(
            lines.map((l) => [l.id, Number(counts[l.id])])),
          notes: Object.fromEntries(
            Object.entries(whys).filter(([, v]) => v.trim() !== "")),
        });
      setSaid(got.says || "Counted.");
      // Reloaded rather than navigated away: the sentence about what did not
      // match is the thing somebody needs to read, and a page that vanishes
      // takes it with it.
      const again = await api.get<Note>(`/api/transfers/notes/${id}`);
      setNote(again);
    } catch (e: any) {
      setSaid(errorText(e, "That count could not be recorded."));
    } finally {
      setBusy(false);
    }
  }

  /**
   * The paper. Two documents, not one button: the note that travelled with
   * the van and the receipt for what was counted off it are different
   * records, and a branch keeps both.
   */
  async function paper(which: "sent" | "received") {
    if (!note) return;
    const head = await letterhead();
    const { symbol, decimals } = currentCurrency();
    const money = (v: number) =>
      `${symbol}${v.toFixed(decimals ?? 2)}`;
    const forPaper = {
      ...note,
      lines: note.lines.map((l) => ({
        stock_code: l.stock_code,
        product: l.product,
        pack_size: l.pack_size,
        sent: l.sent,
        counted: l.counted,
        cost: l.cost ?? undefined,
        retail: l.retail ?? undefined,
      })),
    };
    if (which === "sent") await printTransferNote(head, forPaper, money);
    else await printReceiptNote(head, forPaper);
  }

  if (missing) {
    return (
      <div className="page">
        <div className="card">
          <div className="empty">
            <Warning size={28} />
            <h3>This note could not be opened</h3>
            <p>{missing}</p>
            <button className="btn ghost" onClick={() => navigate("/branches")}>
              <ArrowLeft size={15} /> Back to branches
            </button>
          </div>
        </div>
      </div>
    );
  }

  const done = note !== null && note.status !== "despatched";

  return (
    <div className="page">
      {/* Drawn at once. Only the values that come from the server are ever
          skeletons, and the labels around them never are. */}
      <div className="page-head">
        <div>
          <h1>
            <ClipboardText size={22} />{" "}
            {note ? `Count in ${note.reference}` : "Count in"}
          </h1>
          <p className="muted">
            {note
              ? `Sent from ${note.from_branch} to ${note.to_branch}. `
                + "What you count is what goes on the shelf."
              : "Opening the note…"}
          </p>
        </div>
        <div className="row gap">
          {note && (
            <button className="btn ghost" onClick={() => paper("sent")}>
              <Printer size={15} /> Transfer note
            </button>
          )}
          {done && (
            <button className="btn ghost" onClick={() => paper("received")}>
              <Printer size={15} /> Receipt
            </button>
          )}
          {!done && lines.length > 1 && (
            <button className="btn ghost" onClick={allSameAsSent}>
              <Check size={15} /> Everything as sent
            </button>
          )}
        </div>
      </div>

      {note && (note.driver_name || note.vehicle_registration
                || note.order_no || note.station_no) && (
        <div className="card tn-meta">
          {note.order_no && <span><b>Order</b> {note.order_no}</span>}
          {note.station_no && <span><b>Station</b> {note.station_no}</span>}
          {note.driver_name && <span><b>Driver</b> {note.driver_name}</span>}
          {note.vehicle_registration && (
            <span><b>Vehicle</b> {note.vehicle_registration}</span>
          )}
        </div>
      )}

      {said && (
        <div className="alert ok">{said}</div>
      )}

      <div className="card">
        <table className="dt">
          <thead>
            <tr>
              <th>Stock code</th>
              <th>Description</th>
              <th className="num">Pack</th>
              <th className="num">Sent</th>
              <th className="num count-col">You counted</th>
              <th>Anything to note</th>
            </tr>
          </thead>
          <tbody>
            {note === null ? (
              [0, 1, 2].map((i) => (
                <tr key={i}>
                  {[0, 1, 2, 3, 4, 5].map((c) => (
                    <td key={c}><span className="sk sk-line" /></td>
                  ))}
                </tr>
              ))
            ) : (
              lines.map((line) => {
                const raw = (counts[line.id] ?? "").trim();
                const differs = raw !== "" && Number(raw) !== line.sent;
                return (
                  <tr key={line.id} className={differs ? "row-differs" : ""}>
                    <td className="mono">{line.stock_code || "no code"}</td>
                    <td>{line.product}</td>
                    <td className="num">{line.pack_size}</td>
                    <td className="num">{line.sent}</td>
                    <td className="num count-col">
                      {done ? (
                        <strong>
                          {line.counted === null
                            ? "not counted"
                            : line.counted}
                        </strong>
                      ) : (
                        <div className="count-cell">
                          <input
                            className="count-input"
                            inputMode="numeric"
                            placeholder=""
                            aria-label={`Counted quantity of ${line.product}`}
                            value={counts[line.id] ?? ""}
                            onChange={(e) => set(line.id, e.target.value)}
                          />
                          <button
                            className="linkish"
                            type="button"
                            onClick={() => sameAsSent(line)}
                          >
                            Same as sent
                          </button>
                        </div>
                      )}
                    </td>
                    <td>
                      {done ? (
                        <span className="muted">
                          {line.counted === null
                            ? "Nobody counted this line"
                            : line.counted === line.sent
                              ? "Matched"
                              : "Two counts of this line disagree"}
                        </span>
                      ) : (
                        <input
                          className="field"
                          placeholder={differs
                            ? "What did you find? (optional)"
                            : ""}
                          value={whys[line.id] ?? ""}
                          onChange={(e) => setWhys(
                            (was) => ({ ...was, [line.id]: e.target.value }))}
                        />
                      )}
                    </td>
                  </tr>
                );
              })
            )}
          </tbody>
        </table>
      </div>

      {!done && note !== null && (
        <div className="card sheet-foot">
          <div>
            {state.all ? (
              state.disagreeing > 0 ? (
                <p>
                  <strong>
                    {state.disagreeing} line
                    {state.disagreeing === 1 ? "" : "s"} do not match what was
                    sent.
                  </strong>{" "}
                  Recording this puts what you counted on the shelf and asks{" "}
                  {note.from_branch} what they think happened. Nothing is
                  filed against anybody.
                </p>
              ) : (
                <p>Every line matches what was sent.</p>
              )
            ) : (
              <p className="muted">
                {lines.length - state.entered} line
                {lines.length - state.entered === 1 ? "" : "s"} still to
                count. Enter <strong>0</strong> where none of a line arrived.
              </p>
            )}
          </div>
          <button
            className="btn primary"
            disabled={!state.all || busy}
            onClick={record}
          >
            {busy ? "Recording…" : "Record this count"}
          </button>
        </div>
      )}
    </div>
  );
}
