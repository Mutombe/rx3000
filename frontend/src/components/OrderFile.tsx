/** An order, as the file one wholesaler's system reads.
 *
 *  WHY THIS IS SEEN BEFORE IT IS SENT
 *
 *  A purchase order already leaves here as plain text an order desk reads, and
 *  a person reading it can tell that 600 means tablets. Software cannot. A
 *  file goes into a parser that accepts it or rejects the whole thing, and the
 *  way anybody finds out which is an email the next morning saying the upload
 *  failed — by which time the van has not come.
 *
 *  So the file is shown first. Two lines of it is enough to see that the
 *  columns are in the order the wholesaler expects, which is the fault that
 *  actually happens.
 *
 *  THE WARNING IS THE POINT OF THE SCREEN
 *
 *  A wholesaler matches on THEIR catalogue number, and we hold it only where
 *  somebody has recorded the pair. A file keyed on a column that is blank for
 *  half its lines is refused in full, and their error report names their own
 *  line numbers rather than our medicines. Said here, before sending, where it
 *  costs a glance.
 */
import { useEffect, useState } from "react";
import { DownloadSimple, Warning, X } from "@phosphor-icons/react";

import { api, errorText } from "../api";
import { useDownloads } from "../downloads";
import BusyButton from "./BusyButton";
import Select from "./Select";
import { useToast } from "./Toast";

interface Format {
  handle: string;
  name: string;
  editable: boolean;
  fields: { source: string; heading: string }[];
}

interface Preview {
  order_number: string;
  format: string;
  filename: string;
  lines: number;
  preview: string;
  more: number;
  bytes: number;
  missing_their_code: { product: string; quantity: number }[];
  note: string;
}

export default function OrderFile({ orderId, orderNumber, onClose }: {
  orderId: number;
  orderNumber: string;
  onClose: () => void;
}) {
  const [formats, setFormats] = useState<Format[] | null>(null);
  const [chosen, setChosen] = useState("spreadsheet");
  const [shown, setShown] = useState<Preview | null>(null);
  const [failed, setFailed] = useState("");
  const [busy, setBusy] = useState(false);
  const downloads = useDownloads();
  const toast = useToast();

  useEffect(() => {
    let live = true;
    api.get<{ formats: Format[] }>("/api/order-formats")
      .then((d) => { if (live) setFormats(d.formats ?? []); })
      .catch((e) => { if (live) setFailed(errorText(e)); });
    return () => { live = false; };
  }, []);

  useEffect(() => {
    let live = true;
    setShown(null);
    setFailed("");
    api.get<Preview>(
      `/api/orders/${orderId}/file/preview?format=${encodeURIComponent(chosen)}`)
      .then((d) => { if (live) setShown(d); })
      .catch((e) => { if (live) setFailed(errorText(e)); });
    return () => { live = false; };
  }, [orderId, chosen]);

  async function take() {
    setBusy(true);
    try {
      await downloads.fetchFile(
        `/api/orders/${orderId}/file?format=${encodeURIComponent(chosen)}`,
        `${orderNumber} for ${shown?.format ?? "a wholesaler"}`,
        shown?.filename);
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  const missing = shown?.missing_their_code ?? [];

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal order-file" onClick={(e) => e.stopPropagation()}>
        <div className="buy-head">
          <div>
            <h2>{orderNumber} as a file</h2>
            <p className="muted">
              What the wholesaler's system will read. Nothing is sent from
              here.
            </p>
          </div>
          <button type="button" className="icon-btn" onClick={onClose}
                  aria-label="Close">
            <X size={16} weight="bold" />
          </button>
        </div>

        {failed && <div className="alert error">{failed}</div>}

        <label className="of-pick">
          Written for
          <Select value={chosen} onChange={setChosen}
                  options={(formats ?? []).map((f) => ({
                    value: f.handle,
                    label: f.name + (f.editable ? "" : " — opens anywhere"),
                  }))} />
        </label>

        {/* THE LINES THEIR SYSTEM WILL NOT RECOGNISE. */}
        {missing.length > 0 && (
          <div className="buy-aside is-warn">
            <b><Warning size={14} weight="fill" /> {missing.length} line(s)
              have no catalogue number for this supplier</b>
            <p className="muted">
              A file keyed on their code is usually refused in full when that
              column is blank, and their error report names their line numbers
              rather than our medicines. Record the codes on the supplier, or
              send the spreadsheet, which an order desk keys by hand.
            </p>
            <ul className="buy-aside-list">
              {missing.map((line) => (
                <li key={line.product}>{line.product} — {line.quantity}</li>
              ))}
            </ul>
          </div>
        )}

        {shown && missing.length === 0 && (
          <p className="alert ok">{shown.note}</p>
        )}

        {shown ? (
          <>
            <div className="of-said">
              <span><b>{shown.filename}</b></span>
              <span className="muted">
                {shown.lines} line(s), {shown.bytes} bytes
              </span>
            </div>
            {/* The file itself, as it will be written. Monospaced, because
                the fault anybody is looking for is a column in the wrong
                place and a proportional font hides exactly that. */}
            <pre className="of-preview">{shown.preview}</pre>
            {shown.more > 0 && (
              <p className="muted small">
                and {shown.more} more line(s)
              </p>
            )}
          </>
        ) : !failed && <p className="muted pad">Writing it…</p>}

        <div className="modal-actions">
          <button type="button" className="btn ghost" onClick={onClose}>
            Close
          </button>
          <BusyButton className="btn primary" busyLabel="Writing it…"
                      disabled={!shown || busy} onClick={take}>
            <DownloadSimple size={14} weight="bold" /> Take the file
          </BusyButton>
        </div>
      </div>
    </div>
  );
}
