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
import { useAsk } from "./Confirm";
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
  const askFor = useAsk();
  const [quantity, setQuantity] = useState("");
  /** The medicine to swap this line to, and the search behind it. Null means
   *  "leave it as it is", which is why it is not seeded from the line: a
   *  product_id sent back unchanged is a no-op the server has to spot, and a
   *  swap field pre-filled with the current medicine reads like a choice
   *  somebody already made. */
  const [swapTo, setSwapTo] = useState<{ id: number; name: string;
                                         strength?: string;
                                         /* The PACK price and PACK cost,
                                            despite the names - the same shape
                                            `Line.product` carries, because
                                            both come off the catalogue. Held
                                            so the price dialog can be opened
                                            against the medicine coming IN. */
                                         unit_price?: number;
                                         cost_price?: number;
                                         units_per_pack?: number } | null>(null);
  /** A price authorised for the medicine being SWAPPED IN, waiting for the
   *  swap that makes it applicable.
   *
   *  The old behaviour priced whatever the line holds now, so a dispenser
   *  swapping A for B and setting a price set it on A - the medicine about to
   *  leave the script - and B went out at the catalogue price. The server
   *  cannot be told otherwise in that order: `_hand_set_price` refuses "an
   *  authorisation for a different medicine", and rightly, because that check
   *  is what stops one code becoming a standing discount.
   *
   *  So the authorisation is taken now, against B, and applied the moment the
   *  swap has happened - inside the same correction, by `save`. The figure
   *  still never travels from this screen to the line: the line quotes the
   *  row written behind somebody's code. */
  const [pendingPrice, setPendingPrice] =
    useState<{ id: number; each: number; kept?: boolean;
               productId: number } | null>(null);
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
  const [dosage, setDosage] = useState("");
  const [supplyDays, setSupplyDays] = useState("");
  const [reason, setReason] = useState("");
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

  // Whatever the line holds now, so a correction starts from the current value
  // rather than from empty — retyping a quantity that was already right is how
  // a second mistake gets made while fixing the first.
  useEffect(() => {
    if (!line) return;
    // A medicine chosen for the PREVIOUS line must not follow the cursor to
    // this one: that is a swap nobody asked for, applied to the wrong row.
    setSwapTo(null); setSwapQ(""); setSwapHits([]);
    // A price agreed for a medicine that is no longer being swapped in is a
    // price for nothing. Dropped with the line, exactly as the swap is.
    setPendingPrice(null);
    setQuantity(String(line.quantity ?? ""));
    setDosage(line.dosage_instructions ?? "");
    setSupplyDays(String(line.supply_days ?? ""));
  }, [itemId]);

  async function openId(id: number) {
    setOpening(true);
    try {
      const full = await api.get<any>(`/api/prescriptions/${id}`);
      setRx(full);
      setReason("");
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

  /** Take the line off the script. Its own act, with its own confirmation:
   *  removal is the one correction here that cannot be undone by correcting
   *  it back, so it does not share a button with the edits. */
  /** `which` IS PASSED, NEVER READ BACK OFF THE SELECTION.
   *
   *  The row's bin selects the line and asks in the same press, and React
   *  has not applied the selection by the time this runs - so reading
   *  `itemId` here would take off whichever line happened to be chosen
   *  before. The footer's button passes the selected id; the row's passes
   *  its own. Nothing is inferred. */
  async function removeLine(which?: number) {
    const id = which ?? itemId;
    const target = id
      ? (rx?.items ?? []).find((i: Line) => i.id === id) as Line | undefined
      : undefined;
    if (!rx || !id || !target) return;
    const name = target.product?.name ?? `#${target.product_id}`;
    const go = await askFor({
      title: `Take ${name} off ${rx.rx_number}?`,
      body: "The line goes from the script. What has been dispensed, billed "
        + "or entered in the register cannot be removed, and the record of "
        + "this stays on the script with your name.",
      field: "Why it is coming off",
      suggestions: REMOVAL_REASONS,
      placeholder: "Or type the reason",
      required: true,
      maxLength: 200,
      confirmLabel: "Take it off",
      destructive: true,
    });
    if (!go.ok) return;
    run({
      // DELIBERATELY NOT onClose. The edits shut the modal because correcting
      // one line is the whole errand; a script captured with a duplicate on
      // it usually has one more thing wrong with it, and closing after each
      // removal means finding the script again every time.
      shut: () => setItemId(0),
      work: async () => {
        const result = await guarded(
          "script.alter",
          (token) => api.post(`/api/prescriptions/${rx.id}/alter`, {
            item_id: id, remove: true, reason: go.value.trim(),
          }, token),
          `Remove a line from ${rx.rx_number}`,
        );
        if (result === CANCELLED) return;
        toast.ok(`${name} taken off ${rx.rx_number}.`);
        await openId(rx.id);
        onAltered?.();
      },
      failed: "That line could not be taken off.",
    });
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
      if (swapTo) {
        // THE LINE DOES NOT HOLD THIS MEDICINE YET, so the server would refuse
        // the authorisation as being "for a different medicine" - which is the
        // check that stops one code becoming a standing discount, and must not
        // be loosened to let this through. It is applied by `save`, the moment
        // the swap has put the medicine on the line.
        setPendingPrice({ id: said.id, each: said.now, kept: said.kept,
                          productId: swapTo.id });
        toast.ok(`${target?.name} will go on at ${money(said.now)} each when `
                 + `the correction is made.`);
        return;
      }
      await api.post(
        `/api/prescriptions/${rx.id}/items/${line.id}/price`,
        { price_override_id: said.id });
      toast.ok(
        said.kept
          ? `${target?.name} is now ${money(said.now)} each on every `
            + `script.`
          : `${target?.name} is ${money(said.now)} each on `
            + `${rx.rx_number}.`);
      // Re-read, so the row above shows the figure the server now holds
      // rather than the one this screen hoped for.
      await openId(rx.id);
      onAltered?.();
      },
    });
  }

  /** A price agreed in the row's editor that has not come back yet. */
  const priceInFlight = useRef<Promise<void> | null>(null);

  async function save() {
    if (!rx || !itemId) return;
    run({
      shut: onClose,
      work: async () => {
        // ANY PRICE STILL BEING AGREED LANDS FIRST, so the correction below
        // carries it rather than racing it.
        if (priceInFlight.current) await priceInFlight.current;

        const result = await guarded(
          "script.alter",
          (token) => api.post(`/api/prescriptions/${rx.id}/alter`, {
            item_id: itemId,
            quantity: quantity === "" ? null : Number(quantity),
            dosage_instructions: dosage || null,
            supply_days: supplyDays === "" ? null : Number(supplyDays),
            product_id: swapTo ? swapTo.id : null,
            reason: reason.trim(),
          }, token),
          `Alter ${rx.rx_number}`,
        );
        if (result === CANCELLED) return;
        // THE HELD PRICE, NOW THAT THE LINE HOLDS THE MEDICINE IT WAS FOR.
        //
        // After the swap and never before it. If this fails the correction
        // still stands - the medicine has been swapped - so it says what is
        // and is not done rather than reporting the whole thing as failed.
        // THE MEDICINE THE LINE WILL HOLD, which is the incoming one where
        // a swap was chosen and the line's own where none was. It used to
        // compare against `swapTo?.id ?? 0`, so a price agreed in the row's
        // editor with no swap could never match and was silently dropped.
        if (pendingPrice
            && pendingPrice.productId === (swapTo?.id ?? line?.product_id)) {
          try {
            await api.post(
              `/api/prescriptions/${rx.id}/items/${itemId}/price`,
              { price_override_id: pendingPrice.id });
            toast.ok(`${rx.rx_number} corrected, at `
                     + `${money(pendingPrice.each)} each.`);
          } catch (err) {
            toast.warn(`${rx.rx_number} was corrected, but the price could `
                       + `not be put on the line: `
                       + `${errorText(err, "it was refused")}`);
          }
          setPendingPrice(null);
          offerTheAmendment(result);
          onAltered?.();
          return;
        }
        toast.ok(`${rx.rx_number} corrected.`);
        offerTheAmendment(result);
        onAltered?.();
      },
      failed: "That correction could not be made.",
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
    setQuantity(v.quantity);
    setSupplyDays(v.supplyDays);
    setDosage(v.dosage);
    setEditing(null);
    if (!v.priceEach.trim() || !rx || !line) return;
    // THE AUTHORISATION IS KEPT, NOT JUST STARTED.
    //
    // The editor closes on the press, as every decision in this product
    // does, and the code is asked for behind it. "Correct it" could then be
    // pressed while that is still in the air, and the price would be
    // authorised against a line that had already been corrected without it -
    // agreed, recorded, and applied to nothing. `save` waits on this.
    const target = swapTo ?? line.product;
    const targetId = swapTo ? swapTo.id : line.product_id;
    const before = swapTo ? catalogueEach(swapTo) : priceNow(line);
    const each = Number(v.priceEach);
    priceInFlight.current = (async () => {
      try {
        const said = await guarded<{ id: number; now: number; kept?: boolean }>(
          "script.price_set",
          (token) => api.post("/api/price-override", {
            product_id: targetId,
            now: Number(each.toFixed(4)),
            was: before ?? 0,
            quantity: line.quantity,
            reason: v.priceReason,
            keep: false,
          }, token),
          `${target?.name ?? "this line"} · `
          + `${before === null ? "no price" : money(before)} \u2192 `
          + `${money(each)} each`,
        );
        if (said === CANCELLED) return;
        setPendingPrice({ id: said.id, each: said.now, kept: said.kept,
                          productId: targetId });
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
  const ready = !!itemId && reason.trim().length >= 3;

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
                                + `${out ? " is-gone" : ""}`}
                              title={out
                                ? `${out} already dispensed: the directions, `
                                  + "diagnosis and days of supply can be "
                                  + "corrected; the medicine cannot"
                                : undefined}
                              onClick={() => setItemId(i.id)}>
                        <span className="alt-line-name tone-medicine">
                          {i.product?.name ?? `#${i.product_id}`}
                          {i.product?.strength ? ` ${i.product.strength}` : ""}
                        </span>
                        <span className="alt-line-qty">×{i.quantity}</span>
                        {/* WHAT THE PENCIL CHANGES, ON THE ROW IT CHANGES IT
                            ON. The numbers moved into the editor, and a list
                            that then showed only a name would make somebody
                            open four dialogs to find the line they meant. */}
                        {priceNow(i) !== null && (
                          <span className="alt-line-each">
                            {money(priceNow(i)!)} each
                          </span>
                        )}
                        {i.supply_days ? (
                          <span className="alt-line-days">
                            {i.supply_days}d
                          </span>
                        ) : null}
                        {out > 0 && (
                          <span className="badge muted">{out} dispensed</span>
                        )}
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
                      <button type="button" className="alt-line-act is-danger"
                              disabled={opening}
                              title={`Take ${i.product?.name ?? "this line"} off the script`}
                              aria-label={`Take ${i.product?.name ?? "this line"} off the script`}
                              onClick={() => { setItemId(i.id);
                                               void removeLine(i.id); }}>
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
                      <Warning size={13} weight="fill" /> Every line here has been
                      dispensed. The directions, the diagnosis and the days of
                      supply can still be corrected; the medicine itself cannot,
                      because the register records what left the shelf.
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
                                  onClick={() => { setSwapTo(null); setSwapQ("");
                                                   setPendingPrice(null); }}>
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
                                 onClick={() => { setSwapTo(p); setSwapQ(""); }}
                                 onKeyDown={(e) => {
                                   if (e.key === "Enter" || e.key === " ") {
                                     e.preventDefault();
                                     setSwapTo(p); setSwapQ("");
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

                    <div className="field">
                      <label>Why</label>
                      <input value={reason} onChange={(e) => setReason(e.target.value)}
                             placeholder="e.g. prescriber wrote 60, captured as 30" />
                      <span className="field-hint">
                        Written into the script with your name. A silent edit is
                        indistinguishable from a mistake.
                      </span>
                    </div>
                  </>
                )}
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
            initial={{ quantity, supplyDays, dosage }}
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
        {pane === "lines" && (
        <div className="modal-actions">
          {/* ITS OWN ACT, on the far side of the row. Correcting a line and
              taking it off are different kinds of thing, and the one that
              cannot be corrected back should not sit under the same hand as
              the one that can. It does not need the Why field above, because
              it asks for its own. */}
          {line && (
            <button type="button" className="btn ghost alt-remove"
                    onClick={() => removeLine()}>
              <Trash size={14} weight="bold" /> Take this line off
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
          <BusyButton className="btn primary" disabled={!ready} onClick={save}
                      busyLabel="Correcting…"><PencilSimple size={14} weight="bold" /> 
            Correct it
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
          quantity={line.quantity}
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
