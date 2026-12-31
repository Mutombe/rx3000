/** Correct a captured script without voiding it and keying it in again.
 *
 *  A quantity typed as 30 when the prescriber wrote 60, a diagnosis left off a
 *  line that has to carry one to be claimed — these are ordinary, and the only
 *  route was to void the whole script and capture it from scratch, which loses
 *  the Rx number and the register entry with it.
 *
 *  The rule that makes this safe rather than a hole is the server's, and it is
 *  worth repeating on the screen: **what has already been dispensed cannot be
 *  altered.** A line that has left the shelf records something that physically
 *  happened; editing it would make the register disagree with the medicine. So
 *  only the undispensed part is offered, and every correction carries a reason
 *  and a name: a silent edit is indistinguishable from a mistake.
 *
 *  FINDING THE SCRIPT USED TO BE THE DANGEROUS PART.
 *
 *  This asked for an exact Rx number, sent it as `?q=`, and took the first
 *  result. `/api/prescriptions` never declared `q`, so the search was dropped
 *  and the endpoint returned the most recent script in the pharmacy — which
 *  looks identical to a successful lookup. Whatever number was typed, the
 *  screen opened whatever had been captured last, and a correction made there
 *  was applied to the wrong prescription with a reason and a name attached, so
 *  it read afterwards as a deliberate edit nobody had meant to make.
 *
 *  It now searches as you type, the way the medicine field does, and shows the
 *  scripts captured most recently the moment it opens — because the script
 *  being corrected is nearly always one somebody has just keyed in and noticed
 *  a mistake on. You pick a row you can read rather than typing a number you
 *  have to be right about.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { CalendarBlank, MagnifyingGlass, PencilSimple, Table, Trash, Warning, WarningCircle, X } from "@phosphor-icons/react";

import { api, errorText, money } from "../api";
import SetThePrice from "./SetThePrice";
import LineEdit, { type LineEditValues } from "./LineEdit";
import { useOptimistic } from "../hooks/useOptimistic";
import ModalClose from "./ModalClose";
import BusyButton from "./BusyButton";
import { CANCELLED, useStepUp } from "./StepUp";
import { useToast } from "./Toast";
import InfoHint from "./InfoHint";
import { REMOVAL_REASONS } from "../reversal";
import ScriptLabels from "./ScriptLabels";

interface Line {
  id: number; product_id: number; quantity: number;
  dosage_instructions: string; icd10_code: string; supply_days: number;
  /** A price set by hand on this line, per unit. Null means the catalogue
   *  decides, which is what almost every line says. Already serialised by
   *  `PrescriptionItemOut`; this modal simply never read it. */
  unit_price_override?: number | null;
  product?: {
    name: string; strength?: string;
    /** The PACK price and the PACK cost, despite the names - see the model.
     *  `ProductOut` has sent all three since before this modal existed. */
    unit_price?: number; cost_price?: number; units_per_pack?: number;
  } | null;
  /** What has gone out against this line, each with its own quantity.
   *  Typed now rather than `unknown[]`, because the modal has to sum
   *  them: a line dispensed in two parts has two rows and the patient
   *  has the sum, not the count. */
  dispensings?: { quantity?: number | null }[];
}

/** A medicine the catalogue can be swapped to, as the picker hands it over.
 *  The PACK price and the PACK cost despite the names - the same shape
 *  `Line.product` carries, because both come off the catalogue. */
interface Swap {
  id: number; name: string; strength?: string;
  unit_price?: number; cost_price?: number; units_per_pack?: number;
}

/** ONE LINE'S CORRECTION, BEFORE ANYBODY HAS PRESSED ANYTHING.
 *
 *  THIS IS THE WHOLE OF WHAT WAS WRONG WITH THIS DIALOG.
 *
 *  The four fields, the swap and the agreed price were each ONE piece of
 *  state belonging to whichever row happened to be selected, and an effect
 *  on `itemId` wiped all six every time somebody clicked a different row.
 *  So: correct the quantity on line one, click line two to correct its
 *  directions, and line one's correction had silently never existed. The
 *  rows went on showing the server's figures throughout, because they were
 *  drawn from `rx.items` and nothing was ever written there - which is why
 *  "Save it for the correction" looked like it had done nothing. And
 *  "Correct it" posted ONE `/alter` for the selected line, so even the edit
 *  that survived was the only one that could ever have been sent.
 *
 *  Reported from the counter on 31 December 2026: "script altering is not
 *  working at all."
 *
 *  A draft per line, kept until the correction is made or the dialog is
 *  closed. The rows draw themselves from it, so what somebody typed is on
 *  the screen; `Correct it` sends every line that differs, in one call and
 *  behind one code - see `/prescriptions/{id}/correct`.
 */
interface Draft {
  quantity: string;
  supplyDays: string;
  dosage: string;
  /** The medicine this line is to become, or null to leave it alone. */
  swapTo: Swap | null;
  /** Marked to come off the script. Not done until `Correct it`, so it can
   *  be undone on the row - a removal that fired on the press was the one
   *  act in this dialog that could not be taken back by changing it back. */
  remove: boolean;
  /** A price already authorised for the medicine this line WILL hold, put
   *  on the line once the correction has put that medicine there. */
  price: { id: number; each: number; kept?: boolean; productId: number } | null;
}

/** What one unit of this line is priced at, or null where nothing is known.
 *
 *  The hand-set price if there is one, else the catalogue's - which is the
 *  PACK price over the pack size, the same division `Product.per_unit` does
 *  on the server. Null rather than nought where there is no price at all:
 *  "0.00 each" is a claim that it is free, and a medicine nobody has priced
 *  is a different fact from one priced at nothing.
 */
/** What the catalogue asks for one of this medicine.
 *
 *  The starting point when a swap is pending: the medicine coming in has no
 *  agreed price on this script, so the figure to open the dialog at is what it
 *  ordinarily sells for. Opening at nought instead showed "$0.00 for 1" and a
 *  red "below the $5.40 this costs to buy" before the dispenser had typed a
 *  character - a warning about a decision nobody had made.
 */
function catalogueEach(p: { unit_price?: number;
                            units_per_pack?: number }): number {
  return (Number(p.unit_price) || 0)
         / Math.max(1, Number(p.units_per_pack) || 1);
}

function priceNow(line: Line): number | null {
  if (line.unit_price_override !== null && line.unit_price_override !== undefined) {
    return Number(line.unit_price_override);
  }
  const pack = Number(line.product?.unit_price);
  if (!Number.isFinite(pack) || pack <= 0) return null;
  return pack / Math.max(1, Number(line.product?.units_per_pack) || 1);
}

/** Whether a price on this script can still be moved.
 *
 *  The same two the server refuses - see `set_a_line_price`: "This script is
 *  {status}. Its prices are what it was dispensed at." Asked here so the
 *  screen does not offer a button that answers 400.
 */
function canReprice(rx: { status?: string } | null): boolean {
  const status = (rx?.status || "").toLowerCase();
  return status !== "dispensed" && status !== "cancelled";
}

