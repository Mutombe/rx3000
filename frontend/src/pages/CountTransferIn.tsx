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
  ArrowLeft, Check, ClipboardText, DownloadSimple, Paperclip, Prohibit,
  Warning,
} from "@phosphor-icons/react";
import React, { useEffect, useMemo, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";

import { api, errorText } from "../api";
import DateField from "../components/DateField";
import { useToast } from "../components/Toast";
import { useCan, useSession } from "../session";
import type { TransferDocument } from "../transferDocuments";
import { noteFileCalled, noteFileFallback, noteFilePath }
  from "../transferDocuments";
import { useDownloads } from "../downloads";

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
  /** The lot travelled with no expiry on it, so this sheet has to ask. */
  needs_expiry?: boolean;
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
  paper_document_id?: number | null;
  lines: Line[];
};

export default function CountTransferIn() {
  const { id } = useParams();
  // The download provider: the job list, the toast, and the save into the
  // desktop shell's own folder. A bare anchor does nothing inside the shell.
  const { fetchFile } = useDownloads();
  const navigate = useNavigate();
  const [note, setNote] = useState<Note | null>(null);
  const [missing, setMissing] = useState("");
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState("");

  // Kept as strings, not numbers. A number state cannot hold "not counted
  // yet" apart from nought, and that distinction is the point of the screen.
  const [counts, setCounts] = useState<Record<number, string>>({});
  /** WHOLE BOXES, BESIDE THE UNITS.
   *
   *  "What if they receive 2 packs of something and 2 units - don't you
   *  think decimals are necessary?" The need is real and a decimal cannot
   *  carry it: on a pack of 30, two packs and two units is 62, while 2.2
   *  packs is 66 - and two packs and twelve units would be "2.12", which as
   *  a number is 2.12 packs, or 63.6. The same string means 62 on a pack of
   *  30 and 202 on a pack of 100. It looks like a figure and is not one.
   *
   *  Two boxes carry it exactly, which is what the adjustment dialog and the
   *  count sheet already do. What is stored and sent stays UNITS - the boxes
   *  are multiplied out here and nowhere else. */
  const [boxes, setBoxes] = useState<Record<number, string>>({});
  const [whys, setWhys] = useState<Record<number, string>>({});
  /** The expiry read off the pack, for a lot that travelled without one. */
  const [dates, setDates] = useState<Record<number, string>>({});
  const [filing, setFiling] = useState(false);
  /** Whose name goes on the receipt. Known, so it is shown and not asked. */
  const { me: who } = useSession();
  const me = who?.full_name || who?.username || "you";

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

  /* AGREEING AND TURNING DOWN LIVE HERE AS WELL AS ON THE FEED.
   *
   * The notice that asks for this decision - `transfer.awaiting_approval`,
   * addressed to the shop holding the stock - is routed by the bell to this
   * page. It used to land on a screen with no way to agree, under a sentence
   * that says agreeing is what draws the stock. See the module note.
   *
   * `stock.transfer` is the capability that may send; the server checks it
   * again, and also checks that this person is placed at the sending branch.
   * This only decides whether the two buttons are drawn.
   */
  const maySend = useCan("stock.transfer");
  const toast = useToast();
  const [deciding, setDeciding] = useState(false);
  const waiting = note?.status === "requested";

  async function decide(how: "agree" | "turn-down") {
    if (!note || deciding) return;
    setDeciding(true);
    try {
      const got = await api.post<{ said: string; status: string }>(
        `/api/transfers/notes/${note.id}/${how}`, {});
      toast.ok(got.said);
      // Re-read rather than patch the status in place: agreeing draws the
      // stock, which the server re-checks against the shelf, so what the
      // note now says is the server's answer and not this screen's guess.
      const fresh = await api.get<Note>(`/api/transfers/notes/${note.id}`);
      setNote(fresh);
    } catch (e: any) {
      toast.error(errorText(e, how === "agree"
        ? "That could not be agreed."
        : "That could not be turned down."));
    } finally {
      setDeciding(false);
    }
  }

  const lines = note?.lines ?? [];

  const state = useMemo(() => {
    let entered = 0;
    let disagreeing = 0;
    for (const line of lines) {
      //: BOTH BOXES, not the loose one. A line counted as two whole packs
      //: and nothing loose has an empty units box, and reading only that
      //: would call it uncounted.
      if (!saidOn(line)) continue;
      entered += 1;
      if (unitsOn(line) !== line.sent) disagreeing += 1;
    }
    // A DATE THE SHEET ASKED FOR IS PART OF THE COUNT.
    //
    // Not a nicety: a line booked in with no expiry goes onto the shelf
    // where the branch figure will not count it and the counter will not
    // dispense it. Leaving it optional here means the one person holding
    // the pack walks away and nobody can supply it afterwards.
    const undated = lines.filter(
      (l) => l.needs_expiry && saidOn(l) && unitsOn(l) > 0
        && (dates[l.id] ?? "").trim() === "");
    return {
      entered, disagreeing, undated,
      all: entered === lines.length && undated.length === 0,
    };
  }, [counts, dates, lines]);

  function set(lineId: number, value: string) {
    // Digits only, and no sign. A negative arrival is not a thing, and a
    // typed minus reaching the server as a count is a stock figure going the
    // wrong way.
    const cleaned = value.replace(/[^0-9]/g, "");
    setCounts((was) => ({ ...was, [lineId]: cleaned }));
  }

  function setBox(lineId: number, value: string) {
    setBoxes((was) => ({ ...was, [lineId]: value.replace(/[^0-9]/g, "") }));
  }

  /** What this line actually counted, in units: the boxes multiplied out
   *  plus the loose ones. The only figure that leaves this screen. */
  function unitsOn(line: Line): number {
    const each = Math.max(1, Math.floor(Number(line.pack_size) || 1));
    const packs = Number(boxes[line.id] || 0) || 0;
    const loose = Number(counts[line.id] || 0) || 0;
    return packs * each + loose;
  }

  /** Whether anything has been said about this line at all. Two empty boxes
   *  is nobody having typed yet, which is not a count of nought. */
  function saidOn(line: Line): boolean {
    return (counts[line.id] ?? "").trim() !== ""
        || (boxes[line.id] ?? "").trim() !== "";
  }

  function sameAsSent(line: Line) {
    // Put it in the boxes the way the shelf reads it, so "same as sent"
    // and a hand count are comparing like with like.
    const each = Math.max(1, Math.floor(Number(line.pack_size) || 1));
    const whole = each > 1 ? Math.floor(line.sent / each) : 0;
    setBoxes((was) => ({ ...was, [line.id]: whole ? String(whole) : "" }));
    setCounts((was) => ({ ...was, [line.id]: String(line.sent - whole * each) }));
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
          //: UNITS ON THE WIRE, always. The boxes are a way of counting
          //: and are multiplied out here; nothing downstream learns a
          //: second way to read a quantity.
          counts: Object.fromEntries(
            lines.map((l) => [l.id, unitsOn(l)])),
          notes: Object.fromEntries(
            Object.entries(whys).filter(([, v]) => v.trim() !== "")),
          // The dates read off the packs. Who received it is the signed-in
          // person, which the server takes from the request rather than
          // being told by the screen.
          expiries: Object.fromEntries(
            Object.entries(dates).filter(([, v]) => v.trim() !== "")),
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
   * THE PHOTOGRAPH OF THE SHEET THEY SIGNED.
   *
   * The branches fill in an IBT note by hand and sign it, and that sheet is
   * what gets produced in a disagreement three weeks later. The system holds
   * the counts, the names and the times; what it cannot hold is the driver's
   * and the guard's wet signatures. So the picture is kept beside the record
   * rather than instead of it.
   *
   * Optional on purpose, and no modal: the file picker opens on the press
   * and the row says what happened. A required photograph means a count that
   * cannot be recorded because a phone is flat, and the count is the thing
   * worth having.
   */
  function attachThePaper() {
    if (filing) return;
    const picker = document.createElement("input");
    picker.type = "file";
    // A photograph or a scan, which is what these are. Not restricted
    // further than that: somebody with a flatbed produces a PDF.
    picker.accept = "image/*,application/pdf";
    picker.onchange = async () => {
      const file = picker.files?.[0];
      if (!file) return;
      setFiling(true);
      setSaid("");
      try {
        const form = new FormData();
        form.append("file", file);
        const got = await api.post<{ said?: string }>(
          `/api/transfers/notes/${id}/paper`, form);
        setSaid(got.said || "The sheet is filed against this note.");
        const again = await api.get<Note>(`/api/transfers/notes/${id}`);
        setNote(again);
      } catch (e: any) {
        setSaid(errorText(e, "That picture could not be filed."));
      } finally {
        setFiling(false);
      }
    };
    picker.click();
  }

  /**
   * The paper. Two documents, not one button: the note that travelled with
   * the van and the receipt for what was counted off it are different
   * records, and a branch keeps both.
   *
   * DOWNLOADED, NOT PRINTED, which is what was asked for: "the transfer note
   * should be downloadable not printed, goes the same for the reciept". An
   * IBT note travels with a driver between two shops and is argued about
   * weeks later in a third place, so what the branches need is the file - to
   * attach, to send on, to keep. Printing left them scanning their own
   * document back in to send it.
   *
   * AND THE DOCUMENT IS BUILT ONCE, ON THE SERVER. This screen used to
   * assemble it from its own copy of the note, which was a second
   * arrangement of the same figures living beside `transferDocuments`'s - the
   * two could and did drift. `services/transfer_pdf` builds both from the
   * `_shape` this screen is given, and both screens now press the same URL.
   */
  async function paper(which: TransferDocument) {
    if (!note) return;
    await fetchFile(noteFilePath(note.id, which), noteFileCalled(which),
                    noteFileFallback(note.reference, which));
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
            {/* "Count in" is wrong for a note nobody has sent yet. */}
            {note === null
              ? "Count in"
              : waiting
                ? `${note.reference}, asked for`
                : `Count in ${note.reference}`}
          </h1>
          <p className="muted">
            {/* A REQUEST IS NOT A DELIVERY, so it must not be described
                as one. Nothing has left anybody's shelf yet, and telling
                the holding shop that what they count goes on the shelf
                reads as though the boxes are already there. */}
            {note === null
              ? "Opening the note…"
              : waiting
                ? `${note.to_branch} is asking ${note.from_branch} for these.`
                  + " Nothing has left the shelf until it is agreed."
                : `Sent from ${note.from_branch} to ${note.to_branch}. `
                  + "What you count is what goes on the shelf."}
          </p>
        </div>
        <div className="btn-row">
          {waiting && maySend && (
            <>
              <button className="btn" disabled={deciding}
                      onClick={() => void decide("agree")}>
                <Check size={15} weight="bold" />{" "}
                {deciding ? "Drawing the stock…" : "Agree and send"}
              </button>
              <button className="btn ghost" disabled={deciding}
                      onClick={() => void decide("turn-down")}>
                <Prohibit size={15} /> Turn down
              </button>
            </>
          )}
          {note && (
            <button className="btn ghost" onClick={() => paper("sent")}>
              <DownloadSimple size={15} /> Transfer note
            </button>
          )}
          {done && (
            <button className="btn ghost" onClick={() => paper("received")}>
              <DownloadSimple size={15} /> Receipt
            </button>
          )}
          {/* THE GOODS RECEIVED VOUCHER, for whoever posts the stock rather
               than for the two branches arguing about the count. Offered
               only where something actually went on the shelf: a voucher
               totalling nought would be filed as a receipt of nought. */}
          {done && lines.some((l) => (l.on_shelf ?? 0) > 0) && (
            <button className="btn ghost" onClick={() => paper("grv")}>
              <DownloadSimple size={15} /> GRV
            </button>
          )}
          {!done && lines.length > 1 && (
            <button className="btn ghost" onClick={allSameAsSent}>
              <Check size={15} /> Everything as sent
            </button>
          )}
          {note && (
            <button className="btn ghost" onClick={attachThePaper}
                    disabled={filing}>
              <Paperclip size={15} />{" "}
              {filing
                ? "Filing the sheet…"
                : note.paper_document_id
                  ? "Replace the signed sheet"
                  : "Attach the signed sheet"}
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
              {/* "Pack size", not "Pack". It sat immediately left of the
                  "Packs" box and the two mean different things - one is how
                  many units are in a box, the other is how many boxes you
                  counted - so two near-identical headings side by side on a
                  counting sheet is a miscount waiting to happen. */}
              <th className="num">Pack size</th>
              <th className="num">Sent</th>
              {/* A COLUMN EACH, as on the note that raised this. Two
                  boxes in one cell read "[2] [2]" once somebody has typed,
                  and the placeholders that said which was which are gone by
                  then. A table labels its fields in its headers. */}
              <th className="num col-packs count-col">Packs</th>
              <th className="num count-col">Units</th>
              <th className="num count-col">Counted</th>
              <th>Anything to note</th>
            </tr>
          </thead>
          <tbody>
            {note === null ? (
              [0, 1, 2].map((i) => (
                <tr key={i}>
                  {[0, 1, 2, 3, 4, 5, 6, 7].map((c) => (
                    <td key={c}><span className="sk sk-line" /></td>
                  ))}
                </tr>
              ))
            ) : (
              lines.map((line) => {
                const said = saidOn(line);
                const differs = said && unitsOn(line) !== line.sent;
                return (
                  <tr key={line.id} className={differs ? "row-differs" : ""}>
                    <td className="mono">{line.stock_code || "no code"}</td>
                    <td><span className="tone-medicine">{line.product}</span></td>
                    <td className="num">{line.pack_size}</td>
                    <td className="num">{line.sent}</td>
                    <td className="num col-packs count-col">
                      {done ? <span className="muted">&mdash;</span>
                       : Number(line.pack_size) > 1 ? (
                        <input
                          className="count-input"
                          inputMode="numeric"
                          aria-label={`Whole packs of ${line.pack_size} counted of ${line.product}`}
                          value={boxes[line.id] ?? ""}
                          onChange={(e) => setBox(line.id, e.target.value)}
                        />
                      ) : (
                        <span className="tn-no-packs"
                              title="This comes as single units, so there are no packs to count">
                          &mdash;
                        </span>
                      )}
                    </td>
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
                            aria-label={`Units counted of ${line.product}`}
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
                      {/* THE DATE OFF THE PACK, only where the lot came
                          without one. Here rather than on its own screen
                          because this is the one moment somebody is holding
                          the box: a lot booked in undated goes onto the
                          shelf where the branch figure will not count it and
                          the counter will not dispense it, and by then
                          nobody can read the date off anything. */}
                      {!done && line.needs_expiry && unitsOn(line) > 0 && (
                        <label className="count-expiry">
                          <span>
                            This lot travelled with no expiry. Read it off the
                            pack.
                          </span>
                          <DateField
                            ariaLabel={`Expiry printed on ${line.product}`}
                            value={dates[line.id] ?? ""}
                            onChange={(e) => setDates(
                              (was) => ({ ...was, [line.id]: e.target.value }))}
                          />
                        </label>
                      )}
                    </td>
                    <td className="num count-col">
                      {/* THE FIGURE THAT GOES ON THE SHELF. The boxes and
                          the loose ones multiplied out, so nobody counting
                          a pallet does the arithmetic twice. */}
                      <span className="tn-total">
                        {done ? "" : saidOn(line) ? unitsOn(line) : ""}
                      </span>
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
            ) : state.entered < lines.length ? (
              <p className="muted">
                {lines.length - state.entered} line
                {lines.length - state.entered === 1 ? "" : "s"} still to
                count. Enter <strong>0</strong> where none of a line arrived.
              </p>
            ) : (
              <p className="muted">
                {state.undated.length === 1
                  ? `${state.undated[0].product} travelled with no expiry on
                     it, so read the date off the pack before recording.`
                  : `${state.undated.length} lines travelled with no expiry
                     on them, so read the dates off the packs before
                     recording.`}{" "}
                Stock booked in without one sits on the shelf where the
                counter cannot dispense it.
              </p>
            )}
          </div>
          <p className="sheet-receiver">
            Received by <strong>{me}</strong>
          </p>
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
