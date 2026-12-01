/**
 * Raising a transfer note: many products, one document, one reference.
 *
 * WHY THIS EXISTS BESIDE THE QUICK FORM
 *
 * The modal on the branches page sends one product, and that is genuinely
 * what most transfers are - somebody runs a box across town. But `despatch`
 * minted a fresh reference per call, so a van carrying fourteen products was
 * fourteen unrelated transfers with fourteen references and fourteen pieces
 * of paper, and the receiving branch had to confirm each of them separately.
 * That is the shape the pharmacies were working around with their own form.
 *
 * So this is the van. The quick modal stays for the box.
 *
 * THE GUARD, AND WHY IT BENDS
 *
 * A branch's stock is that branch's to send, so despatching from a shop you
 * are not placed at comes back 428 and opens the step-up prompt rather than
 * refusing flat. A control that stops a real van being unloaded is a control
 * that gets worked around with a borrowed login - which moves the stock
 * anyway and makes the trail wrong too. Somebody senior authorises it with
 * their own code, and the note records them.
 */
import {
  ArrowLeft, Plus, Truck, X,
} from "@phosphor-icons/react";
import React, { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";

import Select from "../components/Select";
import { CANCELLED, useStepUp } from "../components/StepUp";
import { useToast } from "../components/Toast";
import { api, errorText } from "../api";
import { useCan, useSession } from "../session";
import InfoHint from "../components/InfoHint";

type Branch = { id: number; name: string; active: boolean };
type Product = { id: number; name: string; stock_code?: string };
type Line = { product: Product; quantity: string };

export default function RaiseTransferNote() {
  const toast = useToast();
  const navigate = useNavigate();
  const { guarded, prompt } = useStepUp();

  const [branches, setBranches] = useState<Branch[] | null>(null);
  const [fromId, setFromId] = useState<number | "">("");
  const [toId, setToId] = useState<number | "">("");

  const [lines, setLines] = useState<Line[]>([]);
  const [query, setQuery] = useState("");
  const [found, setFound] = useState<Product[]>([]);

  /* `orderNo` STOOD HERE AND HAS GONE. The server generates it - see
     `transfer_notes._next_order_no` - and whatever a client sends is
     ignored, so a box asking for one was asking the person loading a van to
     invent a number that would then be overwritten. */
  const [stationNo, setStationNo] = useState("");
  const [driver, setDriver] = useState("");
  const [vehicle, setVehicle] = useState("");
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.get<Branch[]>("/api/branches").then(setBranches).catch(() => setBranches([]));
  }, []);

  /* WHERE THE STOCK IS LEAVING FROM IS NOT A QUESTION, FOR ALMOST EVERYBODY.
   *
   * Asked for: "when creating IBT the person sending should not be able to
   * fill the 'from' field, it should be autofilled, unless they are admin,
   * the from field is just their branch".
   *
   * And it was never really a choice. `transfer_notes.refuse_unless_theirs`
   * already turns down a despatch from a shop the caller is not placed at,
   * so the dropdown was offering every branch in the group and all but one
   * of them could only produce a refusal after the note had been filled in,
   * the products found and the quantities typed. That is the same fault as
   * drawing a button that can only 403.
   *
   * `all_branches` is the exception and it is the server's own word for it -
   * true for the owner, head office, and anybody nobody has placed yet. They
   * genuinely do send from shops they are not standing in: the picker at a
   * distribution hub is one of them. They keep the dropdown.
   */
  const { me } = useSession();
  const myBranch = me?.branch ?? null;
  const mayChooseFrom = !!me?.all_branches || !myBranch;
  useEffect(() => {
    // Only ever FILLS it, never moves it: somebody who may choose and has
    // chosen must not have the choice taken back on the next render.
    if (!mayChooseFrom && myBranch && fromId === "") setFromId(myBranch.id);
  }, [mayChooseFrom, myBranch, fromId]);

  useEffect(() => {
    const q = query.trim();
    if (q.length < 2) { setFound([]); return; }
    let alive = true;
    const t = window.setTimeout(() => {
      api.get<Product[]>(`/api/products?q=${encodeURIComponent(q)}&limit=8`)
        .then((rows) => { if (alive) setFound(rows ?? []); })
        .catch(() => { if (alive) setFound([]); });
    }, 220);
    return () => { alive = false; window.clearTimeout(t); };
  }, [query]);

  function add(p: Product) {
    // A product already on the note is not added twice. Two lines of the
    // same thing make a manifest somebody has to add up by hand, and give
    // the counter two boxes to put one number in.
    if (lines.some((l) => l.product.id === p.id)) {
      toast.error(`${p.name} is already on this note.`);
      return;
    }
    setLines((was) => [...was, { product: p, quantity: "" }]);
    setQuery("");
    setFound([]);
  }

  function setQty(id: number, value: string) {
    const cleaned = value.replace(/[^0-9]/g, "");
    setLines((was) => was.map(
      (l) => (l.product.id === id ? { ...l, quantity: cleaned } : l)));
  }

  // Which of the two acts this person is here to perform. `stock.transfer`
  // sends; without it, `stock.request_transfer` asks. Both are checked again
  // on the server - this only decides what the screen says and where it posts.
  const maySend = useCan("stock.transfer");
  const mayOnlyAsk = !maySend && useCan("stock.request_transfer");

  const ready =
    fromId !== "" && toId !== "" && lines.length > 0
    && lines.every((l) => l.quantity.trim() !== "" && Number(l.quantity) > 0);

  async function send() {
    if (!ready || busy) return;
    setBusy(true);
    try {
      const where = branches?.find((b) => b.id === fromId)?.name ?? "that branch";
      // A TILL THAT MAY ONLY ASK, ASKS.
      //
      // Sending stock draws it off a shelf and claims what left, which is the
      // holding shop's act - a till operator holds `stock.request_transfer`
      // and not `stock.transfer`. Rather than a second screen that would be
      // this one with the custody block hidden, the same screen posts to the
      // request route, where nothing moves until the shop holding the stock
      // agrees. No step-up either: there is nothing to authorise.
      if (mayOnlyAsk) {
        const asked = await api.post<{ reference: string; message: string;
                                       id: number }>(
          "/api/transfers/notes/requests",
          {
            from_branch_id: fromId,
            to_branch_id: toId,
            lines: lines.map((l) => ({
              product_id: l.product.id, quantity: Number(l.quantity),
            })),
            notes,
          });
        toast.ok(asked.message || `${asked.reference} asked.`);
        navigate(`/transfers/notes/${asked.id}`);
        return;
      }
      const got = await guarded(
        "transfer.other_branch",
        (token?: string) => api.post<{ reference: string; message: string;
                                       id: number }>(
          "/api/transfers/notes",
          {
            from_branch_id: fromId,
            to_branch_id: toId,
            lines: lines.map((l) => ({
              product_id: l.product.id, quantity: Number(l.quantity),
            })),
            station_no: stationNo,
            driver_name: driver,
            vehicle_registration: vehicle,
            notes,
          },
          token),
        `${lines.length} line(s) out of ${where}`);
      if (got === CANCELLED) return;
      const said = got as { reference: string; message: string; id: number };
      toast.ok(said.message || `${said.reference} raised.`);
      navigate(`/branches/transfers/${said.id}`);
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  const live = (branches ?? []).filter((b) => b.active);

  return (
    <div className="page">
      {prompt}

      {/* Labels and headings are drawn at once; only the branch lists below
          wait on the server. */}
      <div className="page-head">
        <div>
          <h1>
            <Truck size={22} /> Send stock to another branch
            <InfoHint label="What this page is">
              One note, however many products are going. It leaves the sending
              shelf now and arrives when somebody at the other end counts it
              in.
            </InfoHint>
          </h1>
        </div>
        <button className="btn ghost" onClick={() => navigate("/branches")}>
          <ArrowLeft size={15} /> Branches
        </button>
      </div>

      <div className="card tn-form">
        <div className="form-row">
          <div className="field">
            <label>From</label>
            {mayChooseFrom ? (
              <Select
                value={String(fromId ?? "")}
                onChange={(v) => setFromId(v === "" ? "" : Number(v))}
                options={[{ value: "", label: branches === null ? "Loading…" : "Choose…" },
                          ...live.map((b) => ({ value: String(b.id), label: b.name }))]}
              />
            ) : (
              /* A FACT, NOT A DISABLED CONTROL. A greyed-out dropdown invites
                 somebody to look for the permission that opens it; there is
                 none, because this is simply where they work. `tn-is` is the
                 one place a settled value is stated on this form. */
              <p className="tn-is">
                {myBranch?.name}
                <span className="muted small">
                  {" "}&mdash; where you work, so it is where the stock leaves
                  from
                </span>
              </p>
            )}
          </div>
          <div className="field">
            <label>To</label>
            <Select
              value={String(toId ?? "")}
              onChange={(v) => setToId(v === "" ? "" : Number(v))}
              options={[{ value: "", label: branches === null ? "Loading…" : "Choose…" },
                        ...live.filter((b) => b.id !== fromId)
                          .map((b) => ({ value: String(b.id), label: b.name }))]}
            />
          </div>
        </div>

        <div className="field">
          <label>Add a product</label>
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search by name or stock code"
          />
          {found.length > 0 && (
            <ul className="st-results">
              {found.map((p) => (
                <li key={p.id}>
                  <button type="button" onClick={() => add(p)}>
                    <Plus size={13} weight="bold" /> {p.name}
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>

      {lines.length > 0 && (
        <div className="card">
          <table className="dt">
            <thead>
              <tr>
                <th>Stock code</th>
                <th>Description</th>
                <th className="num">Quantity</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {lines.map((l) => (
                <tr key={l.product.id}>
                  <td className="mono">
                    {l.product.stock_code || "no stock code recorded"}
                  </td>
                  <td><span className="tone-medicine">{l.product.name}</span></td>
                  <td className="num">
                    <input
                      className="count-input"
                      inputMode="numeric"
                      aria-label={`Quantity of ${l.product.name}`}
                      value={l.quantity}
                      onChange={(e) => setQty(l.product.id, e.target.value)}
                    />
                  </td>
                  <td className="num">
                    <button
                      className="btn ghost small"
                      aria-label={`Take ${l.product.name} off this note`}
                      onClick={() => setLines(
                        (was) => was.filter((r) => r.product.id !== l.product.id))}
                    >
                      <X size={13} weight="bold" />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* The custody details, off their own form. Optional, every one of
          them: a note raised at a counter with no van involved should not be
          blocked on a vehicle registration that does not exist. */}
      <div className="card tn-form">
        <h2>Who is carrying it
          <InfoHint>
            All optional. These print on the note for the gate and the driver
            to sign.
          </InfoHint>
        </h2>
        <div className="form-row">
          <div className="field">
            <label>Station no</label>
            <input value={stationNo} onChange={(e) => setStationNo(e.target.value)} />
          </div>
        </div>
        <div className="form-row">
          <div className="field">
            <label>Driver name</label>
            <input value={driver} onChange={(e) => setDriver(e.target.value)} />
          </div>
          <div className="field">
            <label>Vehicle registration</label>
            <input value={vehicle} onChange={(e) => setVehicle(e.target.value)} />
          </div>
        </div>
        <div className="field">
          <label>Anything to note</label>
          <input
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            placeholder="e.g. sent with the Friday driver"
          />
        </div>
      </div>

      <div className="card sheet-foot">
        <p className="muted">
          {lines.length === 0
            ? "Add at least one product."
            : !ready
              ? "Every line needs a quantity, and both branches have to be "
                + "chosen."
              : `${lines.length} line${lines.length === 1 ? "" : "s"} leaving `
                + `now. Nobody can count it in until it has been sent.`}
        </p>
        <button className="btn primary" disabled={!ready || busy} onClick={send}>
          {busy ? "Sending…" : "Send it"}
        </button>
      </div>
    </div>
  );
}