/** A row of the picker: enough to recognise the script without opening it. */
interface Found {
  id: number;
  rx_number: string;
  draft_ref: string;
  patient: string;
  doctor: string;
  patient_id: number | null;
  items: number;
  dispensed_count: number;
  alterations: number;
  state: string;
  created_at: string;
}

function when(iso: string): string {
  if (!iso) return "";
  const d = new Date(iso);
  const today = new Date();
  const sameDay = d.toDateString() === today.toDateString();
  return sameDay
    ? d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })
    : d.toLocaleDateString("en-GB", { day: "2-digit", month: "short" });
}

export default function AlterScript({ onClose, onAltered, rxId,
                                      onOpenInConsole }: {
  onClose: () => void;
  onAltered?: () => void;
  /** Put the script on the dispensary console instead of editing it here.
   *
   *  WHY THE EDITOR IS NOT WHERE THE EDITING SHOULD HAPPEN.
   *
   *  This dialog could change one line of one script: pick the line, type a
   *  quantity, type a dosage, type a reason, enter a code. The console does
   *  all of that already, on every line at once, with the shelf figures, the
   *  interactions, the diagnosis and the prices beside it - because that is
   *  the screen the work is done on. A second, smaller editor for the same
   *  script was a second place for the two to disagree.
   *
   *  So picking a script hands it to the console and closes. Nothing is
   *  created: the same script, its own number, its own line ids. That last
   *  part is what stops "those lines are not on this script" being said to
   *  somebody whose only crime was wanting to help the person in the queue.
   */
  onOpenInConsole?: (rxId: number, patientId: number | null) => void;
  /** THE SCRIPT IS ALREADY KNOWN, so do not make somebody find it.
   *
   *  Opened from a dispensing on the history, or from the script's own page,
   *  the subject is not in doubt — and offering a search there is worse than
   *  redundant. It invites the one mistake this dialog has already made once:
   *  a correction applied to a script that merely looked like the right one.
   *  Given an id, the picker is not drawn at all. */
  rxId?: number;
}) {
  const only = !!rxId;
  /** WHICH HALF OF THE ERRAND IS IN FRONT OF SOMEBODY.
   *
   *  "The lines" is the record - what was prescribed, how much, at what
   *  price. "The labels" is what goes on the box. They are edited in the same
   *  sitting and almost never at the same moment, which is why this is a
   *  switch and not two panes side by side: a dialog showing both at once
   *  would be two dense screens competing for the same attention, and the
   *  lines would lose because the labels are the ones with pictures.
   *
   *  Lines first, because the record is the thing that is wrong when somebody
   *  opens this dialog. */
  const [pane, setPane] = useState<"lines" | "labels">("lines");
  const [term, setTerm] = useState("");
  const [hits, setHits] = useState<Found[]>([]);
  const [looking, setLooking] = useState(false);
  const [cursor, setCursor] = useState(0);

  const [rx, setRx] = useState<any>(null);
  const [opening, setOpening] = useState(false);
  const [failed, setFailed] = useState("");
  const [itemId, setItemId] = useState<number | 0>(0);
  /** EVERY LINE'S CORRECTION, KEYED BY THE LINE. See `Draft`: six pieces of
   *  state belonging to the selected row were six pieces of work lost the
   *  moment somebody clicked another one. */
  const [drafts, setDrafts] = useState<Record<number, Draft>>({});
  /** The claim a funder is still holding that this correction has made
   *  untrue, as the server worked it out. Null the rest of the time, which
   *  is most of it. */
  const [amend, setAmend] =
    useState<{ claim_id: number; claim_number: string; funder: string;
               amount_claimed: number; status: string } | null>(null);
  /** The line whose own editor is open, if one is. */
  const [editing, setEditing] = useState<number | null>(null);
  const [swapQ, setSwapQ] = useState("");
  const [swapHits, setSwapHits] = useState<any[]>([]);
  const [reason, setReason] = useState("");
  /** SO THE BUTTON CAN POINT AT THE FIELD INSTEAD OF REFUSING TO BE PRESSED.
   *  See `correctIt`. */
  const whyRef = useRef<HTMLInputElement>(null);
  /** Whether the price dialog is open over this one.
   *
   *  "Can i also change the price" - asked of this modal, which could correct
   *  the medicine, the quantity, the directions and the days and not the one
   *  figure the patient actually argues about.
   *
   *  IT IS THE SAME DIALOG THE DISPENSARY USES, and that is the whole design.
   *  A price change costs a `script.price_set` code and writes a
   *  `PriceOverride` naming who authorised it; `alter` carries a different
   *  code and no such row. Adding a price field to the alter request would
   *  have been a way round the authorisation rather than through it, so this
   *  opens `SetThePrice`, takes the id it produces, and puts it on the line
   *  through the endpoint that already exists for exactly this.
   */
  const [pricing, setPricing] = useState(false);
  const [priceBusy, setPriceBusy] = useState(false);

  const { guarded, prompt } = useStepUp();
  const navigate = useNavigate();
  const toast = useToast();
  const run = useOptimistic();
  const searchRef = useRef<HTMLInputElement>(null);

  const line: Line | undefined = rx?.items?.find((i: Line) => i.id === itemId);

  /** WHAT THE SERVER SAYS THIS LINE IS. The starting point of every draft and
   *  the thing a draft is compared against to know whether it is a change. */
  function baseline(l: Line): Draft {
    return {
      quantity: String(l.quantity ?? ""),
      supplyDays: String(l.supply_days ?? ""),
      dosage: l.dosage_instructions ?? "",
      swapTo: null, remove: false, price: null,
    };
  }
  /** What this line reads as NOW - the draft where one has been started, and
   *  the server's own values where none has. Every row draws itself from
   *  this, which is how a correction typed into the editor is on the screen
   *  before it has been sent. */
  const draftFor = (l: Line): Draft => drafts[l.id] ?? baseline(l);
  function patch(l: Line | undefined, p: Partial<Draft>) {
    if (!l) return;
    setDrafts((d) => ({ ...d, [l.id]: { ...(d[l.id] ?? baseline(l)), ...p } }));
  }
  /** Is there anything on this line to send? Compared field by field against
   *  the server, so a value typed back to what it already was is not a
   *  correction and does not spend a code. */
  function changed(l: Line): boolean {
    const d = drafts[l.id];
    if (!d) return false;
    const was = baseline(l);
    return d.remove || !!d.swapTo || !!d.price
      || d.quantity !== was.quantity || d.supplyDays !== was.supplyDays
      || d.dosage !== was.dosage;
  }

  /** The selected line's draft. Named `swapTo` and `pendingPrice` still,
   *  because that is what the panels below are about - they are now one
   *  line's two decisions rather than the dialog's. */
  const draft: Draft | null = line ? draftFor(line) : null;
  const swapTo = draft?.swapTo ?? null;
  const pendingPrice = draft?.price ?? null;

  /** The list, live. Empty search means the scripts captured most recently,
   *  which is what somebody coming here to fix a typo is looking for. */
  const load = useCallback(async (q: string) => {
    setLooking(true);
    try {
      const said = await api.get<{ items: Found[] }>(
        `/api/prescriptions/table?per_page=8${q ? `&q=${encodeURIComponent(q)}` : ""}`);
      setHits(said.items ?? []);
      setCursor(0);
    } catch {
      // A picker that cannot load must not trap anybody in the dialog: the
      // list is simply empty and the search can be tried again.
      setHits([]);
    } finally {
      setLooking(false);
    }
  }, []);

  useEffect(() => {
    if (only) { void openId(rxId!); return; }
    void load("");
    searchRef.current?.focus();
  }, [load, only, rxId]);

  // Debounced, at the same rhythm as the medicine search, so a number typed at
  // speed is one request rather than nine. Nothing to debounce when there is
  // no search: a dialog opened on one script must not go looking for others.
  useEffect(() => {
    if (only) return;
    const t = window.setTimeout(() => { void load(term.trim()); }, 220);
    return () => window.clearTimeout(t);
  }, [term, load, only]);

  // THE SEARCH BOX IS THE ONLY THING THAT FOLLOWS THE CURSOR.
  //
  // This used to reset the quantity, the days, the directions, the swap and
  // the agreed price every time the selection moved - which is to say it
  // deleted the work somebody had just done on the line they were leaving.
  // Those all live in that line's own draft now and stay there. What must
  // NOT follow the cursor is a half-typed medicine search: "amox" left in
  // the box while a different row is selected is an offer to swap the wrong
  // line.
  useEffect(() => { setSwapQ(""); setSwapHits([]); }, [itemId]);

  async function openId(id: number) {
    setOpening(true);
    try {
      const full = await api.get<any>(`/api/prescriptions/${id}`);
      setRx(full);
      setReason("");
      // A DIFFERENT SCRIPT IS A DIFFERENT CORRECTION. Also the re-read after
      // one has been made: the drafts have become the server's values, and
      // keeping them would redraw every row as still-changed.
      setDrafts({});
      // ONE CORRECTABLE LINE NEEDS NO CHOOSING, and three do.
      //
      // A script with a single undispensed line offered a radio group of one
      // and a click that could only go one way. Where there is more than one,
      // nothing is picked: the line being corrected is a decision, and a
      // pre-selected one is how the wrong line gets edited by somebody who
      // thought they were choosing.
      const spare = (full?.items ?? []).filter(
        (i: Line) => (i.dispensings?.length ?? 0) === 0);
      setItemId(spare.length === 1 ? spare[0].id : 0);
      setFailed("");
    } catch (e) {
      const said = errorText(e, "That script could not be opened.");
      toast.error(said);
      // With no picker beside it an empty pane would read as a script with
      // nothing on it, so the reason is kept and shown where the lines go.
      setFailed(said);
    } finally {
      setOpening(false);
    }
  }

  const open = (found: Found) => {
    if (onOpenInConsole) {
      // Straight to the console. The patient comes off the row rather than
      // from a second request: the picker already asked for it.
      onOpenInConsole(found.id, found.patient_id ?? null);
      onClose();
      return;
    }
    void openId(found.id);
  };

  /** The catalogue, as they type. Two characters before asking, the same as
   *  every other picker in the product. */
  useEffect(() => {
    if (swapQ.trim().length < 2) { setSwapHits([]); return; }
    const timer = setTimeout(() => {
      api.get<any>(
        `/api/products?q=${encodeURIComponent(swapQ.trim())}&limit=6`)
        .then((d) => setSwapHits(d.items ?? d ?? []))
        .catch(() => setSwapHits([]));
    }, 200);
    return () => clearTimeout(timer);
  }, [swapQ]);

  /** MARK THE LINE TO COME OFF - and press it again to change your mind.
   *
   *  THIS USED TO FIRE ON THE PRESS, with its own confirmation and its own
   *  reason, and go straight to the server. Three things were wrong with
   *  that and they are the same three the rest of this dialog had:
   *
   *  * it spent its own authorisation code, so taking two lines off a script
   *    was two codes with a patient waiting;
   *  * it happened BEFORE "Correct it", so a dispenser who removed a line
   *    and then closed the dialog had removed it anyway - the one act here
   *    that cannot be undone by doing it again;
   *  * and it was the only correction that did not show on the row, because
   *    the row was already gone.
   *
   *  Now it is a mark on that line's draft like any other: the row says it
   *  is coming off, the same press takes the mark back, and nothing reaches
   *  the script until `Correct it` - where ONE code covers the whole
   *  correction and the step-up prompt names what is about to happen.
   */
  function markOff(which?: number) {
    const id = which ?? itemId;
    const target = id
      ? (rx?.items ?? []).find((i: Line) => i.id === id) as Line | undefined
      : undefined;
    if (!rx || !target) return;
    patch(target, { remove: !draftFor(target).remove });
  }

  /** Set this line's price, through the authorisation that owns prices.
   *
   *  Two calls and they are both already written: `/api/price-override`
   *  takes the code and writes the `PriceOverride` row, and
   *  `/items/{id}/price` puts the resulting id on the line. The figure never
   *  travels from this screen to the line directly - the line quotes a row
   *  that was written behind somebody's code, which is the property the
   *  dispensary console has and this modal now shares.
   */
  async function setThePrice(asked: { each: number; keep: boolean;
                                      reason: string }) {
    if (!rx || !line || !line.product) return;
    // WHICH MEDICINE IS BEING PRICED. The one coming in, where one is, and
    // not the one on its way off the script.
    const target = swapTo ?? line.product;
    const targetId = swapTo ? swapTo.id : line.product_id;
    // Nothing has been agreed for a medicine that is not on the line yet, so
    // there is no "before" to compare against - and `0` would read as a price
    // of nothing rather than as no price at all.
    // For a swap, what the medicine coming in ordinarily sells for - that is
    // genuinely the price before this decision, and recording nought there
    // would put a false "was" on the authorisation.
    const before = swapTo ? catalogueEach(swapTo) : priceNow(line);
    if (!Number.isFinite(asked.each) || asked.each < 0) {
      toast.warn("A price has to be a number, and not a negative one.");
      return;
    }
    if (before !== null && Math.abs(asked.each - before) < 0.005) {
      setPricing(false);
      return;
    }
    // THE PRESS CLOSES IT, AND THE WORK HAPPENS BEHIND - `a-press-is-the-
    // decision`, the rule this product already follows everywhere else. The
    // dialog used to await the whole authorisation and close afterwards, so a
    // slow link held a trap over the screen; and because the error path never
    // reached `setPricing(false)`, ANY refusal left it open for ever. That is
    // what "it's not closing the modal when the action button is clicked"
    // actually was, once the double-press had been dealt with.
    //
    // The step-up prompt is a separate overlay, so asking for the code after
    // this dialog has gone is not only safe, it is what every other guarded
    // correction on this screen does.
    run({
      shut: () => { setPricing(false); setPriceBusy(false); },
      failed: "That price could not be set.",
      work: async () => {
      const said = await guarded<{ id: number; now: number; kept?: boolean;
                                   approved_by?: string }>(
        "script.price_set",
        (token) => api.post("/api/price-override", {
          product_id: targetId,
          now: Number(asked.each.toFixed(4)),
          was: before ?? 0,
          quantity: line.quantity,
          reason: asked.reason,
          keep: asked.keep,
        }, token),
        `${target?.name ?? "this line"} · `
        + `${before === null ? "no price" : money(before)} → `
        + `${money(asked.each)} each`,
      );
      if (said === CANCELLED) return;
      // HELD ON THE LINE'S DRAFT, WHETHER OR NOT THERE IS A SWAP.
      //
      // With a swap it has to be: the line does not hold that medicine yet,
      // and the server would refuse the authorisation as being "for a
      // different medicine" - the check that stops one code becoming a
      // standing discount, which must not be loosened to let this through.
      //
      // WITHOUT a swap it used to be posted straight onto the line, which
      // made the price the one thing in this dialog that happened before
      // "Correct it" - so a dispenser who set a price and then closed the
      // dialog had changed the price anyway. Everything here waits for the
      // same press now.
      patch(line, { price: { id: said.id, each: said.now, kept: said.kept,
                             productId: targetId } });
      toast.ok(`${target?.name} goes on at ${money(said.now)} each when you `
               + `press Correct it.`);
      },
    });
  }

  /** A price agreed in the row's editor that has not come back yet. */
  const priceInFlight = useRef<Promise<void> | null>(null);

  /** EVERY LINE SOMEBODY CHANGED, IN ONE CALL AND BEHIND ONE CODE.
   *
   *  This used to send `/alter` for the single selected line, which is why
   *  a dispenser who corrected three lines saw one of them corrected. It
   *  sends `/correct` with the lot - the endpoint that applies the same
   *  per-line rules a dispensed script needs, under one authorisation.
   *
   *  THE DIALOG DOES NOT CLOSE, and that is not a spinner trap: it stays
   *  open showing the corrected rows, because the thing somebody wants to
   *  see after pressing this is that it happened. The drafts stay on the
   *  screen until the re-read replaces them with the server's own values,
   *  so nothing flickers back to what it was.
   */
  async function correctIt() {
    if (!rx) return;
    const todo = lines.filter(changed);
    if (!todo.length) {
      toast.warn("Nothing has been changed yet. Edit a line, swap its "
                 + "medicine, or mark one to come off.");
      return;
    }
    // THE BUTTON TAKES YOU TO THE FIELD RATHER THAN REFUSING TO BE PRESSED.
    //
    // It used to be `disabled` until the reason was typed, and the reason
    // field is at the bottom of a pane that scrolls - so the button was
    // greyed out and the thing that would un-grey it was off the screen.
    // Asked for in exactly those words: "it should just take you to the
    // fields that required to be filled before pressing correct it".
    if (reason.trim().length < 3) {
      whyRef.current?.scrollIntoView({ block: "center", behavior: "smooth" });
      whyRef.current?.focus();
      toast.warn("Say why, and the correction goes on the script with your "
                 + "name beside it.");
      return;
    }
    const ask = todo.map((l) => {
      const d = draftFor(l);
      const was = baseline(l);
      if (d.remove) return { item_id: l.id, remove: true };
      return {
        item_id: l.id,
        remove: false,
        quantity: d.quantity !== was.quantity && d.quantity.trim() !== ""
          ? Number(d.quantity) : null,
        supply_days: d.supplyDays !== was.supplyDays
          && d.supplyDays.trim() !== "" ? Number(d.supplyDays) : null,
        dosage_instructions: d.dosage !== was.dosage ? d.dosage : null,
        product_id: d.swapTo ? d.swapTo.id : null,
      };
    });
    //: The authorisations waiting on the lines that will hold the medicine
    //: they were agreed for. Applied AFTER the correction, never before -
    //: `_hand_set_price` refuses an authorisation for a different medicine,
    //: and until the swap has been written the line still holds the old one.
    const prices = todo
      .filter((l) => !draftFor(l).remove && draftFor(l).price)
      .map((l) => ({ itemId: l.id, held: draftFor(l).price! }));
    const going = todo.length;

    run({
      // Nothing to shut: the drafts stay on the rows until the re-read makes
      // them the server's own values. A failure leaves them exactly where
      // they are, which is what "put it back" would have had to do anyway.
      shut: () => setAmend(null),
      failed: "That correction could not be made. Nothing was changed.",
      work: async () => {
        // ANY PRICE STILL BEING AGREED LANDS FIRST, so the correction below
        // carries it rather than racing it.
        if (priceInFlight.current) await priceInFlight.current;

        const result = await guarded<any>(
          "script.alter",
          (token) => api.post(`/api/prescriptions/${rx.id}/correct`, {
            lines: ask, reason: reason.trim(),
          }, token),
          `Correct ${rx.rx_number}: ${going} `
          + `line${going === 1 ? "" : "s"}`,
        );
        if (result === CANCELLED) return;

        // THE HELD PRICES, NOW THAT THE LINES HOLD THE MEDICINES THEY WERE
        // FOR. If one fails the correction still stands - the medicines have
        // been swapped - so it says which part did not land rather than
        // reporting the whole thing as failed.
        for (const one of prices) {
          try {
            await api.post(
              `/api/prescriptions/${rx.id}/items/${one.itemId}/price`,
              { price_override_id: one.held.id });
          } catch (err) {
            toast.warn(`${rx.rx_number} was corrected, but `
                       + `${money(one.held.each)} each could not be put on `
                       + `the line: ${errorText(err, "it was refused")}`);
          }
        }
        toast.ok(result?.altered === false
          ? `Nothing on ${rx.rx_number} was different.`
          : `${rx.rx_number} corrected: ${going} `
            + `line${going === 1 ? "" : "s"}.`);
        await openId(rx.id);
        offerTheAmendment(result);
        onAltered?.();
      },
    });
  }

  /** What the row's editor saved, taken into the correction.
   *
   *  THE TEXT FIELDS ARE JUST STATE; the price is an authorisation, so it is
   *  taken here and HELD rather than applied. Held for both cases now - with
   *  a swap because the line does not hold that medicine yet, and without one
   *  because "Save it for the correction" has to mean what it says: nothing
   *  this dialog shows is written until Correct it is pressed.
   */
  function keepTheEdit(v: LineEditValues) {
    const l = line;
    if (!l) { setEditing(null); return; }
    // ONTO THE LINE'S OWN DRAFT, which is what the row draws itself from -
    // so "Save it for the correction" changes the row it was opened on.
    // These three went into state belonging to the dialog, and the row went
    // on quoting the server, so the press did nothing anybody could see.
    patch(l, { quantity: v.quantity, supplyDays: v.supplyDays,
               dosage: v.dosage });
    setEditing(null);
    if (!v.priceEach.trim() || !rx) return;
    // THE AUTHORISATION IS KEPT, NOT JUST STARTED.
    //
    // The editor closes on the press, as every decision in this product
    // does, and the code is asked for behind it. "Correct it" could then be
    // pressed while that is still in the air, and the price would be
    // authorised against a line that had already been corrected without it -
    // agreed, recorded, and applied to nothing. `save` waits on this.
    const target = swapTo ?? l.product;
    const targetId = swapTo ? swapTo.id : l.product_id;
    const before = swapTo ? catalogueEach(swapTo) : priceNow(l);
    const each = Number(v.priceEach);
    priceInFlight.current = (async () => {
      try {
        const said = await guarded<{ id: number; now: number; kept?: boolean }>(
          "script.price_set",
          (token) => api.post("/api/price-override", {
            product_id: targetId,
            now: Number(each.toFixed(4)),
            was: before ?? 0,
            quantity: l.quantity,
            reason: v.priceReason,
            keep: false,
          }, token),
          `${target?.name ?? "this line"} · `
          + `${before === null ? "no price" : money(before)} \u2192 `
          + `${money(each)} each`,
        );
        if (said === CANCELLED) return;
        patch(l, { price: { id: said.id, each: said.now, kept: said.kept,
                            productId: targetId } });
      } catch (err) {
        toast.warn(`That price was not agreed: `
                   + `${errorText(err, "it was refused")}`);
      } finally {
        priceInFlight.current = null;
      }
    })();
  }

  /** A funder is holding a claim that no longer describes this dispensing.
   *
   *  THE OFFER IS A SCREEN, NOT A TOAST THAT DOES IT FOR THEM. Sending an
   *  amendment is a message to a medical aid about money, and it is the
   *  counter's to send, not something a correction should do on its way
   *  past. The server works out that one is owed and says so; this puts it
   *  in front of somebody who can act on it.
   *
   *  Deliberately nothing at all when no claim is affected. A cash script,
   *  or a correction to the directions, leaves a funder's record perfectly
   *  true, and announcing that would be a notice nobody asked for. */
  function offerTheAmendment(result: any) {
    const owed = result?.claim_to_amend;
    if (!owed || !rx) { setAmend(null); return; }
    setAmend(owed);
  }

  const lines: Line[] = (rx?.items ?? []).map((i: Line) => ({
    ...i, dispensings: i.dispensings ?? [],
  }));
  /** HOW MANY LINES ARE WAITING TO BE CORRECTED. On the button, so the
   *  press is about the whole correction rather than the selected row. */
  const waiting = lines.filter(changed).length;

  /** Arrow keys move through the list and Enter opens, so a script can be found
   *  and opened without the hand leaving the keyboard — the same way the
   *  medicine lane works. */
  function onSearchKey(e: React.KeyboardEvent) {
    if (e.key === "ArrowDown") { e.preventDefault(); setCursor((c) => Math.min(c + 1, hits.length - 1)); }
    if (e.key === "ArrowUp") { e.preventDefault(); setCursor((c) => Math.max(c - 1, 0)); }
    if (e.key === "Enter" && hits[cursor]) { e.preventDefault(); void open(hits[cursor]); }
  }

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal modal-wide alt-modal" onClick={(e) => e.stopPropagation()}>
        <ModalClose onClose={onClose} />
        <h2>Alter a script
          <InfoHint>
            Corrects a captured script without voiding it, so it keeps its Rx
            number and its place in the register. Anything already dispensed
            cannot be changed. That line records something that physically
            happened.
          </InfoHint>
        </h2>

        {/* HUNTING: a search and what it found, and the whole dialog is
            theirs. Opened on one script there is no search; with a script
            chosen the lines take the right-hand pane. */}
        <div className={`alt-split${only ? " alt-one" : ""}`
                        + `${!only && !rx ? " alt-hunting" : ""}`}>
          {/* FIND IT. Live, and showing the most recent before a key is
              pressed, because the script being corrected is usually the one
              just captured. Not drawn at all when the caller already knows
              which script this is. */}
          {!only && (
          <div className="alt-find">
            <div className="alt-search">
              <MagnifyingGlass size={16} />
              <input ref={searchRef} type="search" value={term}
                     onChange={(e) => setTerm(e.target.value)}
                     onKeyDown={onSearchKey}
                     aria-label="Search scripts by number, patient, ID or prescriber"
                     placeholder="Number, patient, ID or prescriber" />
            </div>
            <div className="alt-list-head">
              {term.trim() ? `Matching “${term.trim()}”` : "Captured most recently"}
              {looking && <span className="muted"> · looking</span>}
            </div>
            <ul className="alt-list">
              {hits.map((h, i) => (
                <li key={h.id}>
                  <button type="button"
                          className={`alt-hit${rx?.id === h.id ? " is-open" : ""}`
                            + `${i === cursor ? " is-cursor" : ""}`}
                          onMouseEnter={() => setCursor(i)}
                          onClick={() => void open(h)}>
                    <span className="alt-hit-top">
                      <b>{h.rx_number || h.draft_ref || `#${h.id}`}</b>
                      <span className={`badge ${h.state === "ONHOLD" ? "danger"
                        : h.state === "COLLECTED" ? "muted" : "warn"}`}>{h.state}</span>
                    </span>
                    <span className="alt-hit-who tone-person">
                      {h.patient || "no patient on file"}
                    </span>
                    <span className="alt-hit-meta">
                      <CalendarBlank size={12} /> {when(h.created_at)}
                      {" · "}{h.items} line{h.items === 1 ? "" : "s"}
                      {h.dispensed_count > 0 && `, ${h.dispensed_count} dispensed`}
                      {h.alterations > 0 && (
                        <span className="alt-hit-altered"> · altered {h.alterations}×</span>
                      )}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
            {!looking && hits.length === 0 && (
              <div className="empty alt-empty">
                <b>Nothing matches that</b>
                <p>Search by the Rx number, the patient, their ID or the prescriber.</p>
              </div>
            )}
          </div>
          )}

          {/* CORRECT IT. Not drawn at all until there is a script to
              correct, so the space belongs to the search and what it found.
              It used to hold "Choose a script on the left", which is a
              sentence describing the dialog to somebody already using it -
              furniture by the second visit, and it was taking half the width
              from the results. */}
          {(rx || failed || only) && (
          <div className="alt-work">
            {!rx ? (
              failed ? (
                <div className="empty alt-empty">
                  <b>That script could not be opened</b>
                  <p>{failed}</p>
                  <p data-said className="muted">
                    Nothing has been changed. Close this and try it again from
                    the script's own page.
                  </p>
                </div>
              ) : (
                /* Opened on one script: there is no list to choose from and
                   the script is on its way. */
                <div className="empty alt-empty">
                  <b>Opening the script</b>
                  <p>Its lines appear here in a moment.</p>
                </div>
              )
            ) : (
              <>
                <div className="alt-chosen">
                  <b className="tone-script">{rx.rx_number || rx.draft_ref}</b>
                  <span className="muted">
                    {rx.patient ? ` · ${rx.patient.first_name} ${rx.patient.last_name}` : ""}
                  </span>
                  {/* THE SWITCH SITS ON THE SCRIPT'S OWN LINE, not above it.
                      Both halves are about this one script, so a second row
                      naming nothing would be a bar for the sake of a bar. */}
                  {/* `.seg` IS THE PRODUCT'S SEGMENTED CONTROL and it already
                      exists. A switch drawn specially for this dialog would be
                      a second one to keep in step with the first, and the one
                      that falls behind is always the rarer. */}
                  <div className="seg alt-switch" role="tablist"
                       aria-label="The script or its labels">
                    <button type="button" role="tab" id="alt-tab-lines"
                            aria-selected={pane === "lines"}
                            aria-controls="alt-pane-lines"
                            className={pane === "lines" ? "on" : ""}
                            onClick={() => setPane("lines")}>Lines</button>
                    <button type="button" role="tab" id="alt-tab-labels"
                            aria-selected={pane === "labels"}
                            aria-controls="alt-pane-labels"
                            className={pane === "labels" ? "on" : ""}
                            onClick={() => setPane("labels")}>Labels</button>
                  </div>
                </div>

                {pane === "labels" ? (
                  <div className="alt-pane" id="alt-pane-labels" role="tabpanel"
                       aria-labelledby="alt-tab-labels">
                    <ScriptLabels rxId={rx.id} />
                  </div>
                ) : (
                <div className="alt-pane" id="alt-pane-lines" role="tabpanel"
                     aria-labelledby="alt-tab-lines">

                {/* The lines as rows rather than a dropdown. A dropdown hides
                    which of them can be corrected behind a click, and that is
                    the one thing worth seeing before choosing. */}
                <div className="alt-lines" role="radiogroup" aria-label="Which line to correct">
                  {lines.map((i) => {
                    /* HOW MUCH HAS GONE, not whether anything has.
                       A line dispensed in two parts has two rows, and the
                       patient has the sum of them, not "2". */
                    const out = (i.dispensings ?? [])
                      .reduce((n, d) => n + (d.quantity ?? 0), 0);
                    /* WHAT THIS ROW SAYS NOW. The draft where somebody has
                       started one, so a quantity typed into the editor is on
                       the row the moment it is saved - which is the whole of
                       "the updates i would have made should be persistent to
                       show here as well". */
                    const d = draftFor(i);
                    const moved = changed(i);
                    const each = d.price ? d.price.each : priceNow(i);
                    const name = d.swapTo
                      ? `${d.swapTo.name}${d.swapTo.strength
                          ? ` ${d.swapTo.strength}` : ""}`
                      : `${i.product?.name ?? `#${i.product_id}`}`
                        + `${i.product?.strength ? ` ${i.product.strength}` : ""}`;
                    /* THE LINE AND ITS TWO ACTS, on one row.
                       The row itself still chooses which line is being
                       corrected; the two buttons beside it are their own
                       controls, so they sit OUTSIDE the radio rather than
                       inside it - a button nested in a button is not a thing
                       a browser can do, and the row would have swallowed
                       both presses. */
                    return (
                      <div className="alt-line-row" key={i.id}>
                      <button type="button"
                              /* A DISPENSED LINE IS STILL SELECTABLE.
                                 It used to be disabled outright, so the one
                                 correction people actually need on a line
                                 that has gone out - the directions on the
                                 label - could not be reached at all, and the
                                 counter was told to reverse a real dispensing
                                 to fix a typo. Only the medicine, a quantity
                                 below what has gone, and removing the line
                                 are refused now, and the server says which. */
                              disabled={opening}
                              className={`alt-line${itemId === i.id ? " is-picked" : ""}`
                                + `${out ? " is-gone" : ""}`
                                + `${moved ? " is-changed" : ""}`
                                + `${d.remove ? " is-off" : ""}`}
                              title={d.remove
                                ? "Coming off the script when you press "
                                  + "Correct it. Press the bin again to keep it."
                                : out
                                ? `${out} already dispensed: the stock is put `
                                  + "right both ways if you change the "
                                  + "medicine, and a quantity cannot go below "
                                  + `${out}`
                                : undefined}
                              onClick={() => setItemId(i.id)}>
                        <span className="alt-line-name tone-medicine">
                          {name}
                        </span>
                        {d.swapTo && (
                          <span className="alt-line-was">
                            was {i.product?.name ?? `#${i.product_id}`}
                          </span>
                        )}
                        <span className="alt-line-qty">
                          ×{d.quantity || i.quantity}
                        </span>
                        {/* WHAT THE PENCIL CHANGES, ON THE ROW IT CHANGES IT
                            ON. The numbers moved into the editor, and a list
                            that then showed only a name would make somebody
                            open four dialogs to find the line they meant. */}
                        {each !== null && (
                          <span className="alt-line-each">
                            {money(each)} each
                          </span>
                        )}
                        {d.supplyDays ? (
                          <span className="alt-line-days">
                            {d.supplyDays}d
                          </span>
                        ) : null}
                        {out > 0 && (
                          <span className="badge muted">{out} dispensed</span>
                        )}
                        {/* WHAT IS WAITING ON THIS ROW, said on the row.
                            A correction that is typed, saved and invisible
                            is one somebody types twice. */}
                        {d.remove ? (
                          <span className="badge danger">coming off</span>
                        ) : moved ? (
                          <span className="badge warn">changed</span>
                        ) : null}
                      </button>
                      {/* EDIT. Opens the one line's own editor: how many,
                          how long, what the label says and what it costs,
                          together, instead of four fields that belong to
                          whichever row happens to be chosen. It picks the
                          line first, because a correction is sent for one
                          line and the editor must be about the line whose
                          button was pressed. */}
                      <button type="button" className="alt-line-act"
                              disabled={opening}
                              title={`Edit ${i.product?.name ?? "this line"}`}
                              aria-label={`Edit ${i.product?.name ?? "this line"}`}
                              onClick={() => { setItemId(i.id); setEditing(i.id); }}>
                        <PencilSimple size={14} weight="bold" />
                      </button>
                      {/* AND TAKE IT OFF. Red, and on the far side, because
                          it is the one correction here that cannot be
                          corrected back. It asks for its own reason. */}
                      <button type="button"
                              className={`alt-line-act is-danger`
                                + `${d.remove ? " is-on" : ""}`}
                              disabled={opening}
                              title={d.remove
                                ? `Keep ${i.product?.name ?? "this line"} on the script`
                                : `Take ${i.product?.name ?? "this line"} off the script`}
                              aria-pressed={d.remove}
                              aria-label={d.remove
                                ? `Keep ${i.product?.name ?? "this line"} on the script`
                                : `Take ${i.product?.name ?? "this line"} off the script`}
                              onClick={() => { setItemId(i.id); markOff(i.id); }}>
                        <Trash size={14} weight="bold" />
                      </button>
                      </div>
                    );
                  })}
                  {lines.length === 0 && (
                    <p className="muted small">This script has no lines on it.</p>
                  )}
                  {lines.length > 0 && lines.every((i) => (i.dispensings?.length ?? 0) > 0) && (
                    /* NOT "none of it can be altered" ANY MORE, which was both
                       the old rule and the reason somebody read this and
                       closed the modal. What is actually true is narrower. */
                    <p className="alt-all-gone">
                      <Warning size={13} weight="fill" /> Every line here has
                      been dispensed. All of it can still be corrected - the
                      medicine, the quantity upwards, the directions, the days
                      - and the shelf is put right both ways. A line taken off
                      puts back what went out. Only a quantity below what has
                      already gone is refused.
                    </p>
                  )}
                </div>

                {line && (
                  <>
                    {/* WHICH MEDICINE, above the numbers about it. Everything
                        below describes this line; if the line is the wrong
                        medicine entirely then none of it is worth typing, so
                        the swap comes first. */}
                    <div className="field">
                      <label>Medicine</label>
                      {swapTo ? (
                        <div className="product-pick">
                          <span>
                            <b className="tone-medicine">{swapTo.name}</b> {swapTo.strength ?? ""}
                            <span className="muted"> · swapping in</span>
                          </span>
                          <button type="button" className="btn ghost small"
                                  onClick={() => { patch(line, { swapTo: null,
                                                                 price: null });
                                                   setSwapQ(""); }}>
                            Leave it as it is
                          </button>
                        </div>
                      ) : (
                        <>
                          <div className="product-pick is-current">
                            <span>
                              <b className="tone-medicine">
                                {line.product?.name ?? `#${line.product_id}`}
                              </b>{" "}
                              {line.product?.strength ?? ""}
                            </span>
                            <span className="muted small">on the script now</span>
                          </div>
                          <input type="search" value={swapQ}
                                 placeholder="Swap it for another medicine…"
                                 onChange={(e) => setSwapQ(e.target.value)} />
                          {swapHits
                            .filter((p: any) => p.id !== line.product_id)
                            .map((p: any) => (
                            <div key={p.id} className="product-pick"
                                 role="button" tabIndex={0}
                                 onClick={() => { patch(line, { swapTo: p });
                                                  setSwapQ(""); }}
                                 onKeyDown={(e) => {
                                   if (e.key === "Enter" || e.key === " ") {
                                     e.preventDefault();
                                     patch(line, { swapTo: p }); setSwapQ("");
                                   }
                                 }}>
                              <span><b className="tone-medicine">{p.name}</b> {p.strength ?? ""}</span>
                              <span className="muted small">
                                {p.here ?? p.quantity_on_hand ?? 0} on the shelf
                              </span>
                            </div>
                          ))}
                        </>
                      )}
                      {swapTo && (
                        <span className="field-hint">
                          Any price agreed for the old medicine is cleared with
                          the swap - it was agreed for a different product.
                          {" "}Change the price below to agree one for
                          {" "}{swapTo.name}.
                        </span>
                      )}
                      {/* SAID, BECAUSE IT HAS NOT HAPPENED YET. An authorised
                          price that goes on at Correct it and nowhere else is
                          invisible between the two presses, and an invisible
                          agreed price is one somebody authorises twice. */}
                      {pendingPrice && swapTo
                        && pendingPrice.productId === swapTo.id && (
                        <span className="field-hint">
                          {swapTo.name} goes on at {money(pendingPrice.each)}
                          {" "}each when you press Correct it.
                        </span>
                      )}
                    </div>

                    {/* THE FOUR FIELDS HAVE MOVED ONTO THE ROW THEY DESCRIBE.
                        They stood here, under the list, belonging to whichever
                        line happened to be chosen - which reads as a guess the
                        moment a script has more than one line, and gave the
                        row itself nothing to say for itself. The pencil on
                        each row opens them, against that row's medicine.

                        What is still here is what is NOT about one line's
                        numbers: which medicine the line is for, and why any of
                        this is being changed. */}

                    {/* THE PRICE, WHICH THIS MODAL COULD NOT TOUCH.
                        It could correct the medicine, the quantity, the
                        directions and the days - everything except the one
                        figure the patient argues about. The button opens the
                        dispensary's own price dialog rather than putting a
                        field here, because a price costs a different code and
                        leaves a different record. */}
                    <div className="field alter-price">
                      <label>Price</label>
                      <div className="alter-price-row">
                        <span>
                          {/* THE MEDICINE COMING IN, WHERE ONE IS. With a swap
                              chosen this row went on quoting the outgoing
                              medicine's agreed price - $4.50 beside a line
                              about to become a different medicine entirely -
                              which is the same mistake the dialog above it
                              made, one line higher up. Nothing is agreed for
                              the incoming medicine yet, so what is true is
                              what the catalogue asks for it. */}
                          {swapTo
                            ? <>
                                <b>{money(catalogueEach(swapTo))}</b> each
                                {" "}<span className="muted small">
                                  · what the catalogue asks for {swapTo.name};
                                  nothing is agreed for it on this script yet
                                </span>
                              </>
                            : priceNow(line) === null
                            ? "Nothing is recorded for this medicine's price."
                            : <>
                                <b>{money(priceNow(line)!)}</b> each
                                {(line.quantity || 0) > 1 && <>
                                  {" "}· {money(priceNow(line)! * line.quantity)}
                                  {" "}for {line.quantity}
                                </>}
                                {line.unit_price_override !== null
                                  && line.unit_price_override !== undefined
                                  && <span className="muted small"> · set by hand</span>}
                              </>}
                        </span>
                        {/* REFUSED WHERE THE SERVER WOULD REFUSE IT, and said
                            rather than hidden. `set_a_line_price` answers
                            "this script is dispensed, its prices are what it
                            was dispensed at" - so offering the button there
                            would be a control that 400s. */}
                        {canReprice(rx) ? (
                          <button type="button" className="btn small secondary"
                                  disabled={priceBusy || !line.product}
                                  onClick={() => setPricing(true)}>
                            Change the price
                          </button>
                        ) : (
                          <span className="muted small">
                            This script is {rx.status}. Its prices are what it
                            was dispensed at.
                          </span>
                        )}
                      </div>
                    </div>

                  </>
                )}

                {/* AND THE REASON, WHATEVER IS SELECTED.
                    It sat inside the block above, which only draws when a
                    row is chosen - so on a script with more than one line
                    (nothing is pre-selected, deliberately) the field the
                    correction cannot go without was not on the screen at
                    all. It is about the whole correction, not the selected
                    row, so it belongs out here with the list. */}
                <div className="field alt-why">
                  <label htmlFor="alt-why">Why</label>
                  {/* ONE REASON FOR THE WHOLE CORRECTION, not one per line.
                      Every line being corrected is being corrected for the
                      same reason - that is what makes it one correction and
                      one code - and asking four times produced four copies
                      of the same sentence. */}
                  <input id="alt-why" ref={whyRef} value={reason}
                         list="alt-why-said" maxLength={200}
                         onChange={(e) => setReason(e.target.value)}
                         placeholder="e.g. prescriber wrote 60, captured as 30" />
                  <datalist id="alt-why-said">
                    {REMOVAL_REASONS.map((r) => <option key={r} value={r} />)}
                  </datalist>
                  <span className="field-hint">
                    Written into the script with your name. A silent edit is
                    indistinguishable from a mistake.
                  </span>
                </div>
                </div>
                )}
              </>
            )}
          </div>
          )}
        </div>

        {/* THE CORRECT BUTTON BELONGS TO THE LINES, so it is not drawn over
            the labels. A primary action that does nothing to what is on
            screen is worse than no action: somebody presses it, the dialog
            reports a correction, and the sticker they were looking at is
            unchanged. The labels print from their own buttons, where the
            thing being printed is. */}
        {/* THE FUNDER IS HOLDING SOMETHING THAT IS NO LONGER TRUE.
            Drawn only when the server says so, and it carries the button
            that puts it right - a notice that only announces a problem
            sends somebody hunting for the screen that can act on it. */}
        {/* THE ROW'S OWN EDITOR. Mounted against the line that was pressed
            and against the medicine that line will HOLD - the incoming one
            where a swap has been chosen, so the figures being typed are
            about the medicine the patient is going to get. */}
        {editing !== null && line && (
          <LineEdit
            medicine={swapTo
              ? `${swapTo.name}${swapTo.strength ? ` ${swapTo.strength}` : ""}`
              : `${line.product?.name ?? `#${line.product_id}`}`
                + `${line.product?.strength ? ` ${line.product.strength}` : ""}`}
            priceNow={swapTo ? catalogueEach(swapTo) : priceNow(line)}
            priceSaid={swapTo
              ? `What the catalogue asks for ${swapTo.name}. Nothing is `
                + `agreed for it on this script yet.`
              : line.unit_price_override !== null
                && line.unit_price_override !== undefined
                ? `Agreed on ${rx?.rx_number ?? "this script"}.`
                : "What the catalogue asks for it."}
            initial={{ quantity: draft?.quantity ?? "",
                       supplyDays: draft?.supplyDays ?? "",
                       dosage: draft?.dosage ?? "" }}
            onSave={keepTheEdit}
            onClose={() => setEditing(null)} />
        )}
        {amend && rx && (
          <div className="alt-amend">
            <WarningCircle size={16} weight="fill" />
            <div className="alt-amend-say">
              <b>{amend.funder} is holding claim {amend.claim_number}</b>
              <span>
                It describes what this script said before the correction
                {amend.amount_claimed > 0
                  ? `, and ${money(amend.amount_claimed)} was claimed on it`
                  : ""}. Sending an amendment replaces it at the funder,
                under the same script number.
              </span>
            </div>
            {/* NO `busy` PROP: BusyButton holds the promise this returns
                and works its own busy state out from it. */}
            <BusyButton className="btn primary" busyLabel="Sending…"
                        onClick={async () => {
                          try {
                            const out = await guarded<any>(
                              "script.alter",
                              (token) => api.post(
                                `/api/prescriptions/${rx.id}/amend-claim`,
                                { claim_id: amend.claim_id,
                                  reason: reason.trim() }, token),
                              `Amend claim ${amend.claim_number}`);
                            if (out === CANCELLED) return;
                            toast.ok(`${amend.funder} has the correction: `
                                     + `${out?.status || "sent"}.`);
                            setAmend(null);
                            onAltered?.();
                          } catch (err) {
                            toast.warn(
                              `The amendment was not accepted: `
                              + `${errorText(err, "the funder refused it")}`);
                          }
                        }}>
              Send the amendment
            </BusyButton>
            <button type="button" className="btn ghost"
                    onClick={() => setAmend(null)}>Not now</button>
          </div>
        )}
        {/* AND ONLY ONCE THERE IS A SCRIPT TO CORRECT.
            While the picker is still being searched there is nothing for
            "Correct it" to act on - it was drawn anyway and did nothing at
            all when pressed, which is worse than a button that refuses,
            because a press that produces no answer reads as a broken
            screen. The other two already guarded themselves. */}
        {pane === "lines" && rx && (
        <div className="modal-actions">
          {/* ITS OWN ACT, on the far side of the row. Correcting a line and
              taking it off are different kinds of thing, and the one that
              cannot be corrected back should not sit under the same hand as
              the one that can. It does not need the Why field above, because
              it asks for its own. */}
          {line && (
            <button type="button" className="btn ghost alt-remove"
                    onClick={() => markOff()}>
              <Trash size={14} weight="bold" />
              {draft?.remove ? " Keep this line on" : " Take this line off"}
            </button>
          )}
          {/* THE SAME SCRIPT, ON THE COUNTER'S OWN TABLE.
              Asked for: this dialog corrects one line at a time, which is
              right for a typo and wrong for a script that needs three things
              changed and then handing over. The console does all of it on
              one table and dispenses at the end, so the choice belongs here,
              beside the other way of doing it.

              It carries `correcting`, so the console opens knowing what kind
              of visit this is rather than meeting the dispenser with the
              refusals that exist to stop a second issue. */}
          {rx && (
            <button type="button" className="btn alt-to-console"
                    onClick={() => {
                      navigate(`/dispense?rx=${rx.id}&correcting=1`);
                      onClose();
                    }}>
              <Table size={14} weight="bold" /> Open in the console
            </button>
          )}
          {/* NEVER MUTED. A disabled primary button is a dead end:
              it says something is missing and not what, and here the
              thing missing was usually the Why field at the bottom of a
              pane that scrolls. It presses, and it takes you to what it
              needs. */}
          <BusyButton className="btn primary" onClick={correctIt}
                      busyLabel="Correcting…"><PencilSimple size={14} weight="bold" /> 
            {waiting > 0
              ? `Correct ${waiting} line${waiting === 1 ? "" : "s"}`
              : "Correct it"}
          </BusyButton>
        </div>
        )}
        {prompt}
      </div>
      {/* OVER THIS ONE, not instead of it. The alter modal keeps whatever has
          been typed into it - a quantity half corrected, a reason written -
          because setting a price is a step inside the errand, not a different
          errand. */}
      {/* AGAINST THE MEDICINE COMING IN, where one is. A dispenser who has
          chosen a replacement and then presses "Change the price" means the
          replacement - the old medicine is on its way off the script and its
          price is cleared with the swap. This dialog showed the old one's
          name and its shelf price, so the figure typed against it was
          reasoned about the wrong medicine entirely. */}
      {pricing && line && (swapTo || line.product) && (() => {
        const target = swapTo ?? line.product!;
        const pack = Math.max(1, Number(target.units_per_pack) || 1);
        return (
        <SetThePrice
          name={target.name}
          strength={target.strength}
          quantity={Number(draft?.quantity) || line.quantity}
          shelf={(Number(target.unit_price) || 0) / pack}
          cost={(Number(target.cost_price) || 0) / pack}
          current={swapTo ? catalogueEach(swapTo) : (priceNow(line) ?? 0)}
          busy={priceBusy}
          onCancel={() => setPricing(false)}
          onSet={setThePrice}
        />
        );
      })()}
    </div>
  );
}
