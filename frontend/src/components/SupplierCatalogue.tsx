/** Teaching the system what one supplier calls the lines we stock.
 *
 *  WHY A PRICE LIST AND NOT A FORM
 *
 *  A purchase order leaves here with our stock code on it and a wholesaler's
 *  system matches on theirs. Somebody has to put the pairs in, and nobody is
 *  going to type four thousand of them. They already arrive once a month as
 *  the price list the wholesaler sends, keyed on their code with a barcode,
 *  our code or a description beside it.
 *
 *  Paste, because a file is almost always already open in Excel and selecting
 *  it on disk is slower than selecting its contents. Dropped files work too,
 *  for the ones that arrive as attachments nobody opens.
 *
 *  WHAT IS TICKED TO BEGIN WITH, AND WHY THAT IS NOT ALL OF IT
 *
 *  Lines matched on a barcode or on our own stock code are ticked: those are
 *  identifiers and a match is a fact. Lines matched on a name are shown
 *  unticked with what they matched, because "Adco-Dol" and "Adco-Dol Forte"
 *  differ by one word and are different strengths, and a pair recorded against
 *  the wrong preparation is invisible until an order goes out carrying it.
 *
 *  A screen that ticked everything would be read once, trusted, and never read
 *  again — which is the same as not asking.
 */
import { useEffect, useState } from "react";
import { CheckCircle, Warning, X } from "@phosphor-icons/react";

import { api, errorText, money } from "../api";
import ModalClose from "./ModalClose";
import BusyButton from "./BusyButton";
import Select from "./Select";
import { useToast } from "./Toast";

interface Row {
  row: number;
  their_code: string;
  their_name: string;
  their_cost: number;
  their_pack: number;
  product_id: number | null;
  product: string;
  matched_on: string;
  note: string;
  trusted: boolean;
  had_code: string;
  changes_code: boolean;
}

interface Read {
  supplier: string;
  rows: Row[];
  read: number;
  matched: number;
  trusted: number;
  needs_a_look: number;
  unmatched: number;
  message: string;
}

interface Format { handle: string; name: string }

