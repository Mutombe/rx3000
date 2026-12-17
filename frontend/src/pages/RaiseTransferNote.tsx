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
  ArrowLeft, Trash, Truck,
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
/** `units_per_pack` is on `ProductOut` and was simply not declared here, so
 *  this screen could not say what a quantity was in boxes. Optional because
 *  most of this catalogue has never been told - 84% of it - and one means
 *  the pack IS the unit. */
type Product = { id: number; name: string; stock_code?: string;
                 units_per_pack?: number };
/** `quantity` is LOOSE UNITS and `packs` is whole boxes. What is sent is
 *  always units - `unitsOn` multiplies the boxes out - because branch stock
 *  is summed from `StockBatch.quantity_remaining` and that is units.
 *
 *  TWO BOXES AND NOT A DECIMAL. "Two packs and two units" cannot be written
 *  as 2.2: on a pack of 30 it is 62 units and 2.2 packs is 66, and two packs
 *  and twelve units would be "2.12", which as a number is 63.6. The same
 *  string means 62 on a pack of 30 and 202 on a pack of 100. */
type Line = { product: Product; quantity: string; packs: string };

/** What a line actually moves, in units. */
function unitsOn(l: Line): number {
  const each = Math.max(1, Math.floor(Number(l.product.units_per_pack) || 1));
  return (Number(l.packs || 0) || 0) * each + (Number(l.quantity || 0) || 0);
}

