/** Money out of the drawer with no sale behind it, and back into it.
 *
 *  The endpoint was there, step-up gated, and no screen called it. That matters
 *  more than it sounds: the cash-up already adds petty cash into what the drawer
 *  should hold, so a payout that could not be recorded made the till short at
 *  every count by exactly the amount that left, and a cashier was asked to explain
 *  a variance that was never theirs.
 *
 *  One signed field rather than two buttons. Negative is money out, positive is
 *  money in, and the form says which as you type — two fields and a rule about
 *  which one to use is how a payout gets entered as a top-up.
 *
 *  Small amounts, often, with a description nobody checks is the oldest way to
 *  lose cash from a pharmacy. So a payout asks for a category and whether a
 *  receipt was actually seen, and the list shows which entries have no receipt
 *  behind them.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { api, errorText, fmtDateTime, money } from "../api";
import { drawerIsWired, openTheDrawer } from "../labelRun";
import { useStepUp, CANCELLED } from "./StepUp";
import { useToast } from "./Toast";
import { TableSearch, useSearch } from "./Filters";
import Checkbox from "./Checkbox";
import Select from "./Select";
import Th from "./Th";
import { HintedHeading } from "./InfoHint";
import { useAsk } from "./Confirm";
import { PencilSimple, ArrowUUpLeft } from "@phosphor-icons/react";

interface Entry {
  id: number; amount: number; category: string; description: string;
  reference: string; receipt_seen: boolean; created_at?: string | null;
  user?: string;
  /** The row this one undoes, where it undoes one. */
  reverses_id?: number | null;
  /** The row that undid THIS one, where something did. Both come off the
   *  server rather than being worked out here: a screen that offers a
   *  pencil on a settled row offers a press that answers 400. */
  reversed_by?: number | null;
}
interface Listing { net: number; entries: Entry[] }

const CATEGORIES = [
  "Cleaning", "Refreshments", "Transport", "Repairs", "Stationery",
  "Staff welfare", "Bank charges", "Other",
];

/** THE BUTTON CAN BE SOMEWHERE ELSE, BECAUSE ON ONE PAGE IT HAS TO BE.
 *
 *  Reported: "why are there no CRUD buttons in the till expenses page, I
 *  don't even see where they can add an expense at all." Every control was
 *  already there - a primary button, a pencil on each row, an undo on each
 *  row. What was not there was the word. The page is called Till Expenses,
 *  this card is called Petty cash, and the button said "Record a movement",
 *  so somebody looking to add an expense read three screensful and never
 *  met the word they came with; and the one act the page exists for sat in
 *  the middle of it, while every other page in the product puts its primary
 *  act in the page head.
 *
 *  So the owner of this card may put the trigger where that page needs it.
 *  Uncontrolled by default, which is what the shifts screen still wants.
 */