export default function SupplierCatalogue({ supplierId, supplierName, onClose }: {
  supplierId: number;
  supplierName: string;
  onClose: () => void;
}) {
  const [formats, setFormats] = useState<Format[]>([]);
  const [chosen, setChosen] = useState("spreadsheet");
  const [text, setText] = useState("");
  const [said, setSaid] = useState<Read | null>(null);
  const [taking, setTaking] = useState<Set<number>>(new Set());
  const [held, setHeld] = useState<{ held: number; stocked: number } | null>(null);
  const [failed, setFailed] = useState("");
  const [busy, setBusy] = useState(false);
  const toast = useToast();

  useEffect(() => {
    let live = true;
    api.get<{ formats: Format[] }>("/api/order-formats")
      .then((d) => { if (live) setFormats(d.formats ?? []); })
      .catch(() => { /* the built in one is always offered by the server */ });
    api.get<{ held: number; stocked: number }>(
      `/api/suppliers/${supplierId}/catalogue`)
      .then((d) => { if (live) setHeld(d); })
      .catch(() => { if (live) setHeld(null); });
    return () => { live = false; };
  }, [supplierId]);

  async function read() {
    if (!text.trim()) {
      toast.error("There is nothing to read yet.");
      return;
    }
    setBusy(true);
    setFailed("");
    try {
      const answer = await api.post<Read>(
        `/api/suppliers/${supplierId}/catalogue/read`,
        { text, format: chosen });
      setSaid(answer);
      // Ticked where the match is an identifier rather than a resemblance.
      setTaking(new Set(answer.rows.filter((r) => r.trusted).map((r) => r.row)));
    } catch (e) {
      setFailed(errorText(e));
      setSaid(null);
    } finally {
      setBusy(false);
    }
  }

  async function keep() {
    const rows = (said?.rows ?? []).filter((r) => taking.has(r.row)
                                                  && r.product_id);
    if (!rows.length) {
      toast.error("Nothing is ticked, so there is nothing to record.");
      return;
    }
    setBusy(true);
    try {
      const answer = await api.post<{ message: string }>(
        `/api/suppliers/${supplierId}/catalogue`,
        { rows, source: `A price list read on ${new Date().toLocaleDateString()}` });
      toast.ok(answer.message);
      const now = await api.get<{ held: number; stocked: number }>(
        `/api/suppliers/${supplierId}/catalogue`);
      setHeld(now);
      setSaid(null);
      setText("");
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  function tick(row: number) {
    setTaking((was) => {
      const next = new Set(was);
      if (next.has(row)) next.delete(row);
      else next.add(row);
      return next;
    });
  }

  async function dropped(e: React.DragEvent) {
    e.preventDefault();
    const file = e.dataTransfer.files?.[0];
    if (file) setText(await file.text());
  }

  const chosenCount = (said?.rows ?? []).filter(
    (r) => taking.has(r.row) && r.product_id).length;

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal sup-cat" onClick={(e) => e.stopPropagation()}>
        <ModalClose onClose={onClose} />
        <div className="buy-head">
          <div>
            <h2>What {supplierName} calls our lines</h2>
            <p className="muted">
              Their price list, read against what we stock. An order to them
              carries their own catalogue number where we hold it.
            </p>
          </div>
          <button type="button" className="icon-btn" onClick={onClose}
                  aria-label="Close">
            <X size={16} weight="bold" />
          </button>
        </div>

        {held && (
          <p className={`alert ${held.held ? "info" : "warn"}`}>
            {held.held
              ? `We hold their number for ${held.held} of ${held.stocked} line(s) we stock.`
              : `We hold none of their catalogue numbers yet, so every line of `
                + `an order to them goes out with that column blank.`}
          </p>
        )}

        {!said && (
          <>
            <label className="of-pick">
              Their file is
              <Select value={chosen} onChange={setChosen}
                      options={formats.map((f) => ({ value: f.handle,
                                                     label: f.name }))} />
            </label>
            <textarea
              className="sup-cat-paste"
              rows={8}
              value={text}
              placeholder="Paste their price list here, or drop the file on this box"
              onChange={(e) => setText(e.target.value)}
              onDrop={dropped}
              onDragOver={(e) => e.preventDefault()}
            />
            {failed && <div className="alert error">{failed}</div>}
          </>
        )}

        {said && (
          <>
            <p className="muted">{said.message}</p>
            <table className="dt sup-cat-table">
              <thead>
                <tr>
                  <th />
                  <th>Their code</th>
                  <th>Their name for it</th>
                  <th>Ours</th>
                  <th>Matched on</th>
                  <th className="num">Their cost</th>
                </tr>
              </thead>
              <tbody>
                {said.rows.map((r) => (
                  <tr key={r.row}
                      className={!r.product_id ? "is-dropped" : undefined}>
                    <td>
                      {r.product_id ? (
                        <input type="checkbox" checked={taking.has(r.row)}
                               onChange={() => tick(r.row)}
                               aria-label={`Keep ${r.their_code}`} />
                      ) : null}
                    </td>
                    <td className="mono small">{r.their_code}</td>
                    <td className="small">{r.their_name}</td>
                    <td className="small">
                      {r.product || <span className="muted">{r.note || "nothing we stock"}</span>}
                      {r.changes_code && (
                        <span className="muted small">
                          {" "}— was {r.had_code}
                        </span>
                      )}
                    </td>
                    <td className="small">
                      {r.product_id ? (
                        <span className={`badge ${r.trusted ? "ok" : "warn"}`}>
                          {r.matched_on}
                        </span>
                      ) : null}
                    </td>
                    <td className="num small">
                      {r.their_cost ? money(r.their_cost) : ""}
                    </td>
                  </tr>
                ))}
                {said.rows.length === 0 && (
                  <tr>
                    {/* It should not happen — the server refuses a file it
                        read no lines from — but a table that renders nothing
                        and says nothing reads as a screen that failed. */}
                    <td colSpan={6} className="muted pad">
                      Nothing in that file was read as a line.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
            {said.needs_a_look > 0 && (
              <div className="buy-aside is-warn">
                <b><Warning size={14} weight="fill" /> {said.needs_a_look} line(s)
                  matched on a name and are not ticked</b>
                <p className="muted">
                  A name is not an identifier. "Adco-Dol" and "Adco-Dol Forte"
                  differ by one word and are different strengths, and a number
                  recorded against the wrong preparation is invisible until an
                  order goes out carrying it. Read them and tick the ones that
                  are right.
                </p>
              </div>
            )}
          </>
        )}

        <div className="modal-actions buy-foot">
          {said && (
            <span className="muted">
              <CheckCircle size={14} weight="fill" /> {chosenCount} ticked
            </span>
          )}
          <button type="button" className="btn ghost"
                  onClick={said ? () => setSaid(null) : onClose}>
            {said ? "Read a different file" : "Close"}
          </button>
          {said ? (
            <BusyButton className="btn primary" busyLabel="Recording them…"
                        disabled={busy || chosenCount === 0} onClick={keep}>
              Record {chosenCount} code(s)
            </BusyButton>
          ) : (
            <BusyButton className="btn primary" busyLabel="Reading it…"
                        disabled={busy || !text.trim()} onClick={read}>
              Read it
            </BusyButton>
          )}
        </div>
      </div>
    </div>
  );
}
