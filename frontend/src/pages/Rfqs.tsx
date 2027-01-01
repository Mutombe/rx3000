/** Requests for quotation: ask around before you buy.
 *
 *  A purchase order names one supplier and a price somebody typed in. Where
 *  that price came from was a telephone call, remembered. This is the record
 *  of having asked three wholesalers, what each said, and why the one that
 *  was chosen won — which is what an owner asks about afterwards.
 *
 *  The list leads on who has not answered yet, because that is the only thing
 *  on this screen anybody can act on: a request nobody has replied to needs
 *  chasing, and one everybody has replied to needs deciding.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Bell, PaperPlaneTilt, Plus, Robot, X } from "@phosphor-icons/react";

import { api, errorText, fmtDate, money , sentence} from "../api";
import ModalClose from "../components/ModalClose";
import BusyButton from "../components/BusyButton";
import { EntityLink } from "../components/Filters";
import { Refreshable, TableSkeleton } from "../components/Skeleton";
import { useToast } from "../components/Toast";
import { Product } from "../types";
import RfqAuto from "./RfqAuto";
import PageHead from "../components/PageHead";
import Th from "../components/Th";
import { useDebounced } from "../hooks/useDebounced";
import InfoHint from "../components/InfoHint";
import DateField from "../components/DateField";

interface RfqRow {
  id: number;
  reference: string;
  status: string;
  notes: string;
  closes_at: string | null;
  created_at: string;
  line_count: number;
  asked: number;
  answered: number;
  waiting_on: number;
  /** Raised by the nightly job rather than by a person. Shown, because a
   *  draft nobody remembers creating is a draft nobody trusts. */
  raised_automatically: boolean;
}

/** The status in words rather than in the database's spelling. */
/** What each stored status is called on screen. Sentence case, because these
 *  are read as words in a badge rather than as the column's own spelling. */
const SAYS_STATUS: Record<string, string> = {
  draft: "Draft",
  sent: "Out for quotation",
  awaiting_approval: "Waiting to be signed off",
  closed: "Orders raised",
  cancelled: "Cancelled",
};

interface Awaiting {
  id: number;
  reference: string;
  value: number;
  awarded_by: string;
  awarded_at: string;
  award_reason: string;
  dearer_lines: number;
}

interface SupplierLite { id: number; name: string; email: string }