function saidOn(l: Line): boolean {
  return l.quantity.trim() !== "" || l.packs.trim() !== "";
}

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
  /* The keyboard's place in the list. Type, look down, Enter - the same
     three movements as the receiving screen, because a hand reaching for
     the next carton does not change between the two. */
  const [cursor, setCursor] = useState(0);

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
        .then((rows) => { if (alive) { setFound(rows ?? []); setCursor(0); } })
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
    setLines((was) => [...was, { product: p, quantity: "", packs: "" }]);
    setQuery("");
    setFound([]);
    setCursor(0);
  }

  function setQty(id: number, value: string) {
    const cleaned = value.replace(/[^0-9]/g, "");
    setLines((was) => was.map(
      (l) => (l.product.id === id ? { ...l, quantity: cleaned } : l)));
  }

  function setPacks(id: number, value: string) {
    const cleaned = value.replace(/[^0-9]/g, "");
    setLines((was) => was.map(
      (l) => (l.product.id === id ? { ...l, packs: cleaned } : l)));
  }

  // Which of the two acts this person is here to perform. `stock.transfer`
  // sends; without it, `stock.request_transfer` asks. Both are checked again
  // on the server - this only decides what the screen says and where it posts.
  const maySend = useCan("stock.transfer");
  const mayOnlyAsk = !maySend && useCan("stock.request_transfer");

  const ready =
    fromId !== "" && toId !== "" && lines.length > 0
    && lines.every((l) => saidOn(l) && unitsOn(l) > 0);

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
              product_id: l.product.id, quantity: unitsOn(l),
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
              product_id: l.product.id, quantity: unitsOn(l),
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
          {/* DOWN GOES INTO THE RESULTS, exactly as on the receiving
              screen: type, look down, Enter. The keys are answered here
              and marked used, so the product-wide field flow stands aside
              rather than reading Down as "the field below this one" and
              leaving the list behind. */}
          <input
            value={query}
            onChange={(e) => { setQuery(e.target.value); setCursor(0); }}
            onKeyDown={(e) => {
              if (found.length === 0) return;
              if (e.key === "ArrowDown") {
                e.preventDefault();
                setCursor((c) => Math.min(c + 1, found.length - 1));
              } else if (e.key === "ArrowUp") {
                e.preventDefault();
                setCursor((c) => Math.max(c - 1, 0));
              } else if (e.key === "Enter") {
                e.preventDefault();
                add(found[Math.min(cursor, found.length - 1)]);
              } else if (e.key === "Escape") {
                e.preventDefault(); setQuery(""); setCursor(0);
              }
            }}
            placeholder="Search by name or stock code"
          />
        </div>
      </div>

      {found.length > 0 && (
        <div className="card tn-hits">
          <table className="dt">
            <thead>
              <tr>
                <th className="col-code">Stock code</th>
                <th>Medicine</th>
              </tr>
            </thead>
            <tbody>
              {found.map((p, i) => (
                /* THE WHOLE ROW IS THE BUTTON, as it is on the receiving
                   screen. A small target at one end of a line somebody is
                   already reading is the slowest way to pick from a list. */
                <tr key={p.id}
                    className={`rcv-hit${i === cursor ? " on" : ""}`}
                    tabIndex={0} role="button"
                    aria-label={`Put ${p.name} on this note`}
                    onMouseEnter={() => setCursor(i)}
                    onClick={() => add(p)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" || e.key === " ") {
                        e.preventDefault(); add(p);
                      }
                    }}>
                  <td className="mono">
                    {p.stock_code || "no code on file"}
                  </td>
                  <td>{p.name}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {lines.length > 0 && (
        <div className="card">
          {/* COLUMN WIDTHS, BECAUSE THE LAST ONE WAS 270px OF NOTHING.
              Rendered and measured: the code, the description and the
              quantity were each given a quarter of the table and the
              fourth quarter held one X. The two short columns are now the
              width of what goes in them and the description takes the rest,
              which is the column that actually needs the room. */}
          <table className="dt tn-lines">
            <thead>
              <tr>
                <th className="col-code">Stock code</th>
                <th>Description</th>
                {/* WHAT THE NUMBER COUNTS, SAID. It read "Quantity" and
                    nothing else, and a transfer quantity is DISPENSABLE
                    UNITS - branch stock is summed from
                    `StockBatch.quantity_remaining` and this moves that.
                    Asked from the counter: "the quantity to be transferred
                    is not a whole pack but a few loose units, say 0.5 packs
                    - we are unable to capture fractionated decimals."
                    Nothing fractional is needed: fifteen tablets out of a
                    pack of thirty is 15. 102 of this pharmacy's 2,806
                    transfer lines on packed products are already part-pack
                    and went through fine. The field simply never said so. */}
                {/* A COLUMN EACH, BECAUSE A TABLE'S LABELS ARE ITS HEADERS.
                    Both boxes in one cell read "[2] [2]" the moment somebody
                    typed - the placeholders saying which was which are gone
                    by then, and two bare numbers side by side on a document
                    two shops argue about later is the ambiguity this was
                    meant to remove.

                    WHAT TRAVELS IS UNITS: branch stock is summed from
                    `StockBatch.quantity_remaining`. The total is a column
                    because it is the figure that moves, and nobody should
                    work it out in their head. */}
                <th className="num col-packs">Packs</th>
                <th className="num col-count">Units</th>
                <th className="num col-count">Total</th>
                <th className="col-bin"><span className="sr-only">Remove</span></th>
              </tr>
            </thead>
            <tbody>
              {lines.map((l) => (
                <tr key={l.product.id}>
                  <td className="mono">
                    {l.product.stock_code || "no code on file"}
                  </td>
                  <td><span className="tone-medicine">{l.product.name}</span></td>
                  <td className="num">
                    {/* EMPTY, NOT ABSENT, where a pack is one unit: the cell
                        holds the column open so the Units box stays under
                        Units on every row of the table. */}
                    {Number(l.product.units_per_pack || 1) > 1 ? (
                      <input
                        className="count-input"
                        inputMode="numeric"
                        aria-label={`Whole packs of ${l.product.units_per_pack} of ${l.product.name}`}
                        value={l.packs}
                        onChange={(e) => setPacks(l.product.id, e.target.value)}
                      />
                    ) : (
                      <span className="tn-no-packs"
                            title="This comes as single units, so there are no packs to count">
                        &mdash;
                      </span>
                    )}
                  </td>
                  <td className="num">
                    <input
                      className="count-input"
                      inputMode="numeric"
                      aria-label={`Units of ${l.product.name}`}
                      value={l.quantity}
                      onChange={(e) => setQty(l.product.id, e.target.value)}
                    />
                  </td>
                  <td className="num">
                    {/* THE FIGURE THAT TRAVELS. Two boxes of twenty and two
                        loose is forty-two, and forty-two is what moves - so
                        it is never worked out in somebody's head, and the
                        answer to "what about half a pack" is on the screen
                        rather than in a decimal point. */}
                    <span className="tn-total">
                      {saidOn(l) ? unitsOn(l) : ""}
                    </span>
                  </td>
                  <td className="num">
                    <button
                      className="icon-btn is-danger"
                      aria-label={`Take ${l.product.name} off this note`}
                      title="Take this off the note"
                      onClick={() => setLines(
                        (was) => was.filter((r) => r.product.id !== l.product.id))}
                    >
                      <Trash size={15} />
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
        {/* THREE ACROSS, NOT ONE THEN TWO. Station no sat alone on a row
            built for two, so it drew as a half-width box with a half-width
            hole beside it, and the row below it had two. They are one
            question - who is carrying this - and they now read as one. */}
        <div className="form-row three">
          <div className="field">
            <label>Station no</label>
            <input value={stationNo} onChange={(e) => setStationNo(e.target.value)} />
          </div>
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