export default function PettyCash({ open: openIs, onOpen, hideTrigger }: {
  /** Controlled, where the page outside owns the button. */
  open?: boolean;
  onOpen?: (open: boolean) => void;
  /** Draw the card without its own button, because the page drew one. */
  hideTrigger?: boolean;
} = {}) {
  const toast = useToast();
  const askFor = useAsk();
  const { guarded, prompt } = useStepUp();
  const [list, setList] = useState<Listing | null>(null);
  /* The tin's own ledger. It is read to find one payment: "what was that
     forty dollars on the fourteenth". */
  const { q, setQ, shown } = useSearch(list?.entries ?? [], (e) =>
    [e.description, e.category, e.reference, e.user]);
  const [busy, setBusy] = useState(false);
  const [openOwn, setOpenOwn] = useState(false);
  /* Controlled when the page outside passed one, its own otherwise. The
     form still opens itself for a correction - `startAfresh` and the
     pencil both call `setOpen` - so the setter has to tell the page, or a
     page holding the button would show "Record" over an open form. */
  const open = openIs === undefined ? openOwn : openIs;
  const setOpen = (to: boolean) => {
    if (openIs === undefined) setOpenOwn(to);
    onOpen?.(to);
  };
  /** The movement being corrected, if one is.
   *
   *  THERE WAS NO WAY TO CORRECT ONE AT ALL. The screen could add a payout
   *  and list it and nothing else, so a cashier who typed 20.00 for a 2.00
   *  bus fare had eighteen dollars missing from their cash on hand for ever
   *  and the only answer was a second entry that made the book say a second
   *  untrue thing. Reported as "i dont see any practical, CRUD buttons in
   *  the Till Expenses page, how is it going to be used". */
  const [editing, setEditing] = useState<Entry | null>(null);

  const [direction, setDirection] = useState<"out" | "in">("out");
  const [amount, setAmount] = useState("");
  const [category, setCategory] = useState(CATEGORIES[0]);
  const [description, setDescription] = useState("");
  const [reference, setReference] = useState("");
  const [receiptSeen, setReceiptSeen] = useState(false);
  /* Which drawer it came out of. The column has been on the record since it
     was written and the form never set one, so every payout in a pharmacy that
     runs two currencies was recorded as an amount with no currency, and a ZiG
     taxi fare taken off a USD drawer is a variance nobody can explain. */
  const [currencyCode, setCurrencyCode] = useState("");
  const [currencies, setCurrencies] = useState<{ code: string; is_base?: boolean }[]>([]);

  useEffect(() => {
    api.get<any>("/api/currency")
      .then((c) => {
        const list = c?.currencies ?? [];
        setCurrencies(list);
        setCurrencyCode((prev) => prev || c?.base || list[0]?.code || "");
      })
      .catch(() => undefined);
  }, []);

  const load = useCallback(() => {
    api.get<Listing>("/api/shifts/petty-cash?limit=50")
      .then(setList)
      .catch((e) => toast.error(errorText(e, "The petty cash could not be listed.")));
  }, [toast]);

  useEffect(load, [load]);

  /* OPENED FROM OUTSIDE MEANS A NEW ONE.
     The card's own button cleared the form before opening it; a page that
     owns the button cannot, so it is cleared here. Only on the way OPEN,
     and only when nothing is being corrected - `correctThis` fills the
     form and then opens it, and wiping that would make the pencil a button
     that blanks the row you pressed it on. */
  const wasOpen = useRef(open);
  useEffect(() => {
    if (openIs !== undefined && open && !wasOpen.current && editing === null) {
      startAfresh();
    }
    wasOpen.current = open;
  });

  /** Put a row's values into the form and open it on that row. */
  function correctThis(e: Entry) {
    setEditing(e);
    setDirection(e.amount < 0 ? "out" : "in");
    setAmount(String(Math.abs(e.amount)));
    setCategory(e.category || CATEGORIES[0]);
    setDescription(e.description || "");
    setReference(e.reference || "");
    setReceiptSeen(!!e.receipt_seen);
    setOpen(true);
  }

  function startAfresh() {
    setEditing(null);
    setAmount(""); setDescription(""); setReference("");
    setReceiptSeen(false); setDirection("out");
    setCategory(CATEGORIES[0]);
  }

  /** Undo a movement by writing its opposite.
   *
   *  NOT A DELETE, and the server will not do one. A cash row that stops
   *  existing takes with it the fact that somebody once said the money
   *  left, and the cash-up that counted it is left explaining a figure with
   *  no entry behind it. Both rows stay and each names the other. */
  async function reverseThis(e: Entry) {
    const go = await askFor({
      title: `Reverse ${money(Math.abs(e.amount))}?`,
      body: `"${e.description || "this movement"}" stays on the book and an `
        + "equal and opposite entry is written beside it, so the drawer "
        + "comes right and the record still says what happened.",
      field: "Why it is being reversed",
      placeholder: "e.g. recorded on the wrong till",
      required: true,
      maxLength: 200,
      confirmLabel: "Reverse it",
      destructive: true,
    });
    if (!go.ok) return;
    try {
      const said = await guarded<any>(
        "pettycash.record",
        (token) => api.post(`/api/shifts/petty-cash/${e.id}/reverse`,
                            { reason: go.value.trim() }, token),
        `Reverse ${money(Math.abs(e.amount))} on the drawer`);
      if (said === CANCELLED) return;
      toast.ok(`${money(Math.abs(e.amount))} reversed.`);
      load();
    } catch (err) {
      toast.error(errorText(err, "That could not be reversed."));
    }
  }

  async function save(e: React.FormEvent) {
    e.preventDefault();
    const value = Number(amount);
    if (!Number.isFinite(value) || value <= 0) {
      toast.error("Enter the amount, as a number greater than zero.");
      return;
    }
    setBusy(true);
    try {
      // The sign is applied here from the chosen direction, so the person typing
      // enters a plain amount and cannot accidentally record a payout as a
      // top-up by forgetting a minus.
      const signed = direction === "out" ? -value : value;
      // CORRECTING ONE, RATHER THAN WRITING ANOTHER. The same form either
      // way: the fields a correction changes are the fields the record has,
      // and a second, smaller form for them would be a second place for the
      // two to disagree.
      if (editing) {
        const why = await askFor({
          title: `Correct ${money(Math.abs(editing.amount))}?`,
          body: "The movement is changed in place and the correction is "
            + "written against your name. A shift that has been cashed up "
            + "cannot be corrected this way - reverse it instead.",
          field: "Why it is being corrected",
          placeholder: "e.g. keyed as 20.00, the slip says 2.00",
          required: true,
          maxLength: 200,
          confirmLabel: "Correct it",
        });
        if (!why.ok) { setBusy(false); return; }
        const said = await guarded<any>(
          "pettycash.record",
          (token) => api.patch(`/api/shifts/petty-cash/${editing.id}`, {
            amount: signed,
            category,
            description: description.trim(),
            reference: reference.trim(),
            receipt_seen: receiptSeen,
            reason: why.value.trim(),
          }, token),
          `Correct ${money(Math.abs(editing.amount))} on the drawer`);
        setBusy(false);
        if (said === CANCELLED) return;
        toast.ok(said?.corrected === false
          ? "Nothing on that movement was different."
          : `${money(Math.abs(signed))} corrected.`);
        setOpen(false);
        startAfresh();
        load();
        return;
      }
      const res = await guarded(
        "pettycash.record",
        (token) => api.post<{ message: string }>("/api/shifts/petty-cash", {
          amount: signed,
          currency_code: currencyCode,
          category: category.trim(),
          description: description.trim(),
          reference: reference.trim(),
          receipt_seen: receiptSeen,
        }, token),
        `${direction} ${value}`,
      );
      if (res === CANCELLED) return;
      // THE MONEY HAS TO COME OUT OF SOMEWHERE, and it comes out of the
      // drawer in front of whoever recorded it. The entry is the record and
      // the drawer is the money, so the drawer opens as soon as the record is
      // written — and a drawer that will not open is said out loud rather
      // than leaving somebody standing there, because the entry is already
      // filed and the cash still has to be found.
      const trouble = await drawerIsWired() ? await openTheDrawer() : "";
      if (trouble) toast.error(`${res.message} The drawer did not open: ${trouble}`);
      else toast.ok(res.message);
      setAmount(""); setDescription(""); setReference(""); setReceiptSeen(false);
      setOpen(false);
      load();
    } catch (err) {
      toast.error(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  const noReceipt = (list?.entries ?? []).filter((e) => e.amount < 0 && !e.receipt_seen);

  return (
    <div className="card">
      {prompt}
      <HintedHeading
        hint="Money that left or entered the drawer without a sale. Counted into what the till should hold, so anything not recorded here shows up as a variance somebody has to explain."
        right={hideTrigger ? undefined : (
          /* A PRIMARY BUTTON, BECAUSE IT IS WHAT THE SCREEN IS FOR.
             It was `secondary small` tucked into a heading, which on a page
             called Till Expenses is the one act somebody came to do, drawn
             as though it were a footnote - and with no edit or reverse
             beside it the screen read as a report rather than a book you
             keep. */
          <button className={`btn ${open ? "secondary" : "primary"} small`}
                  onClick={() => {
                    if (open) { setOpen(false); startAfresh(); }
                    else { startAfresh(); setOpen(true); }
                  }}>
            {open ? "Close" : "Record an expense"}
          </button>
        )}
      >
        Petty cash
      </HintedHeading>

      {open && (
        <form onSubmit={save} className="pc-form">
          {/* WHICH OF THE TWO THIS IS. The same form records a movement and
              corrects one, and a form that looks identical either way is how
              somebody writes a second entry believing they fixed the first. */}
          {editing && (
            <p className="pc-correcting">
              Correcting {money(Math.abs(editing.amount))}
              {editing.description ? ` - ${editing.description}` : ""}.
              {" "}
              <button type="button" className="linkish"
                      onClick={() => { startAfresh(); }}>
                Record a new one instead
              </button>
            </p>
          )}
          <div className="form-row">
            <div className="field">
              <label>Direction</label>
              <Select
                value={String(direction ?? "")}
                onChange={(__value) => setDirection(__value as "out" | "in")}
                options={[{ value: "out", label: "Out of the drawer" }, { value: "in", label: "Into the drawer" }]}
              />
            </div>
            <div className="field">
              <label>Amount</label>
              <input type="number" min="0.01" step="0.01" value={amount}
                onChange={(e) => setAmount(e.target.value)} required />
            </div>
            {/* Which drawer. Only worth asking where there is more than one.
                A single-currency pharmacy should not be made to answer it. */}
            {currencies.length > 1 && (
              <div className="field">
                <label>Out of which drawer</label>
                <Select
                  value={currencyCode}
                  onChange={setCurrencyCode}
                  options={currencies.map((c) => ({
                    value: c.code,
                    label: c.code + (c.is_base ? " (base)" : ""),
                  }))}
                />
              </div>
            )}
            <div className="field">
              <label>Category</label>
              <Select
                value={String(category ?? "")}
                onChange={(__value) => setCategory(__value)}
                options={[...CATEGORIES.map((c) => ({ value: String(c), label: c }))]}
              />
            </div>
          </div>
          <div className="form-row">
            <div className="field">
              <label>What it was for</label>
              <input value={description} onChange={(e) => setDescription(e.target.value)}
                placeholder="e.g. window cleaner, invoice 4471" required />
            </div>
            <div className="field">
              <label>Reference <span className="muted">(optional)</span></label>
              <input value={reference} onChange={(e) => setReference(e.target.value)} />
            </div>
          </div>
          {direction === "out" && (
            <div className="check-row">
              {/* THE SECOND LINE IS A HINT, AND `Checkbox` HAS ONE.
                  Put inside the label it wrapped under the tick as its own
                  line beginning with a full stop - ". Payouts without one
                  are listed separately below." - which is a sentence that
                  starts with punctuation. The component's `hint` draws the
                  same words in the same grey, in the slot built for them. */}
              <Checkbox checked={receiptSeen} onChange={setReceiptSeen}
                        hint="Payouts without one are listed separately below.">
                A receipt was seen for this
              </Checkbox>
            </div>
          )}
          <div className="cu-actions">
            <button className="btn primary" type="submit" disabled={busy}>
              {/* The verb changes with the errand. */}
              {busy ? (editing ? "Correcting…" : "Recording…")
                : editing ? "Save the correction"
                : direction === "out" ? "Record the payout" : "Record the top-up"}
            </button>
          </div>
        </form>
      )}

      {list && (
        <>
          <div className="stat-row">
            <div className="stat">
              <span className="stat-label">Net effect on the drawer</span>
              <span className="stat-value">{money(list.net)}</span>
            </div>
            <div className="stat">
              <span className="stat-label">Payouts with no receipt</span>
              <span className={`stat-value${noReceipt.length ? " is-bad" : ""}`}>
                {noReceipt.length}
              </span>
            </div>
          </div>

          {list.entries.length === 0 ? (
            /* SLIM, because this is the third card down a screen about
               something else and "nothing has been taken out of the drawer"
               is the ordinary answer, not a finding. Fourteen rems of white
               space was being given to it every evening. */
            <div className="empty is-slim">
              Nothing has gone into or out of this drawer except sales.
            </div>
          ) : (
            <div className="cu-scroll">
              <TableSearch value={q} onChange={setQ}
                           placeholder="Find a payment, a category or a name…"
                           shown={shown.length} total={list.entries.length} />
              <table className="pc-table">
                <thead>
                  <tr>
                    <Th className="col-when">When</Th><Th>Category</Th><Th className="col-why wrap-cell">What for</Th>
                    <Th className="num">Amount</Th><Th>Receipt</Th><Th className="col-name">By</Th>
                    {/* The two acts a book needs and this one did not have. */}
                    <Th className="num">{" "}</Th>
                  </tr>
                </thead>
                <tbody>
                  {shown.map((e) => (
                    <tr key={e.id}>
                      <td className="muted">
                        {e.created_at ? fmtDateTime(e.created_at) : "No date"}
                      </td>
                      <td>{e.category || <span className="muted">None</span>}</td>
                      {/* THE REFERENCE IS A SECOND LINE, NOT MORE SENTENCE.
                          `main td > .muted` is inline product-wide and
                          `main td` never wraps, so "Courier fare" and
                          "SLIP-9" ran together and the reversal reasons
                          were cut off mid-word. `.pc-why` says this cell
                          is prose with a reference under it. */}
                      <td className="col-why pc-why">
                        {e.description || <span className="muted">No description</span>}
                        {e.reference && (
                          <div className="muted mono small pc-ref">{e.reference}</div>
                        )}
                      </td>
                      {/* Out is shown negative, because that is what it does to
                          the drawer. A payout displayed as a positive number is
                          how a float reconciles to the wrong figure. */}
                      <td className={`num${e.amount < 0 ? " cu-diff" : ""}`}>
                        {money(e.amount)}
                      </td>
                      <td>
                        {e.amount >= 0 ? <span className="muted">None</span>
                          : e.receipt_seen ? <span className="badge ok">Seen</span>
                            : <span className="badge danger">None</span>}
                      </td>
                      <td className="muted">{e.user ?? ""}</td>
                      {/* CORRECT IT, OR REVERSE IT. A reversal is not a
                          delete: the row stays and its opposite is written
                          beside it, which is what a cash book does and what
                          lets a cash-up still explain itself afterwards. */}
                      <td className="num pc-acts">
                        {/* A SETTLED ROW OFFERS NEITHER. One that has been
                            reversed, and the reversal itself, are both
                            refused by the server - drawing the buttons
                            anyway is two presses that answer 400. What is
                            true is said instead. */}
                        {e.reversed_by ? (
                          <span className="badge muted">reversed</span>
                        ) : e.reverses_id ? (
                          <span className="badge muted">
                            undoes #{e.reverses_id}
                          </span>
                        ) : (
                          <>
                            <button type="button" className="icon-btn"
                                    title={`Correct ${e.description || "this movement"}`}
                                    aria-label={`Correct ${e.description || "this movement"}`}
                                    onClick={() => correctThis(e)}>
                              <PencilSimple size={14} weight="bold" />
                            </button>
                            <button type="button" className="icon-btn is-danger"
                                    title={`Reverse ${e.description || "this movement"}`}
                                    aria-label={`Reverse ${e.description || "this movement"}`}
                                    onClick={() => void reverseThis(e)}>
                              <ArrowUUpLeft size={14} weight="bold" />
                            </button>
                          </>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </div>
  );
}