export default function Rfqs() {
  const toast = useToast();
  const [rows, setRows] = useState<RfqRow[] | null>(null);
  const [raising, setRaising] = useState(false);
  const [auto, setAuto] = useState(false);
  const [queue, setQueue] = useState<Awaiting[]>([]);
  const [queueUnknown, setQueueUnknown] = useState(false);

  const load = useCallback(() => {
    api.get<{ rfqs: RfqRow[] }>("/api/rfqs")
      .then((r) => setRows(r.rfqs))
      .catch((e) => toast.error(errorText(e, "Requests could not be loaded.")));
  }, [toast]);
  useEffect(load, [load]);

  // WHY THIS IS A QUEUE AND NOT A BADGE ON A ROW.
  //
  // Without somewhere to look, an approval step is a thing that happens to
  // somebody at the moment they try to raise the orders: the worst time to
  // discover it and the wrong person to discover it. The manager who can
  // sign it off is not the person standing at that screen.
  useEffect(() => {
    api.get<{ rfqs: Awaiting[] }>("/api/rfqs/awaiting-approval")
      .then((r) => setQueue(r.rfqs))
      // Still no toast: a screen somebody opened for something else should not
      // shout. But the banner cannot simply vanish, because its absence is how
      // this screen says "nothing is waiting", and that was a lie.
      .catch(() => { setQueue([]); setQueueUnknown(true); });
  }, []);

  /** Send the request, which is also how it is chased.
   *
   *  The endpoint emails everybody invited who has an address, and says how
   *  many went and who was skipped for want of one. That second half matters
   *  on this screen: a wholesaler with no email address is one somebody has to
   *  telephone, and a chase that quietly reached four of five suppliers is a
   *  chase that looks done and is not.
   */
  async function sendOut(r: RfqRow) {
    try {
      const said = await api.post<{ message?: string; sent?: number }>(
        `/api/rfqs/${r.id}/send`, {});
      toast.ok(said.message
               ?? `${r.reference} sent to ${said.sent ?? 0} supplier(s).`);
      load();
    } catch (e) {
      toast.error(errorText(e, `${r.reference} could not be sent.`));
    }
  }

  return (
    <>
      <PageHead
        title="Quotes"
        hint="Ask several wholesalers, compare, then buy"
        also={
          <button className="btn secondary" onClick={() => setAuto(true)}>
            <Robot size={14} /> Asking by itself
          </button>
        }
        primary={
          <button className="btn primary" onClick={() => setRaising(true)}>
            <Plus size={14} weight="bold" /> Ask for prices
          </button>
        }
      />

      {queueUnknown && (
        <div className="card rfq-queue">
          <div className="rfq-queue-head">
            <b>Whether anything is waiting to be signed off could not be read</b>
            <span className="muted small">
              An award sitting here unsigned is an order nobody placed, so this
              is worth a reload rather than a shrug.
            </span>
          </div>
        </div>
      )}

      {queue.length > 0 && (
        <div className="card rfq-queue">
          <div className="rfq-queue-head">
            <b>
              {queue.length} award{queue.length === 1 ? "" : "s"} waiting to be
              signed off
            </b>
            <span className="muted small">
              Whoever chose the suppliers cannot approve their own choice.
            </span>
          </div>
          <ul className="rfq-queue-list">
            {queue.map((q) => (
              <li key={q.id}>
                <EntityLink to={`/rfqs/${q.id}`}>{q.reference}</EntityLink>
                <span className="rfq-queue-worth">{money(q.value)}</span>
                <span className="muted small">
                  {[q.awarded_by ? `chosen by ${q.awarded_by}` : "",
                    q.awarded_at ? fmtDate(q.awarded_at) : "",
                    q.dearer_lines
                      ? `${q.dearer_lines} line(s) where the cheapest lost`
                      : "cheapest on every line"].filter(Boolean).join(" · ")}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}

      <div className="card">
        <Refreshable loading={rows === null} hasData={(rows?.length ?? 0) > 0}
                     /* The seven headings below are written here and are the
                        same on every visit, so they are drawn rather than
                        ghosted; the actions column has no name to draw. */
                     skeleton={<TableSkeleton cols={8}
                       headers={["Reference", "Raised by", "Status", "Raised",
                                 "Lines", "Replies", "Closes", ""]}
                       widths={["16ch", "11ch", "14ch", "11ch", "6ch", "10ch",
                                "11ch", "10ch"]} />}>
          {(rows?.length ?? 0) === 0 ? (
            <div className="empty">
              <b>No requests yet.</b>
              <p>
                Asking three wholesalers for a price takes a minute and is the
                difference between buying well and buying from whoever answered
                the telephone.
              </p>
            </div>
          ) : (
            <div className="table-wrap">
              <table className="dt">
                <thead>
                  <tr>
                    <Th>Reference</Th>
                    {/* A COLUMN, NOT A SENTENCE IN THE FIRST CELL.
                        The nightly job writes "Raised automatically:
                        everything that has run out. Check it, then send
                        it." into the request's notes, and the screen
                        printed it as a wrapped second line under the
                        reference - so the rows that the machine raised
                        were two and three lines tall and the ones a person
                        raised were one, and a list whose rows are
                        different heights cannot be read down.
                        The fact is a yes or a no, which is a column.
                        Asked for in those words: "statements like [Raised
                        automatically: ...] can just be column labels
                        lablelled as Automatic/Auto-generated". */}
                    <Th>Raised by</Th>
                    <Th>Status</Th><Th>Raised</Th>
                    <Th className="num">Lines</Th>
                    <Th>Replies</Th><Th>Closes</Th><th className="actions" />
                  </tr>
                </thead>
                <tbody>
                  {rows!.map((r) => (
                    <tr key={r.id}>
                      <td>
                        <EntityLink to={`/rfqs/${r.id}`}>{r.reference}</EntityLink>
                        {/* A NOTE SOMEBODY TYPED still shows, and on one
                            line with the whole of it on the hover. The
                            machine's own sentence does not: the column
                            beside this says it, and saying it twice is what
                            made the row tall. */}
                        {r.notes && !r.raised_automatically && (
                          <div className="muted small rfq-note" title={r.notes}>
                            {r.notes}
                          </div>
                        )}
                      </td>
                      <td className="small">
                        {r.raised_automatically ? (
                          <span className="badge muted" title={
                            "Raised by the nightly job because these lines had "
                            + "run out. Nothing was sent to any supplier."}>
                            Automatic
                          </span>
                        ) : (
                          <span className="muted">By hand</span>
                        )}
                      </td>
                      <td><span className="badge muted">{SAYS_STATUS[r.status] ?? sentence(r.status)}</span></td>
                      <td className="small">{fmtDate(r.created_at)}</td>
                      <td className="num">{r.line_count}</td>
                      {/* The only actionable thing here: who still owes an
                          answer. A request nobody has replied to needs
                          chasing; one everybody has replied to needs
                          deciding. */}
                      <td>
                        {r.answered} of {r.asked}
                        {r.waiting_on > 0 && (
                          <span className="badge warn">
                            {r.waiting_on} to reply
                          </span>
                        )}
                      </td>
                      <td className="small">
                        {r.closes_at
                          ? fmtDate(r.closes_at)
                          : <span className="muted">No date</span>}
                      </td>
                      {/* THE ONE THING THIS SCREEN SAYS IS ACTIONABLE.
                          Its own docstring: "a request nobody has replied to
                          needs chasing, and one everybody has replied to needs
                          deciding". The table had no actions column at all, so
                          the answer to both was to open the request and come
                          back. Sending is the chase — the endpoint emails
                          everybody invited who has an address — and it is the
                          same act whether it has gone out once or three
                          times. */}
                      <td className="actions">
                        {r.status === "draft" && (
                          <BusyButton className="btn sm primary"
                                      busyLabel="Sending…"
                                      onClick={() => sendOut(r)}><PaperPlaneTilt size={14} weight="bold" /> 
                            Send it
                          </BusyButton>
                        )}
                        {r.status === "sent" && r.waiting_on > 0 && (
                          <BusyButton className="btn secondary sm"
                                      busyLabel="Chasing…"
                                      onClick={() => sendOut(r)}><Bell size={14} weight="bold" /> 
                            Chase {r.waiting_on}
                          </BusyButton>
                        )}
                        {r.status === "sent" && r.answered > 0
                          && r.waiting_on === 0 && (
                          <Link className="btn sm primary" to={`/rfqs/${r.id}`}>
                            Compare and award
                          </Link>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Refreshable>
      </div>

      {raising && (
        <NewRfq onClose={() => setRaising(false)}
                onRaised={() => { setRaising(false); load(); }} />
      )}

      {auto && (
        <RfqAuto onClose={() => setAuto(false)}
                 onRaised={() => { setAuto(false); load(); }} />
      )}
    </>
  );
}

/** Raise a request: what to ask about, and who to ask. */
function NewRfq({ onClose, onRaised }: { onClose: () => void; onRaised: () => void }) {
  const toast = useToast();
  const [low, setLow] = useState<Product[]>([]);
  const [suppliers, setSuppliers] = useState<SupplierLite[]>([]);
  const [lowUnknown, setLowUnknown] = useState(false);
  const [suppliersUnknown, setSuppliersUnknown] = useState(false);
  const [wanted, setWanted] = useState<Record<number, number>>({});
  const [asking, setAsking] = useState<Set<number>>(new Set());
  const [notes, setNotes] = useState("");
  const [closes, setCloses] = useState("");

  /* ANYTHING IN THE CATALOGUE, NOT ONLY WHAT IS ALREADY LOW.
   *
   * This modal only ever loaded `?low_stock=true`, so the list was whatever
   * had fallen to its reorder level and there was no way to add a line to it.
   * That is a sound default and a poor rule: a pharmacy asks around before a
   * tender, before stocking something new, when a wholesaler has a deal on,
   * and when a line is about to run low rather than after. None of those is
   * reachable from a list of what is already short.
   *
   * So the low list stays as the opening suggestion, and anything else can be
   * searched for and added to it. */
  const [q, setQ] = useState("");
  const query = useDebounced(q, 250);
  const [found, setFound] = useState<Product[]>([]);
  const [searching, setSearching] = useState(false);
  const [searchFailed, setSearchFailed] = useState(false);
  /** Products added by hand, in the order they were added. */
  const [added, setAdded] = useState<Product[]>([]);

  useEffect(() => {
    // Everything at or below its reorder level: the lines somebody is about
    // to buy anyway, which is when asking around is worth doing.
    api.get<Product[]>("/api/products?low_stock=true")
      .then((r) => {
        setLow(r);
        setWanted(Object.fromEntries(r.map((p) => [
          p.id, Math.max(p.reorder_quantity || 0,
                         (p.reorder_level || 0) - (p.quantity_on_hand || 0)),
        ])));
      })
      // It was silent, and the empty state below said "Nothing is at its
      // reorder level" — a cause asserted from a failure. On this screen that
      // sentence is the reason somebody closes the modal and does not order.
      .catch(() => setLowUnknown(true));
    api.get<SupplierLite[]>("/api/suppliers")
      .then(setSuppliers)
      .catch(() => setSuppliersUnknown(true));
  }, []);

  useEffect(() => {
    const needle = query.trim();
    if (needle.length < 2) { setFound([]); setSearchFailed(false); return; }
    let live = true;
    setSearching(true);
    api.get<Product[]>(`/api/products?q=${encodeURIComponent(needle)}&limit=25`)
      .then((r) => { if (live) { setFound(r); setSearchFailed(false); } })
      // A search that failed is not a search that found nothing. Saying "no
      // match" here would send somebody away believing the catalogue does not
      // carry a line they stock.
      .catch(() => { if (live) { setFound([]); setSearchFailed(true); } })
      .finally(() => { if (live) setSearching(false); });
    return () => { live = false; };
  }, [query]);

  /** What is on offer to ask about: the low lines, then anything added. */
  const pool = useMemo(() => {
    const seen = new Set(low.map((p) => p.id));
    return [...low, ...added.filter((p) => !seen.has(p.id))];
  }, [low, added]);

  function addLine(p: Product) {
    setAdded((was) => (was.some((x) => x.id === p.id) ? was : [...was, p]));
    setWanted((w) => ({
      ...w,
      // A sensible opening figure, the same one the low lines get: what it
      // would take to reach the reorder level, or the reorder quantity.
      [p.id]: w[p.id] || Math.max(p.reorder_quantity || 0,
                                  (p.reorder_level || 0) - (p.quantity_on_hand || 0),
                                  1),
    }));
    setQ("");
    setFound([]);
  }

  const chosen = useMemo(
    () => pool.filter((p) => (wanted[p.id] || 0) > 0), [pool, wanted]);

  async function raise() {
    try {
      const said = await api.post<{ message: string }>("/api/rfqs", {
        notes: notes.trim(),
        closes_at: closes ? `${closes}T17:00:00` : null,
        lines: chosen.map((p) => ({ product_id: p.id, quantity: wanted[p.id] })),
        supplier_ids: [...asking],
      });
      toast.ok(said.message);
      onRaised();
    } catch (e) {
      toast.error(errorText(e, "That request could not be raised."));
    }
  }

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal rfq-new" onClick={(e) => e.stopPropagation()}>
        <ModalClose onClose={onClose} />
        <h2>Ask for prices
          <InfoHint>
            Everything at or below its reorder level is here to start with.
            Search for anything else you want a price on, and set a quantity
            to nought to leave a line out.
          </InfoHint>
        </h2>

        <div className="rfq-new-grid">
          <div>
            <label className="field-label" htmlFor="rfq-find">What to ask about</label>
            <div className="rfq-find">
              <input id="rfq-find" type="search" value={q}
                     placeholder="Search the catalogue to add a line…"
                     onChange={(e) => setQ(e.target.value)} />
              {searching && <span className="muted small">Looking…</span>}
            </div>
            {searchFailed && (
              <p data-said className="hint is-warn">
                The catalogue could not be searched, so this is not an answer
                about what you stock. Try again before deciding it is not
                there.
              </p>
            )}
            {found.length > 0 && (
              <div className="rfq-found">
                {found.map((p) => (
                  <button key={p.id} type="button" className="rfq-found-line"
                          onClick={() => addLine(p)}>
                    <span>{p.name} {p.strength}</span>
                    <span className="muted small">
                      {pool.some((x) => x.id === p.id) ? "already listed" : "add"}
                    </span>
                  </button>
                ))}
              </div>
            )}
            <div className="rfq-new-list">
              {lowUnknown && (
                <p data-said className="hint is-warn">
                  What is low could not be read, so this is not an answer about
                  your shelves. Reload the page before deciding not to order.
                </p>
              )}
              {!lowUnknown && low.length === 0 && (
                <p className="muted small">Nothing is at its reorder level.</p>
              )}
              {pool.map((p) => (
                <label key={p.id} className="rfq-new-line">
                  <span>{p.name} {p.strength}</span>
                  <input type="number" min={0} value={wanted[p.id] ?? 0}
                         onChange={(e) => setWanted((w) => ({
                           ...w, [p.id]: Number(e.target.value) || 0 }))} />
                </label>
              ))}
            </div>
          </div>

          <div>
            <label className="field-label">Who to ask</label>
            <div className="rfq-new-list">
              {suppliersUnknown && (
                <p data-said className="hint is-warn">
                  The suppliers could not be read. This is not the list of who
                  you deal with. Reload the page.
                </p>
              )}
              {!suppliersUnknown && suppliers.length === 0 && (
                <p data-said className="muted small">
                  No suppliers are on file yet. Add them under Suppliers and
                  they appear here to tick.
                </p>
              )}
              {suppliers.map((s) => (
                <label key={s.id} className="rfq-new-line">
                  <span>
                    {s.name}
                    {!s.email && (
                      <span className="muted small"> · no email, ask them yourself</span>
                    )}
                  </span>
                  <input type="checkbox" checked={asking.has(s.id)}
                         onChange={(e) => setAsking((a) => {
                           const next = new Set(a);
                           e.target.checked ? next.add(s.id) : next.delete(s.id);
                           return next;
                         })} />
                </label>
              ))}
            </div>
          </div>
        </div>

        <div className="form-row">
          <div className="field span-7">
            <label htmlFor="rfq-notes">Note <span className="muted">optional</span></label>
            <input id="rfq-notes" value={notes} maxLength={300}
                   onChange={(e) => setNotes(e.target.value)}
                   placeholder="anything the wholesaler should know" />
          </div>
          <div className="field span-5">
            <label htmlFor="rfq-closes">Reply by</label>
            <DateField id="rfq-closes" value={closes}
                   onChange={(e) => setCloses(e.target.value)} />
            <span className="hint">
              A request with no closing date is one nobody ever compares.
            </span>
          </div>
        </div>

        <div className="modal-foot">
          <BusyButton className="btn primary" onClick={raise}
                      disabled={chosen.length === 0 || asking.size === 0}
                      busyLabel="Raising…">
            Ask {asking.size || "no"} supplier(s) about {chosen.length} line(s)
          </BusyButton>
        </div>
      </div>
    </div>
  );
}
