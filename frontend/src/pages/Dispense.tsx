import { Fragment, useCallback, useEffect, useMemo, useRef, useState } from "react";
import WhichDependant from "../components/WhichDependant";
import TheirWords from "../components/TheirWords";
import { useToast } from "../components/Toast";
import ModalClose from "../components/ModalClose";
import DispensaryWorklist, { WorklistPanel } from "../components/DispensaryWorklist";
import { openTheBytes } from "../openDocument";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { Said, api, errorText, fmtDate, fmtDateTime, fmtWhen, money } from "../api";
import { looksLikeCode } from "../codeShape";
import { usePatientSearch } from "../hooks/usePatientSearch";
import { CreditAccount, useAccountSearch } from "../hooks/useAccountSearch";
import { closeTo, matches } from "../searching";
import { useLaneList } from "../hooks/useLaneList";
import { looksLikeAPaperNumber } from "../codeShape";
import { useSession } from "../session";
import { clearScriptDraft, readScriptDraft, writeScriptDraft } from "../hooks/scriptDraft";
import { printDocument } from "../document";
import { letterhead } from "../letterhead";
import AiOutput from "../components/AiOutput";
import CounterMessages, { useCounterMessages } from "../components/CounterMessages";
import DiagnosisPicker from "../components/DiagnosisPicker";
import KeyMap, { KeyBar } from "../components/KeyMap";
import { Command } from "../commands";
import { useCommands } from "../hooks/useCommands";
import AiPhase from "../components/AiPhase";
import type { Screen } from "../components/InteractionPanel";
import LineCheckModal, { findingsFor } from "../components/LineCheckModal";
import { useAiStream } from "../hooks/useAiStream";
import { useTypewriter } from "../hooks/useTypewriter";
import LabelSheet from "../components/LabelSheet";
import SigInput from "../components/SigInput";

/** Where a suggested direction came from, so the screen can say so.
 *
 *  A filled box with no account of itself is a box a dispenser either trusts
 *  blindly or retypes — and both of those are worse than typing it once. */
interface Suggested {
  directions: string;
  /** prescriber | house | learned | reference | none */
  source: string;
  says: string;
  /** How many of the pharmacy's own lines carried it, out of how many. */
  used: number;
  of: number;
  caution: string;
  withheld: string;
}
import MixAtTheCounter, { MadeUp } from "../components/MixAtTheCounter";
import { useDoing } from "../components/Doing";
import { takeItBack, bagName } from "../components/TakeItBack";
import { usePharmacy } from "../hooks/usePharmacy";
import { ScanCamera, cameraSupported, useWedgeScanner } from "../components/Scanner";
import { fetchProduct } from "../products";
import { closeThenSave } from "../hooks/useOptimisticList";
import AttachBarcode from "../components/AttachBarcode";
import FingerprintCheck from "../components/FingerprintCheck";
import FingerprintEnrol from "../components/FingerprintEnrol";
import type { Fingerprint as Print } from "../deviceAgent";
import { CANCELLED, useStepUp } from "../components/StepUp";
import { useAsk, useConfirm } from "../components/Confirm";
import ClaimCapture, { Capture } from "../components/ClaimCapture";
import HandedOver, { Line as BagLine } from "../components/HandedOver";
import NotDispensed from "../components/NotDispensed";
import PrescriberEdit from "../components/PrescriberEdit";
import WhoHoldsThisCard, { couldBeACard } from "../components/WhoHoldsThisCard";
import { ArrowClockwise, ArrowsClockwise } from "@phosphor-icons/react";
/* THE PAPER, WHILE IT IS STILL IN THE DISPENSER'S HAND. NH263 reverse an
   undocumented claim an hour after it is captured, and the funder's own
   message on the result often says so in as many words. Walking to another
   screen to attach the script is how the hour is lost. */
import ClaimPaper from "../components/ClaimPaper";
import ScriptPaper, { paperOnTheScript } from "../components/ScriptPaper";
import { useJitAdd } from "../hooks/useJitAdd";
import { useScanFeed } from "../components/ScannerHub";
import LotPicker, { LotChoice, ROTATION } from "../components/LotPicker";
import SchemeCodeField, { BorrowedCodeMark, NoCodeMark, WhyMark, unclaimable, useSchemeCodes }
  from "../components/SchemeCode";
import SetThePrice, { PriceAsked } from "../components/SetThePrice";
import { MemberRecord, StandingDot, StandingMark,
         useMemberStanding } from "../components/MemberStanding";
import Variants from "../components/Variants";
import CounsellingPoints from "../components/CounsellingPoints";
import RepeatValue from "../components/RepeatValue";
import { Hotkey } from "../hooks/useHotkeys";
import { useDoseScreen } from "../hooks/useDoseScreen";
import CellMedicineSearch from "../components/CellMedicineSearch";
import PatientHistoryModal from "../components/PatientHistoryModal";
import PatientCardModal from "../components/PatientCardModal";
import { usePatientCover } from "../components/patientCover";
import type { FocusEvent as ReactFocusEvent, KeyboardEvent as ReactKeyboardEvent,
  MouseEvent as ReactMouseEvent } from "react";
import { linesForTheRoll, printTypedLabels, refusedSummary } from "../print";
import PrintMenu, { type PrintAction } from "../components/PrintMenu";
import FreetypeLabel from "../components/FreetypeLabel";
import * as roll from "../shellPrinter";
import * as labelRun from "../labelRun";
import { sendClaimForm } from "../claimFormPrint";
import { useClaimFormDownload } from "../components/ClaimFormButton";
import { deliveryLabelLines } from "../deviceAgent";
import type { Line } from "../escpos";
import { labelLines } from "../deviceAgent";
import {
  CoverageReport, Doctor, Label, Patient,
  Prescription, PrescriptionItem, Product, RegisteredPrescriber, Sale,
  SchedulePolicy, User,
} from "../types";
import Pagination, { Paged } from "../components/Pagination";
import Checkbox from "../components/Checkbox";
import Select from "../components/Select";
import { schemeHint, societyOptions } from "../schemeLabel";
import IconButton from "../components/IconButton";
import ClaudeIcon from "../components/ClaudeIcon";
import BusyButton from "../components/BusyButton";
import { ArrowRight, ArrowsSplit, Barcode, CalendarBlank, CaretRight, Check, ClockCounterClockwise, FileText, Info, LockOpen, MagnifyingGlass, Package, Pause, PencilSimple, Pill, Plus, Printer, ShieldCheck, ShieldWarning, Signature, Stethoscope, Sticker, Tag, Trash, Truck, Warning, X } from "@phosphor-icons/react";
import { EntityLink } from "../components/Filters";
import PageHead from "../components/PageHead";
import InsuranceStanding from "../components/InsuranceStanding";
import RepeatsDue, { DueRepeat } from "../components/RepeatsDue";
import PatientForm, { draftFrom, draftOf, EMPTY_PATIENT as EMPTY_DRAFT,
                      PatientDraft }
  from "../components/PatientForm";
import NewMedicine, { MedicineDraft } from "../components/NewMedicine";
import ScriptTotals, { useScriptPricing } from "../components/ScriptTotals";
import { spreadOverLines } from "../spreadTotal";
import MarginTag, { shelfMargin } from "../components/MarginTag";
import { REVERSAL_REASONS } from "../reversal";
import { Block, TableSkeleton } from "../components/Skeleton";
import { PaperThumb } from "../components/PaperFile";
import AdjustStock from "../components/AdjustStock";
import AlterScript from "../components/AlterScript";
import CopyNumber from "../components/CopyNumber";
import { ArrowUUpLeft, Camera, CaretDown, ClipboardText, Copy, DownloadSimple, EyeSlash, Paperclip, Prohibit, Receipt, PencilSimpleLine, Textbox, UserCircle, XCircle } from "@phosphor-icons/react";
import { readBasket, writeBasket } from "../basketText";
import { patientOwesOn } from "../howPaid";
import { DRAFT_SCRIPT } from "../terms";
import { routeForSchedule, scheduleCode, useScheduleCodes } from "../schedules";
import DriverForm from "../components/DriverForm";
import InfoHint from "../components/InfoHint";
import DateField from "../components/DateField";
import RoundToTill from "../components/RoundToTill";
import { fullName } from "../formulation";


/** The label the server screens a line under — and so the one its findings
 *  come back under. Built in one place so the two can never drift. */
// The strength only where the name does not already carry it - see
// formulation.fullName. 7,110 products here repeat it otherwise.
const lineName = (p: Product) => fullName(p);

/** What to type, shown once the cursor is in a lane field. Worded for the
 *  narrowest the field gets — about 16 characters for Medicine at 1366px — and
 *  promising only what the search behind it actually matches. */
//  A hold the counter may overrule says so in its own sentence, and this is
//  the phrase it says it with. It MUST match `claim_capture.SEND_ANYWAY_CUE`
//  on the server, which composes the sentence; if the two drift apart the
//  override silently vanishes from this screen while every backend test
//  keeps passing, so `qa/a-rejection-is-not-a-dead-end.py` holds them
//  together.
const CAN_SEND_ANYWAY = "send it anyway";

/*  The hint names the SCRIPT NUMBER last and not first, deliberately. Nine
 *  times in ten this box is a name, and a hint that led with "Rx" would read
 *  as though a number were what it wanted. It is here at all because a
 *  feature nobody can find is not a feature - the till learned the same
 *  lesson from a placeholder that named two of the three things it took. */
const PATIENT_HINT = "Name, ID, phone, aid no. or Rx/claim no.";
const PRESCRIBER_HINT = "Name or practice no.";
// Short because the field is: the tools on the patient beside it took the
// room, and a hint wider than its box is an ellipsis, not a hint.
const MEDICINE_HINT = "Name or scan";

/** Initials from a person's name: "System Administrator" → "SA",
 *  "Dr Tendai M. Moyo" → "TMM". Titles are not initials. Falls back to the
 *  username's letters when the name has none. Eight at most, as the field is. */
const TITLES = new Set(["dr", "mr", "mrs", "ms", "miss", "prof", "sr", "sister"]);
function initialsOf(fullName?: string | null, username?: string | null): string {
  const words = (fullName || "")
    .replace(/\(.*?\)/g, " ")
    .split(/\s+/)
    .map((w) => w.replace(/[^A-Za-z]/g, ""))
    .filter((w) => w && !TITLES.has(w.toLowerCase()));
  if (words.length) return words.map((w) => w[0]).join("").toUpperCase().slice(0, 8);
  return (username || "").replace(/[^A-Za-z]/g, "").slice(0, 3).toUpperCase();
}

/** Today as YYYY-MM-DD in the pharmacy's own time, to compare with a date input.
 *  `toISOString` is UTC, which for two hours after midnight in Harare is still
 *  yesterday. */
function localIsoDate(d = new Date()): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

/* `looksLikeCode` now lives in ../codeShape, because the inventory
   screen's one search-and-scan field asks the same question and two
   answers to "is this a barcode" on two screens is two behaviours. */

/* The initials box, which said the least of any field on the screen: a label
   reading "Checked by" next to a box whose placeholder read "Initials" — two
   words for one thing, and between them they never said whose initials, or
   why anybody wants them. The field now carries its own name where the
   placeholder sits, says what to type once the cursor is in it, and the whole
   sentence is on the field itself for anyone who hovers or reads it aloud. */
const INITIALS_HINT = "Your initials, e.g. TM";
/* What the patient was told, as the server names the points
   (backend/app/services/counselling.py) — worded short, because they sit as
   chips in a dialog that must not scroll. The server keeps the long labels
   for the record, and drops any key it does not know. */
const COUNSELLING_POINTS: { key: string; short: string }[] = [
  { key: "dose", short: "Dose & timing" },
  { key: "duration", short: "How long" },
  { key: "side_effects", short: "Side effects" },
  { key: "warnings", short: "Warnings" },
  { key: "missed_dose", short: "Missed dose" },
  { key: "storage", short: "Storage" },
];
const INITIALS_TITLE = "The initials of the pharmacist who checked this "
  + "dispensing. This is the record that somebody checked it.";

/** An open hold on a script (backend/app/services/holds.py). */
interface HoldSummary {
  id: number; reason_code: string; reason: string; note: string;
  placed_by: string; placed_at: string; open: boolean; hours_held: number;
}

/** One medicine a photographed script proposes.
 *
 *  `product_id` is null where the catalogue could not place what was written,
 *  and `medicine_read` is then the only thing there is - which is why it is
 *  carried on every line rather than only on the ones that failed. A line
 *  whose medicine could not be matched must not render the same as an empty
 *  line: the dispenser needs to see the words so they can search for them.
 */
interface ShotLine {
  medicine_read: string;
  product_id: number | null;
  product_name: string;
  strength: string;
  dosage_form: string;
  quantity: number | null;
  quantity_read: string;
  directions_read: string;
  diagnosis_read: string;
  /** Where the reading would not match a medicine, the catalogue rows closest
   *  to what was written — a question for the counter, never an answer. Empty
   *  on a line that matched, because there is nothing to ask. */
  options?: { id: number; name: string; strength: string;
              dosage_form: string }[];
}

/** A photographed prescription, as the counter is served it.
 *
 *  Every field carries what was READ beside what was matched. `id` on the
 *  patient or prescriber is filled only where the match was beyond doubt -
 *  a unique name AND date of birth for a patient, an AHFoZ number for a
 *  prescriber - and `options` holds the candidates otherwise.
 */
interface Shot {
  id: number;
  state: "reading" | "read" | "unreadable" | "used" | "discarded";
  reading: boolean;
  error: string;
  read_ms: number | null;
  document_id: number | null;
  patient_id: number | null;
  ocr_text: string;
  parsed: {
    patient?: {
      id: number | null; name_read: string; dob_read: string;
      /** The date `dob_read` means, as a date. Parsed day-first on the
       *  server, once, so nothing here reads "02/04/1969" a second time and
       *  turns the third of April into the fourth of March. */
      dob?: string;
      membership_read: string; scheme_read: string; matched_on: string;
      options?: { id: number; name: string; date_of_birth: string | null;
                  medical_aid_number: string; phone: string }[];
    };
    prescriber?: {
      id: number | null; name_read: string; ahfoz_read: string;
      practice_read: string; matched_on: string;
      options?: { id: number; name: string; ahfoz_number: string;
                  practice_number: string }[];
    };
    date_read?: string;
    lines?: ShotLine[];
    trouble?: string;
  };
}

interface DraftItem {
  product: Product;
  quantity: number;
  dosage_instructions: string;
  repeats_allowed: number;
  repeat_interval_days: number;
  auto_refill: boolean;
  /** Diagnosis for this line. A claim line without one is rejected. */
  icd10_code: string;
  /** Whether this line is going to the medical aid.
   *
   *  A SCRIPT IS NOT ALL-OR-NOTHING. Two medicines can go on the aid and the
   *  other two to the till, which is what a dispenser does when the scheme
   *  does not cover one of them, or the patient would rather pay cash for it
   *  than spend their benefit. Until this existed the script had to be split
   *  into two scripts by hand.
   *
   *  `PrescriptionItem.no_claim` has been the column for it all along and
   *  `claims_engine.claimable_lines` has always honoured it; what was missing
   *  was any way to say so at the moment it is decided. Undefined and false
   *  both mean "on the aid", which is what every line was before.
   *
   *  It is NOT read on a cash script. Nothing is on an aid there, the Finish
   *  dialog does not offer the choice, and the whole bill is at the till. */
  no_claim?: boolean;
  /** HOW MUCH OF THIS LINE HAS ALREADY LEFT THE SHELF.
   *
   *  Carried only when the row came off a script that was opened here, and
   *  only so the screen can tell the truth about what pressing Finish will
   *  do. A script opened through Alter whose lines have all gone out is
   *  being CORRECTED, not dispensed, and a button reading "Dispense 3
   *  items" over a press that hands nothing over is the same lie the work
   *  tray used to tell afterwards.
   *
   *  Summed, not counted: a line dispensed in two parts has two rows and
   *  the patient has the sum. */
  gone?: number;
  /** WHAT THE FUNDER IS BILLED INSTEAD OF THIS MEDICINE.
   *
   *  A combination product is one box with two active ingredients, and a
   *  medical aid with no code for the combination usually has a code for each
   *  ingredient. With no code the line is refused and the whole price falls
   *  on the patient; sent as its ingredients it is paid.
   *
   *  ONE BOX STILL LEAVES THE SHELF. These exist on the claim and nowhere
   *  else - not on the sale, not in the register, not on the label, not in
   *  the patient's history. See `models.ClaimComponent`, which says the same
   *  thing at greater length because it is the end that a later edit is most
   *  likely to get wrong.
   *
   *  The money is a PROPORTION and cannot become a price: the server scales
   *  it onto the line's own claimable amount, so nothing typed here can
   *  change what the funder is asked for. */
  components?: { product_id: number; name: string;
                 quantity: number; amount: number }[];
  /** The `PrescriptionItem` row behind this line, where one exists.
   *
   *  Declared rather than cast on. It was read as `(i as any).item_id`, which
   *  stopped the compiler asking whether the field existed at all, and the same
   *  cast on this same object had already hidden a `no_claim` that never
   *  existed. A field worth reading is worth naming.
   *
   *  Only trustworthy immediately after the server handed it over: saving a
   *  draft replaces its items and issues new ids.
   */
  item_id?: number;
  /** The medicine the script's own line held, where this row has since been
   *  changed to a different one.
   *
   *  THE TABLE'S RECORD OF ITS OWN ALTERATION. Changing the medicine on a row
   *  that came from a finished script is an alteration OF THAT SCRIPT, and
   *  without this the screen had no way to say so: the only thing that
   *  noticed was Finish, which refused the whole dispensing because the
   *  medicine on screen was not on the script. Stamped by `swapProduct` and
   *  only on a row that names a server line - a row typed from scratch has
   *  nothing to be altered from. */
  alteredFrom?: { id: number; name: string };
  /** This line came off a photograph and nobody has touched it yet.
   *
   *  Marked so the row can say so. A line read off a script by a camera and a
   *  line typed by a pharmacist are not the same claim about the world, and a
   *  table that draws them identically has quietly turned a proposal into an
   *  answer. Cleared the moment any cell on the row is edited, because at
   *  that point a person has looked at it.
   */
  fromShot?: boolean;
  /** A price set by hand for this line, per unit, instead of the shelf's.
   *
   *  Undefined on almost every line, and that is the point: undefined means
   *  "whatever the catalogue says", so a repeat reprices itself next month.
   */
  price?: number;
  /** The authorisation behind `price` — the record written when somebody's code
   *  was accepted. The script quotes this id; it never sends the figure, because
   *  a screen free to name its own price has gone round the code rather than
   *  through it. */
  priceOverrideId?: number;
  /** What the scheme is asked for on this line, set by hand and signed for.
   *  Undefined on almost every line, which means "whatever the cover rule
   *  decides" — so a repeat re-adjudicates rather than carrying a decision
   *  somebody made once. */
  claim?: number;
  claimOverrideId?: number;
}

/** The diagnosis a line starts on.
 *
 *  Z76.9 — "person encountering health services in unspecified circumstances".
 *  The ICD-10 code for a contact with no diagnosis attached, which is what
 *  nearly every counter dispensing is, and what the previous system put there.
 *
 *  A default, not an answer. Where the prescriber wrote a diagnosis it should
 *  be typed, and the line below the picker says so.
 */
/** What ONE dispensable unit of this product sells for.
 *
 *  Mirrors `Product.per_unit()` on the server. `unit_price` is what a PACK
 *  costs despite its name, and a script quantity counts tablets — multiplying
 *  the two put $1,050 on screen for twenty-one capsules out of a $50 tub.
 *
 *  In one place because six sites in this file multiply a price by a quantity
 *  and they all have to give the same answer as the sale does. Written out six
 *  times they agree until somebody edits five of them.
 */
function perUnit(p: { unit_price?: number; units_per_pack?: number }): number {
  const pack = Math.max(1, Math.floor(p.units_per_pack ?? 1) || 1);
  return (p.unit_price ?? 0) / pack;
}

/** What this LINE charges for one unit: the hand-set price, or the shelf's.
 *
 *  Same reason `perUnit` exists. A price somebody got a password for, honoured
 *  on the row and forgotten by the totals, is a discount that reappears at the
 *  till with the patient standing there.
 */
function lineEach(i: { product: Product; price?: number }): number {
  return i.price ?? perUnit(i.product);
}

const DEFAULT_DIAGNOSIS = "Z76.9";

/** The lines of a script somebody priced by hand.
 *
 *  ONE DEFINITION, BECAUSE THERE ARE FIVE WAYS BACK ONTO THIS CONSOLE and
 *  each of them was free to forget. A script arrives here when a claim is
 *  reversed, when a queued or draft script is opened, when a repeat is
 *  dispensed, when its lines are copied onto somebody else's capture, and
 *  when a block of them is pasted into the table. Four of those built their
 *  own line mapping and only two carried the price, so the same script came
 *  back at the shelf price depending on which door it came through - and the
 *  dispenser found out from the total. Reported from the counter: "i dont
 *  want our overidden prices to be lost ... all of them including the ones i
 *  dont know should not lose their overidden prices".
 *
 *  THE FIGURE IS NOT THE AUTHORISATION. `unit_price_override` is read-only on
 *  the way out and the server says why: "a price only becomes real again
 *  behind a fresh authorisation". A browser that simply named a price would
 *  have found the way round the code. So this collects what was charged and
 *  hands it to `authoriseThePastedPrices`, which asks for ONE code covering
 *  every line - cancel it and the lines are still there at the shelf price,
 *  which is what losing them used to give you anyway.
 */
function handSetPrices(rx: any): { product: Product; each: number;
                                   quantity: number }[] {
  return (rx?.items ?? [])
    .filter((i: any) => !i.not_dispensed && i.product
                        && i.unit_price_override !== null
                        && i.unit_price_override !== undefined)
    .map((i: any) => ({ product: i.product as Product,
                        each: Number(i.unit_price_override),
                        quantity: i.quantity ?? 1 }));
}

/** What happens to the money at the moment of dispensing.
 *
 *  "Send to till" is the old behaviour and stays the default: the invoice is
 *  raised as pending and settled at the front shop, which is right when a
 *  relative is collecting, when it is going on the will-call shelf, or when the
 *  medical aid is carrying it. The others take the money here, because making
 *  somebody walk to another screen to hand over two dollars is not a workflow,
 *  it is an errand.
 */
/** What the patient owes on a dispensed sale.
 *
 *  Not the total. The claim is raised when the script is dispensed, so by the
 *  time this screen is showing a figure the scheme is already carrying most of
 *  it, and asking a member for the funder's money as well as their own is the
 *  mistake this exists to prevent. Same rule as the till uses.
 */
/** What the funder said, where it is worth the pharmacist's attention.
 *
 *  THE SENTENCE EXISTED AND NOBODY AT THE COUNTER EVER SAW IT.
 *
 *  `claim.response_message` is written by the gateway for every outcome, and
 *  it names the thing to fix in words: the pharmacy's own AHFoZ number and the
 *  screen it goes on, the prescriber the claim could not name, the dependant
 *  code to read off the card, the scheme that has no fund code. It was shown
 *  on the claims screens, on the sale, and on the till receipt - three places
 *  somebody goes afterwards, having wondered why.
 *
 *  It was never shown on the dispensary, which is the one place where the
 *  patient is still standing there and the bag has not been handed over. What
 *  a pharmacist saw instead was the money: a rejected claim makes the whole
 *  amount the patient's, so the done bar said "$12.00 to collect from the
 *  patient" and nothing else. Correct, and silent about the fact that a claim
 *  had just been refused for a field somebody could have filled in.
 *
 *  Returns null where there is nothing to say - no claim, or one the funder
 *  took - because a notice that appears on every dispensing is one nobody
 *  reads by the end of the first morning.
 */
/* `claimFellThrough` STOOD HERE AND HAS BEEN DELETED, with what it decided.
 *
 * It asked whether the money side of a dispensing had collapsed - rejected,
 * reversed, or adjudicated at nothing - and that was the ONE case in which
 * the labels were held back instead of printing the instant Finish returned.
 *
 * The counter's answer to that was "yes hold the labels until the pharmacist
 * presses the button", and once every dispensing holds its labels there is
 * nothing left for this to decide. A test that is read in one place and that
 * place no longer asks the question is a test that will be wired back into
 * something else by somebody who assumes it is still load-bearing.
 *
 * What it got right is kept where it matters: a claim the funder is merely
 * holding - `deferred`, `submitted` - was never treated as a failure, and
 * the result screen still offers the labels on every one of those exactly as
 * it does on an approved claim. See `heldLabelRx`.
 */

function claimTrouble(sale: Sale): { tone: string; lead: string; said: string } | null {
  const claim: any = (sale as any).claim;
  if (!claim) return null;
  const said = String(claim.response_message || "").trim();
  if (!said) return null;
  if (claim.status === "approved") return null;
  // A LEVY IS NOT TROUBLE. A scheme that paid its share and left the member's
  // co-payment is the ordinary outcome of every scheme script, and the bar
  // above already says both figures - so the notice said nothing new, said it
  // on every member all day, in the same amber as the ones that mean
  // something, and taught the counter to read past it. What is left here is a
  // claim that covered nothing.
  if (claim.status === "partial" && Number(claim.amount_approved ?? 0) > 0.005)
    return null;
  // Submitted covers PENDED, which is a funder holding the claim for a human
  // to look at. Money is still coming and the bag still goes, but the funder
  // said something and the counter is entitled to know what.
  // "This claim did not go through" rather than "the scheme refused it".
  // A claim stopped here for a missing provider number never reached the
  // scheme at all, and the row does not record which of the two happened - so
  // the lead says the thing that is true either way and the sentence after it
  // says which.
  const lead = claim.status === "rejected" ? "This claim did not go through"
    : claim.status === "reversed" ? "This claim was reversed"
    : claim.status === "deferred" ? "This claim is being held"
    // Only reached where it approved nothing: a part-paid claim that paid
    // something returned above. "Paid part" would be the wrong half of it.
    : claim.status === "partial" ? "The scheme covered none of this claim"
    : "The scheme has not settled this claim yet";
  const tone = claim.status === "rejected" || claim.status === "reversed"
    ? "is-bad" : "is-watch";
  // THE POINT THAT DECIDED IT, NOT THE WHOLE ANSWER. A funder's messages are
  // joined with "; " on the claim, and this bar put all of them - four
  // sentences, a code and a correlation id - on a line that is up for about
  // a second before the capture result replaces it. What a dispenser can
  // read in that second is one point; the rest is on the result they are
  // about to be looking at, numbered.
  const first = said.split("; ").map((s) => s.trim()).filter(Boolean)[0] || said;
  return { tone, lead, said: first };
}

/** WHY A PRINT WAS NOT CHECKED, WHICH IS FOUR DIFFERENT FAULTS.
 *
 *  "Not checked with them. It goes on the claim." was one sentence covering
 *  this pharmacy's own setup, the funder refusing our request, the switch
 *  being unreachable and the vault declining - and the actual reason, which
 *  the server has always sent, sat in a `title` tooltip. A tooltip on a touch
 *  screen at a counter is nowhere, so the commonest answer in the whole
 *  integration was also the least informative thing on the screen.
 *
 *  The lead says whose side it is on, because that is what decides who fixes
 *  it, and the funder's own words follow underneath.
 */
/** Why no print was checked, in ONE LINE.
 *
 *  THIS ROW SITS IN A 300px COLUMN WITH A PATIENT WAITING. It had grown to two
 *  lines - "Not sent to First Mutual Health - this pharmacy's own setup
 *  stopped it." and then "The print goes on the claim." - and the first half
 *  of that was filler: the bill's warning, on the same screen, already says
 *  what stopped it and in how much detail anybody could want. A dispenser
 *  reads this row to learn what became of the print, not to be told twice
 *  that something is wrong.
 *
 *  So each case is one short sentence naming the funder, and the detail is
 *  one glance to the right.
 */
/** What THIS branch holds, or null where nothing has said.
 *
 *  NEVER `Product.quantity_on_hand`, WHICH IS THE WHOLE PHARMACY.
 *
 *  Five places here read `product.here ?? product.quantity_on_hand ?? 0`,
 *  and the fallback is not a smaller version of the same number - it is a
 *  different question. ELTROXIN 50MCG: 870 across three CareXpress branches,
 *  15 of them at Central Ave. A script loaded with `?rx=` arrived with no
 *  `here` on any line, so every one of those five showed 870 while the Finish
 *  check, correctly, allowed 15 - and the dispenser was told three lines
 *  "want more than the shelf holds" with the shelf in front of them.
 *
 *  The server now sends the branch figure on a loaded script too, so the
 *  fallback should never fire again. This exists so that if it ever does, the
 *  screen says nothing rather than something false.
 */
function shelfHere(p: { here?: number | null } | null | undefined): number | null {
  return typeof p?.here === "number" ? p.here : null;
}


function whyUnchecked(where: string, scheme: string): string {
  if (where === "routing")
    return `Not sent to ${scheme}.`;
  if (where === "funder")
    return `${scheme} refused the request, not the print.`;
  if (where === "network")
    return `${scheme} could not be reached.`;
  return `Not checked with ${scheme}.`;
}

function patientPortion(sale: Sale): number {
  return patientOwesOn(sale);
}


/** Typing over the dependant code replaces it.
 *
 *  Every `type="number"` field in the product does this already, once, in
 *  App.tsx. This one is typed as text because a dependant code is "00" and a
 *  number field would eat the leading zero, so it asks for the behaviour
 *  itself — and "00" plus a 1 being "001" is exactly the complaint.
 */
const takesOver = (e: ReactFocusEvent<HTMLInputElement>) => e.currentTarget.select();

/** What one line of the table stands at, which the stylesheet also says.
 *  Only ever used to decide HOW MANY blank rows a frame has room for; the
 *  height each one ends up at is flexbox's business, not this number's. */
const A_LINE_STANDS_AT = 34;
/** Enough to look like a table on the first paint, before the frame has been
 *  measured. One frame later the real count replaces it. Low rather than high:
 *  rows appearing is unremarkable, rows vanishing is a flicker. */
const ROWS_UNTIL_MEASURED = 8;

/** How long a quote's prices hold, in days.
 *
 *  Long enough to take home and think about, short enough that the figures
 *  on the paper are still the figures in the system. Read by both the label
 *  and the printed quotation: two numbers would be two promises. */
const QUOTE_HOLDS_DAYS = 14;

export default function Dispense() {
  const session = useSession();
  /** The script this screen last put out, so the menu can act on it.
   *
   *  Every document below the primary action is about a script that has just
   *  been dispensed — a reprint, a claim copy, a delivery label for the bag
   *  now sitting on the counter. The id was being forgotten the moment the
   *  form cleared, which is why reprinting meant finding the patient again. */
  /** The script line whose editor is open. One at a time.
   *
   *  Every line used to render its whole editor — variants, counselling, two
   *  rows of fields, the coverage note — about 300px each, so two medicines
   *  filled the screen. A back-office grid opens one row: the one being worked
   *  on, which is the one just added. */
  const [openItem, setOpenItem] = useState<number>(0);
  /** The line whose ingredient list is open for editing, by index.
   *
   *  SEPARATE FROM `openItem`, which selects a row. Opening the ingredients
   *  is a different question from reading the line, and sharing one piece of
   *  state would mean every row a dispenser clicked on grew a panel they did
   *  not ask for - on a table whose own comment says a grid that changes
   *  height under the hand is a grid you cannot aim at. */
  const [billingAs, setBillingAs] = useState<number | null>(null);
  /** Whether the ingredient picker is showing, inside that list. */
  const [addingPart, setAddingPart] = useState(false);
  /** The line whose editor is open, or null. A dialog rather than a band:
   *  editing a line is a decision about that line — the quantity, the
   *  directions that print on the box, the diagnosis the claim is raised on —
   *  and it wants the screen while it is being made. Keeping it permanently on
   *  the screen cost the table 200px for fields being looked at on one row in
   *  eight. */
  const [editing, setEditing] = useState<number | null>(null);
  /** The Finish dialog, open at a section, or null.
   *
   *  Everything that is only needed at the end of a script lives in it: the
   *  warnings that must be settled, the compliance record, how it is paid, who
   *  checked it, and the button. On the page they were stacked under the table
   *  and pushed each other — and the table — off the bottom of the screen. */
  const [finishing, setFinishing] = useState<string | null>(null);
  /** The line whose check is open, by product id. */
  const [checking, setChecking] = useState<number | null>(null);
  /** The patient context a lane chip opened: the repeats due, or the scheme. */
  const [laneOpen, setLaneOpen] = useState<
    "repeats" | "insurance" | "history" | "details" | null>(null);
  /** Which stage of Finish is showing. What must be settled comes first, on its
   *  own, so payment has the whole dialog to itself and never scrolls. */
  const [finishStage, setFinishStage] = useState<"settle" | "pay">("pay");
  /** The basket the warnings were last proceeded past. Once is enough for that
   *  basket; change a line and they are shown again. */
  const [settledFor, setSettledFor] = useState<string | null>(null);
  /** Prints the pharmacist has switched on or off for this script. What is not
   *  here follows the defaults, which follow the script. */
  const [printPick, setPrintPick] = useState<Partial<Record<roll.DocKind, boolean>>>({});
  /** Each line's deliberate check, stamped with the basket it answered for. A
   *  result for a basket that has since changed is shown as not yet checked,
   *  never as the old answer. */
  const [lineChecks, setLineChecks] = useState<Record<number, {
    sig: string; status: "loading" | "ready"; screen?: Screen; error?: string }>>({});
  /** The table cell being edited in place. Keyed by product rather than row
   *  number, so deleting a line above cannot move the editor onto another. */
  const [cellEdit, setCellEdit] = useState<{
    id: number;
    col: "medicine" | "qty" | "sig" | "repeats" | "days" | "money";
    orig: string | number } | null>(null);
  /** The diagnosis picker, floated over the row whose Dx cell was opened.
   *
   *  The other cells hold an input the width of the column. This one holds a
   *  searchable reference — nobody remembers ICD-10 codes — which does not fit
   *  in four characters of column, and the grid it would sit in scrolls and
   *  clips. So it is floated, fixed, like the cell tooltip: anchored to the
   *  cell it was opened from and clipped by nothing.
   */
  const [dxPop, setDxPop] = useState<{
    idx: number; id: number; x: number; y: number } | null>(null);
  /** What each diagnosis code on this script is called.
   *
   *  `Z76.9` in a four-character column is a cell that fits and says nothing.
   *  The tooltip can carry the sentence, and the server already answers for one
   *  code at a time - so every code on the script is looked up once, as it
   *  arrives, and the hover is instant rather than a spinner over a cell.
   *  A code that cannot be looked up simply has no sentence; the code itself is
   *  still shown, and it is still claimable.
   */
  const [dxNames, setDxNames] = useState<Record<string, string>>({});
  /** Whether the first empty row is currently a medicine search.
   *
   *  The rows below the script are where the next line goes, so that is where
   *  asking for one should happen. Sending the hand back up to the Medicine
   *  field to add a fourth line, when the eye is already on the row the fourth
   *  line will occupy, is the trip this saves. The field above still works and
   *  is still the keyboard's way in; this is the mouse's. */
  const [newLine, setNewLine] = useState(false);
  /** HOW MANY BLANK ROWS THE FRAME HAS ROOM FOR - counted, not guessed.
   *
   *  It used to be twenty-four, written in the file, and the box they sit in
   *  clips what will not fit. On most screens that sliced the last one through
   *  the middle: the table ended on a band of nothing with no line under it,
   *  and the totals strip below looked unattached to the columns it totals.
   *
   *  So they are counted off the measured frame instead, and each then takes an
   *  equal share of it (`flex: 1 1 0`, in the stylesheet). The share lands
   *  within a pixel or two of the 34px a real line stands at, and the bottom
   *  edge of the last row falls exactly on the floor of the table - which is
   *  the line the totals hang from.
   *
   *  Held as state rather than a ref because the element is conditional: a
   *  ref would still be null on the mount that matters. */
  const [waitingBox, setWaitingBox] = useState<HTMLDivElement | null>(null);
  const [waitingRows, setWaitingRows] = useState(ROWS_UNTIL_MEASURED);
  useEffect(() => {
    if (!waitingBox) return;
    const count = () => {
      const room = waitingBox.clientHeight;
      // Nought while the card is laid out, or hidden. Keeping the last count
      // beats collapsing the table to one row and growing it back.
      if (!room) return;
      setWaitingRows(Math.max(1, Math.round(room / A_LINE_STANDS_AT)));
    };
    count();
    const watch = new ResizeObserver(count);
    watch.observe(waitingBox);
    return () => watch.disconnect();
  }, [waitingBox]);
  /** Lines whose price is being authorised, by product id. The row keeps its
   *  old figure with a spinner beside it rather than flickering to the new one
   *  and back if the code is refused. */
  const [authorisingPrice, setAuthorisingPrice] = useState<number | null>(null);
  const [authorisingClaim, setAuthorisingClaim] = useState<number | null>(null);
  /** An amount typed into the money cell, before it has been authorised. Text,
   *  so a half-typed "12." is not read as 12. */
  const [priceDraft, setPriceDraft] = useState("");
  /** The line whose price is being set, by row. The dialog asks for the figure
   *  — by price or by margin — and whether to keep it; the code is asked for
   *  after, because a code typed before anybody has said what they want is a
   *  code typed for nothing. */
  const [pricingLine, setPricingLine] = useState<number | null>(null);
  /** Which figure on the line editor's rail is being typed into, and what has
   *  been typed.
   *
   *  The rail showed Each and Line as plain text, so the only way to change a
   *  price inside the editor was a button that opened another dialog on top of
   *  it. Two clicks and a second window to round a line to twelve dollars, when
   *  the same figure in the table behind it takes a double-click. The dialog
   *  still exists, behind "change", because margin and "keep this price for
   *  good" are answers a bare cell cannot hold. */
  /** The medicine whose shelf count is being corrected, from wherever the
   *  dispenser noticed it was wrong. Null when nothing is. */
  const [adjusting, setAdjusting] = useState<Product | null>(null);
  const [railEdit, setRailEdit] = useState<"each" | "line" | "claim" | null>(null);
  const [railDraft, setRailDraft] = useState("");
  /** Which half of the finish dialog's bill is showing the lines behind it. */
  const [billOpen, setBillOpen] = useState<"gross" | "claim" | "aid" | null>(null);
  /** Which of those lines is being typed, and what has been typed into it. */
  const [billEdit, setBillEdit] = useState<number | null>(null);
  const [billDraft, setBillDraft] = useState("");
  // Closing the editor, or moving to another line, abandons whatever was half
  // typed. Without this the box reopens on the next medicine still holding the
  // last one's figure, which is the one way an inline editor can put a price on
  // a line nobody typed it for.
  useEffect(() => { setRailEdit(null); setRailDraft(""); }, [editing]);
  const { guarded, prompt: stepUpPrompt } = useStepUp();
  /** This pharmacy's own name and registration, for the receipt. */
  const pharmacy = usePharmacy();
  /** Whether this receipt names the medicines on it.
   *
   *  Off by default — a receipt that says what it is for is the ordinary,
   *  useful thing — and turned on for the patient who asks, or for the
   *  dispenser who can see they should. Kept on the sale, so a receipt printed
   *  later at the till honours it. */
  const [receiptPrivate, setReceiptPrivate] = useState(false);
  const cellEditRef = useRef(cellEdit);
  useEffect(() => { cellEditRef.current = cellEdit; }, [cellEdit]);
  /** The full text of a truncated table cell, floated over it. */
  const [tip, setTip] = useState<{
    text: string; sub?: string; x: number; y: number; below: boolean } | null>(null);
  const [lastRxId, setLastRxId] = useState<number | null>(null);
  /** THE BAG, beside the script. A label belongs to a dispensing and the
   *  script can have been dispensed before - a repeat, a further supply, or a
   *  claim reversed and the script dispensed again with two of the three
   *  medicines taken off the screen. Printing the script alone printed every
   *  line it had ever carried, so a one-item bag came out with three
   *  stickers. See `labelRun.Run.saleId`. */
  const [lastSaleId, setLastSaleId] = useState<number | null>(null);
  const [printing, setPrinting] = useState(false);
  /* The claim form as a file rather than as paper. Through the shared
     download route, because an anchor click does nothing in the shell. */
  const saveClaimForm = useClaimFormDownload();
  /** Whether the type-a-label dialog is open. */
  const [typing, setTyping] = useState(false);
  /* The routes this person may use. Filtered only once the server has said
     what they may do: `can` is false while the session loads, and a dispensary
     that hides the controlled tab for a second every morning is one a
     pharmacist stops trusting. */
  /* Whether there is anything on this screen for this person at all.
   *
   *  This was a list of visible tabs, and the tabs are gone. What replaced
   *  them is the medicine search asking the permission matrix what to offer,
   *  so the only question left here is the whole-page one: somebody holding
   *  none of the three dispensing permissions has nothing to hand over and is
   *  told so, rather than being shown an empty search box.
   */
  const mayDispense = useMemo(
    () => !session.known
      || ["dispense.prescription", "dispense.controlled", "dispense.otc"]
        .some((c) => session.can(c)),
    [session]);

  const [policies, setPolicies] = useState<SchedulePolicy[]>([]);
  const [doctors, setDoctors] = useState<Doctor[]>([]);
  const [doctorsUnknown, setDoctorsUnknown] = useState(false);
  const [users, setUsers] = useState<User[]>([]);
  const toast = useToast();
  const askConfirm = useConfirm();
  const askFor = useAsk();

  // shared patient picker
  /** What is typed into the prescriber search. */
  const [doctorQ, setDoctorQ] = useState("");
  /** THE NATIONAL REGISTER, asked only when the shop's own list has nobody.
   *
   *  What happened before: "No prescriber on file matches ... Add them", to
   *  somebody holding a script with a queue behind them. What follows is a
   *  record typed under pressure - a second spelling of a prescriber the shop
   *  already has, no speciality, and a practice number guessed. So the country
   *  is searched before anyone is asked to invent one.
   */
  const [registered, setRegistered] = useState<RegisteredPrescriber[]>([]);
  const [registerSaid, setRegisterSaid] = useState("");
  const [takingOn, setTakingOn] = useState(0);
  /** The lane search the cursor is in. Its placeholder turns from the field's
   *  name into what to type. */
  const [laneFocus, setLaneFocus] = useState<"patient" | "doctor" | "product" | null>(null);
  /** Which field in the finish dialog has the cursor.
   *
   *  The same idea as `laneFocus`: a field says WHAT IT IS until somebody is
   *  in it, and then says what to type. A label sitting beside a box spends a
   *  fifth of the row on a word that is only needed until you have read it
   *  once, and these three were the last fields on the screen still doing it.
   */
  const [finFocus, setFinFocus] = useState<string | null>(null);
  // The patient lane, shared with the six other screens that look one up.
  const { q: patientQ, setQ: setPatientQ, hits: patients, near: patientsNear,
          failed: patientsFailed, clear: clearPatients } = usePatientSearch(8);
  const [patient, setPatient] = useState<Patient | null>(null);

  /** Scripts matching a NUMBER typed into the patient box.
   *
   *  "we should be capable of searching a script num in a script... In the RX
   *  or the scripts, the script numbers should also have a live search, just
   *  like how we search for the products in the table."
   *
   *  NO FOURTH FIELD, and that is the whole design. The band asks three
   *  questions - who is it for, who wrote it, what is it - and a fourth box
   *  for "which script" would make a dispenser decide what KIND of thing they
   *  are holding before they were allowed to look it up. They are holding one
   *  piece of paper. The box works out which kind it is, exactly as the till's
   *  one box now does and exactly as `looksLikeCode` already does for a
   *  scanned pack.
   *
   *  So: type a surname and the patient rows appear, as always. Type
   *  RX261299001, DR261200114 or CLM261299777 and the SCRIPTS appear instead,
   *  live, a letter at a time - and picking one opens it into the console
   *  through `openQueued`, which is the same function the worklist and `?rx=`
   *  use, so a script opened this way behaves identically to one opened from
   *  the queue.
   *
   *  The server already answered this: `/api/prescriptions?q=` has searched
   *  the number, the draft reference, the patient and the prescriber for a
   *  while, and now the CLAIM number too. Nothing new was needed behind it. */
  const [scriptHits, setScriptHits] = useState<Prescription[]>([]);
  const [scriptsFailed, setScriptsFailed] = useState(false);
  useEffect(() => {
    if (!looksLikeAPaperNumber(patientQ)) {
      setScriptHits([]); setScriptsFailed(false); return;
    }
    // `stale` closes over this run, and the cleanup retires the answer to the
    // keystroke before it. Without it, the list for "RX26129" lands after the
    // list for "RX261299" and the rows go backwards on a slow line - the same
    // residue the patient lane and the till's box each had to be taught.
    let stale = false;
    api.get<Prescription[]>(
      `/api/prescriptions?q=${encodeURIComponent(patientQ.trim())}&limit=6`)
      .then((found) => { if (!stale) { setScriptHits(found); setScriptsFailed(false); } })
      // NEVER AN EMPTY LIST FOR A LOOKUP THAT DID NOT RUN. "No script" and
      // "we could not ask" are different answers, and the first one sends a
      // dispenser to capture a script that already exists.
      .catch(() => { if (!stale) { setScriptHits([]); setScriptsFailed(true); } });
    return () => { stale = true; };
  }, [patientQ]);

  /** Open a script found by its number, and clear the box that found it. */
  async function openFoundScript(rx: Prescription) {
    setScriptHits([]);
    setPatientQ("");
    clearPatients();
    await openQueued({
      patient_id: rx.patient_id ?? null,
      prescription_id: rx.id,
      // The highest schedule on it, which is what decides whether this
      // console may dispense it at all. Read off the rows already in hand
      // rather than fetched again - the list carries its items.
      schedule: Math.max(0, ...(rx.items ?? [])
        .map((i) => i.product?.schedule ?? 0)),
    });
  }

  // script capture
  const [doctorId, setDoctorId] = useState<number | "">("");
  /** Which medicines on the capture result are being left off the claim, and
   *  whether a correction is going out now. Here rather than inside the
   *  result because the button that sends it stands on the console's bar
   *  with Reverse claim and Print claim. */
  const [capDropped, setCapDropped] = useState<number[]>([]);
  const [correctingClaim, setCorrectingClaim] = useState(false);
  /** Whether the print notice in Finish is showing its whole reason. Clipped
   *  to one line by default: it is three sentences about something the
   *  counter cannot change, above the controls somebody opened the dialog
   *  for. */
  const [whyWhole, setWhyWhole] = useState(false);
  /** And the same for the funder's own refusal of a print, which runs to
   *  three sentences and is read over a counter with somebody waiting. */
  const [printWhole, setPrintWhole] = useState(false);
  /** The prescriber whose own record is open for correction, from the lane.
   *  The same dialog the capture result opens: a number their register does
   *  not know is one field on one row, and the row is reachable from both
   *  the claim that was refused and the script being built. */
  const [editingDoctor, setEditingDoctor] = useState<Doctor | null>(null);
  const [productQ, setProductQ] = useState("");
  /** Which medicines were nearly typed, where none was found. Empty
   *  otherwise, always: a suggestion beside a list of matches is noise. */
  const [productsNear, setProductsNear] = useState<Product[]>([]);
  const [productResults, setProductResults] = useState<Product[]>([]);
  const [items, setItems] = useState<DraftItem[]>([]);
  /** A photograph of a script the paired phone sent, and what was read off it.
   *
   *  NOT the claim result, which this file has called `capture` since before
   *  there was a camera. Named `shot` throughout to keep the two apart: one
   *  is a funder's answer to a claim and the other is a picture of paper, and
   *  a single misread identifier between them would put a photograph where an
   *  adjudication goes.
   *
   *  A PROPOSAL, NEVER AN ANSWER. Held beside the console rather than written
   *  into it, so a reading can be looked at, taken or thrown away without
   *  anything on the table changing by itself.
   */
  const [shot, setShot] = useState<Shot | null>(null);
  // THE CARET IS IN THE PATIENT BOX WHEN THIS SCREEN OPENS.
  //
  //     "wehn the user clicks the dispensary tab in the side bar to go into
  //     the dispensary console, what they are expecting is that the systme
  //     will focus in the patient field automatically whout them touching the
  //     mouse, this saves them time. unless the fields are filled with draft"
  //
  // The first thing anybody does here is name the patient, so the one
  // keystroke this saves is paid on every script of the day.
  //
  // AND NOT WHEN THERE IS SOMETHING TO COME BACK TO. A draft reopened with a
  // patient on it, or lines already on the table, is work in progress: moving
  // the caret to a search box then would be this screen deciding the dispenser
  // meant to start again. It also must not steal focus from a dialog, which is
  // what `document.activeElement` already being a field means.
  //
  // Runs once, on arrival. `patient`/`items` are read through a ref-free guard
  // deliberately: adding them to the dependencies would re-focus the box every
  // time a line changed.
  const landed = useRef(false);
  useEffect(() => {
    if (landed.current) return;
    landed.current = true;
    if (patient || items.length) return;
    // ACROSS A FEW FRAMES, because the field is not always there on the first
    // one. Focusing an element the browser has not laid out yet does nothing
    // AND REPORTS NOTHING, so a single `requestAnimationFrame` is a rule that
    // works on a fast machine and silently does not on a slow one. Measured
    // in a browser: on a cold mount the caret landed on the fourth frame.
    //
    // It gives up rather than waiting for ever: a screen that grabs the caret
    // a second after it opened takes it off whatever the dispenser has
    // already started typing into.
    let frame = 0;
    let t = 0;
    const settle = () => {
      const box = document.getElementById("disp-patient");
      const busy = document.activeElement;
      // Somebody got there first - a dialog, or the dispenser themselves.
      if (busy && busy !== document.body && busy !== box) return;
      if (box instanceof HTMLInputElement) { box.focus(); return; }
      if (++frame < 12) t = window.requestAnimationFrame(settle);
    };
    t = window.requestAnimationFrame(settle);
    return () => window.cancelAnimationFrame(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  /** Whether a copied block of lines is being put back on the script. Each
   *  medicine is fetched from the catalogue by its own id, so six of them is
   *  six round trips and the button has to say it is working. */
  const [pasting, setPasting] = useState(false);
  /** What was suggested for each product, kept so the line can say where
   *  the words came from and how often they have been used. */
  const [suggested, setSuggested] = useState<Record<number, Suggested>>({});
  /* Interaction screening runs on every basket change, so its state lives here
     and gates the dispense button. `ixMajor` is how many major findings are
     outstanding; `ixAcknowledged` is whether the pharmacist has accepted them. */
  /* The wider read, streamed. The deterministic screen above it is the one that
     runs on every basket change and holds the dispense button; this one sees the
     whole history, the allergies and the chronic conditions, and is advisory. */
  /* ----------------------------------------------------------------------
     THE CHAIN. One script, captured without reaching for the mouse once.

     Every lane here asked its question with a search box and answered it
     with a list that only a CLICK could take. So the dispenser typed a
     surname with both hands, let go, aimed at a row, came back for the
     prescriber, let go again. Three times before a medicine is on the
     script, and the medicine list was the same.

     The matches are now walked with the arrows and taken with Enter, which
     is what `CellMedicineSearch` inside the table has always done - so the
     gesture is not new, it is finally everywhere. What each pick does next
     is `laneAdvance`, which was already here and already right.

     The prescriber's matches are worked out HERE rather than inside the JSX
     where they used to live, because a list the keyboard can walk is a list
     two places have to agree about: the rows being drawn and the row the
     cursor is on. One `useMemo`, read by both.
  ---------------------------------------------------------------------- */
  const doctorHay = (d: Doctor) => [d.name, d.practice_number,
    d.ahfoz_number, d.speciality, d.phone].filter(Boolean).join(" ");
  const doctorHits = useMemo(
    () => (doctorQ.trim().length >= 2
      ? doctors.filter((d) => matches(doctorQ, doctorHay(d))).slice(0, 8)
      : []),
    [doctorQ, doctors]);
  const doctorNear = useMemo(
    () => (doctorQ.trim().length >= 2 && doctorHits.length === 0
      ? closeTo(doctorQ, doctors, (d) => d.name || "", 3)
      : []),
    [doctorQ, doctors, doctorHits]);

  /** Taking a patient, from wherever they were taken from. Written once: the
   *  exact match and the near miss are the same act, and when they were two
   *  copies of one line only one of them learned to advance the lane. */
  function choosePatient(p: Patient) {
    setPatient(p);
    clearPatients();
    setIdNumber(p.id_number);
    laneAdvance("patient");
  }
  function chooseDoctor(d: Doctor) {
    setDoctorId(d.id);
    setDoctorQ("");
    laneAdvance("doctor");
  }

  const patientList = useLaneList(
    patients.length ? patients : patientsNear, choosePatient);
  /** The same arrows and Enter over the SCRIPTS the box found, so a number
   *  typed with both hands is opened without reaching for the mouse. Its own
   *  list rather than a merged one: the two kinds of row do different things
   *  - one picks a patient, one opens a whole script - and a single cursor
   *  walking both would make Enter mean two things in one box. */
  const scriptList = useLaneList(scriptHits, openFoundScript);
  const doctorList = useLaneList(
    doctorHits.length ? doctorHits : doctorNear, chooseDoctor);
  const productList = useLaneList(
    productResults.length ? productResults : productsNear,
    (p: Product) => addItem(p));

  const aiCheck = useAiStream();
  const aiShown = useTypewriter(aiCheck.text, aiCheck.streaming);
  function checkInteractions() {
    if (!patient || items.length === 0) return;
    aiCheck.run("/api/ai/interaction-check/stream", {
      patient_id: patient.id, product_ids: items.map((i) => i.product.id),
    });
  }

  const [ixMajor, setIxMajor] = useState(0);
  const [ixAcknowledged, setIxAcknowledged] = useState(false);
  const [busy, setBusy] = useState(false);
  const [doneSale, setDoneSale] = useState<Sale | null>(null);
  /** Which medicines went to the aid and which to the till, on the script
   *  just dispensed.
   *
   *  KEYED BY THE SALE IT DESCRIBES, and read only when the key matches what
   *  is on screen. `doneSale` is cleared in nine places - a new patient, a new
   *  capture, a dismissed bar - and a second piece of state that has to be
   *  cleared in all nine of them is a stale split waiting to be shown against
   *  somebody else's script. The same shape `lineChecks` uses for the same
   *  reason: stamp it, then compare.
   *
   *  Null on every script that was wholly on the aid or wholly cash, which is
   *  most of them, and the bar says nothing extra for those. */
  const [doneAidSplit, setDoneAidSplit] = useState<
    { saleId: number;
      rows: { name: string; amount: number; onAid: boolean }[] } | null>(null);
  /** The script whose labels are waiting for somebody to press the button.
   *
   *  EVERY DISPENSING NOW, not only one whose claim fell through. Asked for
   *  from the counter: "yes hold the labels until the pharmacist presses the
   *  button" - because a claim that succeeds and is then reversed by hand
   *  has already spent the roll, and no test run at Finish can see that
   *  coming. The dispenser decides what happens next, and only some of those
   *  endings have a box going out.
   *
   *  Held, never cancelled, and never silent: the result says the labels are
   *  waiting and carries the button, `newScript` says it again if the
   *  console is cleared with them still waiting, and `printRxLabels` clears
   *  this the moment they actually reach a printer, however they were asked
   *  for - the button, the print menu, or the keyboard.
   *
   *  Null where there is nothing waiting: labels switched off at Finish, a
   *  dispensing whose labels have printed, or a reversed one.
   */
  const [heldLabelRx, setHeldLabelRx] = useState<number | null>(null);
  /** What the funder said about the claim this console just made.
   *
   *  The console used to clear itself and show a one-line bar. The rest
   *  of the funder's answer - the transaction number, the line they cut,
   *  the message asking for the prescription - arrived in the same reply
   *  and was dropped, so the only way to see it was the funder's own
   *  portal on another machine. See components/ClaimCapture.
   *
   *  Null until a dispensing raises a claim, and cleared by New script,
   *  by Escape, and by anybody starting the next patient. */
  const [capture, setCapture] = useState<Capture | null>(null);
  /* A TICK BELONGS TO THE CLAIM IT WAS MADE ON. The console holds these
     now, so without this a line left off one claim would still be ticked
     when the next capture filled the screen - and the button beside Print
     claim would offer to drop a medicine off somebody else's dispensing. */
  useEffect(() => { setCapDropped([]); }, [capture?.claim_id]);

  /** Whether the paper dialog is up over the capture result. Its own state
   *  rather than part of the capture, because closing it must leave the
   *  result standing — the dispenser is still reading what the funder said. */
  const [capturePaper, setCapturePaper] = useState(false);
  /** How much paper is on the captured claim, so the button says whether it
   *  has been done. Seeded from the capture result and moved by the dialog,
   *  which is the only thing on this screen that can change it. */
  const [capturePaperCount, setCapturePaperCount] = useState(0);

  /* Seeded from the result and then owned by this screen, because the dialog
     is the only thing here that can move it and the result is not refetched
     while the dispenser is reading it. */
  useEffect(() => {
    setCapturePaperCount(capture?.documents ?? 0);
  }, [capture?.claim_id, capture?.documents]);
  // Taking the money at the counter is what happens to most scripts, so it is
  // what the dialog opens on. Sending it to the front till is the exception and
  // is one click away.
  //
  // Unless the patient is on a scheme, in which case the screen already knows.
  /** Going out with a driver. Ticked on the console, before Finish opens.
   *
   *  It used to be one of three buttons in the finish dialog under "How it is
   *  paid", and it is not a way of paying: it is a fact about the supply that
   *  the dispenser knows before they start, usually before the first medicine
   *  goes on. Asked where it is known. */
  const [deliver, setDeliver] = useState(false);
  /** How the patient said they would pay, if they said.
   *
   *  Empty by default and empty is a real answer: most patients say nothing
   *  and a picker that forces a choice would have the dispenser guessing on
   *  behalf of somebody who has not decided. It is a note for the cashier,
   *  not a payment - the till records what actually happened. */
  const [agreedPay, setAgreedPay] = useState("");
  /** Finding the payer by name, for the hospital case. The till's own hook,
   *  deliberately not folded into the patient search - see its comment. */
  const acctSearch = useAccountSearch();
  /** The account this patient is billed to, where they have one.
   *
   *  THE DISPENSARY KNOWS THIS FIRST AND THE TILL NEEDS IT. A hospital's
   *  patient is identified here, at the counter where somebody asks who they
   *  are - and that knowledge was reaching the till as a guess, or not at
   *  all. Read when the patient is chosen so the intent row can offer it,
   *  and so the bag arrives at the till already saying who pays.
   *
   *  Null is "they have none", and the failure of the lookup is NOT that:
   *  see `accountUnknown`. A dispenser told "no account" when the question
   *  could not be asked sends a hospital's patient to pay cash. */
  /** WHICH ACCOUNT THIS BILL GOES TO, once somebody has said "on account".
   *
   *  Starts as the patient's own where they hold one, and is otherwise
   *  chosen. Separate from `patientAccount`, which is a fact about the
   *  patient; this is a decision about this script, and the hospital case is
   *  the whole reason the two are not the same thing. */
  const [billTo, setBillTo] = useState<CreditAccount | null>(null);
  /** Whether this pharmacy bills anybody at all. Decides whether On account
   *  is offered to a patient who holds no account of their own - a button
   *  for a thing the pharmacy does not do is a button that fails. */
  const [anyAccounts, setAnyAccounts] = useState(false);
  const [patientAccount, setPatientAccount] =
    useState<CreditAccount | null>(null);
  const [accountUnknown, setAccountUnknown] = useState(false);
  /** Whether the dispenser has moved the payment picker themselves.
   *
   *  Without it, following the patient's scheme would fight them: choose Cash
   *  for a member paying privately today and the next render would put it
   *  back to Medical aid. */
  const [agreedTouched, setAgreedTouched] = useState(false);

  /** A member's card is the answer before anybody asks.
   *
   *  A patient on a scheme is the one case where "how will you pay" is already
   *  known - the card is the reason a claim is being raised at all - so the
   *  picker starts there rather than on "Not said". A cash patient starts on
   *  "Not said", because most of them say nothing and a picker that insists
   *  would have the dispenser guessing for them.
   *
   *  Only until the dispenser touches it. A member paying privately today is
   *  an ordinary afternoon, and a default that put itself back would be the
   *  software arguing. */
  useEffect(() => {
    if (agreedTouched) return;
    setAgreedPay(patient?.medical_aid_id ? "medical_aid" : "");
  }, [patient?.medical_aid_id, agreedTouched]);
  /** Who is taking it, and where. Only asked for on the delivery route. */
  const [drivers, setDrivers] = useState<{ id: number; full_name: string;
    active: boolean; cash_holding?: number; cod_limit?: number;
    over_cod_limit?: boolean; licence_expired?: boolean }[]>([]);
  const [driverId, setDriverId] = useState<number | "">("");
  const [deliverTo, setDeliverTo] = useState("");
  const [deliveryFee, setDeliveryFee] = useState("");
  const [addingDriver, setAddingDriver] = useState(false);

  /* THE SAME OFFER THE DROPDOWN MAKES EVERYWHERE ELSE. The link beside this
     field opens the full driver form, which is where a licence number and a
     vehicle are recorded; this is for the case the field is actually in — a
     name typed into the search box that is not on the list, with a patient
     at the counter waiting to be told when their medicine arrives. */
  const newDriver = useJitAdd<{ id: number; full_name: string }>({
    noun: "driver",
    path: "/api/drivers",
    option: (d) => ({ value: String(d.id), label: d.full_name }),
    after: () => {
      api.get<typeof drivers>("/api/drivers").then(setDrivers)
        .catch(() => undefined);
    },
    fields: [
      { key: "full_name", label: "Name", required: true },
      { key: "phone", label: "Telephone", required: true, kind: "tel",
        hint: "Half of what a driver record is for is ringing them" },
    ],
  });

  useEffect(() => {
    // Fetched when the route is chosen, not on load: a dispensary that never
    // delivers should not pay for the request, and the list is short enough
    // that asking on demand is instant.
    if (!deliver || drivers.length) return;
    api.get<typeof drivers>("/api/drivers")
      .then((rows) => {
        setDrivers(rows);
        // One driver is not a choice, so it is not presented as one. Most
        // pharmacies have exactly one, and "Choose a driver…" made every
        // delivery wait on a dropdown with a single entry in it. The same
        // rule the order screen already applies to a single supplier.
        const active = rows.filter((d) => d.active);
        if (active.length === 1) setDriverId(active[0].id);
      })
      .catch(() => setDrivers([]));
  }, [deliver]);

  // The address it is going to. Taken from the patient the moment a driver is
  // needed, because a delivery to an address nobody typed is a parcel that
  // comes back.
  useEffect(() => {
    if (deliver && !deliverTo && patient?.address) {
      setDeliverTo(patient.address);
    }
  }, [deliver, patient?.id]);
  /** Paid by medical aid: the card at the counter. */
  const [schemes, setSchemes] = useState<{
    id: number; name: string;
    /* The society this row belongs to, so the picker offers a medical aid
       and not a currency. See `societyOptions`. */
    society?: string;
    /* The fund NH263 would adjudicate a claim on, in their words. `name` is
       the PHARMACY's name for the scheme and often is not the fund's -
       "Cellmed Zwl Manual" is their Cellmed Zesa Group - so the picker shows
       and searches both. See `schemeLabel.ts`. */
    fund_code?: string; fund_name?: string; fund_currency?: string;
    /* The scheme's `biometric_required` tick used to be read here to decide
       whether to ask for a print. It is gone: four of thirty-eight rows
       carried it, so two members of one administrator behaved differently
       according to which imported row they sat on. Their §6.3 decides it per
       beneficiary and the server answers it with the member lookup. See
       `signing` below. */
  }[]>([]);
  /** The print taken for this dispensing, while this screen is open.
   *
   *  NOT STORED, NOT PERSISTED, NOT PUT IN A DRAFT. A template is biometric
   *  personal data; it lives for the length of this script's finish and goes
   *  with the claim. See components/FingerprintCheck.tsx. */
  const [print, setPrint] = useState<Print | null>(null);
  /** Whether the reader is being asked for one right now. `printing` was
   *  already taken by the label roll, which is a different machine. */
  const [takingPrint, setTakingPrint] = useState(false);
  /** Whether this member is being enrolled with the funder right now.
   *
   *  A DIFFERENT QUESTION FROM TAKING A PRINT, and it comes first. Their
   *  section 4 is an order of operations - "ENROL once per beneficiary, then
   *  for every claim event call VERIFY" - and a member the funder has never
   *  enrolled has no print in their vault for a verification to match, so
   *  every claim for them travels on a bypass their own 6.3.2 says must not
   *  be a default. See components/FingerprintEnrol.tsx. */
  const [enrolling, setEnrolling] = useState(false);
  /** A recapture is waiting on the reader.
   *
   *  A CORRECTION TO A CLAIM IS STILL A CLAIM EVENT. NH263's section 4 asks
   *  for a verification on every one of them, and the funders that verify
   *  refuse a claim carrying no print - First Mutual answered NX1233 to a
   *  recapture sent forty-six seconds after a dispensing they had answered
   *  "Biometric matched to beneficiary" to. Nothing was wrong with the
   *  claim; the correction simply went without the print, because there was
   *  nothing to carry it in.
   *
   *  So Recapture asks for one where the print in hand has gone. This says
   *  the reader was opened for that rather than for a dispensing, so the
   *  claim goes the moment the print is taken. */
  const [recaptureWants, setRecaptureWants] = useState(false);
  /** WHETHER THE FUNDER SAYS THIS PRINT IS THIS MEMBER'S.
   *
   *  A print on a claim is read after the patient has gone, so a wrong card
   *  or a wrong hand comes back as a rejection weeks later with the medicine
   *  off the shelf. NH263's section 4 asks for a verify "for every claim
   *  event", and it answers in seconds — so it is asked here, between the
   *  scan and the dispensing, where every one of those is still fixable.
   *
   *  It never blocks. "unavailable" is a switch that could not be reached,
   *  which is a fact about the network and not evidence about a patient; the
   *  dispensing carries on and the print travels on the claim as it always
   *  has. See POST /api/claiming/biometric/verify. */
  const [printCheck, setPrintCheck] = useState<{
    state: "asking" | "matched" | "not_matched" | "unavailable";
    said: string; match_score?: number | null;
    /** Whose side the fault is on: "routing" is this pharmacy's own setup,
     *  "funder" is them refusing our request, "network" is not reaching them
     *  at all, "vault" is the match itself. Empty where it is not known. */
    where?: string;
    /** WHAT THEIR VAULT ITSELF WROTE. "Biometric VERIFY Successful" on a
     *  match, their own refusal text on anything else. The server has been
     *  returning this on every verify since the call was written and nothing
     *  rendered it, so the one screen that proves the VERIFY in NH263's
     *  section 4 was made showed only this product's sentence about it. */
    their_message?: string;
    /** The transaction the answer came under, which is what their switch log
     *  is searched on and what a conformance report is read against. */
    reference?: string;
  } | null>(null);
  /** Somebody has decided to dispense without one and let the claim travel on
   *  the funder's documented bypass. Said out loud so the dialog stops
   *  asking, rather than silently defaulting to the easier path. */
  const [noPrint, setNoPrint] = useState(false);
  const [aidScheme, setAidScheme] = useState<number | "">("");
  const [aidMember, setAidMember] = useState("");
  const [aidDep, setAidDep] = useState("00");
  /** What happens to the claim: sent now, held, or not raised at all.
   *
   *  "Not this time" was previously expressed by choosing "Send to till"
   *  INSTEAD of "Medical aid" — a payment choice standing in for a claiming
   *  decision. With that chooser gone it says so directly, and it belongs here
   *  because this is where the scheme is. */
  const [aidWhen, setAidWhen] = useState<"now" | "hold" | "none" | "manual">("now");
  const [aidHoldReason, setAidHoldReason] = useState("");

  /** A claim this pharmacy already made on the funder's own platform.
   *
   *  "there are claims where sometimes they have been done in the actual
   *  NH263 platform and we just want to record in the system that they have
   *  been done ... it helps them make the patient pay the shortfall at the
   *  till, it also helps keep records and reconciliation and data
   *  aggregations and stock updates."
   *
   *  So the funder has already answered, somewhere else. Nothing is sent
   *  from here - see `claims_engine.record_by_hand`, which has no gateway
   *  call in it and must never grow one.
   *
   *  WHAT IS TYPED IS IN THE FUND'S MONEY, because that is what is on the
   *  funder's screen in front of the dispenser. The till is in the shop's.
   *  The conversion is the server's and is the one part of this feature that
   *  can hand somebody a bill thirty-five times what they owe - see the
   *  guard, whose plant for dropping it has the counter asking for 0.00 on a
   *  thirty-five dollar script.
   */
  const [paidByLine, setPaidByLine] = useState<Record<number, string>>({});
  /** The asking price per line while somebody is typing over it.
   *
   *  A DRAFT, SO THE FIELD CAN BE HALF-TYPED. The figure that counts lives on
   *  the line itself as `price`, per unit, and everything downstream totals
   *  from there. But this box holds a LINE total, and dividing "1" by a
   *  quantity of 3 on the way to "12.50" would rewrite the field under the
   *  cursor. So the string stays here while it is being typed and the line
   *  is updated whenever it parses.
   */
  const [askingByLine, setAskingByLine] = useState<Record<number, string>>({});
  /** The funder's own number for the claim they already hold.
   *
   *  Theirs, not ours: their remittance quotes it, and `claim_matching` now
   *  reads it alongside our CLM number. Without it a manual claim lands in
   *  the review queue by hand every month for ever. Asked for, never
   *  required - it is often on another screen and a dispensing must not stop
   *  for it. */
  const [manualRef, setManualRef] = useState("");


  /** What happens to this script once it leaves the shelf.
   *
   *  DERIVED, not chosen. The finish dialog used to open on three buttons —
   *  Send to till, Out for delivery, Medical aid — and every one of them was
   *  already known by the time anybody looked at them:
   *
   *    delivery   ticked on the console, because the dispenser knows before
   *               they start that this one is going out with a driver
   *    aid        the patient has a scheme and nobody said not to claim it
   *    till       everything else, which is the ordinary case and needs no
   *               saying: the toast after dispensing says where it went
   *
   *  So the question was asked three times a script and the answer was on the
   *  screen each time. It is read rather than asked now.
   */
  // AND THE PICKER DECIDES WHETHER A CLAIM GOES AT ALL.
  //
  // The scheme panel is drawn only when Medical aid is the answer, so without
  // this a member marked as paying cash would have had their claim raised
  // anyway - by controls that were no longer on the screen, with no way to
  // say otherwise. A card on file is not an instruction to bill it.
  const claiming = !!patient?.medical_aid_id && aidWhen !== "none"
    && agreedPay === "medical_aid";
  /** Recording a claim the funder has already answered elsewhere.
   *
   *  Inside `claiming` deliberately: everything the scheme panel draws - the
   *  card, the line ticks, the code list - is wanted here too. What changes
   *  is that the list takes amounts rather than codes, the figures are past
   *  tense, and the button records instead of dispensing. */
  const manualClaim = claiming && aidWhen === "manual";
  const payHow = deliver ? "delivery" : claiming ? "aid" : "till";
  useEffect(() => {
    if (payHow !== "aid" || schemes.length) return;
    api.get<typeof schemes>("/api/medical-aids").then(setSchemes).catch(() => setSchemes([]));
  }, [payHow]);

  /** Whether somebody has typed in the card fields on Finish themselves.
   *
   *  Kept so the record can keep filling them without ever overwriting a
   *  person. See the effect below for why that is two different things.
   */
  const [aidTouched, setAidTouched] = useState(false);
  // Whatever the patient's record holds, as the starting point: most members
  // show the same card every month, and retyping it is where numbers go wrong.
  //
  // WATCHED ON THE CARD, NOT JUST THE PATIENT'S ID.
  //
  // This ran on `[patient?.id]` alone, so it filled in for a patient who was
  // CHOSEN and never for one who was CHANGED. Add a brand new patient and the
  // id goes from nothing to something, the effect runs, and the card is there.
  // Open that same patient, put their medical aid on, and the id has not
  // moved - so Finish went on showing no scheme, no member number and 00,
  // about a record that now holds all three. Which is the one case where the
  // dispenser has just read the card out, and the only reason to be in that
  // dialog typing it again. The same for switching a scheme and coming back.
  //
  // AND IT STILL MUST NOT OVERWRITE A PERSON. The record is a starting point;
  // what is typed here is a card in a hand, and it wins. So the fill is held
  // back the moment anybody edits one of the three - the same way `agreedPay`
  // keeps `agreedTouched` - and a different patient makes it a starting point
  // again.
  useEffect(() => {
    setAidTouched(false);
    // WHETHER TO CLAIM IS ABOUT THE PATIENT, not about the digits on the
    // card, so it is answered afresh for a new patient and left alone when an
    // existing one's record is corrected. Putting it in the effect below
    // would mean a dispenser who chose to hold the claim had that choice
    // quietly undone by somebody fixing a member number.
    setAidWhen("now");
    setAidHoldReason("");
  }, [patient?.id]);
  useEffect(() => {
    if (aidTouched) return;
    setAidScheme(patient?.medical_aid_id ?? "");
    setAidMember(patient?.medical_aid_number ?? "");
    setAidDep(patient?.dependent_code || "00");
  }, [patient?.id, patient?.medical_aid_id, patient?.medical_aid_number,
      patient?.dependent_code, aidTouched]);
  const [currencyState, setCurrencyState] = useState<any>(null);
  /** What the patient will actually hand over, once the claim is off it. */
  const [dueNow, setDueNow] = useState(0);
  /** THE SHORTFALL, ROUNDED TO SOMETHING A COUNTER CAN TAKE.
   *
   *  A scheme settles to the cent and there are no coins here, so a shortfall
   *  of 7.37 cannot be collected as 7.37 by anybody.
   *
   *  ASKED AFTER THE CLAIM, NOT BEFORE IT. This used to be raised at the
   *  moment of dispensing and the answer travelled with the sale as
   *  `round_to`. The figure it showed was this screen's ESTIMATE of the
   *  patient's share, worked out from the scheme's rules before the claim had
   *  been anywhere - so a pharmacist chose a round number for a shortfall
   *  that did not exist yet, said it to the patient, and was told afterwards
   *  that the funder had left a figure too far from it for the rounding to
   *  stand.
   *
   *  A shortfall is what is left after the funder answers. Now the claim goes
   *  first and this is raised from its result, against the server's own
   *  figure - and not raised at all where there is nothing to ask: paid in
   *  full, already round, or no limit set. */
  const [roundFor, setRoundFor] = useState<
    { saleId: number; exact: number; said: string;
      /** What of that figure is medicines the dispenser kept off the claim.
       *
       *  On a mixed script the amount at the till is not a shortfall: it is
       *  the medicines that went to the till PLUS whatever the scheme left on
       *  the ones that stayed on the claim. The pharmacist is about to read
       *  the figure to the patient, so the dialog has to be able to say which
       *  part is which. Zero on every ordinary script. */
      offAid: number;
      /** Whether the funder settled anything, which decides what the rest of
       *  the figure may be CALLED. A claim nobody has answered leaves the
       *  whole bill with the patient, and calling that a shortfall would name
       *  a decision no funder has made. */
      answered: boolean } | null>(null);
  /** How far this pharmacy allows the counter's figure to move. Zero switches
   *  the dialog off entirely, which is how dispensing worked before it. Read
   *  once, because it is a setting and not a fact about a script. */
  const [roundLimit, setRoundLimit] = useState(0);
  useEffect(() => {
    api.get<{ value: string }>("/api/settings/till.rounding_limit")
      .then((d) => setRoundLimit(Number(d.value) || 0))
      // No setting, an older server, or a pharmacy that has never opened the
      // screen: no dialog, and the counter asks for the exact figure.
      .catch(() => setRoundLimit(0));
  }, []);
  /** Bumped after a dispensing so the worklist reloads at once. */
  const [worklistNonce, setWorklistNonce] = useState(0);
  const [doneRxId, setDoneRxId] = useState<number | null>(null);
  /** The paper dialog for the script that has just gone out, and how many
   *  pages are on it.
   *
   *  A COUNT, NOT A BOOLEAN, for the same reason the capture's is: "Attach
   *  script" and "2 attached" are different sentences, and a dispenser
   *  glancing at the bar needs to tell "not done yet" from "done" without
   *  opening anything. */
  const [donePaper, setDonePaper] = useState(false);
  const [donePaperCount, setDonePaperCount] = useState(0);
  /** How much paper is on the script that has just gone out.
   *
   *  Read when the result appears rather than counted on the way in: a
   *  dispensing does not know what was photographed on an earlier visit, and
   *  a repeat usually has the page already. Closed over `doneRxId` so a
   *  second dispensing cannot leave the first one's count on the bar.
   */
  useEffect(() => {
    if (!doneRxId) { setDonePaper(false); setDonePaperCount(0); return; }
    let live = true;
    paperOnTheScript(doneRxId)
      .then((n) => { if (live) setDonePaperCount(n); })
      /* The wording is a courtesy and the dialog behind it says what is
         really there. A failed count leaves the button saying "Attach
         script", which is the safe way round: it invites a look. */
      .catch(() => undefined);
    return () => { live = false; };
  }, [doneRxId]);
  /** The bag behind a dispensing nobody is claiming for, and the dialog that
   *  withdraws it.
   *
   *  READ HERE AND NOT IN `HandedOver`, which used to own it. The result
   *  draws the lines; the console's bottom row draws Not dispensed, which
   *  needs a dispensing id off one of those same rows, and two fetches of one
   *  list would be two answers that can disagree. So the row that acts owns
   *  the data, and the result is handed it.
   *
   *  Only where no scheme was billed: a claim ends on `ClaimCapture`, which
   *  has its own lines from the funder's answer.
   */
  const [doneLines, setDoneLines] = useState<BagLine[] | null>(null);
  const [cancelBag, setCancelBag] = useState<number | null>(null);
  const noClaimSaleId = doneSale && !doneSale.claim ? doneSale.id : null;
  useEffect(() => {
    if (noClaimSaleId === null) { setDoneLines(null); return; }
    let live = true;
    setDoneLines(null);
    api.get<{ lines: BagLine[] }>(`/api/dispensing/for-sale/${noClaimSaleId}`)
      // Silent: the money, the paper and the payment link are all still on
      // screen and all still work. A toast over a result somebody is already
      // reading tells them about a list they can see is not there.
      .then((got) => { if (live) setDoneLines(got.lines || []); })
      .catch(() => { if (live) setDoneLines([]); });
    return () => { live = false; };
  }, [noClaimSaleId]);
  /** The line Not dispensed is pressed against, and why it cannot be.
   *
   *  Any dispensing on the bag will do - the service withdraws the whole bag
   *  whichever one it is given - so the first one that may still be cancelled
   *  is the one offered. Where none may, the server's own sentence for the
   *  first line is what the button carries, rather than a guess made here.
   */
  /** Whether the result on screen is for a script whose labels have not
   *  printed. Both result rows ask this, and they must ask it of the same
   *  script: a hold left over from the dispensing before would offer to
   *  print the previous patient's stickers from this one's result. */
  const labelsWaiting = !!doneRxId && heldLabelRx === doneRxId;
  const bagToWithdraw = (doneLines || []).find((l) => l.may_cancel) || null;
  const bagWhyNot = (doneLines || []).find((l) => l.why_not)?.why_not || "";
  // ?reprint=<rx id> opens the label preview straight away. Without it a reprint
  // is only reachable in the moments after dispensing, in the same browser
  // session, so nobody could reprint a label for yesterday's script, which is
  // when labels are actually asked for again.
  const [params, setParams] = useSearchParams();
  const [reprintRx, setReprintRx] = useState<number | null>(() => {
    const n = Number(params.get("reprint"));
    return Number.isFinite(n) && n > 0 ? n : null;
  });

  function closeReprint() {
    setReprintRx(null);
    if (params.has("reprint")) {
      // Clear it, or a refresh reopens a dialog the user just dismissed.
      const next = new URLSearchParams(params);
      next.delete("reprint");
      setParams(next, { replace: true });
    }
  }

  // controlled compliance
  const [idVerified, setIdVerified] = useState(false);
  const [idNumber, setIdNumber] = useState("");
  const [scriptSighted, setScriptSighted] = useState(false);
  const [prescriberVerified, setPrescriberVerified] = useState(false);
  // Initials of the pharmacist who checked the dispensing. This replaced the
  // independent-witness selector: the server now asks for initials wherever it
  // used to ask for a second member of staff.
  const [initials, setInitials] = useState("");
  /** The signed-in person's initials, filled into Checked by.
   *
   *  Somebody is signed in, and it is almost always the person who checked the
   *  script, so making them type two letters they already are on every
   *  dispensing was a keystroke tax with no information in it. Filled in; a
   *  pharmacist checking for somebody else simply types over it. */
  const myInitials = initialsOf(session.me?.full_name, session.me?.username);
  useEffect(() => {
    if (myInitials) setInitials((current) => (current.trim() ? current : myInitials));
  }, [myInitials]);
  /** Which initials box the cursor is in.
   *
   *  The field says what it is while nobody is typing and what to type once
   *  somebody is, the same way the patient, prescriber and medicine searches
   *  do. Two boxes carry it — the one on the bar and the one in Finish — and
   *  both are in the document at the same time, so the focus is named rather
   *  than a boolean that would light up whichever one you are not looking at. */
  const [initialsFocus, setInitialsFocus] = useState<"bar" | "finish" | null>(null);
  const [complianceNotes, setComplianceNotes] = useState("");

  // OTC
  const [otcProduct, setOtcProduct] = useState<Product | null>(null);
  const [otcQty, setOtcQty] = useState(1);
  /** The expiry read off the pack, when this branch's stock carries none.
   *
   *  Cleared when the medicine changes: a date read off one box says nothing
   *  about the next. */
  const [otcPackExpiry, setOtcPackExpiry] = useState("");
  /** Which lot is going out, when it is not the one the rotation would take. */
  const [otcLot, setOtcLot] = useState<LotChoice>(ROTATION);
  /** A lot chosen by hand on a script line, keyed by the script's own item id
   *  because that is how the server keys it back. Empty for the ordinary
   *  dispensing, where the rotation decides and nobody is asked anything. */
  const [scriptLots, setScriptLots] = useState<Record<number, LotChoice>>({});
  /** Waiting on a supervisor, so the counter says so rather than looking idle. */
  const [otcAuthorising, setOtcAuthorising] = useState(false);
  /* THE CONSULTATION CARD IS GONE, AND SO ARE ITS FIVE FIELDS.
   *
   *  A complaint, a customer name, two ticks and a notes box, in a card of
   *  their own above the medicine list, on every basket with nothing in it
   *  that needs a script - which is most of the dispensary's day and includes
   *  things nobody thinks of as a counter sale. Asked for its removal: "that
   *  thing really frustrates me".
   *
   *  Nothing is lost that the screen did not already hold. The patient is
   *  chosen before anything can be dispensed at all, so a separate customer
   *  name was a second place to say who it was for. The one fact the law
   *  turns on - that somebody was counselled before the medicine was handed
   *  over - is the Counselling section in Finish, which records WHAT was said
   *  rather than that a box was ticked, and is the section the button now
   *  opens when a pack demands it. */
  const [tendered, setTendered] = useState("");
  /* The two registers on this screen load into empty tables, and an empty
     controlled register reads as "nothing was dispensed", which for a
     schedule 5 log is the most misleading sentence on the page. */

  // `recent`, `moreRecent` and `repeatsDue` used to live here to feed the middle
  // column. They are gone with it — including the two requests they made on
  // every load, which were fetching lists nothing rendered.

  // Which segment of the worklist is open. Held here so F8 can reach it: the
  // rail that used to sit in the middle of this page is gone, and the shortcut
  // that opened it now opens the one queue instead of a second copy of it.
  // HISTORY, BECAUSE THIS IS THE ONE THAT DECIDES.
  //
  // The rail has its own default and it is never reached: it reads
  // `panelProp ?? ownPanel`, and this page always passes a panel. So the
  // rail defaulting to "history" was true in its own file and false on
  // the screen - which is exactly what was reported after the release
  // that claimed it.
  const [worklistPanel, setWorklistPanel] = useState<WorklistPanel>("history");

  useEffect(() => {
    api.get<any>("/api/currency")
      .then((c) => {
        setCurrencyState(c);
      })
      .catch(() => undefined);
  }, []);

  useEffect(() => {
    // No message, deliberately, and the only read on this screen that earns
    // that: without the policies the schedule decides and every verification is
    // asked for, so a failure here costs the dispenser keystrokes rather than
    // letting anything through. The `.catch` is still needed — an unhandled
    // rejection is not a decision.
    api.get<SchedulePolicy[]>("/api/dispensing/policy")
      .then(setPolicies).catch(() => setPolicies([]));
    api.get<Doctor[]>("/api/doctors")
      .then(setDoctors)
      .catch(() => { setDoctors([]); setDoctorsUnknown(true); });
    api.get<User[]>("/api/auth/roster").then(setUsers)
      .catch((e) => toast.error(errorText(e, "Could not load colleagues")));
  }, []);

  /* THE NATIONAL REGISTER, asked only when the shop's own list has nobody.
   *
   *  Gated on the shop's list having no match, so the ordinary case - a
   *  prescriber this pharmacy dispenses for every week - costs no request at
   *  all. Debounced, because this is a search box somebody types a surname
   *  into letter by letter.
   *
   *  A failure here leaves the register silent rather than saying the
   *  prescriber is not registered. "We could not ask" and "they are not on it"
   *  are different answers and only one of them is a reason to type a new
   *  record.
   */
  useEffect(() => {
    const typed = doctorQ.trim();
    if (doctorId !== "" || typed.length < 3) {
      setRegistered([]); setRegisterSaid("");
      return;
    }
    // The same reading the list below it makes, so the register is not asked
    // about a prescriber the shop's own list would have found. These two
    // disagreed: one matched the phrase whole and the other is about to be
    // word by word, and the gap between them is a request per keystroke
    // against a national register for somebody already on file.
    const onFile = doctors.some((d) => matches(typed,
      [d.name, d.practice_number, d.ahfoz_number, d.speciality, d.phone]
        .filter(Boolean).join(" ")));
    if (onFile) { setRegistered([]); setRegisterSaid(""); return; }

    let live = true;
    const timer = window.setTimeout(() => {
      api.get<{ found: RegisteredPrescriber[]; said: string }>(
        `/api/prescribers/register?q=${encodeURIComponent(typed)}`)
        .then((r) => { if (!live) return; setRegistered(r.found); setRegisterSaid(r.said); })
        .catch(() => { if (!live) return; setRegistered([]); setRegisterSaid(""); });
    }, 250);
    return () => { live = false; window.clearTimeout(timer); };
  }, [doctorQ, doctorId, doctors]);

  /** Take a registered prescriber onto this pharmacy's own list and use them.
   *
   *  One action, because from the dispenser's side it is one thing: this is
   *  who wrote the script. The pharmacy's record is made behind it.
   */
  const useRegistered = useCallback(async (entry: RegisteredPrescriber) => {
    setTakingOn(entry.id);
    try {
      const made = await api.post<Doctor>(
        `/api/prescribers/register/${entry.id}/use`, {});
      setDoctors((was) => was.some((d) => d.id === made.id)
        ? was.map((d) => (d.id === made.id ? made : d))
        : [...was, made].sort((a, b) => a.name.localeCompare(b.name)));
      setDoctorId(made.id);
      setDoctorQ("");
      setRegistered([]);
      laneAdvance("doctor");
      if (!made.practice_number && !made.ahfoz_number) {
        toast.warn(`${made.name} is on your list now. The register carries no `
                   + "practice number, so record theirs before this claim goes.");
      }
    } catch (e) {
      toast.error(errorText(e, "That prescriber could not be taken on."));
    } finally {
      setTakingOn(0);
    }
  }, [toast]);

  /* `loadLists` is gone, and with it four round trips.
   *
   *  It fetched the controlled register for the last ninety days and the
   *  counter log for the last thirty, stored both in state, and NOTHING read
   *  either — the tabs that used to show them were taken off this screen when
   *  the lane learnt to reshape itself from the basket, and the fetches
   *  stayed behind.
   *
   *  It ran when the dispensary opened, and again after every single
   *  dispense, which is the moment a dispenser is watching the screen and
   *  waiting for it to be ready for the next patient. Twenty-five kilobytes
   *  and two round trips, twice, for two lists nobody could see.
   */

  /* A LATE ANSWER MUST NOT REFILL A FIELD SOMEBODY HAS EMPTIED.
   *
   *  Every one of these searches did `api.get(...).then(setResults)` with
   *  nothing watching whether the question still stood. Clearing the box runs
   *  the effect, which empties the list — and then the request for the text that
   *  was there a moment ago comes back and puts it all on screen again. The list
   *  outlives the search that asked for it, and the only way out is to type
   *  something and clear it again quickly enough to win the race.
   *
   *  `stale` closes over this run of the effect. The cleanup sets it before the
   *  next run starts, so an answer to a question nobody is asking any more is
   *  dropped instead of rendered. Same guard on all three lanes.
   *
   *  The patient lane now lives in `usePatientSearch`, which is where the six
   *  other screens that look a patient up got the same guard, and a `failed`
   *  flag none of them had. */


  useEffect(() => {
    if (productQ.length < 2) {
      setProductResults([]); setProductsNear([]); return;
    }
    let stale = false;
    // The counter lane asks for the counter range by name, because a
    // pharmacist standing at it should be offered what may be sold there and
    // not everything they are personally allowed to dispense. The script lane
    // names nothing: the server works the range out from this person's own
    // capabilities, which is the question the tab was standing in for.
    api.get<Product[]>(
      `/api/dispensing/products?q=${encodeURIComponent(productQ)}`)
      .then((found) => {
        if (stale) return;
        setProductResults(found);
        if (found.length) { setProductsNear([]); return; }
        // NOTHING FOUND IS WHERE THIS STARTS. A catalogue of sixteen thousand
        // lines spells things in ways nobody guesses first time, and the next
        // thing on this screen is a button that adds a seventeen thousandth.
        // Asked once, only on the search that was about to fail.
        api.get<Product[]>(
          `/api/dispensing/products?q=${encodeURIComponent(productQ)}&near=1`)
          .then((maybe) => { if (!stale) setProductsNear(maybe); })
          .catch(() => { if (!stale) setProductsNear([]); });
      })
      .catch(() => { if (!stale) { setProductResults([]); setProductsNear([]); } });
    return () => { stale = true; };
  }, [productQ]);

  /* The over-the-counter tab used to open on twelve medicines nobody had asked
   * for: the first twelve in the catalogue, alphabetically, which at CareXpress
   * is cable ties, a Barbie toy and a storage box. That wall of merchandise was
   * the first thing on the screen and it pushed the consultation record — the
   * part that is actually being filled in — off the bottom of the window.
   *
   * A search shows results. Nothing else does, here as on the prescription tab. */

  /** What this country calls its schedules. "S5" in South Africa, "PP10" in
   *  Zimbabwe — and this screen said "S5" to both until now. */
  const schedCode = useScheduleCodes();
  /** The controlled schedules and the counter ones, named the way the law here
   *  names them.
   *
   *  Listed rather than given as a range. "S0 to S2" reads as a span because
   *  the South African codes are numbered; the Zimbabwean ones are not, and
   *  "HR to PIM" reads as a span between two things that have no order. */
  const counterCodes = `${schedCode(0)}, ${schedCode(1)} and ${schedCode(2)}`;

  const policyFor = (schedule: number) => policies.find((p) => p.schedule === schedule);
  const highestSchedule = items.reduce((m, i) => Math.max(m, i.product.schedule || 0), 0);
  const activePolicy = policyFor(highestSchedule);
  /* THE COMPLIANCE RECORD IS THE LINES' QUESTION, NOT THE TAB'S.
   *
   *  The server decides it from the highest schedule on the script:
   *  `policy_for(max schedule).route == "controlled"`, then asks for each
   *  verification that policy names. This screen decided it from the route tab
   *  the dispenser happened to be on — so a Schedule 5 line captured on the
   *  Prescription tab was refused at the last step with
   *
   *    "Prescription preparation - Tenth Schedule requires: patient identity
   *     verification, original prescription sighted, prescriber verification."
   *
   *  and there was nowhere on the screen to give any of the three: the section
   *  holding those tickboxes only rendered on the Dangerous Drugs tab, and the
   *  fields were dropped from the payload for the same reason. The button was
   *  enabled, the dispensing was impossible, and the sentence named things the
   *  dispenser could not do. The same shape of dead end as the blocking
   *  warning that could never be acknowledged.
   *
   *  Read from the lines, so the two cannot disagree — and per flag, so this
   *  asks for exactly what the jurisdiction pack asks for and no more.
   *
   *  When the policies have not loaded, the schedule decides and all three are
   *  asked for: the failure has to be "this screen asked for too much", never
   *  "this screen refused to ask". */
  /* WHETHER THERE IS A PRESCRIPTION IN THE ROOM.
   *
   *  The last question on this screen the system cannot answer for itself, and
   *  it turns out it nearly can: a medicine that `requires_prescription` was
   *  bought against one, and a basket with none of those in it is a counter
   *  sale. So the dispenser is not asked. The patient and the prescriber
   *  appear when a line calls for them and stay out of the way when none does,
   *  which is what the three tabs were arranging by hand.
   *
   *  Any line is enough. A basket holding paracetamol and an antibiotic is a
   *  script, because the antibiotic is. */
  /** Whether anything in the basket has to be counselled before hand-over. */
  const counsellingWanted = items.some(
    (i) => policyFor(i.product.schedule || 0)?.counselling_required);
  const needsScript = items.some(
    (i) => policyFor(i.product.schedule || 0)?.requires_prescription
      ?? (i.product.schedule || 0) >= 3);
  /** Whether this is a SCRIPT, which the basket alone cannot answer.
   *
   *  THE CATALOGUE IS WRONG ABOUT MORE PRODUCTS THAN ANYBODY THINKS. A
   *  pharmacy's medicine list is imported from whatever it kept before, and
   *  the schedule is the field most often left at zero: MIRENA came across at
   *  schedule 0 with no NAPPI code, so a dispensing of it to a First Mutual
   *  member, with a prescriber named and a claim about to be raised, read as
   *  somebody buying a packet of paracetamol.
   *
   *  That was not only a greyed-out label tile. `createAndDispense` sends a
   *  counter sale down `sellOverTheCounter`, which posts cash to
   *  /api/dispensing/otc and raises NO CLAIM - so the screen said "First
   *  Mutual Health pays $305.25" and the till would have asked the patient
   *  for the whole $375.00, with nothing ever sent to the scheme.
   *
   *  So the dispenser's own actions count too, and they are not ambiguous: a
   *  prescriber on the screen is somebody reading one off a script, and a
   *  claim being raised cannot happen on the counter path at all. Either, and
   *  this is a dispensing. The schedule still decides on its own for the
   *  ordinary counter sale, where neither is true. */
  const asAScript = needsScript || claiming || (!!patient && doctorId !== "");
  const needsCompliance = activePolicy
    ? activePolicy.route === "controlled"
    : highestSchedule >= 5;
  const policyWants = (flag: keyof SchedulePolicy) =>
    needsCompliance && (activePolicy ? !!activePolicy[flag] : true);
  const needsIdVerified = policyWants("requires_id_verification");
  const needsScriptSighted = policyWants("requires_script_sighted");
  const needsPrescriberVerified = policyWants("requires_prescriber_verification");
  const complianceDone =
    (!needsIdVerified || idVerified)
    && (!needsScriptSighted || scriptSighted)
    && (!needsPrescriberVerified || prescriberVerified);
  // The policy field is still called requires_witness — it is the jurisdiction
  // pack's name for "this needs a second signature". What satisfies it is now
  // the checking pharmacist's initials.
  // Whether an initial is required is a *setting* on the server —
  // `dispensing.require_pharmacist_initial`, and when it is on it applies to
  // every dispensing, not only to controlled schedules. This screen used to
  // decide for itself from the schedule alone, so on an ordinary prescription it
  // enabled the button, never asked for initials, and the server refused the
  // dispensing with a 400 that the dispenser could do nothing about. Two rules
  // for one question, and the one the user could see was the wrong one.
  const [initialAlwaysRequired, setInitialAlwaysRequired] = useState(false);
  /** When a counselling record is required: the pharmacy's setting. */
  const [counselRule, setCounselRule] = useState<"never" | "controlled" | "always">("never");
  /** What the patient was told on this script, and anything the points miss. */
  const [counselPoints, setCounselPoints] = useState<string[]>([]);
  const [counselNotes, setCounselNotes] = useState("");
  /** The code scanned off each line's pack, by product — present only once the
   *  pack has matched. CareXpress To-Be blueprint §5: the medicine picked is
   *  checked against the line before it goes out. The server resolves every
   *  code again, so this is what the screen shows, not what it is trusted on. */
  const [scanChecks, setScanChecks] = useState<Record<number, string>>({});
  /** Whether this pharmacy will not dispense a pack nobody scanned. */
  const [requireScan, setRequireScan] = useState(false);

  /** Lines that can only go out from stock with no expiry recorded, and the date
   *  read off the pack for each.
   *
   *  The CareXpress opening stock came in as one batch per product with no
   *  expiry, so ninety-two products in a hundred could not be dispensed at all —
   *  and the refusal came after the money had been chosen, calling the stock
   *  expired. The dispenser is asked instead, before paying, for the date on the
   *  pack in their hand; the server writes it onto the stock, and the label
   *  prints with it. The shelf gets dated one dispensing at a time. */
  const [expiryNeeded, setExpiryNeeded] = useState<
    { product_id: number; name: string; needed_units: number; dated_units: number; undated_units: number }[]>([]);
  const [packExpiry, setPackExpiry] = useState<Record<number, string>>({});
  /** Lines this branch's shelf cannot cover, asked on the same debounce.
   *
   *  WHY, AND WHY HERE. A line with nothing on the shelf used to be found by
   *  `take_stock` from inside the dispense - so the refusal arrived AFTER the
   *  compliance record, the scanning, the initials, the counselling and the
   *  claim decision, with a patient at the counter and a half-built script on
   *  the screen. The dispenser was told to go and adjust stock and come back.
   *
   *  A shelf figure is knowable the moment a line is added. So it is asked for
   *  then, beside the expiry question and on its debounce, and it is said on
   *  the line and in `blockedBecause` - which means Finish is never the thing
   *  that tells somebody the shelf is empty. */
  const [shortStock, setShortStock] = useState<
    { product_id: number; name: string; wanted: number; on_hand: number;
      short: number;
      /** The other shops that could supply it, biggest shelf first. Empty
       *  where the whole group is out, so "it is at Chinamano" and "there
       *  is none anywhere" are different sentences. */
      elsewhere?: { branch_id: number; branch: string; units: number }[],
    }[]>([]);
  /** Bumped when a stock correction is known to have reached the server. */
  const [stockSettled, setStockSettled] = useState(0);
  // THE SHELF FIGURE IS PART OF THE QUESTION.
  //
  // It was not in this key, so correcting the stock on a line - the pencil on
  // "In stock", which updates `items[].product` right here - changed nothing
  // this effect could see. The check never re-ran, `shortStock` kept the
  // answer from before the correction, and Pay & dispense went on refusing a
  // line whose stock the dispenser had just fixed, with the table beside it
  // showing the new figure. Reported from the counter:
  //
  //     "Sometimes when we overide the stock in the dispensary console table,
  //     and go to the 'PAY & DISPENSE', that modal usually is saying that so
  //     and so medicine does not have enough stock to fullfil the dispensing,
  //     and yet we'd have already overidden the stock in the table"
  //
  // Exactly right, and it was not the modal being stale: nothing had asked
  // again since the correction.
  // AND THE SHELF FIGURE ALONE WAS NOT ENOUGH EITHER. `AdjustStock` reports
  // the new count OPTIMISTICALLY - it updates the line, closes, and sends the
  // adjustment afterwards - so keying on the figure made this effect ask the
  // SERVER about a correction the server did not have yet. It answered with
  // the old count, the refusal was stored, and the second call with the real
  // figure carried the SAME number, so the key did not change and nothing
  // ever asked again. The dispenser was left with a line they had just
  // corrected, refused against a figure from before they corrected it:
  //
  //     "its happening in Pay & Dispense even after we have overidden"
  //
  // `stockSettled` is bumped only on the call that means the write landed, so
  // the question is asked again at the one moment the answer can have changed.
  const stockKey = items.map((i) => `${i.product.id}:${i.quantity}:`
    + `${shelfHere(i.product) ?? "?"}`).join(",")
    + `|${stockSettled}`;
  useEffect(() => {
    if (!items.length) { setExpiryNeeded([]); setShortStock([]); return; }
    const t = window.setTimeout(() => {
      const lines = items.map((i) => ({ product_id: i.product.id,
                                        quantity: i.quantity }));
      api.post<typeof expiryNeeded>("/api/dispensing/expiry-needed", { lines })
        .then(setExpiryNeeded).catch(() => setExpiryNeeded([]));
      // Separately, so neither question can take the other down. A shelf
      // figure that will not load must not stop a dispensing - the server
      // still checks it, and this is here to say it sooner, not to be the
      // only one who knows.
      api.post<typeof shortStock>("/api/dispensing/stock-check", { lines })
        .then(setShortStock).catch(() => setShortStock([]));
    }, 250);
    return () => window.clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [stockKey]);
  /** The first line still needing a date from its pack, or a date already past. */
  const expiryProblem = (): string => {
    const today = localIsoDate();
    const past = expiryNeeded.find((l) => packExpiry[l.product_id] && packExpiry[l.product_id] < today);
    if (past) return `The pack of ${past.name} has expired. Take another from the shelf.`;
    const missing = expiryNeeded.find((l) => !packExpiry[l.product_id]);
    if (missing) return `Enter the expiry printed on the pack of ${missing.name}.`;
    return "";
  };
  useEffect(() => {
    // `groups` is an object keyed by group name, each holding a list of
    // settings — not a list of groups with a `settings` field, which is what I
    // assumed first and what made this read `undefined` and quietly decide no
    // initials were needed. Written against the shape the endpoint actually
    // returns, and tolerant of either, because a wrong guess here fails silently
    // and shows up as a 400 the dispenser cannot act on.
    api.get<{ groups: Record<string, { key: string; value: unknown }[]> }>("/api/settings")
      .then((d) => {
        const groups = d.groups ?? {};
        const all = Array.isArray(groups)
          ? (groups as any[]).flatMap((g) => g?.settings ?? g ?? [])
          : Object.values(groups).flat();
        const rule = all.find((x: any) => x?.key === "dispensing.require_pharmacist_initial");
        setInitialAlwaysRequired(rule?.value === true || rule?.value === "true");
        // Read the same way the server reads it: anything it does not
        // recognise is "never", so the screen never demands what the server
        // would not.
        const counsel = String(all.find((x: any) => x?.key === "dispensing.require_counselling")?.value
                               ?? "never").trim().toLowerCase();
        setCounselRule(counsel === "always" || counsel === "controlled" ? counsel : "never");
        const scanRule = all.find((x: any) => x?.key === "dispensing.require_scan_check")?.value;
        setRequireScan(scanRule === true || scanRule === "true");
        // Whether a sale sent to the till takes the dispenser with it. A
        // pharmacy with a cashier says stay; one person doing both says go.
        const after = String(all.find((x: any) => x?.key === "dispensing.after_till")?.value
                             ?? "stay").trim().toLowerCase();
        setGoToTill(after === "go");
      })
      .catch(() => undefined);   // the server enforces it regardless
  }, []);

  const needsInitials =
    initialAlwaysRequired ||
    items.some((i) => policyFor(i.product.schedule)?.requires_witness);
  /** Whether this script cannot go without a counselling record. Decided from
   *  the lines, like the compliance record, not from the tab. */
  const counsellingRequired =
    counselRule === "always" || (counselRule === "controlled" && needsCompliance);
  /** And whether a counter supply cannot go without one either.
   *
   *  Two rules, and the strictest wins. `counsellingRequired` is the
   *  pharmacy's own setting; `counsellingWanted` is the jurisdiction pack
   *  speaking about one of these medicines, and the server REFUSES a counter
   *  sale of such a pack without it. That refusal used to be answered by a
   *  tick on the consultation card. It is answered by the points now, which
   *  is the same answer with the content in it. */
  // `asAScript`, because this gate exists to satisfy the COUNTER endpoint's
  // own rule, and a dispensing that goes down the script path never meets it.
  const counsellingDemanded =
    counsellingRequired || (!asAScript && counsellingWanted);
  const counsellingMissing = counsellingDemanded && counselPoints.length === 0;
  const unscannedLines = requireScan ? items.filter((i) => !scanChecks[i.product.id]).length : 0;
  const scanMissing = unscannedLines > 0;

  const navigate = useNavigate();
  const [showKeys, setShowKeys] = useState(false);
  /** Somebody at the counter who is not on file yet. */
  const [newPatient, setNewPatient] = useState(false);
  /** Somebody on file whose details have just changed at the counter. */
  const [editPatient, setEditPatient] = useState(false);
  /** This patient as that form's fields.
   *
   *  Held steady rather than rebuilt each render: the form resets itself when
   *  `initial` changes, and a fresh object every render is a change every
   *  render, which wipes whatever is being typed as it is typed. */
  const patientDraft = useMemo(
    () => (patient ? draftOf(patient) : EMPTY_DRAFT), [patient]);
  // A medicine the catalogue has never heard of, added without leaving the
  // script. Holds the draft rather than a boolean so that a refusal can hand
  // the typing back instead of losing it.
  const [newMedicine, setNewMedicine] = useState<MedicineDraft | null>(null);
  /** Making something up at the counter, to go on this script. */
  const [mixing, setMixing] = useState(false);
  /** A prescriber nobody has written down yet.
   *
   *  A script arrives from a doctor who is not on file and the search said
   *  "no prescriber on file matches" and stopped there — with no way to add one
   *  from any screen in the system. The dispensing could not go on at all, so
   *  the pharmacy either picked the wrong prescriber or turned the patient
   *  away. Captured here, beside the search that failed. */
  const [newDoctor, setNewDoctor] = useState<null | {
    name: string; practice_number: string; ahfoz_number: string; phone: string }>(null);
  /** The new-patient form's fields, where a photograph is offering them.
   *
   *  A PHOTOGRAPH NEVER CREATES A PATIENT BY ITSELF. It fills the form in and
   *  somebody presses save, so the duplicate check behind `POST /api/patients`
   *  still runs and still answers 409 naming whoever is already on file. This
   *  register has 172 near-miss names in it; a camera allowed to add people
   *  unattended is how it would get more. */
  const [shotDraft, setShotDraft] = useState<Partial<PatientDraft> | null>(null);
  /** The patient the funder's answer is being turned into, once it exists.
   *
   *  The record is created in the background the moment a name is tapped -
   *  that is deliberate and predates this. What is new is that the form is
   *  OPEN while it happens, so the save at the end of it must update that
   *  record rather than make a second one. `PatientForm` branches on
   *  `editing`, so handing it this the moment the server answers turns the
   *  same open dialog from an Add into a Save, with nothing the counter
   *  typed disturbed - its reset watches `open` and `initial`, not this. */
  const [cardMade, setCardMade] = useState<Patient | null>(null);
  /** Whether that form is on screen, readable from a callback made earlier.
   *
   *  `onAdded` runs inside the `.then()` of a request fired BEFORE the form
   *  was opened, so the `newPatient` it closes over is the value from that
   *  render - always false, however long the dialog has been up. Reading
   *  state that has moved since the closure was made is what a ref is for,
   *  and getting it wrong here would choose the patient out from under
   *  somebody halfway through typing their allergies. */
  const newPatientNow = useRef(false);
  useEffect(() => { newPatientNow.current = newPatient; }, [newPatient]);
  /** The capture whose reading has been put onto this console.
   *
   *  THE OFFER USED TO BE DERIVED FROM WHETHER THE CONSOLE HAD ANYTHING ON
   *  IT, and the reading is what puts things on it. So the moment a capture
   *  landed on an empty console - the ordinary case, every time - the strip
   *  decided the console was busy and offered to put the reading on a script
   *  it had just filled, under a sentence saying a script had been
   *  photographed while another one was open. Both were false, and both were
   *  there from the first build; the sentence only made it obvious.
   *
   *  Held as an id rather than a flag so a SECOND photograph is offered
   *  properly: a new capture has a different id, so it is unanswered again
   *  without anything having to remember to reset this. */
  const [shotTaken, setShotTaken] = useState<number | null>(null);
  const [altering, setAltering] = useState(false);
  /** THE SCRIPT THIS CONSOLE IS CORRECTING, if it is correcting one.
   *
   *  Set when a script is opened through Alter, and that is the whole of the
   *  difference: the console holds the same lines either way, but a
   *  correction is a second look at an issue that has already happened, not
   *  a fresh issue of a script.
   *
   *  `altering` above is the dialog being open. This outlives it - the dialog
   *  closes the moment the console is filled, and the correction is only
   *  beginning at that point. */
  const [correctingRx, setCorrectingRx] = useState<number | null>(null);
  /** Pricing a basket for somebody deciding, rather than dispensing it.
   *
   *  A quote is the same capture with nothing committed: no stock moves, no
   *  claim is raised, no register entry is written. Pharmacies are asked for
   *  one several times a day, "what would this cost me", and the only way to
   *  answer was to capture the script and not press the button, which leaves a
   *  draft behind for somebody else to wonder about. */
  const [quoting, setQuoting] = useState(false);

  /* WHAT WAS BEING CAPTURED WHEN SOMEBODY WALKED AWAY.
   *
   *  Leaving this screen mid-script unmounted it and took the capture with it,
   *  and leaving it mid-script is normal: a stock lookup, a price, a patient's
   *  history, the telephone. It is kept rather than prompted for — the reasons
   *  are in hooks/scriptDraft.ts, with what is deliberately not kept (the
   *  compliance ticks and the initials, which are somebody's statement that
   *  they checked something, not typing).
   *
   *  `draftReady` is the ordering, and it is load-bearing. Both effects run in
   *  the same pass on mount; without it the saving one would run with the
   *  empty script of first render and wipe the very draft the other was about
   *  to restore. It gates saving until the restore has been through a render,
   *  so the first thing saved is what came back. */
  const [draftReady, setDraftReady] = useState(false);
  useEffect(() => {
    if (draftReady || !session.me) return;
    const kept = readScriptDraft<DraftItem>(session.me.id);
    if (kept) {
      setItems(kept.items);
      if (kept.patient) setPatient(kept.patient as Patient);
      setDoctorId(kept.doctorId);
      setQuoting(kept.quoting);
      const who = kept.patient
        ? ` for ${(kept.patient as Patient).first_name} ${(kept.patient as Patient).last_name}`
        : "";
      toast.ok(`Picked up where you left off: ${kept.items.length} `
               + `line${kept.items.length === 1 ? "" : "s"}${who}. Escape clears it.`);
    }
    setDraftReady(true);
  }, [draftReady, session.me, toast]);

  useEffect(() => {
    if (!draftReady || !session.me) return;
    writeScriptDraft<DraftItem>({
      userId: session.me.id, patient, doctorId, quoting, items,
    });
  }, [draftReady, session.me, patient, doctorId, quoting, items]);

  /** THE ONE WAY A HELD ROLL COULD GO QUIET, said out loud.
   *
   *  Nothing prints at Finish any more, so the only thing standing between
   *  a bag and its sticker is the result on screen - and three different
   *  controls take that result away: New script, and the Clear on each of
   *  the two result panels. All three ask this first.
   *
   *  THE HOLD ITSELF IS NOT CLEARED. The print menu's Re-print dispensing
   *  label still produces them from `lastRxId`, and clearing it here would
   *  be this screen deciding, on the dispenser's behalf, that the box went
   *  out bare.
   */
  function sayIfLabelsWait() {
    if (heldLabelRx === null) return;
    toast.warn("The labels for the last script have not printed. "
               + "Print menu, Re-print dispensing label.");
  }

  /** Start again, cleanly. */
  function newScript() {
    // THE WORKING AREA GOES BACK TO THE SCRIPT.
    //
    // The console has one working area and lends it to whatever is being
    // done - a typed label, the claim it just made, or the lines themselves.
    // What it did not do was take it back: pressing New script with a label
    // on the table cleared the script underneath and left the label sitting
    // where the lines belong, so the screen had answered a different
    // question from the one just asked and there was no obvious way back.
    //
    // Asking for a job releases the one before it. Nothing to decide and
    // nothing to close first.
    setTyping(false);
    // AND THE OFFER IN THE CORNER GOES WITH THE PATIENT WHO HAS LEFT.
    //
    // Asked for: "the toast should also disappear when they press New
    // script." It is right, and for a sharper reason than tidiness - the
    // chip offers to reverse a bag and to walk to a till, and both of those
    // are about the person who has just been served. Starting the next
    // script is the dispenser saying they are finished with that one, so an
    // offer still sitting there belongs to nobody on the screen and the next
    // press of it is a reversal somebody did not mean.
    //
    // `lastSaleId` as well as the one on screen: the result can have been
    // stepped away from - a label printed, a claim looked at - while the
    // chip it raised is still standing.
    if (doneSale?.id) doing.retire(bagName(doneSale.id));
    if (lastSaleId) doing.retire(bagName(lastSaleId));
    setLastSaleId(null);
    sayIfLabelsWait();
    clearScriptDraft();
    setItems([]); setPatient(null); setPatientQ(""); setDoneSale(null);
    setCapture(null);
    // THE PHOTOGRAPH BELONGS TO THE SCRIPT IT WAS READ ONTO. Left behind, the
    // next dispensing would file the previous patient's prescription against
    // it and send that to their funder. The strip's own "Start a new script"
    // clears here and takes the reading again straight afterwards, which is
    // why takeTheShot puts the strip back up itself.
    setShot(null); setShotTaken(null); setShotDone([]);
    // The prescriber belongs to the script, so it goes with it. It was left
    // behind here, which never showed while every fresh visit to the screen
    // started blank: now that a part-typed script comes back, pressing New
    // script left the previous doctor attached to a script that no longer
    // exists — a prescriber nobody chose, on the next patient's supply.
    setDoctorId(""); setDoctorQ("");
    // AND THE PRINT, WHICH BELONGED TO THE SCRIPT THAT HAS GONE. Left here,
    // the next patient's claim carries the last one's fingerprint and the row
    // reads as already answered, so nobody is asked for a new one. See
    // `theClaimEventIsOver`.
    theClaimEventIsOver();
    setFromRx(null); setCorrectingRx(null); setQuoting(false); aiCheck.reset();
    setFinishing(null); setChecking(null); setEditing(null); setLineChecks({}); setLaneOpen(null);
    setPrintPick({});
    setIdVerified(false); setScriptSighted(false); setPrescriberVerified(false);
    setInitials(myInitials); setIdNumber(""); setComplianceNotes("");
    setCounselPoints([]); setCounselNotes(""); setScanChecks({}); setPackExpiry({});
    // A new script is a new number: whatever was dispensed while this screen
    // was open has taken one since it last asked.
    refreshNextNumber();
    window.scrollTo({ top: 0, behavior: "smooth" });
    // AND THE CURSOR GOES BACK TO THE START OF THE WORK. Without this the
    // focus is left on the New script button that was just pressed, so the
    // counter is asked to click into the patient box before they can type -
    // on every script. See `startTheCursor`.
    startTheCursor();
  }

  /** THE SAME TABLE, ASKING THE OTHER QUESTION.
   *
   *  "why do you clear the whole dispensing console when i click the quote
   *  button, sometimes i want to use the medicine in the table for the quote".
   *
   *  New quote clears, because that is what New means, and it stays. What was
   *  missing is the other half: six medicines are already on the table and the
   *  patient asks what it would come to. Every one of them had to be typed
   *  again to answer, and the answer is the same basket read differently -
   *  a quote is this screen with nothing committed.
   *
   *  It goes both ways deliberately. A quote the patient accepts at the
   *  counter is a script, and making them wait while it is retyped is the same
   *  loss in the other direction.
   *
   *  NOTHING ABOUT THE LINES CHANGES. No price is re-fetched, no override is
   *  dropped, no patient is cleared - the flag decides what the screen offers
   *  to do with the basket, and the basket is not its business.
   */
  function flipQuoting() {
    setQuoting((was) => {
      // A script takes its number when it is dispensed, and the one shown was
      // read when this screen loaded. Coming back from a quote it may have
      // been taken by another counter in the meantime.
      if (was) refreshNextNumber();
      return !was;
    });
  }

  /** THE SAME MEDICINES, ON A SCRIPT OF THEIR OWN.
   *
   *  Asked for from the counter in these words: "take all the items and
   *  capture again but with a new rx number, because i'm tired of starting
   *  again when my capture fails with just one code". A funder that does not
   *  recognise one code refuses the whole claim, so six good dispensings came
   *  back refused for the seventh's sake and had to be typed in again by hand.
   *
   *  NOT RECAPTURE, WHICH ALREADY EXISTS AND IS A DIFFERENT ACT. Recapture
   *  puts THIS dispensing back to the funder - the same medicines, the same
   *  quantities, the same day - which is exactly the shape a funder reads as a
   *  duplicate, and BonVie said so on CLM261100020. This builds a fresh script
   *  instead: new number, new sale, so the one bad code can be corrected first
   *  and the claim goes as the new dispensing it honestly is.
   *
   *  The patient stays. The `?like=` copier clears them deliberately, because
   *  it exists to copy somebody else's script onto this counter; here the
   *  patient is the whole point, and asking for them again would be the busy
   *  work this button exists to remove.
   */
  async function dispenseTheseAgain() {
    // EITHER RESULT, BECAUSE BOTH OF THEM OFFER THE BUTTON.
    //
    // This read the script id off `capture`, which is the CLAIM result - and
    // `HandedOver`, the result for a dispensing paid in cash, by card, by
    // mobile money or on an account, is drawn only when there is no capture
    // at all. So "Put these on a new script" was dead on every dispensing
    // that was not a medical aid claim: it warned about a claim the dispenser
    // had not raised and did nothing. `doneRxId` is the same script, named by
    // the other result.
    const rxId = capture?.prescription_id || doneRxId;
    if (!rxId) {
      toast.warn("That result has no script behind it to copy from.");
      return;
    }
    try {
      const rx = await api.get<any>(`/api/prescriptions/${rxId}`);
      const copied = (rx.items ?? [])
        .filter((i: any) => !i.not_dispensed && i.product)
        .map((i: any) => ({
          product: i.product,
          quantity: i.quantity ?? 1,
          dosage_instructions: i.dosage_instructions ?? "",
          repeats_allowed: i.repeats_allowed ?? 0,
          repeat_interval_days: i.repeat_interval_days ?? 30,
          auto_refill: !!i.auto_refill,
          icd10_code: i.icd10_code || DEFAULT_DIAGNOSIS,
          // DELIBERATELY NO item_id. Those lines belong to the script that has
          // already been dispensed. Carrying it would have the new script
          // claim to be dispensing the old one's items, and the worklist would
          // come down twice for one supply.
        }));
      if (!copied.length) {
        toast.warn("There is nothing on that script to put on a new one.");
        return;
      }
      // THE PRICES SOMEBODY SET BY HAND, which is what this button was asked
      // for. The medicines, quantities, directions and diagnoses came across
      // and the prices did not, so a script repriced at the counter came back
      // at the shelf price and the dispenser found out from the total. They
      // are not simply carried: a price is real only behind a code, so they
      // go up for ONE authorisation below, exactly as a pasted block does.
      // `handSetPrices` is shared with every other door onto this console,
      // because this was the only one that had it.
      const byHand = handSetPrices(rx);
      // The patient only needs fetching where this result was opened without
      // one on screen - from the claims list rather than straight off a
      // dispensing. Where they are already here, they are already right.
      // Taken from the script rather than from the capture, because the cash
      // result has no capture to take it from.
      if (!patient && rx.patient_id) {
        try {
          setPatient(await api.get<Patient>(`/api/patients/${rx.patient_id}`));
          setPatientQ("");
        } catch {
          // Not fatal: the basket is the hard part and the name can be
          // retyped. Saying nothing would be worse than a script with no
          // patient on it, which the screen already refuses to dispense.
          toast.warn("The medicines came across; choose who it is for.");
        }
      }
      setCapture(null); setCapturePaper(false);
      setDoneSale(null); setDoneRxId(null);
      setCapDropped([]); setFromRx(null); setCorrectingRx(null); setQuoting(false);
      // The checks and any hold belonged to the script that has gone. Line
      // checks are keyed by position, so carrying them would hang the old
      // first line's clinical check on the new first line - a tick nobody
      // earned, on a supply nobody has looked at yet. The compliance
      // affirmations are already clear: finishing a dispensing resets them,
      // and a new supply is entitled to be sighted and counselled again.
      setLineChecks({}); setHold(null);
      aiCheck.reset();
      setItems(copied);
      if (rx.doctor_id) setDoctorId(rx.doctor_id);
      refreshNextNumber();
      toast.ok(`${copied.length} medicine${copied.length === 1 ? "" : "s"} on a `
               + "new script. Correct what the funder refused, then dispense.");
      window.scrollTo({ top: 0, behavior: "smooth" });
      if (byHand.length) {
        await authoriseThePastedPrices(byHand, "Put back from a copied script");
      }
    } catch (e) {
      toast.error(errorText(e, "Those medicines could not be copied."));
    }
  }
  /** The queued script this screen was opened from, if any.
   *
   *  Without it, picking a line off the worklist loaded only the patient and
   *  the dispenser re-typed the medicine, which created a *second*
   *  prescription and dispensed that one. The queued line was never touched,
   *  so the worklist could not go down however many people you served. It is
   *  cleared the moment the basket stops matching the script, because at that
   *  point what is on screen is no longer the thing that was queued. */
  /** `patientId` IS WHOSE SCRIPT THIS IS, AND IT IS WHY THIS SHAPE EXISTS.
   *
   *  A script belongs to one patient. The link to it used to carry only an id
   *  and a number, so nothing on this screen could tell that the script it was
   *  holding and the patient it was serving had come apart - and they came
   *  apart on the ordinary path: `choosePatient` set a new patient and left the
   *  previous patient's script attached.
   *
   *  What that produced on 18 November 2026 was "Dispensing RX261100057 for
   *  Tasariroona Makasi", where RX261100057 is ncube mtokozisi's script. The
   *  dispensing was stopped only because the two had no product in common and
   *  the line filter below found nothing to select. Had they shared one line -
   *  a paracetamol, the commonest thing in the shop - the supply, the sale and
   *  the claim would all have gone out against the wrong person's record, with
   *  the right person's name on the label.
   *
   *  So the patient travels with the link, the effect below releases the link
   *  when they stop matching, and `dispenseTheScript` refuses outright on a
   *  mismatch. Three places, because the cost of missing it is a wrong
   *  dispensing. */
  const [fromRx, setFromRx] = useState<
    { id: number; number: string; draft?: boolean; date?: string;
      patientId?: number } | null>(null);

  /** The open hold on the script on screen, if somebody put it down.
   *
   *  CareXpress To-Be blueprint §8. A script waiting on a prescriber's call used
   *  to look exactly like one waiting to be dispensed. Held, it says why on the
   *  bar, the button will not go, and the worklist marks it — and the server
   *  refuses it regardless of what this screen believes. */
  const [hold, setHold] = useState<HoldSummary | null>(null);
  /** Work the counter started and need not stand and watch. */
  const doing = useDoing();
  /** Scripts whose cancellation is still in flight: off the rail already,
   *  because the decision was made when the reason was typed. */
  const [cancelling, setCancelling] = useState<number[]>([]);
  /** The script on screen, readable from inside work that outlives this render. */
  const fromRxRef = useRef<{ id: number; number: string } | null>(null);
  useEffect(() => { fromRxRef.current = fromRx; }, [fromRx]);
  /** The camera, for a counter with no scanner on it. */
  const [cameraOpen, setCameraOpen] = useState(false);
  /** A pack the catalogue does not know yet, waiting to be told what it is. */
  const [unknownCode, setUnknownCode] = useState("");
  /** Whether a sale sent to the till should take this screen with it. */
  const [goToTill, setGoToTill] = useState(false);
  const goToTillRef = useRef(false);
  useEffect(() => { goToTillRef.current = goToTill; }, [goToTill]);
  /** Whether the dispenser has moved on to somebody else while work is in
   *  flight. Work that lands afterwards must not take their screen. */
  const itemsRef = useRef<DraftItem[]>([]);
  const patientRef = useRef<Patient | null>(null);
  useEffect(() => { itemsRef.current = items; }, [items]);
  useEffect(() => { patientRef.current = patient; }, [patient]);
  /** Whether the screen is still on the patient a finished dispensing was for.
   *
   *  THE GUARD THAT WAS NEVER TRUE. Three things wait on "has the dispenser
   *  moved on" - the outcome bar, the funder's own sentence on it, and the
   *  walk to the till - and all three asked for an EMPTY screen: no items AND
   *  no patient. A dispensing clears the items and deliberately KEEPS the
   *  patient, so that the next script for the same person can be typed without
   *  finding them again. So from the moment that became true, `!patientRef`
   *  was false every single time a dispensing landed: the bar never appeared,
   *  the refusal sentence on it was unreachable, and "send to till" raised the
   *  invoice and stayed put.
   *
   *  What the guard means is "this screen has not been given to somebody
   *  else", which is the question it now asks. */
  const screenStillOn = (who: Patient | null | undefined) =>
    !itemsRef.current.length
    && (!patientRef.current || patientRef.current.id === who?.id);
  const [holdReasons, setHoldReasons] = useState<{ code: string; label: string }[]>([]);
  const [holding, setHolding] = useState(false);
  /** Whether the hold could not be read at all, which is different from there
   *  being none and had been sharing a null with it. */
  const [holdUnknown, setHoldUnknown] = useState(false);
  const [holdReason, setHoldReason] = useState("");
  const [holdNote, setHoldNote] = useState("");
  const loadHold = useCallback((rxId: number | null) => {
    if (!rxId) { setHold(null); return; }
    api.get<HoldSummary[]>(`/api/prescriptions/${rxId}/holds`)
      .then((all) => { setHold(all.find((h) => h.open) ?? null); setHoldUnknown(false); })
      /* A HOLD THAT COULD NOT BE READ IS NOT THE ABSENCE OF A HOLD.
       *
       * This set it to null, which is exactly what a script with no hold looks
       * like: the banner does not appear and the script dispenses. A hold is
       * placed to stop a script being dispensed, so the one thing a failure
       * here must not do is make a held script look free to go. */
      .catch(() => { setHold(null); setHoldUnknown(true); });
  }, []);
  useEffect(() => {
    loadHold(fromRx && !fromRx.draft ? fromRx.id : null);
  }, [fromRx?.id, fromRx?.draft, loadHold]);

  /** A SCRIPT BELONGS TO A PATIENT, SO CHANGING THE PATIENT RELEASES IT.
   *
   *  One guard rather than a line added to each of the eleven places that set
   *  a patient, because the one that was missing it - `choosePatient`, the
   *  ordinary way a patient is taken - is the one that caused a near-miss
   *  dispensing against the wrong person's script. Written per-call-site it
   *  would be missing again the next time somebody adds a twelfth.
   *
   *  Silent on purpose. The dispenser chose a different patient; the script
   *  they had open belonged to the previous one and is simply no longer what
   *  is on screen. There is nothing for them to decide and nothing they did
   *  wrong, so a toast here would be noise at the counter. What the screen
   *  shows after this is a blank Rx number, which is the truth.
   *
   *  A link with no `patientId` is left alone: it predates this field within
   *  one render in the undo path, and clearing a script on a guess is its own
   *  way of losing work. */
  useEffect(() => {
    if (fromRx?.patientId && patient && fromRx.patientId !== patient.id) {
      setFromRx(null); setCorrectingRx(null);
    }
  }, [patient?.id, fromRx?.patientId]);
  /** Releasing a hold is a decision about why it was placed.
   *
   *  Asked of the resolved rule, not of the role. A role comparison in the
   *  browser cannot see a ceiling, an hour window, a branch scope or a denial
   *  that beats a grant, and the way it fails is a button that works until
   *  somebody is granted something by name. */
  const mayReleaseHold = session.can("script.manage");

  /** Taking a script that never went out off the worklist
   *  (backend/app/services/script_cancel.py). A saved, undispensed script had
   *  no way off the queue — including the copies refused dispensings left
   *  behind — so it sat there looking like a patient waiting. */
  /** The script the Cancel dialog is about — the one open on screen, or one
   *  picked from the worklist without opening it. */
  const [cancelTarget, setCancelTarget] = useState<
    { id: number; number: string; patient?: string; product?: string; lines?: number } | null>(null);
  function openCancel(target: NonNullable<typeof cancelTarget>) {
    // A reason the server refused comes back with the script it was typed for:
    // "already dispensed in part" is an answer about the script, not about the
    // wording, and nobody should retype a sentence to read the same refusal.
    setCancelReason(refused.current?.id === target.id ? refused.current.reason : "");
    setCancelTarget(target);
  }
  /** The last cancellation the server would not take. */
  const refused = useRef<{ id: number; reason: string } | null>(null);
  const [cancelReason, setCancelReason] = useState("");
  /** A scanner is a keyboard that types very fast and presses Enter, and the
   *  dispenser is holding a pack in one hand. Reading it anywhere on the screen
   *  means they do not have to click into the medicine box first — and the
   *  detector puts back whatever the burst typed into whichever field the caret
   *  happened to be in. Off while a dialog owns the keyboard: a code typed into
   *  a cancellation reason is not a pack being checked. */
  // One subscription, both scanners. The workstation owns the counter
  // scanner and the borrowed phone; this screen says what it is called and
  // when it is ready, and takes whatever arrives from either.
  useScanFeed(
    "Dispensing",
    (code, _format, source) => { setProductQ(""); void scanPack(code, source); },
    finishing === null && !cameraOpen && !cancelTarget && !holding
      && !mixing && !newPatient && !altering,
  );


  const mayCancelScript = session.can("script.manage");

  /** Cancel a script, without standing there while it happens.
   *
   *  The dialog closes on the keystroke and the row goes at once, because the
   *  decision was made when the reason was typed. The work carries on in the
   *  tray, and if the server refuses — "already dispensed in part", which is an
   *  answer to act on with Alter script — the row comes back and the reason is
   *  handed back with it, so it can be re-opened rather than retyped.
   */
  function cancelScript() {
    if (!cancelTarget || cancelReason.trim().length < 3) return;
    const { id, number } = cancelTarget;
    const reason = cancelReason.trim();
    const wasOnScreen = fromRx?.id === id;
    // Kept so a refusal can put it back the way it was opened.
    const patientId = patient?.id ?? null;
    const schedule = Math.max(0, ...items.map((i) => i.product.schedule || 0));

    setCancelTarget(null);
    setCancelReason("");
    setCancelling((live) => [...live, id]);
    if (wasOnScreen) newScript();

    doing.run({
      label: `Cancelling ${number}`,
      said: `${number} is cancelled and off the worklist.`,
      run: () => api.post(`/api/prescriptions/${id}/cancel`, { reason }),
      done: () => {
        setCancelling((live) => live.filter((x) => x !== id));
        setWorklistNonce((n) => n + 1);
      },
      undo: () => {
        // Back on the rail, with what was typed, ready to be looked at again —
        // and back on the screen if that is where it was, because a refusal
        // ("already dispensed in part; use Alter script") is answered on the
        // script itself and cannot be answered from an empty screen.
        setCancelling((live) => live.filter((x) => x !== id));
        setWorklistNonce((n) => n + 1);
        refused.current = { id, reason };
        if (wasOnScreen && !itemsRef.current.length && !patientRef.current) {
          void openQueued({ patient_id: patientId, prescription_id: id, schedule });
        }
      },
    });
  }

  /** Write down the balance this dispensing could not supply.
   *
   *  THE COMMON CASE THE COMMON CASE WAS NOT WIRED TO.
   *
   *  `NewToFollow` says in its own docstring that a to-follow raised by a
   *  dispensing that came up short is "the common case and already handled".
   *  It was not handled anywhere: the string "to-follow" does not appear in
   *  this file. The dispenser saw "Only 12 in stock", handed over twelve, and
   *  carried the other eighteen in their head to a paper list.
   *
   *  It asks for nothing because it needs nothing. The medicine, the patient
   *  and the shortfall are all on the screen already, and a dialogue that made
   *  somebody search for a product they are looking at is the friction that
   *  stops it being used at the one moment it is worth using.
   *
   *  No promised date. A date is the best part of a to-follow and it is also
   *  a guess at a counter with somebody waiting: the To follows screen is
   *  where a date is set, once the order is placed and there is something
   *  honest to promise.
   */
  async function promiseTheRest(line: any, onHand: number) {
    const short = (line.quantity || 0) - onHand;
    if (short <= 0) return;
    try {
      await api.post("/api/to-follows", {
        product_id: line.product.id,
        quantity: short,
        patient_id: patient?.id ?? null,
        notes: `Short on dispensing. ${onHand} of ${line.quantity} supplied.`,
      });
      toast.ok(`${short} ${line.product.name} owed${patient ? ` to ${patient.first_name}` : ""}. `
               + "It is on the To follows list.");
    } catch (e) {
      toast.error(errorText(e, "That promise could not be written down."));
    }
  }

  async function openHoldDialog() {
    if (holdReasons.length === 0) {
      try {
        setHoldReasons(await api.get<{ code: string; label: string }[]>("/api/prescriptions/holds/reasons"));
      } catch (e) {
        toast.error(errorText(e, "Could not load hold reasons"));
        return;
      }
    }
    setHoldReason("");
    setHoldNote("");
    setHolding(true);
  }

  function placeHold() {
    if (!fromRx || !holdReason) return;
    const script = fromRx;
    const code = holdReason;
    const note = holdNote.trim();
    const before = hold;
    // Held on screen straight away: the decision is made, and the label the
    // server gives it back is the one this shows a moment later.
    const label = (holdReasons.find((r) => r.code === code)?.label) || code;
    setHold({ reason: label, placed_by: "", placed_at: new Date().toISOString() } as HoldSummary);
    setHolding(false);

    doing.run({
      label: `Holding ${script.number}`,
      said: `${script.number} is on hold: ${label.toLowerCase()}.`,
      run: () => api.post<HoldSummary>(`/api/prescriptions/${script.id}/holds`,
                                       { reason_code: code, note }),
      done: (placed: HoldSummary) => {
        if (fromRxRef.current?.id === script.id) setHold(placed);
        setWorklistNonce((n) => n + 1);
      },
      undo: () => {
        if (fromRxRef.current?.id === script.id) setHold(before);
        setWorklistNonce((n) => n + 1);
      },
    });
  }

  /** A pack scanned into the medicine box.
   *
   *  On a saved script it is a check: a pack on the script ticks its line; a
   *  pack that is not is refused out loud, because that is precisely the error
   *  the check exists to catch. While capturing a new script it is the quicker
   *  way to find the medicine, and the line starts out checked — it is that
   *  pack. An expired GS1 pack is refused either way. */
  async function scanPack(code: string, source?: string) {
    try {
      const res = await api.post<any>("/api/scan", {
        code, context: "dispense", source,
        prescription_id: fromRx && !fromRx.draft ? fromRx.id : null,
      });
      // A NUMBER THE CAMERA GUESSED AT, AT A DISPENSING BENCH.
      //
      // The phone already made the person holding the pack agree to the
      // digits. This is the second look, and it is a different one: not "are
      // these the right digits" but "is this the right medicine". The
      // server decides that a dispensing context needs it; this screen only
      // has to ask.
      if (res.confirm?.needed && res.confirm.level === "name" && res.product) {
        const sure = await askConfirm({
          title: "Is this the pack in your hand?",
          body: `${res.product.name} ${res.product.strength || ""}`.trim()
                + ". " + res.confirm.why,
          confirmLabel: "Yes, that is the pack",
          destructive: !res.confirm.verified,
        });
        if (!sure) return;
      }
      // A SCRIPT, NOT A PACK.
      //
      // The label this pharmacy printed carries a Code 128 of the script
      // number along its bottom edge. Scanning one used to say "nothing is
      // stocked under that code", because every scan resolved to a product.
      // Now it opens the script, which is what somebody holding a printed
      // label and looking at a worklist of four Moyos actually wants.
      if (res.kind === "prescription" && res.prescription) {
        const rx = res.prescription;
        if (!rx.may_dispense) {
          // Said and stopped. The refusal is the whole value of the scan:
          // learning at the counter that this was cancelled or already
          // dispensed is the point, and opening it anyway would invite
          // somebody to hand it over.
          toast.error(rx.refuse || rx.says || `${rx.rx_number} cannot be dispensed.`);
          return;
        }
        if (!rx.patient_id) {
          toast.warn(`${rx.rx_number} has no patient`);
          return;
        }
        await openQueued({ patient_id: rx.patient_id,
                           prescription_id: rx.id,
                           schedule: rx.schedule ?? 0 });
        toast.ok(`${rx.rx_number} for ${rx.patient}.`);
        return;
      }
      if (!res.found) {
        // Two thirds of this catalogue arrived with no barcode at all, so an
        // unrecognised pack is the ordinary case rather than an error. The
        // dispenser is holding it and knows what it is; asking is quicker than
        // a search, and the answer is kept for everybody.
        setUnknownCode(code);
        return;
      }
      if (res.expired) {
        toast.error(res.warnings.find((w: string) => w.includes("expired")) || "That pack has expired.");
        return;
      }
      // A GS1 pack carries its own expiry. Where the stock has none recorded,
      // the scan answers the question Finish would otherwise ask.
      if (res.expiry_date && expiryNeeded.some((l) => l.product_id === res.product.id)) {
        setPackExpiry((cur) => ({ ...cur, [res.product.id]: res.expiry_date }));
      }
      const line = items.find((i) => i.product.id === res.product.id);
      if (line) {
        setScanChecks((cur) => ({ ...cur, [res.product.id]: code }));
        toast.ok(`${lineName(line.product)}. The pack matches the script.`);
        return;
      }
      if (fromRx && !fromRx.draft) {
        toast.error(`${res.product.name} is not on this script`);
        return;
      }
      // NO LANE CHECK. A scanned medicine goes on the script if this person
      // may dispense it, and that is the server's answer, asked of the
      // permission matrix when the search offered it and asked again when the
      // script is dispensed. This used to refuse a controlled pack for being
      // scanned on the wrong tab and send the dispenser to another one, which
      // cleared the basket they had just built.
      // NO SECOND REQUEST. `/api/scan` answers with the product in the
      // same shape the medicine search does, which is the shape this
      // basket already takes - so the line goes on from what the scan
      // already returned.
      //
      // It used to fetch `/api/products/{id}` here, which is the product
      // RECORD PAGE's endpoint: every batch, forty stock movements, and
      // two aggregate sums over every dispensing and sale of that line.
      // To add one row to a basket, behind a second round trip, and a
      // round trip to the hosted API costs about 300ms before it does
      // anything. Half a second of a dispenser's time per pack, and the
      // slower half of it was running a report nobody read.
      addItem(res.product);
      setScanChecks((cur) => ({ ...cur, [res.product.id]: code }));
    } catch (e) {
      toast.error(errorText(e, "That scan could not be read."));
    }
  }

  // A line taken off takes its scan with it, so a medicine removed and typed
  // back on does not come back already checked.
  useEffect(() => {
    setScanChecks((cur) => {
      const onScreen = new Set(items.map((i) => i.product.id));
      const kept = Object.fromEntries(Object.entries(cur).filter(([pid]) => onScreen.has(Number(pid))));
      return Object.keys(kept).length === Object.keys(cur).length ? cur : kept;
    });
  }, [items]);

  async function releaseHold() {
    if (!hold || !fromRx) return;
    try {
      await api.post(`/api/prescriptions/holds/${hold.id}/clear`, { note: "" });
      setHold(null);
      setWorklistNonce((n) => n + 1);
      toast.ok(`${fromRx.number} is released and can be dispensed.`);
    } catch (e) {
      toast.error(errorText(e, "That hold could not be released."));
    }
  }
  const [coverage, setCoverage] = useState<CoverageReport | null>(null);

  /** The number this script will be given, shown before it is given.
   *
   *  The screen used to say "New script · numbered on dispensing", which is
   *  true and useless: the number is what everything else in the building is
   *  filed under, and the dispenser could not see it until the medicine had
   *  gone out. It is read here on open, and again after each dispensing, so
   *  coming back to the screen shows the next one.
   *
   *  A prediction, not a reservation — see the endpoint for why nothing is
   *  held. Two tills are told the same number and the first to dispense takes
   *  it, so the line beneath says the number is taken on dispensing rather
   *  than claiming this script already owns it. If the read fails the header
   *  falls back to the words it used to show; a number nobody can reach is
   *  not worth an error on a screen that is otherwise working. */
  const [nextNumber, setNextNumber] = useState<string | null>(null);
  const refreshNextNumber = useCallback(() => {
    api.get<{ number: string }>("/api/prescriptions/next-number")
      .then((d) => setNextNumber(d.number || null))
      .catch(() => setNextNumber(null));
  }, []);
  useEffect(() => { refreshNextNumber(); }, [refreshNextNumber]);
  // A blocking counter message stops the dispense. The server enforces this
  // too; the button is disabled so the pharmacist is not invited to try.
  const [blocked, setBlocked] = useState(false);
  /** Whether the scheme check could not be reached, as opposed to finding
   *  nothing to say. */
  const [coverageUnknown, setCoverageUnknown] = useState(false);

  // Check the scheme's formulary while the script is being built, not at claim
  // time — by then the medicine has left the shelf and the patient has gone.
  useEffect(() => {
    if (!patient?.medical_aid_id || items.length === 0) { setCoverage(null); return; }
    const t = setTimeout(() => {
      api.post<CoverageReport>("/api/claiming/coverage", {
        medical_aid_id: patient.medical_aid_id,
        items: items.map((i) => ({ product_id: i.product.id, quantity: i.quantity })),
      }).then((r) => { setCoverage(r); setCoverageUnknown(false); })
        /* Same shape as the hold above: null is what "the scheme covers
         * everything" looks like on this screen, so a formulary check that
         * never ran rendered as a clean one. The whole reason it runs here,
         * per the comment above, is that at claim time the medicine has left
         * the shelf and the patient has gone. */
        .catch(() => { setCoverage(null); setCoverageUnknown(true); });
    }, 350);
    return () => clearTimeout(t);
  }, [patient?.medical_aid_id, items.map((i) => `${i.product.id}:${i.quantity}`).join(",")]);

  const coverageFor = (productId: number) =>
    coverage?.lines.find((l) => l.product_id === productId) ?? null;

  /** Swap a line for a covered alternative on the same molecule. */
  function substitute(idx: number, productId: number) {
    fetchProduct(productId).then((detail) => {
      setItems((current) => current.map((it, i) =>
        (i === idx ? { ...it, product: detail } : it)));
    }).catch((e) => toast.error(errorText(e)));
  }
  // Declared below; read lazily so the binding always sees the current value.
  const complianceReadyRef = () =>
    !blocked &&
    // Initials gate every route when the setting demands them.
    (!needsInitials || initials.trim() !== "") &&
    (!needsCompliance || (items.length > 0 && complianceDone)) &&
    !counsellingMissing && !hold && !scanMissing;

  // One declaration drives the bindings, the bottom bar and the help overlay,
  // so a shortcut can never exist without being documented.
  // The numbers are the incumbent's, not ours.
  //
  // Three of these already existed under different keys — the interaction check
  // was on F6, repeats due on F8, the queue on F9 — chosen against nothing in
  // particular. Where their number and ours disagree, theirs wins: the whole
  // value of a function key is that the hand goes there without the person
  // deciding to, and a hand that has pressed F6 for authorisations for fifteen
  // years will press F6 for authorisations here.
  //
  // Nothing is lost by the two that give up a key. The interaction check is a
  // button on the screen and runs itself as the basket changes; the queue is
  // the panel occupying the right-hand third of the screen at all times.
  /* The dose check, on the rows rather than in a panel.
   *
   *  It reads the directions on each line and says when a daily dose is over a
   *  maximum, or when the directions could not be read at all — the second
   *  being the common case and the useful one, because a line nobody can parse
   *  is a line nobody has checked.
   *
   *  The name is rebuilt exactly as the server builds it, because that is the
   *  string the finding comes back under. */
  const doseScreen = useDoseScreen(
    patient?.id ?? null,
    items.map((i) => ({
      product_id: i.product.id,
      name: `${i.product.name} ${i.product.strength || ""}`.trim(),
      instructions: i.dosage_instructions,
      quantity: i.quantity,
    })),
  );

  // The dose check holds the dispense on a dose over a maximum. The panel used
  // to tell the page so; with the panel gone `ixMajor` stayed at 0 whatever the
  // directions said, and the gate was open without anybody deciding it should be.
  useEffect(() => { setIxMajor(doseScreen.major); }, [doseScreen.major]);

  /** Counter messages, fetched once: counted on the bar, listed in Finish. */
  const counter = useCounterMessages({
    patientId: patient?.id,
    productIds: items.map((i) => i.product.id),
    medicalAidId: patient?.medical_aid_id,
    prescriptionId: fromRx?.id ?? null,
    onBlockingChange: setBlocked,
  });

  /** The question a line check answers: this patient, these lines, these
   *  directions. Any change makes every previous answer stale. */
  const basketSig = `${patient?.id ?? 0}|` + items
    .map((i) => `${i.product.id}=${i.quantity}=${i.dosage_instructions}`).join("|");

  /** Check one line: dose, and interactions with the rest and with history. */
  function runLineCheck(it: DraftItem) {
    const id = it.product.id;
    const sig = basketSig;
    setLineChecks((m) => ({ ...m, [id]: { sig, status: "loading" } }));
    api.post<Screen>("/api/dispensing/interaction-screen", {
      patient_id: patient?.id ?? null,
      product_ids: items.map((i) => i.product.id),
      lines: items.map((i) => ({
        product_id: i.product.id, instructions: i.dosage_instructions, quantity: i.quantity,
      })),
    })
      // Dropped if this line was checked again meanwhile: an answer arriving
      // late must not overwrite the answer to the newer question.
      .then((screen) => setLineChecks((m) => (m[id]?.sig === sig
        ? { ...m, [id]: { sig, status: "ready", screen } } : m)))
      .catch((e) => setLineChecks((m) => (m[id]?.sig === sig
        ? { ...m, [id]: { sig, status: "ready", error: errorText(e) } } : m)));
  }

  function lineState(it: DraftItem) {
    const c = lineChecks[it.product.id];
    if (!c || c.sig !== basketSig) return "idle" as const;
    if (c.status === "loading") return "loading" as const;
    if (c.error) return "error" as const;
    const f = findingsFor(c.screen, lineName(it.product));
    return f.major ? "major" as const : f.any ? "minor" as const : "clean" as const;
  }

  /** The shield: first press checks, a press on a finished check opens it. */
  function onCheckIcon(it: DraftItem) {
    const c = lineChecks[it.product.id];
    if (c && c.sig === basketSig) {
      if (c.status === "ready") setChecking(it.product.id);
      return;
    }
    runLineCheck(it);
  }

  /** Change the ingredients one line is billed to the funder as.
   *
   *  All four helpers go through here so there is one place that writes the
   *  list, and so `fromShot` is cleared the same way every other edit clears
   *  it: deciding how a line is billed is somebody looking at the line.
   */
  function setParts(idx: number,
                    next: NonNullable<DraftItem["components"]>) {
    setItems((was) => was.map((x, i) => (
      i === idx ? { ...x, components: next, fromShot: false } : x)));
  }

  function addPart(idx: number, product: Product) {
    const line = items[idx];
    const already = line?.components ?? [];
    if (product.id === line?.product.id) {
      toast.warn("A medicine cannot be one of its own ingredients.");
      return;
    }
    if (already.some((c) => c.product_id === product.id)) {
      toast.warn(`${product.name} is already on this line.`);
      return;
    }
    setParts(idx, [...already, {
      product_id: product.id,
      name: `${product.name} ${product.strength ?? ""}`.trim(),
      // THE LINE'S OWN QUANTITY, which is right for a combination tablet:
      // thirty tablets is thirty of each ingredient. A dispenser splitting a
      // pack differently can say so, and most never need to.
      quantity: line?.quantity ?? 0,
      // THE INGREDIENT'S OWN SHELF PRICE AS THE STARTING PROPORTION. It is
      // the only figure the system has that bears any relation to how the
      // line should divide, and it is a proportion rather than a price - the
      // server scales whatever is here onto what the funder would have been
      // asked for the whole medicine, so two ingredients priced at 12 and 24
      // split a 33.33 line as 11.11 and 22.22 rather than billing 36.
      amount: Number(product.unit_price ?? 0) || 0,
    }]);
    setAddingPart(false);
  }

  function dropPart(idx: number, at: number) {
    setParts(idx, (items[idx]?.components ?? []).filter((_, i) => i !== at));
  }

  function editPart(idx: number, at: number,
                    field: "quantity" | "amount", value: number) {
    setParts(idx, (items[idx]?.components ?? []).map((c, i) => (
      i === at ? { ...c, [field]: value } : c)));
  }

  function removeLine(idx: number) {
    const id = items[idx]?.product.id;
    setItems(items.filter((_, i) => i !== idx));
    setEditing(null); setChecking(null);
    setOpenItem((o) => Math.max(0, Math.min(o, items.length - 2)));
    if (id !== undefined) {
      setLineChecks((m) => { const next = { ...m }; delete next[id]; return next; });
    }
  }

  /** Anything the first stage of Finish would show. */
  function needsSettling() {
    return (counter.data?.count ?? 0) > 0 || doseScreen.major > 0 || expiryNeeded.length > 0
      || !!(coverage && (!coverage.all_claimable || coverage.authorisation_required));
  }

  /** Why Proceed is held, or "". Only what has to be acknowledged holds it;
   *  advisories are read, not signed. */
  function settleBlocks() {
    const n = counter.outstanding.length;
    if (n > 0) return `Acknowledge the ${n === 1 ? "blocking warning" : `${n} blocking warnings`} to continue.`;
    if (doseScreen.major > 0 && !ixAcknowledged) return "Confirm the dose over the maximum to continue.";
    const expiry = expiryProblem();
    if (expiry) return expiry;
    return "";
  }

  /** Whether a document prints on dispense: the pharmacist's choice for this
   *  script, else what the script itself calls for. */
  /** What prints unless somebody says otherwise, decided by what is happening.
   *
   *  Each of these follows the money rather than a setting: if the customer is
   *  paying here they get a receipt, if a funder is being billed there is a
   *  claim copy, if a driver is taking it there is a delivery label. A tile
   *  somebody has to remember to press every single time is a tile that is
   *  forgotten on the one sale it mattered for.
   */
  function printDefault(kind: roll.DocKind) {
    // A COUNTER SALE HAS NO SCRIPT, SO IT HAS NO DISPENSING LABEL.
    //
    // The label is built from a prescription — its number, its prescriber, its
    // repeats — and a basket with nothing in it that needs a prescription
    // never becomes one. The tile was on anyway, and the button underneath it
    // read "Dispense 1 item, and print 1" and printed nothing at all. A
    // promise on a button is worse than a missing feature: nobody checks the
    // roll for a sticker they were told was coming.
    //
    // `asAScript`, because a dispensing with a prescriber and a claim on it IS
    // a script and does have a label, whatever schedule the catalogue holds
    // for the medicine.
    if (kind === "label") return asAScript;
    // No receipt, because no money is taken here any more. A receipt is the
    // document that follows a payment, and the payment now happens at the till,
    // which prints its own. Printing one here would hand the patient a receipt
    // for money they have not yet paid, and then the till would hand them
    // another for the same bag.
    if (kind === "receipt") return false;
    // A CLAIM COPY FOLLOWS THE CLAIM, NOT THE CARD IN THE PATIENT'S WALLET.
    //
    // `split.covered` is true for anybody with a membership number on file,
    // whatever is being done today. So a member paying cash - "Not said",
    // "Cash", any of them - still had the claim tile lit, and the button
    // underneath promised to print a copy of a claim nobody was raising. The
    // picker above it had already said so, one control away.
    // OFF, AND IT IS THE PHARMACIST WHO DECIDES WHEN IT PRINTS.
    //
    // This returned `claiming`, so a copy went to the claim printer the
    // moment any claim was raised - which on a pad-fed machine is a form off
    // the roll per script, whether or not anybody wanted one yet. Reported
    // from the counter:
    //
    //     "the claim form in the claim form machine is auto-printing after
    //     dispense, i think it should wait until the pharmacist clicks the
    //     print button"
    //
    // Same reasoning the receipt and the barcode above already follow: a
    // document that costs stationery prints when somebody asks for it. The
    // tile is still there and still tickable before Finish, and the Claim
    // form and Claim copy buttons on the finished script are unchanged - so
    // nothing has been taken away except the printing nobody asked for.
    if (kind === "claim") return false;
    if (kind === "delivery") return payHow === "delivery";
    // OFF, by the pharmacy's own decision (24 Sept 2026), settled twice.
    //
    // It was turned ON that morning, on the reading that "the barcode should
    // print by default" meant this tile. It did not: the dispensing label
    // already carries the script barcode along its bottom, so what that
    // actually produced was two stickers for every item, the second one
    // carrying nothing the first did not.
    //
    // The barcode is on the label. This tile is the extra sticker for the pack
    // that needs the number somewhere else as well, which is a pack at a time
    // rather than every pack, so it is a tick rather than a default.
    if (kind === "barcode") return false;
    return false;
  }
  function willPrint(kind: roll.DocKind) {
    return printPick[kind] ?? printDefault(kind);
  }

  function proceedToPay() {
    if (settleBlocks()) return;
    setSettledFor(basketSig);
    setFinishStage("pay");
  }

  // ---- setting a price by hand -------------------------------------------

  /** Change what this line charges, per unit, on somebody's code.
   *
   *  Catalogue prices come off a supplier file and they are wrong often enough
   *  that a dispenser has to be able to change one — a margin loaded wrong on
   *  import, a figure that wants rounding to something a person can hand over
   *  notes for. Refusing outright does not stop it: it moves it to a calculator
   *  and a handwritten slip, where nothing is recorded at all.
   *
   *  So it is allowed and it costs a code, in the line editor and on the table
   *  alike. One rule in both places, because the same act with two different
   *  rules is the kind of thing people work out how to route around.
   *
   *  The price on the screen only moves once the code is accepted. An optimistic
   *  figure would be the one thing on this page it is wrong to show early: money
   *  the patient has been quoted and nobody approved.
   */
  async function setLinePrice(idx: number, asked: PriceAsked): Promise<boolean> {
    const it = items[idx];
    if (!it) return false;
    const { each, keep, reason } = asked;
    const shelf = perUnit(it.product);
    const before = lineEach(it);
    if (!Number.isFinite(each) || each < 0) {
      toast.warn("A price has to be a number, and not a negative one.");
      return false;
    }
    // Nothing typed, or typed back to what it already was. Not an error and not
    // worth a password — a dispenser who tabs through the field has not asked
    // for anything.
    //
    // COMPARED ON THE LINE, NOT ON THE UNIT, AND THAT IS THE WHOLE POINT.
    //
    // This read `Math.abs(each - before) < 0.005`: half a cent PER UNIT. The
    // counter does not type a unit price, they type what the line comes to,
    // and the cell shows two decimals of it. On a 30-tablet line half a cent
    // a unit is FIFTEEN CENTS on the line, so every change smaller than that
    // was thrown away - silently, because this returns false and says
    // nothing. $2.88 typed up to $3.00 is four thousandths of a cent a
    // tablet, and it vanished. So did $2.91 to $3.00. Both were reported as
    // "the system will not let us change the price", in every branch, on
    // every drug where the pack is big enough - which is most of them.
    //
    // Half a cent ON THE LINE is what the two-decimal cell can actually
    // express, and it is the same test `commitTypedAmount` already makes
    // before calling this. A quantity of 1 behaves exactly as before.
    const perLine = Math.max(1, it.quantity || 1);
    if (Math.abs(each - before) * perLine < 0.005) return false;

    setAuthorisingPrice(it.product.id);
    try {
      const said = await guarded<{ id: number; now: number; below_cost?: boolean;
                                   note?: string; approved_by?: string;
                                   kept?: boolean; shelf_price?: number;
                                   margin_percent?: number }>(
        "script.price_set",
        (token) => api.post("/api/price-override", {
          product_id: it.product.id, now: Number(each.toFixed(4)), was: shelf,
          quantity: it.quantity, reason, keep,
        }, token),
        `${lineName(it.product)} · ${money(before)} → ${money(each)} each`,
      );
      if (said === CANCELLED) return false;
      // A script waiting on the worklist is dispensed as itself — this screen
      // fetches it rather than re-creating it — so the price has to reach the
      // line that already exists. Without this it was quoted on screen and the
      // till charged the shelf price, which is the worst way for it to fail.
      if (it.item_id && fromRxRef.current?.id) {
        await api.post(
          `/api/prescriptions/${fromRxRef.current.id}/items/${it.item_id}/price`,
          { price_override_id: said.id });
      }
      setItems((list) => list.map((x, j) => {
        if (j !== idx) return x;
        // Kept for good, the catalogue itself now says this, so the line has no
        // override at all — it is simply priced from the shelf like every other.
        // Leaving one behind would make the row read "set by hand" for ever on
        // a price that is now perfectly ordinary.
        if (said.kept && said.shelf_price !== undefined) {
          return { ...x, price: undefined, priceOverrideId: undefined,
                   product: { ...x.product, unit_price: said.shelf_price } };
        }
        return { ...x, price: said.now, priceOverrideId: said.id };
      }));
      toast.ok(
        said.kept
          ? `${it.product.name} is now ${money(said.now)} each on every script`
            + (said.approved_by ? `, changed by ${said.approved_by}.` : ".")
          : `${it.product.name} now ${money(said.now)} each on this script`
            + (said.approved_by ? `, approved by ${said.approved_by}.` : "."),
      );
      if (said.below_cost && said.note) toast.warn(said.note);
      return true;
    } catch (e) {
      toast.error(errorText(e, "That price could not be authorised."));
      return false;
    } finally {
      setAuthorisingPrice(null);
    }
  }

  /** Charge a figure for the whole script, and move the lines to make it so.
   *
   *  WHY THE TOTAL IS NOT STORED AS A TOTAL.
   *
   *  There is nowhere for it to live. A script is its lines: the till charges
   *  per line, the claim is built per line, the margin is read per line, and
   *  the dispensing record is per line. A gross kept beside all that would be
   *  a second opinion about the same money, and the first screen to read the
   *  lines instead would quietly disagree with the figure the patient was
   *  quoted. The dialog's own bill panel was built to avoid exactly that.
   *
   *  So the typed figure is spread over the lines in proportion to what each
   *  already is, and written as ordinary price overrides - the same endpoint,
   *  the same authorisation, the same audit row as changing one price by
   *  hand. Afterwards every figure on the screen is arithmetic on the lines
   *  again, and the total is true because the lines make it true.
   *
   *  THE LAST LINE TAKES THE ROUNDING. Four decimal places per unit still
   *  leaves a penny unaccounted for on three lines out of ten, and a script
   *  that says 15.00 and adds up to 14.99 is the fault this exists to
   *  prevent. The remainder lands on the largest line, where it is smallest
   *  as a proportion of what that line charges.
   *
   *  ONE AUTHORISATION, ONE REQUEST, NOT ONE PER LINE.
   *
   *  It was one `guarded` call around a LOOP of `/api/price-override` posts,
   *  all carrying the same token - and a step-up grant is spent once. The
   *  first line's override was written, the grant was gone, the second post
   *  came back 403 "that authorisation has already been used", and the whole
   *  closure threw: a script of two or more lines could not have its total
   *  set AT ALL, and it failed having already repriced the first line. A
   *  total half spread is worse than a total refused, because the figure on
   *  the screen is nobody's decision.
   *
   *  `/api/price-overrides` takes the whole spread and writes a row per line
   *  under the one grant, so the arithmetic either lands or does not.
   */
  async function setScriptGross(target: number): Promise<boolean> {
    const now = pricing?.totals?.gross ?? 0;
    if (!items.length) return false;
    if (!Number.isFinite(target) || target < 0) {
      toast.warn("A total has to be a number, and not a negative one.");
      return false;
    }
    if (now <= 0.005) {
      // Nothing to spread it over in proportion to. Said rather than
      // silently dividing it equally, which would be this software choosing
      // what each medicine costs.
      toast.warn("These lines have no price to work from yet, so a total "
                 + "cannot be spread over them. Set the prices on the lines.");
      return false;
    }
    if (Math.abs(target - now) < 0.005) return false;

    // What each line must charge for the total to be true, including which
    // line takes the rounding. In `spreadTotal.ts` rather than here, because
    // it is the arithmetic the money depends on and a guard has to be able to
    // run it without a browser.
    const wanted = spreadOverLines(
      items.map((it) => ({ each: lineEach(it), quantity: it.quantity })), target);
    if (!wanted) {
      toast.warn("These lines have no price to work from yet, so a total "
                 + "cannot be spread over them. Set the prices on the lines.");
      return false;
    }

    setAuthorisingPrice(items[0].product.id);
    try {
      const said = await guarded<{
        lines: { product_id: number; id: number; now: number }[];
        refused: { product_id: number; why: string }[];
      }>(
        "script.price_set",
        (token) => api.post("/api/price-overrides", {
          lines: items.map((it, i) => ({
            product_id: it.product.id,
            now: Number(wanted[i].each.toFixed(4)),
            was: perUnit(it.product),
            quantity: it.quantity,
          })),
          reason: `Script total set to ${money(target)}`,
        }, token),
        `This script · ${money(now)} → ${money(target)}`,
      );
      if (said === CANCELLED) return false;
      // A LINE THE SERVER WOULD NOT PRICE LEAVES THE TOTAL UNTRUE, so it is
      // said rather than left to be read off the figure. Nothing is rolled
      // back: the rows that were written are authorised and real, and the
      // dispenser can see which line is still at the shelf price.
      const byProduct = new Map((said.lines ?? [])
        .map((r) => [r.product_id, r] as const));
      for (const no of said.refused ?? []) {
        const which = items.find((it) => it.product.id === no.product_id);
        toast.warn(`${which ? lineName(which.product) : "One line"}: ${no.why}`);
      }

      // The script on the worklist is the one being dispensed, so each line's
      // authorised price has to reach the line that already exists - exactly
      // as one price set by hand does.
      if (fromRxRef.current?.id) {
        for (const it of items) {
          const got = byProduct.get(it.product.id);
          if (!it.item_id || !got) continue;
          await api.post(
            `/api/prescriptions/${fromRxRef.current.id}/items/${it.item_id}/price`,
            { price_override_id: got.id });
        }
      }
      setItems((list) => list.map((x) => {
        const got = byProduct.get(x.product.id);
        return got ? { ...x, price: got.now, priceOverrideId: got.id } : x;
      }));
      if (!byProduct.size) return false;
      toast.ok(`This script is now ${money(target)}, spread over `
               + `${byProduct.size} line${byProduct.size === 1 ? "" : "s"}.`);
      return true;
    } catch (e) {
      toast.error(errorText(e, "That total could not be authorised."));
      return false;
    } finally {
      setAuthorisingPrice(null);
    }
  }

  /** Set what the scheme is asked for on this line, on somebody's code.
   *
   *  It moves one number. The line still costs what it costs; the scheme is
   *  asked for less and the patient covers the difference, so the script totals
   *  the same and the shortfall moves. A field that quietly reduced the price
   *  would be a discount nobody approved wearing a claim's name.
   *
   *  Like the price beside it, the figure is never sent with the script: what
   *  is quoted is the id of a row written when the code was accepted.
   */
  /** Put one line on the medical aid, or take it off and send it to the till.
   *
   *  THE WHOLE OF THE MIXED SCRIPT, AND IT NEEDS NO SERVER CALL.
   *
   *  Unlike a price or a claim amount, this is not money and nobody has to
   *  authorise it: it is a billing route, the dispenser owns it, and the next
   *  thing that happens either way is that the strip and the claim estimate
   *  re-price the basket - both of which read `pricedItems`, so the figures
   *  move on their own as soon as this does. The decision reaches the server
   *  once, with the dispensing, as `not_on_aid`.
   *
   *  Deliberately not written to the script line as it is ticked. A script is
   *  dispensed from this console in one act, and a POST per tick would be a
   *  round trip for a decision that is not final until the button is pressed -
   *  and would leave a half-answered split on the row if somebody closed the
   *  dialog. `PrescriptionItem.no_claim` is set by the dispensing itself.
   */
  function setLineOnAid(idx: number, onAid: boolean) {
    setItems((was) => was.map((line, i) => (
      i === idx ? { ...line, no_claim: !onAid } : line)));
  }

  async function setLineClaim(idx: number, amount: number): Promise<boolean> {
    const it = items[idx];
    if (!it) return false;
    const line = marginFor(it.product.id);
    const before = Number(line?.claim ?? 0);
    if (!Number.isFinite(amount) || amount < 0) {
      toast.warn("The scheme's share must be a positive number");
      return false;
    }
    if (Math.abs(amount - before) < 0.005) return false;

    setAuthorisingClaim(it.product.id);
    try {
      const said = await guarded<{ id: number; now: number; approved_by?: string }>(
        "script.claim_set",
        (token) => api.post("/api/claim-override", {
          product_id: it.product.id, now: Number(amount.toFixed(2)), was: before,
          quantity: it.quantity, reason: "Set at the counter",
        }, token),
        `${lineName(it.product)} · the scheme asked for ${money(before)} → ${money(amount)}`,
      );
      if (said === CANCELLED) return false;
      // A script off the worklist is dispensed as itself, so the figure has to
      // reach the line that already exists — the same gap the price had, and
      // the same consequence: quoted on screen, billed differently.
      if (it.item_id && fromRxRef.current?.id) {
        await api.post(
          `/api/prescriptions/${fromRxRef.current.id}/items/${it.item_id}/claim`,
          { claim_override_id: said.id });
      }
      setItems((list) => list.map((x, j) => (
        j === idx ? { ...x, claim: said.now, claimOverrideId: said.id } : x)));
      toast.ok(`${schemeName} will be asked for ${money(said.now)} on this line`
        + (said.approved_by ? `, approved by ${said.approved_by}.` : ".")
        + " The patient covers the difference.");
      return true;
    } catch (e) {
      toast.error(errorText(e, "That claim amount could not be authorised."));
      return false;
    } finally {
      setAuthorisingClaim(null);
    }
  }

  /** Back to what the cover rule says. Free, for the same reason clearing a
   *  price is: nobody needs approval to bill a scheme what the rule already
   *  says, and an override you cannot undo is one people avoid starting. */
  function clearLineClaim(idx: number) {
    const it = items[idx];
    if (!it || it.claim === undefined) return;
    setItems((list) => list.map((x, j) => (
      j === idx ? { ...x, claim: undefined, claimOverrideId: undefined } : x)));
    toast.ok(`${it.product.name}: back to ${schemeName} cover`);
  }

  /** Put the line back on the catalogue's price. Free — nobody needs approval
   *  to charge what the shelf says, and an override you cannot undo without a
   *  manager is one people avoid starting. */
  function clearLinePrice(idx: number) {
    const it = items[idx];
    if (!it || it.price === undefined) return;
    setItems((list) => list.map((x, j) => (
      j === idx ? { ...x, price: undefined, priceOverrideId: undefined } : x)));
    toast.ok(`${it.product.name}: shelf price, ${money(perUnit(it.product))}`);
  }

  // ---- editing in the table ---------------------------------------------
  // THE WHOLE LINE IS IN THE TABLE, AND TAB WALKS IT.
  //
  // Repeats and duration used to live only in the dialog, which is why the
  // dialog opened itself on every medicine added. They are a number each; a
  // cell holds a number. So they are columns, and the dialog is a thing you
  // open when you want it rather than a thing that happens to you.
  //
  // Diagnosis is deliberately NOT in this order. It is the one piece of line
  // metadata that is not a number or a sentence - it is a search against a
  // reference nobody has memorised - so it opens a floated picker instead of
  // an input the width of its column, and Tab from Directions goes to
  // Repeats. Auto-refill is not here either: it is a yes or a no, and it
  // takes one click rather than an edit mode.
  const CELL_ORDER = ["medicine", "qty", "sig", "repeats", "days", "money"] as const;
  type CellCol = (typeof CELL_ORDER)[number];

  /** How many repeats this line's schedule permits. Six where no policy says
   *  otherwise, and a hard zero on the schedules that forbid them. */
  function maxRepeatsFor(it: DraftItem): number {
    const pol = policyFor(it.product.schedule || 0);
    return pol && pol.max_repeats >= 0 ? pol.max_repeats : 6;
  }

  /** Put a cell's value inside its own bounds as the edit closes.
   *
   *  Every cell that takes a number needs this, and each one used to do it in
   *  its own `if` in two different functions. A quantity of nothing is one. A
   *  repeat count past what the schedule permits is the schedule's figure, and
   *  dropping it to nothing takes auto-refill with it, because preparing a
   *  repeat that does not exist is not a thing the shop can agree to. A supply
   *  that lasts no days is thirty.
   */
  function tidyCell(idx: number, col: CellCol) {
    const it = items[idx];
    if (!it) return;
    if (col === "qty" && !(it.quantity >= 1)) updateItem(idx, { quantity: 1 });
    if (col === "repeats") {
      const want = Math.min(maxRepeatsFor(it),
                            Math.max(0, Math.floor(Number(it.repeats_allowed) || 0)));
      if (want !== it.repeats_allowed || (want === 0 && it.auto_refill)) {
        updateItem(idx, { repeats_allowed: want,
                          auto_refill: want === 0 ? false : it.auto_refill });
      }
    }
    if (col === "days" && !(it.repeat_interval_days >= 1)) {
      updateItem(idx, { repeat_interval_days: 30 });
    }
  }

  /** Open the diagnosis picker over the cell that was double-clicked. */
  function openDx(e: ReactMouseEvent<HTMLElement>, it: DraftItem, idx: number) {
    e.stopPropagation();
    setTip(null);
    cellEditRef.current = null;
    setCellEdit(null);
    setOpenItem(idx);
    const r = e.currentTarget.getBoundingClientRect();
    // Pulled back from both edges rather than flipped: a panel that sometimes
    // opens upwards and sometimes downwards is one you have to look for. It
    // opens under the cell, and slides up only as far as it must to be whole.
    const wide = 340;
    const tall = 330;
    setDxPop({
      idx, id: it.product.id,
      x: Math.max(8, Math.min(r.left - 8, window.innerWidth - wide - 8)),
      y: Math.max(8, Math.min(r.bottom + 2, window.innerHeight - tall - 8)),
    });
  }

  function editingCell(it: DraftItem, col: CellCol) {
    // `cellEdit?.id === it.product.id` was true when BOTH were undefined -
    // nobody editing anything, and a line whose product arrived without an
    // id - and the next term then read `.col` off null and took the whole
    // console down with it. A line with no id is not being edited.
    if (!cellEdit || it.product.id == null) return false;
    return cellEdit.id === it.product.id && cellEdit.col === col;
  }

  function startCellEdit(it: DraftItem, idx: number, col: CellCol) {
    setTip(null);
    setOpenItem(idx);
    // The amount column is typed as the AMOUNT, not as a price each: rounding a
    // line off to twelve dollars is what people are actually doing, and making
    // them divide by thirty in their head to do it is why they reach for a
    // calculator. Margin and "keep it for good" are the two answers a bare cell
    // cannot hold, and they live behind the pencil.
    if (col === "money") setPriceDraft((lineEach(it) * (it.quantity || 0)).toFixed(2));
    setDxPop(null);
    const next = { id: it.product.id, col,
      orig: col === "qty" ? it.quantity : col === "sig" ? it.dosage_instructions
        : col === "repeats" ? it.repeats_allowed
        : col === "days" ? it.repeat_interval_days
        : col === "money" ? lineEach(it) * (it.quantity || 0) : "" };
    cellEditRef.current = next;
    setCellEdit(next);
  }

  /** Enter, blur, or moving on: keep what was typed. A quantity that is not a
   *  number of at least one goes back to one rather than onto a label. */
  function finishCellEdit(idx: number, col: CellCol) {
    const cur = cellEditRef.current;
    if (!cur || cur.col !== col) return;
    tidyCell(idx, col);
    cellEditRef.current = null;
    setCellEdit(null);
    if (col === "money") return commitTypedAmount(idx);
    return null;
  }

  /** The amount typed into the money cell, turned into a price each and sent
   *  for authorisation. The cell closes first, so the code is asked for over a
   *  table that is still legible rather than behind a cell held open in a way
   *  that reads as the edit having failed. */
  function commitTypedAmount(idx: number) {
    const it = items[idx];
    const amount = Number(priceDraft);
    const qty = Math.max(1, it?.quantity || 1);
    // A FIGURE NOBODY CHANGED IS NOT A PRICE OVERRIDE. The cell opens
    // pre-filled with what the line already comes to, so tabbing through it -
    // or closing it untouched - sent the same number back as an authorised
    // change, which asks for a code and writes an override saying the price
    // was altered. To the cent, because the cell shows two decimals and the
    // stored price often carries more.
    const already = lineEach(it) * (it?.quantity || 0);
    if (it && Number.isFinite(amount) && Math.abs(amount - already) < 0.005) {
      setPriceDraft("");
      return;
    }
    if (it && priceDraft.trim() !== "" && Number.isFinite(amount)) {
      // RETURNED, NOT DROPPED. Setting a price by hand asks for a code,
      // so this is a dialog and a round trip - and whoever called is the
      // only one who knows what should happen after it. Fired with `void`
      // it could not be waited for, which is how Enter on an overridden
      // price came to put the cursor in the medicine box 30ms later and
      // then lose it to the dialog opening on top.
      const work = setLinePrice(idx, { each: amount / qty, keep: false,
                                       reason: "Rounded at the counter" });
      setPriceDraft("");
      return work;
    }
    setPriceDraft("");
    return null;
  }

  /** Double-clicking a money figure on the line editor's rail.
   *
   *  `which` decides what the number means, because the rail shows both and a
   *  box that silently took one or the other would be a box you have to guess
   *  at: Each is a price a unit, Line is what the whole line comes to. They are
   *  the two figures a dispenser actually says out loud, and either can now be
   *  typed where it is shown.
   */
  function startRailEdit(which: "each" | "line" | "claim", value: number,
                         quantity: number) {
    setRailEdit(which);
    setRailDraft((which === "line" ? value * Math.max(1, quantity) : value).toFixed(2));
  }

  /** Keep what was typed on the rail, as a price each, and ask for the code.
   *
   *  Closed before the authorisation is asked for, so the prompt comes up over
   *  a legible editor rather than behind a field held open in a way that reads
   *  as the edit having failed — the same order the table's cells use.
   */
  function commitRailEdit(idx: number, quantity: number) {
    const which = railEdit;
    const typed = Number(railDraft);
    setRailEdit(null);
    setRailDraft("");
    if (which === null || railDraft.trim() === "" || !Number.isFinite(typed)) return;
    if (typed < 0) return;
    const qty = Math.max(1, quantity || 1);
    // Which figure was double-clicked decides what the number means, and the
    // claim is a different act entirely: it moves what the funder is asked for
    // and leaves the price alone.
    if (which === "claim") { void setLineClaim(idx, typed); return; }
    void setLinePrice(idx, {
      each: which === "each" ? typed : typed / qty,
      keep: false,
      reason: "Changed at the counter",
    });
  }

  /** Keep what was typed into the bill's breakdown.
   *
   *  Which figure it is depends on which half is open, and the two mean quite
   *  different things: under Gross it is what the LINE comes to, so it is
   *  divided by the quantity to get a price each; under the scheme it is what
   *  the funder is asked for on that line, which is already a line figure and
   *  is not divided by anything.
   *
   *  Both then go through the ordinary authorised path, which asks for a code,
   *  records who approved it, and — on a script taken off the worklist —
   *  writes the override against the line that already exists. Closed before
   *  the code is asked for, like every other money edit on this screen: a
   *  prompt over a field held open reads as the edit having failed.
   */
  function commitBillEdit(idx: number) {
    const which = billOpen;
    const typed = Number(billDraft);
    const it = items[idx];
    setBillEdit(null);
    setBillDraft("");
    if (!which || which === "aid" || !it || billDraft.trim() === "") return;
    if (!Number.isFinite(typed) || typed < 0) return;
    if (which === "gross") {
      void setLinePrice(idx, { each: typed / Math.max(1, it.quantity || 1),
                               keep: false, reason: "Changed on the bill" });
    } else {
      void setLineClaim(idx, typed);
    }
  }

  /** Escape: put back what was there before the double-click. */
  function cancelCellEdit(idx: number) {
    const cur = cellEditRef.current;
    if (!cur) return;
    cellEditRef.current = null;
    if (cur.col === "qty") updateItem(idx, { quantity: Number(cur.orig) || 1 });
    if (cur.col === "sig") updateItem(idx, { dosage_instructions: String(cur.orig) });
    if (cur.col === "repeats") updateItem(idx, { repeats_allowed: Number(cur.orig) || 0 });
    if (cur.col === "days") updateItem(idx, { repeat_interval_days: Number(cur.orig) || 30 });
    if (cur.col === "money") setPriceDraft("");
    setCellEdit(null);
  }

  function moveCellEdit(it: DraftItem, idx: number, col: CellCol, dir: 1 | -1) {
    tidyCell(idx, col);
    if (col === "money") commitTypedAmount(idx);
    const at = CELL_ORDER.indexOf(col) + dir;
    if (at < 0 || at >= CELL_ORDER.length) {
      cellEditRef.current = null;
      setCellEdit(null);
      return;
    }
    startCellEdit(it, idx, CELL_ORDER[at]);
  }

  /** The cells Enter walks on a line being captured, in reading order.
   *
   *  NOT `CELL_ORDER`, and the difference is the whole reason this list
   *  exists. That order includes the medicine itself, which has already been
   *  chosen by the time any of this runs, and the money, which is not a
   *  capture field at all: typing in it asks for an authorisation code and
   *  records a price override against the line. A chain that walked Enter
   *  into the money cell would raise a code prompt on every line of every
   *  script, simply because somebody pressed Enter four times. Tab still
   *  reaches it, as it always did, because changing a price is a deliberate
   *  act and deserves a deliberate key.
   *
   *  Repeats drop out of the chain on a schedule that forbids them. A cell
   *  that can only hold nought is a stop on the way to nowhere.
   */
  function captureChain(it: DraftItem): CellCol[] {
    // DERIVED FROM `CELL_ORDER`, NOT WRITTEN OUT AGAIN.
    //
    //     "i'm seeing that we are skipping the price field for overide,
    //      after the price thats when we go back to the medicine search"
    //
    // Two orders had drifted apart. `CELL_ORDER` - what TAB walks - ends
    // "days", "money", so the price has always been reachable sideways.
    // This chain - what ENTER walks - was a second list, typed by hand,
    // and "money" was never added to it. So the one key a dispenser holds
    // down to capture a whole script was the only way of moving that could
    // not reach the override.
    //
    // THE SECOND LIST IS THE FAULT, not the missing entry. A column added
    // to the row is now in both walks or neither, and the two can no
    // longer disagree about what a line is made of.
    //
    //   medicine  is not in it because the chain ENDS by going back to the
    //             search box, which is the medicine cell by another name.
    //   repeats   is skipped where the script cannot have any, exactly as
    //             before.
    return CELL_ORDER.filter(
      (col) => col !== "medicine"
        && (col !== "repeats" || maxRepeatsFor(it) > 0));
  }

  /** Enter inside a cell: the next cell, or the next medicine.
   *
   *  The end of a line is the beginning of the next one, so the last cell
   *  hands the cursor back to the medicine box. Which is also what makes the
   *  flow terminate: the box is then empty, and an Enter on an empty medicine
   *  box is what finishes the script. Hold Enter down from the patient field
   *  and the whole capture walks itself, stopping only where something is
   *  genuinely unanswered.
   */
  function enterChain(it: DraftItem, idx: number, col: CellCol) {
    const chain = captureChain(it);
    const at = chain.indexOf(col);
    if (at >= 0 && at < chain.length - 1) {
      tidyCell(idx, col);
      startCellEdit(it, idx, chain[at + 1]);
      return;
    }
    // AFTER THE WORK, NOT AFTER A GUESS AT HOW LONG IT TAKES.
    //
    // This was a 30ms timer. For every column but the price that is fine,
    // because nothing happens that a timer can lose a race to. The price
    // is different: changing it asks for a code, so `finishCellEdit`
    // opens a dialog - and the cursor was put in the medicine box while
    // that dialog was opening on top of it. Reported exactly that way:
    // following the sequence worked, because a price left untouched asks
    // for nothing, and overriding it did not.
    //
    // So the cursor goes back when the line's work is DONE. The frame
    // after, not a guessed number of milliseconds, because the dialog has
    // to have given the focus up first.
    const work = finishCellEdit(idx, col);
    const land = () => requestAnimationFrame(() => document
      .querySelector<HTMLElement>("[data-hk='product']")?.focus());
    if (work) void work.then(land, land);
    else window.setTimeout(land, 30);
  }

  function cellKeys(e: ReactKeyboardEvent<HTMLInputElement>, it: DraftItem, idx: number, col: CellCol) {
    // Handled here and marked used, so the page's Escape (which clears the
    // script when nothing is open) never sees it.
    if (e.key === "Enter") { e.preventDefault(); enterChain(it, idx, col); return; }
    if (e.key === "Escape") { e.preventDefault(); cancelCellEdit(idx); return; }
    if (e.key === "Tab") { e.preventDefault(); moveCellEdit(it, idx, col, e.shiftKey ? -1 : 1); }
  }

  /** A different medicine on the same line, keeping everything else about it.
   *
   *  EXCEPT WHAT WAS SIGNED FOR, WHICH BELONGED TO THE OLD MEDICINE.
   *
   *  A price set by hand and a claim amount set by hand are each backed by a
   *  `PriceOverride` row naming a product, and the server checks that name at
   *  the end: "That price authorisation was given for a different medicine."
   *  Changing the medicine here and keeping the authorisation left the line
   *  carrying a code that had been given for something else, and the refusal
   *  arrived at Finish - after the patient had been served, on a script that
   *  could not be saved, under a Try again that would fail the same way for
   *  ever. Reported from the counter against RANGARIRAI KATAMBETAMBE.
   *
   *  So the authorisation is dropped with the medicine it was for, and - the
   *  part that matters - a new one is ASKED FOR straight away, at the figure
   *  that was already agreed. Approve it and the line carries the same price
   *  on the new medicine; cancel it and the line is at the shelf price, which
   *  is visible in the cell. Neither answer stops the script.
   */
  function swapProduct(idx: number, p: Product) {
    const cur = items[idx];
    if (!cur) return;
    if (items.some((x, j) => j !== idx && x.product.id === p.id)) {
      toast.warn(`${p.name} is already on this script.`);
      return;
    }
    setItems(items.map((x, j) => (j === idx
      ? { ...x, product: p,
          // WHAT THE SCRIPT SAID, kept so the screen can say it is being
          // altered rather than leaving Finish to discover it. Only where the
          // row names a server line, and cleared when the swap puts the
          // original medicine back - that is not an alteration, it is a
          // change of mind that ended where it started.
          alteredFrom: x.item_id
            ? (x.alteredFrom && x.alteredFrom.id === p.id
                 ? undefined
                 : x.alteredFrom
                   ?? { id: cur.product.id, name: cur.product.name })
            : undefined,
          price: undefined, priceOverrideId: undefined,
          claim: undefined, claimOverrideId: undefined }
      : x)));
    // THE PRICE FOLLOWS THE MEDICINE. Nothing is re-authorised here.
    //
    // A swap used to carry the figure agreed for the OLD medicine onto the
    // new one, as an authorisation in its own right. It reads as careful and
    // it is not: a price agreed for one product is a statement about that
    // product, and putting it on another bills a different medicine at a
    // number nobody agreed for it. The dispenser who changed the medicine
    // then had to notice and undo it.
    //
    // Clearing `price` above is the whole behaviour: the line falls back to
    // what the catalogue asks for the medicine that is now on it. Agreeing
    // something different is still one press away, and nothing stops it -
    // that is the dispenser's call, not ours.
    setLineChecks((m) => { const next = { ...m }; delete next[cur.product.id]; return next; });
    cellEditRef.current = null;
    setCellEdit(null);
  }

  /** Say what a cell MEANS, whether or not it fits.
   *
   *  `showTip` answers a different question: it shows the text a column is
   *  cutting off, so it says nothing when the text fits. That is right for the
   *  medicine name, and useless for the columns this screen gained - a cell
   *  reading `0`, `30` or `Z76.9` fits perfectly and still tells nobody
   *  anything. Four characters of column cannot carry "thirty days is how long
   *  this supply lasts"; a tooltip can, and it costs no width.
   *
   *  So: the narrow columns spell themselves out on hover, always, and the
   *  directions do too - a sig reading `1 t tds pc` is a cell that fits and a
   *  sentence nobody can read. The headline is the cell's own value in words
   *  and `sub` is what to do about it, which is where "double-click to edit"
   *  goes, so the gesture is discoverable on the cells that have one.
   */
  function tellTip(e: ReactMouseEvent<HTMLElement>, said: string, sub?: string) {
    if (cellEditRef.current || dxPop) return;
    const r = e.currentTarget.getBoundingClientRect();
    setTip({ text: said, sub, x: r.left, y: r.top, below: r.top < 90 });
  }

  /** Show a cell's full text, only when the cell is actually cutting it off. */
  function showTip(e: ReactMouseEvent<HTMLElement>, full: string, editable: boolean) {
    if (cellEditRef.current) return;
    const shown = e.currentTarget.querySelector<HTMLElement>(".cell-text");
    // A run can be cut as a whole, or one part of it can give way inside it —
    // the ID before the name, in a picked box. Either is text somebody cannot read.
    const cut = (el: Element) =>
      el.scrollWidth > el.clientWidth + 1 || el.scrollHeight > el.clientHeight + 1;
    if (!shown || !(cut(shown) || [...shown.children].some(cut))) { setTip(null); return; }
    const r = e.currentTarget.getBoundingClientRect();
    setTip({ text: full, sub: editable ? "Double-click to edit" : undefined,
             x: r.left, y: r.top, below: r.top < 90 });
  }

  function openFinish(section?: string) {
    if (!patient || items.length === 0) return;
    setEditing(null); setChecking(null); setLaneOpen(null);
    // The warnings first whenever this basket has not been through them, or
    // something in them still has to be acknowledged.
    const settle = needsSettling() && (section === "finish-warnings"
      || settledFor !== basketSig || !!settleBlocks());
    setFinishStage(settle ? "settle" : "pay");
    setFinishing(section ?? "top");
  }

  /** Go to whatever `blockedBecause` names — the field if it is on the page,
   *  the section of Finish if it lives there. Same order of conditions. */
  /** Save the prescriber and put them on this script. */
  async function saveDoctor() {
    if (!newDoctor || !newDoctor.name.trim()) return;
    // CLOSED ON THE PRESS, like every other record on this system.
    //
    // A prescriber is added in the middle of capturing a script, with a
    // patient waiting, and the next thing wanted is the script - not a dialog
    // sitting over it until a round trip finishes. The draft is kept rather
    // than cleared so a failure can hand the typing back instead of asking
    // for a name, a practice number and an AHFoZ number to be found again.
    const draft = newDoctor;
    const saved = await closeThenSave(
      () => setNewDoctor(null),
      () => api.post<Doctor>("/api/doctors", {
        name: draft.name.trim(),
        practice_number: draft.practice_number.trim(),
        ahfoz_number: draft.ahfoz_number.trim(),
        phone: draft.phone.trim(),
      }),
      {
        toast,
        ok: (d) => `${d.name} is on file and on this script.`,
        failed: "That prescriber was not saved and nothing was recorded. "
          + "What was typed is still here.",
        // Only the server issues the id this script has to carry, so the
        // prescriber lands on it when the id does - a moment later. Nothing
        // is guessed in the meantime: a script attributed to a prescriber who
        // does not exist is worse than a script with none.
        after: (d) => {
          setDoctors((current) => [d, ...current]);
          setDoctorId(d.id);
          setDoctorQ("");
        },
      });
    if (!saved) setNewDoctor(draft);
  }

  /** Enter on an empty medicine box: this script is as long as it is going
   *  to be.
   *
   *  It does NOT open Pay and dispense directly. `takeMeThere` is the
   *  screen's own answer to "what is left", and it is the right answer here
   *  too: a script with no prescriber goes to the prescriber, one whose
   *  warnings are unacknowledged goes to the warnings, and one with nothing
   *  outstanding opens the dialog. So the same Enter means "carry on" all the
   *  way through and lands on the one thing that still needs a person.
   *
   *  Guarded on there being a script at all, because `takeMeThere` with an
   *  empty basket sends the cursor straight back to the medicine box, and an
   *  Enter that does nothing visible reads as a key that is not working.
   */
  function endOfTheLine() {
    if (!patient || items.length === 0) return;
    takeMeThere();
  }

  function takeMeThere() {
    const focus = (sel: string) => window.setTimeout(
      () => document.querySelector<HTMLElement>(sel)?.focus(), 30);
    // Held: there is nowhere to take anybody. The bar already says why, and the
    // release is beside it.
    if (hold) return;
    if (!patient) return focus("[data-hk='patient']");
    // A MISSING PRESCRIBER NO LONGER SENDS ANYBODY BACKWARDS once there is a
    // basket to dispense. The lane's own field is still the right place while
    // the script is being written - that is what the `items.length` test is -
    // but at the end of the line the picker is in the dialog, so "Take me
    // there" takes them there rather than to the top of the screen.
    if (doctorId === "" && items.length > 0 && asAScript) {
      return openFinish("finish-prescriber");
    }
    if (doctorId === "") return focus("#step-patient .disp-doctor button, #step-patient .disp-doctor input");
    if (items.length === 0) return focus("[data-hk='product']");
    // The counter's own gate, which the pack sets per medicine. The server
    // refuses the sale without it, so the button has to say so first.
    // The counter's own gate, which the pack sets per medicine, answered in
    // the one place that records what was actually said.
    if (!asAScript && counsellingWanted && !counselPoints.length)
      return openFinish("finish-counselling");
    if (needsCompliance && !complianceDone)
      return openFinish("finish-compliance");
    if (blocked) return openFinish("finish-warnings");
    if (scanMissing) return focus("[data-hk='product']");
    if (needsInitials && !initials.trim()) return focus("#disp-initials");
    if (counsellingMissing) return openFinish("finish-counselling");
    return openFinish(ixMajor > 0 && !ixAcknowledged ? "finish-warnings" : undefined);
  }

  /** The patient saw the shortfall and would rather go elsewhere.
   *
   *  Undoes the whole dispensing: the stock goes back to the batches it was
   *  drawn from, the claim is reversed off the scheme, and the loyalty points
   *  are taken back. Confirmed first and then behind a code, because it is not
   *  reversible in its turn and because the medicine has physically left the
   *  shelf — somebody has to put it back.
   *
   *  Which way a sale reverses is not decided here. There is one way now -
   *  a void - and a second implementation of it would be a second chance
   *  to get it wrong.
   */
  async function reverseTheClaim(sale: Sale) {
    const owed = patientPortion(sale);
    const ok = await askConfirm({
      title: "Reverse this dispensing?",
      body: `${sale.sale_number} comes back: the medicine returns to stock, `
        + `${schemeName} is no longer billed for it, and the `
        + `${money(owed)} the patient was asked for is cancelled. `
        + "They keep nothing and owe nothing.",
      confirmLabel: "Reverse it",
      destructive: true,
    });
    if (!ok) return;
    const said = await guarded<Sale>(
      "sale.void",
      (token) => api.post<Sale>(`/api/pos/sales/${sale.id}/void`, {}, token),
      `Reverse ${sale.sale_number} · ${money(sale.total)}`,
    );
    if (said === CANCELLED) return;
    toast.ok(`${sale.sale_number} reversed. The stock is back and `
      + `${schemeName} is not billed.`);
    // THE OFFER IN THE CORNER IS NOW A LIE. See `Doing.retire`.
    doing.retire(bagName(sale.id));
    setDoneSale(null);
  }

  /** The funder's answer to the claim this dispensing raised.
   *
   *  Asked for by the sale, because the sale is what the console holds: the
   *  claim's own number is the server's business. A dispensing with no claim
   *  on it answers 404 and that is the ordinary case, not a fault - a cash
   *  script and a counter sale both come through here.
   */
  async function loadCapture(saleId: number) {
    try {
      setCapture(await api.get<Capture>(
        `/api/claiming/capture/by-sale/${saleId}`));
    } catch {
      // Nothing was claimed, or the capture could not be read. Either way the
      // done bar below still says what happened to the sale, so this is
      // silent rather than a toast on top of a toast.
      setCapture(null);
    }
  }

  /** Take the claim back, and the dispensing with it.
   *
   *  The reason is required and goes to the funder, onto the claim's trail
   *  and onto the claim row - "reversed" with no reason beside it is the
   *  state a pharmacy argues with a funder from six months later.
   *
   *  On success the script comes BACK to this console, outstanding lines and
   *  all, which is the whole point of reversing here rather than from the
   *  claiming screens: the pharmacist who got the capture wrong is standing
   *  in front of the patient and wants to fix it and send it again.
   */
  /** Send the claim again, as whichever of their transaction types fits.
   *
   *  The server decides between an ordinary claim and their amendment - see
   *  `claim_capture.correct` - because that decision follows from what the
   *  funder is holding and not from which button was pressed. The medicine
   *  stays dispensed either way: a correction to a claim does not take a bag
   *  back off a counter.
   */
  async function sendClaimAgain(taken?: Print | null, anyway = false) {
    if (!capture) return;
    // THE PRINT GOES WITH THE CORRECTION, OR THE SEND IS A WASTED ONE.
    //
    // The one just taken wins over the one in hand: this is called straight
    // from the reader when a recapture asked for a print, and React has not
    // re-rendered yet.
    const signed = taken ?? print;
    if (!signed?.template && signing?.mode === "sign") {
      // Nothing in hand and this funder signs every claim. Ask the reader
      // first rather than spend a send on a refusal somebody then has to
      // read, and come back here the moment the print is taken.
      setRecaptureWants(true);
      setTakingPrint(true);
      return;
    }
    setCorrectingClaim(true);
    try {
      const next = await api.post<{ capture: Capture; mode: string;
                                    said: string }>(
        `/api/claiming/capture/${capture.claim_id}/correct`,
        { drop: capDropped, reason: "", ...(anyway ? { anyway: true } : {}),
          // Sent and then forgotten by both ends, exactly as the dispensing
          // sends it: there is no column for a template anywhere in this
          // product, which is why a correction cannot fetch one and has to
          // be handed it.
          ...(signed?.template ? {
            biometric: {
              template: signed.template,
              format: signed.format ?? "",
              quality: signed.quality ?? null,
              finger: signed.finger ?? "right_index",
              device_id: signed.device_id ?? "",
            },
          } : {}) });
      setCapDropped([]);
      if (next?.capture) setCapture(next.capture);
      toast.ok(next?.said || "Sent again.");
    } catch (err) {
      // A HOLD THE COUNTER MAY OVERRULE IS OFFERED, NOT JUST REPORTED.
      //
      // The repeated-dispensing hold predicts what a funder will do; it
      // does not decide what may be claimed, and a funder that rejected a
      // claim is holding nothing. Reported as a bare error it read as a
      // wall, and the counter went looking for a way round - reversing the
      // rejected claim - which the funder also refuses. So the way through
      // is offered here, where the hold happens.
      //
      // NO NEW CONTROL ON THE SCREEN. There is nothing to tap until a hold
      // arrives, which is almost never; the alternative was a Send anyway
      // button sitting on every capture for the one time in fifty it is
      // the right thing to press.
      const said = errorText(err);
      if (!anyway && said.includes(CAN_SEND_ANYWAY)) {
        const go = await askFor({
          title: "Send this claim anyway?",
          body: said + " Your name goes on the decision.",
          confirmLabel: "Send it anyway",
        });
        if (go.ok) { setCorrectingClaim(false); await sendClaimAgain(signed, true); return; }
        return;
      }
      toast.error(said);
    } finally {
      setCorrectingClaim(false);
    }
  }

  async function reverseCapture() {
    if (!capture) return;
    const answer = await askFor({
      title: `Reverse this claim with ${capture.funder || "the scheme"}?`,
      body: `${capture.sale_number} is withdrawn, the stock goes back, and `
        + "the script returns here to correct and send again.",
      field: "Why it is being reversed",
      suggestions: REVERSAL_REASONS,
      placeholder: "Or type the reason",
      required: true,
      maxLength: 200,
      confirmLabel: "Reverse it",
      destructive: true,
    });
    if (!answer.ok) return;
    /* THE CONSOLE COMES BACK FIRST, AND WITHOUT WAITING FOR THE FUNDER.
     *
     *  A reversal is a round trip to a funder - measured at three seconds
     *  average and seven and a half at worst against their estate - and the
     *  screen used to sit on the claim result for all of it, then jump. The
     *  dispenser's next act is always the same whatever comes back: correct
     *  the script and send it again. So the script is opened immediately and
     *  the answer lands on top of it as a toast.
     *
     *  BOTH WAYS, ON PURPOSE. Asked for directly - "whether the reverse is
     *  success or not". A reversal the funder would not record still leaves a
     *  counter that has decided to re-do this script, and leaving them on a
     *  dead claim result to read a sentence does not change what they are
     *  about to do. What it costs is stated below.
     */
    const going = api.post<{ prescription_id: number | null;
                             sale_number: string; said: string;
                             their_message?: string;
                             funder_name?: string }>(
      `/api/claiming/capture/${capture.claim_id}/reverse`,
      { reason: answer.value });
    // Swallowed here and read again below. Without this an await that is not
    // yet reached counts as unhandled the instant it rejects, and the browser
    // logs it as an uncaught promise while the code that handles it is three
    // lines away.
    going.catch(() => {});
    const wasOn = { patient_id: capture.patient_id,
                    prescription_id: capture.prescription_id };
    doing.retire(bagName(capture.sale_id));
    setCapture(null); setCapturePaper(false);
    setDoneSale(null); setDoneRxId(null);
    // THE LABELS ARE NOT WAITING FOR ANYTHING ANY MORE. The dispensing has
    // been taken back and the lines are about to come up on the console
    // again; a prompt still offering to print stickers for it would be
    // offering stickers for a supply that no longer exists. This is the
    // case the hold was built for and it ends here, quietly - nothing was
    // spent, which is the point.
    setHeldLabelRx(null);
    setWorklistNonce((n) => n + 1);
    if (wasOn.prescription_id && wasOn.patient_id) {
      // Straight back to where the dispenser was before they pressed
      // Dispense: the same script, the same patient, the lines outstanding
      // again. `openQueued` is what the worklist uses, so a reversed script
      // opens exactly the way a queued one does - and it reads the script
      // rather than the dispensings, so it does not depend on the reversal
      // having landed yet.
      await openQueued({ patient_id: wasOn.patient_id,
                         prescription_id: wasOn.prescription_id, schedule: 0 });
    }
    try {
      await going;
      /* FOUR WORDS, BECAUSE THE DISPENSER IS ALREADY TYPING THE CORRECTION.
         This used to carry the sale number and the funder's own sentence
         back - "Transaction processed in test environment" stripped off the
         front, their words quoted where they sent any. Asked to be cut to
         the verdict: the funder's sentence is on the claim's trail either
         way, which is where it is read from six months later, and a toast
         that has to be read is a toast that stops the work it is reporting
         on. `theirSubstance` - which stripped their envelope stamp off the
         front of it - is no longer imported here; it still does that job in
         `MemberStanding`, where a funder's words are the whole point. */
      toast.ok("Reverse Successful");
    } catch {
      // AND THE REFUSAL IS FOUR WORDS TOO, which is what was asked for. It
      // costs the funder's reason, which was the one thing the old long
      // toast was good for. The claim is still on file and still unreversed,
      // so the reason is on its trail rather than lost.
      toast.error("Reverse Unsuccessful");
    }
  }

  /** A lane field has just been satisfied, so go to the next one.
   *
   *  Asked for as "once a certain field has been satisfied, the focus should
   *  automatically move to the next field". The lane reads patient, prescriber,
   *  medicine, and a dispenser filling it in should not have to reach for the
   *  mouse three times to say what one script is.
   *
   *  Deliberately NOT `takeMeThere`, which answers a bigger question and can
   *  open the finish dialog. Picking a prescriber must never open anything: a
   *  dialog that arrives because somebody chose from a list is a dialog they
   *  did not ask for, and this fires on every pick.
   *
   *  Where the next field is already settled its input does not exist — the
   *  picked state renders a name and an X instead — so the query finds nothing
   *  and the fall-through carries on to the medicine. That is the whole of the
   *  skip logic, and it cannot disagree with what is on the screen because it
   *  is reading what is on the screen.
   *
   *  The timeout is for React: the pick sets state, and the field being moved
   *  to may not have rendered yet on the tick the click is handled.
   */
  /** THE CURSOR STARTS WHERE THE WORK STARTS.
   *
   *  The console opened with the focus on the document body, so the first
   *  thing anybody did on this screen was click into the patient field. It
   *  is the first link of the chain and it was missing.
   *
   *  THIS HAS BEEN REPORTED AS BROKEN MORE THAN ONCE WITH THE FIX IN PLACE,
   *  AND BOTH TIMES THE GUARD WAS WHAT BROKE IT. The old test was "is
   *  anything at all focused? then leave it alone", which is right for a
   *  dispenser already typing and wrong for every real way of arriving here.
   *  Measured: click Dispensary in the rail and the focus is on
   *  `A.active.nav-primary`, the link just clicked; press New script and it
   *  is on `BUTTON.btn.secondary`, the button just pressed. Both are "focus",
   *  so both bailed, and the counter was asked to click into the patient box
   *  on every single script.
   *
   *  A LINK IS NOT A FIELD AND A BUTTON IS NOT A FIELD. The only focus worth
   *  protecting is somebody part-way through typing into one of this screen's
   *  own boxes, so that is exactly what is tested.
   *
   *  AND IT READS THE SCREEN, NOT THE STATE, for the reason `laneAdvance`
   *  gives a few lines up: a field already settled renders a name and an X
   *  instead of an input, and a cleared one has not re-rendered on the tick
   *  the click is handled. Walking the lane in order and taking the first
   *  empty box cannot disagree with what the dispenser is looking at. It
   *  retries for about a second because on a cold open the lane is still
   *  inside Suspense when the first tick fires.
   */
  const startTheCursor = useCallback(() => {
    let tries = 0;
    const go = () => {
      tries += 1;
      const live = document.activeElement as HTMLElement | null;
      const midSentence = !!live
        && live.matches("input, textarea, select, [contenteditable='true']")
        && !!live.closest(".sec, .disp-grid, .wl");
      if (midSentence) return;
      for (const hk of ["patient", "doctor", "product"]) {
        const box = document.querySelector<HTMLInputElement>(`[data-hk='${hk}']`);
        if (!box) continue;
        if ((box.value || "").trim()) continue;
        box.focus();
        box.select?.();
        return;
      }
      if (tries < 12) window.setTimeout(go, 80);
    };
    window.setTimeout(go, 60);
  }, []);

  useEffect(() => {
    // A script opened off the worklist arrives with a patient and lines
    // already on it, and the dispenser is not looking for the patient box.
    if (patientRef.current || itemsRef.current.length) return;
    startTheCursor();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function laneAdvance(filled: "patient" | "doctor") {
    window.setTimeout(() => {
      const go = (sel: string) => {
        const el = document.querySelector<HTMLElement>(sel);
        el?.focus();
        return !!el;
      };
      // A search box is only there while that half is unanswered.
      if (filled === "patient" && go("#step-patient #disp-doctor")) return;
      go("[data-hk='product']");
    }, 40);
  }

  // Finish closes itself when the dispensing lands: the outcome is on the bar.
  useEffect(() => { if (doneSale) setFinishing(null); }, [doneSale]);

  // Wherever Finish opens, the cursor goes where the work is. Settling: the first
  // thing to acknowledge, else Proceed. Paying: the section asked for, else the
  // initials if they are missing, else Dispense — so the common case is F12, F12.
  useEffect(() => {
    if (finishing === null) return;
    const t = window.setTimeout(() => {
      const box = document.querySelector<HTMLElement>(".disp-finish");
      if (!box) return;
      box.scrollTop = 0;
      if (box.classList.contains("is-settle")) {
        (box.querySelector<HTMLElement>(".fin-item-act .btn:not([disabled])")
          ?? box.querySelector<HTMLElement>(".fin-proceed:not([disabled])")
          ?? box.querySelector<HTMLElement>(".finish-foot button"))?.focus();
        return;
      }
      const section = finishing === "top" || finishing === "finish-warnings"
        ? null : document.getElementById(finishing);
      const initialsBox = box.querySelector<HTMLInputElement>("#finish-initials");
      const target = section?.querySelector<HTMLElement>("input, button")
        ?? (initialsBox && !initialsBox.value ? initialsBox : null)
        ?? box.querySelector<HTMLElement>(".fin-dispense:not([disabled])")
        ?? box.querySelector<HTMLElement>(".finish-foot button");
      target?.focus();
    }, 40);
    return () => window.clearTimeout(t);
  }, [finishing, finishStage]);

  const hotkeys: Hotkey[] = [
    /* F1 REGISTERS THE PERSON IN FRONT OF YOU.
       The commonest dead end at a dispensary counter is a patient who is not
       on file: the name has already been typed into the search box, nothing
       came back, and the way on was a mouse to "Add them" or a three-finger
       Ctrl+Shift+N. F1 is the first key on the board and this is the first
       thing that stops a script.
       WHAT WAS TYPED COMES WITH IT. `PatientForm` is handed
       `draftFrom(patientQ)` wherever it is opened from, so the search box's
       own text is already in the form - this key needed no special case for
       that, and would be wrong if it did: two ways in that prefill
       differently is the fault, not the feature. */
    { combo: "F1", label: "New patient", short: "Patient+", group: "Capture",
      run: () => setNewPatient(true) },
    /* MIX IS BACK ON A FUNCTION KEY, AND IT IS F4.

       It held F1 until registering a patient wanted the first key on the
       board, and went to Ctrl+M - which bound it correctly and took it off
       the strip, because the strip shows function keys. A compounding
       counter reaches for Mix all day, and a key nobody can see is a key
       nobody presses. Ctrl+M still works; it is bound in `flow` and kept
       out of the palette so the same action is not listed twice. */
    { combo: "F2", label: "Find patient", short: "Patient", group: "Capture",
      run: () => document.querySelector<HTMLInputElement>("[data-hk='patient']")?.focus() },
    { combo: "F3", label: "Add medicine", short: "Add line", group: "Capture",
      run: () => document.querySelector<HTMLInputElement>("[data-hk='product']")?.focus() },
    // WayBill — who is driving this one, where to, and what the fee is. It is a
    // section of this script rather than another screen, so the key opens it
    // and puts the cursor in it.
    { combo: "F5", label: "WayBill", group: "Capture",
      disabled: items.length === 0,
      run: () => {
        // The waybill section is what appears when this script is going out
        // with a driver, so the key sets that rather than revealing a panel
        // whose condition is somewhere else.
        setDeliver(true);
        openFinish("finish-delivery");
      } },
    /* THE STRIP ANSWERS THE SAME QUESTIONS ABOUT WHOEVER IS IN FRONT OF YOU.

       F6, F8 and F9 have always been cover, repeats and history. With nobody
       selected those can only mean the shop's: the authorisations page, the
       repeats due across every patient, the whole dispensing history. The
       moment a patient is on the script they can mean something far more
       useful, and the dispenser almost always meant the narrower one - they
       are dispensing to a person, not auditing a pharmacy.

       SO THE KEY DOES NOT MOVE AND THE QUESTION DOES NOT CHANGE; only its
       subject does, and the strip relabels itself so what the key will do is
       on the screen before it is pressed. A key that means "history" and is
       always in the same place is learnable. Thirteen keys, six of them
       dead half the time, is not.

       Nothing is lost on the wide versions: the authorisations page and the
       dispensing history are both in the sidebar and both in the palette,
       and the repeats-due worklist is a command by name. */
    ...(patient ? [
      // Will the claim go through, and what has this scheme already said.
      { combo: "F6", label: "Medical aid standing", short: "Cover",
        group: "Safety", run: () => setLaneOpen("insurance") },
      // Their repeats, each one addable straight onto the script in front of
      // us. This is the one that saves the most time: the commonest reason a
      // chronic patient walks out with four of their five items is that the
      // fifth was never in front of the dispenser.
      { combo: "F8", label: "Repeats due for this patient",
        short: "Repeats", group: "Lists",
        run: () => setLaneOpen("repeats") },
      // What they have had before, which is the question a dispenser asks
      // out loud at the counter.
      { combo: "F9", label: "This patient's history", short: "History",
        group: "Lists", run: () => setLaneOpen("history") },
    ] : [
      { combo: "F6", label: "Auth", group: "Safety",
        run: () => navigate("/authorisations") },
      { combo: "F8", label: "Repts", group: "Lists",
        run: () => setWorklistPanel("due") },
      { combo: "F9", label: "Hist", group: "Lists",
        run: () => navigate("/dispensing-history") },
    ]),
    // Finish opens the dialog; pressed again inside it, it dispenses. Two presses
    // of one key for the common case, and between them is where how it is paid
    // and who checked it are settled.
    { combo: "F12", label: "Finish", group: "Finish",
      disabled: busy || !patient || items.length === 0,
      run: () => {
        if (busy || !patient || !items.length) return;
        if (finishing === null) { openFinish(); return; }
        if (finishStage === "settle" && needsSettling()) { proceedToPay(); return; }
        if (complianceReadyRef() && !blockedBecause()) createAndDispense();
      } },
    // Closes the dialog that is open before it touches the script. Escape is what
    // everybody presses to close a dialog, and bound only to "clear" it would
    // empty the script behind the dialog being closed.
    { combo: "Escape", label: "Close, or clear the script", group: "Finish",
      disabled: items.length === 0 && finishing === null && editing === null
        && checking === null && laneOpen === null && !holding && !cancelTarget
        && capture === null,
      run: () => {
        // The capture result is what Escape clears first, because it is what
        // is on the screen: a dispenser who has read it presses Escape to get
        // the console back for the next patient, which is what they were told
        // the key does.
        if (capture) {
          setCapture(null); setCapturePaper(false); setDoneSale(null); return;
        }
        if (cancelTarget) return setCancelTarget(null);
        if (holding) return setHolding(false);
        if (laneOpen !== null) return setLaneOpen(null);
        if (finishing !== null) return setFinishing(null);
        if (checking !== null) return setChecking(null);
        if (editing !== null) return setEditing(null);
        if (newPatient || altering || showKeys) return;
        setItems([]);
      } },
    { combo: "?", label: "Show this key map", group: "Finish", run: () => setShowKeys(true) },
  ];

  // THE REST OF THE FLOW, as commands rather than as more function keys.
  //
  // Eleven keys above cover capture and finishing, which is what a dispenser
  // has in their fingers. Everything else a script needs doing to it was
  // reachable only with a mouse, and there are not twelve more function keys
  // to give it. So these are commands: a few take a key because they are done
  // all day, and the rest are reached by name from the palette, which has no
  // budget and needs no agreement about what is worth a key.
  //
  // Anybody adding to this list adds a line. They do not have to find a free
  // key, and they do not have to touch the shell.
  const flow: Command[] = [
    // ---- starting something ------------------------------------------
    { id: "dispense.new-script", title: "New script", group: "Start",
      keys: "Ctrl+N", run: newScript },
    { id: "dispense.new-quote", title: "New quote", group: "Start",
      keys: "Ctrl+Q", run: () => { newScript(); setQuoting(true); } },
    /* The basket in hand, read as the other thing. Beside New quote because
       that is where somebody looks for it, and dimmed rather than hidden on an
       empty table so the answer to "can I quote these" is on the screen. */
    { id: "dispense.flip-quote",
      title: quoting ? "Make it a script" : "To quote",
      short: quoting ? "To a script" : "To a quote", group: "Start",
      when: () => items.length > 0,
      because: "Nothing on the table to quote",
      run: flipQuoting },
    { id: "dispense.alter", title: "Alter this script", short: "Alter",
      /* The label gives the table up: the script being corrected is about
         to be drawn there. See `newScript`. */
      group: "Start",
      // F7 ONLY WHILE THERE IS NOBODY ON THE SCRIPT. Altering is how you
      // pull a past script up to correct it, which is a thing you start
      // from an empty counter. With a patient selected the key is worth
      // more as their record - see `dispense.patient-card`. Altering keeps
      // its name in the palette either way.
      keys: patient ? undefined : "F7",
      run: () => { setTyping(false); setAltering(true); } },
    /* THEIR RECORD: cover, allergies, what they live with, who to call.
       Every value in it can be changed in place, which is the point - these
       are facts learned at the counter, mid-script, from the person standing
       there, and a form is more ceremony than one fact deserves. */
    { id: "dispense.patient-card", title: "Patient record: allergies and conditions",
      short: "Health", group: "Safety",
      keys: patient ? "F7" : undefined,
      when: () => !!patient,
      because: "there is nobody on this script yet",
      run: () => setLaneOpen("details") },
    { id: "dispense.new-patient", title: "Register a new patient",
      group: "Start", keys: "Ctrl+Shift+N", run: () => setNewPatient(true) },
    // ---- working the script ------------------------------------------
    { id: "dispense.hold", title: "Hold this script", short: "Hold",
      group: "Capture",
      // F10 ONLY WHILE THERE IS SOMETHING TO HOLD. It sat on the strip
      // greyed out for the whole of every empty counter, which is a key
      // telling you what you cannot do. See `dispense.worklist-drafts`.
      keys: items.length > 0 ? "F10" : undefined,
      when: () => items.length > 0,
      because: "there is nothing on the script to hold",
      run: () => setHolding(true) },
    // "Freetype" is the old system's word for it and means nothing to anybody
    // who has not used that system. The button says "Type a label", the dialog
    // is headed "Type a label", and this said something else -- so the one
    // place a person goes to find out what a thing is called disagreed with
    // the thing. The id keeps `freetype` searchable, because the palette
    // matches on it and a Propharm hand will type that word.
    { id: "dispense.freetype", title: "Type a label", short: "Label",
      group: "Capture", keys: "F11", run: () => setTyping(true) },
    { id: "dispense.mix", title: "Mix a preparation", short: "Mix",
      group: "Capture", keys: "F4", run: () => setMixing(true) },
    // The chord it moved to when F1 was taken. Still bound, because telling
    // somebody a shortcut moved and moving it again is how a counter stops
    // trusting the shortcuts. Hidden so Mix is not listed twice.
    { id: "dispense.mix-chord", title: "Mix a preparation", group: "Capture",
      keys: "Ctrl+M", hidden: true, run: () => setMixing(true) },
    /* Diagnosis gave F4 up to Mix. It stays reachable by name, and it is
       also one click away on the line itself, which is where somebody
       setting a diagnosis is already looking. */
    { id: "dispense.diagnosis", title: "Diagnosis for the line being worked on",
      group: "Capture",
      when: () => items.length > 0,
      because: "there is nothing on the script yet",
      run: () => {
        const at = openItem < items.length ? openItem : 0;
        setChecking(null); setFinishing(null); setEditing(at);
        window.setTimeout(() => document
          .querySelector<HTMLElement>("#ed-dx input, #ed-dx button")?.focus(), 60);
      } },
    // ---- the worklist, one command per panel -------------------------
    //
    // Five panels that were five clicks. None of them is worth a function key
    // on its own and all five are worth reaching by name, which is precisely
    // the case the palette exists for.
    { id: "dispense.worklist-queue", title: "Worklist: the queue",
      group: "Worklist", run: () => setWorklistPanel("queue") },
    { id: "dispense.worklist-asked", title: "Worklist: asked for",
      group: "Worklist", run: () => setWorklistPanel("asked") },
    { id: "dispense.worklist-chronics", title: "Worklist: chronics",
      group: "Worklist", run: () => setWorklistPanel("chronics") },
    { id: "dispense.worklist-due", title: "Worklist: repeats due",
      group: "Worklist", run: () => setWorklistPanel("due") },
    /* AND THE OPPOSITE OF HOLD TAKES THE KEY BACK. An empty counter's
       question is "what did I park?", and the answer was four clicks into a
       worklist panel. Holding and resuming are the same action from the two
       ends, so they share a key and only one of them is ever possible. */
    { id: "dispense.worklist-drafts", title: "Worklist: drafts", short: "Drafts",
      group: "Worklist",
      keys: items.length > 0 ? undefined : "F10",
      run: () => setWorklistPanel("drafts") },
  ];

  // The keyed eleven, given ids so they are in the registry and the palette
  // alongside the rest. The behaviour is untouched: these have been driven on
  // a counter and the wording and the disabled rules are as they were.
  const asCommands: Command[] = hotkeys
    // Escape and the key map are gestures rather than actions. They stay bound
    // and stay out of a list of things somebody might want to do.
    .map((h) => ({
      id: "dispense." + h.label.toLowerCase().replace(/[^a-z0-9]+/g, "-")
        .replace(/^-|-$/g, ""),
      title: h.label,
      short: h.short,
      group: h.group,
      keys: h.combo,
      hidden: h.combo === "Escape" || h.combo === "?",
      when: () => !h.disabled,
      run: h.run,
    }));

  const bindings = useCommands([...asCommands, ...flow]);

  const complianceReady =
    (!needsInitials || initials.trim() !== "") &&
    (!needsCompliance || (items.length > 0 && complianceDone)) &&
    !counsellingMissing && !hold && !scanMissing &&
    // A major interaction has to be acknowledged, not blocked. The checker holds
    // twelve pairs and says so; refusing outright on twelve while missing
    // thousands teaches a pharmacist that a clear result means safe.
    (ixMajor === 0 || ixAcknowledged);

  /** Why the dispense button will not go, in one sentence.
   *
   *  These used to be three separate notices rendered in three different places
   *  further down the page — an acknowledgement note, a compliance note and an
   *  initials note — while the greyed-out button sat above them with nothing
   *  beside it. A control that refuses without saying why, and an explanation
   *  that is not next to the control, are the same fault twice. Only the first
   *  unmet condition is named, in the order somebody would fix them.
   */
  /** Which lines of the open script this table has changed the medicine on.
   *
   *  The whole of the "is this table being altered" question, in one place, so
   *  the notice above the table and the correction at Dispense cannot disagree
   *  about it. Empty on every ordinary dispensing, which is nearly all of
   *  them: a row only carries `alteredFrom` once somebody has swapped the
   *  medicine on a line that came from a finished script.
   */
  const alteringNow = useMemo(
    () => items
      .filter((i) => i.item_id && i.alteredFrom
                     && i.alteredFrom.id !== i.product.id)
      .map((i) => ({ was: i.alteredFrom!.name, now: i.product.name })),
    [items]);

  /** HOW MANY LINES THIS PRESS WOULD ACTUALLY HAND OVER.
   *
   *  On an ordinary script that is every row. On one opened through Alter
   *  the lines that have already gone out are not handed over a second
   *  time - that would be a second bag and a second claim - so they do not
   *  count towards what the button promises. */
  const correcting = correctingRx !== null && correctingRx === fromRx?.id;
  const toGo = correcting
    ? items.filter((i) => !(i.gone && i.gone > 0)).length
    : items.length;
  /** A correction with nothing left to hand over. The press writes what was
   *  changed and dispenses nothing, and the button says so. */
  const correctingOnly = correcting && items.length > 0 && toGo === 0;

  const blockedBecause = (): string => {
    // First, because nothing below it matters until it is released.
    if (hold) {
      return `On hold: ${hold.reason.toLowerCase()}`
        + (hold.placed_by ? `, placed by ${hold.placed_by}` : "")
        + ". A pharmacist or a manager releases it.";
    }
    if (items.length === 0) return "Add a medicine.";
    // A LINE WITH NO QUANTITY CANNOT GO OUT, and the screen says which one.
    //
    // Reachable from the repeats drawer, where a line that never said how many
    // is the common case. Nothing below checked it: a nought-quantity line was
    // dispensable, and it dispensed nothing while printing a label and raising
    // a claim line for nothing. Said here rather than refused at Finish,
    // because the cell to fix it in is on the screen already.
    const noCount = items.find((i) => !(Number(i.quantity) > 0));
    if (noCount) {
      return `${noCount.product.name} does not say how many. `
        + `Put the quantity on the line.`;
    }
    // Asked only where there is a script. A counter sale has no prescriber and
    // needs no patient on file: somebody buying a cough syrup is not
    // registered first, and demanding it was what made the counter its own
    // separate lane in the first place.
    // `asAScript`: a claim being raised needs both of these as surely as a
    // schedule 4 does, and without this the button was pressable and answered
    // with a toast instead of saying what was missing.
    if (asAScript) {
      if (!patient) return "Find the patient first.";
      // The server refuses without one and this never said so: the button went
      // grey with no sentence beside it.
      if (doctorId === "") return "Choose the prescriber.";
    }
    if (needsCompliance && !complianceDone)
      return `Complete the compliance record for ${activePolicy?.label ?? "this controlled substance"}.`;
    if (blocked) return "Acknowledge the blocking warning first.";
    // BEFORE THE PACKS ARE SCANNED, because a line the shelf cannot cover is
    // not a line anybody should be scanning packs for. This was discovered by
    // the server at Finish, after all of it.
    if (shortStock.length) {
      const first = shortStock[0];
      // SAY WHERE IT IS, BECAUSE IT IS USUALLY SOMEWHERE.
      //
      //     "why do i keep seeing this error in the [Pay & Dispense] modal
      //      [3 lines want more than the shelf holds, starting with GLYDA
      //      DAPAGLIFLOZIN] ... its happening even when the stock is there"
      //
      // Two faults, one sentence. The figure beside it on screen was the
      // GROUP's - a loaded script carried no branch figure, so the table fell
      // back to `quantity_on_hand` and showed 870 units of ELTROXIN 50MCG
      // over a Central Ave shelf holding 15. That is fixed where it was
      // wrong, in `get_prescription`.
      //
      // And this sentence named neither the shop nor the shortfall, so there
      // was nothing to do about it. `elsewhere` carries the answer: the
      // medicine is at another CareXpress branch nearly every time, and
      // "Chinamano has 750" is a transfer somebody can raise in a minute.
      //
      // It was NOT packs and NOT undated stock - both were checked against
      // their data and both were wrong. The console's count and this check
      // agree to the unit on every branch.
      // SHORT ENOUGH THAT THE ANSWER SURVIVES THE FOOTER.
      //
      // The medicine name is the longest thing in this sentence and it
      // cannot be shortened - it is how the line is recognised. So the
      // words around it are what give way. "There is none of X on this
      // branch's shelf" became "No X on this shelf": the same fact, 22
      // characters cheaper, and those characters are what keep "Care
      // Xpress Lobengula has 18" on screen rather than behind an ellipsis.
      // Measured in the Pay & dispense footer: the long form cut at "on
      // this branch's shelf" and hid the only part of the sentence
      // somebody can act on.
      const put = (l: typeof first) => {
        const other = (l.elsewhere ?? [])[0];
        const where = other
          ? ` ${other.branch} has ${other.units}.`
          : " No branch has any - book it in or take the line off.";
        return l.on_hand === 0
          ? `No ${l.name} on this shelf.${where}`
          : `Only ${l.on_hand} of ${l.name} on this shelf, this line wants `
            + `${l.wanted}.${where}`;
      };
      if (shortStock.length === 1) return put(first);
      const held = shortStock.filter((l) => (l.elsewhere ?? []).length).length;
      // THE MEDICINE IS NAMED ONCE.
      //
      // This used to open with "N lines are short at this branch, starting
      // with X", then say where the rest were, then append the whole of
      // `put(first)` - which names X again and says the same thing about
      // the shelf. On a real script that came out as 240 characters with
      // "AZITHROMYCIN SUSP 200MG/5ML (ZEE) 30ML" in it twice, and in the
      // Pay & dispense footer it took two lines and pushed the Dispense
      // button underneath itself.
      //
      // The first line's own sentence already carries the name, the shelf
      // and the branch that has stock. All the summary has to add is that
      // there are others and whether they are findable.
      const rest = shortStock.length - 1;
      // Last, and the shortest thing that is still true: whoever is
      // reading this acts on the first line, and the tail only has to say
      // there are others and whether they can be found.
      const also = held === shortStock.length
        ? "all held elsewhere"
        : held
          ? `${held} held elsewhere`
          : "none held elsewhere";
      return `${put(first)} +${rest} more short, ${also}.`;
    }
    // Before the initials: the packs are picked and scanned, then checked and
    // signed for. Named after them, the count of unscanned packs stayed hidden
    // behind a request for initials until somebody had already signed.
    if (scanMissing)
      return `Scan each pack against the script: ${unscannedLines} not yet scanned.`;
    if (needsInitials && !initials.trim())
      return "Enter the checking pharmacist's initials.";
    if (counsellingMissing)
      return "Record what the patient was told. Tick the points covered.";
    if (ixMajor > 0 && !ixAcknowledged)
      return "A dose is over the maximum and has to be acknowledged.";
    if (payHow === "aid") {
      if (aidScheme === "") return "Choose the medical aid scheme on the card.";
      if (!aidMember.trim()) return "Enter the member number from the card.";
      if (aidWhen === "hold" && aidHoldReason.trim().length < 3)
        return "Say why the claim is being held.";
      // A PRINT, OR A DECISION NOT TO TAKE ONE.
      //
      // Not the medicine's gate - the medicine goes out either way and a
      // counter that cannot hand over a bag because a sensor is missing is a
      // worse pharmacy. It is one press, and what it buys is that the claim
      // is not quietly lost: a funder that verifies by fingerprint refuses a
      // claim with none, so without this the dispenser finds out in a
      // remittance weeks later that this script was never going to be paid.
      // "Carry on without a print" in the dialog is the other answer and
      // satisfies this immediately.
      if (needsPrint && !print?.template && !noPrint)
        return `${schemeName} verifies members by fingerprint. `
               + "Take the print, or say it is going without one.";
      // The shortfall used to be refused here until it had been tendered on
      // this screen. It is not tendered on this screen any more — it is paid at
      // the till — so insisting on it would block a dispensing for money nobody
      // is being asked for yet. The scheme and the member number still have to
      // be right, because those are what the claim is raised on.
    }
    return "";
  };

  /** The card holding whatever `blockedBecause` just named.
   *
   *  Naming the missing thing beside the button that will not go was half the
   *  fix. The other half is that on a screen this long the field being named is
   *  usually off the top of it, so the sentence sends somebody scrolling to
   *  look for a tickbox they have to find by eye. Same order of conditions, so
   *  the two can never point at different things.
   */
  const blockedAt = (): string => {
    if (!patient) return "step-patient";
    if (items.length === 0) return "step-items";
    if (needsCompliance && !complianceDone)
      return "step-compliance";
    if (needsInitials && !initials.trim())
      return needsCompliance ? "step-compliance" : "step-dispense";
    return "step-dispense";
  };

  useEffect(() => {
    // Adding or removing a line makes it a different question, so a previous
    // acknowledgement stops applying. Carrying it over would let somebody accept
    // one finding and dispense a basket that now has another in it.
    setIxAcknowledged(false);
  }, [items.map((i) => i.product.id).join(","), patient?.id]);

  /** Look up the name of every diagnosis code on the script, once each.
   *
   *  Keyed on the codes themselves, so changing a diagnosis fetches the new
   *  one and nothing else, and a failed lookup is recorded as "no sentence"
   *  rather than asked for again on every render.
   */
  useEffect(() => {
    const want = [...new Set(items.map((i) => i.icd10_code).filter(Boolean))]
      .filter((code) => dxNames[code] === undefined);
    if (!want.length) return;
    let alive = true;
    void Promise.all(want.map((code) =>
      api.get<{ description: string }>(
        `/api/claiming/diagnoses/${encodeURIComponent(code)}`)
        .then((v) => [code, v.description || ""] as const)
        .catch(() => [code, ""] as const)))
      .then((pairs) => {
        if (!alive) return;
        setDxNames((was) => {
          const next = { ...was };
          for (const [code, said] of pairs) next[code] = said;
          return next;
        });
      });
    return () => { alive = false; };
    // dxNames is read, not watched: watching it would re-run on its own answer.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [items.map((i) => i.icd10_code).join(",")]);

  function addItem(p: Product) {
    if (items.some((i) => i.product.id === p.id)) return;
    const pol = policyFor(p.schedule || 0);
    const maxRepeats = pol && pol.max_repeats >= 0 ? pol.max_repeats : 6;
    setItems([...items, {
      product: p, quantity: 1, dosage_instructions: "",
      repeats_allowed: Math.min(0, maxRepeats), repeat_interval_days: 30, auto_refill: false,
      // Carry the diagnosis down from the previous line — a script usually
      // treats one condition, so re-typing it on every item is wasted
      // keystrokes. The first line starts on the unspecified-contact code
      // rather than empty.
      icd10_code: items.length
        ? items[items.length - 1].icd10_code : DEFAULT_DIAGNOSIS,
    }]);
    setOpenItem(items.length);   // the line just added is the one being worked on
    // THE DIALOG NO LONGER OPENS ITSELF.
    //
    // It opened on every medicine added, because the line has no directions
    // yet and that was the one field the table could not hold. The table
    // holds all of them now - quantity, directions, diagnosis, repeats,
    // duration and auto-refill are each a cell - so a dialog over the top of
    // it is a second place to do what the row already does, and it arrives
    // between a dispenser and the next medicine they were about to scan.
    //
    // THE QUANTITY TAKES THE FOCUS, and the directions follow it.
    //
    // It was the directions, on the grounds that they are the field with the
    // most typing in it. But the quantity is the field that is WRONG most
    // often: every line opens on 1, and a line of thirty tablets dispensed as
    // one is a short supply that nobody sees until the patient comes back.
    // The directions are one Enter away and the suggestion is usually already
    // sitting in them, so the chain costs the typing nothing and puts the
    // first keystroke where the first mistake is.
    //
    // The pencil still opens the full editor for the things a cell genuinely
    // cannot hold: margin, keeping a price for good, the scheme's own code.
    startCellEdit({ product: p, quantity: 1, dosage_instructions: "" } as DraftItem,
                  items.length, "qty");
    setProductQ(""); setProductResults([]); aiCheck.reset();

    // THE DIRECTIONS THIS PHARMACY USUALLY WRITES, FETCHED AS THE LINE OPENS.
    //
    // Most directions are the words that were typed yesterday for the same
    // medicine: amitriptyline carries "one daily" on 134 of its 184 lines
    // here. Fetching rather than blocking, because a slow answer must never
    // hold up a dispenser who already knows what they are going to type —
    // whatever arrives lands in the box only if the box is still empty.
    const at = items.length;
    api.get<Suggested>(`/api/dispensing/directions/suggest?product_id=${p.id}`)
      .then((s) => {
        if (!s.directions) { setSuggested((was) => ({ ...was, [p.id]: s })); return; }
        setItems((current) => current.map((it, i) =>
          i === at && it.product.id === p.id && !it.dosage_instructions.trim()
            ? { ...it, dosage_instructions: s.directions } : it));
        setSuggested((was) => ({ ...was, [p.id]: s }));
      })
      .catch(() => { /* the dispenser types it, as they always have */ });
  }

  /** Change one line.
   *
   *  THE ONE PLACE A CELL IS WRITTEN, which is why the photograph mark is
   *  cleared here. A line read off a camera is drawn as a proposal until
   *  somebody has looked at it, and "somebody has looked at it" is exactly
   *  "somebody changed something on it". Clearing the mark at each of the ten
   *  cells instead would mean ten chances to forget one, and the one that was
   *  forgotten would be a line that goes on claiming to be unchecked after a
   *  pharmacist checked it.
   *
   *  A patch that names `fromShot` itself wins, so the reader can set it.
   */
  const updateItem = (idx: number, patch: Partial<DraftItem>) =>
    setItems(items.map((it, i) => (i === idx
      ? { ...it, fromShot: false, ...patch } : it)));

  /** Print this script's labels, straight to the roll where there is one.
   *
   *  This is the path with a queue behind it. A print dialog here is a
   *  keystroke and a decision for every item on every script, so where the
   *  till has a label printer the stickers come off it the moment the script
   *  is dispensed, and the dialog is only what happens when it has not.
   */
  async function printRxLabels(rxId: number, saleId?: number | null) {
    setLastRxId(rxId);
    if (saleId) setLastSaleId(saleId);
    try {
      // HOW, AND TO WHICH PRINTER, IS NOT THIS SCREEN'S BUSINESS.
      //
      // It was: this asked `labelsGoStraightToRoll`, which reads the setting
      // and nothing else — so on a till where nobody had opened This till,
      // Printers it answered "no roll" and every script dispensed raised a
      // Windows print dialog in front of a patient. `sendLabels` asks the
      // machine what is plugged into it instead, and the dialog is what
      // happens where even that cannot say.
      // WHICH BAG, SAID RATHER THAN LEFT TO BE GUESSED. Without it the
      // server answers about the whole script, and a script dispensed twice
      // prints the lines from both - including medicine that went back on the
      // shelf when the first claim was reversed.
      const sent = await labelRun.sendLabels(rxId, { saleId: saleId ?? null });
      // Said before the good news: which box is going out without a sticker
      // is the part somebody has to act on.
      if (sent.refused.length) toast.warn(refusedSummary(sent.refused));
      // NOTHING PRINTED IS SAID OUT LOUD, every time.
      //
      // This returned in silence, so a till with no printer dispensed a script
      // and said nothing at all about the sticker that did not come out. The
      // sentence names the setting that is empty rather than reporting a
      // failure, because nothing failed: nobody has said which printer.
      if (sent.how === "none") {
        if (sent.said) toast.warn(sent.said);
        // AND THEY ARE STILL WAITING. Nothing came out, so clearing the hold
        // here would take the one prompt that says so off the screen and
        // leave a box going out with no sticker and nothing to read.
        return;
      }
      // THEY HAVE GONE SOMEWHERE, SO THEY ARE NO LONGER WAITING. Cleared
      // here rather than at each of the three controls that ask for them -
      // the button on the result, the print menu, the keyboard - because a
      // hold released in three places is a hold that stays on in one of
      // them. See `heldLabelRx`.
      setHeldLabelRx((held) => (held === rxId ? null : held));
      // The medicine is already in the bag. A roll that would not take the
      // job must not cost the label, so a complaint from the printer is said
      // out loud rather than swallowed.
      if (sent.trouble) toast.warn(sent.trouble);
      else if (sent.how !== "dialog") toast.ok(sent.said);
    } catch (e: any) { toast.error(errorText(e)); }
  }


  /** One roll label, on whichever printer that kind is routed to.
   *
   *  Shared by the price and delivery labels because the only thing that
   *  differs between them is the lines and the destination — and a second copy
   *  of the fallback logic is a second place for it to be wrong.
   */
  /** A label somebody typed, printed as it was typed.
   *
   *  Straight to the roll where there is one and through the browser where
   *  there is not, because the pharmacies that have no label printer are
   *  exactly the ones most likely to want this. */
  async function printTyped(lines: string[], copies: number) {
    // Trimmed by the one function that decides what a typed label is, so the
    // sticker previewed in the dialog and the sticker that comes off the roll
    // are built from the same array.
    const rows: Line[] = linesForTheRoll(lines)
      .map((text, i) => ({ text, bold: i === 0 }));
    if (!rows.length) return;
    rows[rows.length - 1] = { ...rows[rows.length - 1], feed: 3 };

    // THE LABEL ROLL, NOT THE PRICE ROLL.
    //
    // This sent the sticker down the price roll as ESC/POS text, so a typed
    // label came off a receipt printer as receipt lines - nothing like the
    // preview beside the typing and nothing like the size of the label paper,
    // while every other label in the product is drawn to the sticker. The
    // route, the paper and the drawing are now the ones a dispensing label
    // uses; see `shellPrinter.printTypedDirect`.
    if (await roll.labelRouteReady()) {
      try {
        await roll.printTypedDirect(rows.map((r) => r.text), copies);
        toast.ok(`${copies} label${copies === 1 ? "" : "s"} printed.`);
        return;
      } catch (e) {
        // Said and then fallen through, not swallowed: the printer's own
        // complaint names what to fix, and the browser still gets the label
        // out of the building.
        toast.warn(errorText(e, "The label printer did not take it; "
                                + "printing through the browser instead."));
      }
    }
    printTypedLabels(rows.map((r) => r.text), copies);
    toast.ok(`${copies} label${copies === 1 ? "" : "s"} sent to the printer.`);
  }

  async function printRoll(kind: "price" | "delivery", lines: Line[]) {
    // Asked of the machine rather than of what this till happens to have
    // read already: on a fresh launch the synchronous answer is "no printer"
    // on every till that has not opened the settings screen, and this warned
    // and returned without printing.
    if (!await roll.willPrintDirectly(kind)) {
      toast.warn("No printer is set for this on this till. This till > Printers.");
      return;
    }
    setPrinting(true);
    try {
      await roll.printLines(lines, 1, kind);
      // WHICH PRINTER, NOT "Printed."
      //
      // The shell returns success when the SPOOLER accepts the job, which is
      // not the same as paper coming out: a roll that is paused, offline, or
      // routed to the wrong device takes the bytes and says nothing. "Printed."
      // asserts something this code cannot know, and when nothing appears it
      // leaves the dispenser with no way to tell a missing label from a
      // missing printer. The label sheet's own toast has named the printer for
      // a while; this one had not.
      const where = await roll.routedName(kind);
      toast.ok(where ? `Sent to ${where}.` : "Sent to the printer.");
    } catch (e) {
      toast.error(errorText(e, "The printer did not take it."));
    } finally { setPrinting(false); }
  }

  /** The whole script priced on a label, to go in the bag with the script.
   *
   *  WHAT CHANGED AND WHY. This used to print ONE LABEL PER MEDICINE: a
   *  ten-line script came off the roll as ten stickers, each saying "PRICE
   *  QUOTE" and one figure, and the patient was handed a fistful of them with
   *  no total anywhere. A quote is a statement about a script, not about a
   *  box, and the pharmacy's previous system had it right — one label, every
   *  line numbered, the scheme's position across the top and the shop's name
   *  at the bottom, running onto a second label where the script is long.
   *
   *  PRICED THROUGH THE SAME ENDPOINT THE TILL USES, on the patient's own
   *  scheme. `lineEach` is the dispensary's own working and would have been a
   *  second arrangement of the same arithmetic: the day the two disagreed,
   *  this label would quote a figure the counter then refused. The paper
   *  quotation beside it already prices this way, and now both say the same
   *  thing because both ask the same question.
   */
  async function printPriceQuote() {
    if (!items.length) { toast.warn("Nothing on the script to price."); return; }
    setPrinting(true);
    try {
      // THE FIGURES ON THE SCREEN, not the catalogue's.
      //
      // This priced every line again through `/api/quick-price`, which takes a
      // product, a quantity and a scheme and NOTHING ELSE. So a price somebody
      // had set by hand at the counter, authorised with a code and printed on
      // the row, was discarded and the shelf price quoted over the top of it -
      // "why do you change overidden prices in the downloaded quote anyway".
      // `pricedItems` carries `unit_price` per line and `/api/script-totals`
      // prices through it, which is also the answer the footer under the table
      // is already showing, so the sticker and the screen cannot disagree.
      //
      // ZIPPED BY INDEX, never by product id. A script can carry the same
      // medicine twice - two strengths through a taper, a split supply - and a
      // map keyed on the product would quote one of them for both. The
      // endpoint appends one line per item, in the order it was given them.
      const priced = await api.post<any>("/api/script-totals", {
        items: pricedItems,
        medical_aid_id: patient?.medical_aid_id ?? null,
      });
      const head = await letterhead();
      const at = (i: number) => priced?.lines?.[i] ?? {};
      const quote = {
        lines: items.map((line, i) => ({
          name: `${line.product.name} ${line.product.strength ?? ""}`.trim(),
          quantity: line.quantity,
          price: at(i).gross ?? 0,
        })),
        admin: priced?.totals?.fee ?? 0,
        gross: priced?.totals?.gross ?? 0,
        // What this patient hands over, which on a cash script is the whole of
        // it and on a scheme is the levy. The same sum the Finish dialog
        // collects.
        levy: priced?.totals?.patient_pays ?? 0,
        scheme: patient?.medical_aid?.name ?? "",
        patient: patient
          ? `${patient.first_name} ${patient.last_name}`.trim() : "",
        rx_number: fromRx?.number ?? "",
        quoted_by: session.me?.full_name || session.me?.username || "",
        // The same fortnight the printed quotation gives, from one number, so
        // the label and the sheet cannot promise different things.
        holds_days: QUOTE_HOLDS_DAYS,
        pharmacy_name: head.display_name || head.legal_name || "",
        pharmacy_address: (head.address ?? []).join(", "),
        pharmacy_phone: head.phone ?? "",
        // Nothing is written by pricing a basket, and the label says so
        // rather than letting a patient believe the pharmacy is holding it.
        stored: false,
      };
      // DRAWN AGAINST THE STICKER, NOT COUNTED AGAINST THE RECEIPT ROLL.
      //
      // This used to build `Line[]` at `roll.textWidth()` - the receipt
      // printer's column count - and send it to the label roll. The quote
      // came out clipped at both edges with its shop block on the following
      // sticker. `printQuote` lays it out in millimetres against the label
      // this till is set to, measures every column in the real face, and
      // breaks it where the paper ends.
      if (!await roll.willPrintDirectly("price")) {
        toast.warn("No printer is set for this on this till. This till > Printers.");
        return;
      }
      await roll.printQuote(quote);
      const where = await roll.routedName("price");
      toast.ok(where ? `Sent to ${where}.` : "Sent to the printer.");
    } catch (e) {
      toast.error(errorText(e, "That quote could not be priced."));
    } finally { setPrinting(false); }
  }

  async function printDeliveryLabel(rxNumber?: string) {
    if (!patient) { toast.warn("No patient on this script."); return; }
    // WHERE THE BAG CAME FROM, WHICH IS WHAT GETS A LOST ONE BACK.
    //
    // The builder has taken a return address since it was written and
    // neither caller ever passed one, so the block was unreachable and
    // every delivery label in the product went out with no sender on it.
    // The letterhead is already fetched a few screens over for the price
    // quote; this is the same call.
    const head = await letterhead().catch(() => null);
    await printRoll("delivery", deliveryLabelLines({
      patient_name: `${patient.first_name} ${patient.last_name}`.trim(),
      address: patient.address ?? "",
      phone: patient.phone ?? "",
      rx_number: rxNumber || fromRx?.number || "(not yet dispensed)",
      items: items.length,
      // Who made it up and when. Not on the label before, and both are the
      // first things asked when a bag is queried at a gate.
      dispensed_by: session.me?.full_name || session.me?.username || "",
      when: new Date().toLocaleString(),
      pharmacy_name: head?.display_name || head?.legal_name || "",
      pharmacy_address: (head?.address ?? []).join(", "),
      pharmacy_phone: head?.phone ?? "",
      // WHAT THIS TILL'S STICKER HOLDS, so the label is built to fit one
      // rather than split across two. See `deliveryLabelLines`.
    }, roll.textWidth(), roll.stickerRows()));
  }

  /** A claim sheet with nowhere to print, put in front of somebody anyway.
   *
   *  Both callers below reach this when no printer is routed for claims, and
   *  both used to do the same wrong thing: open a blob URL in a new window,
   *  which the desktop shell has nowhere to put. So a till without a claim
   *  printer could not print the sheet AND could not see it, and the press
   *  reported nothing at all. openDocument.ts has the whole story.
   *
   *  The tab cannot be claimed inside the press here — the bytes are fetched
   *  first — so in a browser this lands as an announced download. In the
   *  shell, which is where the tills are, the machine opens it, and the
   *  machine's viewer is also its print dialogue.
   */
  async function openClaimPaper(file: { body: Blob; filename?: string },
                                named: string, what: string) {
    const done = await openTheBytes(file.body, file.filename || named, null);
    if (done.how === "opened") toast.ok(`${what} is open, ready to print.`);
    else if (done.how === "saved") {
      toast.warn(`${what} is in ${done.folder} as ${done.filename}.`);
    } else if (done.how === "downloaded") {
      toast.warn(`No printer here is routed for claims, so ${what.toLowerCase()} `
                 + `has been downloaded.`);
    } else toast.error(`${what} could not be opened: ${done.why}.`);
  }

  /** The claim copy, on paper.
   *
   *  A page rather than a roll, so it takes the other path entirely: the server
   *  renders a PDF and the shell hands the FILE to the printer's driver. Sent
   *  as RAW bytes the way a label is, a laser prints the PDF source as text or
   *  ejects blank pages until somebody switches it off.
   */
  async function printClaimCopy(rxId?: number) {
    // Given the script just dispensed: `lastRxId` is state, and in the same
    // pass as the dispense it still holds the previous script's id.
    const id = rxId ?? lastRxId;
    if (!id) { toast.warn("Dispense the script first."); return; }
    setPrinting(true);
    try {
      const file = await api.blob(`/api/prescriptions/${id}/claim-copy.pdf`);
      const bytes = new Uint8Array(await file.body.arrayBuffer());
      if (await roll.willPrintDirectly("claim")) {
        await roll.printPage(bytes, "claim");
        toast.ok("Claim copy printed.");
      } else {
        // NO PRINTER CHOSEN FOR PAGES. Opened instead, which is one keystroke
        // from the machine's own print dialogue — through openDocument.ts,
        // because this was `window.open` on a blob URL and that returns null
        // in the desktop shell: on a till with no claim printer the press did
        // nothing whatever and said nothing either.
        await openClaimPaper(file, `claim-copy-${id}.pdf`, "The claim copy");
      }
    } catch (e) {
      toast.error(errorText(e, "The claim copy could not be produced."));
    } finally { setPrinting(false); }
  }

  /** The capture result on one page: the claim as the funder holds it.
   *
   *  NH263 put Print Claim on their result screen and it is the sheet a
   *  pharmacy actually files against a query - the member, the funder's own
   *  claim number and status, every line with what was allowed on it, and
   *  the messages they answered with. It is a record of THEIR decision, which
   *  is what makes it different from both of the documents below: the claim
   *  form is what we ask them for, the claim copy is what we certify.
   */
  async function printCaptureSheet(claimId: number) {
    setPrinting(true);
    try {
      const file = await api.blob(`/api/claiming/capture/${claimId}/claim.pdf`);
      // THE BUTTON SAYS DOWNLOAD, SO IT DOWNLOADS.
      //
      // This used to send the sheet straight to the roll where a till had one
      // routed for claims, and open the file where it did not - so the same
      // button did two different things depending on a setting nobody at the
      // counter can see. With the button renamed to "Download Claim Form"
      // that became a label that lies on exactly the tills that had been set
      // up most carefully.
      //
      // WHAT THIS REMOVES: a till with a claim printer configured no longer
      // prints this sheet with one press; it saves the file and the file is
      // printed from wherever it lands. That is the trade the cash result
      // already made a fortnight ago, for the reason it gives - printing ends
      // at a printer, and the printer is the thing that breaks. The claim
      // COPY beside it still prints directly, so nothing has lost its route
      // to paper.
      await openClaimPaper(file, `claim-${claimId}.pdf`, "The claim");
    } catch (e) {
      toast.error(errorText(e, "The claim form could not be saved."));
    } finally { setPrinting(false); }
  }

  /** The scheme's own claim form, filled in.
   *
   *  NOT the claim copy above it, and the difference is worth the two
   *  functions: that one is an A4 sheet we design, for the file and the
   *  inspector. This is the pre-printed form the pharmacy buys by the box and
   *  the funder accepts, and what comes back is an OVERLAY — the values alone,
   *  on an empty page the size of the stationery.
   *
   *  So it must go to a printer with a blank form loaded, at exactly 100%.
   *  Anything that scales it to fit a page puts every value in the wrong box,
   *  and the form is spoiled rather than wrong in a way somebody notices.
   */
  async function printClaimForm(rxId?: number, paper: "form" | "blank" = "form") {
    const id = rxId ?? lastRxId;
    if (!id) { toast.warn("Dispense the script first."); return; }
    setPrinting(true);
    try {
      // `paper` IS NO LONGER SENT FOR THE PHARMACY'S OWN FORM.
      //
      // This asked for `?paper=form`, which overrode `claimform.paper` on the
      // way out and so returned a PDF overlay however the pharmacy had set
      // itself up - including one that had said it feeds a pre-printed pad
      // through an impact printer. The PDF was then handed to the Windows
      // driver, which is the single path the character-stream route exists to
      // avoid: a driver may scale, and a form at 97% has every figure in the
      // wrong box while looking normal.
      //
      // So the server decides, as it does for the four Claim form buttons,
      // and "blank" stays a parameter because that one is a deliberate
      // override - somebody asking for plain paper this once.
      const file = await api.blob(
        `/api/prescriptions/${id}/claim-form.pdf`
        + (paper === "blank" ? "?paper=blank" : ""));
      const sent = await sendClaimForm(file);
      if (sent.needsPrinter) toast.warn(sent.said);
      else toast.ok(paper === "blank"
        ? "Claim form printed on plain paper." : sent.said);
    } catch (e) {
      toast.error(errorText(e, "The claim form could not be produced."));
    } finally { setPrinting(false); }
  }

  /** The menu beside Dispense. Letters are the previous system's own. */
  const printActions: PrintAction[] = [
    { key: "l", label: "Re-print dispensing label",
      hint: "The stickers for the box, again.",
      unavailable: lastRxId ? undefined : "Nothing dispensed on this screen yet",
      run: () => { if (lastRxId) void printRxLabels(lastRxId, lastSaleId); } },
    { key: "f", label: "Claim form (onto the bought form)",
      hint: "The values only. Load a pre-printed form and print at 100%.",
      unavailable: lastRxId ? undefined : "Nothing dispensed on this screen yet",
      run: () => { if (lastRxId) void printClaimForm(lastRxId, "form"); } },
    { key: "b", label: "Claim form on plain paper",
      hint: "The whole form, boxes and all, on A4. For when the box runs out.",
      unavailable: lastRxId ? undefined : "Nothing dispensed on this screen yet",
      run: () => { if (lastRxId) void printClaimForm(lastRxId, "blank"); } },
    /* AND WITHOUT A PRINTER AT ALL. Every other entry on this menu ends at a
       printer, and the printer is the thing that breaks. This one saves the
       same A4 form to the machine's Downloads folder, so a dead pad, a till
       with nothing routed for claims, or a funder who wants it by mail all
       have a route. See claimFormFile for why it is never the overlay. */
    /* THE SAME NAME THE DISPENSING HISTORY'S MENU USES. It is the same
       action - `saveClaimForm` - and one action with two names in one
       product is what the naming guard exists to stop. Its siblings here
       name different PAPER (the bought form, plain paper); this one names
       the file, so the shorter name distinguishes it rather than breaking
       their pattern. */
    { key: "d", label: "Download Claim",
      hint: "The whole form as a PDF, saved to Downloads. For a dead printer, "
          + "or to email.",
      unavailable: lastRxId ? undefined : "Nothing dispensed on this screen yet",
      run: () => { if (lastRxId) void saveClaimForm(lastRxId); } },
    { key: "c", label: "Claim copy (A4)",
      hint: "For the file, or for the funder.",
      unavailable: lastRxId ? undefined : "Nothing dispensed on this screen yet",
      run: () => printClaimCopy() },
    { key: "p", label: "Price label",
      hint: "A quote for somebody deciding. Prints from the script on screen.",
      unavailable: items.length ? undefined : "Nothing on the script to price",
      run: printPriceQuote },
    { key: "q", label: "Quotation (A4)",
      hint: "The same quote as a sheet, for an email or the file.",
      unavailable: items.length ? undefined : "Nothing on the script to price",
      run: printQuote },
    { key: "v", label: "Delivery label",
      hint: "Name, address and script number, for the driver.",
      unavailable: patient ? undefined : "No patient on this script",
      run: () => printDeliveryLabel(), separated: true },
  ];

  function compliancePayload() {
    // The initial is sent whenever there is one, on every route.
    //
    // It used to belong to the controlled-substance block and nothing else, so
    // on an ordinary prescription a pharmacist could type their initials into a
    // field that existed and still have the dispensing refused for not having
    // them: the value was collected and then dropped. Three places held an
    // opinion about when an initial is needed: this function, the field's
    // visibility, and a server setting. Only the server's counted.
    const initial = initials.trim();
    return {
      ...(initial ? { pharmacist_initial: initial } : {}),
      // Sent on every dispensing: recorded whenever it was given, whether or
      // not this pharmacy requires it.
      counselling_points: counselPoints,
      counselling_notes: counselNotes.trim(),
      // Sent when the *lines* call for it. Keyed to the route tab, a Schedule 5
      // line captured on the Prescription tab had these dropped here and was
      // refused by the server for missing exactly what this screen had chosen
      // not to send.
      ...(needsCompliance
        ? {
            id_verified: idVerified, id_number_seen: idNumber, script_sighted: scriptSighted,
            prescriber_verified: prescriberVerified,
            compliance_notes: complianceNotes,
          }
        : {}),
    };
  }

  /** Open a queued line as the script it actually is.
   *
   *  The whole point of a queue is that working it empties it. This loads the
   *  prescription behind the line — every outstanding item on it, with the
   *  directions, diagnosis and repeats already captured, so pressing Dispense
   *  satisfies that script rather than writing a new one beside it.
   */
  /** Arriving from another screen with a script to work on.
   *
   *  The repeats book can supply a line in one press, which is right for the
   *  common case and cannot express the others: a fortnight instead of a
   *  month, something added, a dose the prescriber has changed. Those need the
   *  capture screen, and the only route to it was to abandon the repeat and
   *  start the script again from the patient.
   *
   *  `?rx=` loads it here instead, using the same function the worklist uses,
   *  so a script opened from a repeat behaves exactly like one opened from the
   *  queue. The parameter is cleared once it has been read, or a refresh
   *  reloads a script the pharmacist has since changed on screen.
   */
  /** Arriving with a patient, to write them a new script.
   *
   *  "New Script" on a patient's record was a bare link to /dispense. It
   *  opened an empty dispensary — the patient whose record you were reading
   *  did not travel, so the first thing you did was search for them by name,
   *  having just been looking at them. The record has to go with the link or
   *  it is not a handover, it is a menu item.
   */
  const openedPatient = useRef(0);
  useEffect(() => {
    const patientId = Number(params.get("patient"));
    if (!Number.isFinite(patientId) || patientId <= 0
        || openedPatient.current === patientId) return;
    openedPatient.current = patientId;

    api.get<Patient>(`/api/patients/${patientId}`)
      .then((p) => {
        setPatient(p);
        setPatientQ("");
        clearPatients();
      })
      .catch(() => toast.error("That patient could not be opened."))
      .finally(() => {
        const next = new URLSearchParams(params);
        next.delete("patient");
        setParams(next, { replace: true });
      });
  }, [params]);

  const openedRx = useRef(0);
  useEffect(() => {
    const rxId = Number(params.get("rx"));
    if (!Number.isFinite(rxId) || rxId <= 0 || openedRx.current === rxId) return;
    openedRx.current = rxId;

    (async () => {
      try {
        const rx = await api.get<any>(`/api/prescriptions/${rxId}`);
        // `?correcting=1` SAYS WHICH KIND OF OPEN THIS IS.
        //
        // The same loader serves "dispense this script" and "correct this
        // script", and the two are not the same screen: a correction is the
        // issue that already happened put right, so the rules that exist to
        // stop a second issue must not be asked of it. The alter dialog's
        // "Open in the console" sends the flag; an ordinary `?rx=` link does
        // not, and gets the ordinary screen.
        if (params.get("correcting") === "1") setCorrectingRx(rx.id);
        await openQueued({
          patient_id: rx.patient_id,
          prescription_id: rx.id,
          schedule: Math.max(0, ...(rx.items ?? [])
            .map((i: any) => i.product?.schedule ?? 0)),
        });
      } catch (e) {
        toast.error(errorText(e, "That script could not be opened."));
      } finally {
        const next = new URLSearchParams(params);
        next.delete("rx");
        next.delete("item");
        next.delete("correcting");
        setParams(next, { replace: true });
      }
    })();
  }, [params]);

  /** THE SAME MEDICINES, FOR SOMEBODY ELSE.
   *
   *  A household brings in four scripts for the same chronic regimen; a
   *  prescriber sends the same three lines for a mother and her son; a patient
   *  is registered twice and the second record is the one that must be
   *  claimed. The medicines, the doses, the directions, the diagnoses and the
   *  prescriber are all identical and all had to be keyed again, line by line,
   *  from a script that was open on the screen a moment ago.
   *
   *  `?like=` copies the LINES of a script onto a fresh capture, and nothing
   *  else. No patient — choosing one is the whole point, and the cursor is put
   *  in that field. And deliberately no `item_id` and no `fromRx`: carrying
   *  either would make this capture write back to the script it was copied
   *  from, which is the one thing it must never do. What comes out of here is
   *  a new script, with its own number, for whoever is chosen.
   */
  const openedLike = useRef(0);
  useEffect(() => {
    const likeId = Number(params.get("like"));
    if (!Number.isFinite(likeId) || likeId <= 0 || openedLike.current === likeId) return;
    openedLike.current = likeId;

    (async () => {
      try {
        const rx = await api.get<any>(`/api/prescriptions/${likeId}`);
        const copied = (rx.items ?? [])
          .filter((i: any) => !i.not_dispensed && i.product)
          .map((i: any) => ({
            product: i.product,
            quantity: i.quantity ?? 1,
            dosage_instructions: i.dosage_instructions ?? "",
            // The repeats start again. They belong to the script that was
            // written for the other patient, and three of them having been
            // used there says nothing about this one.
            repeats_allowed: i.repeats_allowed ?? 0,
            repeat_interval_days: i.repeat_interval_days ?? 30,
            auto_refill: !!i.auto_refill,
            icd10_code: i.icd10_code || DEFAULT_DIAGNOSIS,
          }));
        if (!copied.length) {
          toast.warn("There is nothing on that script to copy.");
          return;
        }
        setItems(copied);
        if (rx.doctor_id) setDoctorId(rx.doctor_id);
        setFromRx(null); setCorrectingRx(null);
        const number = rx.rx_number || rx.draft_ref || `#${rx.id}`;
        toast.ok(`${copied.length} line${copied.length === 1 ? "" : "s"} copied `
                 + `from ${number}. Choose who it is for.`);
        // AND WHAT THEY WERE PRICED AT. These lines are going to somebody
        // else, so the approver is told whose script they came off - a price
        // set for one patient is a decision about that patient, and the code
        // being asked for is the place to say so. Cancel and the lines stay
        // at the shelf price.
        const byHand = handSetPrices(rx);
        if (byHand.length) {
          await authoriseThePastedPrices(byHand, `Copied from ${number}`);
        }
        window.scrollTo({ top: 0, behavior: "smooth" });
        window.setTimeout(
          () => document.querySelector<HTMLElement>("[data-hk='patient']")?.focus(), 30);
      } catch (e) {
        toast.error(errorText(e, "That script could not be copied."));
      } finally {
        const next = new URLSearchParams(params);
        next.delete("like");
        setParams(next, { replace: true });
      }
    })();
  }, [params]);

  /** THE PAPER READS ITSELF.
   *
   *  A third loader beside `?rx=` and `?like=`, and the same shape as both:
   *  something elsewhere decided what this console should be holding, and
   *  this is where it lands.
   *
   *  What is different is that it arrives before it is finished. The phone
   *  sends a photograph, the server replies to the phone at once, and the
   *  counter is told over the stream it already holds - so this screen opens
   *  on a reading that is still happening. That is what the skeletons on the
   *  value cells are standing in for, and it is why this polls: there is a
   *  record with a state, and it is asked until the state stops being
   *  `reading`.
   *
   *  AND IT NEVER OVERWRITES. An empty console takes the reading. A console
   *  with a patient or a line on it is OFFERED it, because a capture moves
   *  somebody else's screen - the person holding the phone cannot see what is
   *  on the counter - and a photograph that wipes a half-typed script is a
   *  feature that gets switched off.
   */
  const openedShot = useRef(0);
  useEffect(() => {
    const shotId = Number(params.get("capture"));
    if (!Number.isFinite(shotId) || shotId <= 0
        || openedShot.current === shotId) return;
    openedShot.current = shotId;
    // Out of the address straight away. A capture id left in the query is one
    // that gets reloaded, and a reload would re-offer a reading the dispenser
    // has already taken or thrown away.
    const next = new URLSearchParams(params);
    next.delete("capture");
    setParams(next, { replace: true });
    void watchShot(shotId);
  }, [params]);

  /** Ask after a photograph until the reading is done, then hold the answer.
   *
   *  A plain loop with a short wait rather than anything cleverer: the whole
   *  wait is about two seconds, the row is one indexed lookup, and the cost of
   *  a transport that pushes the result is a transport to maintain. The stream
   *  already said a photograph happened, which is the part worth pushing.
   */
  async function watchShot(shotId: number) {
    const began = Date.now();
    // Long enough that a slow link finishes, short enough that nobody is left
    // on skeletons: the server turns a reading that has stalled into a plain
    // failure of its own after ninety seconds, and this agrees with it.
    const giveUpAfter = 95_000;
    while (Date.now() - began < giveUpAfter) {
      let said: Shot;
      try {
        said = await api.get<Shot>(`/api/captures/${shotId}`);
      } catch (e) {
        setShot(null);
        toast.error(errorText(e, "That photograph could not be fetched."));
        return;
      }
      setShot(said);
      if (!said.reading) {
        if (said.state === "unreadable") {
          // Said out loud as well as shown, because the screen has just moved
          // on its own and the reason it moved has come to nothing.
          toast.warn(said.error
                     || "That photograph could not be read. Type the script "
                        + "in, or photograph it again.");
          return;
        }
        // A READING THAT FOUND NOTHING OF A SCRIPT IS SAID OUT LOUD, for the
        // same reason an unreadable one is: the screen has just moved on its
        // own and what it moved for has come to nothing. The commonest cause
        // is the wrong photograph - the pack, the card, a receipt - and the
        // server says which in `error`.
        const found = said.parsed || {};
        if ((found.lines || []).length === 0
            && !found.patient?.name_read && !found.prescriber?.name_read) {
          toast.warn(said.error
                     || "Nothing on that photograph reads like a prescription.");
          return;
        }
        // AN EMPTY CONSOLE TAKES IT. Anything else is offered it, below.
        if (!patient && items.length === 0) takeTheShot(said);
        return;
      }
      await new Promise((r) => window.setTimeout(r, 400));
    }
    setShot((was) => (was && was.id === shotId
      ? { ...was, reading: false, state: "unreadable",
          error: "This photograph is taking too long to read. Type the script "
                 + "in, or photograph it again." }
      : was));
  }

  /** Put a reading onto the console.
   *
   *  Each part lands only where it is safe to land it. The patient is set
   *  only on an identification the server was sure of - a unique name AND
   *  date of birth - and a line is added only where the catalogue matched a
   *  product. Everything else stays on the offer beside the table, named in
   *  words, for somebody to act on.
   */
  function takeTheShot(said: Shot) {
    // Answered, so it stops being offered - whether it was taken by somebody
    // pressing a button or by an empty console taking it on arrival. The
    // strip is put back up here as well, because "Start a new script" clears
    // the console first and a new script clears the photograph with it.
    setShot(said);
    setShotTaken(said.id);
    const read = said.parsed || {};
    const lines = read.lines || [];
    const matched = lines.filter((l) => l.product_id);
    const unmatched = lines.filter((l) => !l.product_id);

    // EVERY WRITE BELOW ADDS; NONE OF THEM REPLACES.
    //
    // This is the rule the whole feature stands on. A capture moves somebody
    // else's screen - the person holding the phone cannot see what is on the
    // counter - so a reading that replaced the patient, the prescriber or the
    // lines would be a remote action that destroys work, and the first time
    // it happened mid-script the feature would be switched off for good.
    //
    // Written as functional updates rather than against `patient` and `items`
    // in scope, and not for tidiness: "Start a new script with it" clears the
    // console and takes the reading in the same breath, and the values in
    // scope are the ones from before the clear.
    if (read.patient?.id) {
      api.get<Patient>(`/api/patients/${read.patient.id}`)
        .then((p) => {
          setPatient((was) => {
            if (was) return was;         // somebody is already named: theirs wins
            setPatientQ("");
            clearPatients();
            return p;
          });
        })
        .catch(() => toast.warn("The patient this script names could not be "
                                + "opened. Choose them by hand."));
    }
    if (read.prescriber?.id) {
      setDoctorId((was) => (was === "" ? (read.prescriber?.id as number) : was));
    }

    if (matched.length) {
      // No `item_id` and no `fromRx`, exactly as `?like=` does not carry
      // them: this is a new script, and a line that remembered another one
      // would write back to it.
      setItems((all) => {
        const already = new Set(all.map((i) => i.product.id));
        const fresh = matched
          .filter((l) => !already.has(l.product_id as number))
          .map((l) => ({
            product: { id: l.product_id as number, name: l.product_name,
                       strength: l.strength,
                       dosage_form: l.dosage_form } as unknown as Product,
            quantity: l.quantity && l.quantity > 0 ? l.quantity : 1,
            dosage_instructions: l.directions_read || "",
            repeats_allowed: 0,
            repeat_interval_days: 30,
            auto_refill: false,
            // The diagnosis is not read off a photograph. A doctor's written
            // diagnosis is prose and a claim line needs an ICD-10 code, and a
            // code guessed from prose is a code the funder refuses in the
            // patient's name. The line starts on the same default a typed one
            // does.
            icd10_code: DEFAULT_DIAGNOSIS,
            // READ OFF A PHOTOGRAPH, AND SAYING SO. Until a dispenser touches
            // the line it is visibly somebody else's reading - which is the
            // whole promise of this feature, and the day a line stops saying
            // it is the day a photograph starts looking like something that
            // was typed.
            fromShot: true,
          } as DraftItem));
        return [...all, ...fresh];
      });
    }

    // THE LINES THE CATALOGUE COULD NOT PLACE ARE ASKED ABOUT, NOT ANNOUNCED.
    //
    // This used to raise a warning listing them and telling the dispenser to
    // search by hand. A script with four medicines that fills three rows does
    // look finished, so saying so mattered - but a toast says it once, to
    // somebody who then has to remember it, and gives them nothing to press.
    // Each one is now a row beside the picture carrying the closest thing on
    // the shelf and a button, or a button to put it on the shelf. The notice
    // would be the same fact a third time.
    if (!matched.length && !unmatched.length) {
      toast.warn("No medicines could be read off that photograph. The words "
                 + "it did read are shown beside the table.");
    }
    // Reload the product rows properly. The lines above are built from what
    // the reading knew - an id, a name, a strength - and the console needs the
    // whole catalogue row for a price, a schedule and what is in stock.
    void fleshOutShotLines(matched);
  }

  /** Replace each proposed line's thin product with its real catalogue row.
   *
   *  The reading returns an id and a name, which is enough to show a dispenser
   *  what was read and nothing like enough to dispense from: the price, the
   *  schedule, the pack size and what is on the shelf all live on the product.
   *  Fetched after the table is already drawn, so the lines appear at once and
   *  fill in - rather than the dispenser waiting on six more requests before
   *  seeing anything.
   */
  async function fleshOutShotLines(lines: ShotLine[]) {
    for (const line of lines) {
      if (!line.product_id) continue;
      try {
        // THROUGH `fetchProduct`, because `GET /api/products/{id}` does not
        // return a product - it returns the record page's envelope with the
        // product one level down. Called raw, as this was, `full.id` is
        // undefined, nothing matches, nothing throws, and every photographed
        // line quietly keeps the thin product it was drawn with: no price, no
        // schedule, no stock. See products.ts, which exists for this exact
        // footgun and which this call site walked straight past.
        const full = await fetchProduct(line.product_id);
        const want = line.product_id;
        setItems((all) => all.map((it) => (it.product.id === want
          ? { ...it, product: full } : it)));
      } catch {
        // Left as it was. A line showing the name that was read is still a
        // line the dispenser can see and replace; dropping it would be the
        // silent loss this whole feature is supposed to end.
      }
    }
  }

  /** What the console shows about a photograph, if anything.
   *
   *  Three situations and three different things to say, because a console
   *  that only has skeletons cannot tell "still going" from "could not read
   *  it" and a dispenser left guessing between those two reloads the page.
   *
   *    reading     - say so, and let the value cells below carry the waiting.
   *    read        - an offer, if there is already work on the table. On an
   *                  empty console the reading has already landed and this is
   *                  just the picture and a way out of it.
   *    unreadable  - the reason, in the server's own words, with whatever
   *                  text was read if any was.
   */
  /** Whether a photograph is being read into THIS empty console right now.
   *
   *  Only while the console is empty: a reading landing beside a script
   *  somebody is typing is an offer, and skeletons over a script in progress
   *  would be this screen claiming that work is about to be replaced.
   */
  const shotReading = Boolean(shot?.reading) && !patient && items.length === 0;

  /** What the script knows that the records on this console do not.
   *
   *  ADD WHEN IT IS MISSING, FILL WHEN IT IS BLANK, NEVER OVERWRITE. The
   *  reading often carries a date of birth, a membership number and an AHFoZ
   *  number that the pharmacy's own records do not - and the AHFoZ number is
   *  what the claim is adjudicated on, so a blank one is money. Writing them
   *  over something a person typed is the opposite: the paper is not
   *  automatically right, OCR reads 1969 off a handwritten 1960, and the
   *  server refuses to do it (services/capture_records). What it does instead
   *  is say that the two disagree, and somebody corrects whichever is wrong on
   *  the record itself.
   *
   *  Offered, never done on arrival. A reading is a proposal. */
  const shotKnowsMore = (() => {
    if (!shot || shot.reading || shot.state === "unreadable") return null;
    // Same rule as the asks: a reading nobody has accepted does not get to
    // write onto the patient and prescriber records of the script it is
    // sitting on top of.
    if (shotTaken !== shot.id) return null;
    const read = shot.parsed || {};
    const said = read.patient;
    const wrote = read.prescriber;
    const doc = doctors.find((d) => d.id === doctorId);
    const wants: string[] = [];
    if (patient) {
      if (!patient.date_of_birth && said?.dob) wants.push("a date of birth");
      if (!patient.medical_aid_number && said?.membership_read)
        wants.push("a membership number");
    }
    if (doc) {
      if (!doc.ahfoz_number && wrote?.ahfoz_read) wants.push("an AHFoZ number");
      if (!doc.practice_number && wrote?.practice_read)
        wants.push("a practice number");
    }
    if (!wants.length) return null;
    return { wants,
             patient_id: patient ? patient.id : null,
             doctor_id: doc ? doc.id : null };
  })();

  /** Write those onto the records, and say what actually happened.
   *
   *  The server decides field by field, so what comes back is the truth
   *  rather than what was asked for: what it filled, and what it refused to
   *  touch because the record already said something else.
   */
  async function fillFromTheShot() {
    if (!shot || !shotKnowsMore) return;
    try {
      const said = await api.post<{ message: string; filled: string[];
                                    differs: string[] }>(
        `/api/captures/${shot.id}/fill`,
        { patient_id: shotKnowsMore.patient_id,
          doctor_id: shotKnowsMore.doctor_id });
      if (said.differs?.length) toast.warn(said.message);
      else toast.ok(said.message);
      // The records have changed underneath the console, so the copies it is
      // holding are re-read rather than patched: a hand-patched copy that
      // disagrees with the row is worse than a round trip.
      if (shotKnowsMore.patient_id) {
        try {
          setPatient(await api.get<Patient>(
            `/api/patients/${shotKnowsMore.patient_id}`));
        } catch { /* the write landed; the refresh is a convenience */ }
      }
      if (shotKnowsMore.doctor_id) {
        try { setDoctors(await api.get<Doctor[]>("/api/doctors")); }
        catch { /* as above */ }
      }
    } catch (e) {
      toast.error(errorText(e, "The script's details could not be written "
                               + "onto the records."));
    }
  }

  /** Put a patient the reading offered onto the console. */
  async function takeThePatient(id: number) {
    try {
      const who = await api.get<Patient>(`/api/patients/${id}`);
      setPatient(who);
      setPatientQ("");
      clearPatients();
    } catch {
      toast.error("That patient could not be opened. Choose them by hand.");
    }
  }

  /** Put a catalogue row onto the console as this photographed line.
   *
   *  The whole row is fetched rather than built from what the reading knew: a
   *  line needs a price, a schedule and what is in stock, and a half-built
   *  product is a line that prices at nothing.
   */
  async function takeTheProduct(productId: number, line: ShotLine) {
    try {
      // `fetchProduct`, not `api.get` - see fleshOutShotLines above.
      const full = await fetchProduct(productId);
      setItems((all) => {
        if (all.some((i) => i.product.id === full.id)) return all;
        return [...all, {
          product: full,
          quantity: line.quantity && line.quantity > 0 ? line.quantity : 1,
          dosage_instructions: line.directions_read || "",
          repeats_allowed: 0,
          repeat_interval_days: 30,
          auto_refill: false,
          icd10_code: DEFAULT_DIAGNOSIS,
          // Still somebody else's reading until a cell is touched, exactly as
          // a line the reading placed on its own is.
          fromShot: true,
        } as DraftItem];
      });
      // Resolved, so it stops being asked about.
      setShotDone((was) => [...was, line.medicine_read]);
    } catch {
      toast.error("That medicine could not be opened. Search for it by hand.");
    }
  }

  /** What the console has already answered about this photograph.
   *
   *  Kept by what was WRITTEN on the line rather than by an index: the asks
   *  are rebuilt from the reading on every render, and an index would move
   *  under them the moment one was answered.
   */
  const [shotDone, setShotDone] = useState<string[]>([]);
  useEffect(() => { setShotDone([]); }, [shot?.id]);

  /** The medicine being added to the catalogue from a photographed line, so
   *  that when it is saved the quantity and directions the paper gave go onto
   *  the console with it. */
  const [shotAdding, setShotAdding] = useState<ShotLine | null>(null);

  /** EVERYTHING THE READING COULD NOT SETTLE, AS ONE QUESTION EACH.
   *
   *  This replaced three sentences of prose - "X is not on file", "Y is not on
   *  your prescriber list", "no medicine on it could be matched to the
   *  catalogue" - which between them told a dispenser what was wrong and gave
   *  them nothing to press. A reading that cannot settle something should ask
   *  about it, with its best single guess written out in full and one tap to
   *  accept, because a tap is a pharmacist's decision and a silent match
   *  would be this software guessing a strength.
   *
   *  Everything the reading DID settle is already in its field by now:
   *  `takeTheShot` sets the patient on a sure identification, the prescriber
   *  on a matched one, and every line the catalogue placed. Only what is left
   *  appears here.
   */
  const shotAsks = (() => {
    // NOTHING IS ASKED ABOUT A READING NOBODY HAS ACCEPTED YET. While the
    // strip is still offering a capture over work that is already on the
    // console, a "Use" button would write that reading onto the open script
    // behind the offer - which is the one thing the offer exists to stop.
    if (!shot || shot.reading || shotTaken !== shot.id) return [];
    const read = shot.parsed || {};
    const asks: {
      key: string; kind: string; read: string; guess: string;
      take: () => void; label: string;
      /** Why there is no guess, said quietly under the words that were read.
       *  A row with nothing offered otherwise looks like a row whose guess
       *  failed to load, and the two want completely different answers. */
      nothing: string;
    }[] = [];

    const said = read.patient;
    if (said && !patient && said.name_read) {
      const best = (said.options || [])[0];
      asks.push(best
        ? { key: "patient", kind: "Patient", read: said.name_read,
            guess: best.date_of_birth
              ? `${best.name}, born ${fmtDate(best.date_of_birth)}`
              : best.name,
            take: () => void takeThePatient(best.id), label: "Use",
            nothing: "" }
        : { key: "patient", kind: "Patient", read: said.name_read, guess: "",
            nothing: "nobody on file reads like this name",
            take: () => {
              setShotDraft({
                ...draftFrom(said.name_read),
                date_of_birth: said.dob || "",
                medical_aid_number: said.membership_read || "",
              });
              setNewPatient(true);
            }, label: "Add" });
    }

    const wrote = read.prescriber;
    if (wrote && doctorId === "" && wrote.name_read) {
      const best = (wrote.options || [])[0];
      asks.push(best
        ? { key: "prescriber", kind: "Prescriber", read: wrote.name_read,
            guess: best.ahfoz_number
              ? `${best.name} · AHFoZ ${best.ahfoz_number}` : best.name,
            take: () => { setDoctorId(best.id); setDoctorQ(""); },
            label: "Use", nothing: "" }
        : { key: "prescriber", kind: "Prescriber", read: wrote.name_read,
            guess: "", nothing: "no prescriber on file reads like this name",
            take: () => setNewDoctor({
              name: wrote.name_read,
              practice_number: wrote.practice_read || "",
              ahfoz_number: wrote.ahfoz_read || "",
              phone: "" }), label: "Add" });
    }

    for (const line of (read.lines || [])) {
      if (line.product_id || !line.medicine_read) continue;
      if (shotDone.includes(line.medicine_read)) continue;
      const best = (line.options || [])[0];
      asks.push(best
        ? { key: `line:${line.medicine_read}`, kind: "Medicine",
            read: line.medicine_read,
            guess: [best.name, best.strength, best.dosage_form]
              .filter(Boolean).join(" "),
            take: () => void takeTheProduct(best.id, line), label: "Use",
            nothing: "" }
        : { key: `line:${line.medicine_read}`, kind: "Medicine",
            read: line.medicine_read, guess: "",
            nothing: "nothing on the shelf reads like this",
            take: () => {
              setShotAdding(line);
              setNewMedicine({
                name: line.medicine_read, strength: "",
                dosage_form: "Tablet", schedule: "3", pack_size: "",
                units_per_pack: 1, unit_price: 0, cost_price: 0,
                quantity: "", batch: "", expiry: "" });
            }, label: "Add" });
    }
    return asks;
  })();

  const shotOffer = (() => {
    if (!shot) return null;
    const read = shot.parsed || {};
    const lines = read.lines || [];
    const placed = lines.filter((l) => l.product_id).length;
    const paper = shot.document_id
      ? { id: shot.document_id, file_name: "The photographed script",
          mime_type: "image/jpeg" }
      : null;
    const whoFor = read.patient?.name_read || "";

    // A READING IN FLIGHT HAS NO STRIP AT ALL.
    //
    // There was one, saying "Reading the script that was just photographed".
    // It was a second announcement of something the screen was already
    // saying better: the patient, the prescriber, the medicine box and the
    // first rows of the table all stand there as skeletons, which is what
    // waiting looks like everywhere else in this product. A sentence under
    // them repeated it in words, in a box that then vanished and was
    // replaced by a different box - two layout changes to say one thing.
    //
    // The toast stays. That is the part a dispenser who was looking at
    // another screen needs, and it is not furniture under the fields.
    if (shot.reading) return null;

    // A READING THAT FOUND NOTHING IS A FAILURE, NOT AN EMPTY SCRIPT.
    //
    // Measured on a photograph of an advert: it came back `read`, with no
    // patient, no prescriber and no lines, and the bar said "This script was
    // filled from a photograph" over a console that had been filled with
    // nothing. The server now says what it did not find; this is where that
    // sentence has to land, beside the words it did read.
    const nothingUsable = lines.length === 0 && !read.patient?.id && !whoFor
      && !read.prescriber?.name_read;

    if (shot.state === "unreadable" || nothingUsable) {
      return (
        <div className="rx-shot is-bad">
          <div className="rx-shot-body">
            <span className="rx-shot-what">
              {shot.error || read.trouble
               || "That photograph could not be read."}
            </span>
            {/* WHAT IT DID MANAGE TO READ, where it read anything. A failure
                with the words on screen is one a dispenser can work from;
                the same failure with nothing on screen is a dead end. */}
            {shot.ocr_text && (
              <p className="rx-shot-text">{shot.ocr_text.slice(0, 600)}</p>
            )}
          </div>
          {/* THE SAME COLUMN AS EVERY OTHER CARD. A photograph that could not
              be read is still a photograph, and the one thing to do with it
              belongs under it rather than beside it — the strip right next
              door lays it out that way, and two arrangements for the same
              two things is the sort of difference nobody can unsee. */}
          <div className="rx-shot-aside">
            {paper && <PaperThumb file={paper} />}
            <div className="rx-shot-aside-acts">
              <button type="button" className="btn secondary small"
                      onClick={() => void discardTheShot(false)}>
                Put it away
              </button>
            </div>
          </div>
        </div>
      );
    }

    // AN UNANSWERED READING OVER WORK THAT IS ALREADY ON THE CONSOLE. Once
    // this capture has been taken, what is on the console is partly the
    // reading itself, so it can no longer be the reason to offer it.
    const busy = shotTaken !== shot.id
      && (Boolean(patient) || items.length > 0);
    return (
      <div className={"rx-shot" + (busy ? " is-offered" : " is-taken")}>
        <div className="rx-shot-body">
          {/* THE STANDING EXPLANATION IS BEHIND THE ICON, not on the strip.
              "This script was filled from a photograph. Check every line
              against the paper." was true, important once, and furniture by
              the tenth script - and it sat on top of the one thing a
              dispenser needed to act on. A photograph being offered is a
              thing with a picture beside it and a camera mark on every line it
              filled; it does not also need announcing in a sentence.

              A capture arriving ON TOP OF OPEN WORK still gets its sentence.
              That is an event, not a description: somebody else's phone has
              just moved this screen, and the console will not touch what is
              already on it until this is answered. */}
          {busy && (
            <span className="rx-shot-what">
              A script was photographed while this one was open.
            </span>
          )}
          <span className="rx-shot-detail">
            {/* WHAT LANDED, COUNTED. What did not is asked about below, so it
                is not also said here: "no medicine could be matched" over a
                list of medicines waiting to be confirmed is the same fact
                twice, once uselessly. */}
            {placed === 0
              ? `${lines.length} medicine${lines.length === 1 ? "" : "s"} read`
              : `${placed} of ${lines.length} medicine${
                  lines.length === 1 ? "" : "s"} placed`}
            {shot.read_ms ? ` · read in ${(shot.read_ms / 1000).toFixed(1)}s` : ""}
            {" "}
            <InfoHint label="What a photographed script is">
              Every field and line here was read off the photograph beside it,
              and is marked as read off a photograph until somebody touches
              it. It is a proposal: check each line against the paper before
              dispensing. A medicine is only placed where it matched a row in
              this pharmacy&rsquo;s own catalogue — a name on its own is never
              enough, because two strengths of the same tablet sit on the same
              shelf.
            </InfoHint>
          </span>
          {read.trouble && (
            <span className="rx-shot-detail">{read.trouble}</span>
          )}
          {/* ONE QUESTION PER THING THE READING COULD NOT SETTLE, each with
              its best single guess written out and one tap to accept. What it
              did settle is already in its field and is not mentioned. */}
          {shotAsks.length > 0 && (
            <ul className="rx-shot-asks">
              {shotAsks.map((ask) => (
                <li key={ask.key}>
                  <span className="rx-shot-ask-kind">{ask.kind}</span>
                  <span className="rx-shot-ask-what">
                    {/* ONE SENTENCE ON ONE LINE. The question used to be
                        written straight into a flex column, where every bare
                        word between the elements became a row of its own:
                        "Did you mean", the name, and a question mark, three
                        lines deep, on every row. */}
                    <span className="rx-shot-ask-line">
                      {ask.guess
                        ? <>Did you mean <b>{ask.guess}</b>?</>
                        : <b>{ask.read}</b>}
                    </span>
                    <span className="rx-shot-ask-said">
                      {ask.guess ? `the paper says ${ask.read}` : ask.nothing}
                    </span>
                  </span>
                  <button type="button" className="btn secondary small"
                          onClick={ask.take}>
                    {ask.label}
                  </button>
                </li>
              ))}
            </ul>
          )}
          {/* ON FILE, AND THE PAPER KNOWS MORE. One tap, and it names what
              will be written before it is written. */}
          {shotKnowsMore && (
            <span className="rx-shot-detail">
              The script carries {shotKnowsMore.wants.join(" and ")} that{" "}
              {shotKnowsMore.patient_id && shotKnowsMore.doctor_id
                ? "these records do"
                : shotKnowsMore.doctor_id
                  ? "the prescriber's record does"
                  : "this patient's record does"} not.{" "}
              <button type="button" className="btn-link small"
                      onClick={() => void fillFromTheShot()}>
                Record {shotKnowsMore.wants.length === 1 ? "it" : "them"}
              </button>
            </span>
          )}
        </div>
        {/* THE PICTURE AT THE FAR END, WITH WHAT TO DO WITH IT UNDER IT.
            The paper is the thing being checked against, so it sits where a
            sheet of paper would — to one side, whole — and its own buttons
            belong beneath it rather than in a row of controls that also act on
            the script. */}
        <div className="rx-shot-aside">
          {paper && <PaperThumb file={paper} />}
          <div className="rx-shot-aside-acts">
            {busy && (
              <>
                <button type="button" className="btn primary small"
                        onClick={() => { takeTheShot(shot); }}>
                  Put it on this script
                </button>
                <button type="button" className="btn secondary small"
                        onClick={() => { newScript(); takeTheShot(shot); }}>
                  Start a new script
                </button>
              </>
            )}
            {/* Put away, not thrown away, once its lines are on the script.
                See discardTheShot. */}
            <button type="button" className="btn secondary small"
                    onClick={() => void discardTheShot(!busy)}>
              {busy ? "Ignore it" : "Put it away"}
            </button>
          </div>
        </div>
      </div>
    );
  })();

  /** Throw a reading away, keeping the photograph on file. */
  /** Take the photograph off the screen.
   *
   *  TWO DIFFERENT THINGS WORE ONE BUTTON, and the quiet one lost a claim's
   *  evidence. On a reading nobody accepted, "Ignore it" means the proposal
   *  was wrong and the capture is thrown away - right. On a reading whose
   *  lines are already on the script, "Put it away" means only that the
   *  dispenser is finished looking at the picture: the paper is what the
   *  script was built from, it is what the funder is owed, and discarding it
   *  because the strip was dismissed would file the claim with the generated
   *  copy alone - the exact gap this feature exists to close.
   *
   *  So `keep` hides the strip and nothing else. `shotTaken` still holds the
   *  id, which is what the dispensing sends.
   */
  async function discardTheShot(keep: boolean) {
    const was = shot;
    setShot(null);
    if (!was || keep) return;
    try {
      await api.post(`/api/captures/${was.id}/discard`, {});
    } catch {
      // The console has already let go of it, which is what the dispenser
      // asked for. The row's state is bookkeeping and not worth a message.
    }
  }

  /* Whatever was on the table, a script arriving takes it: see
     `newScript`. This is the landing point for the worklist and for the
     alter dialog's handover, so a label typed a moment ago must not be
     left holding the lines' own space. */
  async function openQueued(row: { patient_id: number | null; prescription_id: number;
                                   schedule: number }) {
    if (!row.patient_id) {
      toast.warn("That line has no patient");
      return;
    }
    setTyping(false);
    try {
      const [p, rx] = await Promise.all([
        api.get<Patient>(`/api/patients/${row.patient_id}`),
        api.get<Prescription>(`/api/prescriptions/${row.prescription_id}`),
      ]);
      setPatient(p);
      setPatientQ("");
      if (rx.doctor_id) setDoctorId(rx.doctor_id);

      // Lines the prescriber marked "do not dispense" are on the script but are
      // not to go out. Everything else is offered, and the server decides what
      // is genuinely still outstanding when the dispense is posted — it holds
      // the dispensing records and this screen does not.
      //
      // The product comes back with the item, so it is read rather than fetched:
      // a request per line here would be a fresh N+1 in the browser to answer
      // something the response already contains.
      const ready = (rx.items ?? [])
        .filter((i: any) => !i.not_dispensed && i.product)
        .map((i: any) => ({
          product: i.product,
          quantity: i.quantity ?? 1,
          dosage_instructions: i.dosage_instructions ?? "",
          repeats_allowed: i.repeats_allowed ?? 0,
          repeat_interval_days: i.repeat_interval_days ?? 30,
          auto_refill: !!i.auto_refill,
          icd10_code: i.icd10_code || DEFAULT_DIAGNOSIS,
          // Carried, because the line may already have been marked cash when
          // the script was written. Dropping it would put a medicine back on
          // the aid that somebody deliberately took off it.
          no_claim: !!i.no_claim,
          // AND HOW IT WAS BILLED. A combination claimed as its ingredients
          // last month has to come back saying so, or re-opening the script
          // quietly asserts the line went to the funder as itself - and the
          // dispenser either redoes the work or claims it the way that was
          // refused in the first place. This is also what makes a repeat keep
          // the arrangement that got it paid.
          components: (i.components ?? []).map((c: any) => ({
            product_id: c.product_id,
            name: c.name || "",
            quantity: Number(c.quantity) || 0,
            amount: Number(c.amount) || 0,
          })),
          item_id: i.id,
          gone: (i.dispensings ?? []).reduce(
            (n: number, d: any) => n + (Number(d.quantity) || 0), 0),
        }));
      if (!ready.length) {
        toast.warn("Nothing is outstanding on that script.");
        return;
      }
      setItems(ready);
      // Whether it is a draft governs what can be done with it. A draft has
      // no Rx number and the server refuses to dispense one, so if this is not
      // carried, opening a draft leads to a button that cannot work.
      setFromRx({ id: rx.id, date: (rx as any).date_prescribed, number: rx.rx_number || rx.draft_ref || `#${rx.id}`,
                  draft: rx.status === "draft", patientId: (rx as any).patient_id });
      window.scrollTo({ top: 0, behavior: "smooth" });
      // THE PRICE IS PART OF THE SCRIPT, and this is the door most of them
      // come back through: a reversed claim, a draft reopened, a queued line
      // taken off the worklist, a repeat. All four landed here at the shelf
      // price. The script is the same script and the patient is the same
      // patient, so the figure is simply the one already charged - but it
      // still goes up for a code, because the server will not let a browser
      // name a price and is right not to.
      const byHand = handSetPrices(rx);
      if (byHand.length) {
        await authoriseThePastedPrices(
          byHand, `Put back on reopening ${rx.rx_number || rx.draft_ref
                                           || "this script"}`);
      }
    } catch (e) {
      toast.error(errorText(e, "That queued line could not be opened."));
    }
  }

  /** Put a repeat that is due onto the script being written.
   *
   *  Carried across whole — the directions, the diagnosis, what is left of the
   *  repeats — because retyping them is how a repeat comes to be dispensed with
   *  different directions from the one before it, and because the claim needs
   *  the diagnosis that was on the original.
   *
   *  It is added as a fresh line rather than dispensed against the original
   *  item, so everything below still applies: the interaction screen runs, the
   *  schedule policy is enforced, and the pharmacist records their initials.
   *  Offering a repeat is not the same as waving it through.
   */
  function addDueRepeat(r: DueRepeat) {
    if (items.some((i) => i.product.id === r.product_id)) return;
    fetchProduct(r.product_id)
      .then((product) => {
        // A REPEAT THAT NEVER SAID HOW MANY STILL GOES ON THE TABLE.
        //
        // 3,643 of the live repeats at the pharmacy carry no quantity at all -
        // they came over from the previous system that way - so this is the
        // ordinary case on that drawer, not an edge. It is added at nought and
        // `blockedBecause` names the medicine until somebody types the number,
        // which is one keystroke in a cell that is already there.
        //
        // NOT `?? 1`, and not the pack size. Either would be this screen
        // answering a question only the script can answer, and a quantity
        // invented here goes out on a label and onto a claim.
        setItems((rows) => [...rows, {
          product,
          quantity: r.quantity ?? 0,
          dosage_instructions: r.dosage_instructions,
          repeats_allowed: r.repeats_left,
          repeat_interval_days: r.repeat_interval_days,
          auto_refill: false,
          icd10_code: r.icd10_code,
        }]);
        toast.ok(`${r.product} added, ${money(r.value)} was waiting`);
      })
      .catch(() => toast.error("That repeat could not be added to the script."));
  }

  /** Take the server's item ids onto the lines on screen.
   *
   *  Saving a draft replaces its items wholesale, so they come back with new
   *  ids every time. Anything on this screen still holding the old ones is
   *  holding rows that no longer exist.
   */
  function adoptIds(rx: any) {
    const byProduct = new Map<number, number>(
      (rx?.items ?? []).map((i: any) => [i.product_id, i.id]));
    setItems((rows) => rows.map((r) => ({
      ...r, item_id: byProduct.get(r.product.id) ?? r.item_id,
    })));
  }

  /** Put every hand-set price and claim this screen holds onto the script.
   *
   *  AN AUTHORISATION THAT DOES NOT REACH A LINE IS A PASSWORD SPENT FOR
   *  NOTHING, AND THE PATIENT IS CHARGED THE SHELF PRICE INSTEAD.
   *
   *  There were two ways a price reached the server and a hole between them.
   *  A script this screen creates sends the authorisation ids in its own
   *  payload; a script already on the server takes them one at a time from
   *  `setLinePrice`, which only posts when the line on screen knows its server
   *  id. A dispensing that FAILS writes the script anyway — that is deliberate,
   *  so a retry does not spend a second Rx number — but nothing then told this
   *  screen which script it had just made. Its lines still had no `item_id`,
   *  so every price set afterwards was authorised, recorded, and left behind;
   *  and the retry took the "already exists" branch, which fetches the script
   *  and sends no prices at all.
   *
   *  Observed on RX261100028, 10 November 2026: five prices were approved
   *  between 11:52:44 and 11:53:42 — prednisolone at 2.50, ciprofloxacin at
   *  10.00, a cannula at 30.00, Voltaren at 90.00, chlorpromazine at 10.00 —
   *  and the sale fourteen seconds later charged the catalogue's 0.03, 0.14,
   *  0.30, 0.90 and 0.20. Five PriceOverride rows with no line against them.
   *
   *  So the script is reconciled with the screen before any stock moves. The
   *  endpoints are the same two `setLinePrice` and `setLineClaim` use, and
   *  re-sending an authorisation already on THIS script is allowed by design
   *  (see `_hand_set_price`), because a draft is saved by replacing its items.
   *
   *  A refusal stops the dispensing. The alternative is to carry on and charge
   *  a price nobody approved, which is the failure this exists to end.
   */
  async function carryTheOverrides(rx: any, lines: DraftItem[]) {
    const byProduct = new Map<number, number>(
      (rx?.items ?? []).map((i: any) => [i.product_id, i.id]));
    const refused: string[] = [];
    for (const line of lines) {
      const itemId = byProduct.get(line.product.id);
      if (!itemId || (!line.priceOverrideId && !line.claimOverrideId)) continue;
      try {
        if (line.priceOverrideId) {
          await api.post(`/api/prescriptions/${rx.id}/items/${itemId}/price`,
                         { price_override_id: line.priceOverrideId });
        }
        if (line.claimOverrideId) {
          await api.post(`/api/prescriptions/${rx.id}/items/${itemId}/claim`,
                         { claim_override_id: line.claimOverrideId });
        }
      } catch (e) {
        refused.push(`${lineName(line.product)} (`
                     + `${errorText(e, "the authorisation was not accepted")})`);
      }
    }
    if (refused.length) {
      throw new Said(
        "Nothing has been dispensed. A price approved at the counter could not "
        + "be put on the script, and charging the shelf price instead is not "
        + `this screen's to decide: ${refused.join("; ")}`);
    }
  }

  /** What is on screen, in the shape the draft endpoints want. */
  function scriptPayload() {
    return {
      patient_id: patient?.id ?? null,
      doctor_id: doctorId === "" ? null : doctorId,
      notes: complianceNotes,
      items: items.map((i) => ({
        product_id: i.product.id, quantity: i.quantity,
        dosage_instructions: i.dosage_instructions,
        repeats_allowed: i.repeats_allowed,
        repeat_interval_days: i.repeat_interval_days,
        auto_refill: i.auto_refill, icd10_code: i.icd10_code,
        price_override_id: i.priceOverrideId ?? null,
        claim_override_id: i.claimOverrideId ?? null,
        /* Sent on every line, empty on almost all of them. The server reads
           an empty list as "bill this as itself", which is also how a
           dispenser takes the ingredients off again - there is no second
           call to delete them. */
        components: (i.components ?? []).map((c) => ({
          product_id: c.product_id, quantity: c.quantity, amount: c.amount,
        })),
      })),
    };
  }

  /** Put a half-captured script down and come back to it.
   *
   *  A pharmacist gets interrupted — the telephone, a query at the till, a
   *  delivery, and until now the only ways out of a part-typed script were to
   *  dispense it or to lose it. Drafts have existed since prescriptions did,
   *  and could be created and re-opened; there was no way to save one back, so
   *  re-opening a draft led to a screen whose only button the server refuses.
   */
  async function saveDraft() {
    if (!patient) {
      toast.error("A draft needs a patient");
      return;
    }
    setBusy(true);
    try {
      if (fromRx?.draft) {
        await api.put(`/api/prescriptions/${fromRx.id}/draft`, scriptPayload());
        toast.ok(`${fromRx.number} saved. It is waiting on the worklist.`);
        // The worklist is the thing the message points at, so it has to have
        // moved by the time somebody looks. It reloaded on a dispensing and on
        // nothing else, so a draft saved a second ago was not on the tab that
        // counts drafts, and the toast read as a promise the screen had not
        // kept.
        setWorklistNonce((n) => n + 1);
      } else {
        const rx = await api.post<any>("/api/prescriptions",
                                       { ...scriptPayload(), draft: true });
        setFromRx({ id: rx.id, date: (rx as any).date_prescribed, number: rx.rx_number || rx.draft_ref || `#${rx.id}`,
                    draft: true, patientId: (rx as any).patient_id ?? patient?.id });
        adoptIds(rx);
        toast.ok(`Saved as a ${DRAFT_SCRIPT.toLowerCase()}`);
        setWorklistNonce((n) => n + 1);
      }
    } catch (e) {
      toast.error(errorText(e, "That could not be saved."));
    } finally {
      setBusy(false);
    }
  }

  /** Turn a draft into a real script, so it can be dispensed.
   *
   *  Finalising is where the checks skipped while it was a draft happen, and
   *  where it takes its Rx number — the register is a numbered sequence and a
   *  draft must not consume one.
   */
  /* `finaliseDraft` STOOD HERE AND IS GONE. It was the "Finish capturing"
     button's handler: save the draft, promote it, stop - leaving the
     dispenser to press Finish a second time for the thing they actually
     wanted. Both halves now happen inside `dispenseTheScript`, which is the
     one place every route into a dispensing passes through, so a draft
     opened from the worklist, from the drafts tab or from a repeat all
     behave the same and none of them needs a button of its own. */

  /** Dispense, and let the counter get on with the next patient.
   *
   *  Everything below this point is bookkeeping the dispenser has already
   *  decided: the packs are picked, the initials are in, the money is settled
   *  or on its way to the till. Standing in front of a spinner while a hosted
   *  database in another city writes eleven rows is time taken from the person
   *  next in the queue.
   *
   *  So the screen clears on the keystroke and the work goes to the tray, where
   *  it is visible, named, and answered — in a toast and on the chip — whichever
   *  way it lands. A refusal puts the whole script back exactly as it was,
   *  including the packs scanned and the expiry dates read off them, and offers
   *  Try again rather than retrying anything by itself.
   */
  /** Sell the basket over the counter, as one sale and one consultation.
   *
   *  The counter used to be a separate lane holding one medicine, so a
   *  customer buying paracetamol and a cough syrup was two sales seconds
   *  apart: two rows in the register reading as two consultations, and two
   *  transactions in the cash-up. It is one basket now, and the server takes
   *  it as one.
   *
   *  Every line is checked against the jurisdiction pack before anything
   *  moves, so a basket that should never have reached here is refused whole
   *  rather than half sold.
   */
  async function sellOverTheCounter() {
    const lines = items.map((i) => ({
      product_id: i.product.id,
      quantity: i.quantity || 0,
      ...(packExpiry[i.product.id]
        ? { pack_expiry: packExpiry[i.product.id] } : {}),
    }));
    const said = items.length === 1
      ? lineName(items[0].product)
      : `${items.length} items`;
    try {
      const out = await api.post<{ sale_id: number; total: number;
                                   change_due: number }>(
        "/api/dispensing/otc", {
          lines,
          patient_id: patient?.id ?? null,
          // WHAT WAS SAID, NOT THAT A BOX WAS TICKED. The points are the
          // counselling record for a script and for a counter supply alike,
          // and the server's rule - no hand-over of a counselling pack
          // without one - is satisfied by having covered any of them.
          counselling_given: counselPoints.length > 0,
          notes: counselNotes,
          // What is being ASKED for, not what has been taken. Nothing is taken
          // here: the sale is raised pending and the front shop settles it,
          // the same as a dispensed script. The tendered amount used to be
          // computed and sent from this screen, and the server refused a cash
          // sale that was short — neither is a question this counter answers
          // any more.
          payment_method: "cash",
        });
      toast.ok(`${said} recorded. It is on the till to be paid for.`);
      // The counter is given back, and the consultation with it.
      setItems([]); aiCheck.reset();
      setCounselPoints([]); setCounselNotes("");
      clearScriptDraft();
        if (out.sale_id) {
        try {
          const sale = await api.get<Sale>(`/api/pos/sales/${out.sale_id}`);
          // The till's own receipt roll where there is one. This went straight
          // to the browser's dialog, so a pharmacy with a receipt printer got
          // a Windows dialog every time somebody bought a packet of
          // paracetamol, while the same receipt raised at the till came off
          // the roll.
          const complaint = await labelRun.sendReceipt(sale, pharmacy);
          if (complaint) toast.warn(complaint);
        } catch {
          // A receipt that will not print is not a sale that did not happen.
        }
      }
    } catch (e) {
      toast.error(errorText(e, "That sale could not be recorded."));
    }
  }

  function createAndDispense() {
    if (items.length === 0) {
      toast.error("Add a medicine first.");
      return;
    }
    // THE SCREEN PICKS THE PATH, NOT THE DISPENSER.
    //
    // A basket with nothing in it that needs a prescription is a counter sale,
    // and a counter sale is a different transaction: no script record, no
    // prescriber, its own endpoint, and a row in the pharmacy-medicine
    // register rather than a dispensing. That used to be chosen by which tab
    // somebody had clicked before they looked anything up.
    //
    // READ OFF `asAScript`, NOT THE SCHEDULES ALONE: a claim being raised or a
    // prescriber on the screen makes this a script whatever the catalogue
    // says about the medicine. Sending one down here posted a cash sale and
    // silently dropped the claim. See `asAScript`.
    if (!asAScript) {
      sellOverTheCounter();
      return;
    }
    if (!patient || doctorId === "") {
      toast.error("Select a patient and a prescriber.");
      return;
    }

    // WHAT THE TILL IS GOING TO BE ASKED FOR, SETTLED HERE.
    //
    // Only where there is a shortfall: a cash sale is the whole bill and is
    // not a figure anybody rounds, and a script a scheme covered in full
    // leaves nothing to collect. And only where the figure is not already
    // something a drawer can make — 7.40 wants nothing done to it, and a
    // dialog that opened on it would be a keystroke a day for nothing.
    //
    // Opened once per script. The answer is held in a ref and the function is
    // re-entered, so the dispensing carries on exactly as it would have.
    // THE ROUNDING PROMPT USED TO BE HERE, AND THE FIGURE WAS A GUESS.
    //
    // `dueNow` at this point is OUR estimate of the patient's share, worked
    // out from the scheme's levy and co-payment rules before the claim has
    // been anywhere. The funder has not adjudicated it. A pharmacist was
    // being asked to choose a round number for a shortfall that did not exist
    // yet, and then told afterwards - by `rounding_said` - that the real
    // figure had landed too far from the number they had already said out
    // loud to the patient.
    //
    // A shortfall is what is left AFTER the funder answers. So the prompt
    // belongs after the claim result, where the figure is theirs and final,
    // and it does not belong at all when the claim is paid in full (no
    // shortfall) or when the shortfall is already something a drawer can make.
    // `POST /api/pos/sales/{id}/rounding` applies it to the sale that exists,
    // which is the same act from the other end of the shop - and it REFUSES a
    // figure that is too far rather than silently keeping the exact one.
    //
    // See the `done:` callback below.

    // What the screen would have to become again, if this does not happen.
    const before = {
      patient, doctorId, items, fromRx, initials, idNumber, complianceNotes,
      idVerified, scriptSighted, prescriberVerified, counselPoints, counselNotes,
      scanChecks, packExpiry, payHow, agreedPay, driverId, deliverTo, deliveryFee,
      printPick, aidScheme, aidMember, aidDep, aidWhen, aidHoldReason, deliver,
      // THE PRINT TRAVELS WITH THE ATTEMPT, NOT WITH THE SCREEN. It is
      // cleared below the moment the claim event is sent, because it is
      // evidence about that one event — but a dispensing that was REFUSED is
      // not an event that happened, and the retry needs the print the
      // patient already gave. So it is snapshotted like the card fields and
      // put back on failure; without that, every retry would go on the
      // funder's bypass with nobody asked.
      print, printCheck, noPrint,
      // WHETHER THIS SCRIPT WAS OPENED TO BE CORRECTED.
      //
      // Snapshotted with everything else and for the same reason: the press
      // clears the console so the counter can start the next patient, and
      // `setCorrectingRx(null)` runs before the tray does. Read off the
      // component inside the walk, this would always have been false, and
      // the walk would have handed the medicine over a second time.
      correcting,
    };
    const said = `${fromRx?.number ?? "This script"} for ${patient.first_name} ${patient.last_name}`;

    // Cleared here, once, rather than on the way out of the request: by the time
    // the server answers, the dispenser may be three lines into the next script
    // and clearing then would take it off them.
    setFinishing(null);
    clearScriptDraft();
    refreshNextNumber();
    setItems([]); aiCheck.reset(); setFromRx(null); setCorrectingRx(null);
    setIdVerified(false); setScriptSighted(false); setPrescriberVerified(false);
    setInitials(myInitials); setIdNumber(""); setComplianceNotes("");
    setCounselPoints([]); setCounselNotes(""); setScanChecks({}); setPackExpiry({});
    setPrintPick({});
    // THE CLAIM EVENT THIS PRINT WAS TAKEN FOR HAS NOW BEEN SENT.
    //
    // Cleared here with everything else, for the same reason everything else
    // is cleared here: by the time the server answers, the dispenser may
    // already be on the next patient, and a fingerprint left on the screen is
    // one that travels on their claim. Put back by `done:` below if this
    // attempt is refused, because a refusal is not a claim event.
    theClaimEventIsOver();
    // The rounding belongs to the script that has just gone, so the next one
    // is asked for itself. Cleared here with everything else rather than in
    // the dialog, so a dispensing that is retried after a refusal keeps the
    // answer the dispenser already gave.
    setWorklistNonce((n) => n + 1);

    // A script created by a first attempt is dispensed by the second, never
    // created twice: three tries at a line with no dated stock used to make
    // three identical scripts and spend three numbers.
    let already: { id: number; rx: any } | null = fromRx ? { id: fromRx.id, rx: null } : null;

    doing.run({
      label: `Dispensing ${said}`,
      said: "Dispensed.",
      run: (say) => dispenseTheScript(before, already,
                                      (made) => { already = made; }, say),
      // "DISPENSED." IS NOT TRUE OF EVERY PRESS OF THIS BUTTON.
      //
      // A script opened through Alter whose lines have all gone out has
      // nothing to hand over: the correction is the whole errand, and
      // telling the counter it was dispensed is a lie about the one fact
      // they will act on. The walk knows which happened and the press
      // cannot, so the word comes from the result.
      saidOf: (made: any) => (made?.corrected
        ? `${made.rx_number} corrected. Nothing was dispensed - it had `
          + `already gone out.`
        : null),
      // WHETHER THE SCHEME LEFT A SHORTFALL, EVERY TIME, EITHER WAY.
      //
      // Asked for: "automatically it should be noted whether there is a
      // shortfall or not once we click Finish". Said out loud rather than left
      // to be read off a figure, because the two outcomes need different things
      // from the dispenser — one sends the patient to the till, the other sends
      // them home — and the difference between them is a number nobody is
      // looking at by the time it lands.
      //
      // The figure is the SERVER'S, after adjudication, not the estimate the
      // dialog showed while the script was being built. The estimate is worked
      // out from the scheme's terms; what the scheme actually allowed is what
      // the patient is asked for, and when those disagree it is exactly the
      // case somebody has to be told about.
      done: (made: any) => {
        if (!made?.id) return;
        const owed = patientPortion(made);
        // WHAT THE SCHEME DID, BEFORE WHAT IT COSTS.
        //
        // A refused claim and a scheme that left a levy produce the same
        // shape of toast - a figure and a sale number - and they are not the
        // same event. On a refusal the whole bill is the patient's, and a
        // dispenser who was told only "$120.96 to pay" has no way to know
        // that anything went wrong, let alone that the reason is on the bar
        // behind them and is often something they could fix and re-send.
        //
        // The lead alone, not the funder's whole sentence: a toast is four
        // seconds wide and the sentence is on the done bar, which stays.
        //
        // Only where the scheme paid NOTHING. A levy is the ordinary outcome
        // of a scheme script and `claimTrouble` reports it, correctly, as the
        // funder having paid part - said in a toast on every member who ever
        // walks in, it would train everybody to dismiss the one toast that
        // matters. A refusal, a reversal and a held claim are the three that
        // leave the whole bill with the patient.
        //
        // WHATEVER THE PATIENT SAID THEY WOULD PAY WITH. This whole callback
        // used to return at once unless the answer was "Medical aid", and a
        // claim is raised off the patient's own record whether or not anybody
        // chose that - a member who hands over cash today still has their
        // scheme billed. So the one refusal nobody chose to trigger was also
        // the one nobody was told about.
        // THE ONE CASE THE FIGURE CANNOT SAY BY ITSELF. A funder that
        // answered differently from the estimate can leave the figure the
        // dispenser rounded to further away than this pharmacy allows, and
        // then the exact figure stands. Said out loud, because the dispenser
        // has just chosen a round number and is about to tell the patient it.
        const roundingSaid = String((made as any).rounding_said ?? "").trim();
        if (roundingSaid && !(made as any).rounding) toast.warn(roundingSaid);
        const claim: any = (made as any).claim;
        const nothingCovered = claim && ["rejected", "reversed", "deferred"]
          .includes(String(claim.status));
        const trouble = nothingCovered ? claimTrouble(made) : null;

        // THE ROUNDING IS ASKED BEFORE ANY OF THE MESSAGES BELOW, AND IT WAS
        // ASKED INSIDE ONE OF THEM.
        //
        // When this moved out of the submit path on 17 November - rightly, so
        // the figure is the funder's and not our estimate - it landed inside
        // the `owed > 0.005` arm of a chain of toast branches, and inherited
        // two gates that have nothing to do with rounding:
        //
        //   `trouble`        a rejected, reversed or held claim leaves the
        //                    WHOLE bill with the patient. That is the largest
        //                    unrounded figure a counter ever sees, and it was
        //                    the one case guaranteed never to be asked about.
        //   `payHow !== aid` a member who says they will pay cash still has
        //                    their scheme billed - the comment a few lines up
        //                    says exactly that about the toast, and the
        //                    rounding sat behind the return anyway.
        //
        // Reported from the counter: "the rounding modal that should appear
        // after a shortfall that is not rounded is nolonger appearing, we've
        // been actually depening on the till operator to round."
        //
        // The question is about what the TILL will be asked for. It exists
        // whenever a sale is leaving with a figure no drawer here can make,
        // whatever the claim did and whatever the patient said they would pay
        // with. The three conditions that genuinely belong to it are the ones
        // left: a limit is set, there is something to collect, and it is not
        // already round.
        // WHOLE UNITS, NOT TEN CENTS, AND THE DIFFERENCE IS MOST SHORTFALLS.
        //
        // This asked whether the figure was already a multiple of TEN CENTS,
        // and skipped the dialog if it was. That is the wrong question where
        // this runs, and it is the reason the dialog "only shows up
        // sometimes": a shortfall of 7.40, 2.10 or 15.50 is a multiple of ten
        // cents, so the dialog stayed shut on all of them, and only an odd
        // figure like 7.43 ever opened it. Those are the common shortfalls.
        //
        // The setting's own note says what the question is: "there are no
        // coins in circulation here, so somebody has to decide between 7.40
        // and 7.00". 7.40 is not payable. Ten cents is not money here, so a
        // figure being a round ten cents means nothing to a drawer.
        //
        // So: a whole unit is payable and is left alone; anything else is
        // asked about. That is also what the limit is sized for - "a dollar
        // covers rounding down to the whole dollar, which is the common one".
        //
        // The SERVER still decides what may be offered: `RoundToTill` asks
        // /api/pos/rounding and renders what comes back, every figure inside
        // this pharmacy's own limit. This test only decides whether there is
        // a question worth asking at all, and it must not be a second,
        // stricter copy of the server's rule - which is exactly what it had
        // become.
        if (roundLimit > 0 && owed > 0.005
            && Math.round(owed * 100) % 100 !== 0 && made?.id) {
          // WHAT THAT FIGURE IS MADE OF, from the basket this request was
          // built from. The lines the dispenser took off the aid are the ones
          // priced here, on the same per-unit arithmetic the claim estimate
          // used - which matched the server to the cent on a four-line mixed
          // script, 49.00 both ways.
          const offTheAid = items.reduce(
            (n, i) => n + (i.no_claim ? lineEach(i) * (i.quantity || 0) : 0), 0);
          const settled = !!claim && !nothingCovered;
          setRoundFor({ saleId: made.id, exact: Math.round(owed * 100) / 100,
                        said: made.sale_number || "",
                        offAid: Math.round(offTheAid * 100) / 100,
                        answered: settled });
        }

        if (trouble) {
          toast.warn(`${trouble.lead} · ${money(owed)} to pay · ${made.sale_number}`);
        } else if (before.payHow !== "aid") {
          // Not a scheme script: the till does what it always did and there is
          // nothing here that the bar does not already say.
          return;
        } else if (owed > 0.005) {
          // NOW THE SHORTFALL IS REAL, SO NOW IT CAN BE ROUNDED.
          //
          // `owed` is the server's figure after adjudication - what the funder
          // actually left the patient - not the estimate the dialog used to
          // round before the claim had been anywhere.
          //
          // Three conditions, and each one removes a prompt that used to
          // appear for nothing:
          //   paid in full      there is no shortfall, so nothing to round
          //   already round     7.40 wants nothing done to it
          //   no limit set      the pharmacy has not said how far it may move
          //
          // The prompt itself is raised above, before this chain, so that a
          // refused claim and a cash-paying member are asked too.
          // WHAT THE SCHEME PAID, BEFORE WHAT IS LEFT TO COLLECT.
          //
          // Asked for from the counter: "the toast should also say how much
          // has been paid by the medical aid". It used to say only the
          // shortfall, which is the one figure a patient disputes - and a
          // dispenser who can say "the scheme paid 349, so 26 is yours"
          // settles it without opening anything. Both figures are the
          // SERVER'S, after adjudication, not the dialog's estimate.
          const paid = Math.max((made.total || 0) - owed, 0);
          toast.warn(paid > 0.005
            ? `${schemeName} paid ${money(paid)} · ${money(owed)} to pay · ${made.sale_number}`
            : `${money(owed)} to pay · ${made.sale_number}`);
        } else {
          toast.ok(`${schemeName} paid ${money(made.total)} in full · ${made.sale_number}`);
        }
      },
      // Where it goes next is the answer to "how it is paid", which was decided
      // in Finish a moment ago:
      //
      //   to the till       the sale is waiting there for the patient's share
      //   out for delivery  it is on a driver's run, and that is the screen
      //   taken here        the money is already in; there is nowhere to go
      //
      // Offered rather than taken. By the time this lands the dispenser may be
      // half way through the next patient, and moving their screen then is the
      // very thing that made them wait for a spinner in the first place.
      next: (sale: any) => {
        // A shortfall is ALREADY at the front shop. Every dispensing raises
        // its sale `status="pending"`, unconditionally, because no money is
        // taken at a dispensary — see prescriptions_router. So this button
        // does not send it anywhere and must not say that it does: it offers
        // the dispenser a walk to the till, and the patient's money is waiting
        // there whether they take the walk or not.
        //
        // The old label, "Take the $0.08 shortfall at the till", read as the
        // instruction that made it happen. A dispenser who dismissed the toast
        // had every reason to think they had dropped the money.
        if (before.payHow === "aid" && sale?.id) {
          const owed = patientPortion(sale);
          return owed > 0.005
            ? { label: "Go to till",
                go: () => navigate(`/pos?settle=${sale.id}&tab=pending`) }
            : null;
        }
        if (before.payHow === "till" && sale?.id) {
          // Offered, because the answer is about the shop rather than the
          // software: with a cashier at the front, the sale is already on their
          // pending list and this dispenser should stay where they are. Working
          // alone, this is how they finish it — and the sale then records that
          // they took the money, so nobody at the till answers for a drawer
          // they never touched.
          return { label: "Go to till",
                   go: () => navigate(`/pos?settle=${sale.id}&tab=pending`) };
        }
        if (before.payHow === "delivery") {
          return { label: "Deliveries →", go: () => navigate("/deliveries") };
        }
        return null;
      },
      // AND THE WAY BACK OUT, WHICH IS THE OTHER HALF OF "WHERE DOES THIS
      // GO NEXT".
      //
      // Asked for from the counter: a dispenser who has moved on to another
      // page and then needs to reverse what they just did had nothing to
      // press. The result bar carries both of these acts and the result bar
      // is gone the moment they navigate; the chip is not. So the same two
      // acts ride on the chip, in the two words the counter uses for them -
      // Reverse where a funder was billed, Non-Dispense where nobody was and
      // there is therefore nothing to reverse.
      //
      // The dialog is opened by `TakeItBack`, at the root, because this page
      // is exactly what has unmounted by the time the button is pressed.
      back: (sale: any) => {
        if (!sale?.id) return null;
        const claimed: number | null = sale.claim?.id ?? null;
        return {
          label: claimed ? "Reverse" : "Non-Dispense",
          go: () => takeItBack({
            saleId: sale.id,
            saleNumber: sale.sale_number || "",
            claimId: claimed,
            funder: sale.claim?.scheme_name || schemeName || "",
            // The script, so a reversal lands back on the console with the
            // lines outstanding again rather than on an empty dispensary.
            rxId: already?.id ?? null,
          }),
        };
      },
      // WHAT THE CHIP IS ABOUT, so that reversing this sale from the claim's
      // page, from the dispensing's page or from the console's own bar takes
      // the chip away too. A chip still offering Go to till for a sale that
      // has been withdrawn is an offer to collect money nobody owes.
      about: (sale: any) => bagName(sale?.id),
      undo: () => {
        // Back exactly as it was, down to the packs already scanned.
        setPatient(before.patient); setDoctorId(before.doctorId); setItems(before.items);
        setFromRx(already ? { id: already.id, number: already.rx?.rx_number ?? before.fromRx?.number ?? `#${already.id}`,
                              draft: false,
                              // The patient this undo is restoring, not the one
                              // on screen now: the link must go back pointing
                              // at the same person it pointed at before.
                              patientId: already.rx?.patient_id ?? before.patient?.id }
                          : before.fromRx);
        setInitials(before.initials); setIdNumber(before.idNumber);
        setComplianceNotes(before.complianceNotes); setIdVerified(before.idVerified);
        setScriptSighted(before.scriptSighted); setPrescriberVerified(before.prescriberVerified);
        setCounselPoints(before.counselPoints); setCounselNotes(before.counselNotes);
        setScanChecks(before.scanChecks); setPackExpiry(before.packExpiry);
        // `payHow` is derived now, so what is put back is what it is derived
        // FROM. Restoring it directly would have been restoring a reading.
        setDeliver(before.deliver); setDriverId(before.driverId);
        setAgreedPay(before.agreedPay ?? "");
        setAgreedTouched(Boolean(before.agreedPay));
        setDeliverTo(before.deliverTo); setDeliveryFee(before.deliveryFee);
        setPrintPick(before.printPick); setAidScheme(before.aidScheme);
        setAidMember(before.aidMember); setAidDep(before.aidDep);
        // Back exactly as it was includes the card: held, so the fill from
        // the record cannot reach in and change one of these three back.
        setAidTouched(true);
        setAidWhen(before.aidWhen); setAidHoldReason(before.aidHoldReason);
        // AND THE PRINT, because this attempt did not happen. The patient
        // gave it for a claim that was refused before it reached the funder,
        // and asking them to put their finger down again for the retry —
        // when the first impression is still good and still theirs — is the
        // screen punishing somebody for our own refusal.
        //
        // Safe beside the card fields above because the optimistic clear
        // does not touch them: they go back to the values they already hold,
        // so the effect keyed on them does not re-run and cannot clear this
        // again. If that ever stops being true, this restore has to move
        // behind the effect rather than beside it.
        setPrint(before.print); setPrintCheck(before.printCheck);
        setNoPrint(before.noPrint);
        setWorklistNonce((n) => n + 1);
      },
    });
  }

  /** The dispensing itself, run from the tray. */
  async function dispenseTheScript(
    before: any,
    already: { id: number; rx: any } | null,
    remember: (made: { id: number; rx: any } | null) => void,
    /** Says what is being waited for, while it is being waited for.
     *  Defaulted, so every other caller of this is untouched. */
    say: (what: string) => void = () => {},
  ) {
    const { patient, doctorId, items, complianceNotes, scanChecks, packExpiry,
            payHow, correcting } = before as {
      patient: Patient; doctorId: number | ""; items: DraftItem[];
      complianceNotes: string;
      scanChecks: Record<number, string>; packExpiry: Record<number, string>;
      payHow: string;
      correcting: boolean;
    };
    {
      // A queued script is dispensed as itself. Capturing it again would leave
      // the original waiting in the queue for ever, which is exactly what used
      // to happen: the worklist never went down however many people you served.
      say(already ? "Reading the script…" : "Writing the script…");
      // `let`, because a table altered at the counter corrects the script
      // below and this has to be read back afterwards - see the alter walk.
      /** A brand new script from what is on the table.
       *
       *  ONE DEFINITION, TWO CALLERS. The second is the fall-back below: a
       *  console still holding an old script number whose medicines are not
       *  on that script takes a number of its own rather than refusing. Two
       *  copies of this payload is how one of them comes to be missing a
       *  field - which is exactly what happened to `components`. */
      /** The table as the server takes it. ONE MAPPER, THREE CALLERS.
       *
       *  AND IT READS THE SNAPSHOT, NEVER THE SCREEN. `scriptPayload` reads
       *  component state, which is right where it is called - from a button,
       *  with the console in front of the dispenser. This walk runs in the
       *  TRAY, after the screen has been cleared on the keystroke so the
       *  counter can start the next patient. Calling `scriptPayload` from
       *  here would have read an empty table: a draft saved with no lines,
       *  and then finalised. */
      const tableAsLines = () => items.map((i) => ({
        product_id: i.product.id, quantity: i.quantity,
        dosage_instructions: i.dosage_instructions,
        repeats_allowed: i.repeats_allowed,
        repeat_interval_days: i.repeat_interval_days,
        auto_refill: i.auto_refill, icd10_code: i.icd10_code,
        price_override_id: i.priceOverrideId ?? null,
        claim_override_id: i.claimOverrideId ?? null,
        /* HOW THE LINE IS BILLED, ON THE PATH THAT ACTUALLY BILLS IT.
           The call every ordinary dispensing makes - capture a script and
           finish it in one go - was the only one of three that built this
           payload without `components`. The screen showed "Billed to the aid
           as 2 ingredients", the save path and the re-open path both carried
           them, and this one dropped them silently, so the claim went out
           under the combination's own code every time. Measured on
           production, 16 December 2026: nought `claim_components` rows in
           the whole database against a feature that had shipped for weeks,
           and an AMLOTEL claim on FMH refused carrying 12956 - this
           pharmacy's own catalogue number, which First Mutual do not
           publish. `prescriptions_router._bill_as_components` reads an empty
           list as "bill this as itself", which is exactly what a missing
           field looks like. */
        components: (i.components ?? []).map((c) => ({
          product_id: c.product_id, quantity: c.quantity, amount: c.amount,
        })),
      }));

      const writeANewScript = () =>
        api.post<Prescription>("/api/prescriptions", {
          patient_id: patient.id, doctor_id: doctorId,
          items: tableAsLines(),
        });

      let rx = already
        ? await api.get<Prescription>(`/api/prescriptions/${already.id}`)
        : await writeANewScript();

      // A DRAFT IS FINISHED ON THE WAY THROUGH, NOT BY A SECOND BUTTON.
      //
      // The server refuses to dispense a draft - rightly: a draft has no Rx
      // number and the register is a numbered sequence. That refusal used to
      // be worked around on the screen, with a "Finish capturing" button the
      // dispenser had to find and press before the one they wanted. Here it
      // is one step of the walk, so a draft reached from the worklist, from
      // a repeat, or from the drafts tab all behave the same.
      //
      // The table goes up FIRST. `finalise` promotes whatever the draft
      // holds, and what the draft holds is whatever was saved last - so
      // without this, a line added since the draft was opened would be
      // finished out of existence.
      if ((rx as any).status === "draft") {
        say("Finishing the script…");
        await api.put(`/api/prescriptions/${rx.id}/draft`, {
          patient_id: patient.id,
          doctor_id: doctorId === "" ? null : doctorId,
          notes: complianceNotes ?? "",
          draft: true,
          items: tableAsLines(),
        });
        rx = await api.post<Prescription>(
          `/api/prescriptions/${rx.id}/finalise`, {});
        setFromRx({ id: rx.id, date: (rx as any).date_prescribed,
                    number: rx.rx_number || `#${rx.id}`, draft: false,
                    patientId: (rx as any).patient_id ?? patient.id });
        adoptIds(rx);
        setWorklistNonce((n) => n + 1);
      }

      // AN OLD NUMBER WITH NONE OF ITS MEDICINES ON IT IS A NEW SCRIPT.
      //
      // The console goes on holding `fromRx` after a failed claim, a
      // reversal, or a dispensing somebody then cleared and started over on.
      // When the medicines on the table are not that script's, every join
      // below misses and the dispenser was told "None of the lines on screen
      // are on that script any more. Reopen it and try again." - which is
      // true, useless, and in front of a patient. Their way out was to copy
      // the lines, press New script, and paste them back.
      //
      // So the console takes a number of its own and carries on. Nothing is
      // lost and nothing is guessed: a script that shares NOTHING with the
      // table is not the script being dispensed, and the old one is left
      // exactly as it was.
      //
      // DELIBERATELY "NOTHING IN COMMON" AND NOT "ANYTHING CHANGED". A
      // dispenser correcting one line of six is still working on that
      // script, and `/revise` above is what writes those corrections back.
      // Taking a new number for an edit would scatter one script across two.
      let startedFresh = !already;

      // A CANCELLED SCRIPT IS NOT A SCRIPT TO DISPENSE AGAINST.
      //
      // "Not dispensed" cancels the script - `non_dispense` deletes the
      // dispensings, hands the repeat back and sets the status, which is
      // the right undo. But the console goes on holding that script, so
      // dispensing again went out against a cancelled record.
      //
      // It did not even fail cleanly. The walk got as far as putting the
      // authorised prices on, and `set_a_line_price` is the one endpoint
      // that checks: "This script is cancelled. Its prices are what it was
      // dispensed at." Reported at 09:45 on 18 December as - exactly - "why
      // are we getting this error after non dispensing and then dispensing
      // again, everything the same, except the authorisation code". Nothing
      // about the second attempt was wrong. The script under it was.
      //
      // So it takes a new number, the way it already does for a script that
      // shares none of its medicines. The cancelled one keeps its record of
      // having been cancelled, which is the whole reason "not dispensed"
      // writes one.
      //
      // DELIBERATELY ONLY `cancelled`. A script that is `dispensed` and
      // being dispensed again is a repeat, and repeats have their own route
      // through this screen; taking a number from one would scatter a
      // patient's supply across two records.
      if (already && String((rx as any).status || "") === "cancelled") {
        const wasCalled = (rx as any).rx_number || `#${rx.id}`;
        rx = await writeANewScript();
        startedFresh = true;
        adoptIds(rx);
        toast.ok(`${wasCalled} was cancelled when it was marked not `
                 + `dispensed, so these lines have gone on `
                 + `${rx.rx_number ?? `#${rx.id}`} instead.`);
      }

      if (already && (rx.items ?? []).length > 0) {
        const onTheScript = new Set((rx.items ?? []).map((i: any) => i.product_id));
        const sharesNothing = !items.some((r) => onTheScript.has(r.product.id));
        if (sharesNothing) {
          const wasCalled = (rx as any).rx_number || `#${rx.id}`;
          rx = await writeANewScript();
          startedFresh = true;
          toast.ok(`None of these medicines were on ${wasCalled}, so they have `
                   + `gone on ${rx.rx_number ?? `#${rx.id}`} instead. `
                   + `${wasCalled} is untouched.`);
        }
      }
      // Which of the script's lines to dispense, resolved against the server's
      // OWN item ids rather than against ids this screen is holding.
      //
      // It used to send `i.item_id`, captured when the script was opened. Every
      // save of a draft replaced its items wholesale — the endpoint deleted
      // and re-added them, so they came back with new ids — and finishing a
      // draft went through that same save. So the moment somebody pressed
      // Hold, every id on this screen was stale, the
      // `.filter(Boolean)` quietly dropped the lot, and the dispense posted an
      // empty list. The server answered "No valid items selected", which is
      // true and reads as though the dispenser had chosen nothing.
      //
      // THAT ENDPOINT RECONCILES BY PRODUCT NOW and a kept line keeps its id,
      // so the ids are no longer thrown away on every save. The join below
      // stays as it is: it was right for more reasons than that one, it is
      // what lets a line swapped at the counter be found at all, and a join
      // that only works while a second endpoint keeps a promise is a join
      // waiting to break. See `prescriptions_router.save_draft`, which also
      // records what the delete-and-rebuild cost: mark 88868388, a 500 at a
      // counter on a foreign key to `price_overrides`.
      //
      // Matching on the product is stable across all of that, and still honours
      // a line the dispenser took off the screen. Products are unique on a
      // script here: `addItem` refuses a second line for the same one.
      // The script exists from here on, whatever happens to the dispensing.
      //
      // It was created and then dispensed as two steps, and a refusal in the
      // second left the first behind: a saved, undispensed script, on the
      // worklist, with a number taken. Pressing Dispense again created another.
      // Three tries at a line with no dated stock made three identical scripts
      // for one patient and spent three numbers. The screen now takes the saved
      // script as its own, so a retry dispenses that one, and the worklist
      // shows the one script that is genuinely still waiting.
      // THE SCRIPT THIS ATTEMPT CREATED, so a refusal can give its number
      // back. Null where the script was already on the worklist: that one is
      // somebody else's record and was not taken for this attempt.
      const mine: { id: number } | null = startedFresh ? { id: rx.id } : null;
      if (startedFresh) {
        // Remembered, so a Try again dispenses this script rather than making
        // another one for the same patient.
        remember({ id: rx.id, rx });
        // AND TAKEN ONTO THE SCREEN WITH IT. Without these two the console
        // went on holding a script with no id and lines with no `item_id`,
        // so a price set after a failed dispensing had nowhere to go — see
        // `carryTheOverrides`, which is the belt to this pair of braces.
        setFromRx({ id: rx.id, number: rx.rx_number ?? `#${rx.id}`, draft: false,
                    patientId: (rx as any).patient_id ?? patient.id });
        adoptIds(rx);
      }
      // EVERYTHING FROM HERE CAN FAIL, AND A FAILURE MUST NOT KEEP THE NUMBER.
      //
      // A script is written and then dispensed as two calls, so a refusal in
      // the second used to leave a numbered, undispensed script behind. The
      // dispenser - whose intention has not changed - pressed Dispense again
      // with the same medicines on screen and was told the lines do not
      // belong to that script. They were being asked to do paperwork about a
      // number they never chose, in front of a patient, for a dispensing that
      // never happened.
      //
      // `DELETE /unused` gives the number back, and refuses to if anything at
      // all happened against the script - stock out, a sale, a claim. So this
      // cannot throw away a record, only a scrap.
      //
      // The original refusal is re-thrown untouched: the dispenser needs to
      // know why it failed, and the number going back is housekeeping they
      // should never have to think about.
      try {
      // WHOSE SCRIPT IT IS, ASKED OF THE SERVER, BEFORE ANY STOCK MOVES.
      //
      // The braces to the effect that releases a script on a patient change.
      // That effect stops this arising; this stops it mattering if it ever
      // arises again, because the cost is a supply, a sale and a claim raised
      // against one person while another person's name is on the bag.
      //
      // It is checked against `rx.patient_id` - the server's own answer about
      // the script it just handed back - and not against anything this screen
      // was holding, which is the half that was wrong.
      const owner = (rx as any).patient_id;
      if (owner && owner !== patient.id) {
        throw new Said(
          `${rx.rx_number || `Script #${rx.id}`} is not ${patient.first_name} `
          + `${patient.last_name}'s script, so nothing was dispensed. It belongs `
          + `to another patient. Open it from the worklist if that is the person `
          + `being served.`);
      }
      // THE TABLE IS ALLOWED TO HAVE BEEN ALTERED, AND THIS IS WHERE IT SAYS SO.
      //
      // Matching the screen to the script BY PRODUCT is right for everything
      // the comment above describes, and wrong for exactly one thing: a
      // dispenser who opened a script and then changed the medicine on a row.
      // The row still names the line it came from, the line still names the
      // old medicine, and by product they have nothing in common - so the
      // whole dispensing was refused with "none of the lines on screen are on
      // that script any more", about a script that is open in front of them,
      // with its own number, which they were in the middle of correcting.
      //
      // Nothing has gone out at this point, so there is nothing to put back:
      // what the script needs is to be told what the dispenser decided. Each
      // altered row is corrected through `/alter`, the endpoint that exists
      // for this and that records who and why - so the script keeps its
      // number, the trail says what changed, and the stock that moves at
      // Finish is the stock on screen.
      // EVERY DIFFERENCE, NOT ONLY A SWAPPED MEDICINE.
      //
      // This used to look for one thing: a row whose product no longer
      // matched the line it came from. A changed QUANTITY, changed
      // DIRECTIONS, a corrected DIAGNOSIS, a line taken off the aid and -
      // worst of all - a medicine ADDED to the table were held on the screen,
      // shown to the dispenser, and never sent anywhere. The join below then
      // matched the screen to the script by product and dispensed the
      // SCRIPT's own figures, so after reversing a claim and correcting it
      // the second claim went out carrying the first claim's lines. An
      // addition was not even reported: with one unedited row left on the
      // table `selected` was non-empty, so the refusal never fired and the
      // added medicine was silently dropped.
      //
      // Measured on production, 16 December 2026: 250 claims reversed since
      // 14 November, 175 scripts behind them, and `script_changes` holding 40
      // rows in total - nought of them a quantity, a direction, a diagnosis or
      // a supply day. A month of people correcting things at a counter, and
      // one medicine swap reached a script.
      //
      // ONE CALL AND ONE CODE. `require_step_up` issues a fresh, single-use
      // grant, so a loop over `/alter` asks for a PIN per line with a patient
      // waiting. `/revise` takes the table as it stands and is one decision.
      const lineById = new Map<number, any>(
        (rx.items ?? []).map((i: any) => [i.id, i]));
      // COMPARED AGAINST WHAT THE SCREEN WAS FILLED WITH, NOT THE RAW ROW.
      //
      // `openQueued` loads a line as `i.icd10_code || DEFAULT_DIAGNOSIS` and
      // `i.quantity ?? 1`, so a script line holding neither arrives on the
      // table holding both. Comparing the table with the raw row would then
      // call every untouched line corrected - and on this estate that is not
      // an edge case: 335,586 of 337,586 script lines carry NO diagnosis at
      // all, so 99.4% of reopened scripts would have asked for a step-up code
      // at Finish for a correction nobody made. A password demanded for
      // nothing is how people learn to type passwords without reading.
      //
      // So this reads a line exactly the way the loader does. An untouched
      // row is identical; a diagnosis somebody actually typed still differs.
      const asLoaded = (was: any) => ({
        quantity: Number(was.quantity ?? 1),
        directions: String(was.dosage_instructions ?? ""),
        diagnosis: String(was.icd10_code || DEFAULT_DIAGNOSIS).toUpperCase(),
        offAid: !!was.no_claim,
      });
      const same = (r: DraftItem) => {
        const was = r.item_id ? lineById.get(r.item_id) : undefined;
        if (!was) return false;            // an added row is never "the same"
        const had = asLoaded(was);
        return was.product_id === r.product.id
          && had.quantity === Number(r.quantity ?? 1)
          && had.directions === String(r.dosage_instructions ?? "")
          && had.diagnosis === String(r.icd10_code || DEFAULT_DIAGNOSIS)
                                 .toUpperCase()
          && had.offAid === !!r.no_claim;
      };
      const changed = items.filter((r) => !same(r));
      // A SCRIPT THIS ATTEMPT JUST WROTE HAS NOTHING TO RECONCILE, AND
      // RECONCILING IT DUPLICATED EVERY LINE.
      //
      // `adoptIds` above is a `setItems` call - React state, applied on the
      // next render - and this walk is reading the SNAPSHOT it was handed.
      // So on a freshly created script every row still has no `item_id`,
      // `same()` calls all of them changed, and `/revise` was asked to
      // reconcile a table whose rows it could not match: it added each one
      // again. One medicine typed became two identical lines, and a USD 1.00
      // script was claimed as USD 2.00.
      //
      // Shipped in 1.8.218 and found at the counter the same morning. The
      // server will not duplicate a product any more either - see
      // `revise_script`, which matches an unidentified row by product before
      // adding - and this is the other half: there is nothing to correct on
      // a script that was written from this exact table a moment ago.
      // A SCRIPT THAT HAS ALREADY SUPPLIED SOMETHING IS NOT A DEAD END.
      //
      // `/revise` refuses outright when any line on the script has gone out,
      // and that refusal is RIGHT: medicine left the shelf, the register
      // says so, and rewriting the script as a whole would contradict a
      // record that is already written.
      //
      // What was wrong is what happened next. The refusal reached the
      // counter as a red sentence naming two ways out - correct the line, or
      // reverse the dispensing - and offering neither, with a patient
      // waiting. Photographed on 17 December 2026 at 12:53, one minute after
      // the dispenser had already hit a different refusal on the same
      // script.
      //
      // THERE IS ONLY ONE WAY OUT THAT NEEDS NO DECISION FROM ANYBODY. The
      // corrections on the table cannot go onto a script that has supplied -
      // so they go onto a new one, which is what the dispenser would have
      // done by hand: copy the lines, press New script, paste them back.
      // The console does it instead and says which number it used.
      //
      // DELIBERATELY NOT A CHOICE DIALOG. "Correct the line itself" is
      // `/alter`, one line and one code at a time, and it is still there on
      // the script for somebody who wants it later. Asking a dispenser to
      // pick between two routes at the moment they are trying to serve
      // somebody is the same interruption in a politer coat.
      //
      // The old script is untouched - that is the point of taking a new
      // number rather than forcing the correction through.
      if (changed.length && !startedFresh) {
        const done = await guarded(
          "script.alter",
          (token) => api.post(`/api/prescriptions/${rx.id}/revise`, {
            // THE WHOLE TABLE, not only the rows that differ. The server
            // reads each row's components as "this is how the line is billed
            // now", and an empty list is how a dispenser takes the
            // ingredients off again - so a row left out would be a row whose
            // billing arrangement silently survived being cleared.
            lines: items.map((r) => ({
              item_id: r.item_id ?? null,
              product_id: r.product.id,
              quantity: Number(r.quantity || 0) || 1,
              dosage_instructions: r.dosage_instructions ?? "",
              icd10_code: r.icd10_code ?? "",
              no_claim: !!r.no_claim,
              components: (r.components ?? []).map((c) => ({
                product_id: c.product_id, quantity: c.quantity,
                amount: c.amount,
              })),
            })),
            reason: "Corrected at the counter before dispensing",
          }, token),
          `${rx.rx_number || "This script"}: `
          + `${changed.length} line${changed.length === 1 ? "" : "s"} corrected`,
        );
        // CANCELLING THE CODE STOPS THE DISPENSING, AND SAYS SO.
        //
        // Without this the walk carried on, the script still held the old
        // lines, and the join below dispensed them - so a dispenser who
        // decided not to authorise the correction would have had the
        // UNCORRECTED script dispensed and claimed, which is the one outcome
        // nobody chose.
        if (done === CANCELLED) {
          throw new Said(
            `The correction was not authorised, so nothing was dispensed. `
            + `${rx.rx_number || "The script"} is unchanged.`);
        }
        // THE WHOLE "PUT IT ON A NEW SCRIPT" FALLBACK HAS GONE, with the
        // refusal that made it necessary.
        //
        // `/revise` used to turn away any script that had dispensed
        // anything, so the console copied the corrected table onto a NEW
        // script - and could not even do that when the medicines were among
        // the ones already supplied, because a new script has new line ids
        // and nothing downstream would have seen the first supply. That
        // last case was the dead end photographed at the counter on
        // 31 December 2026: "AMOXICILLIN, SALBUTAMOL, DICLOFENAC have
        // already been dispensed on RX261100005, so nothing was dispensed
        // now."
        //
        // The server corrects a supplied line properly now - the stock
        // moves both ways, the sale line is put right and the funder's copy
        // is raised - so the script keeps its number and there is nothing
        // to route around. See `_correct_one_line`.
        //
        // AND READ BACK, because `selected` below joins on the script's own
        // products and the script has just changed under it. Without this
        // the join misses and a correct script is refused.
        rx = await api.get<Prescription>(`/api/prescriptions/${rx.id}`);
        adoptIds(rx);
        // AND THE TABLE IS NO LONGER BEING ALTERED - IT HAS BEEN.
        //
        // Cleared here and not left to the console clearing on success,
        // because a dispensing that fails AFTER this point leaves the screen
        // up: without this it would go on saying "is being altered" about a
        // correction that is already written, and pressing Dispense again
        // would read as though it were going to write it a second time.
        setItems((rows) => rows.map((r) => (r.alteredFrom
          ? { ...r, alteredFrom: undefined } : r)));
      }

      // EVERY AUTHORISED PRICE REACHES THE SCRIPT, AND ONLY NOW.
      //
      // THIS USED TO RUN BEFORE THE CORRECTION ABOVE, AND THAT IS THE WHOLE
      // OF "That price authorisation was given for a different medicine."
      // A dispenser swaps A for B, agrees a price for B, presses Finish - and
      // the price was posted to a line the script still said was A. The
      // server refused it, correctly, and the refusal named a rule the
      // dispenser had not broken.
      //
      // After the swap has been written, the line holds B and the
      // authorisation is for B. Still before any stock moves, which is the
      // property this call had to keep.
      await carryTheOverrides(rx, items);

      const onScreen = new Set(items.map((i) => i.product.id));
      /** WAS THIS SCRIPT OPENED TO BE CORRECTED, RATHER THAN DISPENSED?
       *  Read once, because the state is cleared on the keystroke and this
       *  walk runs in the tray afterwards. */
      const puttingRight = correcting;
      const selected = (rx.items ?? [])
        .filter((i: any) => onScreen.has(i.product_id))
        // A CORRECTION DOES NOT HAND THE MEDICINE OVER AGAIN.
        //
        // Opened through Alter, Finish means "write what I have changed".
        // The lines that have already gone out are the reason the dispenser
        // is here; dispensing them a second time would put the same
        // medicine in a second bag and claim it twice. Lines that have NOT
        // gone out are still handed over - a script with three supplied
        // lines and one to follow is corrected and the fourth goes out in
        // the same press.
        //
        // Only when correcting. An ordinary `?rx=` open of a part-supplied
        // line is a genuine second supply - the balance that came in on the
        // van - and must go on working exactly as it did.
        .filter((i: any) => !(puttingRight
                              && ((i.dispensings?.length ?? 0) > 0)))
        .map((i: any) => i.id);
      // NOTHING LEFT TO HAND OVER, AND THAT IS A SUCCESS.
      //
      // A fully dispensed script opened through Alter and corrected has no
      // medicine to give: the correction IS the errand. This used to fall
      // through to the refusal below and report the whole press as a
      // failure, with the correction already written - so the screen said
      // nothing had happened when something had.
      if (puttingRight && !selected.length) {
        return { corrected: true,
                 rx_number: (rx as any).rx_number || `#${rx.id}` };
      }
      if (!selected.length) {
        // WHAT IS ACTUALLY IN THE WAY, named. "Reopen it and try again" is no
        // help when the reason is a medicine added to the table that the
        // script has never held - reopening loses the work and changes
        // nothing. A swap is corrected above; an addition cannot be, because
        // there is no way to add a line to a finished script.
        // AN ADDITION IS NO LONGER A DEAD END, so this no longer says it is.
        //
        // It used to read "a medicine cannot be added to a script that is
        // already finished. Take it off here and dispense it on its own, or
        // capture a fresh script." That was true of the endpoints that
        // existed and false about what the counter needed, and it was only
        // ever SEEN when every row was new - with one old row left on the
        // table the addition was dropped in silence. `/revise` above adds the
        // line, so reaching here now means the revision itself did not
        // happen.
        const added = items.filter((r) => !r.item_id);
        throw new Said(
          added.length
            ? `${added.map((r) => r.product.name).join(", ")} `
              + `${added.length === 1 ? "is" : "are"} still not on `
              + `${rx.rx_number || "that script"}, so nothing was dispensed. `
              + `The correction did not reach the script - try Finish again.`
            : "None of the lines on screen are on that script any more. "
              + "Reopen it and try again.");
      }
      // WHICH LINES ARE NOT GOING TO THE AID, keyed exactly as `selected` is.
      //
      // By product, off `rx.items`, and not off each row's own `item_id` -
      // which is only trustworthy immediately after the server handed it over,
      // and a stale one here would name a line the server does not recognise.
      // The server ignores an id it was not asked to dispense, so a stale id
      // fails by leaving a medicine ON the aid, which is the wrong direction
      // for a billing decision to fail in. Derived from the same source as
      // `selected`, every id in this set is one the server will be looking at.
      //
      // A medicine listed TWICE on one script - two strengths through a taper,
      // a split supply - cannot be told apart by product, so both copies
      // follow the same choice. The same limitation `selected` has had all
      // along, and the Finish list shows one row per line so the dispenser can
      // see that both moved.
      //
      // Sent on every claiming script, even when nothing is off the aid: the
      // server reads an empty list as "the dispenser looked and put none of
      // them on the till", which is what clears a flag somebody set earlier
      // and then changed their mind about. Null - the field left off - is what
      // means "no opinion", and that is for a build that does not know about
      // this at all.
      const offAidProducts = new Set(
        items.filter((i) => i.no_claim).map((i) => i.product.id));
      const notOnAid = (rx.items ?? [])
        .filter((i: any) => onScreen.has(i.product_id)
                            && offAidProducts.has(i.product_id))
        .map((i: any) => i.id);
      // THROUGH `guarded`, BECAUSE A LOT TAKEN OUT OF TURN NEEDS A SUPERVISOR.
      //
      // The server answers 428 to ask for one, and this is the call that
      // carries the chosen lots. Without this the dispensing would fail with
      // a raw error at the Finish button — the point at which somebody has
      // done all the work and a patient is waiting.
      //
      // An ordinary dispensing never sees the dialog: with no lot named, or
      // one naming the lot the rotation would have taken anyway, the server
      // does not ask.
      /* WHAT THIS BRANCH CAN ACTUALLY HAND OVER.
       *
       *  THE SERVER HAS ALWAYS BEEN ABLE TO DO THE RIGHT THING HERE AND WAS
       *  NEVER TOLD. `dispense` reads `body.supply` per line and falls back
       *  to the full quantity when it is absent - and this screen has never
       *  sent it. So the branch of that handler which hands over what there
       *  is, records the balance as a to-follow and gives the patient a
       *  promise has been unreachable code since the day it was written.
       *  Four to-follows exist at the live pharmacy against twenty thousand
       *  dispensed lines, and those four came from a button inside a drawer
       *  nobody pulls.
       *
       *  What happened instead: the whole script was refused with the
       *  patient standing there, because the shelf could not cover one line
       *  of four.
       *
       *  KEYED OFF `rx.items`, EXACTLY AS `selected` IS, and for the reason
       *  given there - a row's own `item_id` is only trustworthy in the
       *  instant after the server handed it over, and a stale one here would
       *  name a line the server does not recognise. Matching by product is
       *  the same join `selected` makes, so the two cannot disagree.
       *
       *  Capped at the line quantity and never below nought, so this can
       *  only ever REDUCE what is asked for: a wrong shelf figure cannot
       *  dispense more than was written. Lines the shelf covers are left out
       *  of the map entirely, so an ordinary script sends `{}` and behaves
       *  exactly as it always has.
       */
      const wantByProduct = new Map<number, { want: number; have: number;
                                              name: string }>();
      for (const it of items) {
        wantByProduct.set(it.product.id, {
          want: Number(it.quantity || 0),
          have: shelfHere(it.product as any) ?? 0,
          name: it.product.name,
        });
      }
      const canSupply: Record<number, number> = {};
      const owedNow: { name: string; short: number }[] = [];
      for (const line of (rx.items ?? []) as any[]) {
        const asked = wantByProduct.get(line.product_id);
        if (!asked) continue;
        if (asked.want > asked.have) {
          const give = Math.max(0, Math.min(asked.have, asked.want));
          canSupply[line.id] = give;
          owedNow.push({ name: asked.name, short: asked.want - give });
        }
      }

      // SENT ONCE, OR TWICE ON PURPOSE.
      //
      // The server refuses a bag whose script is already sitting at the till
      // unpaid, and names the sale that is in the way. That refusal is a
      // prediction, not a rule: a further supply hours later - a balance that
      // came in on the van, a part-supply the patient came back for - is a
      // real second bag. So it is put to the dispenser, and `send_anyway`
      // carries their answer. Inside two minutes the server says nothing at
      // all and returns the first sale, because a press arriving twice is not
      // a decision worth asking about.
      // THE THREE SECONDS ARE HERE AND THEY BELONG TO THE FUNDER.
      // The claim is raised inside this request - measured at 3176ms
      // average and 7673ms at worst against their estate - so naming who
      // is being waited for is the difference between a counter watching
      // a spinner and a counter bagging the medicine.
      // THE SOCIETY'S NAME, NOT THE FUNDER ROW'S. "First Mutual Health" is
      // what a counter and a patient both call them; "Fmh Zwl Manual" is
      // our filing. Only where a claim is actually going - a cash sale has
      // nobody to wait for and should not be told it is waiting.
      const aid = (payHow === "aid" && patient?.medical_aid)
        ? (patient.medical_aid.society || patient.medical_aid.name) : "";
      say(aid ? `Asking ${aid} to settle the claim…`
              : "Finishing the sale…");
      const sendBag = (anyway: boolean) => guarded<Sale>(
        "stock.batch_override",
        (token) => api.post<Sale>(`/api/prescriptions/${rx.id}/dispense`, {
        item_ids: selected,
        //: A CORRECTION OF THIS SCRIPT, NOT A SECOND ISSUE OF IT.
        //:
        //: Only when the console was filled through Alter AND it is still the
        //: same script: opening a different one, or clearing the console,
        //: ends the correction. Sent per dispensing rather than held on the
        //: server so that nothing can be left in a correcting state by a
        //: browser that was closed.
        ...(correctingRx === rx.id ? { altering: true } : {}),
        //: Their answer to "this is already at the till", and only ever true
        //: because somebody was asked and said yes.
        ...(anyway ? { send_anyway: true } : {}),
        supply: canSupply,
        not_on_aid: notOnAid,
        receipt_private: receiptPrivate,
        // THE PHOTOGRAPH GOES WITH THE DISPENSING, NOT AFTER IT.
        //
        // This used to be a POST of its own once the dispensing came back,
        // and it was too late by a whole claim: the claim is raised inside
        // this request, and `claim_switch` sends the funder the photographed
        // script by looking for a capture already filed against it. So the
        // lookup found nothing every time and the funder kept receiving only
        // the claim copy — the exact gap this feature was built to close.
        // `shotTaken` FIRST, because the strip can be dismissed. A dispenser
        // who takes the lines and then puts the picture away has not changed
        // their mind about the paper; reading the capture off `shot` alone
        // meant that one tap dropped the prescription from the claim.
        capture_id: shotTaken
          ?? (shot && (shot.state === "read" || shot.state === "reading")
              ? shot.id : null),
        // What the counter should ask for, where the dispenser rounded it. A
        // FIGURE, not an amount to move by: the server works out the
        // difference against what the adjudication actually left, which is the
        // only figure the till will collect. Null on every script nobody
        // rounded, which is every cash sale and every round shortfall.
        // What the patient said at the counter, for the cashier to read.
        agreed_payment: agreedPay,
        // WHO PAYS, carried to the till rather than left to be
        // guessed at by a cashier who never met the hospital.
        // Sent only when the dispenser actually chose it, so a
        // patient who happens to have an account and is paying cash
        // today is not billed to it.
        account_id: agreedPay === "account" && billTo ? billTo.id : null,
        // The code scanned for each line, keyed by the script's own item ids,
        // which only exist once the script has been written.
        scanned_codes: Object.fromEntries(
          (rx.items ?? [])
            .filter((i: any) => onScreen.has(i.product_id) && scanChecks[i.product_id])
            .map((i: any) => [i.id, scanChecks[i.product_id]])),
        // The date read off each pack whose stock had none recorded.
        pack_expiries: Object.fromEntries(
          expiryNeeded.filter((l) => packExpiry[l.product_id])
            .map((l) => [l.product_id, packExpiry[l.product_id]])),
        // A lot taken ahead of the rotation, per line. Only lines where
        // somebody actually chose one: naming the lot the rotation would have
        // taken anyway is not an override and the server says so by not
        // asking for a password.
        batch_choice: Object.fromEntries(
          Object.entries(scriptLots)
            .filter(([, choice]) => choice.batch_id)
            .map(([itemId, choice]) => [Number(itemId), choice.batch_id])),
        batch_reason: Object.values(scriptLots).find((c) => c.batch_id)?.reason ?? "",
        batch_note: Object.values(scriptLots).find((c) => c.batch_id)?.note ?? "",
        ...compliancePayload(),
        // The warnings acknowledged at the counter, recorded against this
        // script by the server as it is dispensed.
        acknowledged_message_ids: [...counter.acked],
        // Paid by medical aid: the card, and whether the claim goes now.
        ...(payHow === "aid" && aidScheme !== "" ? {
          claim: {
            medical_aid_id: aidScheme, member_number: aidMember.trim(),
            dependent_code: aidDep.trim() || "00",
            // WHO ACTUALLY TOOK IT, where that was not the patient. The
            // claim is unchanged - it is still the patient's, on the
            // patient's code - and this goes on its trail, which is where a
            // "we never received it" is answered from.
            hold: aidWhen === "hold",
            hold_reason: aidWhen === "hold" ? aidHoldReason.trim() : "",
            // ALREADY CLAIMED ON THE FUNDER'S OWN PLATFORM.
            //
            // The server reaches `record_by_hand` instead of the switch on
            // this flag, never as well - there is no path from that branch
            // into a send, because the funder has this claim and sending it
            // again is a duplicate against the member's benefit.
            //
            // A LINE WITH NOTHING TYPED IS NOT SENT AS NOUGHT. It is left
            // out of the object entirely, which is how the server tells "the
            // funder refused this" from "nobody has filled this in" - see
            // `record_by_hand`. Keyed by product id, which is what the
            // server looks the line up by.
            ...(manualClaim ? {
              manual: true,
              funder_reference: manualRef.trim(),
              // WHAT THE BOX SHOWS IS WHAT IS SENT. The field opens
              // filled with the asking price, so reading `paidByLine`
              // alone would send nothing for every line nobody retyped -
              // the screen saying the funder allowed 24.00 and the claim
              // saying nobody had answered for it.
              paid_by_line: Object.fromEntries(
                items
                  .filter((i) => !i.no_claim
                                 && theyPaidOn(i).trim() !== "")
                  .map((i) => [String(i.product.id), Number(theyPaidOn(i))])),
              /* AND WHICH MONEY THOSE FIGURES ARE IN, SAID OUT LOUD.
                 The boxes hold the FUND's money - `askingInTheirMoney` seeds
                 them across the rate and `manualMoney` divides back for the
                 shortfall - and until now that was a convention written in a
                 docstring on the server and implemented here, with nothing
                 on the wire tying the two together.
                 Those halves do not ship together. The backend deploys on
                 every push; this file only reaches a till when a release is
                 published and the till installs it. From release 1.8.186 on
                 12 December 2026 to 1.8.214 at 20:27 on the 15th the server
                 read these as the fund's money while every till was still
                 sending the shop's, so on a ZiG fund the funder's share came
                 out a thirty-fifth of what was meant: three claims, USD
                 228.29 over-asked, the largest 162.23 on a 194.00 sale.
                 One field makes that class of skew impossible rather than
                 merely currently absent. */
              // THE FUND'S OWN MONEY, which is what a figure copied off a
              // funder's screen is in and what the head above now names.
              // Deliberately not a question put to the dispenser - see the
              // note on `typedMoney` for the rate that makes a picker here
              // produce a wrong claim rather than a converted one.
              paid_currency: fundMoney.code || "",
            } : {}),
            // The print, where one was taken a moment ago on this counter's
            // reader. Sent and then forgotten by both ends: there is no
            // column for a template anywhere in this product.
            ...(print?.template ? {
              biometric: {
                template: print.template,
                format: print.format ?? "",
                quality: print.quality ?? null,
                finger: print.finger ?? "right_index",
                device_id: print.device_id ?? "",
              },
            } : {}),
          },
        } : {}),
      }, token),
        `${rx.rx_number ?? "this script"} · lot taken out of turn`);

      let dispensed: Sale | typeof CANCELLED;
      try {
        dispensed = await sendBag(false);
      } catch (err) {
        // 409 AND NOTHING ELSE. Every other refusal in this route - a spent
        // repeat, a hold somebody placed, a shelf with less on it than the
        // script asks for - is the dispenser's to read, and offering "send it
        // anyway" against one of those would be offering to break a real rule.
        if ((err as any)?.status !== 409) throw err;
        const anyway = await askConfirm({
          title: "This script is already at the till",
          body: String((err as any)?.message ?? ""),
          confirmLabel: "Send it anyway",
        });
        if (!anyway) {
          // Nothing left the shelf, so there is nothing to put back, and the
          // dispenser's next move is the till rather than this screen.
          toast.warn("Nothing was dispensed. The bag already at the till is "
                   + "unchanged — take the money for that one.");
          return;
        }
        dispensed = await sendBag(true);
      }
      if (dispensed === CANCELLED) {
        // A decision, not a failure. Nothing has left the shelf and the
        // script is untouched, so there is nothing to undo.
        toast.warn("Nothing was dispensed. That lot needs a supervisor.");
        return;
      }
      /* WHAT WAS OWED, SAID OUT LOUD AND IMMEDIATELY.
       *
       *  The server has just recorded a to-follow for each short line, and
       *  that is a promise made to the patient standing at the counter. It
       *  must not be something they discover from a screen later: the
       *  dispenser has to know, now, that they handed over less than the
       *  script says and that the balance is written down - because they
       *  are the one who has to say so to the patient.
       *
       *  A warn rather than an ok. Nothing went wrong, but a part-filled
       *  script is not the ordinary outcome and should not read as one. */
      if (owedNow.length) {
        const each = owedNow
          .map((o) => `${o.short} ${o.name}`)
          .join(", ");
        toast.warn(
          `Handed over what there was. ${each} ` +
          `${owedNow.length === 1 ? "is" : "are"} owed and on the To ` +
          `follows list — tell the patient when to come back.`);
      }
      const sale = dispensed;
      // Take the money here when that is what was asked for. The sale is
      // raised pending either way; settling it is the same call the till makes,
      // so there is one payment path in the system rather than two that can
      // disagree about what a scheme has already covered.
      //
      // A SHORTFALL IS NOT TAKEN HERE.
      //
      // "Medical aid" used to settle on this screen: the scheme's share as a
      // medical_aid tender and the patient's share out of the tender rows
      // below. It no longer does, and the reason is not about software.
      //
      // A shortfall is what the scheme decided not to carry, and the patient
      // settles it in cash. Cash is the till's: that is where the drawer is,
      // where the shift is, and where somebody answers for what is in it. A
      // dispenser taking notes at the counter is money taken outside the
      // drawer it will be counted against.
      //
      // So the claim is raised by the dispensing, the sale stays pending for
      // exactly the shortfall, and the front shop collects it — findable now by
      // the number on the bag's own label. Nothing is lost by waiting: the till
      // settles the scheme's share and the patient's in one call, as it always
      // has.
      let finished = sale;
      // Nothing is settled here any more. The sale is raised pending and
      // the front shop collects it, whether that is the whole bill or the
      // shortfall a scheme left. `let finished = sale` above stays, because
      // the printing and the outcome below are written against it.
      // Out for delivery: raise the waybill and put it on the driver's
      // account. Done after the sale exists, because the waybill has to carry
      // its number and the amount to collect at the door.
      if (payHow === "delivery" && driverId !== "") {
        try {
          const fee = Number(deliveryFee) || 0;
          const wb = await api.post<{ id: number; waybill_number: string }>(
            "/api/waybills", {
              sale_id: sale.id,
              patient_id: patient?.id ?? null,
              address: deliverTo,
              delivery_fee: fee,
              driver_profile_id: driverId,
              // What the driver is to collect. The patient's share plus the
              // fee — never the gross, which would be asking the member for
              // the scheme's money at their own front door.
              cod_amount: Math.round((patientPortion(sale) + fee) * 100) / 100,
            });
          await api.post(`/api/waybills/${wb.id}/dispatch`,
                         { driver_id: driverId });
          const who = drivers.find((d) => d.id === driverId)?.full_name ?? "the driver";
          toast.ok(`${wb.waybill_number} is out with ${who}, collecting `
                   + `${money(patientPortion(sale) + fee)} at the door. `
                   + `It is on their account until they hand it in.`);
        } catch (err) {
          // The medicine has gone out and the sale exists. A waybill that
          // could not be raised is a delivery that has to be arranged by hand,
          // which is worth saying plainly rather than failing the dispense.
          toast.error(errorText(err,
            "Dispensed, but the delivery note could not be raised. Raise it "
            + "from Deliveries before the driver leaves."));
        }
      }

      // The screen was cleared when the button was pressed. What is left is
      // the outcome — and it is only put on the bar if the dispenser has not
      // already started the next script, because taking their screen over to
      // report on the last one is the thing this change exists to stop.
      // THE PHOTOGRAPH IS FILED AGAINST THE SCRIPT IT BECAME.
      //
      // This is the second half of why the feature is worth building. Until
      // now the funder has never received the actual prescription - every
      // supporting document in production is a generated claim copy - because
      // linking the paper was a separate job inside a one-hour window, and
      // nobody did it. Sixteen files at Chinamano are now permanently
      // unlinkable against USD 541.81 and ZWG 3,344.85 of claims.
      //
      // THE FILING ITSELF NOW TRAVELS IN THE DISPENSE REQUEST, as
      // `capture_id` above, because it has to happen before the claim is
      // raised and the claim is raised inside that request. All that is left
      // here is saying so on screen.
      if (shot && (shot.state === "read" || shot.state === "reading")) {
        const filed = shot.id;
        setShot((was) => (was && was.id === filed
          ? { ...was, state: "used" } : was));
      }
      if (screenStillOn(before.patient)) {
        setDoneSale(finished); setDoneRxId(rx.id);
        // The bag, for the print menu, which prints minutes later from a
        // keystroke and has no `doneSale` in its hand.
        setLastSaleId(finished.id);
        // WHERE EACH MEDICINE WENT, from the basket this dispensing was built
        // from rather than from the sale that came back: the sale's lines do
        // not carry the decision, and reading it off the script row behind
        // each one would be a query per line on a path that was just taken
        // down from 131 round trips to 74.
        //
        // Only recorded where it is worth saying. A script wholly on the aid
        // or wholly cash has nothing to explain, and the bar stays one line.
        if (items.some((i) => i.no_claim) && items.some((i) => !i.no_claim)) {
          setDoneAidSplit({
            saleId: finished.id,
            rows: items.map((i) => ({
              name: lineName(i.product),
              amount: lineEach(i) * (i.quantity || 0),
              onAid: !i.no_claim,
            })),
          });
        }
        // THE CONSOLE FILLS WITH THE CLAIM IT JUST MADE, where there was one.
        // Only while the dispenser is still on this script: taking their
        // screen over to report on the last patient is the thing the check
        // above exists to stop, and a capture result is a bigger takeover
        // than a one-line bar.
        if ((finished as any).claim) void loadCapture(finished.id);
      }
      // The queue is why anybody is on this screen. It refreshed itself every
      // two minutes and not on dispensing, so the count sat unchanged after the
      // very act that should have moved it, which reads as the dispensing not
      // having registered at all.
      setWorklistNonce((n) => n + 1);
      // Labels first, then the screen moves. Printing is fire-and-forget — the
      // browser dialog or the roll takes it from here, so it must be started
      // before navigating away rather than left to a component that is about
      // to unmount.
      // What Finish said would print, printed — one after another, so two
      // labels bound for the same roll cannot interleave. Labels first: they go
      // on the box being handed over. The price label reads the lines from this
      // pass, before the cleared script reaches the screen.
      const prints = { label: !!before.printPick.label || printDefault("label"),
                       receipt: before.printPick.receipt ?? printDefault("receipt"),
                       claim: before.printPick.claim ?? printDefault("claim"),
                       delivery: before.printPick.delivery ?? printDefault("delivery"),
                       price: before.printPick.price ?? printDefault("price"),
                       barcode: before.printPick.barcode ?? printDefault("barcode") };
      const rxNumber = (rx as any).rx_number as string | undefined;
      // THE ROLL IS NEVER COMMITTED BY FINISH. IT IS COMMITTED BY A PERSON.
      //
      // This used to print the stickers here, the instant the dispensing
      // came back, unless the claim had fallen through - and that exception
      // was the whole of the hold. Asked for from the counter: "we dont want
      // to waste label papers, sometimes the pharmacist has to reverse the
      // succesful claim or dispensary and yet if we has already printed the
      // labels", and then: "yes hold the labels until the pharmacist presses
      // the button".
      //
      // A claim that SUCCEEDS and is then reversed by hand - a membership
      // number to correct, a patient who changes their mind at the counter,
      // a line the funder paid for that is out of stock - had already spent
      // the roll, and the fell-through test could not see it coming. The
      // medicine is the same medicine, so the labels were never wrong; they
      // were early. Every one of them is early until the box actually goes
      // out, and the only person who knows that is the one holding it.
      //
      // HELD, NEVER CANCELLED, AND SAID OUT LOUD. The one outcome worse than
      // a wasted sticker is a box handed over without one, so the result
      // says the labels are waiting and carries the button that prints them,
      // at the far end of its row; `newScript` says it again if the console
      // is cleared with them still waiting; and the print menu's Re-print
      // dispensing label has always been able to produce them.
      //
      // `prints.label` still decides whether there is anything to wait for:
      // a dispenser who switched the labels off at Finish is not then
      // nagged about labels they said they did not want.
      setHeldLabelRx(prints.label ? rx.id : null);
      void (async () => {
        // The receipt for money taken here, off the sale the dispensing raised.
        if (prints.receipt && sale) {
          // The till's own receipt printer where one is set, by the same
          // routing the front shop uses, so a receipt raised at the dispensary
          // and one taken at the counter come off the same roll. A receipt
          // that will not print must not undo a dispensing, but it must not be
          // silent either: the customer is standing there without one, and the
          // reason is usually paper or a switched off printer.
          const complaint = await labelRun.sendReceipt(sale, pharmacy);
          if (complaint) toast.warn(`The medicine went out. ${complaint}`);
        }
        // The script's barcode, on its own sticker. Never fatal: the medicine
        // has gone out, and a barcode that would not print is reprinted from
        // the script rather than being a reason the dispensing failed.
        if (prints.barcode && rxNumber) {
          try {
            await roll.printBarcodeDirect(rxNumber, rxNumber);
          } catch (e) {
            toast.warn(errorText(e, "The script barcode did not print."));
          }
        }
        if (prints.delivery) await printDeliveryLabel(rxNumber);
        if (prints.price) await printPriceQuote();
        if (prints.claim) await printClaimCopy(rx.id);
      })();
      setPrintPick({});
      // "Send to till" is an instruction, so the screen follows it. It used to
      // raise the invoice and stay put with a banner, leaving the dispenser to
      // find the front shop and search for the sale they had just made — two
      // screens for one act, and the commonest way a pending sale is forgotten.
      // Where one person does both jobs, the till is where they were going
      // anyway — but only if this screen is still free. Somebody who has
      // started the next patient is not asking to be taken anywhere.
      if (goToTillRef.current && before.payHow === "till" && finished?.id
          && screenStillOn(before.patient)) {
        navigate(`/pos?settle=${finished.id}&tab=pending`);
      }
      setWorklistNonce((n) => n + 1);
      return finished;
      } catch (e) {
        // THE NUMBER GOES BACK, AND THE REFUSAL GOES ON.
        //
        // Only the script THIS attempt wrote, and only through `/unused`,
        // which refuses while anything exists against it. If giving it back
        // fails there is nothing to say: the dispenser's problem is the
        // refusal below, not our housekeeping, and a second sentence about a
        // number would bury the first.
        if (mine) {
          try {
            await api.delete(`/api/prescriptions/${mine.id}/unused`);
            // Off the screen with it, or the next attempt dispenses the
            // script that no longer exists - which is the "lines do not
            // belong to this script" error wearing a different hat.
            setFromRx(before.fromRx ?? null);
            // And out of the retry's hands: `remember` is how a retry finds
            // the script to dispense, so a script that no longer exists has
            // to be un-remembered or the next press asks the server about a
            // row that is gone.
            remember(null);
          } catch { /* it keeps its number; see above */ }
        }
        throw e;
      }
    }
  }

  /** Sell it, and give the counter back before the server has answered.
   *
   *  This held the screen on `busy` while a hosted database wrote a sale, its
   *  line, its stock movement and its register entry — the same wait the till
   *  was rebuilt to stop paying. A front shop is a queue like any other: the
   *  counter clears on the click, the work is named while it runs, and a
   *  refusal hands everything back exactly as it was, because the one thing
   *  worse than a slow sale is a sale that loses what somebody just typed.
   */

  /** What each line on the script makes, priced as the totals bar prices it.
   *
   *  Read here rather than inside each row so the basket is priced once. The
   *  figure is per line and it is on the line, because a discount is granted
   *  against one medicine and the margin that decides it used to be two
   *  scrolls down behind a toggle.
   */
  //
  //  `no_claim` was once passed here as `(i as any).no_claim` when `DraftItem`
  //  had no such field - a cast that stopped the compiler asking and hid that
  //  the flag did not exist, so it was dropped rather than left looking
  //  supported. It is a declared field now and it is read for real: the strip
  //  under the table and `/api/claim-estimate` both price a line off the aid
  //  as the patient's, so the figures agree with what the till will ask for.
  const pricedItems = items.map((i) => ({
    product_id: i.product.id, quantity: i.quantity,
    // A price set by hand goes into the sums, so the footer under the table
    // adds up the figures the rows are showing. It is sent for arithmetic only
    // — what the patient is actually charged comes off the authorised record.
    ...(i.price !== undefined ? { unit_price: i.price } : {}),
    // Sent for arithmetic only. What the funder is actually asked for comes off
    // the authorised record, never off this.
    ...(i.claim !== undefined ? { claim: i.claim } : {}),
    // Only when it is true, so the key this is cached on does not change for
    // every script that has never touched the choice.
    ...(i.no_claim ? { no_claim: true } : {}),
  }));
  const pricing = useScriptPricing(pricedItems, patient?.medical_aid_id ?? null);

  /** Which funder this script will be claimed against, if any.
   *
   *  The scheme chosen on the Finish dialog wins over the one on the patient's
   *  record, because the card in the dispenser's hand is the current fact and
   *  the record may be a year old. Null on a cash script — and on a cash script
   *  nothing about NAPPI codes appears anywhere on this screen.
   */
  const claimingAgainst = (payHow === "aid" && aidScheme !== "")
    ? Number(aidScheme)
    : (patient?.medical_aid_id ?? null);
  const schemeName = schemes.find((m) => m.id === claimingAgainst)?.name || "the scheme";
  /** Whether this claim's funder verifies its members by fingerprint.
   *
   *  Read off the scheme chosen in Finish, because the card in the hand is
   *  the current fact. A funder that asks for a print refuses a claim that
   *  has none - `gateway.validate_biometric` - so this is the difference
   *  between asking for a finger now and losing the claim later. */

  /** Ask the funder whether the print just taken is this member's.
   *
   *  Between the scan and the dispensing, because that is the only moment
   *  when the answer is worth anything: the patient is at the counter, the
   *  medicine is still on the shelf, and a wrong card or a wrong finger can
   *  still be put right. It is NH263's own instruction - section 4, "for
   *  every claim event call VERIFY" - and it is the difference between
   *  knowing the claim will be accepted and hoping so.
   *
   *  Nothing here stops a dispensing. A funder that cannot be reached has
   *  said nothing about this patient, and a print that the funder disowns is
   *  still the pharmacist's call to make with the person in front of them. */
  /** WHO PUT THEIR FINGER ON THE READER, when it was not the patient.
   *
   *  "any member on a medical aid should be able to take medicine for the
   *  other member... when John is sick, Peter should be able to go to the
   *  pharmacy, use John's medical aid card, and, using fingerprint, should
   *  be able to use his own fingerprint to bring John medicine."
   *
   *  Their vault is keyed on the membership number AND the dependant code,
   *  so matching Peter means asking about Peter's suffix. The card, the
   *  claim and the fund stay the patient's. Empty is the ordinary case. */

  async function matchPrint(taken: Print, presenting = "") {
    const scheme = Number(aidScheme) || claimingAgainst;
    if (!scheme || !taken.template) return;
    setPrintCheck({ state: "asking", said: "" });
    try {
      const said = await api.post<{
        state: "matched" | "not_matched" | "unavailable";
        said: string; match_score?: number | null; where?: string;
        their_message?: string; reference?: string;
      }>("/api/claiming/biometric/verify", {
        medical_aid_id: scheme,
        member_number: aidMember.trim(),
        dependent_code: aidDep.trim(),
        patient_id: patient?.id ?? null,
        presenting_code: (presenting || "").trim(),
        biometric: {
          template: taken.template, format: taken.format || "",
          quality: taken.quality ?? null, finger: taken.finger || "right_index",
        },
      });
      setPrintCheck({ state: said.state, said: said.said,
                      match_score: said.match_score ?? null,
                      where: said.where || "",
                      their_message: said.their_message || "",
                      reference: said.reference || "" });
    } catch (err) {
      // The check itself failing is the "unavailable" case by another route,
      // and it is said in the row rather than thrown at somebody mid-sale.
      setPrintCheck({ state: "unavailable", where: "network",
                      said: errorText(err, "The funder could not be asked to "
                                           + "match this print.") });
    }
  }

  /* A TILE FOLLOWS THE MONEY UNTIL SOMEBODY PRESSES IT, and pressing it is
   * remembered for the rest of the script - which is right, except when the
   * answer it was following changes underneath.
   *
   * Switch a member from Medical aid to Cash and the claim copy is a copy of
   * nothing; switch back and it is wanted again. A pharmacist who pressed
   * that tile once, three decisions ago, should not have to remember to press
   * it twice more. So the claim's own override is dropped when the payment
   * answer moves and the tile goes back to following `printDefault`, which
   * now reads `claiming`. Every other tile keeps whatever was chosen: none of
   * them is an answer to this question. */
  useEffect(() => {
    setPrintPick((picked) => {
      if (!("claim" in picked)) return picked;
      const { claim: _dropped, ...rest } = picked;
      return rest;
    });
  }, [agreedPay]);

  /** Does the person in front of us have an account somebody else settles?
   *
   *  One request per patient chosen, not a list to search: the dispenser is
   *  not looking for an account, they are being told there is one. Cleared
   *  first so a previous patient's account can never be shown against this
   *  one, which on a screen that bills somebody is the worst possible stale
   *  value. */
  useEffect(() => {
    setPatientAccount(null);
    setAccountUnknown(false);
    if (!patient?.id) return;
    let stale = false;
    api.get<{ items: CreditAccount[] }>(
      `/api/accounts?patient_id=${patient.id}`)
      .then((found) => {
        if (stale) return;
        const live = (found?.items || []).filter((a) => a.usable);
        setPatientAccount(live[0] || null);
        // THE PATIENT'S OWN ACCOUNT IS THE DEFAULT, never the last script's.
        // A payer left behind from the previous patient is the one stale
        // value on this screen that bills a stranger.
        setBillTo(live[0] || null);
      })
      .catch(() => { if (!stale) setAccountUnknown(true); });
    return () => { stale = true; };
  }, [patient?.id]);

  /** Does this pharmacy bill anybody?
   *
   *  Asked once. Without it, a patient who holds no account of their own
   *  would be offered On account at a pharmacy that has never opened one -
   *  and a hospital's patient, who holds nothing and is billed anyway, would
   *  not be offered it at any pharmacy at all. That second case is the one
   *  that was actually broken.
   *
   *  A lookup that fails leaves this false, which hides a button rather than
   *  inventing one. `accountUnknown` already says so where it matters. */
  useEffect(() => {
    let stale = false;
    api.get<{ items: CreditAccount[] }>("/api/accounts")
      .then((found) => {
        if (!stale) setAnyAccounts((found?.items || []).some((a) => a.usable));
      })
      .catch(() => { /* said by `accountUnknown` where a patient is chosen */ });
    return () => { stale = true; };
  }, []);

  /** THE PRINT AND ITS ANSWER BELONG TO ONE CLAIM EVENT AND DIE WITH IT.
   *
   *  NH263's section 4 asks for a verification "for every claim event". Four
   *  pieces of state on this screen answered that question — the template in
   *  hand, the funder's verdict on it, the decision to go without one, and a
   *  recapture waiting on the reader — and NOT ONE of them was ever cleared
   *  by finishing a script. `newScript` clears the patient, the lines, the
   *  prescriber, the photograph and the compliance ticks, and left all four
   *  of these standing.
   *
   *  So on the second dispensing for the same patient:
   *
   *    the verdict was still on screen, so the row read "First Mutual
   *    matched this print" about a claim that had already gone — reported
   *    from the counter, and right: it is the one piece of reassurance on
   *    this screen that must never be stale;
   *
   *    the TEMPLATE was still in hand, so the next claim travelled carrying
   *    the previous claim's fingerprint, under a row that looked satisfied
   *    and so was never asked for a new one. A print is evidence about one
   *    claim event. Sending it on a second one is the software vouching for
   *    something nobody did;
   *
   *    and `noPrint` was still true, so a claim that one dispenser sent on
   *    the funder's bypass, with a reason, put the NEXT claim on that bypass
   *    too — with nobody told and no reason given.
   *
   *  The card-change clear below was the only thing that ever reset any of
   *  this, which is exactly why the counter's workaround was to remove the
   *  patient and search for them again: that blanks the three card fields,
   *  which is the one action in the product that fired it. */
  function theClaimEventIsOver() {
    setPrint(null);
    setPrintCheck(null);
    setNoPrint(false);
    setRecaptureWants(false);
  }

  // A MATCH IS AGAINST ONE CARD, so editing the card throws the answer away —
  // and the print with it. This cleared the verdict alone, which left the
  // template behind to ride a claim on a membership number it was never
  // matched against. Both go: a print is evidence about one card.
  useEffect(() => { theClaimEventIsOver(); },
            // eslint-disable-next-line react-hooks/exhaustive-deps
            [aidScheme, aidMember, aidDep, patient?.id]);
  const { codes: schemeCodes, reload: reloadSchemeCodes } =
    useSchemeCodes(claimingAgainst, items.flatMap((i) => [
      i.product.id,
      // THE INGREDIENTS' CODES TOO. They are what will be SENT on a line
      // billed as its parts, and they are not on the script, so a lookup
      // built from the script alone has never heard of them - every one
      // would read "no code on file" at a funder that has held the code for
      // years, and a dispenser would type in a code the shop already knew.
      // This is the same reasoning as `claim_switch.lines`, which asks for
      // the codes it will actually send rather than the ones on the script.
      ...(i.components ?? []).map((c) => c.product_id),
    ]));
  /** Will the scheme fail to identify this line?
   *
   *  JUDGED ON WHAT IS ACTUALLY SENT. A line billed as its ingredients sends
   *  THEIR codes and never its own, so asking whether the combination has a
   *  code answers a question nobody is being asked - and answers it wrong in
   *  the one case the feature exists for. The funder having no code for
   *  AMLOTEL is the REASON it is being split; a warning that counted it would
   *  fire on every correctly-handled line and be ignored within a day. See
   *  `a-bell-that-is-wrong-is-worse-than-no-bell`.
   *
   *  The same shape as `claim_switch.lines`, which asks the server for the
   *  codes it is going to send rather than the ones on the script.
   */
  const cannotIdentify = (i: DraftItem) => {
    const parts = i.components ?? [];
    if (parts.length) {
      return parts.some((c) => unclaimable(schemeCodes[c.product_id]));
    }
    return unclaimable(schemeCodes[i.product.id]);
  };
  const marginFor = (productId: number) =>
    pricing?.lines.find((l) => l.product_id === productId);

  /** The script's lines as a block of text, on the clipboard.
   *
   *  THE CONSOLE IS A SCRATCHPAD AND IT CLEARS.
   *
   *  New script clears it, Escape clears it, the claim result replaces it, and
   *  a dispensing that fails can leave somebody looking at an empty table with
   *  six medicines, six sets of directions and six diagnoses behind them. The
   *  only way back was to type the lot again, and the people doing that are
   *  rehearsing a funder's integration, where the same basket goes four or five
   *  times in an afternoon and every retype is a new chance to send a different
   *  claim from the one being tested.
   *
   *  A toast rather than CopyNumber's silent tick, because this is not a
   *  thirteen-character reference somebody watched leave: it is the whole
   *  script, and how many lines went is the fact worth confirming.
   */
  async function copyLines() {
    const who = patient ? `${patient.first_name} ${patient.last_name}`.trim()
      : "No patient chosen";
    const text = writeBasket(
      [who, claiming ? schemeName : "", fromRx?.number || "Not numbered yet",
       fmtDate(new Date().toISOString())].filter(Boolean).join(" · "),
      items.map((it) => ({
        productId: it.product.id,
        name: lineName(it.product),
        quantity: it.quantity,
        // WHAT THE LINE CHARGES, not only what somebody overrode. A block
        // holding the hand-set prices and nothing else would read as a script
        // where five medicines were free.
        each: lineEach(it),
        claim: it.claim,
        icd10: it.icd10_code,
        directions: it.dosage_instructions,
      })));
    try {
      await navigator.clipboard.writeText(text);
      toast.ok(`${items.length} line${items.length === 1 ? "" : "s"} copied. `
               + "Paste anywhere on this screen to put them back.");
    } catch {
      toast.warn("This browser would not let us reach the clipboard. "
                 + "Select the table and copy it by hand.");
    }
  }

  /** Put a copied block back on the console.
   *
   *  WHAT COMES BACK. The medicine, how many, the directions, the diagnosis -
   *  and the prices, which is the change. Matched on the catalogue id the
   *  block carries rather than on the name: two strengths of one medicine read
   *  almost identically in a table, and dispensing the wrong one is the worst
   *  possible price for a convenience.
   *
   *  THE PRICES USED TO BE READ OUT AND DROPPED. The block named them, a toast
   *  said which lines to set again, and the dispenser retyped each one and
   *  approved each one. The reasoning was that a clipboard which could
   *  re-apply an approved price would itself be an approval, and a block of
   *  text is a piece of paper. That part is still true and is still honoured.
   *  What was wrong was the conclusion: the way to keep the approval is to
   *  ASK for it, not to make somebody type the numbers again first. Reported
   *  from the counter:
   *
   *      "when i copy lines in the table and then paste them, it takes too
   *      long for them to paste and when they paster they usually don't have
   *      the correct overridden prices"
   *
   *  So the hand-set prices are put up for ONE authorisation covering every
   *  line that carries one - the same `script.price_set`, the same server
   *  endpoint writing the same override record per line, the same approver
   *  named on each. Nothing is priced by hand without that code. Cancel it
   *  and the lines are still here, at the shelf price, which is exactly what
   *  refusing the old prompt gave you.
   *
   *  AND IT FETCHED THE MEDICINES ONE AT A TIME. Six lines was six round trips
   *  one after another, with the console frozen behind them - the "takes too
   *  long" above. They go together now.
   */
  async function pasteLines(text: string) {
    const read = readBasket(text);
    if (!read.length) return;
    const already = new Set(items.map((i) => i.product.id));
    const wanted = read.filter((l) => !already.has(l.productId));
    if (!wanted.length) {
      toast.warn("Every medicine in that is already on this script.");
      return;
    }
    setPasting(true);
    // ALL OF THEM AT ONCE. One request per line, awaited in turn, meant the
    // console sat still for as long as the slowest six put together.
    const fetched = await Promise.all(wanted.map(async (line) => {
      try {
        const full = await api.get<any>(`/api/products/${line.productId}`);
        return { line, product: (full.product ?? full) as Product };
      } catch {
        return { line, product: null };
      }
    }));

    const added: DraftItem[] = [];
    const byHand: { product: Product; each: number; quantity: number }[] = [];
    const missed: string[] = [];
    for (const { line, product } of fetched) {
      if (!product) {
        missed.push(line.name || `item ${line.productId}`);
        continue;
      }
      const pol = policyFor(product.schedule || 0);
      const maxRepeats = pol && pol.max_repeats >= 0 ? pol.max_repeats : 6;
      added.push({
        product,
        quantity: line.quantity,
        dosage_instructions: line.directions || "",
        repeats_allowed: Math.min(0, maxRepeats),
        repeat_interval_days: 30,
        auto_refill: false,
        icd10_code: line.icd10 || DEFAULT_DIAGNOSIS,
      });
      // Only where it differs from the shelf. A line already priced at what
      // the catalogue says was never set by hand, and putting it up for
      // authorisation would ask somebody to approve the ordinary.
      if (line.each !== undefined
          && Math.abs(line.each - perUnit(product)) > 0.005) {
        byHand.push({ product, each: line.each, quantity: line.quantity });
      }
    }
    setItems((rows) => [...rows, ...added]);
    setPasting(false);
    if (added.length) {
      toast.ok(`${added.length} medicine${added.length === 1 ? "" : "s"} put `
               + "back on the script.");
    }
    if (missed.length) {
      toast.error(`Not in the catalogue: ${missed.join(", ")}.`);
    }
    if (byHand.length) await authoriseThePastedPrices(byHand);
  }

  /** Put the hand-set prices from a pasted block back, on one code.
   *
   *  One prompt for the lot, and one override record written per line through
   *  the same endpoint a price typed on the row goes through - so each line
   *  carries its own approver, its own reason and its own figure, and the
   *  claim and the till read them the way they always did.
   *
   *  Refusing it is not a failure: the medicines are on the script at the
   *  shelf price and anybody can set a line by hand from the row, which is
   *  what somebody who cancelled the old prompt was left with anyway.
   */
  async function authoriseThePastedPrices(
    lines: { product: Product; each: number; quantity: number }[],
    reason = "Put back from a copied script",
  ) {
    const what = lines.length === 1
      ? `${lineName(lines[0].product)} · ${money(lines[0].each)} each`
      : `${lines.length} lines priced by hand`;
    setAuthorisingPrice(lines[0].product.id);
    try {
      // ONE REQUEST, BECAUSE A GRANT IS SPENT ONCE.
      //
      // This sent one `/api/price-override` per line, all carrying the same
      // step-up token, and `stepup.redeem` refuses a token that has already
      // been spent - correctly: a grant minted to approve one act must not
      // approve a second nobody saw. So whichever request reached the
      // database first took the grant and every other one came back 403,
      // was swallowed by its own `.catch(() => null)`, and the script stood
      // at the SHELF price on all but one line. Six overrides authorised,
      // one written, and the toast that said so was buried under the others.
      // Reported from the counter: "they now donte have the overidden prices
      // i gave them".
      //
      // `/api/price-overrides` takes the basket and writes a `PriceOverride`
      // per line under the one grant, so each line still names its own
      // approver and figure and nothing downstream knows the difference.
      const said = await guarded<{
        lines: { product_id: number; id: number; now: number }[];
        refused: { product_id: number; why: string }[];
      }>(
        "script.price_set",
        (token) => api.post("/api/price-overrides", {
          lines: lines.map((l) => ({
            product_id: l.product.id,
            now: Number(l.each.toFixed(4)),
            was: perUnit(l.product),
            quantity: l.quantity,
          })),
          reason,
        }, token),
        what,
      );
      if (said === CANCELLED) {
        toast.warn(`${lines.length === 1 ? "That line is" : "Those lines are"} `
                   + "on the script at the shelf price.");
        return;
      }
      const byProduct = new Map((said.lines ?? [])
        .map((r) => [r.product_id, r] as const));
      setItems((all) => all.map((x) => {
        const got = byProduct.get(x.product.id);
        return got ? { ...x, price: got.now, priceOverrideId: got.id } : x;
      }));
      if (byProduct.size) {
        toast.ok(`${byProduct.size} price${byProduct.size === 1 ? "" : "s"} `
                 + "put back.");
      }
      // SAID IN THE SERVER'S OWN WORDS, ONE LINE AT A TIME. "Three prices
      // could not be set" told a dispenser a number and left them to find
      // out which three and why; the refusal names the medicine and the
      // reason, which is usually a decimal point.
      for (const no of said.refused ?? []) {
        const which = lines.find((l) => l.product.id === no.product_id);
        toast.warn(`${which ? lineName(which.product) : "One line"}: `
                   + `${no.why} It is on the script at the shelf price.`);
      }
    } catch (e) {
      toast.error(errorText(e, "Those prices could not be authorised."));
    } finally {
      setAuthorisingPrice(null);
    }
  }

  /* A COPIED BLOCK PASTED ANYWHERE ON THIS SCREEN LANDS ON THE SCRIPT.
   *
   *  Rather than a box to paste into, which would be a control that exists for
   *  one gesture and is in the way for the rest of the day. The format is
   *  unmistakable - a tab-separated header carrying both Medicine and Item -
   *  so an ordinary paste into the medicine search, the directions or the
   *  diagnosis is never intercepted, and the one place somebody WOULD paste
   *  this is the search box, which is why the field check is on the text and
   *  not on where the hand happened to be. */
  useEffect(() => {
    function onPaste(e: ClipboardEvent) {
      const text = e.clipboardData?.getData("text") ?? "";
      if (!readBasket(text).length) return;
      e.preventDefault();
      void pasteLines(text);
    }
    document.addEventListener("paste", onPaste);
    return () => document.removeEventListener("paste", onPaste);
  });

  /** What the scheme will carry and what the patient will owe.
   *
   *  Asked of the server, from the same rule the adjudication uses, so the
   *  figure quoted here is the figure the till collects. Two implementations
   *  of "what does the scheme cover" would disagree eventually, and the day
   *  they disagreed somebody would be asked for the wrong amount.
   *
   *  It is emphatically NOT `pricing.totals.patient_pays`, which was the
   *  obvious source and would have been a bad bug. That service models the
   *  scheme's *regulated* price — fee model, professional fee, levy, MMAP cap
   *  — while the sale a claim is raised against is billed at shelf price. Two
   *  coherent calculations of two different things; showing one as the other
   *  is arithmetic on mismatched data, wrong by a plausible-looking margin on
   *  every scheme line.
   */
  const [split, setSplit] = useState<{
    total: number; patient_pays: number;
    /** What the funder is asked for: what the pharmacy is about to bill. */
    claimed?: number;
    /** What the funder is expected to settle. Only meaningful with a basis. */
    scheme_pays: number;
    covered: boolean;
    /** WHERE THE PATIENT'S FIGURE COMES FROM, which decides whether there is
     *  one to show at all.
     *
     *  "terms"   - the pharmacy has recorded what this scheme leaves to the
     *              patient, and that is what has been applied.
     *  "unknown" - a member, and nobody here has recorded the terms. The
     *              amount is settled by the claim's own answer; there is no
     *              honest figure to put on the screen before that.
     *  "none"    - not a member of anything, so the bill is the bill. */
    basis?: "terms" | "unknown" | "none";
    scheme?: string; why?: string;
    /** WHETHER THE CLAIM CAN REACH A FUNDER AT ALL, which is not the same
     *  question as what the scheme covers.
     *
     *  This pane answered "the scheme carries 48.47 and the patient owes
     *  14.53" for schemes whose claim could be sent to nobody, because the
     *  estimate works out the SCHEME'S TERMS and never asked whether there
     *  was a route. The dispenser found out afterwards, from a claim that had
     *  stayed here, with the medicine already handed over.
     *
     *  `null` where there is no scheme on the sale, which is a cash sale and
     *  asks nobody anything. `routing_said` names the field to fix. */
    will_reach_funder?: boolean | null;
    routing_said?: string;
    /** THE MONEY THE FUND SETTLES IN, AND THE RATE OUT TO THE TILL.
     *
     *  Only a manual claim needs these, and it needs them badly: what the
     *  dispenser types is what is on the funder's screen, which is the
     *  fund's money, and the shortfall beside it has to be the shop's. From
     *  `currency.for_a_claim` - the same call the server converts with when
     *  it stores the claim - so the figure shown before the round trip and
     *  the figure the till takes afterwards cannot disagree. */
    fund_currency?: string;
    fund_rate?: number;
    base_currency?: string;
    /** Whether the FUNDER named the fund this claim converts into, or we
     *  chose it off the pharmacy's own scheme row. False only when the
     *  claim is converted AND the choice was ours. */
    money_is_theirs?: boolean;
    /** What to tell the dispenser when it was ours. Empty otherwise. */
    money_said?: string;
    /** What the fund the claim REACHES is called, where it is routable.
     *
     *  Not the same as the medical aid row on the patient, and the
     *  difference is what a pharmacist read as the system picking a funder
     *  at random: the screen said FIRST MUTUAL HEALTH ZWG while the claim
     *  went to FMH GOLD USD and was paid in US dollars. */
    fund_name?: string;
  } | null>(null);

  // On the medical aid choice the estimate is made against the card, which may
  // not be on the patient's record yet.
  const aidCard = payHow === "aid" && aidScheme !== ""
    ? { medical_aid_id: aidScheme, member_number: aidMember } : {};
  /** Whether the bill should show the scheme carrying part of it. */
  const claimHeld = payHow === "aid" && aidWhen === "hold";

  /** The fund's money, and the rate back to the shop's.
   *
   *  Defaults to the base at 1.0 so that a server which has not answered
   *  yet, or one that predates these fields, reads as "the same money" -
   *  which is the common case and the safe one. A wrong RATE would be
   *  dangerous; a missing one just means no conversion is shown.
   */
  const fundMoney = {
    code: (split?.fund_currency || "").toUpperCase(),
    rate: Number(split?.fund_rate) || 1,
    base: (split?.base_currency || "").toUpperCase(),
  };
  /** A figure in the FUND's money, spelt the way this product spells one.
   *
   *  `money()` puts the symbol hard against the figure, which is right for
   *  "$4.50" and wrong for a three-letter code: rendered and looked at, it
   *  came out "ZWG157.50". One helper rather than a space added at each
   *  call site, because the screen had two already and a third spelling
   *  would be a third way of writing the same thing - see
   *  `symmetry-is-a-rule-not-a-polish`.
   */
  const inTheirMoney = (n: number) =>
    money(n, fundMoney.code ? `${fundMoney.code}\u00a0` : undefined);

  /** Whether the fund settles in a different money from the till. */
  const twoMonies = !!fundMoney.code && !!fundMoney.base
    && fundMoney.code !== fundMoney.base;

  /** THE MONEY A HAND-RECORDED FIGURE IS IN: THE FUND'S, AND ONLY THE
   *  FUND'S.
   *
   *  A picker was built here on 21 December 2026 and taken out the same
   *  afternoon, which is worth recording so nobody builds it again.
   *
   *  The case looked compelling. Since a claim began asking the funder
   *  which fund a member is on, First Mutual answer ELIGIBLE on their US
   *  DOLLAR fund for members whose row here reads ZWG - so the claim is in
   *  USD, the till is in USD, and a dispenser copying ZiG off the funder's
   *  portal had no way to say which money they meant.
   *
   *  THE RATES ARE THE REASON IT CANNOT BE A PICKER. Measured off the
   *  counter's own screen: First Mutual quote 210.00 against a line billed
   *  at 8.00, which is 26.25 to the dollar. This pharmacy's rate is 35.
   *  Converting their 210 at our rate gives 6.00, not 8.00 - the claim
   *  understated by a quarter and the patient asked for the difference,
   *  which is the exact class of fault the asking was meant to end.
   *
   *  So the figure is typed in the money the claim is held in, the head
   *  below NAMES that money whether or not it differs from the till's, and
   *  the server's refusal says which money it is arguing about. No
   *  arithmetic is done on anybody's behalf at a rate they did not use.
   */
  const typedMoney = fundMoney.code;



  /** What a line is being asked for, in the shop's money. */
  const askingOn = (i: typeof items[number]): number => {
    const typed = askingByLine[i.product.id];
    if (typed !== undefined && typed.trim() !== "") return Number(typed) || 0;
    return lineEach(i) * (i.quantity || 0);
  };

  /** The same figure in the FUND'S money, which is what the paid box holds.
   *
   *  THE TWO BOXES ARE NOT IN THE SAME CURRENCY AND LOOK AS IF THEY ARE.
   *
   *  `manualMoney` divides what is typed by `fundMoney.rate` to reach base,
   *  so the paid box is read as the funder's own money - which is right,
   *  because it is copied off the funder's screen. The price beside it is
   *  the till's. Seeding one from the other without the rate would put a USD
   *  figure in a ZWG field and understate the shortfall by the whole
   *  exchange rate, which is the one fault on this screen that can hand
   *  somebody a bill thirty-five times what they owe.
   */
  const askingInTheirMoney = (i: typeof items[number]): string =>
    (askingOn(i) * (fundMoney.rate || 1)).toFixed(2);

  /** What this line's paid box is showing, typed or not. One definition,
   *  because the row, the shortfall and the claim must not disagree. */
  const theyPaidOn = (i: typeof items[number]): string =>
    paidByLine[i.product.id] ?? askingInTheirMoney(i);

  /** The name to bill under: the FUND the claim reaches, not the aid row.
   *
   *  A patient's medical aid row is our record of who they are with. The
   *  claim is routed by `funder_fund_code`, the fund the funder's own
   *  platform named for that membership, and on this register the two often
   *  differ - including across a currency. Naming the aid row made a
   *  correctly routed, fully paid USD claim read as a ZWG one.
   *
   *  Falls back to the scheme name, so a cash sale, an unroutable claim and
   *  a server that predates the field all read exactly as they did. */
  const fundName = (split?.fund_name || "").trim();
  const billedName = fundName || schemeName;
  /** Worth saying out loud only when it is not what the record says. */
  const fundDiffers = !!fundName && !!schemeName
    && fundName.toUpperCase() !== schemeName.toUpperCase();

  /** WHAT THE FUNDER ALLOWED, LIVE, AS IT IS TYPED.
   *
   *  Two figures and they are in two different currencies, which is the
   *  whole care of this feature:
   *
   *    `paid`      the sum of what was typed, in the FUND's money. This is
   *                the number that can be checked against the funder's own
   *                screen, so it is the one shown under their name.
   *    `shortfall` what the till will ask for, in the SHOP's money: the
   *                whole sale less the funder's share brought back across.
   *
   *  `blank` is counted separately from a line recorded as nought. A line
   *  nobody has typed is carried by the patient for now and is a gap in the
   *  data entry; a line recorded as 0.00 is the funder refusing it. Treating
   *  them alike would make the two indistinguishable on the record for ever.
   */
  const manualMoney = (() => {
    let paid = 0;
    let blank = 0;
    for (const line of items) {
      if (line.no_claim) continue;
      // THE SAME FIGURE THE ROW IS SHOWING. `blank` now counts the lines
      // nobody has TOUCHED rather than the lines with nothing in them,
      // because every box carries the asking price from the moment it
      // opens. The heading says so in those words.
      if (paidByLine[line.product.id] === undefined) blank += 1;
      const said = theyPaidOn(line).trim();
      if (!said) continue;
      paid += Number(said) || 0;
    }
    const whole = split?.total ?? pricing?.totals.gross ?? 0;
    const theirsInBase = fundMoney.rate ? paid / fundMoney.rate : paid;
    return {
      paid: Math.round(paid * 100) / 100,
      blank,
      shortfall: Math.round(Math.max(whole - theirsInBase, 0) * 100) / 100,
    };
  })();
  // AND ONLY IF A CLAIM IS ACTUALLY GOING.
  // `split` is an estimate against the card on the record, and it is computed
  // whether or not anybody means to claim. Without `claiming` here, choosing
  // "Not this time" left the bill reading SHORTFALL and showing the scheme's
  // share of a claim nobody was raising — the patient owes the whole of it.
  const schemeCarries = claiming && !!split?.covered && !claimHeld;
  /** Whether a figure for the patient's share can honestly be shown yet.
   *
   *  NOT "is there a claim". A claim with no recorded terms behind it produces
   *  an arithmetic result and no knowledge, and the dialog used to print that
   *  result in bold as an "estimated shortfall" - a dispenser reads a bold
   *  figure out loud to the person in front of them. The estimate now says
   *  which of the two it is and this is where the screen acts on it. */
  const estimated = schemeCarries && split?.basis === "terms";
  /** WHO THE FUNDER SAYS THIS MEMBER IS, asked the moment a patient is
   *  chosen and again the moment a card is added to one who had none.
   *
   *  NH263's section 8.2 puts the member lookup before the biometric and the
   *  claim, and this console asked nothing at all: `/api/claim-estimate` is a
   *  reading of this pharmacy's own tables. So a membership that had been
   *  terminated looked like one in force until the claim came back, which is
   *  after the medicine has gone. */
  const asked = useMemberStanding(
    patient?.id, patient?.medical_aid_id, patient?.medical_aid_number);

  /** THE FUNDER'S OWN ANSWER OUTRANKS THE CARD ON THIS SCREEN.
   *
   *  `member_standing` corrects the patient's record from what the funder
   *  answered: the dependant code they actually know the member under, and
   *  the membership number with the glued suffix taken off — 958 of this
   *  pharmacy's 3,950 patients are held as "2015582351-00", which their
   *  platform matches nobody on. It writes both columns and commits.
   *
   *  THE CONSOLE WAS NEVER TOLD. `aidMember` and `aidDep` are filled from
   *  the patient object this page is holding, which is not re-fetched after
   *  a claim — and `aidTouched` freezes them against a re-fill the moment
   *  anybody edits one. So the database was corrected and the screen went on
   *  sending the old card on every claim, enrolment and FINGERPRINT
   *  VERIFICATION afterwards.
   *
   *  That is the counter's report: "first mutual has rejected the patient's
   *  fingerprint for no stated reason ... i keep getting this error when i
   *  try getting a fingerprint of a patient i just finished doing another
   *  claim for". The vault is asked about a beneficiary the finger does not
   *  belong to, holds a print for the member, and refuses with every score
   *  null — which is the one branch that prints "use index finger, and wipe
   *  the sensor". Nothing is wrong with the finger or the sensor.
   *
   *  And it is why the workaround was to remove the patient and search for
   *  them again: that re-fetches the record and resets `aidTouched`, so the
   *  fields finally refill with the funder's own values. Re-adding a patient
   *  changes nothing at First Mutual, which is what proves the fault was
   *  here and not there.
   *
   *  So the answer is taken. It overrides a typed value deliberately — this
   *  is not the record guessing over a card in a hand, it is the funder
   *  saying who they hold, and `the-fund-decides-the-verdict-never-guess-it`
   *  is the same rule from the other end. It is said out loud, because a
   *  number changing under somebody mid-claim with no explanation is its own
   *  kind of fault. */
  const tookTheirWord = useRef("");
  useEffect(() => {
    const theirs = asked.standing;
    if (!theirs) return;
    const code = (theirs.dependant_code_corrected || "").trim();
    const number = (theirs.membership_number_corrected || "").trim();
    if (!code && !number) return;
    // Once per answer. Without this the effect re-runs on every render that
    // touches the card and fights the dispenser for the field.
    const key = `${patient?.id ?? ""}|${number}|${code}`;
    if (tookTheirWord.current === key) return;
    tookTheirWord.current = key;

    const said: string[] = [];
    if (number && number !== aidMember.trim()) {
      setAidMember(number);
      said.push(`membership number ${number}`);
    }
    if (code && code !== aidDep.trim()) {
      setAidDep(code);
      said.push(`dependant code ${code}`);
    }
    if (!said.length) return;
    // The print in hand was matched against the card as it was, so it is no
    // longer evidence about the card as it now is. Same rule as editing the
    // card by hand, and the reason that rule exists.
    theClaimEventIsOver();
    toast.warn(
      `${schemeName} know this member as ${said.join(" and ")}, so the card`
      + ` on this screen has been corrected to match their answer.`
      + ` Take the print again.`);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [asked.standing, patient?.id]);

  /** This pharmacy's own record of the card, for the medical-aid panel.
   *
   *  The same three cells the patient card shows, from the same hook: a
   *  scheme, a member number and a dependant code, each double-clicked and
   *  typed over where it is read. What comes back is the lane's patient, so
   *  the claim estimate, the chips and the funder lookup are all reading the
   *  corrected record inside the same script. */
  const cover = usePatientCover(patient, setPatient);

  /** Which of NH263's three claim modes this dispensing is going to use.
   *
   *  THE FUNDER DECIDES IT, NOT A TICK ON A SCHEME ROW. It used to be that
   *  tick, a column four of the thirty-eight scheme rows
   *  carried - so two members of the same administrator behaved differently
   *  according to which imported row they happened to sit on, with nothing
   *  about either of them deciding it.
   *
   *  Their section 6.3 makes a signed claim the default and names three
   *  exceptions, all of them facts about the beneficiary: no readable prints,
   *  a child under their age bar, or a verification inside the linking
   *  window. The
   *  server works those out from the member lookup that already ran when this
   *  patient was chosen, so nothing here asks a second time and no control
   *  was added to this screen for it. See `services/biometric_mode.py`. */
  const signing = asked.standing?.biometric_mode || null;
  /** NOT ON A CLAIM THAT IS ONLY BEING WRITTEN DOWN.
   *
   *  A fingerprint is how a funder verifies the member on a claim we are
   *  SENDING them: it rides on the claim, and a funder that verifies by print
   *  refuses one that arrives without. A manual claim is not sent. It has
   *  already been answered somewhere else - on their portal, over the
   *  telephone, on paper - and this screen is recording what they said. There
   *  is no message for a print to ride on and nothing for it to prove.
   *
   *  So the counter was being stopped by a sensor to record a claim that was
   *  settled days ago, with "Take the print, or say it is going without one"
   *  - two answers to a question that should not have been asked. */
  const needsPrint = claiming && !manualClaim && signing?.mode === "sign";

  const splitKey = JSON.stringify(pricedItems) + `|${patient?.id ?? ""}|${JSON.stringify(aidCard)}`;
  useEffect(() => {
    if (!items.length) { setSplit(null); return; }
    let live = true;
    api.post<typeof split>("/api/claim-estimate", {
      patient_id: patient?.id ?? null, items: pricedItems, ...aidCard,
    })
      .then((d) => { if (live) setSplit(d); })
      // A figure that cannot be worked out must not stop anybody dispensing.
      // The split simply does not appear and the till does what it always did.
      .catch(() => { if (live) setSplit(null); });
    return () => { live = false; };
  }, [splitKey]);

  // What the tender rows are settling: the SHORTFALL, not the gross.
  //
  //  This used to be the basket at shelf prices. Choosing "Take payment now"
  //  for a scheme member therefore put the gross in front of the dispenser as
  //  the amount owed. Collecting it takes the funder's money out of the
  //  member's pocket while the claim for that same money is raised half a
  //  second later — the patient pays twice and the pharmacy is paid twice,
  //  which is the worst thing a till can do to somebody unwell and queueing.
  useEffect(() => {
    const gross = items.reduce(
      (n, i) => n + lineEach(i) * (i.quantity || 0), 0);
    // A held claim has not been sent, so nothing is promised on the scheme's
    // behalf: the patient settles the whole of it, as the server records.
    // The patient owes the whole of it unless a claim is actually on its way:
    // a held claim has not been sent, and "not this time" is not being sent at
    // all. Only a claim going NOW promises anything on the scheme's behalf.
    // AND ONLY WHERE THE SPLIT RESTS ON SOMETHING. With no terms recorded the
    // estimate answers the whole gross as the patient's, which is also what
    // the till would ask for if the claim were refused outright - so the
    // figure is the safe one either way, and the screen says beside it that
    // the claim's answer is what settles it.
    // A MANUAL CLAIM IS THE ONE CASE WHERE THE SHORTFALL IS ALREADY KNOWN.
    //
    // Every other branch here is an estimate - what the terms suggest, or
    // the whole gross where nothing can be estimated. This one is not: the
    // funder has answered, somebody is reading that answer off their screen,
    // and what is left is arithmetic. So it goes to the till as the figure
    // rather than as a guess, and it moves as the amounts are typed.
    if (manualClaim) { setDueNow(manualMoney.shortfall); return; }
    setDueNow(claiming && aidWhen === "now" && split && split.basis === "terms"
      ? split.patient_pays : gross);
  }, [items, split, claiming, aidWhen, manualClaim, manualMoney.shortfall]);

  /** The quote, as something a patient can take away and think about.
   *
   *  A quote is the one thing on this screen that leaves the building without
   *  any medicine attached to it. It is read at a kitchen table, compared
   *  against another pharmacy's, and brought back a week later, so it needs
   *  the pharmacy's name on it and a date it expires, or it comes back in a
   *  month with last month's prices on it and an argument attached.
   *
   *  Priced through the same endpoint the till uses, on the patient's own
   *  scheme. A quote worked out differently from the sale is worse than no
   *  quote at all.
   */
  async function printQuote() {
    if (items.length === 0) return;
    try {
      // Priced exactly as the label beside it is - see `printPriceQuote`,
      // which carries the reasoning. Both quoted the catalogue over the top of
      // a price somebody had set by hand; both now ask the question the footer
      // asks, so the sheet, the sticker and the screen agree.
      const priced = await api.post<any>("/api/script-totals", {
        items: pricedItems,
        medical_aid_id: patient?.medical_aid_id ?? null,
      });
      const head = await letterhead();
      const at = (i: number) => priced?.lines?.[i] ?? {};
      const total = priced?.totals?.gross ?? 0;
      const scheme = priced?.totals?.claim ?? 0;
      const own = priced?.totals?.patient_pays ?? 0;
      // A fortnight. Long enough to think it over, short enough that the price
      // on the paper is still the price in the system. One number, read by
      // the label too, so the sticker and the sheet cannot promise different
      // things about the same quote.
      const expires = new Date(Date.now() + QUOTE_HOLDS_DAYS * 86_400_000);

      printDocument(head, {
        kind: "Quotation",
        to: [patient ? `${patient.first_name} ${patient.last_name}` : "Customer",
             patient?.phone ?? ""].filter(Boolean),
        meta: [
          { label: "Date", value: new Date().toLocaleDateString() },
          { label: "Valid until", value: expires.toLocaleDateString() },
          ...(patient?.medical_aid
            ? [{ label: "Scheme",
                 value: `${patient.medical_aid.name}`
                      + (patient.medical_aid_number
                         ? ` · ${patient.medical_aid_number}` : "") }]
            : []),
          { label: "To pay", value: money(own), strong: true },
        ],
        columns: [
          { key: "item", label: "Medicine" },
          { key: "directions", label: "Directions" },
          { key: "qty", label: "Qty", numeric: true, width: "16mm" },
          { key: "price", label: "Price", numeric: true, width: "26mm" },
          { key: "scheme", label: "Scheme pays", numeric: true, width: "28mm" },
          { key: "own", label: "You pay", numeric: true, width: "26mm" },
        ],
        rows: items.map((line, i) => ({
          item: `${line.product.name} ${line.product.strength ?? ""}`.trim(),
          directions: line.dosage_instructions || "none",
          qty: String(line.quantity),
          price: money(at(i).gross ?? 0),
          scheme: money(at(i).claim ?? 0),
          own: money(at(i).levy ?? 0),
        })),
        totals: {
          directions: "Total",
          price: money(total), scheme: money(scheme), own: money(own),
        },
        note: "This is a quotation, not an invoice. Nothing has been dispensed "
            + "and no stock has been set aside. Prices hold until the date "
            + "above and are subject to the medicine being in stock and, where "
            + "a scheme is shown, to that scheme's authorisation on the day.",
      });
    } catch (e) {
      toast.error(errorText(e, "That quote could not be priced."));
    }
  }

  /* Nothing here is available to this person, so the screen says that instead
     of performing a dispensary that refuses every control one at a time.

     Only once the server has answered. `can` is false while the session loads,
     and a dispensary that flashes "you may not dispense" every morning before
     drawing itself is one nobody believes the second time. */
  if (session.known && !mayDispense) {
    return (
      <>
        <PageHead title="Dispensary" sub="Nothing on this screen is yours to use" />
        <div className="card empty">
          <p>
            Your account carries none of the dispensing permissions, so there
            is nothing here you could hand over. That is a setting, not a
            fault: whoever administers this pharmacy can add one on the role
            matrix, or grant it to you by name.
          </p>
          <p data-said className="muted">
            If you came here to serve somebody at the counter, the till is on
            the Point of Sale screen.
          </p>
          <Link className="btn secondary" to="/pos"><ArrowRight size={14} weight="bold" /> Go to Point of Sale</Link>
        </div>
      </>
    );
  }

  return (
    <div className="disp-dense">
      {/* Everything bound on this screen, including the commands that
          were added beside the original eleven. Read from what the
          registry holds rather than from one array, so a shortcut
          cannot exist here and be missing from this list. */}
      <KeyMap keys={bindings} open={showKeys} onClose={() => setShowKeys(false)} />
      {/* One line: what this screen is, which route is open, the routes you may
          switch to, and the four ways in. Hard right where they already were.
          It was a title, a sentence beneath it, a border and a margin: 98
          vertical pixels to say one word and one hint, on a screen that then
          had to scroll to reach the script. */}
      {/* The bar is what you can DO, and nothing else.

          The title said "Dispensary" on the dispensary screen, under a sidebar
          item called Dispensary that was already highlighted. Three statements
          of the same fact. Beside it the route hint described the tab that was
          already selected and visibly labelled.

          Between them they took about 330px of the bar, which is why the four
          buttons had to shrink to icons to fit. With the words gone the buttons
          keep their names, and a button that says "Alter script" needs no
          learning. */}
      <div className="disp-head">
        {/* What has already gone out. A dispensary is asked about yesterday's
            script several times a day: "did she collect it", "was that one
            paid for", "print that label again", and the only way to answer
            was to know the patient and open their record. */}
        {/* The three things somebody starts on this screen, where the hand
            already is. Everything below is the work; these are the ways in. */}
        {/* On the head line rather than a strip of its own. Still only where
            there is something to choose between: a bar with one tab in it
            offers a click that does nothing and hints at a door that is not
            there. */}
        {/* The script this is: its number on top, its date beneath. A new
            script has no number until it is dispensed, and says so rather than
            showing one that might not be the one it gets. */}
        <div className="disp-scriptid" aria-live="polite">
          {/* THE NUMBER ON SCREEN IS THE ONE PEOPLE READ OUT, so it can be
              taken. In front of it, and in front of the date with it, so the
              two lines stay aligned with each other.

              Only for a script that exists. `nextNumber` is what this capture
              WILL take when it is dispensed, and a number copied before it
              has been issued is a number that may belong to somebody else's
              script by the time it is pasted. */}
          <CopyNumber value={fromRx?.number}
                      what={fromRx?.draft ? "reference" : "Rx number"} />
          {/* ONE LINE, NOT A STACK. The number and its date were a
              two-line block beside a row of full-height buttons, so
              nothing in the head shared a centre with anything else and
              the copy mark had to be nudged up to the first line by hand.
              On one line the whole head has one middle: the mark, the
              number and the date all centre against New script and
              History across the page.
              THE DATE IS A CHIP, to its right. Under the number it was a
              second line of grey text competing with the number for the
              eye; beside it, quietly filled, it reads as what it is - a
              fact about the number, not a heading of its own. */}
          <span className={`disp-scriptid-no${fromRx || (!quoting && nextNumber) ? " is-number" : ""}`}>
            {typing ? "Label" : fromRx ? fromRx.number
              : quoting ? "Quote" : nextNumber ?? "New script"}
          </span>
          {/* THE NUMBER IS NOT EXPLAINED EVERY TIME IT IS SHOWN.
              It used to read "RX270100008 · 01 Jan, 2027 · taken on
              dispensing". The last three words are true - the number is a
              prediction rather than a reservation, so two tills can be told
              the same one and the first to dispense takes it - but they are
              furniture by the second script of the morning, and they were
              standing on the busiest line of the busiest screen.
              The fact is kept, on the number itself, where somebody
              wondering about it will look. Asked for directly. */}
          <span className="disp-scriptid-when"
                title={nextNumber && !fromRx && !quoting && !typing
                       ? "The next number, taken when this script is "
                         + "dispensed. Another till dispensing first takes it."
                       : undefined}>
            {fmtDate(fromRx?.date ?? new Date().toISOString().slice(0, 10))}
            {typing ? " · not a script" : fromRx?.draft ? " · N-Repeat"
              : fromRx ? "" : quoting ? " · not a script" : ""}
          </span>
        </div>
        <span className="spacer" />
        <div className="page-actions">
          <button className="btn secondary" onClick={newScript}>
            <Plus size={14} weight="bold" /> New script
          </button>
          <button className="btn secondary" onClick={() => { newScript(); setQuoting(true); }}>
            <Receipt size={14} /> New quote
          </button>
          {/* Only with something on the table: with an empty one it is New
              quote, which is the button directly to its left. */}
          {items.length > 0 && (
            <button className="btn secondary" onClick={flipQuoting}
                    title={quoting
                      ? "Keep these medicines and capture them as a script"
                      : "Keep these medicines and price them as a quote, "
                        + "without dispensing anything"}>
              <ArrowsClockwise size={14} />{" "}
              {quoting ? "Make it a script" : "To quote"}
            </button>
          )}
          <button className="btn secondary"
                  onClick={() => { setTyping(false); setAltering(true); }}
                  title={fromRx && !fromRx.draft
                    ? `Correct what is still outstanding on ${fromRx.number}`
                    : "Find a captured script and correct it"}>
            <PencilSimpleLine size={14} /> Alter script
          </button>
          {/* Beside Alter script, because they answer the same question. This
              script is wrong. For the two cases: part of it (alter) and all of
              it, before anything has gone out (cancel). Only on a saved script;
              a new capture is cleared with New script. */}
          {fromRx && !fromRx.draft && (
            <button className="btn secondary"
                    disabled={!mayCancelScript}
                    title={mayCancelScript
                      ? "Take this script off the worklist, with the reason"
                      : "A pharmacist or a manager cancels a script"}
                    onClick={() => openCancel({ id: fromRx.id, number: fromRx.number,
                                                patient: patient ? `${patient.first_name} ${patient.last_name}` : undefined,
                                                lines: items.length })}>
              <XCircle size={14} /> Cancel script
            </button>
          )}
          {/* A LABEL WITH NO DISPENSING BEHIND IT. For something already on
              the shelf, or handed over the counter and paid at the till. It
              sits here because this is where somebody stands when they want
              one, and not under the print menu, which prints what is on the
              screen — this prints what is not. */}
          <button className="btn secondary" onClick={() => setTyping(true)}>
            <Textbox size={15} /> Type a label
          </button>
          <Link className="btn secondary" to="/dispensing-history">
            <ClockCounterClockwise size={17} /> History
          </Link>
          {/* THE PERFORMANCE SCREEN IS NOT THE DISPENSER'S QUESTION.
              It was put here on the reasoning that a manager asks it from
              the same place; a manager has the nav, and the dispenser has
              a patient waiting. The screen itself is unchanged and still
              reached from there - only this shortcut is gone. */}
        </div>
      </div>

      {/* Work on the left, worklist on the right. The queue has to be in view
          while dispensing happens. A panel you navigate to is a panel checked
          twice a day. It stacks below laptop width, where a 320px column would
          leave no room for the work itself. */}
      <div className="disp-with-worklist">
      <div>
      {reprintRx !== null && (
        <LabelSheet rxId={reprintRx} onClose={closeReprint} />
      )}

      {/* The script filed against the claim that has just been captured. Over
          the result rather than instead of it: the dispenser is still reading
          what the funder said, and closing this puts them back on it. */}
      {/* The paper behind a script that raised no claim - which is every cash,
          card and account dispensing. Over the result for the same reason the
          claim's is: closing it puts the dispenser back on what they were
          reading. */}
      {donePaper && doneRxId && (
        <ScriptPaper
          /* The id alone. The dialog's own request carries the script number
             and the patient, and the bar it is opened from has neither. */
          script={{ prescriptionId: doneRxId }}
          onClose={() => setDonePaper(false)}
          onChanged={() => {
            paperOnTheScript(doneRxId)
              .then(setDonePaperCount)
              .catch(() => undefined);
          }} />
      )}

      {/* THE BAG WITHDRAWN, FROM THE CONSOLE'S OWN ROW.
          The dialog asks the server what would happen, prints the figures it
          answers with and only then writes - so nothing here works anything
          out. Afterwards the sale and the bag have both changed underneath
          the result, so it steps out of the way rather than showing figures
          that were true a moment ago. */}
      {cancelBag !== null && (
        <NotDispensed dispensingId={cancelBag}
                      onClose={() => setCancelBag(null)}
                      onDone={(said, saleId) => {
                        setCancelBag(null);
                        toast.ok(said || "The bag was withdrawn.");
                        doing.retire(bagName(saleId));
                        setCapture(null); setCapturePaper(false);
                        setDonePaper(false); setDoneSale(null);
                        setWorklistNonce((n) => n + 1);
                      }} />
      )}

      {capturePaper && capture && (
        <ClaimPaper
          claim={{ claimId: capture.claim_id,
                   claimNumber: capture.claim_number,
                   patient: capture.patient,
                   memberNumber: capture.member_number,
                   scheme: capture.funder,
                   at: capture.captured_at || "" }}
          onClose={() => setCapturePaper(false)}
          onChanged={() => {
            api.get<{ documents: { link?: { removed_at: string | null } }[] }>(
              `/api/claiming/claims/${capture.claim_id}/documents`)
              .then((r) => setCapturePaperCount(
                r.documents.filter((x) => !x.link?.removed_at).length))
              /* The button's wording is a courtesy; the dialog behind it has
                 already said what happened. A failed recount leaves the
                 wording as it was rather than putting an error over a
                 capture the dispenser is still reading. */
              .catch(() => undefined);
          }} />
      )}

      {/* The driver named into the round's own field, which is the short
          form; the full one below is still there for a licence and a vehicle. */}
      {newDriver.modal}

      {/* Entered here, used here. The new driver is selected the moment it
          saves, because somebody who has just typed a name into this dialog
          has already chosen them. */}
      {addingDriver && (
        <DriverForm
          onClose={() => setAddingDriver(false)}
          onSaved={(d: any) => {
            setDrivers((all) => [...all.filter((x) => x.id !== d.id), d]);
            setDriverId(d.id);
            setAddingDriver(false);
          }}
        />
      )}


      {/* Nothing on this screen commits while it is a quote, so it says so
          once, plainly, at the top. A mode you cannot see is a mode somebody
          forgets they are in. */}
      {quoting && (
        <div className="alert warn no-print quote-note">
          <span>
            <b>Quote.</b> Nothing is dispensed, no stock moves, no claim.
          </span>
          {/* The same act as the button in the page actions, through the
              same function, so the script number is refreshed on this route
              too. It stays here as well because this is where somebody is
              looking when they decide: the banner is the thing that told
              them they were quoting. */}
          <button className="btn ghost small" onClick={flipQuoting}>
            Turn it into a script
          </button>
        </div>
      )}

      {/* TYPING A LABEL IS A MODE OF THIS SCREEN, like quoting.
          It was a modal over the console, and a modal is the wrong shape for
          work: sixteen lines is not a question to answer and get out of. The
          banner says what is going on, the bottom actions below change to
          Print, and the way out is here rather than a cross in a corner. */}
      {typing && (
        <div className="alert warn no-print quote-note">
          <span>
            <b>Typed label.</b> For something already on the shelf, or handed
            over the counter. Nothing is dispensed, no stock moves, no claim.
          </span>
          <button className="btn ghost small" onClick={() => setTyping(false)}>
            Back to dispensing
          </button>
        </div>
      )}



      {/* THE STEP TRAIL IS GONE.

         It was three chips across the top saying "1 Medicine", "2 Patient &
         prescriber", "3 Safety check & dispense", appearing the moment a
         medicine was chosen. Two objections, and the second is the one that
         settles it.

         It said what the screen below it already says. The sections it named
         are numbered headings twelve pixels lower, in the same order, in the
         same words. Its own note here used to admit that, and drew the wrong
         conclusion from it: hide the strip on a short screen and keep it on a
         tall one, as though the duplication were a question of space rather
         than of it being a duplication.

         And it could not count. `steps_last_number` returned the number of
         steps BEFORE the last one rather than the last one's own number, so a
         prescription with no controlled line showed "2 · Patient &
         prescriber" beside "2 · Safety check & dispense". Every shape except
         an empty basket was wrong, and an empty basket is the one shape the
         trail did not render. A progress display that miscounts the progress
         is worse than no progress display: it is the screen telling a
         dispenser something untrue about where they are.

         The headings below carry the order. The button at the bottom carries
         what is still missing, in the same sentence this used to carry, and
         it has always been the thing a dispenser actually looks at. */}
        <div className="rx-split">
          <div>
            {/* The controlled-substance notice, in the colour this product
                already uses for a schedule, rather than an orange written into
                the element that stayed the same in both themes. */}
            {/* ONE FACT, NOT A PARAGRAPH.
                Three sentences of regulation stood here, and anybody allowed
                on this tab already knows that controlled medicines need a
                pharmacist and go in the register: it is why they are on this
                tab. What changes what they do next is the repeat rule, so
                that is what it says. */}
            {/* Shown when the SCRIPT calls for it, not when a tab is open.
                On the tab it asserted a rule about the strictest schedule over
                every script captured there, including the ones with no
                controlled line on them at all. */}
            {/* AND NOW IT SAYS NOTHING, BECAUSE THE SCREEN ALREADY DOES.
                This notice has been cut twice: three sentences of
                regulation, then one. The one that was left told a DD
                dispenser two things, and the screen was already telling
                them both in the place where they matter.
                  - "permits no repeats": the repeats box and the
                    auto-refill selector are DISABLED when the schedule's
                    policy allows none, with "Schedule N: no repeats
                    permitted" beside them in the line's own dialog.
                  - "needs the checking pharmacist's initials": the Checked
                    by field is on the bar and again at Finish, and the
                    dispensing is refused without it.
                A banner across the top of the console repeating both is a
                rule announced to somebody who has not done anything yet,
                and it pushed the patient, the prescriber and the first
                medicine down the page on exactly the scripts that need the
                most care. Asked for directly: it should be removed. */}

            {/* PATIENT, PRESCRIBER AND MEDICINE ARE NOT DRAWN WHILE A
                LABEL IS BEING TYPED.
                A typed label has no patient, no prescriber and no medicine:
                nothing is dispensed, no stock moves and no claim is raised,
                which the banner above says in those words. Three fields
                asking for all three of them sat above the typing, so the
                screen asked for a script while telling the dispenser this
                was not one. Reported from the counter as fields that need
                to be removed, and they do. */}
            {!typing && (
            <div className="card sec sec-patient" id="step-patient">
              {/* No heading. The lane is three labelled fields. Patient,
                  Prescriber, Medicine. And a heading over them said nothing
                  the labels do not. The schedule badge stays, because THAT is not
                  obvious from anything else on the row. */}
              {/* THE SCHEDULE TAG IS NOT HERE ANY MORE.
                  It sat on a band of its own under the three fields, which
                  gave the lane a fourth row and a rounded outline round one
                  word, and the band is what somebody at the counter saw as
                  the layout breaking. It is a fact about the MEDICINES on the
                  script, so it is now at the far end of the Medicine column's
                  own heading, where the thing it describes is. */}
              {/* FIRST. Who this is for.
                  It is not REQUIRED first, and that is the distinction the
                  old gating lost: somebody buying a cough syrup is still not
                  registered, the counter section below still takes a walk-in
                  name, and Finish still only insists on a patient where a line
                  needs a script. What changed is that the field is drawn from
                  the moment the screen opens, so a dispenser holding a script
                  can start where the script starts instead of having to put a
                  medicine on it first to make the patient field appear. */}
              {patient ? (
                <div className="lane-field is-picked disp-patient-picked">
                  <span className="dpp-who"
                        onMouseEnter={(e) => showTip(e,
                          `${patient.first_name} ${patient.last_name} · ID ${patient.id_number || "Not on file"}`, false)}
                        onMouseLeave={() => setTip(null)}>
                    {/* THE NAME, AND NOTHING COMPETING WITH IT.
                        An identity number truncated to "ID 63-19284..." is
                        not an identity number - it cannot be read off,
                        checked or typed - and it was taking half the width
                        of the one field whose job is to say who this is.
                        The whole number is still on the hover, and in the
                        patient's own record. */}
                    <span className="cell-text">
                      <b>{patient.first_name} {patient.last_name}</b>
                    </span>
                  </span>
                  {/* ONE BUTTON, BECAUSE THE REST ARE ON THE KEYBOARD.
                      This held five: allergies, repeats due, prescription
                      history, patient details and a cross to change
                      patient. Every one of them is also an F-key along the
                      bottom of this screen, labelled, which is where a
                      dispenser's hand already is.

                          "remove all the buttons that are in the filled
                           field, its redundancy becuase we already have
                           them at the keys bottom there ... just leave an
                           edit button with an icon"

                      WHAT THIS REMOVES, said plainly because one of them
                      was not merely a shortcut: the allergies button
                      carried a COUNT and turned red when the patient had
                      any, so it was the only allergy signal on this row.
                      That warning now lives only in the details panel and
                      in the dispensing check at Finish, which does still
                      block. If that is too quiet, the answer is a mark
                      that is not a button - say so and I will put one
                      back. */}
                  <button type="button" className="lane-icon-btn dpp-edit"
                          onClick={() => setEditPatient(true)}
                          title="Edit this patient"
                          aria-label="Edit this patient">
                    <PencilSimple size={14} />
                  </button>
                  {/* AND THE CROSS STAYS. It is not one of the five: those
                      were shortcuts to panels the F-keys already open, and
                      this TAKES THE PATIENT OFF THE SCRIPT. It is the one
                      destructive thing on the row, which is why it is also
                      the shape and the colour used for removing a line
                      from the table below - one gesture for "take this
                      off", wherever a counter meets it. */}
                  <button type="button" className="lane-icon-btn is-danger dpp-change"
                          onClick={() => setPatient(null)}
                          title="Change patient" aria-label="Change patient">
                    <X size={14} weight="bold" />
                  </button>
                </div>
              ) : shotReading ? (
                /* A PHOTOGRAPH IS BEING READ AND THE PATIENT IS ABOUT TO LAND
                   HERE, so this is the one place a skeleton belongs: the spot
                   a fetched value goes into. The label and the lane around it
                   are drawn as they always are.

                   It stands in for the search field rather than sitting beside
                   it, and only while the console is EMPTY. On a console with
                   work on it the reading is an offer and this field stays a
                   field, because a dispenser mid-script must not lose the box
                   they were about to type a name into. */
                <div className="lane-field disp-patient-field is-waiting"
                     aria-live="polite"
                     aria-label="Reading the patient off the photographed script">
                  <Block w="58%" h={14} />
                </div>
              ) : (
                <>
                  {/* Labelled, like every other field. Without one this input
                      started 170px to the left of the prescriber directly
                      below it, and two adjacent rows with two different left
                      edges is what the whole band was being judged on. */}
                  {/* The field's name where the placeholder goes, and what to
                      type only once the cursor is in it. A label beside a narrow
                      field spent a fifth of its width on one word. */}
                  <div className="lane-field disp-patient-field">
                    <input id="disp-patient" data-hk="patient" type="search"
                      aria-label="Patient: search by name, ID number, phone or medical aid number — or type a script, draft or claim number to open that script"
                      placeholder={laneFocus === "patient" ? PATIENT_HINT : "Patient"}
                      value={patientQ}
                      onFocus={() => setLaneFocus("patient")}
                      onBlur={() => setLaneFocus(null)}
                      onChange={(e) => setPatientQ(e.target.value)}
                      // The arrows walk the matches and Enter takes one. The
                      // blur is deliberately NOT cancelled here: these rows
                      // are plain divs under the field rather than a menu, so
                      // nothing closes out from under the keyboard.
                      // WHICHEVER LIST IS UNDER THE BOX. A number shows
                      // scripts and a name shows patients; they are never
                      // both there, so one cursor is enough and Enter means
                      // exactly one thing at a time.
                      onKeyDown={(e) => {
                        if (scriptHits.length) { scriptList.keys(e); return; }
                        patientList.keys(e);
                      }} />
                    <UserCircle className="lane-icon tone-person" size={15} weight="bold" aria-hidden="true" />
                  </div>
                  {/* The end of the search is the beginning of the work.
                      "No match" used to be where this screen stopped: the
                      person is standing there with a script, and the dispenser
                      had to leave for the patient register, type the name
                      again, and come back to an empty basket. */}
                  {/* THE SEARCH THAT NEVER RAN, WITH A BUTTON BESIDE IT.
                      "Nobody on file matches" and an Add them button, over a
                      lookup that failed, is how a patient gets a second record.
                      The history the next dispenser reads is then the half of
                      it that sits under the other one. */}
                  {/* THE SCRIPTS A NUMBER FOUND, in the same place the
                      patient rows appear, because it is the same question -
                      what is this piece of paper - and a separate list
                      somewhere else would be a second thing to look at. */}
                  {scriptHits.map((rx, i) => (
                    <div key={`rx${rx.id}`}
                         className={`product-pick${scriptList.row(i).className}`}
                         onMouseEnter={scriptList.row(i).onMouseEnter}
                         onClick={() => void openFoundScript(rx)}>
                      <span>
                        <b>{rx.rx_number || rx.draft_ref || `#${rx.id}`}</b>{" "}
                        <span className="muted">
                          {rx.patient
                            ? `${rx.patient.first_name} ${rx.patient.last_name}`
                            : "no patient on it"}
                        </span>
                      </span>
                      <span className="muted">
                        {(rx.items ?? []).length} line(s)
                        {rx.status === "draft" ? " · draft" : ""}
                      </span>
                    </div>
                  ))}
                  {/* A LOOKUP THAT DID NOT RUN SAYS SO. An empty list here
                      would send a dispenser to capture a script that is
                      already on file, under a second number. */}
                  {scriptsFailed && (
                    <div className="pick-none">
                      <span>
                        That script lookup could not be run, so this says
                        nothing about whether the script is on file. Type the
                        number again rather than capturing it afresh.
                      </span>
                    </div>
                  )}
                  {!scriptsFailed && looksLikeAPaperNumber(patientQ)
                   && scriptHits.length === 0 && (
                    <div className="pick-none">
                      <span>
                        No script, claim or draft on file carries
                        &ldquo;{patientQ.trim()}&rdquo;.
                      </span>
                    </div>
                  )}
                  {patientsFailed && patientQ.trim().length >= 2 && (
                    <div className="pick-none">
                      <span>
                        That lookup could not be run, so this says nothing about
                        whether they are on file. Type the name again before
                        registering them.
                      </span>
                    </div>
                  )}
                  {/* DO YOU MEAN, BEFORE ADD THEM.
                      One letter out in a surname ended at "Nobody on file
                      matches" with a button beside it that registers the
                      patient again, and the history the next dispenser reads
                      is then the half of it sitting under the other one. The
                      rows are the ordinary picker rows, so accepting one is
                      the same press as accepting a match. */}
                  {patients.length === 0 && patientsNear.length > 0 && (
                    <div className="pick-mean">Do you mean</div>
                  )}
                  {patients.length === 0 && patientsNear.map((p, i) => (
                    <div key={`near-${p.id}`}
                      className={`product-pick pick-person is-near${patientList.row(i).className}`}
                      onMouseEnter={patientList.row(i).onMouseEnter}
                      onClick={() => choosePatient(p)}>
                      <span>
                        <b>{p.last_name}, {p.first_name}</b>
                        {p.profile_number && <span className="muted mono"> {p.profile_number}</span>}
                        <span className="muted"> {p.id_number}</span>
                      </span>
                      <span className="muted">{p.medical_aid?.name ?? "Private"}</span>
                    </div>
                  ))}
                  {!patientsFailed && patientQ.trim().length >= 2 && patients.length === 0 && (
                    <div className="pick-none">
                      <span>Nobody on file matches &ldquo;{patientQ.trim()}&rdquo;.</span>
                      <button type="button" className="btn secondary small"
                              onClick={() => setNewPatient(true)}><Plus size={14} weight="bold" />
                        Add them
                      </button>
                    </div>
                  )}
                  {/* AND WHERE WHAT WAS TYPED IS A CARD, ASK WHOSE IT IS.
                      Only under an empty result, and only once the `near`
                      pass has also found nobody - that pass already widens
                      a membership number on both sides, so a patient held
                      as "…-00" is found when "…-01" is typed. Reaching
                      here means the card is genuinely not in the book.

                      The medical aid has to be chosen because their
                      platform answers one administrator at a time; see
                      `WhoHoldsThisCard`. Nothing is written until Add. */}
                  {patients.map((p, i) => (
                    <div key={p.id}
                      className={`product-pick pick-person${patientList.row(i).className}`}
                      onMouseEnter={patientList.row(i).onMouseEnter}
                      onClick={() => choosePatient(p)}>
                      <span>
                        <b>{p.last_name}, {p.first_name}</b>
                        {p.profile_number && <span className="muted mono"> {p.profile_number}</span>}
                        <span className="muted"> {p.id_number}</span>
                      </span>
                      <span className="muted">{p.medical_aid?.name ?? "Private"}</span>
                    </div>
                  ))}
                  {/* OURS FIRST, THEN THEIRS - AND BOTH, BECAUSE ONE
                      MEMBERSHIP IS A HOUSEHOLD.

                          "sometimes we have local patient who are using the
                           same medical aid number but a different suffix,
                           an example would be [14305110], it also used by
                           arnold, so i think we should put the list of the
                           available/local patients using that same medical
                           aid number first in the list and then the ones
                           from the medical aid"

                      The first version hid this the moment ANY local
                      patient matched the card, so a card whose principal
                      member is on file could never reach the dependant who
                      is not - and 14305110 is exactly that: Arnold is
                      here, his daughter is not, and she is the one at the
                      counter.

                      So the people on file are listed above, in the
                      ordinary rows, and this sits under them offering the
                      rest of the household. It is the same shape as the
                      patient modal, where choosing an aid and a number
                      lists everybody on the membership. */}
                  {!patientsFailed && couldBeACard(patientQ) && (
                    <WhoHoldsThisCard
                      number={patientQ.trim()}
                      aids={schemes}
                      alsoHere={patients.length + patientsNear.length}
                      // THE NAME GOES IN THE BOX WHILE THE RECORD IS MADE.
                      // Not the patient - they have no id yet, and a
                      // half-made patient on a dispensing console is how a
                      // script gets attached to nobody. Just what was
                      // typed, replaced by their name, so the counter can
                      // see who they chose and get on with the script.
                      onAdding={(name) => setPatientQ(name)}
                      // THE FORM OPENS NOW, ON WHAT THE FUNDER SAID.
                      //
                      //     "when the 'add it' button is clicked the patient
                      //      adding modal should open together with all
                      //      lookup details including phone number if
                      //      possible and the user can add other details
                      //      that wont be in"
                      //
                      // Eleven of this form's twelve boxes come back in the
                      // lookup. The twelfth is allergies, which no medical
                      // aid holds - so that is exactly what is left to type,
                      // and it can be typed while the record is being made.
                      onDraft={(d) => {
                        setCardMade(null);
                        setShotDraft({
                          first_name: d.first_name || "",
                          last_name: d.last_name || "",
                          date_of_birth: (d.date_of_birth || "").slice(0, 10),
                          id_number: d.id_number || "",
                          phone: d.phone || "",
                          email: d.email || "",
                          address: d.address || "",
                          // THE AID THAT WAS ASKED, not the console's.
                          // Searching a number for somebody who is not on
                          // file yet leaves the console's scheme empty, so
                          // this opened the form with no medical aid and
                          // the save wrote that blank over a record that
                          // had been created with the right one. The
                          // patient then read as a private one.
                          medical_aid_id: d.aid_id || aidScheme,
                          medical_aid_number: d.number,
                          dependent_code: d.code || "00",
                        });
                        setNewPatient(true);
                      }}
                      onAdded={(p) => {
                        // IT EXISTS NOW. If the counter is still filling the
                        // form in, the dialog quietly becomes an edit of this
                        // record; if they have already closed it, this is the
                        // old behaviour exactly - choose them and move on.
                        setCardMade(p);
                        clearPatients();
                        if (!newPatientNow.current) choosePatient(p);
                      }} />
                  )}
                </>
              )}
              {/* Read before the first medicine goes on the script, not after
                  the basket is built. Whether the scheme is paying changes
                  whether this should be supplied on credit at all. */}

              {/* The two halves of one question. Who is this for, and who
                  wrote it. A script has never had one without the other, and
                  they were taking a row each. */}
              {/* SECOND. Who wrote it.
                  Drawn always, like the patient, and for the same reason: a
                  field that appears only after the basket has been built
                  cannot be the second thing anybody fills in. A counter sale
                  simply leaves it empty — nothing asks for it, and the
                  consultation card below is where a counter supply records
                  what was asked and what was said. */}
              {/* The prescriber, searched and listed like the patient and the
                  medicine. It was a dropdown whose list was a popover as narrow
                  as its own field, the one field on the lane that behaved
                  differently from the two beside it. */}
              {(() => {
                const doctor = doctors.find((d) => d.id === doctorId) ?? null;
                if (doctor) {
                  return (
                    <div className="lane-field is-picked disp-doctor"
                         title={`${doctor.name} · practice ${doctor.practice_number || "Not on file"}`
                           + (doctor.phone ? ` · ${doctor.phone}` : "")}>
                      <span className="dpp-who"
                            onMouseEnter={(e) => showTip(e,
                              `${doctor.name} · practice ${doctor.practice_number || "Not on file"}`, false)}
                            onMouseLeave={() => setTip(null)}>
                        <span className="cell-text">
                          <b>{doctor.name}</b>
                          <span className="muted">
                            {" · "}
                            {doctor.practice_number || "no practice no."}
                            {doctor.ahfoz_number ? ` · AHFoZ ${doctor.ahfoz_number}` : ""}
                          </span>
                        </span>
                      </span>
                      {/* THE PRESCRIBER'S OWN RECORD, REACHED FROM THE LANE.
                          The patient beside them carries four tools and the
                          prescriber carried one X. The number that matters
                          here is the AHFoZ one: a claim naming a prescriber
                          their register cannot place is adjudicated against
                          nobody, and the fix is one field on this row. The
                          button marks itself where that field is empty, so
                          the refusal is seen before the claim is sent rather
                          than on the answer that comes back. */}
                      <span className="lane-tools" role="toolbar"
                            aria-label="About this prescriber">
                        <button type="button"
                                className={`lane-tool${doctor.ahfoz_number
                                  ? "" : " is-alert"}`}
                                title={doctor.ahfoz_number
                                  ? `Prescriber details · AHFoZ ${doctor.ahfoz_number}`
                                  : "No AHFoZ number on this prescriber, which "
                                    + "a funder adjudicates the claim against"}
                                aria-label="Prescriber details"
                                onClick={() => setEditingDoctor(doctor)}>
                          <Stethoscope size={17}
                                       weight={doctor.ahfoz_number ? "regular" : "fill"} />
                        </button>
                      </span>
                      <button type="button" className="lane-icon-btn" onClick={() => setDoctorId("")}
                              title="Change prescriber" aria-label="Change prescriber">
                        <X size={14} weight="bold" />
                      </button>
                    </div>
                  );
                }
                /* THE PRESCRIBER IS ALSO ABOUT TO LAND HERE. Only the
                   patient's spot waited, so a reading in flight drew one
                   skeleton and left the two fields beside it looking ready
                   for typing that was about to be overwritten. */
                if (shotReading) {
                  return (
                    <div className="lane-field disp-doctor is-waiting"
                         aria-live="polite"
                         aria-label="Reading the prescriber off the photographed script">
                      <Block w="52%" h={14} />
                    </div>
                  );
                }
                return (
                  <div className="lane-field disp-doctor">
                    <input id="disp-doctor" data-hk="doctor" type="search"
                      aria-label="Prescriber: search by name or practice number"
                      placeholder={laneFocus === "doctor" ? PRESCRIBER_HINT : "Prescriber"}
                      value={doctorQ}
                      onFocus={() => setLaneFocus("doctor")}
                      onBlur={() => setLaneFocus(null)}
                      onChange={(e) => setDoctorQ(e.target.value)}
                      onKeyDown={(e) => { doctorList.keys(e); }} />
                    <Stethoscope className="lane-icon tone-prescriber" size={15} weight="bold" aria-hidden="true" />
                  </div>
                );
              })()}
              {doctorId === "" && doctorQ.trim().length >= 2 && (() => {
                /* WORD BY WORD, AND OVER EVERYTHING A PRESCRIBER IS KNOWN BY.
                   The phrase was compared whole against a joined string, so
                   "Machingura A" found nobody while "A Machingura" found her:
                   the order somebody happens to type a name in decided
                   whether their prescriber existed. The speciality and the
                   telephone number are here because "the paediatrician at
                   Avenues" is how a counter actually describes one. */
                /* Worked out above, where the keyboard can read them too.
                   A list the arrows walk has to be the same list that is
                   drawn, and two computations of it would drift. */
                const hits = doctorHits;
                const near = doctorNear;
                if (hits.length === 0 && doctorsUnknown) {
                  /* "No prescriber matches" plus an Add them button, on a list
                     that was never read, is how a duplicate prescriber gets
                     created — and a claim then goes out against a fresh record
                     with no practice number on it. */
                  return (
                    <div className="pick-none">
                      <span>
                        The prescribers could not be read, so nothing here says
                        this one is not on file. Reload before adding them.
                      </span>
                    </div>
                  );
                }
                if (hits.length === 0) {
                  /* NOBODY ON THE SHOP'S OWN LIST. Before offering to invent a
                     record, show who the country says is licensed to write
                     this script. Typing a prescriber from nothing, in front of
                     a queue, is what produces a second spelling of somebody
                     already on file and a practice number that was guessed. */
                  return (
                    <>
                      {/* BEFORE THE NATIONAL REGISTER AND BEFORE Add them:
                          whoever on this pharmacy's own list was nearly
                          typed. A second spelling of a prescriber already on
                          file carries no practice number, and a claim
                          against one is refused weeks later. */}
                      {near.length > 0 && (
                        <div className="pick-mean">Do you mean</div>
                      )}
                      {near.map((d, i) => (
                        <div key={`near-${d.id}`}
                             className={`product-pick doc-pick pick-prescriber is-near${doctorList.row(i).className}`}
                             onMouseEnter={doctorList.row(i).onMouseEnter}
                             onClick={() => chooseDoctor(d)}>
                          <span>
                            <b>{d.name}</b>
                            {d.phone && <span className="muted"> · {d.phone}</span>}
                          </span>
                          <span className="doc-nums">
                            {d.practice_number
                              ? <span className="doc-num"><span>Prac</span><b>{d.practice_number}</b></span>
                              : <span className="doc-num is-missing"><span>Prac</span><b>none</b></span>}
                          </span>
                        </div>
                      ))}
                      <div className="pick-none">
                        <span>No prescriber on file matches &ldquo;{doctorQ.trim()}&rdquo;.</span>
                        <button type="button" className="linkish"
                                onClick={() => setNewDoctor({
                                  name: doctorQ.trim(), practice_number: "",
                                  ahfoz_number: "", phone: "" })}>
                          Add them
                        </button>
                      </div>
                      {registered.length > 0 && (
                        <div className="reg-head">{registerSaid}</div>
                      )}
                      {registered.map((r) => (
                        <div key={`reg-${r.id}`}
                             className={`product-pick doc-pick pick-prescriber is-register${
                               takingOn === r.id ? " is-busy" : ""}`}
                             onClick={() => { if (!takingOn) void useRegistered(r); }}>
                          <span>
                            <b>{r.title ? `${r.title} ${r.name}` : r.name}</b>
                            {r.speciality && (
                              <span className="muted"> · {r.speciality}</span>
                            )}
                          </span>
                          <span className="doc-nums">
                            {r.on_file
                              ? <span className="doc-num"><span>Already</span><b>on file</b></span>
                              : <span className="doc-num is-missing"><span>Prac</span><b>none</b></span>}
                          </span>
                        </div>
                      ))}
                    </>
                  );
                }
                return hits.map((d, i) => (
                  <div key={d.id}
                       className={`product-pick doc-pick pick-prescriber${doctorList.row(i).className}`}
                       onMouseEnter={doctorList.row(i).onMouseEnter}
                       onClick={() => chooseDoctor(d)}>
                    <span>
                      <b>{d.name}</b>
                      {d.phone && <span className="muted"> · {d.phone}</span>}
                    </span>
                    {/* The numbers a claim is paid on, where the medicine
                        search puts its price: the thing being chosen between
                        when two prescribers share a surname, and the thing a
                        funder rejects the claim for when it is missing. */}
                    <span className="doc-nums">
                      {d.practice_number
                        ? <span className="doc-num"><span>Prac</span><b>{d.practice_number}</b></span>
                        : <span className="doc-num is-missing"><span>Prac</span><b>none</b></span>}
                      {d.ahfoz_number && d.ahfoz_number !== d.practice_number && (
                        <span className="doc-num"><span>AHFoZ</span><b>{d.ahfoz_number}</b></span>
                      )}
                    </span>
                  </div>
                ));
              })()}
              {/* THIRD, BECAUSE IT IS THE THIRD THING ASKED.
                  This was first, on the reasoning that the medicine is what
                  somebody types first. It is not. A dispenser is handed a
                  script and reads it in the order it is written: who it is
                  for, who wrote it, then what is on it. Asked for, in those
                  words.

                  The reason it was first is that the other two did not exist
                  until a medicine had been chosen — they were gated on
                  `needsScript`, which is computed FROM the basket — so the
                  lane genuinely could not start with the patient. It can now:
                  both fields are always there, and the gate that remains is on
                  whether a script is REQUIRED, not on whether the field is
                  drawn.

                  The heading went with the reorder: a table under a search box
                  labelled "Medicine" does not need telling it holds script
                  items. */}
              {shotReading ? (
                /* The box the first medicine would be typed into. A reading
                   is about to fill the table under it, so it waits with the
                   rest rather than inviting a search that is about to be
                   answered. */
                <div className="lane-field disp-medicine is-waiting"
                     aria-live="polite"
                     aria-label="Reading the medicines off the photographed script">
                  <Block w="46%" h={14} />
                </div>
              ) : (
              <div className="lane-field disp-medicine">
                <input data-hk="product" id="disp-product" type="search"
                  // One box, one sentence. It named the tab's schedules, which
                  // was a promise about what the search would offer; it now
                  // offers whatever this person may dispense, and the badge on
                  // each result says which schedule that one is.
                  aria-label="Medicine: search by name"
                  placeholder={laneFocus === "product" ? MEDICINE_HINT : "Medicine"}
                  value={productQ}
                  onFocus={() => setLaneFocus("product")}
                  onBlur={() => setLaneFocus(null)}
                  onChange={(e) => setProductQ(e.target.value)}
                  onKeyDown={(e) => {
                    // A scanner's Enter, not a person's: check the pack.
                    if (e.key === "Enter" && looksLikeCode(productQ)) {
                      e.preventDefault();
                      const code = productQ.trim();
                      setProductQ("");
                      scanPack(code);
                      return;
                    }
                    // The arrows walk the matches; Enter takes the one under
                    // the cursor.
                    if (productList.keys(e)) return;
                    // AND AN ENTER WITH NOTHING TO TAKE IS THE END OF THE
                    // SCRIPT. The box is empty, the dispenser has stopped
                    // typing medicines, and the next thing they were going to
                    // do is reach for the mouse and press Finish. This is
                    // that press. `endOfTheLine` goes wherever the script is
                    // still unanswered and opens Pay and dispense when it is
                    // not, so holding Enter down walks the whole capture and
                    // stops at the one question that is left.
                    if (e.key === "Enter" && !productQ.trim()) {
                      e.preventDefault();
                      endOfTheLine();
                    }
                  }} />
                {/* The camera, for a counter that has no scanner on it. A
                    phone or a laptop is the scanner instead, and the pack is
                    checked against the script exactly as a scanner's would be.
                    Hidden where the browser has no camera to offer. */}
                {cameraSupported() && (
                  <button type="button" className="lane-icon-btn lane-scan"
                          title="Scan the pack with the camera"
                          aria-label="Scan the pack with the camera"
                          onClick={() => setCameraOpen(true)}>
                    <Camera size={16} />
                  </button>
                )}
                <Pill className="lane-icon tone-medicine" size={15} weight="bold" aria-hidden="true" />
              </div>
              )}
              {/* FOURTH. WHO IS PAYING.
                  Asked for as a field of its own, beside the other three, and
                  it belongs there: who carries the bill decides what is
                  claimed, what the patient is asked for, and whether the bag
                  waits at the till for forty cents or for the whole of it.

                  It was a 28px chip in the patient's toolbar, which is where
                  something you occasionally consult goes, not something that
                  governs the money on every script. The chip is gone rather
                  than kept beside this: two readings of one fact is two things
                  to keep in step, and the one nobody updates is the one
                  somebody reads.

                  Only once a patient is chosen, because a scheme belongs to a
                  person and an empty slot beside an empty patient field says
                  nothing. */}
              {patient && (
                <div className="lane-field disp-aid is-picked">
                  <button type="button" className="dpp-who lane-aid-open"
                          title={patient.medical_aid
                            ? `${patient.medical_aid.name} · member ${patient.medical_aid_number || "not on file"}`
                            : "No medical aid on file. Open to add one."}
                          onClick={() => setLaneOpen("insurance")}>
                    <span className="cell-text">
                      {patient.medical_aid ? (
                        <>
                          <b>{patient.medical_aid.name}</b>
                          {/* THE CURRENCY, WHICH IS THE THING THIS FIELD
                              EXISTS TO SETTLE, and the membership number
                              is not: it is on the card in the counter's
                              hand and on the patient's record, and it
                              told nobody anything standing here.
                              The fund decides the currency - an NH263
                              claim carries no currency field of its own -
                              so this is the funder's own answer and
                              appears when the lookup does. Until then
                              there is nothing to say, and it says
                              nothing rather than guessing from the
                              scheme's name, which is the guess that
                              had counters asking patients "USD or ZiG?"
                              in the first place. */}
                        </>
                      ) : (
                        <span className="muted">Private patient</span>
                      )}
                    </span>
                    {/* OUTSIDE `cell-text`, DELIBERATELY. The scheme's name
                        has to truncate, so that span carries
                        `overflow: hidden` with an ellipsis - and a bordered
                        chip sitting inside a box whose whole job is to cut
                        things off was cut off, along the bottom edge of its
                        own border. Reported from the counter as sunk.

                        Nudging the chip would have been fighting the clip.
                        The name truncates and the chip does not, so they are
                        two boxes, and the one that must stay whole is not
                        inside the one that trims. */}
                    {(() => {
                      // `asked` is { standing, again }; the funder's answer
                      // is one level in. Reading it off the wrapper
                      // type-checked as `any` nowhere and failed the build,
                      // which is the build doing its job.
                      const cur = (asked?.standing?.currency || "")
                        .trim().toUpperCase();
                      if (!cur) return null;
                      return (
                        <span className="aid-cur tone-money">
                          {cur === "ZWG" ? "ZiG" : cur}
                        </span>
                      );
                    })()}
                  </button>
                  {/* WHAT THE FUNDER SAID, beside the shield that says a
                      card is on file. The two are different facts: the shield
                      is this pharmacy's record, and this is the funder's
                      answer about it. Same size, so the pair reads as one
                      thing, and the whole sentence is on the hover. */}
                  <StandingMark asked={asked} size={15} />
                  <ShieldCheck className="lane-icon tone-money" size={15}
                               weight={patient.medical_aid ? "fill" : "regular"}
                               aria-hidden="true" />
                </div>
              )}
            </div>
            )}


            <div className="card sec sec-items" id="step-items">
              {/* The end of the search is the beginning of the work, the same
                  as it is for a patient and a prescriber. A dispenser holding
                  a script for something not in the catalogue had to leave for
                  the stock screens, create the line, book in what arrived and
                  start the script again. What happens instead is that the
                  medicine goes out on a handwritten note. */}
              {/* The same offer the patient lane makes, for the same reason:
                  the press under this one adds a medicine to a catalogue of
                  sixteen thousand, and a second spelling of a medicine is a
                  second set of scheme codes somebody has to maintain. */}
              {productQ.trim().length >= 2 && productResults.length === 0
               && productsNear.length > 0 && (
                <div className="pick-mean">Do you mean</div>
              )}
              {productResults.length === 0 && productsNear.map((p, i) => (
                <div key={`near-${p.id}`}
                     className={`product-pick pick-medicine is-near${productList.row(i).className}`}
                     onMouseEnter={productList.row(i).onMouseEnter}
                     onClick={() => addItem(p)}>
                  <span>
                    <b>{p.name}</b> {p.strength} <span className="muted">{p.dosage_form}</span>
                  </span>
                  <span className="muted">{money(p.unit_price)}</span>
                </div>
              ))}
              {productQ.trim().length >= 2 && productResults.length === 0 && (
                <div className="pick-none">
                  <span>No medicine on file matches &ldquo;{productQ.trim()}&rdquo;.</span>
                  <button type="button" className="btn secondary small"
                          onClick={() => setNewMedicine({
                            name: productQ.trim(), strength: "",
                            dosage_form: "Tablet", schedule: "3", pack_size: "",
                            units_per_pack: 1, unit_price: 0, cost_price: 0,
                            quantity: "", batch: "", expiry: "" })}><Plus size={14} weight="bold" /> 
                    Add it
                  </button>
                </div>
              )}
              {productResults.map((p, i) => (
                <div key={p.id}
                     className={`product-pick pick-medicine${productList.row(i).className}`}
                     onMouseEnter={productList.row(i).onMouseEnter}
                     onClick={() => addItem(p)}>
                  <span>
                    <b>{p.name}</b> {p.strength} <span className="muted">{p.dosage_form}</span>
                    <span className={`badge ${routeForSchedule(p.schedule) === "controlled" ? "danger" : "muted"} set-beside`}>{schedCode(p.schedule)}</span>
                  </span>
                  <span className="muted">
                    {money(p.unit_price)}
                    {(p.units_per_pack ?? 1) > 1
                      && <> / {p.units_per_pack} = <b>{money(perUnit(p))}</b> each</>}
                    {/* What this branch can hand over, not the group total.
                        A dispenser reading "5 in stock" and then being told
                        "not enough stock at this branch" is the software
                        contradicting itself, and the number it showed was the
                        wrong one. Undated stock is real and is said separately,
                        because it is one date away from being usable. */}
                    {/* The count, and the way to correct it. A dispenser finds
                        out the shelf is wrong at the moment they reach for the
                        box, and the figure they are looking at is the obvious
                        place to say so. */}
                    {" · "}
                    <button type="button" className="stock-fix"
                            title={`This branch holds ${shelfHere(p) ?? 0}. `
                              + "Click to correct the count."}
                            onClick={(e) => { e.stopPropagation(); setAdjusting(p); }}>
                      {shelfHere(p) ?? 0} here
                    </button>
                    {/* OF WHICH, NOT PLUS. This said "+N undated" beside a
                        count that excluded them, so the two numbers added up
                        to the shelf. They no longer do: undated stock is
                        available and is already inside the figure on the
                        left, because a branch loaded from a stock export has
                        no dates and its medicine is still medicine. This is
                        now a note about how much of that total will be asked
                        for a date at Finish. */}
                    {(p.here_undated ?? 0) > 0 && (
                      <span className="stock-undated"
                            title={`${p.here_undated} of those carry no expiry date yet. `
                              + "They can be dispensed; the date is asked for "
                              + "off the pack at Finish."}>
                        {" "}({p.here_undated} undated)
                      </span>
                    )}
                    {/* The cash margin, before anything is on the script. This
                        is where a substitution is decided. The generic beside
                        the brand, and deciding it needs the two margins side
                        by side, not a report afterwards. */}
                    {(() => {
                      const m = shelfMargin(p.unit_price, p.cost_price);
                      return m === null ? null
                        : <MarginTag percent={m} compact />;
                    })()}
                  </span>
                </div>
              ))}
              {/* The editor, out of the grid and above it.

                  It used to sit inside the selected row, so selecting a line
                  pushed every line below it down the page. On a five-item
                  script the line being edited was the only one visible, which
                  defeats the point of a grid.

                  Fixed here, the grid never reflows and a row is one height
                  whether it is selected or not. A field that moves depending on
                  what is selected cannot be typed into without looking, and
                  somebody dispensing forty scripts a morning is not looking.

                  It names the line it is editing, because it is no longer
                  attached to one. */}
              {/* The line editor. Everything about one line in one place, laid
                  out in the order it is settled: how much, what the label says,
                  what the claim is raised on, what is written in the book. Beside
                  it, the facts the decisions rest on. Stock, price, margin, the
                  dose finding, what it could be swapped for. */}
              {editing !== null && items[editing] && (() => {
                const it = items[editing];
                const idx = editing;
                const pol = policyFor(it.product.schedule || 0);
                const maxRepeats = pol && pol.max_repeats >= 0 ? pol.max_repeats : 6;
                const each = lineEach(it);
                const shelf = perUnit(it.product);
                const perPack = it.product.units_per_pack ?? 1;
                const priced = marginFor(it.product.id);
                const dose = doseScreen.byProduct.get(it.product.id);
                // What this counter can hand over. The group total told a
                // dispenser there was plenty while the shelf beside them was
                // empty, which the FEFO walk then refused with the patient
                // already waiting.
                const onHand = shelfHere(it.product) ?? 0;
                const go = (to: number) => { setOpenItem(to); setEditing(to); };
                return (
                  <div className="modal-backdrop" role="dialog" aria-modal="true"
                       aria-label={`Edit ${lineName(it.product)}`}
                       onClick={(e) => { if (e.target === e.currentTarget) setEditing(null); }}>
                    <div className="modal disp-edit">
                         <ModalClose onClose={() => setEditing(null)} />
                      <h2>
                        {it.product.name} {it.product.strength}
                        <span className={`badge ${routeForSchedule(it.product.schedule) === "controlled" ? "danger" : "muted"}`}>
                          {schedCode(it.product.schedule)}{pol?.register_entry ? " · register" : ""}
                        </span>
                        <span className="disp-entry-of">line {idx + 1} of {items.length}</span>
                      </h2>
                      <div className="ed-body">
                        <div className="ed-main">
                          <section className="ed-sec">
                            <h4>Supply</h4>
                            <div className="field">
                              <label htmlFor="ed-qty">Quantity</label>
                              <input id="ed-qty" type="number" min={1} value={it.quantity}
                                onChange={(e) => updateItem(idx, { quantity: Number(e.target.value) })} />
                              <span className="hint">
                                units{perPack > 1 ? ` · ${perPack} to a pack` : ""} · {money(each)} each ·{" "}
                                <b>{money(each * (it.quantity || 0))}</b>
                              </span>
                            </div>
                            {/* The price. One way in, and it opens the dialog
                                that holds the whole decision: the figure, or the
                                margin it should make, and whether it outlives
                                this script. A field here and a dialog on the
                                table would be two rules for one act. */}
                            <div className="field">
                              <label>Price each</label>
                              <div className="ed-price-row">
                                {/* THE BUTTON KEEPS ITS ICON AND ITS PRICE
                                    while the authorisation runs. It used to
                                    swap both for a spinner and the word
                                    "Authorising…", which changed its width -
                                    so every control beside it moved, under a
                                    hand already going for the next one - and
                                    took the price off the screen at the one
                                    moment somebody was looking at it. */}
                                <button type="button"
                                        className={`btn secondary small${
                                          authorisingPrice === it.product.id
                                            ? " is-busy" : ""}`}
                                        aria-busy={authorisingPrice === it.product.id || undefined}
                                        disabled={authorisingPrice === it.product.id}
                                        onClick={() => { setEditing(null); setPricingLine(idx); }}>
                                  <Tag size={14} /> {money(each)} each · change
                                </button>
                                {priced && (
                                  <MarginTag percent={priced.margin_percent} compact />
                                )}
                                {it.price !== undefined && authorisingPrice !== it.product.id && (
                                  <button type="button" className="linkish"
                                          onClick={() => clearLinePrice(idx)}>
                                    Back to {money(shelf)}
                                  </button>
                                )}
                              </div>
                              <span className="hint">
                                {it.price !== undefined
                                  ? <>Set by hand for this script. The shelf price is {money(shelf)}.</>
                                  : <>From the catalogue. Changing it needs a code, and is recorded.</>}
                              </span>
                            </div>
                          </section>
                          <section className="ed-sec">
                            <h4>Label</h4>
                            <div className="field">
                              <label>Directions</label>
                              {/* WHERE THE WORDS CAME FROM, SAID ON THE LINE.
                                  A box that fills itself and gives no account
                                  of itself is one a dispenser either trusts
                                  blindly or retypes, and both are worse than
                                  typing it once. The count matters: "134 of
                                  184 times" and "3 of 5" should not look
                                  alike. */}
                              {suggested[it.product.id] && (
                                <div className={`rx-sig-from is-${
                                  suggested[it.product.id].source}`}>
                                  {suggested[it.product.id].directions ? (
                                    <>
                                      <span>{suggested[it.product.id].says}</span>
                                      {suggested[it.product.id].of > 0 && (
                                        <b>
                                          {" "}{suggested[it.product.id].used} of{" "}
                                          {suggested[it.product.id].of}
                                        </b>
                                      )}
                                      {suggested[it.product.id].caution && (
                                        <div className="rx-sig-caution">
                                          {suggested[it.product.id].caution}
                                        </div>
                                      )}
                                    </>
                                  ) : (
                                    /* Withheld is worth saying too: a box that
                                       stays empty for a reason is different
                                       from one nothing was tried for.
                                       BUT NOT IN THREE LINES ABOVE THE FIELD.
                                       It named the medicine in full and then
                                       explained, in a sentence as wide as the
                                       dialog, that there was nothing to
                                       suggest - which is the commonest case
                                       in a shop that has just been set up, so
                                       it was the loudest thing on most lines
                                       and said the least. Four words, and the
                                       whole sentence on the mark. */
                                    <span className="muted">
                                      Nothing to suggest
                                      <WhyMark said={suggested[it.product.id].withheld} />
                                    </span>
                                  )}
                                </div>
                              )}
                              {/* Shorthand in, sentence out. `1 t tds pc` becomes the
                                  line the patient reads on the label. */}
                              <SigInput
                                value={it.dosage_instructions}
                                onChange={(next) => updateItem(idx, { dosage_instructions: next })}
                              />
                            </div>
                          </section>
                          <section className="ed-sec">
                            <h4>Claim</h4>
                            <div className="field" id="ed-dx">
                              <label>Diagnosis</label>
                              <DiagnosisPicker autoFocus={false} value={it.icd10_code}
                                onChange={(code) => updateItem(idx, { icd10_code: code })} />
                              {!it.icd10_code
                                ? <span className="hint warn">Required to claim</span>
                                : it.icd10_code === DEFAULT_DIAGNOSIS
                                  ? <span className="hint">Default. Change it if the script gives one</span>
                                  : null}
                            </div>
                            {/* What the funder calls it. Here because this is
                                where the dispenser lands with the box in their
                                hand, and the code is printed on the box. Absent
                                entirely on a cash script. */}
                            {claimingAgainst && (
                              <SchemeCodeField
                                medicalAidId={claimingAgainst}
                                scheme={schemeName}
                                productId={it.product.id}
                                productName={it.product.name}
                                known={schemeCodes[it.product.id]}
                                onSaved={reloadSchemeCodes}
                              />
                            )}
                            {(() => {
                      const cov = coverageFor(it.product.id);
                      if (!cov || cov.status === "unknown") return null;
                      const tone = cov.status === "covered" ? "ok"
                        : cov.status === "excluded" ? "danger" : "warn";
                      return (
                        <div className={`coverage coverage-${tone}`}>
                          <div className="coverage-head">
                            <span className={`badge ${tone}`}>
                              {cov.status === "covered" ? "On benefit"
                                : cov.status === "reference" ? "Reference priced"
                                : cov.status === "authorisation" ? "Authorisation required"
                                : "Not on benefit"}
                            </span>
                            <span className="coverage-reason">{cov.reason}</span>
                          </div>
                          {cov.alternatives.length > 0 && (
                            <div className="coverage-alts">
                              <span className="muted">Covered alternatives:</span>
                              {cov.alternatives.map((a) => (
                                <button key={a.product_id} type="button" className="alt-chip"
                                  onClick={() => substitute(idx, a.product_id)}
                                  title={`Substitute with ${a.name}`}>
                                  {a.name} {a.strength} · {money(a.unit_price)}
                                  {a.saving > 0 && <em> saves {money(a.saving)}</em>}
                                </button>
                              ))}
                            </div>
                          )}
                        </div>
                      );
                    })()}
                          </section>
                          <section className="ed-sec">
                            <h4>Repeats</h4>
                            <div className="field">
                              <label htmlFor="ed-repeats">Repeats</label>
                              <input id="ed-repeats" type="number" min={0} max={maxRepeats}
                                value={it.repeats_allowed} disabled={maxRepeats === 0}
                                onChange={(e) => updateItem(idx, {
                                  repeats_allowed: Math.min(maxRepeats, Math.max(0, Number(e.target.value))),
                                })} />
                              {/* Future business the shop is agreeing to, priced at
                                  the moment it is agreed. */}
                              {it.repeats_allowed > 0 && (
                                <span className="hint">
                                  <RepeatValue
                                    value={each * (it.quantity ?? 0)}
                                    remaining={each
                                      * (it.quantity ?? 0) * it.repeats_allowed} />
                                  {" "}each, and to come on this script
                                </span>
                              )}
                            </div>
                            <div className="field">
                              <label htmlFor="ed-duration">Duration</label>
                              <input id="ed-duration" type="number" min={1} value={it.repeat_interval_days}
                                onChange={(e) => updateItem(idx, { repeat_interval_days: Number(e.target.value) })} />
                              <span className="hint">days this supply lasts</span>
                            </div>
                            <div className="field">
                              <label>Auto-refill</label>
                              <Select
                                value={String(it.auto_refill ? "yes" : "no")}
                                onChange={(v) => updateItem(idx, { auto_refill: v === "yes" })}
                                options={[{ value: "no", label: "No, remind patient" },
                                          { value: "yes", label: "Yes, prepare automatically" }]}
                                disabled={maxRepeats === 0}
                              />
                            </div>
                            {maxRepeats === 0 && (
                              <p className="chk-coverage">
                                Schedule {it.product.schedule}: no repeats permitted. A fresh
                                script is required each time.
                              </p>
                            )}
                          </section>
                        </div>
                        <aside className="ed-rail">
                          <section className="ed-sec">
                            <h4>This line</h4>
                            <dl className="ed-facts">
                              <dt>In stock</dt>
                              <dd className={onHand < (it.quantity || 0) ? "is-bad" : ""}>
                                {/* The count, and the way to correct it.
                                    It is a button, drawn as one, so what it
                                    does is on the screen rather than on a
                                    hover nobody on a touch screen can
                                    reach. */}
                                <button type="button" className="ed-stock"
                                        aria-label={`${onHand} in stock. Correct what this branch holds`}
                                        onClick={() => { setEditing(null); setAdjusting(it.product); }}>
                                  {onHand}
                                  <PencilSimpleLine size={10} weight="bold" aria-hidden="true" />
                                </button>
                              </dd>
                              {/* Both typed where they are shown. A price is
                                  changed far more often than it is explained,
                                  and the explanation — margin, and whether it
                                  outlives this script — is still behind
                                  "change" below. */}
                              <dt>Each</dt>
                              <dd className="ed-money"
                                  onClick={() => { if (railEdit !== "each") startRailEdit("each", each, it.quantity || 1); }}
                                  onDoubleClick={() => startRailEdit("each", each, it.quantity || 1)}>
                                {railEdit === "each" ? (
                                  <input className="ed-money-input" autoFocus
                                         inputMode="decimal"
                                         aria-label={`Price each for ${it.product.name}`}
                                         value={railDraft}
                                         onChange={(e) => setRailDraft(e.target.value)}
                                         onBlur={() => commitRailEdit(idx, it.quantity || 1)}
                                         onKeyDown={(e) => {
                                           if (e.key === "Enter") { e.preventDefault(); commitRailEdit(idx, it.quantity || 1); }
                                           if (e.key === "Escape") { e.preventDefault(); setRailEdit(null); setRailDraft(""); }
                                         }} />
                                ) : money(each)}
                              </dd>
                              {/* WHAT THIS LINE COMES TO: the price each,
                                  times the quantity. Not an average of
                                  anything — the incumbent's "Avg Retail" is a
                                  property of the stock item and lives on the
                                  product, where a buyer reads it; this is one
                                  line of one script.

                                  Shown only when there is more than one unit,
                                  because at a quantity of one it repeats Each
                                  exactly, and two identical figures under two
                                  different labels read as one of them being
                                  wrong. That is what it was taken for. */}
                              {(it.quantity || 0) > 1 && (
                              <>
                              <dt>Line total</dt>
                              <dd className="ed-money"
                                  onClick={() => { if (railEdit !== "line") startRailEdit("line", each, it.quantity || 1); }}
                                  onDoubleClick={() => startRailEdit("line", each, it.quantity || 1)}>
                                {railEdit === "line" ? (
                                  <input className="ed-money-input" autoFocus
                                         inputMode="decimal"
                                         aria-label={`Total for this line of ${it.product.name}`}
                                         value={railDraft}
                                         onChange={(e) => setRailDraft(e.target.value)}
                                         onBlur={() => commitRailEdit(idx, it.quantity || 1)}
                                         onKeyDown={(e) => {
                                           if (e.key === "Enter") { e.preventDefault(); commitRailEdit(idx, it.quantity || 1); }
                                           if (e.key === "Escape") { e.preventDefault(); setRailEdit(null); setRailDraft(""); }
                                         }} />
                                ) : money(each * (it.quantity || 0))}
                              </dd>
                              </>
                              )}
                              {priced && (
                                <>
                                  <dt>Cost</dt><dd>{money(priced.cost)}</dd>
                                  {/* WHAT THE SCHEME IS ASKED FOR, typed where
                                      it is shown. The cover rule works off a
                                      category and a percentage and a dispenser
                                      often knows better. Setting it costs a
                                      code, and the patient covers the
                                      difference, so the line total does not
                                      move and the shortfall does. */}
                                  {(priced.claim > 0.005 || it.claim !== undefined) && (
                                    <>
                                      <dt>Claimed</dt>
                                      <dd className={`ed-money${it.claim !== undefined ? " is-hand-set" : ""}`}
                                          onClick={() => { if (railEdit !== "claim") startRailEdit("claim", priced.claim, 1); }}
                                          onDoubleClick={() => startRailEdit("claim", priced.claim, 1)}>
                                        {railEdit === "claim" ? (
                                          <input className="ed-money-input" autoFocus
                                                 inputMode="decimal"
                                                 aria-label={`What ${schemeName} is asked for on ${it.product.name}`}
                                                 value={railDraft}
                                                 onChange={(e) => setRailDraft(e.target.value)}
                                                 onBlur={() => commitRailEdit(idx, it.quantity || 1)}
                                                 onKeyDown={(e) => {
                                                   if (e.key === "Enter") { e.preventDefault(); commitRailEdit(idx, it.quantity || 1); }
                                                   if (e.key === "Escape") { e.preventDefault(); setRailEdit(null); setRailDraft(""); }
                                                 }} />
                                        ) : money(priced.claim)}
                                      </dd>
                                      {it.claim !== undefined && (
                                        <>
                                          <dt />
                                          <dd className="ed-hand-said">
                                            Set by hand. {schemeName} normally
                                            covers more and the patient is
                                            paying the difference.
                                          </dd>
                                        </>
                                      )}
                                      {/* What the patient is left with. The two
                                          move together the moment one is set by
                                          hand, and a claim shown without its
                                          shortfall invites "so what do they
                                          pay" on every line. */}
                                      {(priced.levy ?? 0) > 0.005 && (
                                        <>
                                          <dt>Patient</dt>
                                          <dd>{money(priced.levy)}</dd>
                                        </>
                                      )}
                                      {it.claim !== undefined && (
                                        <>
                                          <dt />
                                          <dd>
                                            <button type="button" className="linkish"
                                                    onClick={() => clearLineClaim(idx)}>
                                              Back to what {schemeName} covers
                                            </button>
                                          </dd>
                                        </>
                                      )}
                                    </>
                                  )}
                                  <dt>Margin</dt>
                                  <dd><MarginTag percent={priced.margin_percent} compact /></dd>
                                </>
                              )}
                            </dl>
                            {onHand < (it.quantity || 0) && (
                              <>
                                <p className="ed-dose is-major">
                                  <Warning size={14} weight="fill" /> Only {onHand} in stock.
                                </p>
                                {/* THE SENTENCE WAS THE WHOLE OF IT, ON THE
                                    SCREEN WHERE THE PATIENT IS STANDING.

                                    A to-follow is a promise to supply the
                                    balance, and its own component says "most
                                    of these are raised by a dispensing that
                                    came up short, and that is the common case
                                    and already handled". It was not handled
                                    here: the word to-follow appears nowhere in
                                    this file. The dispenser was told the shelf
                                    was short and left to remember it, which is
                                    the paper list the feature exists to
                                    replace.

                                    Everything it needs is already on screen,
                                    so it asks for nothing: this medicine, this
                                    patient, and the difference between what
                                    was written and what there is. */}
                                <BusyButton className="btn small secondary"
                                            busyLabel="Writing it down…"
                                            onClick={() => promiseTheRest(it, onHand)}>
                                  <Plus size={12} weight="bold" /> Promise the
                                  other {(it.quantity || 0) - onHand}
                                </BusyButton>
                              </>
                            )}
                          </section>
                          <section className="ed-sec">
                            <h4>Safety</h4>
                            {dose ? (
                              <p className={`ed-dose is-${dose.severity === "major" ? "major" : "minor"}`}>
                                <Warning size={14} weight="fill" /> {dose.detail}
                              </p>
                            ) : (
                              <p data-said className="chk-coverage">No dose finding on the directions as written.</p>
                            )}
                            <button type="button" className="btn secondary small"
                                    onClick={() => { setEditing(null); runLineCheck(it); setChecking(it.product.id); }}>
                              <ShieldCheck size={14} /> Check this line
                            </button>
                          </section>
                          <details className="ed-sec disp-ref">
                            <summary>Substitutions</summary>
                            <Variants productId={it.product.id} skeleton />
                          </details>
                          <details className="ed-sec disp-ref">
                            <summary>Counselling</summary>
                            <CounsellingPoints productId={it.product.id}
                              name={lineName(it.product)} compact />
                          </details>
                        </aside>
                      </div>
                      {/* No Cancel: the dialog edits the line rather than holding a
                          copy of it, so there is nothing to discard. */}
                      <div className="disp-edit-actions">
                        <button type="button" className="btn secondary" disabled={idx === 0}
                                onClick={() => go(idx - 1)}>
                          ‹ Previous line
                        </button>
                        <button type="button" className="btn secondary"
                                disabled={idx >= items.length - 1} onClick={() => go(idx + 1)}><ArrowRight size={14} weight="bold" /> 
                          Next line ›
                        </button>
                        <span className="finish-spacer" />
                        <button type="button" className="btn secondary ed-delete"
                                onClick={() => removeLine(idx)}>
                          <Trash size={14} /> Delete line
                        </button>
                      </div>
                    </div>
                  </div>
                );
              })()}
              {/* The grid scrolls; the strip above it does not.
                  Both were inside one scrolling region, so the strip took
                  the top of it and pushed every row out of sight. The
                  fields have to stay still and the lines have to scroll
                  under them. That is the whole arrangement. */}
              {/* THE CONSOLE IS FILLED WITH THE CLAIM IT JUST MADE.
                  Asked for: the result of the capture belongs where the
                  capture happened, not in a four second toast and a bar. So
                  the table gives the screen up to it - there is nothing on
                  the script to show, because it has just gone out - and New
                  script or Escape brings the table back. */}
              {/* A PHOTOGRAPH, WAITING TO BE LOOKED AT.
                  Above the table and never over it: the table is what the
                  dispenser is working in, and a reading that covered it would
                  be this screen deciding the reading matters more than the
                  script already being built. */}
              {shotOffer}
              {/* THE LABEL TAKES THE TABLE, exactly as the claim result does
                  below it. The console has one working area and lends it to
                  whatever is being done; typing a label is one of those
                  things, and it was a modal over the top instead. */}
              {typing ? (
                <FreetypeLabel inline open={typing}
                               onClose={() => setTyping(false)}
                               onPrint={printTyped} />
              ) : !capture && doneSale && !doneSale.claim
                  && items.length === 0 ? (
                /* THE OTHER RESULT, AND IT IS NOT A LESSER ONE.
                   A claim ends on `ClaimCapture`. Everything else used to end
                   on a one-line bar, which is why "WHY AM I NOT SEEING IT"
                   was the right question: what a dispenser saw after a cash
                   script was the claim result's ABSENCE, not a result of its
                   own. Same area, same classes, different words.

                   Only where there is no claim at all. A claim whose capture
                   could not be read keeps the bar below, because this screen
                   says in so many words that no scheme was billed. */
                <HandedOver
                  sale={doneSale}
                  lines={doneLines}
                  onAgain={doneRxId ? dispenseTheseAgain : undefined}
                  onClear={() => {
                    sayIfLabelsWait();
                    setCapture(null); setCapturePaper(false);
                    setDonePaper(false); setDoneSale(null);
                  }} />
              ) : capture && items.length === 0 ? (
                <ClaimCapture
                  capture={capture}
                  onClear={() => {
                    sayIfLabelsWait();
                    setCapture(null); setCapturePaper(false); setDoneSale(null);
                  }}
                  /* The ticks are drawn on the table and acted on from the
                     console's bar, so the list of what is being left off
                     lives up here with the button that sends it. */
                  dropped={capDropped}
                  onDispenseAgain={dispenseTheseAgain}
                  onDrop={(n) => setCapDropped((on) => (on.includes(n)
                    ? on.filter((x) => x !== n) : [...on, n]))} />
              ) : (
              <div className="disp-grid">
              {/* Column headings, always. A grid without them is a list of rows
                  that happen to line up, and they also fix the columns: the
                  header and every row share one template, so a long medicine
                  name cannot push the money column out of true on one line and
                  not the next.

                  Rendered whether or not there is anything on the script,
                  because a table shows where the work GOES as well as where it
                  is. Which is what somebody needs on a new script and why the
                  system we are compared to draws its empty rows. */}
              {/* The header answers the same double-click as the empty rows.
                  It is the top of the Medicine column, and somebody who wants
                  another medicine aims at the word rather than hunting for the
                  first free row, particularly on a script that already has a
                  dozen lines and the free rows are off the bottom. */}
              <div className="rx-item-head rx-item-cols" aria-hidden="true"
                   onDoubleClick={() => setNewLine(true)}>
                <span className="rx-item-name rx-col-edit"
                      title="Double-click to add a medicine">
                  Medicine <PencilSimpleLine size={11} />
                  {/* AT THE FAR END OF THE COLUMN IT IS ABOUT, and without a
                      box round it. A border drawn round one word claims that
                      word is a control; this is a legal classification of
                      what is on the script, so it is set in the schedule's
                      own colour and left to be read. */}
                  {needsCompliance && (
                    <b className="rx-col-sched"
                       title={`The strictest schedule on this script is `
                              + `${schedCode(highestSchedule)}.`}>
                      {schedCode(highestSchedule)}
                    </b>
                  )}
                </span>
                <span className="rx-item-qty rx-col-edit" title="Double-click a cell to edit it">
                  Qty <PencilSimpleLine size={11} />
                </span>
                <span className="rx-item-sig rx-col-edit"
                      title="Double-click a cell to edit it">
                  Directions <PencilSimpleLine size={11} />
                </span>
                {/* THE FOUR THINGS THAT USED TO BE IN A DIALOG.
                    Named short, because they are narrow, and each cell under
                    them says in words what it means on hover - a column four
                    characters wide cannot carry its own explanation and does
                    not have to. */}
                <span className="rx-item-dx rx-col-edit"
                      title="The diagnosis this line is claimed under. Click a cell to change it.">
                  Dx <PencilSimpleLine size={11} />
                </span>
                <span className="rx-item-rpt rx-col-edit"
                      title="Repeats allowed on this line. Double-click a cell to change it.">
                  Rpt
                </span>
                <span className="rx-item-days rx-col-edit"
                      title="How many days this supply lasts. Double-click a cell to change it.">
                  Days
                </span>
                <span className="rx-item-auto"
                      title="Prepare the repeat automatically when it falls due. Click to turn on or off.">
                  Auto
                </span>
                <span className="rx-item-money rx-col-edit" data-hk="amount"
                      title="Double-click an amount to set it. It needs a code.">
                  Amount <PencilSimpleLine size={11} />
                </span>
                <span className="rx-item-margin">Margin</span>
                <span className="rx-item-actions">Action</span>
              </div>
              {items.map((it, idx) => {
                const pol = policyFor(it.product.schedule || 0);
                const maxRepeats = pol && pol.max_repeats >= 0 ? pol.max_repeats : 6;
                const open = openItem === idx;
                const each = lineEach(it);
                // WHAT THIS BRANCH CAN HAND OVER, ON THE LINE, BEFORE FINISH.
                //
                // The figure and the "Only N in stock" warning were already
                // here - inside the line's edit dialog, which a dispenser
                // working from a typed script never opens. So the shortage was
                // announced in a drawer nobody pulled, and the first anybody
                // heard of it was the server refusing the whole script with
                // the patient at the counter.
                //
                // Dispensing counts units on both sides, unlike the till, so
                // there is no pack arithmetic here - just the branch figure
                // rather than the group's. Marked, not blocked: the shelf is
                // often right and the count wrong, and the dialog on the line
                // already carries both the correction and "owe them the rest".
                const here = shelfHere(it.product) ?? 0;
                const short = (it.quantity || 0) > here;
                return (
                  <div key={it.product.id}
                       className={`rx-item${open ? " is-open" : ""}${short ? " is-short" : ""}`}>
                    {/* The row. Five columns, the same five on every line, so
                        they align down the page because they are columns and
                        not because somebody kept them the same width. */}
                    {/* Selecting a row points the strip above at it. It does
                        not expand: a grid whose rows change height under the
                        hand working on them is a grid you cannot aim at. */}
                    <div className="rx-item-head"
                         onClick={() => setOpenItem(idx)}
                         role="button" tabIndex={0}
                         aria-current={open ? "true" : undefined}
                         onKeyDown={(e) => {
                           // ONLY WHEN THE ROW ITSELF HOLDS THE KEY.
                           //
                           // THIS IS WHAT ATE EVERY SPACE IN THE DIRECTIONS
                           // FIELD, through five rounds of looking in the
                           // wrong place:
                           //
                           //     "there is still no freedom to type at all,
                           //     I TOLD YOU... how many times do we have to
                           //     discuss something for you actually do it"
                           //
                           // The row is a `role="button"` with `tabIndex={0}`,
                           // so it activates on Space like a button should.
                           // Every cell editor on the row - directions,
                           // quantity, repeats, days, money - sits INSIDE it.
                           // A space typed in one of them was handled
                           // correctly by the field, then bubbled up to here,
                           // where this saw `e.key === " "` and cancelled it.
                           // The character never arrived and the row toggled
                           // instead. Enter did the same.
                           //
                           // Nothing in `SigInput` could have fixed it, which
                           // is why four fixes in `SigInput` did not: the
                           // field was never the thing refusing. A harness
                           // that renders the field on its own cannot see it
                           // either - there is no row above it to bubble to -
                           // so this was invisible from both of the places I
                           // kept looking.
                           //
                           // `e.target !== e.currentTarget` is the whole rule:
                           // a key pressed inside a control belongs to that
                           // control. The row still opens on Space and Enter
                           // when the ROW is what is focused.
                           if (e.target !== e.currentTarget) return;
                           if (e.key === "Enter" || e.key === " ") {
                             e.preventDefault(); setOpenItem(idx);
                           }
                         }}>
                      {/* Double-click to edit in place; hover to read what the
                          column cuts off. The line editor is still the pencil. */}
                      <span className={`rx-item-name tone-medicine${editingCell(it, "medicine") ? " is-editing" : ""}`}
                            onDoubleClick={() => startCellEdit(it, idx, "medicine")}
                            onMouseEnter={(e) => showTip(e, lineName(it.product), true)}
                            onMouseLeave={() => setTip(null)}>
                        {editingCell(it, "medicine") ? (
                          <CellMedicineSearch
                            route=""
                            current={lineName(it.product)}
                            takenIds={items.map((x) => x.product.id)}
                            onPick={(p) => swapProduct(idx, p)}
                            onCancel={() => { cellEditRef.current = null; setCellEdit(null); }}
                            onTab={(dir) => moveCellEdit(it, idx, "medicine", dir)}
                          />
                        ) : (<>
                        {/* The dose finding, on the row it is about.
                            Costs nothing until there is something to say, which
                            is why it can live on a table the panel could not. */}
                        {(() => {
                          const d = doseScreen.byProduct.get(it.product.id);
                          if (!d) return null;
                          return (
                            <span
                              className={`rx-item-warn is-${d.severity === "major" ? "major" : "minor"}`}
                              role="button" tabIndex={-1}
                              onClick={(e) => { e.stopPropagation(); runLineCheck(it); setChecking(it.product.id); }}
                              title={`${d.detail}

${d.action}`}
                              aria-label={d.detail}
                            >
                              <Warning size={13} weight="fill" />
                            </span>
                          );
                        })()}
                        <span className="cell-text">{it.product.name} {it.product.strength}</span>
                        {/* READ OFF A PHOTOGRAPH, AND NOBODY HAS CHECKED IT.
                            A line a camera proposed and a line a pharmacist
                            typed are not the same claim about what was
                            prescribed, and a table that draws them identically
                            has turned a proposal into an answer. It goes the
                            moment any cell on the row is touched - see
                            `updateItem`. */}
                        {it.fromShot && (
                          <span className="rx-from-shot" role="img"
                                title="Read off the photographed script. Check it against the paper."
                                aria-label="Read off the photographed script and not yet checked">
                            <Camera size={12} weight="fill" />
                          </span>
                        )}
                        {/* The pack on the counter was scanned and is this line's
                            medicine. Absent, not red, when it has not been: most
                            tills have no scanner, and a row of warnings nobody can
                            clear would teach everybody to ignore the column. */}
                        {scanChecks[it.product.id] && (
                          <span className="rx-scan-ok" role="img"
                                title={`Pack scanned and matched · ${scanChecks[it.product.id]}`}
                                aria-label="Pack scanned and matched">
                            <Barcode size={13} weight="bold" />
                          </span>
                        )}
                        {/* TWO MARKS, AND THEY MEAN DIFFERENT THINGS.
                            No code at all is red: the line will be rejected.
                            A line standing on the pharmacy's OWN catalogue
                            number is not that - it has a code and the claim
                            carries it - but it is four and a half times more
                            likely to come back about that code, and until
                            now the row said nothing at all about it. 214 of
                            the 767 (scheme, medicine) pairs this pharmacy
                            has claimed go out that way.

                            So the second mark is ink rather than alarm. It
                            is on about a quarter of claim lines, and a red
                            warning on a quarter of the work is a warning
                            people learn to look past - which is exactly how
                            the length rule that used to stand here stopped
                            working. See `BorrowedCodeMark`. */}
                        <NoCodeMark
                          known={schemeCodes[it.product.id]}
                          scheme={schemeName}
                          onFix={() => { setOpenItem(idx); setEditing(idx); }}
                        />
                        <BorrowedCodeMark
                          known={schemeCodes[it.product.id]}
                          scheme={schemeName}
                          onFix={() => { setOpenItem(idx); setEditing(idx); }}
                        />
                        <span className={`badge ${routeForSchedule(it.product.schedule) === "controlled" ? "danger" : "muted"}`}>
                          {schedCode(it.product.schedule)}{pol?.register_entry ? " · register" : ""}
                        </span>
                        </>)}
                      </span>
                      {/* THE QUANTITY, AND THE SHELF FIGURE BEHIND IT.
                          The count is correctable from the cell it is wrong
                          in. It used to be correctable only from inside the
                          line's dialog, which is the drawer nobody pulled -
                          so a dispenser who could see the shortage could not
                          do anything about it without leaving the table. The
                          button is quiet until the row is under the hand, and
                          loud when the shelf cannot cover the line. */}
                      <span className={`rx-item-qty${editingCell(it, "qty") ? " is-editing" : ""}`
                            + (short ? " is-short" : "")}
                            // ONE CLICK IS THE QUANTITY, TWO IS THE SHELF.
                            //
                            // This column carries two jobs, which no other
                            // cell on the row does, so it gets its own rule:
                            //
                            //     "a single click should means editiing the
                            //     quantity, a double click should mean wanting
                            //     to overide stock... these are exceptions for
                            //     that field becuase it has 2 functionalities
                            //     in it"
                            //
                            // The quantity is the thing typed all day, so it
                            // is on the cheaper gesture. `stopPropagation` is
                            // what keeps the click off `rx-item-head`, which
                            // would otherwise open the row underneath it.
                            onClick={(e) => {
                              e.stopPropagation();
                              startCellEdit(it, idx, "qty");
                            }}
                            // The first click has already opened the number
                            // box by the time this fires; the edit is dropped
                            // rather than left behind the modal, and nothing
                            // is written, because a double-click was never a
                            // decision about the quantity.
                            onDoubleClick={(e) => {
                              e.stopPropagation();
                              cellEditRef.current = null;
                              setCellEdit(null);
                              setTip(null);
                              setAdjusting(it.product);
                            }}
                            onMouseEnter={(e) => tellTip(e,
                              short
                                ? `${it.quantity} on this line, and the shelf here holds `
                                  + `${here}`
                                : `${it.quantity} on this line, of ${here} on the shelf here`,
                              short
                                ? "Click to put the line right. Double-click to correct the shelf count"
                                : "Click to change it. Double-click to correct the shelf count")}
                            onMouseLeave={() => setTip(null)}>
                        {editingCell(it, "qty") ? (
                          <input className="cell-input is-num" type="number" min={1} autoFocus
                                 aria-label={`Quantity of ${it.product.name}`}
                                 value={it.quantity || ""}
                                 onFocus={(e) => e.currentTarget.select()}
                                 onChange={(e) => updateItem(idx, { quantity: Number(e.target.value) })}
                                 onKeyDown={(e) => cellKeys(e, it, idx, "qty")}
                                 onBlur={() => finishCellEdit(idx, "qty")} />
                        ) : (<>
                          <span className="rx-qty-n">{it.quantity}</span>
                          <button type="button" className="rx-qty-fix"
                                  title={`Correct the shelf count. ${here} on file at this branch.`}
                                  aria-label={`Correct the stock count for ${it.product.name}`}
                                  onClick={(e) => { e.stopPropagation(); setTip(null); setAdjusting(it.product); }}>
                            {short ? <Warning size={15} weight="fill" /> : <Package size={15} />}
                          </button>
                        </>)}
                      </span>
                      {/* What the label will say, on the row, so a closed line
                          still shows the thing most likely to be wrong. */}
                      <span className={`rx-item-sig${editingCell(it, "sig") ? " is-editing" : ""}`}
                            onDoubleClick={() => startCellEdit(it, idx, "sig")}
                            onMouseEnter={(e) => tellTip(e,
                              it.dosage_instructions
                                || "No directions on this line yet",
                              it.dosage_instructions
                                ? "This is what the label will say. Double-click to change it"
                                : "Double-click to type them. Shorthand works: 1 t tds pc")}
                            onMouseLeave={() => setTip(null)}>
                        {editingCell(it, "sig") ? (
                          <SigInput compact autoFocus
                            value={it.dosage_instructions}
                            placeholder="Directions or codes, e.g. 1a tds"
                            onChange={(next) => {
                              // Ignored once the cell has closed: the field's own
                              // blur can still commit an expansion on its way out,
                              // and must not undo an Escape.
                              const cur = cellEditRef.current;
                              if (cur?.id === it.product.id && cur.col === "sig") {
                                updateItem(idx, { dosage_instructions: next });
                              }
                            }}
                            onKeyDown={(e) => cellKeys(e, it, idx, "sig")}
                            onBlur={() => finishCellEdit(idx, "sig")} />
                        ) : (
                          <span className="cell-text">
                            {it.dosage_instructions || <em>no directions yet</em>}
                          </span>
                        )}
                      </span>
                      {/* THE CLAIM AND THE REPEAT, ON THE ROW THEY BELONG TO.
                          Four narrow columns, each the width of what it holds,
                          and each saying what it means on hover because a
                          column this narrow cannot say it in place. */}
                      {(() => {
                        const cap = maxRepeatsFor(it);
                        const said = dxNames[it.icd10_code] || "";
                        const dxOpen = dxPop?.idx === idx && dxPop.id === it.product.id;
                        return (<>
                          {/* Diagnosis. One click, because it is a search and
                              not a number - a double-click on a cell that
                              opens a panel is a gesture nobody finds. */}
                          <span className={`rx-item-dx${dxOpen ? " is-editing" : ""}`
                                + (!it.icd10_code ? " is-missing" : "")}
                                role="button" tabIndex={-1}
                                onClick={(e) => openDx(e, it, idx)}
                                onMouseEnter={(e) => tellTip(e,
                                  !it.icd10_code
                                    ? "No diagnosis on this line"
                                    : said ? `${it.icd10_code} · ${said}` : it.icd10_code,
                                  !it.icd10_code
                                    ? "The scheme rejects a claim line without one. Click to choose it"
                                    : it.icd10_code === DEFAULT_DIAGNOSIS
                                      ? "The standing default. Change it if the script gives one"
                                      : "Click to change the diagnosis this line is claimed under")}
                                onMouseLeave={() => setTip(null)}>
                            <span className="cell-text">
                              {it.icd10_code || <em>none</em>}
                            </span>
                          </span>
                          {/* Repeats. Nothing to type on a schedule that
                              forbids them, and the cell says so rather than
                              taking a number the server will refuse. */}
                          <span className={`rx-item-rpt${editingCell(it, "repeats") ? " is-editing" : ""}`
                                + (cap === 0 ? " is-barred" : "")}
                                onDoubleClick={() => { if (cap > 0) startCellEdit(it, idx, "repeats"); }}
                                onMouseEnter={(e) => tellTip(e,
                                  cap === 0
                                    ? `Schedule ${it.product.schedule}: no repeats permitted`
                                    : it.repeats_allowed > 0
                                      ? `${it.repeats_allowed} repeat(s) after this one, `
                                        + `${money(each * (it.quantity || 0) * it.repeats_allowed)} `
                                        + "still to come on this script"
                                      : "No repeats. This supply is the whole script",
                                  cap === 0
                                    ? "A fresh script is required each time"
                                    : `Double-click to change it. Up to ${cap} on this schedule`)}
                                onMouseLeave={() => setTip(null)}>
                            {editingCell(it, "repeats") ? (
                              <input className="cell-input is-num" type="number"
                                     min={0} max={cap} autoFocus
                                     aria-label={`Repeats allowed on ${it.product.name}`}
                                     value={it.repeats_allowed}
                                     onFocus={(e) => e.currentTarget.select()}
                                     onChange={(e) => updateItem(idx, {
                                       repeats_allowed: Math.min(cap, Math.max(0, Number(e.target.value))),
                                     })}
                                     onKeyDown={(e) => cellKeys(e, it, idx, "repeats")}
                                     onBlur={() => finishCellEdit(idx, "repeats")} />
                            ) : cap === 0 ? <em>none</em> : it.repeats_allowed}
                          </span>
                          {/* How long the supply lasts. What the repeat is due
                              off, so it is beside the repeat and not in a
                              dialog two screens away from it. */}
                          <span className={`rx-item-days${editingCell(it, "days") ? " is-editing" : ""}`}
                                onDoubleClick={() => startCellEdit(it, idx, "days")}
                                onMouseEnter={(e) => tellTip(e,
                                  `${it.repeat_interval_days} days`,
                                  it.repeats_allowed > 0
                                    ? "How long this supply lasts, and when the repeat falls due"
                                    : "How long this supply lasts. Double-click to change it")}
                                onMouseLeave={() => setTip(null)}>
                            {editingCell(it, "days") ? (
                              <input className="cell-input is-num" type="number" min={1} autoFocus
                                     aria-label={`Days this supply of ${it.product.name} lasts`}
                                     value={it.repeat_interval_days || ""}
                                     onFocus={(e) => e.currentTarget.select()}
                                     onChange={(e) => updateItem(idx, {
                                       repeat_interval_days: Number(e.target.value) })}
                                     onKeyDown={(e) => cellKeys(e, it, idx, "days")}
                                     onBlur={() => finishCellEdit(idx, "days")} />
                            ) : it.repeat_interval_days}
                          </span>
                          {/* Auto-refill. A yes or a no, so it takes a click
                              and not an edit mode, and it cannot be yes on a
                              line with no repeat to prepare. */}
                          <span className="rx-item-auto"
                                onMouseEnter={(e) => tellTip(e,
                                  cap === 0
                                    ? "No repeats on this schedule, so there is nothing to prepare"
                                    : it.repeats_allowed === 0
                                      ? "No repeats on this line, so there is nothing to prepare"
                                      : it.auto_refill
                                        ? "Prepared automatically when the repeat falls due"
                                        : "The patient is reminded, and asks for it",
                                  cap === 0
                                    ? "A fresh script is required each time"
                                    : it.repeats_allowed === 0
                                      ? "Allow a repeat on this line first"
                                      : "Click to change it")}
                                onMouseLeave={() => setTip(null)}>
                            <button type="button"
                                    className={`rx-auto${it.auto_refill ? " is-on" : ""}`}
                                    disabled={cap === 0 || it.repeats_allowed === 0}
                                    aria-pressed={it.auto_refill}
                                    aria-label={`Auto-refill ${it.product.name}`}
                                    onClick={(e) => {
                                      e.stopPropagation(); setTip(null);
                                      updateItem(idx, { auto_refill: !it.auto_refill });
                                    }}>
                              <ArrowsClockwise size={14}
                                weight={it.auto_refill ? "bold" : "regular"} />
                            </button>
                          </span>
                        </>);
                      })()}
                      {/* The amount, and the one cell on the row that costs a
                          code to change. Rounding a line off is ordinary work;
                          doing it without anybody knowing is not. */}
                      <span className={`rx-item-money${editingCell(it, "money") ? " is-editing" : ""}`
                            + (it.price !== undefined ? " is-hand-set" : "")}
                            onDoubleClick={() => startCellEdit(it, idx, "money")}
                            title={it.price !== undefined
                              ? `Set by hand for this script. The shelf price is `
                                + `${money(perUnit(it.product))} each.`
                              : "Double-click to change this amount. It needs a code."}>
                        {editingCell(it, "money") ? (
                          <input className="cell-input is-num" type="number" min={0} step="0.01"
                                 autoFocus
                                 aria-label={`Amount for ${it.product.name}`}
                                 value={priceDraft}
                                 onFocus={(e) => e.currentTarget.select()}
                                 onChange={(e) => setPriceDraft(e.target.value)}
                                 onKeyDown={(e) => cellKeys(e, it, idx, "money")}
                                 onBlur={() => finishCellEdit(idx, "money")} />
                        ) : authorisingPrice === it.product.id ? (
                          /* THE FIGURE ON SCREEN IS STILL THE OLD ONE, and it
                             is real - skeletoning it would throw away a
                             number somebody can act on. So it stays and
                             pulses, which says provisional without saying
                             unknown. */
                          <span className="rx-price-waiting working">
                            {money(each * (it.quantity || 0))}
                          </span>
                        ) : (<>
                          {money(each * (it.quantity || 0))}
                          {it.price !== undefined && (
                            <span className="rx-hand-set" role="img"
                                  aria-label="Price set by hand and authorised">
                              <PencilSimpleLine size={11} weight="bold" />
                            </span>
                          )}
                        </>)}
                      </span>
                      {/* Always a cell, with or without a figure in it. A column
                          that is only sometimes there moves every column after it. */}
                      <span className="rx-item-margin"
                            onMouseEnter={(e) => {
                              const l = marginFor(it.product.id);
                              tellTip(e,
                                l
                                  // THE FEE NAMED, because the amount printed
                                  // on this very row is the medicine alone and
                                  // this tip quoted the medicine PLUS the fee.
                                  // "150.00 made on this line" against an
                                  // amount of 180.00 and a cost of 120.00 is
                                  // arithmetic nobody can follow, and the
                                  // missing 90.00 was the scheme's dispensing
                                  // fee rather than a mistake.
                                  ? `${Math.round(l.margin_percent)}% of `
                                    + `${money(l.gross)} — `
                                    + `${money(l.gross - l.cost)} made on this `
                                    + "line"
                                    + (l.fee
                                        ? `, including ${money(l.fee)} `
                                          + "dispensing fee"
                                        : "")
                                  : "This line has not been priced yet",
                                l
                                  ? (l.margin_percent < 0
                                      ? "Below cost. Check the price before dispensing"
                                      : l.margin_percent < 10
                                        ? "Thin. A discount here comes out of the pharmacy"
                                        : "Room to discount")
                                  : "The figure appears as soon as the basket prices");
                            }}
                            onMouseLeave={() => setTip(null)}>
                        {(() => {
                          const l = marginFor(it.product.id);
                          // Gross and profit handed over as well as the
                          // percentage: forty percent of two dollars and forty
                          // percent of two hundred are not the same
                          // conversation, and the tag says so when it has both.
                          return l ? <MarginTag percent={l.margin_percent}
                                                gross={l.gross}
                                                profit={l.gross - l.cost} compact />
                                   : null;
                        })()}
                      </span>
                      {/* Action. Icons, because a table that does this much on
                          every line cannot spell each thing out on every line.
                          And each names itself on hover and to a screen reader.

                          The shield checks the line: pressed once it runs, and
                          its colour is the answer; pressed on an answer it
                          opens the detail. */}
                      <span className="rx-item-actions">
                        {(() => {
                          const st = lineState(it);
                          const label = {
                            idle: "Check this line. Dose and interactions",
                            loading: "Checking…",
                            clean: "Checked: nothing found. Open the detail",
                            minor: "Checked: something to look at. Open the detail",
                            major: "Checked: a major finding. Open the detail",
                            error: "The check could not run. Open to see why",
                          }[st];
                          return (
                            <button type="button"
                                    className={`rx-icon chk-${st}${st === "loading" ? " is-busy" : ""}`}
                                    title={label} aria-label={`${label}. ${it.product.name}`}
                                    aria-busy={st === "loading" || undefined}
                                    onClick={(e) => { e.stopPropagation(); onCheckIcon(it); }}>
                              {/* THE ICON DOES NOT CHANGE WHEN IT IS PRESSED.
                                  Swapping it for a spinner meant the control's
                                  meaning changed the moment somebody used it;
                                  the button pulses instead. */}
                              {st === "loading" ? <ShieldCheck size={16} />
                                : st === "idle" ? <ShieldCheck size={16} />
                                : st === "clean" ? <ShieldCheck size={16} weight="fill" />
                                : <ShieldWarning size={16} weight="fill" />}
                            </button>
                          );
                        })()}
                        {/* BILLED AS SOMETHING ELSE.
                            Quiet, and quiet on purpose: all but a handful of
                            lines in a day go to the funder as themselves, and
                            a control that announced itself on every row would
                            be making a rare thing look like a step. It only
                            takes a colour once a line actually has
                            ingredients, which is the one time the state is
                            worth seeing from across the table.

                            Shown on a scheme script only. On a cash script
                            there is no funder to bill and nothing to split,
                            so the control would be an offer that does
                            nothing - see `no_claim`'s note above, which makes
                            the same distinction. */}
                        {!!patient?.medical_aid_id && (
                          <button type="button"
                                  className={`rx-icon${(it.components?.length ?? 0) > 0 ? " is-split" : ""}`}
                                  aria-pressed={billingAs === idx}
                                  title={(it.components?.length ?? 0) > 0
                                    ? `Billed to the aid as ${it.components!.length} ingredients instead of ${it.product.name}`
                                    : `Bill ${it.product.name} to the aid as the medicines it is made of`}
                                  aria-label={`Ingredients billed for ${it.product.name}`}
                                  onClick={(e) => {
                                    e.stopPropagation();
                                    setBillingAs(billingAs === idx ? null : idx);
                                    setAddingPart(false);
                                  }}>
                            <ArrowsSplit size={16}
                              weight={(it.components?.length ?? 0) > 0 ? "bold" : "regular"} />
                          </button>
                        )}
                        <button type="button" className="rx-icon"
                                title="Edit this line" aria-label={`Edit ${it.product.name}`}
                                onClick={(e) => { e.stopPropagation(); setOpenItem(idx); setEditing(idx); }}>
                          <PencilSimple size={16} />
                        </button>
                        {/* THE SAME GESTURE AS TAKING THE PATIENT OFF.
                            A bin and a cross were two shapes for one
                            meaning - take this off the script - and a
                            counter met both on the same screen. The cross
                            is the one that was already on the patient
                            field, so the table follows it rather than the
                            other way round. Nothing about what it does has
                            changed: it still removes the line, and the
                            danger colour it has always taken on hover is
                            now the shared rule. */}
                        <button type="button" className="rx-icon is-remove"
                                title="Remove this line" aria-label={`Remove ${it.product.name}`}
                                onClick={(e) => { e.stopPropagation(); removeLine(idx); }}>
                          <X size={16} weight="bold" />
                        </button>
                      </span>
                    </div>
                    {/* WHAT THIS LINE GOES TO THE AID AS, UNDER THE LINE IT IS
                        ABOUT.
                        Indented behind one quiet rule rather than boxed. A
                        border drawn round this would be claiming it is a
                        separate thing, and it is the opposite - it is this
                        line, said in the funder's vocabulary. The rule says
                        "these belong to the row above", which is true, and
                        says nothing else. See
                        `remove-the-box-dont-nudge-what-is-in-it`.

                        Drawn when the line HAS ingredients or when somebody
                        has opened it, so a line that is billed as its parts
                        says so on the screen without anybody opening
                        anything. */}
                    {(billingAs === idx || (it.components?.length ?? 0) > 0) && (
                      <div className="rx-parts">
                        <div className="rx-parts-head">
                          <span>
                            Billed to the aid as
                            {/* The explanation lives behind the mark, not in
                                a paragraph on the row: by the tenth script a
                                sentence about how the money divides is
                                furniture. See `prose-goes-behind-the-icon`. */}
                            <span className="rx-parts-why" role="img"
                                  tabIndex={0}
                                  title={"The aid is asked for the same money either way.\n\n" +
                                         "These figures divide what this line claims - they are not extra charges, and they cannot add up to more than the line is worth. The shop still sells, and still takes off the shelf, " +
                                         it.product.name + " and nothing else."}
                                  aria-label="The aid is asked for the same money either way. These figures divide what this line claims.">
                              <Info size={12} />
                            </span>
                          </span>
                          {/* THE TWO COLUMNS ARE NAMED, and the second names
                              the figure it divides.
                              Two bare boxes holding 30 and 12 do not say
                              which is which, and the one that matters is the
                              one a dispenser has never met before. "Share of
                              33.33" answers both questions where they are
                              asked: what the column is, and what these
                              numbers come to - which is the line's own
                              figure, unchanged by anything typed below. That
                              is the entire claim this panel makes. */}
                          <span className="rx-parts-h">Qty</span>
                          <span className="rx-parts-h rx-parts-total">
                            Share of {money(lineEach(it) * (it.quantity || 0))}
                          </span>
                        </div>
                        <ul className="rx-parts-list">
                          {(it.components ?? []).map((c, ci) => (
                            <li key={c.product_id}>
                              <span className="rx-parts-name tone-medicine">
                                {c.name}
                              </span>
                              <input className="rx-parts-qty" type="number" min={0}
                                     value={c.quantity || ""}
                                     aria-label={`Quantity of ${c.name} the aid is told about`}
                                     title="How much of this the aid is told about"
                                     onChange={(e) => editPart(idx, ci, "quantity",
                                                               Number(e.target.value) || 0)} />
                              <input className="rx-parts-amt" type="number" min={0} step="0.01"
                                     value={c.amount || ""}
                                     aria-label={`${c.name}'s share of what this line claims`}
                                     title="This ingredient's share. Scaled to the line's own figure, so these can never claim more than the line is worth."
                                     onChange={(e) => editPart(idx, ci, "amount",
                                                               Number(e.target.value) || 0)} />
                              <button type="button" className="rx-icon is-remove"
                                      title={`Stop billing this line as ${c.name}`}
                                      aria-label={`Remove ${c.name}`}
                                      onClick={() => dropPart(idx, ci)}>
                                <X size={13} weight="bold" />
                              </button>
                            </li>
                          ))}
                        </ul>
                        {billingAs === idx && (addingPart ? (
                          <div className="rx-parts-find">
                            <CellMedicineSearch
                              route="" adding
                              current=""
                              takenIds={(it.components ?? []).map((c) => c.product_id)
                                         .concat(it.product.id)}
                              onPick={(p) => addPart(idx, p)}
                              onCancel={() => setAddingPart(false)}
                              onTab={() => setAddingPart(false)}
                            />
                          </div>
                        ) : (
                          <button type="button" className="rx-parts-add"
                                  onClick={() => setAddingPart(true)}>
                            <Plus size={12} weight="bold" />
                            <span>{(it.components?.length ?? 0) > 0
                              ? "Another ingredient" : "Add an ingredient"}</span>
                          </button>
                        ))}
                        {/* SAID ONCE, WHERE IT IS ACTIONABLE. One ingredient
                            is almost always a mistake mid-edit rather than a
                            decision: the reason to split a line is that the
                            funder has codes for the parts and none for the
                            box, and a single part is just the box under a
                            different name. Marked, not blocked - a pharmacy
                            that has a reason knows better than this screen,
                            and the claim is correct either way. */}
                        {(it.components?.length ?? 0) === 1 && (
                          <p className="rx-parts-note">
                            One ingredient on its own bills the whole line
                            under that one code. Add the other, or take it off
                            to bill {it.product.name} as itself.
                          </p>
                        )}
                      </div>
                    )}
                  </div>
                );
              })}
              {/* Ruled to the floor. The rows a script has not reached yet are
                  drawn, not left as a void with an apology in the middle of it:
                  a table that stops where the data stops does not show anybody
                  where the next line goes. */}
              {/* The waiting rows fill what is left of the frame and are clipped
                  at its floor. A fixed eight overflowed as soon as the patient's
                  details made the lane above taller, and an empty table grew a
                  scrollbar for rows with nothing in them. */}
              {/* THE FIRST EMPTY ROW IS WHERE THE NEXT MEDICINE IS ASKED FOR.

                  Double-clicking an empty row used to throw focus back up to
                  the Medicine field above the table, which is the one place the
                  eye is not: it is on the row it just aimed at. So the row
                  becomes the search, in the place the line is about to appear,
                  and the same double-click that edits a line already on the
                  script starts the one that is not there yet.

                  It sits between the script's lines and the ruled rows below,
                  so on an empty script it IS the first row and on a script with
                  three lines it is the fourth. One of the ruled rows below
                  stands down while it is open, so the table does not grow a row
                  and shunt everything under it. */}
              {newLine && (
                <div className="rx-item rx-item-new">
                  <div className="rx-item-head">
                    <span className="rx-item-name tone-medicine is-editing">
                      <CellMedicineSearch
                        adding
                        route=""
                        current="Search for a medicine"
                        takenIds={items.map((x) => x.product.id)}
                        onPick={(p) => { setNewLine(false); addItem(p); }}
                        onCancel={() => setNewLine(false)}
                        // Tab out of a line that does not exist yet has nowhere
                        // to go, so it closes rather than moving to a column of
                        // a row nothing has been chosen for.
                        onTab={() => setNewLine(false)}
                      />
                    </span>
                    <span className="rx-item-qty" /><span className="rx-item-sig" />
                    <span className="rx-item-dx" /><span className="rx-item-rpt" />
                    <span className="rx-item-days" /><span className="rx-item-auto" />
                    <span className="rx-item-money" />
                    <span className="rx-item-margin" /><span className="rx-item-actions" />
                  </div>
                </div>
              )}
              {/* The empty rows are where the next line goes, so double-clicking
                  one starts the work rather than doing nothing. The same gesture
                  that edits a line that is already there. Mouse-only and
                  decorative, so it stays hidden from assistive technology: the
                  keyboard has F3, which is the documented way in. */}
              <div className="rx-waiting" aria-hidden="true"
                   ref={setWaitingBox}
                   onDoubleClick={() => setNewLine(true)}>
              {Array.from({ length: waitingRows }).map((_, i) => {
                // The one ruled row that carries the instruction. Marked, so
                // its first cell can take the whole width: the sentence does
                // not fit in the Medicine column and "Double-click here to
                // start, or p" is an instruction that stops before the part
                // nobody would guess.
                // A PHOTOGRAPH IS BEING READ, SO THE CELLS SAY SO.
                //
                // Only the cells where values are about to land: the column
                // heads above are already drawn and the row rules are already
                // there, because they are furniture and furniture does not
                // arrive. Three rows' worth: nobody knows yet how many
                // medicines were read, so this is a shape rather than a
                // count, and a shape that overshoots makes the table shrink
                // as the answer lands, which reads as something removed.
                const waitingHere = shotReading && i < 3;
                const hintHere = i === 0 && items.length === 0 && !newLine
                                 && !shotReading;
                return (
                <div key={`waiting-${i}`}
                     className={`rx-item rx-item-waiting${hintHere ? " is-hint" : ""}`}
                     aria-hidden="true">
                  <div className="rx-item-head">
                    <span className="rx-item-name tone-medicine">
                      {hintHere && (
                        <em className="rx-item-hint">Double-click here to start, or press F3</em>
                      )}
                      {waitingHere && <Block w="62%" h={12} />}
                    </span>
                    {/* THE RULED ROWS CARRY THE SAME TEN COLUMNS.
                        Named, not nine bare spans: a ruled row one cell short
                        of the header draws every rule after it in the wrong
                        place, and nine anonymous spans are nine things nobody
                        can count. Named, a guard can. */}
                    <span className="rx-item-qty">
                      {waitingHere && <Block w="2ch" h={12} />}
                    </span>
                    <span className="rx-item-sig">
                      {waitingHere && <Block w="70%" h={12} />}
                    </span>
                    {/* The four narrow columns and the money stay empty while
                        a photograph is read, and on purpose. A diagnosis, the
                        repeats, the days and the price are NOT read off a
                        script - they are decided here - so a skeleton over
                        them would be this screen promising something it is
                        not about to deliver. */}
                    <span className="rx-item-dx" /><span className="rx-item-rpt" />
                    <span className="rx-item-days" /><span className="rx-item-auto" />
                    <span className="rx-item-money" />
                    <span className="rx-item-margin" /><span className="rx-item-actions" />
                  </div>
                </div>
                );
              })}
              {/* There used to be a stretching row here to carry the column
                  rules down to the floor, because the rows above stopped short
                  of it. They no longer do - there are exactly as many as fit,
                  each taking its share - so the last row's own bottom edge IS
                  the floor, and a filler would only add the partial band this
                  was meant to remove. */}
              {/* The table's own last row: what the columns above add up to.
                  Bound to the lines. Delete the last one and it goes with it.

                  INSIDE `.disp-grid`, AND THAT IS WHAT MAKES IT LINE UP.
                  It sat outside, as a sibling, so it could not read the ten
                  `--c-*` column variables at all and laid itself out as a
                  flex strip of whatever width each figure happened to be.
                  Moving it in gives it the same definition every other row
                  reads - including the `:has()` widenings, which are set on
                  `.disp-grid` itself, so a column that grows under the
                  pointer takes the footer cell with it instead of leaving
                  the two out of true exactly while somebody is looking. */}
              {items.length > 0 && pricing && (
                <ScriptTotals variant="footer" data={pricing} items={pricedItems}
                              medicalAidId={patient?.medical_aid_id ?? null}
                              onGross={setScriptGross} />
              )}
              </div>
              </div>
              )}
            </div>

            {/* ONE ROW UNDER THE TABLE.

                On the left, the one thing the dispenser needs to know next. What
                is missing, or that it is ready, or what just happened. And how
                many warnings are waiting. On the right, the only three things to
                do from here: who checked it, put it down, or finish it.

                Everything that is only needed at the END of a script. Settling
                warnings, the compliance record, how it is paid, the dispense
                itself. Is in Finish, and not on the page. Stacked under the
                table it pushed itself and the table off the bottom of the
                screen, and it was on screen for the whole of the script while
                being needed for the last ten seconds of it. */}
            <div className="card sec sec-go disp-bar" id="step-dispense">
              <div className="disp-status" aria-live="polite">
                {/* THE DONE BAR STANDS DOWN FOR THE CAPTURE RESULT.
                    Everything on it - the sale number, what the scheme paid,
                    the claim copy, the claim form, the funder's complaint -
                    is on the result above in more detail, and the two of them
                    on one screen is the same facts twice with the second
                    copy squeezed into a line that ellipsises. What the bar
                    had and the result has not is Take payment, which moves
                    to the capture's own row. */}
                {/* THE BAR IS NOW THE EXCEPTION, NOT THE RESULT.
                    It used to be what every dispensing with no claim ended
                    on. `HandedOver` above is that result now, in the working
                    area, so leaving the bar up would be the same facts twice
                    - which is exactly what the comment above says about
                    showing it beside the claim result.

                    What is left to it is the one case neither result covers:
                    a claim WAS raised and its capture could not be read, so
                    there is no `ClaimCapture` to draw and `HandedOver` must
                    not be drawn, because it says in so many words that no
                    scheme was billed. */}
                {items.length === 0 && doneSale && !capture && doneSale.claim ? (
                  <p className={`disp-done ${doneSale.status === "paid" ? "is-paid" : "is-owed"}`}>
                    <ShieldCheck size={15} weight="fill" />
                    <span className="disp-done-text">
                      {doneSale.status === "paid" ? (
                        <>Dispensed and paid · <b>{doneSale.sale_number}</b> · {money(doneSale.total)}</>
                      ) : (
                        <>Dispensed · <b>{doneSale.sale_number}</b> ·{" "}
                        <b>{money(patientPortion(doneSale))}</b> to collect from the patient
                        {/* The scheme's share said plainly, so nobody asks a member
                            for the funder's money as well as their own. */}
                        {patientPortion(doneSale) < doneSale.total - 0.005 && (
                          <> · {money(doneSale.total - patientPortion(doneSale))} on the scheme</>
                        )}</>
                      )}
                    </span>
                    {/* WHAT THE FUNDER SAID, WHERE IT CAN STILL BE ACTED ON.
                        Under the money, in the same bar, rather than as a
                        toast: a toast is gone in four seconds and this is a
                        sentence somebody has to read and may have to act on
                        while the patient is still at the counter. It does not
                        block anything and it does not take the bag back.

                        A row of its own because the bar above it is one
                        nowrap line that ellipsises - a sentence put in there
                        would end at "The scheme refused this c...". */}
                    {/* WHERE EACH MEDICINE WENT, on a script that was split.
                        
                        The bar above says the two figures - what the patient
                        owes and what the scheme carries - and on an ordinary
                        script that is the whole story. On a mixed one it
                        leaves the question a dispenser is about to be asked at
                        the counter: which of these four is the aid paying for?
                        So the medicines are named, grouped by where they went,
                        with each group's total beside it.
                        
                        Drawn only when the split it holds belongs to the sale
                        on screen. Nothing is cleared when the bar changes;
                        the key is compared instead. */}
                    {doneAidSplit && doneAidSplit.saleId === doneSale.id && (
                      <span className="disp-done-split">
                        {([true, false] as const).map((onAid) => {
                          const rows = doneAidSplit.rows.filter(
                            (r) => r.onAid === onAid);
                          if (!rows.length) return null;
                          const sum = rows.reduce((n, r) => n + r.amount, 0);
                          return (
                            <span key={String(onAid)}
                                  className={`dds-group${onAid ? "" : " is-till"}`}>
                              <b>{onAid
                                ? `On ${doneSale.claim?.scheme_name || "the aid"}`
                                : "At the till"}</b>
                              <span className="dds-meds">
                                {rows.map((r) => r.name).join(", ")}
                              </span>
                              <span className="dds-sum">{money(sum)}</span>
                            </span>
                          );
                        })}
                      </span>
                    )}
                    {(() => {
                      const trouble = claimTrouble(doneSale);
                      if (!trouble) return null;
                      return (
                        <span className={`disp-done-claim ${trouble.tone}`}>
                          <Warning size={12} weight="fill" />
                          <span><b>{trouble.lead}.</b> {trouble.said}</span>
                        </span>
                      );
                    })()}
                    {/* THE LABELS THAT DID NOT PRINT, AND THE ONE TAP THAT
                        PRINTS THEM. Beside the refusal rather than in a toast:
                        this is the same decision the dispenser is already
                        making about the claim, and a toast is gone before they
                        have finished reading the funder's sentence. */}
                    {/* THE HOLD IS NOT RELEASED BY THE PRESS, but by the
                        labels reaching a printer. This cleared it first and
                        then printed, so on a till with no label printer set
                        the stickers did not come out AND the notice saying
                        so disappeared, leaving a bag going out bare with
                        nothing on the screen about it. `printRxLabels`
                        clears it, and only where something was actually
                        sent. */}
                    {labelsWaiting && doneRxId && (
                      <button type="button" className="linkish is-watch"
                              onClick={() => void printRxLabels(doneRxId, doneSale?.id)}>
                        <Printer size={13} /> Labels are waiting - print them
                      </button>
                    )}
                    {!labelsWaiting && doneRxId && (
                      <button type="button" className="linkish" onClick={() => setReprintRx(doneRxId)}
                  aria-label="Print these labels again" title="Print these labels again">
                        <Printer size={13} />
                      </button>
                    )}
                    {doneRxId && (
                      <button type="button" className="linkish" onClick={() => printClaimCopy(doneRxId)}>
                        <FileText size={13} /> Claim copy
                      </button>
                    )}
                    {/* THE FORM IS OFFERED ON A CASH SCRIPT TOO, AND THIS IS
                        WHY IT USED NOT TO BE.
                        It read: "offered only where there is a claim to put on
                        it. On a cash sale there is no funder and the form
                        would be a spoiled sheet of stationery." That is true
                        of a claim this pharmacy is making and false of the
                        reason a cash patient asks for one - they pay us and
                        claim it back from their society themselves, and the
                        form is the thing they submit. Refusing to print it
                        sent them away to ask for it again later, when the
                        script is no longer on anybody's screen.

                        `claim-form.pdf` needs the SALE and not the claim: it
                        already falls back to the sale total where no claim was
                        raised, which is the right figure for somebody paying
                        it themselves. */}
                    {doneRxId && (
                      <button type="button" className="linkish"
                              title={doneSale.claim
                                ? "Load a blank claim form and print at 100%"
                                : "The form the patient submits to their own "
                                  + "society, at the price they paid"}
                              onClick={() => printClaimForm(doneRxId)}>
                        <Receipt size={13} /> Claim form
                      </button>
                    )}
                    {/* THE PAPER, WHERE IT IS STILL IN HAND. A claim capture
                        has had this since it was built; a cash script had
                        nowhere to keep the doctor's writing at all. */}
                    {doneRxId && (
                      <button type="button" className="linkish"
                              title={donePaperCount
                                ? "What is already on file for this script"
                                : "Photograph or upload the prescription while "
                                  + "it is still in your hand"}
                              onClick={() => setDonePaper(true)}>
                        <Paperclip size={13} />{" "}
                        {donePaperCount
                          ? (donePaperCount === 1 ? "Script attached"
                              : `${donePaperCount} attached`)
                          : "Attach script"}
                      </button>
                    )}
                    {doneSale.status !== "paid" && (
                      <Link to={`/pos?settle=${doneSale.id}`}>
                        Take payment <ArrowRight size={12} weight="bold" />
                      </Link>
                    )}
                    {/* THE PATIENT LOOKED AT THE SHORTFALL AND WALKED.
                        Asked for: "if there is a shortfall and the customer
                        does not want to proceed because they want to go to a
                        pharmacy where there are no shortfalls, we should be
                        able to reverse the claim."

                        This is the moment it happens — the bar is still up, the
                        figure on it is what they were just told, and the bag is
                        still on the counter. Anywhere else means finding the
                        sale again with somebody waiting.

                        It is the ordinary void, not a claim-only undo, and that
                        is deliberate: taking the claim back while the medicine
                        stays sold would leave the shelf short and the pharmacy
                        unpaid. The void returns the stock to the batches it
                        came from, reverses the claim and gives back the loyalty
                        points, behind the same code a void has always needed.

                        Offered only where a scheme was actually billed. On a
                        cash sale there is no claim to reverse and this would be
                        a void button beside an unpaid bag, which is a different
                        and much easier mistake to make. */}
                    {doneSale.status !== "paid" && !!doneSale.claim && (
                      <button type="button" className="linkish is-danger"
                              onClick={() => reverseTheClaim(doneSale)}>
                        <ArrowUUpLeft size={13} /> They have declined it
                      </button>
                    )}
                    <button type="button" className="linkish" onClick={() => setDoneSale(null)}>
                      Dismiss
                    </button>
                  </p>
                ) : fromRx?.draft ? (
                  <p className="disp-blocked">
                    <Warning size={14} weight="fill" />
                    <span>
                      <b>{fromRx.number} is a {DRAFT_SCRIPT.toLowerCase()}.</b> It takes an Rx
                      number when capturing is finished.
                    </span>
                  </p>
                ) : blockedBecause() && !(quoting && items.length > 0) ? (
                  // When the blocker IS the blocking warning, the chip beside this
                  // already says so and pressing it goes there — saying it twice
                  // cost the room the sentence needed.
                  blocked && (counter.data?.count ?? 0) > 0 ? null : (
                    // The sentence is the control. A separate "Take me there"
                    // was 85px spent saying "this is clickable".
                    <button type="button" className="disp-say disp-blocked"
                            onClick={takeMeThere}
                            title={`${blockedBecause()} Press to go there.`}>
                      <Warning size={14} weight="fill" />
                      <span>{blockedBecause()}</span>
                      <CaretRight size={12} weight="bold" />
                    </button>
                  )
                ) : alteringNow.length ? (
                  /* THE TABLE SAYS IT IS BEING ALTERED, BEFORE DISPENSE DOES.
                     Asked for directly: "we need a way to know that the state
                     of the table is altering so that we dont keep getting the
                     script number's association with lines". Changing the
                     medicine on a row of an open script IS an alteration of
                     that script, and it used to be invisible until Finish
                     refused the whole dispensing with "none of the lines on
                     screen are on that script any more".

                     BELOW THE BLOCKERS AND ABOVE "Ready", because that is what
                     it is: nothing is wrong and nothing is held, so it must
                     not take the slot a hold or a short shelf needs - but
                     "Ready" on its own would be a half-truth about a script
                     that is about to be corrected. */
                  <p className="disp-say"
                     title={`The correction is written onto `
                            + `${fromRx?.number ?? "the script"} with your `
                            + `name when you dispense. It keeps its number, `
                            + `the medicine coming off goes back on the `
                            + `shelf and the one going out comes off it.`}>
                    <PencilSimple size={14} weight="bold" />
                    <span>
                      Altering {fromRx?.number ?? "this script"}:
                      {" "}{alteringNow.map((a) => `${a.was} \u2192 ${a.now}`)
                             .join(", ")}. Written on when you dispense.
                    </span>
                  </p>
                ) : correctingRx && correctingRx === fromRx?.id ? (
                  /* OPENED THROUGH ALTER, AND NOTHING CHANGED YET.
                     The branch above says what is being swapped; this one
                     says what the console IS, from the moment the script
                     lands on it. Without it the screen opened through Alter
                     was indistinguishable from the screen opened to dispense
                     - same table, same Finish - and the only thing that ever
                     told the dispenser which one they were on was a refusal.

                     It is also the honest claim: in this state the rules that
                     exist to stop a script going out a SECOND time are not
                     being asked, because this is the same issue being put
                     right. Saying so is the difference between a mode and a
                     silent exception. */
                  /* SHORT ON THE LINE, THE REST BEHIND THE ICON.
                     This slot is one nowrap line that clips with an
                     ellipsis, so a sentence written for the first visit is a
                     sentence nobody can read on any visit - measured at an
                     ordinary window, the explanation ended at "put right
                     both ways,...". The standing explanation is furniture by
                     the tenth correction; what is needed every time is which
                     script and what state the table is in. */
                  <p className="disp-say"
                     title={`${fromRx?.number ?? "This script"} was opened `
                            + `through Alter. Change what is wrong and `
                            + `dispense: it keeps its number, the shelf is `
                            + `put right both ways, and anything already `
                            + `claimed can be corrected with the medical aid `
                            + `afterwards.`}>
                    <PencilSimple size={14} weight="bold" />
                    <span>
                      Correcting {fromRx?.number ?? "this script"} - it keeps
                      its number, and the shelf follows.
                    </span>
                  </p>
                ) : (
                  <p className="disp-ready">
                    <ShieldCheck size={14} weight="fill" />
                    <span>{quoting ? "Ready to print the quote." : "Ready. Finish, or press F12."}</span>
                  </p>
                )}
                {items.length > 0 && (counter.data?.count ?? 0) > 0 && (
                  <button type="button"
                          className={`disp-chip${counter.outstanding.length ? " is-stop" : ""}`}
                          onClick={() => openFinish("finish-warnings")}>
                    <Warning size={13} weight="fill" />
                    {counter.data!.count} warning{counter.data!.count === 1 ? "" : "s"}
                    {counter.outstanding.length > 0 && ` · ${counter.outstanding.length} blocking`}
                  </button>
                )}
              </div>
              <div className="disp-commit-row">
                {/* THE CONSOLE'S BUTTONS BELONG TO WHAT IS ON THE CONSOLE.
                    While the capture result is up there is no script to
                    deliver, save or finish - it has just gone out - and the
                    three things anybody wants are about the claim. Asked for
                    from the counter as "the bottom dispensing buttons will be
                    replaced by the reversal button and print claim button".

                    New script and Escape both clear it, which is said on the
                    result itself rather than drawn here as a fourth button. */}
                {/* TYPING A LABEL HAS ITS OWN CONTROLS, so the dispensing
                    ones are not drawn beside them. Print, how many copies,
                    Keep for next time and the pharmacy's details all sit with
                    the label in the working area above - there is no Finish to
                    press, nothing to deliver, no initials to sign and no
                    claim. Two action rows would be a screen asking which one
                    it meant. */}
                {typing ? null : capture && items.length === 0 ? (
                  <>
                    {/* THE SENTENCE THAT USED TO STAND HERE IS GONE. It read
                        "<scheme> answered. New script, or Esc, starts the next
                        one." - which the result itself already says, directly
                        under the table, with a Clear now beside it. Two copies
                        of one instruction is the smaller cost: it was eating
                        the width four buttons needed, and Print claim was
                        running off the end of the bar. */}
                    {doneSale && doneSale.status !== "paid" && (
                      <Link className="btn secondary" to={`/pos?settle=${doneSale.id}`}>
                        Take payment <ArrowRight size={12} weight="bold" />
                      </Link>
                    )}
                    {/* THE SCRIPT, ATTACHED WHERE IT IS STILL IN HAND.
                        Before the reversal and the two printers, because it
                        is the one of the four with a clock on it: the switch
                        gives an hour and then takes the claim back. The
                        button says how much paper is already on it, so a
                        dispenser can tell "not done yet" from "done". */}
                    <button type="button" className="btn secondary"
                            title={capturePaperCount
                              ? "What is already filed against this claim"
                              : "Photograph or upload the prescription this "
                                + "claim was built from"}
                            onClick={() => setCapturePaper(true)}>
                      <Paperclip size={14} weight="bold" />{" "}
                      {capturePaperCount
                        ? (capturePaperCount === 1 ? "Script attached"
                            : `${capturePaperCount} attached`)
                        : "Attach script"}
                    </button>
                    {/* SEND IT AGAIN, WITH THE OTHER THREE. Asked for from
                        the counter: the claim's actions belong together, so
                        this joined Take payment, Attach script and Print
                        claim rather than standing on a bar of its own inside
                        the result. The word says which of their transaction
                        types is about to go - an amendment against a claim
                        the funder holds, or a fresh claim where nobody holds
                        one - because a pharmacist is entitled to know what
                        is being sent in their name. */}
                    {capture.may_correct && capture.may_correct !== "none"
                     && !capture.reversed_at && (
                      <BusyButton className="btn secondary"
                                  busyLabel="Sending…"
                                  disabled={correctingClaim}
                                  title={capture.may_correct === "amend"
                                    ? `${capture.funder || "The funder"} is `
                                      + "holding this claim; this amends what "
                                      + "they hold, against the same claim "
                                      + "number"
                                    : "Nothing is at the funder; this goes as "
                                      + "an ordinary claim"}
                                  onClick={() => sendClaimAgain()}>
                        {/* RECAPTURE, NOT "SEND IT AGAIN". The counter's own
                            word for building a refused claim afresh and
                            putting it back in - and the one the funder's
                            transaction type matches, since nothing is
                            amended where nobody is holding anything. Amend
                            keeps its own name because it is a different
                            transaction with a different consequence. */}
                        {capture.may_correct === "amend"
                          ? <><ArrowsClockwise size={14} weight="bold" /> Amend</>
                          : <><ArrowClockwise size={14} weight="bold" /> Recapture</>}
                        {capDropped.length > 0
                          && ` · ${capDropped.length} off`}
                      </BusyButton>
                    )}
                    {capture.may_reverse && (
                      <BusyButton className="btn secondary is-danger"
                                  busyLabel="Reversing…"
                                  title={"Take this claim back off the funder "
                                         + "and put the script back here"}
                                  onClick={reverseCapture}>
                        <ArrowUUpLeft size={14} weight="bold" /> Reverse claim
                      </BusyButton>
                    )}
                    <button type="button" className="btn secondary" disabled={printing}
                            title="The certified copy for the file"
                            onClick={() => printClaimForm(doneRxId ?? undefined, "blank")}>
                      <Receipt size={14} weight="bold" /> Claim copy
                    </button>
                    {/* DOWNLOADED, NOT PRINTED, AND SAID THAT WAY.
                        The cash result's claim form was changed to a download
                        a fortnight ago, for a reason that applies here
                        identically: printing ends at a printer, and the
                        printer is the thing that breaks - a dead claim pad, a
                        till with nothing routed for claims, a funder who
                        wants it by e-mail. The file always works and can
                        still be printed from wherever it lands.
                        The two results now name the same act with the same
                        words, which is what stopped being true when only one
                        of them was changed. */}
                    <button type="button" className="btn primary disp-go"
                            disabled={printing}
                            title={"The claim as the funder answered it, on "
                                   + "one page. Saved to Downloads as a PDF."}
                            onClick={() => printCaptureSheet(capture.claim_id)}>
                      <DownloadSimple size={14} weight="bold" />{" "}
                      Download Claim Form
                    </button>
                    {/* AND THE LABELS, AFTER THE PRIMARY, FOR THE SAME
                        REASON. This row had no label button at all - only a
                        bare printer icon up in the result's own sentence,
                        which is nowhere near where a dispenser's hand has
                        been for the whole of this script.

                        A secondary after the primary breaks the order
                        everything else on this screen keeps, and it is
                        deliberate: the counter asked for the far end, and
                        the far end is the only position that does the work
                        asked of it. Reverse claim is passed first.

                        The claim result and the cash result offer it in the
                        same place and in the same two states: while the
                        labels are waiting it prints them, and afterwards it
                        is the reprint preview. */}
                    {doneRxId && (labelsWaiting ? (
                      <button type="button"
                              className="btn secondary wants-roll disp-labels"
                              title={"These labels have not printed yet. This "
                                     + "sends them to the roll."}
                              onClick={() => void printRxLabels(doneRxId, doneSale?.id)}>
                        <Printer size={14} weight="bold" /> Print labels
                      </button>
                    ) : (
                      <button type="button" className="btn secondary disp-labels"
                              title="Print these labels again"
                              onClick={() => setReprintRx(doneRxId)}>
                        <Printer size={14} weight="bold" /> Labels
                      </button>
                    ))}
                  </>
                ) : !capture && doneSale && !doneSale.claim
                    && items.length === 0 ? (
                  /* THE SAME ROW, FOR THE RESULT THAT IS NOT A CLAIM.
                     Asked for from the counter: "do you remember where you
                     put buttons like [Reverse, Attach File] in the claim
                     result page? that where you should put these buttons too
                     in the non-medical-aid dispensing result page [Labels,
                     Attach Script, Claim form, Non-Dispense]".

                     They were four small underlined buttons inside the
                     result's footer sentence, which is where a dispenser's
                     hand is not: every commit on this screen for the whole of
                     a script has been in this row, and a result that moves
                     its acts somewhere else makes the dispenser hunt for
                     them. So they are drawn here, in the same `btn secondary`
                     as Reverse claim and Attach script on the claim result,
                     and `HandedOver` keeps only the three that LEAVE the
                     result - new script, take payment, clear.

                     NO PRIMARY, DELIBERATELY. The claim row's primary is
                     Print claim because printing the claim is what finishes
                     it. Nothing here commits anything: the bag has gone out
                     and what is left is the till, which is a link in the
                     result because that is a different screen. A green
                     button would be inventing a next step. */
                  <>
                    {/* THE PAPER, WHERE IT IS STILL IN HAND. The button says
                        how much is already on the script, so a dispenser can
                        tell "not done yet" from "done" without opening it. */}
                    {doneRxId && (
                      <button type="button" className="btn secondary"
                              title={donePaperCount
                                ? "What is already on file for this script"
                                : "Photograph or upload the prescription "
                                  + "while it is still in your hand"}
                              onClick={() => setDonePaper(true)}>
                        <Paperclip size={14} weight="bold" />{" "}
                        {donePaperCount
                          ? (donePaperCount === 1 ? "Script attached"
                              : `${donePaperCount} attached`)
                          : "Attach script"}
                      </button>
                    )}
                    {/* THE FORM THE PATIENT SUBMITS THEMSELVES. Not this
                        pharmacy's claim - there is none - but the sheet
                        somebody who paid cash takes to their own society to
                        be paid back. `claim-form.pdf` falls back to the sale
                        total where no claim was raised, which is exactly the
                        figure they paid. */}
                    {/* DOWNLOADED, NOT PRINTED.
                        Asked for: "In the dispensary/claim result page we
                        should have Download Claim form, not 'print claim
                        form'". Printing ends at a printer, and the printer
                        is the thing that breaks - a dead claim pad, a till
                        with nothing routed for claims, or a funder who
                        wants it by mail all leave a dispenser stuck. The
                        file always works, and it can still be printed from
                        wherever it lands.

                        `saveClaimForm` is the same action the dispensing
                        history's menu uses, under the same name, which is
                        what the naming guard is for. */}
                    {doneRxId && (
                      <button type="button" className="btn secondary"
                              title={"The form the patient submits to their "
                                     + "own society, at the price they paid. "
                                     + "Saved to Downloads as a PDF."}
                              onClick={() => void saveClaimForm(doneRxId)}>
                        <DownloadSimple size={14} weight="bold" /> Download claim form
                      </button>
                    )}
                    {/* THE BAG THE PATIENT WALKED AWAY FROM, AND IT IS ONE
                        ACT ON THE WHOLE BAG.
                        `non_dispense.dispensings_on` withdraws every
                        dispensing on the sale whichever line it is handed,
                        because a patient refusing the price is refusing the
                        bill and the bill is the sale. The per-row "Not taken"
                        button this replaces said "The patient did not take
                        this one" and did all of them.

                        Offered either way, with the server's own reason on
                        it: a bag that has been collected or paid for cannot
                        be withdrawn, and a button that is simply absent
                        leaves somebody hunting for one with nothing to read.
                        The lines are still being read until `doneLines`
                        arrives, so until then it says so rather than
                        claiming the bag cannot be touched. */}
                    <button type="button"
                            className="btn secondary is-danger"
                            disabled={!bagToWithdraw}
                            title={bagToWithdraw
                              ? "The patient did not go through with it: the "
                                + "bag is withdrawn, the stock goes back and "
                                + "nothing is owed at the till"
                              : doneLines === null
                                ? "Reading the bag…"
                                : bagWhyNot
                                  || "There is nothing on this sale to take "
                                     + "back."}
                            onClick={() => bagToWithdraw
                              && setCancelBag(bagToWithdraw.dispensing_id)}>
                      <Prohibit size={14} weight="bold" /> Not dispensed
                    </button>
                    {/* THE LABELS LAST, AND THAT IS THE WHOLE POINT OF WHERE
                        IT IS. Asked for from the counter: "put the Print
                        label button at the far end of the bottom buttons in
                        the claim/dispense result page, because we dont want
                        to waste label papers, sometimes the pharmacist has to
                        reverse the succesful claim or dispensary and yet if
                        we has already printed the labels".

                        It was the FIRST button in this row, which is where a
                        hand goes - so the one act that spends stationery sat
                        in front of the one act that makes it waste. Last, the
                        withdrawal is passed on the way to it.

                        AND IT IS NOW THE BUTTON THE ROLL WAITS FOR. Finish
                        no longer prints anything: "yes hold the labels until
                        the pharmacist presses the button". So while they are
                        waiting this prints them straight to the roll and
                        says so; once they have printed it falls back to
                        being the reprint it was, which opens the preview.
                        Two different acts, and a button that did the second
                        when the first was wanted would be one more press
                        between a bag and its sticker. */}
                    {doneRxId && (labelsWaiting ? (
                      <button type="button"
                              className="btn secondary wants-roll"
                              title={"These labels have not printed yet. This "
                                     + "sends them to the roll."}
                              onClick={() => void printRxLabels(doneRxId, doneSale?.id)}>
                        <Printer size={14} weight="bold" /> Print labels
                      </button>
                    ) : (
                      <button type="button" className="btn secondary"
                              title="Print these labels again"
                              onClick={() => setReprintRx(doneRxId)}>
                        <Printer size={14} weight="bold" /> Labels
                      </button>
                    ))}
                  </>
                ) : (
                <>
                {/* WHETHER IT LEAVES THE BUILDING, ASKED WHERE IT IS KNOWN.
                    This was a button in the finish dialog, under "How it is
                    paid", which it is not: a delivery is paid at the door like
                    anything else, and the dispenser knows it is a delivery
                    before the first medicine goes on the script — usually
                    before the patient has finished speaking.

                    Here it is a fact about the supply, set while the script is
                    built, and the driver and address panel appears in Finish
                    because of it rather than because somebody pressed a tab to
                    go looking for it. */}
                {!quoting && (
                  <Checkbox checked={deliver} onChange={setDeliver}
                            id="disp-deliver">
                    Out for delivery
                  </Checkbox>
                )}
                {needsInitials && !quoting && (
                  <div className={`lane-field disp-initials${initials.trim() ? " is-signed" : ""}`}>
                    <input id="disp-initials" value={initials} maxLength={8}
                      aria-label="Checked by: the initials of the pharmacist who checked this dispensing"
                      title={INITIALS_TITLE}
                      placeholder={initialsFocus === "bar" ? INITIALS_HINT : "Checked by"}
                      onFocus={() => setInitialsFocus("bar")}
                      onBlur={() => setInitialsFocus(null)}
                      onChange={(e) => setInitials(e.target.value.toUpperCase())} />
                    {initials.trim()
                      ? <Check className="lane-icon" size={14} weight="bold" aria-hidden="true" />
                      : <Signature className="lane-icon" size={15} aria-hidden="true" />}
                  </div>
                )}
                {/* A saved script can be put down on purpose, with the reason.
                    Held, the same place offers the release. To a pharmacist or
                    a manager, and says so to anybody else. */}
                {fromRx && !fromRx.draft && !quoting && (hold ? (
                  <BusyButton className="btn secondary disp-hold is-held" busyLabel="Releasing…"
                              disabled={!mayReleaseHold}
                              title={mayReleaseHold
                                ? "Release this script so it can be dispensed"
                                : "A pharmacist or a manager releases a hold"}
                              onClick={releaseHold}><LockOpen size={14} weight="bold" /> 
                    Release hold
                  </BusyButton>
                ) : (
                  <button type="button"
                          className={`btn secondary disp-hold${holdUnknown ? " is-unknown" : ""}`}
                          title={holdUnknown
                            /* The button is the only place on this screen that
                               says anything about holds, so it is where the
                               doubt has to live. A held script whose hold could
                               not be read looks exactly like a free one, and
                               this is the difference a pharmacist can see. */
                            ? "Whether this script is on hold could not be read. "
                              + "Reload before dispensing if you were expecting one."
                            : "Put this script down, with the reason, until it can go out"}
                          onClick={openHoldDialog}><Pause size={14} weight="bold" /> 
                    {holdUnknown ? "Hold not known" : "Hold"}
                  </button>
                ))}
                {/* TAKE THE LINES AWAY, because this console clears and the
                    work on it is six medicines of typing. It sits with Hold
                    and Hold: the three things to do with a script
                    that is not being finished right now. Shown only when there
                    is something to take - a button that copies nothing is an
                    affordance for an empty table. */}
                {items.length > 0 && (
                  <button type="button" className="btn secondary"
                          disabled={pasting}
                          onClick={copyLines}
                          title={"Copy every line, with its quantity, price, "
                                 + "diagnosis and directions. Paste it back "
                                 + "anywhere on this screen."}>
                    {pasting
                      ? <ClipboardText size={14} weight="bold" />
                      : <Copy size={14} weight="bold" />}{" "}
                    {pasting ? "Pasting…" : "Copy lines"}
                  </button>
                )}
                {/* Put it down and come back to it. Not while quoting: a quote
                    saved as a draft would put a price enquiry on the worklist. */}
                {!quoting && (
                  <BusyButton className="btn secondary" busyLabel="Saving…"
                              disabled={!patient || items.length === 0}
                              onClick={saveDraft}><Check size={14} weight="bold" /> 
                    {fromRx?.draft ? "Save the draft" : "Hold"}
                  </BusyButton>
                )}
                {/* A quote commits nothing, so it is a different button rather
                    than the same one in a different mood. */}
                {/* THE ROLL, NOT A PRINT WINDOW. A quote is handed over the
                    counter on the label printer that is already there - "quotes
                    are printed as quote labels, dont pop up any silly windows".
                    The A4 sheet is still written and is under the print menu as
                    Quotation (A4), for an email or a file. */}
                {quoting ? (
                  <button type="button" className="btn primary disp-go"
                          disabled={items.length === 0} onClick={printPriceQuote}
                          aria-label="Print the quote label"
                          title="Print the quote on the label roll">
                    <Printer size={14} weight="bold" />
                  </button>
                ) : (
                  /* ONE FINISH, WHATEVER THE SCRIPT IS.
                     A draft used to get its own primary button - "Finish
                     capturing" - which finalised the script and then stopped,
                     leaving the dispenser to press Finish a second time for
                     the thing they actually wanted. Two buttons for one
                     intention, and the first of them was the one that threw
                     the 500 on `PUT /draft`. A draft is now finished exactly
                     the way every other script is: Finish, the pay-and-
                     dispense dialog, done. `dispenseTheScript` finalises it
                     on the way through, which is also the only place that
                     catches a draft reached by any other route. */
                  <button type="button" className="btn primary disp-go"
                          // Finish only opens a dialog, which commits nothing, so it
                          // stays open to a script that is not ready yet. A held one
                          // is different: nothing in that dialog can be done until
                          // somebody releases it, and choosing how to pay for what
                          // cannot go out is time taken from the next patient.
                          disabled={busy || !patient || items.length === 0 || !!hold}
                          title={hold ? "On hold. Release it before finishing" : undefined}
                          onClick={() => openFinish()}>
                    Finish <kbd className="disp-kbd">F12</kbd>
                  </button>
                )}
                </>
                )}
              </div>
            </div>

            {/* FINISH. Two stages, so neither has to scroll.

                  Before you finish   what must be acknowledged and what is worth
                                      knowing. Proceed is held until the blocking
                                      ones are settled. Skipped when there is none.
                  Pay & dispense      how it is paid beside the bill, the
                                      compliance record on the controlled route,
                                      who checked it, and Dispense.

                Opening it commits nothing. "Back to the script" rather than
                Cancel, because there is nothing held here to discard. */}
            {finishing !== null && patient && items.length > 0 && (() => {
              const doseMajors = [...doseScreen.byProduct.values()]
                .filter((f) => f.severity === "major");
              const msgs = counter.data?.messages ?? [];
              const blockingMsgs = msgs.filter((m) => m.blocking);
              const advisoryMsgs = msgs.filter((m) => !m.blocking);
              const notCovered = !!coverage && !coverage.all_claimable;
              const needsAuth = !!coverage?.authorisation_required && !!coverage?.all_claimable;
              const hasSettle = needsSettling();
              const stage = hasSettle ? finishStage : "pay";
              const toAck = counter.outstanding.length
                + (doseMajors.length > 0 && !ixAcknowledged ? 1 : 0)
                + expiryNeeded.filter((l) => !packExpiry[l.product_id]
                    || packExpiry[l.product_id] < localIsoDate()).length;
              const worthKnowing = advisoryMsgs.length + (notCovered ? 1 : 0)
                + (needsAuth ? 1 : 0) + (coverageUnknown ? 1 : 0)
                + (doseScreen.failed ? 1 : 0);
              const held = settleBlocks();
              const why = blockedBecause();
              const fee = payHow === "delivery" ? (Number(deliveryFee) || 0) : 0;
              const gross = split?.total ?? pricing?.totals.gross ?? 0;
              /** How many lines are going to the medical aid. */
              const onAidCount = items.filter((i) => !i.no_claim).length;
              /** And what the ones that are not come to, which the patient
               *  pays at the till whatever the claim does. Off the console's
               *  own per-unit arithmetic, the same basis as the Gross above
               *  it, so the two cannot disagree by a rounding. */
              const offAidTotal = items.reduce(
                (n, i) => n + (i.no_claim ? lineEach(i) * (i.quantity || 0) : 0), 0);
              return (
                <div className="modal-backdrop" role="dialog" aria-modal="true"
                     aria-label={stage === "settle" ? "Before you finish" : "Pay and dispense"}
                     onClick={(e) => { if (e.target === e.currentTarget) setFinishing(null); }}>
                  <div className={`modal disp-finish is-${stage}${needsCompliance ? " is-controlled" : ""}`}>
                    <ModalClose onClose={() => setFinishing(null)} />
                    <h2>
                      {stage === "settle" ? "Before you finish" : "Pay & dispense"}
                      {hasSettle && (
                        <span className="fin-steps">
                          <button type="button"
                                  className={`fin-step ${stage === "settle" ? "is-on" : "is-done"}`}
                                  onClick={() => setFinishStage("settle")}>
                            <span className="fin-step-n">
                              {stage === "settle" ? "1" : <Check size={10} weight="bold" />}
                            </span>
                            Settle
                          </button>
                          <span className="fin-step-rule" aria-hidden="true" />
                          <button type="button"
                                  className={`fin-step${stage === "pay" ? " is-on" : ""}`}
                                  disabled={!!held} onClick={proceedToPay}>
                            <span className="fin-step-n">2</span>
                            Pay
                          </button>
                        </span>
                      )}
                      <span className="disp-entry-of">
                        <span className="tone-person">{patient.first_name} {patient.last_name}</span> · {items.length} line{items.length === 1 ? "" : "s"} · {money(gross)}
                      </span>
                    </h2>

                    {stage === "settle" ? (
                      <div id="finish-warnings">
                        {counter.error && <div className="alert error">{counter.error}</div>}
                        <div className="fin-stats">
                          <div className={`fin-stat${toAck ? " is-stop" : ""}`}>
                            <b>{toAck}</b><span>To acknowledge</span>
                          </div>
                          <div className={`fin-stat${worthKnowing ? " is-warn" : ""}`}>
                            <b>{worthKnowing}</b><span>Worth knowing</span>
                          </div>
                          <div className="fin-stat">
                            <b>{items.length}</b><span>line{items.length === 1 ? "" : "s"} screened</span>
                          </div>
                        </div>

                        {/* Stock with no expiry recorded. Asked here, before
                            paying, of the person holding the pack. Rather than
                            refused after, as "expired", which it was not. */}
                        {/* WHICH LOT IS GOING OUT.
                            Here, beside the expiry read off the pack, because
                            it is the same moment and the same act: confirming
                            what is actually being handed over. Each line says
                            which lot the rotation will take, which is worth
                            stating on its own; choosing a different one asks
                            why and then asks for a supervisor.

                            The picker draws nothing for a line whose shelf
                            holds one lot, so an ordinary script shows an
                            ordinary list and nobody is asked anything. */}
                        {items.length > 0 && (
                          <section className="fin-group" id="finish-lots">
                            <h4>Which lot is going out
                              <InfoHint>
                                First expiry first out, unless somebody says
                                otherwise. Taking a lot out of turn needs a
                                reason and a supervisor.
                              </InfoHint>
                            </h4>
                            <ul className="fin-list">
                              {items.filter((it) => it.item_id).map((it) => (
                                <li key={it.item_id} className="fin-item">
                                  <div className="fin-item-body">
                                    <p><b className="tone-medicine">{lineName(it.product)}</b></p>
                                    <LotPicker
                                      productId={it.product.id}
                                      productName={it.product.name}
                                      value={scriptLots[it.item_id!] ?? ROTATION}
                                      onChange={(next) => setScriptLots((cur) => ({
                                        ...cur, [it.item_id!]: next }))}
                                    />
                                  </div>
                                </li>
                              ))}
                            </ul>
                          </section>
                        )}

                        {expiryNeeded.length > 0 && (
                          <section className="fin-group" id="finish-expiry">
                            <h4>Expiry from the pack</h4>
                            {/* NOT behind an icon. This is what to type and
                                where to read it off, in front of somebody
                                holding the box. Getting it wrong is a wrong
                                expiry on a real pack. */}
                            <p className="fin-note" data-said>
                              This stock came in with no expiry date recorded.
                              Enter the date printed on the pack you are
                              handing over. It is saved to the stock, and
                              printed on the label.
                            </p>
                            <ul className="fin-list">
                              {expiryNeeded.map((l) => {
                                const value = packExpiry[l.product_id] ?? "";
                                const past = !!value && value < localIsoDate();
                                return (
                                  <li key={l.product_id}
                                      className={`fin-item ${!value || past ? "is-stop" : "is-done"}`}>
                                    <span className="fin-item-icon"><CalendarBlank size={16} /></span>
                                    <div className="fin-item-body">
                                      <p><b className="tone-medicine">{l.name}</b></p>
                                      <p className="muted small">
                                        {l.undated_units} on the shelf with no expiry recorded
                                        {l.dated_units ? `, ${l.dated_units} dated` : ""}
                                      </p>
                                      {past && (
                                        <p className="fin-note is-bad">
                                          <Warning size={13} weight="fill" />
                                          <span>That pack has expired. Take another from the shelf.</span>
                                        </p>
                                      )}
                                    </div>
                                    <div className="fin-item-act">
                                      <DateField id={`pack-expiry-${l.product_id}`}
                                             ariaLabel={`Expiry printed on the pack of ${l.name}`}
                                             value={value}
                                             onChange={(e) => setPackExpiry((cur) => ({
                                               ...cur, [l.product_id]: e.target.value }))} />
                                    </div>
                                  </li>
                                );
                              })}
                            </ul>
                          </section>
                        )}

                        {(doseMajors.length > 0 || blockingMsgs.length > 0) && (
                          <section className="fin-group">
                            <h4>Must be acknowledged</h4>
                            <ul className="fin-list">
                              {doseMajors.length > 0 && (
                                <li className={`fin-item ${ixAcknowledged ? "is-done" : "is-stop"}`}>
                                  <span className="fin-item-icon"><Warning size={16} weight="fill" /></span>
                                  <div className="fin-item-body">
                                    <div className="fin-item-meta">
                                      <span className="badge">Dose check</span>
                                      <span className="badge muted">Over the maximum</span>
                                    </div>
                                    {doseMajors.map((f) => (
                                      <p key={f.product}>
                                        <b className="tone-medicine">{f.product}</b>: {f.detail}
                                      </p>
                                    ))}
                                  </div>
                                  <div className="fin-item-act">
                                    {ixAcknowledged ? (
                                      <button type="button" className="fin-ack" title="Undo"
                                              onClick={() => setIxAcknowledged(false)}>
                                        <Check size={13} weight="bold" /> Checked
                                      </button>
                                    ) : (
                                      <button type="button" className="btn danger small"
                                              onClick={() => setIxAcknowledged(true)}>
                                        I have checked this
                                      </button>
                                    )}
                                  </div>
                                </li>
                              )}
                              {blockingMsgs.map((m, i) => {
                                const done = m.id !== null && counter.acked.has(m.id);
                                return (
                                  <li key={m.id ?? `b${i}`} className={`fin-item ${done ? "is-done" : "is-stop"}`}>
                                    <span className="fin-item-icon"><Warning size={16} weight="fill" /></span>
                                    <div className="fin-item-body">
                                      <div className="fin-item-meta">
                                        <span className="badge">{m.source}</span>
                                        {m.category && <span className="badge muted">{m.category}</span>}
                                      </div>
                                      <p>{m.body}</p>
                                    </div>
                                    <div className="fin-item-act">
                                      {done ? (
                                        <span className="fin-ack" title="Recorded against the script, in your name, when it is dispensed"><Check size={13} weight="bold" /> Acknowledged</span>
                                      ) : (
                                        <button type="button" className="btn danger small"
                                                disabled={counter.busy === m.id}
                                                onClick={() => counter.acknowledge(m)}>
                                          {counter.busy === m.id ? "Recording…" : "I have checked this"}
                                        </button>
                                      )}
                                    </div>
                                  </li>
                                );
                              })}
                            </ul>
                          </section>
                        )}

                        {worthKnowing > 0 && (
                          <section className="fin-group">
                            <h4>Worth knowing</h4>
                            <ul className="fin-list">
                              {advisoryMsgs.map((m, i) => (
                                <li key={m.id ?? `a${i}`}
                                    className={`fin-item ${m.severity === "info" ? "is-info" : "is-warn"}`}>
                                  <span className="fin-item-icon">
                                    {m.severity === "info"
                                      ? <Info size={16} weight="fill" />
                                      : <Warning size={16} weight="fill" />}
                                  </span>
                                  <div className="fin-item-body">
                                    <div className="fin-item-meta">
                                      <span className="badge">{m.source}</span>
                                      {m.category && <span className="badge muted">{m.category}</span>}
                                    </div>
                                    <p>{m.body}</p>
                                  </div>
                                  <div className="fin-item-act"><span className="fin-item-note">Advisory</span></div>
                                </li>
                              ))}
                              {notCovered && (
                                <li className="fin-item is-warn">
                                  <span className="fin-item-icon"><Warning size={16} weight="fill" /></span>
                                  <div className="fin-item-body">
                                    <div className="fin-item-meta">
                                      <span className="badge">Scheme</span>
                                      <span className="badge muted">Not covered</span>
                                    </div>
                                    <p>
                                      {coverage!.blocked_count} line{coverage!.blocked_count === 1 ? " is" : "s are"} not
                                      covered by {coverage!.formulary}. Dispensing is allowed; the patient pays
                                      for {coverage!.blocked_count === 1 ? "it" : "them"} and the scheme will not.
                                    </p>
                                  </div>
                                  <div className="fin-item-act"><span className="fin-item-note">Advisory</span></div>
                                </li>
                              )}
                              {/* THE SCHEME CHECK THAT NEVER RAN.
                                  Nothing said and nothing shown is exactly
                                  what full cover looks like on this screen, so
                                  a formulary check that failed read as a clean
                                  one — on the last screen before the medicine
                                  leaves the shelf, which is the whole reason
                                  it runs here rather than at claim time. */}
                              {coverageUnknown && (
                                <li className="fin-item is-warn">
                                  <span className="fin-item-icon"><Warning size={16} weight="fill" /></span>
                                  <div className="fin-item-body">
                                    <div className="fin-item-meta">
                                      <span className="badge">Scheme</span>
                                      <span className="badge muted">Not checked</span>
                                    </div>
                                    <p data-said>
                                      What the scheme covers could not be read, so nothing here
                                      has been checked against their formulary. Dispensing is
                                      allowed; a line they do not cover will come back as a
                                      shortfall on the claim rather than being caught now.
                                    </p>
                                  </div>
                                  <div className="fin-item-act"><span className="fin-item-note">Advisory</span></div>
                                </li>
                              )}
                              {/* THE DOSE CHECK THAT NEVER RAN.
                                  The same fault, one floor up: the gate is on
                                  `doseScreen.major`, which is nought both when
                                  every dose is safe and when nothing was
                                  checked. A clinical check is the one thing on
                                  this screen that must not fail quietly. */}
                              {doseScreen.failed && (
                                <li className="fin-item is-warn">
                                  <span className="fin-item-icon"><Warning size={16} weight="fill" /></span>
                                  <div className="fin-item-body">
                                    <div className="fin-item-meta">
                                      <span className="badge">Doses</span>
                                      <span className="badge muted">Not checked</span>
                                    </div>
                                    <p data-said>
                                      The doses could not be checked against the maximums this
                                      system holds, so nothing here has been read as safe. Check
                                      the directions yourself before dispensing.
                                    </p>
                                  </div>
                                  <div className="fin-item-act"><span className="fin-item-note">Advisory</span></div>
                                </li>
                              )}
                              {needsAuth && (
                                <li className="fin-item is-warn">
                                  <span className="fin-item-icon"><Warning size={16} weight="fill" /></span>
                                  <div className="fin-item-body">
                                    <div className="fin-item-meta">
                                      <span className="badge">Scheme</span>
                                      <span className="badge muted">Authorisation</span>
                                    </div>
                                    <p data-said>
                                      One or more lines need an authorisation number from the scheme
                                      before the claim will be paid.
                                    </p>
                                  </div>
                                  <div className="fin-item-act"><span className="fin-item-note">Advisory</span></div>
                                </li>
                              )}
                            </ul>
                          </section>
                        )}
                      </div>
                    ) : (
                      <div className={`fin-grid${needsCompliance ? " is-three" : ""}`}>
                        <section className="finish-sec" id="finish-pay">
                          {/* NO "HOW IT IS PAID" CHOOSER.
                              Three buttons stood here — Send to till, Out for
                              delivery, Medical aid — and every one of them was
                              already known by the time anybody read them.

                              Delivery is ticked on the console, because the
                              dispenser knows that before the first medicine
                              goes on. A scheme is on the patient's record.
                              Everything else is the till, which is the
                              ordinary case and needs no button: the toast
                              after dispensing says where it went.

                              So what is left is the two panels that carry real
                              work — the card, and the driver — each appearing
                              because of a fact rather than because somebody
                              pressed a tab to reveal it.

                              The "An invoice waits at the till" panel went with
                              them. It restated the one thing that is now
                              simply true of every script, in a dialog that had
                              to be scrolled. */}
                          {/* AND THE CASH PATIENT, WHO SAW NOTHING AT ALL.
                              The note above explains why there is no "how it
                              is paid" chooser, and it is right: the till is
                              the ordinary case and a button saying so is a
                              button nobody needs to press. But the panel it
                              left behind renders only for a patient with a
                              scheme on their record, so a dispenser finishing
                              a cash script was shown no figure and no
                              destination - and the reasoning for that, "the
                              toast after dispensing says where it went", is
                              true a second too late. The patient is at the
                              counter asking what they owe.

                              So the same sentence the scheme path already
                              gets, for the patient who has no scheme. Still
                              not a chooser: it is one line stating what is
                              about to be true. */}
                          {!patient?.medical_aid_id && !quoting && items.length > 0 && (
                            <p className="fin-note" id="finish-cash">
                              <b>{money(dueNow)}</b> to pay at the till. The
                              label prints now and the bag can go; the cashier
                              bills it and gives the receipt.
                            </p>
                          )}
                          {/* HOW THEY SAID THEY WOULD PAY, WHICH IS NOT THE
                              SAME AS HOW THEY PAY.
                              The note above this panel explains why there is
                              no "how it is paid" chooser, and it still holds:
                              nothing here decides anything, routes anything or
                              takes any money. The sale goes to the till either
                              way and the till records what really happened.
                              This is the dispenser passing on a sentence the
                              patient said - "I'll put it on the card" - so the
                              cashier has the machine ready instead of finding
                              out when the bag arrives.
                              "Not said" stays a real answer and is the
                              default on a cash patient: most say nothing, and
                              a picker that insists would have the dispenser
                              guessing on their behalf.

                              A patient ON a scheme is the one case where the
                              answer is already known - the card is the reason
                              a claim is being raised at all - so that starts
                              on Medical aid. It is still a button, and moving
                              it sticks: a default is a starting point, not a
                              correction. */}
                          {/* NO HEADING, AND NO PANEL EITHER.
                              The buttons are Cash, Card, Mobile money -
                              nobody reads those and wonders what they are
                              being asked, so the row keeps its name for a
                              screen reader and nothing else. The sunk panel
                              that used to hold it was a box drawn around one
                              row of buttons: it took a border, a radius and
                              three sides of padding to say "these five things
                              go together", which the buttons being touching
                              already says. Worse, every form panel in this
                              dialog carried its own `overflow-y: auto` - so a
                              row that cannot be made shorter grew a scrollbar
                              of its own, directly above the one the panel
                              below it needed. The row is the control now,
                              full width, and the COLUMN is what scrolls. */}
                          {!quoting && items.length > 0 && (
                            <div className="seg fin-agreed fin-agreed-seg"
                                 role="radiogroup"
                                 aria-label="How the patient said they would pay">
                              {([["", "Not said"],
                                 ["cash", "Cash"],
                                 ["card", "Card"],
                                 ["mobile_money", "Mobile money"],
                                 ...(patient?.medical_aid_id
                                   ? [["medical_aid", "Medical aid"]] : []),
                                 /* ON ACCOUNT, where this patient has one.
                                    Offered on the same terms as Medical aid
                                    and for the same reason: it is a real way
                                    this bill gets settled, it is known here
                                    and nowhere earlier, and a button for a
                                    thing the patient does not have is a
                                    button that fails at the till. */
                                 ...(patientAccount || anyAccounts
                                   ? [["account", "On account"]] : [])] as
                                 [string, string][]).map(([key, label]) => (
                                <button key={key || "none"} type="button" role="radio"
                                        aria-checked={agreedPay === key}
                                        className={agreedPay === key ? "on" : ""}
                                        onClick={() => {
                                          setAgreedTouched(true);
                                          setAgreedPay(key);
                                        }}>
                                  {label}
                                  {/* ON THE ONE CHOICE IT BEARS ON. Choosing
                                      Medical aid is choosing to claim, and
                                      whether the funder has already said this
                                      membership is in force is the single
                                      fact that decides whether that choice
                                      will hold. The colour is the message;
                                      the sentence is on the hover. */}
                                  {key === "medical_aid" && (
                                    <StandingDot asked={asked} />
                                  )}
                                </button>
                              ))}
                            </div>
                          )}
                          {/* A LOOKUP THAT COULD NOT RUN IS NOT AN ANSWER.
                              `accountUnknown` was being set and shown
                              nowhere, so a counter whose account lookup
                              failed saw exactly what a counter with no
                              account sees: no "On account" button and
                              nothing else. That sends a hospital's patient
                              to pay cash for a bill their employer settles,
                              and nobody finds out until the hospital
                              queries a month of them. It says so now. */}
                          {!quoting && items.length > 0 && accountUnknown && (
                            <p data-said className="hint is-warn">
                              Whether {patient?.first_name || "this patient"} is
                              billed to an account could not be checked just
                              now, so On account is not offered. If you know
                              they are on one, the till can still put this
                              bill on it.
                            </p>
                          )}
                          {/* WHO IS BEING BILLED, named rather than assumed.
                              The account follows the patient where they hold
                              one, and is searched for where they do not -
                              which is the hospital case, and the only case
                              there actually is on today's data: 99 accounts
                              at Care Xpress, none of them a person. Without
                              this panel "On account" would be a button with
                              nowhere to send the money. */}
                          {/* No modifier class on the panel below:
                              `.fin-aid` beside it already styles nothing, and
                              a class that styles nothing is what
                              qa/dead-classes.py reports. `.fin-panel.is-form`
                              is the rule that does the work. */}
                          {agreedPay === "account" && (
                            <div className="fin-panel is-form"
                                 id="finish-account">
                              {billTo ? (
                                <>
                                  <div className="product-pick is-current">
                                    <span>
                                      <b>{billTo.name}</b>{" "}
                                      <span className="muted small">
                                        {billTo.account_number}
                                      </span>
                                    </span>
                                    <span className="muted small">
                                      {billTo.balance > 0.005
                                        ? `${money(billTo.balance)} outstanding`
                                        : "nothing outstanding"}
                                    </span>
                                  </div>
                                  {/* A FACT, NOT A REFUSAL. The limit warns
                                      and never stops a counter - see the
                                      accounts screen, which says so where
                                      the limit is typed. */}
                                  {billTo.over_limit && (
                                    <p data-said className="hint is-warn">
                                      {billTo.name} is past its credit limit.
                                      The bill will still go on, and somebody
                                      should know.
                                    </p>
                                  )}
                                  {patientAccount
                                   && billTo.id !== patientAccount.id && (
                                    <p data-said className="hint is-warn">
                                      This is not {patient?.first_name
                                        || "the patient"}'s own account.
                                      Theirs is {patientAccount.name}.
                                    </p>
                                  )}
                                  <button type="button" className="btn ghost small"
                                          onClick={() => { setBillTo(null);
                                                           acctSearch.clear(); }}>
                                    Bill a different account
                                  </button>
                                </>
                              ) : (
                                <div className="field">
                                  <label htmlFor="fin-acct">
                                    Which account pays for this
                                  </label>
                                  <input id="fin-acct" value={acctSearch.q}
                                         autoComplete="off"
                                         placeholder="hospital, company or person"
                                         onChange={(e) => acctSearch.setQ(e.target.value)} />
                                  {/* A LOOKUP THAT COULD NOT RUN IS NOT AN
                                      EMPTY ANSWER, and a counter who reads
                                      the first when the second is true takes
                                      cash from somebody who is billed. */}
                                  {acctSearch.failed && (
                                    <p data-said className="hint is-warn">
                                      The accounts could not be searched just
                                      now, so this is not an answer about
                                      anybody. The till can still put this
                                      bill on an account.
                                    </p>
                                  )}
                                  {acctSearch.hits.filter((a) => a.usable).map((a) => (
                                    <button type="button" key={a.id}
                                            className="product-pick"
                                            onClick={() => { setBillTo(a);
                                                             acctSearch.clear(); }}>
                                      <span>{a.name}</span>
                                      <span className="muted small">
                                        {a.account_number}
                                        {a.balance > 0.005
                                          ? ` · ${money(a.balance)} owing` : ""}
                                      </span>
                                    </button>
                                  ))}
                                  {acctSearch.q.trim().length >= 2
                                   && !acctSearch.failed
                                   && acctSearch.hits.filter((a) => a.usable).length === 0 && (
                                    <p data-said className="hint">
                                      No open account matches that. An account
                                      is opened on the Credit accounts screen,
                                      not here.
                                    </p>
                                  )}
                                </div>
                              )}
                            </div>
                          )}
                          {/* THE SCHEME PANEL BELONGS TO THE SCHEME ANSWER.
                              It appeared whenever the patient had a card, so
                              a member paying cash today was still shown a
                              membership number, a claim timing and a list of
                              NAPPI codes for a claim nobody was raising -
                              three fields of work attached to a decision that
                              had already been made differently one control
                              above.
                              It follows the picker now. Choose Medical aid
                              and the claim's own questions appear; choose
                              anything else and they are not asked, because
                              they have no answer. */}
                          {!!patient?.medical_aid_id && agreedPay === "medical_aid" && (
                            <div className="fin-panel is-form fin-aid" id="finish-aid">
                              <div className="fin-aid-card">
                                <div className="field">
                                  <label htmlFor="aid-scheme">Scheme</label>
                                  <Select
                                    id="aid-scheme" ariaLabel="Scheme"
                                    value={String(aidScheme)}
                                    onChange={(v) => { setAidTouched(true);
                                      setAidScheme(v === "" ? "" : Number(v)); }}
                                    options={[
                                      { value: "", label: schemes.length ? "Choose the scheme…" : "Loading schemes…" },
                                      // Societies, not funder rows: same
                                      // reason as the patient modal.
                                      ...societyOptions(schemes, aidScheme),
                                    ]}
                                  />
                                </div>
                                <div className="field">
                                  <label htmlFor="aid-member">Member no.</label>
                                  <input id="aid-member" value={aidMember} maxLength={40}
                                         placeholder="From the card"
                                         onChange={(e) => { setAidTouched(true);
                                           setAidMember(e.target.value); }} />
                                </div>
                                <div className="field">
                                  <label htmlFor="aid-dep">Dep.</label>
                                  <input id="aid-dep" value={aidDep} maxLength={10} placeholder="00"
                                         onFocus={takesOver}
                                         title="Dependant code. 00 for the principal member"
                                         onChange={(e) => { setAidTouched(true);
                                           setAidDep(e.target.value); }} />
                                </div>
                              </div>
                              {/* AND THE CODE ASKED OF THE FUNDER RATHER THAN
                                  GUESSED AT THE COUNTER.
                                  The same control as the patient modal, on
                                  the same three fields. The patient's name
                                  comes off the record here rather than off a
                                  form being typed, which is the only
                                  difference: the question put to the funder
                                  and the answer are identical. Taking its
                                  answer ends the claim event, because a
                                  print matched under the old code is not
                                  evidence about the new one. */}
                              <div className="fin-aid-row">
                                <WhichDependant
                                  // So the dispensary says which fund
                                  // answered, not only the row that was
                                  // picked. It was wired into the patient
                                  // form and nowhere else, which is the
                                  // one screen a dispenser does not use
                                  // when a patient already exists.
                                  aidName={schemes.find(
                                    (m) => String(m.id) === String(aidScheme)
                                  )?.name || ""}
                                  schemeId={aidScheme}
                                  memberNumber={aidMember}
                                  dependentCode={aidDep}
                                  firstName={patient?.first_name || ""}
                                  lastName={patient?.last_name || ""}
                                  onPick={(code) => {
                                    setAidTouched(true);
                                    setAidDep(code);
                                    theClaimEventIsOver();
                                  }} />
                              </div>
                              <div className="fin-aid-row">
                              {/* Three, because not claiming is a decision about
                                  the claim and used to be expressed by choosing
                                  a different way of PAYING. A member who has
                                  left the card at home is not a cash patient;
                                  they are a member whose claim is not going
                                  today. */}
                              <div className="seg fin-aid-when" role="radiogroup" aria-label="What happens to the claim">
                                {/* The consequence on the control, because
                                    "Not this time" names what will NOT happen
                                    and a dispenser standing in front of a
                                    patient needs to know what WILL. Asked for
                                    as "bring back the cash option": the cash
                                    path was here all along under a name that
                                    never says the word. */}
                                {/* FOUR NOW. "Manual" is not a fourth way of
                                    sending a claim - it is the one option
                                    here that sends nothing, because the
                                    funder answered it on their own platform
                                    before anybody opened this dialog. It
                                    carries its own colour for that reason
                                    rather than for emphasis: the other three
                                    are decisions about a claim that has not
                                    happened yet, and this one is a record of
                                    one that has. */}
                                {([["now", "Claim now", "The scheme is billed now"],
                                   ["hold", "Hold the claim", "Dispense now, claim later"],
                                   ["none", "Not this time",
                                    "No claim. The patient pays at the till"],
                                   ["manual", "Manual",
                                    "Already claimed on the funder's own "
                                    + "platform. Record what they paid"]] as const)
                                  .map(([key, label, does]) => (
                                  <button key={key} type="button" role="radio"
                                          aria-checked={aidWhen === key}
                                          title={does}
                                          className={`${aidWhen === key ? "on" : ""}`
                                                     + (key === "manual" ? " is-manual" : "")}
                                          onClick={() => setAidWhen(key)}>
                                    {label}
                                  </button>
                                ))}
                              </div>
                              {aidWhen === "hold" && (
                                <input id="aid-hold-reason" className="fin-aid-reason" value={aidHoldReason}
                                       maxLength={200}
                                       placeholder="Why. Scheme offline, authorisation pending, card not here…"
                                       aria-label="Why the claim is held"
                                       onChange={(e) => setAidHoldReason(e.target.value)} />
                              )}
                              {/* THE CLAIM NUMBER, ON THE ROW THE NOTE
                                  USED TO HAVE. It shared that row with a
                                  sentence explaining why the field was
                                  worth filling in, and the sentence took
                                  the width the label and the box wanted -
                                  so the one control on the row was the
                                  narrowest thing on it.

                                  The reason this panel also asked for is
                                  gone with it. A manual claim already
                                  records who recorded it and when; "why it
                                  was done by hand" is a sentence nobody
                                  reads back and one more field between a
                                  dispenser and a patient. */}
                              </div>
                              {manualClaim && (
                                <div className="fin-manual-ref">
                                  <label htmlFor="aid-manual-ref">
                                    {schemeName || "Funder"} claim no.
                                  </label>
                                  <input id="aid-manual-ref" value={manualRef}
                                         maxLength={40}
                                         placeholder="Off their screen"
                                         onChange={(e) => setManualRef(e.target.value)} />
                                </div>
                              )}
                              {/* What the funder will actually be sent.
                                  The claim is adjudicated on the code, not the
                                  name: a line with none is rejected, and the
                                  pharmacy learns that weeks later in a
                                  remittance. This is the last moment anybody
                                  can do anything about it, so it is said here
                                  rather than discovered there. It does not
                                  block. A pharmacy may well claim anyway and
                                  chase the code afterwards. */}
                              {claiming && aidScheme !== "" && items.length > 0 && (
                                <div className={"fin-panel fin-codes"
                                                + (manualClaim ? " is-manual" : "")}>
                                  <h4>
                                    {manualClaim
                                      ? `What ${billedName} paid`
                                      : `What ${billedName} will be billed`}
                                    {/* AND WHOSE CARD IT IS, where that is a
                                        different name. The claim is routed to
                                        the fund the funder named for this
                                        membership; the aid row is the
                                        pharmacy's record of the patient. When
                                        they differ, showing only one of them
                                        is what made a paid USD claim read as
                                        a ZWG one. */}
                                    {fundDiffers && (
                                      <span className="fin-on-card">
                                        on their {schemeName} card
                                      </span>
                                    )}
                                    {manualClaim && (() => {
                                      // HOW MANY NOBODY HAS LOOKED AT. The
                                      // heading is where somebody checks
                                      // their own work before pressing
                                      // Record, so the one count on this
                                      // screen belongs here.
                                      //
                                      // STILL AS PRICED, NOT STILL EMPTY.
                                      // The boxes open filled, so "no amount
                                      // yet" would never fire and the one
                                      // check on this screen would have gone
                                      // quiet. What is worth flagging is the
                                      // same thing it always was: how many
                                      // lines nobody has actually looked at.
                                      const blank = items.filter(
                                        (i) => !i.no_claim
                                          && paidByLine[i.product.id] === undefined
                                      ).length;
                                      return blank ? (
                                        <span className="badge warn">
                                          {blank} still at the asking price
                                        </span>
                                      ) : null;
                                    })()}
                                    {!manualClaim && (() => {
                                      // ONLY THE LINES ACTUALLY GOING. A line
                                      // the dispenser has taken off the aid is
                                      // paid at the till, so the scheme never
                                      // sees it and a missing code on it is
                                      // not a problem to warn anybody about.
                                      const short = items.filter(
                                        (i) => !i.no_claim && cannotIdentify(i)).length;
                                      return short ? (
                                        <span className="badge warn">
                                          {short} line{short === 1 ? "" : "s"} it cannot identify
                                        </span>
                                      ) : null;
                                    })()}
                                  </h4>
                                  {/* WHICH COLUMN IS WHICH, SAID ONCE.
                                      Two bare number boxes side by side are
                                      two unlabelled figures, and these two
                                      are not even in the same currency - so
                                      the right-hand head names the funder's
                                      money where it differs from the till's.
                                      Above the list, not on every row: the
                                      columns do not move, and a caption per
                                      line is what eats a narrow dialog. */}
                                  {manualClaim && (
                                    <div className="fin-code-heads" aria-hidden="true">
                                      <span />
                                      <span>Medicine</span>
                                      <span />
                                      <span>Price{fundMoney.base ? ` (${fundMoney.base})` : ""}</span>
                                      <span>
                                        {/* THE CLAIM'S MONEY IS NAMED
                                            WHETHER OR NOT IT DIFFERS FROM
                                            THE TILL'S, and that is the
                                            change. It read "They paid" bare
                                            whenever the two agreed - which
                                            is exactly the case that became
                                            dangerous when a claim began
                                            asking the funder which fund the
                                            member is on. A First Mutual
                                            member whose row here says ZWG
                                            is answered on their US DOLLAR
                                            fund, so the claim is in USD and
                                            the till is in USD and the head
                                            said nothing - while the figure
                                            on the funder's screen was ZiG.
                                            Four claims were refused at a
                                            counter before anybody could see
                                            why. */}
                                        They paid{typedMoney
                                                   ? ` (${typedMoney})` : ""}
                                      </span>
                                    </div>
                                  )}
                                  <ul className="fin-code-list">
                                    {items.map((i, at) => (
                                      <Fragment key={i.product.id}>
                                      <li className={[
                                        i.no_claim ? "is-off" : "",
                                        /* NO CODE CELL AT ALL on a line billed
                                           as its ingredients, so the medicine
                                           takes the room. The manual path has
                                           always rendered null here; this one
                                           kept an empty cell to hold the
                                           column, and an empty cell is what
                                           you see - a gap the width of a code
                                           box with nothing in it, on the one
                                           row whose point is that it has no
                                           code. The row drops to three
                                           columns and the name starts where
                                           the box used to. */
                                        (i.components?.length ?? 0) > 0
                                          ? "is-viaparts" : "",
                                      ].filter(Boolean).join(" ") || undefined}>
                                        {/* ON THE AID OR NOT, DECIDED HERE.
                                            This list is already every line of
                                            the script with what the scheme is
                                            being told about it, so it is where
                                            somebody deciding a line should not
                                            go to the scheme is looking. It was
                                            behind a disclosure on the bill's
                                            "On the aid" figure, which is a tap
                                            and a guess for a list of two. */}
                                        <label className="fin-code-pick">
                                          <input
                                            type="checkbox" checked={!i.no_claim}
                                            aria-label={`Bill ${i.product.name} to ${schemeName}`}
                                            onChange={(e) =>
                                              setLineOnAid(at, e.target.checked)} />
                                        </label>
                                        {/* THE CODE FIELD, ON THE PATH THAT
                                            SENDS A CLAIM. A claim is
                                            adjudicated on the code, so this
                                            is where it is typed and learned.

                                            A claim recorded BY HAND has
                                            already been adjudicated
                                            somewhere else, so nothing here
                                            is going to a funder and the code
                                            has nothing to decide. It is not
                                            lost for that - it is a learned
                                            product-to-scheme mapping and it
                                            is what the claim copy carries -
                                            so on that path it moves to a
                                            chip beside the medicine, still
                                            on the record, just not taking an
                                            input. The two money boxes take
                                            the room it gives up. */}
                                        {manualClaim ? null
                                         : (i.components?.length ?? 0) > 0 ? (
                                          /* ITS OWN CODE IS NOT GOING
                                             ANYWHERE. This line is billed as
                                             the ingredients listed under it,
                                             so a code typed here would be
                                             learned, stored, and never sent -
                                             and the box being empty is the
                                             ORDINARY state for a combination
                                             the funder has no code for, which
                                             is the reason it is being split.
                                             An input inviting a dispenser to
                                             fix something that is not broken
                                             is worse than no input.

                                             EMPTY, NOT "as below". The words
                                             were there to explain the gap and
                                             they were explaining it to
                                             somebody already looking at the
                                             ingredients directly underneath -
                                             a caption on the thing it is
                                             captioning. The cell stays so the
                                             medicine beside it keeps the
                                             column every other row puts it
                                             in; take the cell away as well
                                             and the name slides left on this
                                             row alone. */
                                          null
                                        ) : (
                                        <SchemeCodeField
                                          compact
                                          // The cursor starts on the first
                                          // line with nothing in it, and
                                          // Enter walks to the next. Where
                                          // every line already has a code,
                                          // nothing is focused at all: this
                                          // dialog's job is then to be read
                                          // and confirmed, not typed into.
                                          autoFocus={at === items.findIndex(
                                            (x) => !x.no_claim
                                                   && !(x.components?.length)
                                                   && !(schemeCodes[x.product.id]?.code
                                                        || "").trim())}
                                          medicalAidId={Number(aidScheme)}
                                          scheme={schemeName}
                                          productId={i.product.id}
                                          productName={i.product.name}
                                          known={schemeCodes[i.product.id]}
                                          onSaved={reloadSchemeCodes}
                                        />
                                        )}
                                        <span className="fin-code-name">
                                          <span className="tone-medicine">{i.product.name}</span>{" "}{i.product.strength}
                                          {/* The code, where the amount has
                                              taken its field. Still on the
                                              claim, still learned, just not
                                              the thing being typed. */}
                                          {manualClaim && !i.no_claim && (
                                            <small className="fin-code-chip">
                                              {" "}{(schemeCodes[i.product.id]?.code || "").trim()
                                                    || "no code on file"}
                                            </small>
                                          )}
                                          {/* WHERE IT IS GOING INSTEAD. An
                                              unticked line dimmed on a list
                                              headed "what the scheme will be
                                              billed" says only that it is not
                                              on the claim, and the next
                                              question at a counter is always
                                              who pays for it. */}
                                          {i.no_claim && (
                                            <small> · at the till</small>
                                          )}
                                        </span>
                                        <span className="fin-code-qty">×{i.quantity}</span>
                                        {/* TWO FIGURES, BECAUSE THERE ARE TWO.
                                            What the line is worth, and what
                                            the funder actually allowed on it.
                                            This row carried only the second,
                                            and the first was in the markup
                                            under `display: none` - so a
                                            dispenser typing what a funder paid
                                            had nothing on screen to type it
                                            against, and had to hold the asking
                                            price in their head from the
                                            previous panel.

                                            BOTH TAKE TYPING. The price because
                                            a funder's answer regularly settles
                                            what the line is worth, and the
                                            allowed amount because that is the
                                            fact being recorded. */}
                                        {manualClaim ? (
                                          <>
                                            <input
                                              className="fin-money-in fin-money-ask"
                                              type="text" inputMode="decimal"
                                              disabled={i.no_claim}
                                              value={askingByLine[i.product.id]
                                                     ?? (lineEach(i) * (i.quantity || 0)).toFixed(2)}
                                              aria-label={`What ${i.product.name} is priced at`}
                                              onChange={(e) => {
                                                const said = e.target.value;
                                                if (said && !/^\d*\.?\d{0,2}$/.test(said)) return;
                                                setAskingByLine((was) => ({
                                                  ...was, [i.product.id]: said }));
                                                // AND ONTO THE LINE, so the
                                                // bill, the shortfall and the
                                                // sale all move with it. The
                                                // line holds a PER UNIT
                                                // price; this box holds the
                                                // line's total.
                                                const n = Number(said);
                                                if (said.trim() === "" || Number.isNaN(n)) return;
                                                const each = (i.quantity || 0)
                                                  ? n / (i.quantity || 1) : n;
                                                setItems((was) => was.map(
                                                  (x, k) => (k === at ? { ...x, price: each } : x)));
                                              }}
                                            />
                                            <input
                                              className="fin-money-in fin-paid-amount"
                                              type="text" inputMode="decimal"
                                              disabled={i.no_claim}
                                              /* FILLED WITH THE ASKING
                                                 PRICE, in the funder's money.
                                                 Asked for: the commonest
                                                 answer by far is that the
                                                 funder allowed what was
                                                 asked, and a dispenser who
                                                 had to retype it on every
                                                 line was doing the system's
                                                 arithmetic for it. */
                                              value={paidByLine[i.product.id]
                                                     ?? askingInTheirMoney(i)}
                                              aria-label={`What ${schemeName} paid for `
                                                          + `${i.product.name}, in `
                                                          + `${fundMoney.code || "their currency"}`}
                                              /* THE CURSOR STARTS ON THE FIRST
                                                 LINE NOBODY HAS TOUCHED, which
                                                 is still a real question even
                                                 though every box now shows a
                                                 figure: the placeholder is the
                                                 asking price, not an answer. */
                                              autoFocus={at === items.findIndex(
                                                (x) => !x.no_claim
                                                  && !(paidByLine[x.product.id] || "").trim())}
                                              onChange={(e) => {
                                                const said = e.target.value;
                                                // Digits and one point only. A
                                                // word here is a figure nobody
                                                // can see is missing.
                                                if (said && !/^\d*\.?\d{0,2}$/.test(said)) return;
                                                setPaidByLine((was) => ({
                                                  ...was, [i.product.id]: said }));
                                              }}
                                            />
                                          </>
                                        ) : (
                                          <span className="fin-code-money">
                                            {money(lineEach(i) * (i.quantity || 0))}
                                          </span>
                                        )}
                                      </li>
                                      {/* WHAT THIS LINE IS ACTUALLY BEING
                                          SENT AS, under the line it stands
                                          for, behind the same quiet rule the
                                          console uses. The dispenser set
                                          these up at the table; this is where
                                          the thing that MATTERS about them
                                          gets typed, because a claim is
                                          adjudicated on the code and these
                                          are the codes that will go.

                                          Drawn only when the line is going to
                                          the aid: an unticked line is not
                                          being billed as anything, and
                                          offering its ingredients a code
                                          field would be asking for work that
                                          reaches nobody. */}
                                      {!i.no_claim && (i.components?.length ?? 0) > 0 && (
                                        <li className="fin-code-parts">
                                          <span className="fin-parts-say">
                                            Sent to {schemeName} as
                                          </span>
                                          <ul>
                                            {i.components!.map((c) => (
                                              <li key={c.product_id}>
                                                {manualClaim ? (
                                                  <small className="fin-code-chip">
                                                    {(schemeCodes[c.product_id]?.code || "").trim()
                                                     || "no code on file"}
                                                  </small>
                                                ) : (
                                                  <SchemeCodeField
                                                    compact
                                                    medicalAidId={Number(aidScheme)}
                                                    scheme={schemeName}
                                                    productId={c.product_id}
                                                    productName={c.name}
                                                    known={schemeCodes[c.product_id]}
                                                    onSaved={reloadSchemeCodes}
                                                  />
                                                )}
                                                <span className="fin-parts-name tone-medicine">
                                                  {c.name}
                                                </span>
                                                <span className="fin-parts-qty">
                                                  ×{c.quantity || i.quantity}
                                                </span>
                                              </li>
                                            ))}
                                          </ul>
                                        </li>
                                      )}
                                      </Fragment>
                                    ))}
                                  </ul>
                                </div>
                              )}
                              {/* WHO THE CLAIM SAYS IT WAS FOR.
                                  Health 263 take a claim three ways: a print
                                  on it, their documented bypass, or a
                                  verification they already hold from the last
                                  day or two. Everything under this screen was
                                  ready for the first - the agent captures, the
                                  gateway gates the quality, the claim sends
                                  FPI, the trail redacts the template - and
                                  there was no way for a person to take one, so
                                  every claim went out on the bypass and a
                                  funder that does not accept one refused it.
                                  Shown for the schemes that ask, because a
                                  dispensary serving one of them has a reader
                                  on the counter and a sentence to say to the
                                  patient; for every other scheme this is a
                                  control nobody needs.

                                  ONE STATE, ONE COLOUR. Green said "done" for
                                  all three answers below, so "the scheme has
                                  no fund code and nothing was checked" was
                                  printed in the colour of a match. */}
                              {/* WHAT THE CLAIM IS GOING TO CARRY, WHERE IT IS
                                  NOT A PRINT. Their §6.3 lets a claim travel
                                  with no biometric object in three cases - no
                                  readable prints on record, a child under
                                  their age bar, or a verification inside the
                                  linking
                                  window - and a fourth, the stated bypass,
                                  where the member is not enrolled with them.

                                  None of those gains a control. The counter
                                  cannot change any of them, so what it gets is
                                  the sentence: this is what will happen, and
                                  this is why. The print row below appears only
                                  where a print is actually wanted. */}
                              {/* ONE LINE UNTIL IT IS ASKED FOR. Three
                                  sentences about a print nobody can do
                                  anything about were taking four lines at
                                  the top of the dialog, above the controls
                                  the dispenser came here to use. Clipped to
                                  the line, pressed to open: the first clause
                                  says which of their cases this is, and the
                                  rest is there for whoever is chasing it.
                                  The icon stays on the first line either
                                  way, so the row's left edge does not move
                                  when it opens. */}
                              {/* AND `enrol`, WHICH IS THE ONE WITH SOMETHING
                                  TO DO. The other two are told so the
                                  dispenser knows why no print was asked for;
                                  this one says the funder will not take a
                                  claim without one and the member has none
                                  enrolled, so the reader is used to enrol
                                  them. Left out of this list it rendered
                                  nothing at all, which is the one outcome
                                  that strands somebody at the counter. */}
                              {claiming && signing
                               && (signing.mode === "link"
                                   || signing.mode === "bypass"
                                   || signing.mode === "enrol"
                                   // AND `phone`, FOR THE SAME REASON `enrol`
                                   // had to be added to this list: a mode
                                   // left out of it renders nothing at all,
                                   // which strands somebody at the counter
                                   // with no sentence and no print asked for.
                                   || signing.mode === "phone") && (
                                <div className="fin-verify is-unchecked">
                                  <button type="button"
                                          className={`fin-verify-said fin-verify-more${
                                            whyWhole ? " is-open" : ""}`}
                                          aria-expanded={whyWhole}
                                          title={whyWhole
                                            ? "Show less"
                                            : signing.why}
                                          onClick={() => setWhyWhole((on) => !on)}>
                                    <ShieldCheck size={13} weight="fill" />
                                    <span>{signing.why}</span>
                                  </button>
                                  {/* AND THE ONE OF THE THREE WITH SOMETHING
                                      TO DO ABOUT IT. `link` and `bypass` are
                                      told so the dispenser knows why no print
                                      was asked for, and neither can be
                                      changed from this counter. `enrol` can:
                                      their section 4 addresses the enrolment
                                      to the provider, with the provider's own
                                      ahfozNumber, and the reader is on this
                                      till. Without this button the sentence
                                      said what was wrong and left the person
                                      reading it with nowhere to go.

                                      ON THE ENROLMENT RATHER THAN ON THE
                                      MODE, because `bypass` invites the same
                                      action: its sentence ends "the member
                                      can be enrolled with them so that later
                                      claims carry a print", and a funder who
                                      allows a bypass today is one refusal
                                      away from not allowing it. Both modes
                                      arise from the same fact of theirs -
                                      this beneficiary is not in their
                                      vault - so the button follows the fact. */}
                                  {/* EXCEPT FOR A CHILD, WHO HAS NOTHING TO
                                      ENROL. "enrolment i for patients with
                                      availbale medical aid but no
                                      fingerprint, and babies below 7 cant do
                                      fingerprints".

                                      A beneficiary under the funder's age bar
                                      is NOT_ENROLLED in their vault and always
                                      will be, so the flag above is true of
                                      them for ever and the button sat on the
                                      dialog inviting a dispenser to take a
                                      seven-month-old's fingerprint. The mode
                                      already knows - see `biometric_mode`,
                                      which returns `child` beside it. */}
                                  {signing.enrolment === "NOT_ENROLLED"
                                   && !signing.child && (
                                    <button type="button"
                                            className="btn small secondary"
                                            onClick={() => setEnrolling(true)}>
                                      Enrol Member
                                    </button>
                                  )}
                                  {/* THE COLLECTING-MEMBER SCAN IS GONE,
                                      AND IT WAS NOT A SMALL LOSS - IT WAS A
                                      FAULT.

                                      "for the who is collection modal, is it
                                      really necessary, becuase in NH263
                                      platform they dont even have it".

                                      It is not, and worse than that. Their
                                      vault is keyed on the membership number
                                      AND the dependant code, and NH263 match
                                      whatever print arrives against the
                                      beneficiary THE CLAIM NAMES. So a
                                      sibling's print, matched perfectly under
                                      the sibling's own suffix, still arrives
                                      on the patient's claim as the patient's
                                      signature - and is refused 123, "No
                                      match found for biometric". On a child
                                      under their age bar it was worse again:
                                      the claim needed no print at all and the
                                      print turned an allowed claim into a
                                      refused one. CLM261100336 and
                                      CLM261100334, 30 November 2026.

                                      The scan that remains is the one in the
                                      row below: whoever is at the counter puts
                                      a finger on the reader, it is matched
                                      against the beneficiary the claim is for,
                                      and "Going without a print" is beside it
                                      where the funder takes one. Which is what
                                      their own platform does. */}
                                </div>
                              )}
                              {needsPrint && (
                                <div className={`fin-verify${
                                  // STILL WANTED, AND SAID IN THE COLOUR OF
                                  // A THING OUTSTANDING. This was plain ink,
                                  // so a second and much longer warning was
                                  // added underneath to carry the weight -
                                  // two triangles about one fact, and the
                                  // second is the one a counter stops
                                  // reading. The colour does that work now
                                  // and the second sentence is gone.
                                  // `noPrint` is excluded: going without one
                                  // is a decision somebody has made, and
                                  // already has its own line.
                                  !print ? (noPrint ? "" : " is-wanted")
                                    : printCheck?.state === "not_matched"
                                      ? " is-refused"
                                      : printCheck?.state === "unavailable"
                                        ? " is-unchecked"
                                        : printCheck?.state === "asking" ? ""
                                          : " is-done"}`}>
                                  <span className="fin-verify-said"
                                        title={printCheck?.said || undefined}>
                                    {/* THE FUNDER'S ANSWER REPLACES OURS.
                                        "Print taken" is this till reporting on
                                        itself; "First Mutual matched it" is
                                        the thing the claim actually turns on,
                                        and it arrives a second later. Until it
                                        does, the row says what is happening -
                                        a quiet second with nothing on the
                                        screen is a second a dispenser spends
                                        wondering whether to press the button
                                        again. */}
                                    {print && printCheck ? (
                                      <>
                                        {/* No icon while it is being asked:
                                            a warning triangle for a second,
                                            then a tick, reads as something
                                            having gone wrong and righted
                                            itself. */}
                                        {printCheck.state === "asking" ? null
                                          : printCheck.state === "matched"
                                            ? <Check size={13} weight="bold" />
                                            : <Warning size={13} weight="fill" />}
                                        {/* SHORT, because this is read over a
                                            counter with somebody waiting. The
                                            funder's own reason can run to
                                            three sentences - "no NH263 fund
                                            code on it, so there is no fund to
                                            claim from, and nothing in their
                                            register resembles the name" - and
                                            that belongs on the hover, not in
                                            front of a patient. The one it is
                                            worth stopping for, the funder
                                            saying no, is the one that stays
                                            in full. */}
                                        <span>
                                          {printCheck.state === "asking"
                                            ? `Asking ${schemeName}…`
                                            : printCheck.state === "matched"
                                              ? `${schemeName} matched this print`
                                                + (printCheck.match_score != null
                                                  ? `, ${Math.round(
                                                      printCheck.match_score * 100)}%`
                                                  : "")
                                                + "."
                                              : printCheck.state === "not_matched"
                                                /* THEIR REFUSAL IS THREE
                                                   SENTENCES AND IT STAYS -
                                                   it is the one answer worth
                                                   stopping for - but it
                                                   stands on its line and
                                                   opens when it is pressed,
                                                   rather than wrapping the
                                                   dialog in front of a
                                                   patient. */
                                                ? (
                                                  <button type="button"
                                                          className={`fin-said-more${
                                                            printWhole ? " is-open" : ""}`}
                                                          aria-expanded={printWhole}
                                                          title={printWhole
                                                            ? "Show less"
                                                            : printCheck.said}
                                                          onClick={() =>
                                                            setPrintWhole((on) => !on)}>
                                                    {printCheck.said}
                                                  </button>
                                                )
                                                : <>
                                                    {whyUnchecked(
                                                      printCheck.where || "",
                                                      schemeName)}
                                                    {/* THE SAME REASON, TWICE, ON ONE SCREEN.
                                                        When the fingerprint and the claim stopped
                                                        for the same reason - which is the usual
                                                        case, because routing decides both - this
                                                        row and the bill's warning printed the
                                                        identical sixty words, with a patient
                                                        waiting. The bill keeps the explanation;
                                                        this row says what became of the print, on
                                                        the one line it has room for. Where the two
                                                        reasons DIFFER the row still carries its
                                                        own, because then it is the only place it
                                                        appears - but it hangs off the question
                                                        mark rather than wrapping the dialog. */}
                                                    {" The print goes on the claim."}
                                                    {printCheck.said
                                                     && printCheck.said !== split?.routing_said && (
                                                      <button type="button" className="fin-why-more"
                                                              data-tip={printCheck.said}
                                                              aria-label={printCheck.said}>
                                                        <Info size={12} weight="fill" />
                                                      </button>
                                                    )}
                                                  </>}
                                        </span>
                                      </>
                                    ) : print ? (
                                      <>
                                        <Check size={13} weight="bold" />
                                        <span>
                                          Print taken
                                          {print.quality
                                            ? `, ${print.quality}% quality`
                                            : ""}. It goes with the claim and
                                          is kept nowhere.
                                        </span>
                                      </>
                                    ) : noPrint ? (
                                      <>
                                        <Warning size={13} weight="fill" />
                                        <span>
                                          No print. The claim travels on
                                          {" "}{schemeName}&rsquo;s own bypass,
                                          which they may check.
                                        </span>
                                      </>
                                    ) : (
                                      <>
                                        <Warning size={13} weight="fill" />
                                        <span>
                                          {schemeName} verifies members by
                                          fingerprint.
                                        </span>
                                      </>
                                    )}
                                  </span>
                                  <button type="button" className="btn small secondary"
                                          onClick={() => setTakingPrint(true)}>
                                    {print ? "Take it again" : "Take the print"}
                                  </button>
                                  {/* AND THE OTHER ANSWER, IN THE DIALOG.
                                      `blockedBecause` has told the dispenser
                                      to "take the print, or say it is going
                                      without one" since the gate was written,
                                      and the only way to say so was to open
                                      the READER and press skip inside it. Two
                                      presses and a sensor overlay to say the
                                      sensor is not going to be used.

                                      ONLY WHERE THE FUNDER WOULD TAKE IT.
                                      That skip was offered on every scheme
                                      that asks for a print, including the two
                                      that refuse an override outright, under
                                      the words "which they may check". For
                                      FMH Gold (USD) and First Mutual Health
                                      (ZWG) it is not a check, it is code 143
                                      - "Biometric overrides not allowed" -
                                      and by then the medicine has gone. So
                                      the control appears on the 74 funds that
                                      accept one and this pharmacy is enabled
                                      for, and on the other two the row says
                                      what will happen instead. */}
                                  {!print && !noPrint && signing?.can_bypass && (
                                    <button type="button"
                                            className="btn small secondary"
                                            title={`${schemeName} accept a claim `
                                                   + "with no print on it, with "
                                                   + "the reason stated. They may "
                                                   + "still check it."}
                                            onClick={() => {
                                              setPrint(null);
                                              setPrintCheck(null);
                                              setNoPrint(true);
                                              toast.warn(
                                                `No print. This claim goes on `
                                                + `${schemeName}'s own bypass, `
                                                + `which they may check.`);
                                            }}>
                                      Going without a print
                                    </button>
                                  )}
                                  {/* THE SECOND SENTENCE ABOUT THE PRINT HAS
                                      GONE.
                                      It said the same thing as the line above
                                      it - this aid wants a fingerprint - at
                                      four times the length, directly beneath
                                      it, with the same warning triangle. Two
                                      warnings about one fact read as two
                                      problems, and the second is the one a
                                      counter stops reading. What it added
                                      over the first was the advice to take a
                                      private sale instead, and that is a
                                      decision for the dispenser rather than a
                                      standing instruction on every scheme
                                      patient. The line above now carries the
                                      warning colour, which is what made this
                                      one look like the serious one. */}
                                  {/* AND WHAT THEIR VAULT ACTUALLY WROTE.
                                      The line above is this product's sentence
                                      about their answer - "First Mutual matched
                                      this print, 97%" - and it is the right one
                                      to read with a patient waiting. It is not
                                      the one that answers NH263, whose section 4
                                      VERIFY is proved by what their vault
                                      returned. That text has been coming back on
                                      every verify this pharmacy has ever sent
                                      and nothing drew a word of it. */}
                                  <TheirWords who={schemeName}
                                              said={printCheck?.their_message || ""}
                                              reference={printCheck?.reference}
                                              ours={printCheck?.said || ""} />
                                </div>
                              )}
                              {patient && aidScheme !== "" && aidMember.trim()
                                && (patient.medical_aid_id !== aidScheme
                                  || (patient.medical_aid_number ?? "") !== aidMember.trim()) && (
                                <p className="fin-note">
                                  {patient.medical_aid_id
                                    ? "Differs from the patient's record, which is updated to this card."
                                    : "Saved to the patient's record when dispensed."}
                                </p>
                              )}
                              {/* THE SHORTFALL IS NOT COLLECTED HERE.
                                  These were tender rows: cash, card and mobile,
                                  taken at the dispensary counter. A shortfall is
                                  settled in cash, and cash belongs to the till —
                                  that is where the drawer is, where the shift
                                  is, and where somebody answers for what is in
                                  it. Money taken at this counter is money
                                  outside the drawer it will be counted against.

                                  So the figure is stated and the bag goes to the
                                  front shop, findable by the number on its own
                                  label. Estimated, and said to be: what the
                                  scheme actually allows is settled by the claim
                                  and can differ, which is why the amount shown
                                  after dispensing is the server's and not
                                  this one. */}
                              {/* ONE LINE, BECAUSE THE REST IS NOW ALWAYS TRUE.
                                  This said where the bag goes, how the cashier
                                  finds it, and that the claim settles what the
                                  scheme really allows — four lines of prose,
                                  written when "paid at the till" was one of
                                  three things that could happen and was worth
                                  spelling out. It is now what happens to every
                                  script, the toast says so after dispensing,
                                  and in a pane that has to be read at a counter
                                  it was most of the reason this scrolled. */}
                              {/* NO FIGURE FOR WHAT THE PATIENT WILL PAY, on either side of this
                                  dialog. Four branches stood here and two of them quoted an
                                  amount - and the amount was worked out HERE, from this screen's
                                  own per-unit arithmetic, before the scheme had been asked
                                  anything. Asked for from the counter: "why are you trying to
                                  predict things that you cant calculate". The honest answer is
                                  that on a scheme script nothing on this screen knows it: the
                                  claim decides, and a figure read out to a patient before the
                                  claim has answered is a quote the pharmacy then has to defend.
                              
                                  What is left is the bill, which is made of the lines and is
                                  therefore knowable, and the amount the till asks for once the
                                  claim has answered - which the till shows, where the money is
                                  actually taken. */}
                            </div>
                          )}

                          {payHow === "delivery" && (
                            <div className="fin-panel is-form" id="step-delivery">
                              <div className="field">
                                <Select
                                  ariaLabel="Driver: who is taking it"
                                  value={String(driverId ?? "")}
                                  onChange={(v) => setDriverId(v === "" ? "" : Number(v))}
                                  searchable
                                  onCreate={newDriver.onCreate}
                                  createLabel={newDriver.label}
                                  options={newDriver.with([
                                    // The field's own name while nothing is
                                    // chosen. Opening the list is the hint a
                                    // dropdown has instead of a placeholder.
                                    { value: "", label: "Driver" },
                                    ...drivers.filter((d) => d.active).map((d) => ({
                                      value: String(d.id),
                                      // What they already carry, where they are chosen.
                                      label: d.full_name
                                        + (d.cash_holding ? `. Holding ${money(d.cash_holding)}` : "")
                                        + (d.over_cod_limit ? " · over limit" : "")
                                        + (d.licence_expired ? " · licence expired" : ""),
                                    })),
                                  ])}
                                />
                                <button type="button" className="linkish fin-field-link"
                                        onClick={() => setAddingDriver(true)}>
                                  {drivers.filter((d) => d.active).length === 0
                                    ? "No driver on file yet. Add one"
                                    : "Add a driver"}
                                </button>
                              </div>
                              <div className="field">
                                <input type="number" step="0.01" value={deliveryFee}
                                       aria-label="Delivery fee"
                                       placeholder={finFocus === "fee" ? "0.00" : "Fee"}
                                       onFocus={() => setFinFocus("fee")}
                                       onBlur={() => setFinFocus(null)}
                                       onChange={(e) => setDeliveryFee(e.target.value)} />
                              </div>
                              <div className="field">
                                <input value={deliverTo}
                                       aria-label="Deliver to: the address"
                                       placeholder={finFocus === "to"
                                         ? "Street, suburb, and anything the driver needs"
                                         : "Deliver to"}
                                       onFocus={() => setFinFocus("to")}
                                       onBlur={() => setFinFocus(null)}
                                       onChange={(e) => setDeliverTo(e.target.value)} />
                              </div>
                              <p className="fin-note">
                                The driver collects <b>{money(dueNow + fee)}</b> at the door and holds
                                it until they hand it in; the sale settles then.
                              </p>
                              {(() => {
                                const d = drivers.find((x) => x.id === driverId);
                                if (!d) return null;
                                if (d.licence_expired) {
                                  return (
                                    <p className="fin-note is-bad">
                                      <Warning size={13} weight="fill" />
                                      <span>{d.full_name}&rsquo;s licence has expired. Dispatch will be refused.</span>
                                    </p>
                                  );
                                }
                                if (d.over_cod_limit) {
                                  return (
                                    <p className="fin-note is-warn">
                                      <Warning size={13} weight="fill" />
                                      <span>
                                        {d.full_name} already carries {money(d.cash_holding ?? 0)} against a
                                        limit of {money(d.cod_limit ?? 0)}. Dispatch will be refused until it
                                        is handed in.
                                      </span>
                                    </p>
                                  );
                                }
                                return null;
                              })()}
                            </div>
                          )}

                        </section>

                        <aside className="fin-side">
                          <section className="finish-sec">
                            <h4>The bill</h4>
                            {/* THE TWO FIGURES OPEN ON THE LINES THEY ARE MADE OF.
                                Asked for as "things should be editable, even
                                the bill". A gross typed over directly would be
                                a total that disagrees with the rows above it,
                                which is the exact fault this dialog was just
                                fixed for: it quoted the catalogue while the
                                script showed an authorised price. So neither
                                total is typed. Each opens the lines behind it
                                and those are typed, which is the only place the
                                figure comes from.

                                And it goes through the paths that already
                                exist — setLinePrice and setLineClaim — so a
                                change made here asks for the same code, writes
                                the same override and leaves the same trail as
                                one made on the script. A third way to change
                                money would be a third thing to audit. */}
                            <dl className="ed-facts fin-facts">
                              <dt>Lines</dt><dd>{items.length}</dd>
                              <dt>Gross</dt>
                              <dd>
                                {pricing || split ? (
                                  <button type="button" className="fin-figure"
                                          aria-expanded={billOpen === "gross"}
                                          onClick={() => { setBillEdit(null);
                                            setBillOpen(billOpen === "gross" ? null : "gross"); }}>
                                    {money(gross)}
                                    <CaretDown size={10} weight="bold" aria-hidden="true" />
                                  </button>
                                ) : <span className="skel" style={{ width: 56 }} />}
                              </dd>
                              {/* PAYS, or IS ASKED FOR, which are two
                                  different facts and only one of them is ever
                                  known at this moment. With the scheme's terms
                                  on file the first can be estimated and is
                                  labelled as that scheme's; without them the
                                  row states what is about to be billed, which
                                  is knowledge the pharmacy owns outright. The
                                  figure opens the same line-by-line door
                                  either way, because a claim override is
                                  wanted exactly as often on a scheme nobody
                                  has recorded terms for. */}
                              {/* WHICH MEDICINES ARE ON THE AID, when there
                                  is an aid for them to be on.
                                  
                                  A script is not all-or-nothing: the scheme
                                  may not cover one of four medicines, or the
                                  patient may rather pay cash for one than
                                  spend the benefit on it. Before this the
                                  dispenser had to write the script twice.
                                  
                                  It is not drawn on a cash script. There is no
                                  aid to be on, every line is at the till
                                  already, and a row reading "none of 4 on the
                                  aid" would be a control for a decision
                                  nobody has. */}
                              {claiming && (
                                <>
                                  <dt>On the aid</dt>
                                  <dd>
                                    <button type="button" className="fin-figure"
                                            aria-expanded={billOpen === "aid"}
                                            onClick={() => { setBillEdit(null);
                                              setBillOpen(billOpen === "aid" ? null : "aid"); }}>
                                      {onAidCount === items.length
                                        ? `All ${items.length}`
                                        : onAidCount === 0
                                          ? "None of them"
                                          : `${onAidCount} of ${items.length}`}
                                      <CaretDown size={10} weight="bold" aria-hidden="true" />
                                    </button>
                                  </dd>
                                </>
                              )}
                              {/* AND NOT WHEN NOTHING IS ON THE AID. With
                                  every line unticked no claim is raised at
                                  all, and this row would read "Discovery
                                  Health pays 0.00" directly above a note
                                  saying the scheme is not being asked for
                                  anything. A figure of nought is not an
                                  answer to "what does the scheme pay"; it is
                                  the absence of the question. */}
                              {/* A MANUAL CLAIM'S FIGURES ARE PAST TENSE, AND
                                  THAT IS NOT A WORDING CHOICE.
                                  Every other row in this list is a
                                  prediction - what the terms suggest, what
                                  the scheme is about to be asked for. These
                                  two are a record of something that already
                                  happened on another screen. "pays" and
                                  "paid" are the difference between a figure
                                  that may still move and one that cannot.

                                  AND THEY ARE IN TWO DIFFERENT MONIES where
                                  the fund settles in its own, which is said
                                  out loud rather than left to the reader:
                                  the amount is checked against the funder's
                                  screen and the shortfall is handed to a
                                  till, and labelling either one wrongly is
                                  the whole of the 35x fault this feature
                                  had to be built around. */}
                              {manualClaim && onAidCount > 0 && (
                                <>
                                  <dt>{schemeName || "Scheme"} paid</dt>
                                  <dd>
                                    <span className="fin-figure is-flat">
                                      {inTheirMoney(manualMoney.paid)}
                                    </span>
                                  </dd>
                                  <dt>Shortfall</dt>
                                  <dd>
                                    <span className="fin-figure is-flat">
                                      <b>{money(manualMoney.shortfall)}</b>
                                      {twoMonies && (
                                        <small className="fin-sent-as">
                                          {" "}· their {fundMoney.code} at{" "}
                                          {fundMoney.rate} to the {fundMoney.base}
                                        </small>
                                      )}
                                    </span>
                                  </dd>
                                  {/* "Not yet recorded: 2 of 3 medicines" is
                                      gone from here. It was a third row in
                                      the bill saying what the list above it
                                      already shows - the heading over the
                                      medicines carries the same count, next
                                      to the empty boxes themselves, which is
                                      where somebody filling them in is
                                      looking. Two places saying one thing is
                                      one of them being read. */}
                                </>
                              )}
                              {schemeCarries && !manualClaim && onAidCount > 0 && (
                                <>
                                  <dt>
                                    {/* "First Mutual Health pays 2.44" sat
                                        directly above "this claim will not
                                        reach a funder", on the same screen,
                                        about the same claim. The figure is
                                        real - it is what the scheme's terms
                                        carry, and it is what decides the
                                        patient's share - but naming the
                                        scheme as the payer of a claim no
                                        funder will ever see is the one thing
                                        this screen must not do. */}
                                    {split?.will_reach_funder === false
                                      ? "Worked out here"
                                      : <>{split!.scheme || "Scheme"}
                                          {estimated ? " pays" : " is asked for"}</>}
                                  </dt>
                                  <dd>
                                    <button type="button" className="fin-figure"
                                            aria-expanded={billOpen === "claim"}
                                            onClick={() => { setBillEdit(null);
                                              setBillOpen(billOpen === "claim" ? null : "claim"); }}>
                                      {money(estimated
                                        ? split.scheme_pays
                                        : (split.claimed ?? split.total))}
                                      <CaretDown size={10} weight="bold" aria-hidden="true" />
                                    </button>
                                    {/* THE FIGURE THAT ACTUALLY LEAVES.
                                        A claim settles in the money of the
                                        fund it reaches, and nothing on this
                                        screen said so unless the claim was
                                        being typed in by hand. So a USD
                                        45.00 script went to a ZiG fund as
                                        ZWG 1,575.00 and the only number the
                                        dispenser ever saw was 45.00. 442 of
                                        this pharmacy's insured patients are
                                        converted like this. */}
                                    {twoMonies && (
                                      <small className="fin-sent-as">
                                        sent as{"\u00a0"}
                                        {inTheirMoney(
                                          (estimated ? (split.scheme_pays ?? 0)
                                           : (split.claimed ?? split.total ?? 0))
                                          * (fundMoney.rate || 1))}
                                      </small>
                                    )}
                                  </dd>
                                </>
                              )}
                              {fee > 0 && (<><dt>Delivery</dt><dd>{money(fee)}</dd></>)}
                            </dl>
                            {/* THE TICK LIST. One row per line, the amount
                                beside it, and where that amount is going -
                                because "unticked" on its own does not tell a
                                dispenser standing with a patient what the
                                till is about to ask for. */}
                            {billOpen === "aid" && (
                              <ul className="fin-breakdown">
                                {items.map((it, idx) => {
                                  const on = !it.no_claim;
                                  const amount = lineEach(it) * (it.quantity || 0);
                                  return (
                                    <li key={it.product.id}
                                        className={`fin-breakdown-row fin-split-row${
                                          on ? "" : " is-off"}`}>
                                      <label className="fin-split-pick">
                                        <input type="checkbox" checked={on}
                                               onChange={(e) =>
                                                 setLineOnAid(idx, e.target.checked)} />
                                        <span className="cell-text">
                                          {lineName(it.product)}
                                        </span>
                                      </label>
                                      <span className="fin-split-where">
                                        <b>{money(amount)}</b>
                                        <small>{on ? (split?.scheme || "the aid")
                                                    : "at the till"}</small>
                                      </span>
                                    </li>
                                  );
                                })}
                                <li className="fin-breakdown-note">
                                  {onAidCount === 0
                                    ? <>Nothing is on {split?.scheme || "the aid"},
                                        so no claim is raised and the patient
                                        pays the whole bill at the till.</>
                                    : offAidTotal > 0.005
                                      ? <>{money(offAidTotal)} comes off the claim
                                          and goes to the till with whatever{" "}
                                          {split?.scheme || "the scheme"} leaves on
                                          the rest. One payment, one sale.</>
                                      : <>Untick a medicine to keep it off the
                                          claim. It is still dispensed and still
                                          on this sale - the patient pays for it
                                          at the till instead.</>}
                                </li>
                              </ul>
                            )}
                            {billOpen !== null && billOpen !== "aid" && (
                              <ul className="fin-breakdown">
                                {items.map((it, idx) => {
                                  const qty = Math.max(1, it.quantity || 1);
                                  // BOTH FIGURES OFF THE SAME BASIS AS THE TOTAL
                                  // ABOVE THEM, which is the front end's own
                                  // per-unit arithmetic and the one the claim
                                  // estimate uses.
                                  //
                                  // The claim row first read `marginFor().claim`,
                                  // off /api/script-totals, and that endpoint adds
                                  // a dispensing fee on a scheme claim while the
                                  // estimate does not. So the lines said $1.10 and
                                  // $1.13 under a heading that said $0.18, which is
                                  // a breakdown that breaks nothing down. The gap
                                  // between those two endpoints is real and is not
                                  // this dialog's to paper over; what this must not
                                  // do is show a total made of one and rows made of
                                  // the other.
                                  const shown = billOpen === "gross"
                                    ? lineEach(it) * (it.quantity || 0)
                                    : (it.claim ?? lineEach(it) * (it.quantity || 0));
                                  const busy = billOpen === "gross"
                                    ? authorisingPrice === it.product.id
                                    : authorisingClaim === it.product.id;
                                  return (
                                    <li key={it.product.id} className="fin-breakdown-row">
                                      <span className="cell-text">{lineName(it.product)}</span>
                                      {busy ? (
                                        <span className="rx-price-waiting working">
                                          {money(shown)}
                                        </span>
                                      ) : billEdit === idx ? (
                                        <input className="ed-money-input" autoFocus
                                               inputMode="decimal"
                                               aria-label={`${billOpen === "gross"
                                                 ? "Amount" : "What the scheme is asked for"}`
                                                 + ` for ${it.product.name}`}
                                               value={billDraft}
                                               onFocus={(e) => e.currentTarget.select()}
                                               onChange={(e) => setBillDraft(e.target.value)}
                                               onBlur={() => commitBillEdit(idx)}
                                               onKeyDown={(e) => {
                                                 if (e.key === "Enter") { e.preventDefault(); commitBillEdit(idx); }
                                                 if (e.key === "Escape") {
                                                   e.preventDefault(); setBillEdit(null); setBillDraft("");
                                                 }
                                               }} />
                                      ) : (
                                        <button type="button" className="fin-breakdown-fig"
                                                onClick={() => {
                                                  setBillEdit(idx);
                                                  setBillDraft(shown.toFixed(2));
                                                }}>
                                          {money(shown)}
                                          <PencilSimpleLine size={10} weight="bold" aria-hidden="true" />
                                        </button>
                                      )}
                                    </li>
                                  );
                                })}
                                {/* The heading is what the scheme will SETTLE;
                                    these rows are what it is ASKED. They are
                                    different questions and the cover rule sits
                                    between them, so the one that is not being
                                    typed is said in words rather than left to
                                    look like an arithmetic error. */}
                                {billOpen === "claim" && split && (
                                  <li className="fin-breakdown-note">
                                    What {split.scheme || "the scheme"} is asked
                                    for.{" "}
                                    {estimated
                                      ? <>It settles at {money(split.scheme_pays)} on
                                          its recorded terms; the patient covers
                                          the rest.</>
                                      : <>What it settles is its own answer to
                                          the claim, and the patient covers the
                                          rest of that.</>}
                                  </li>
                                )}
                              </ul>
                            )}
                            {claimHeld && (
                              <p className="fin-note">
                                The claim is held, so nothing is on {split?.scheme || "the scheme"} yet:
                                the patient pays in full and is refunded when it pays.
                              </p>
                            )}
                            {/* THE FIGURE AND ITS LABEL ARE THE SENTENCE. What
                                stood here explained where the figure came from
                                and when it would be known - true, and three
                                paragraphs of it, in a pane somebody reads with
                                a patient waiting. "Until the claim answers"
                                above the amount says the same thing in three
                                words. A refusal still gets its own line
                                below, because that one carries something the
                                dispenser cannot work out for themselves. */}
                            {split && !split.covered && split.why && (
                              <p className="fin-note is-warn is-oneline"
                                 title={split.why}>
                                <Warning size={13} weight="fill" /><span>{split.why}</span>
                              </p>
                            )}
                            {/* AND WHETHER IT WILL REACH ANYBODY, SAID NOW.
                                Every reason a claim stops in this pharmacy is
                                a fact about this pharmacy's own setup and was
                                true before the patient walked in: no NH263
                                fund code on the scheme, the fund held in the
                                other currency, no adapter for the switch, a
                                funder left pointed at the simulator. It used
                                to be discovered from a claim that had already
                                stayed here, which is the wrong moment and the
                                wrong person. The sentence names the field. */}
                            {/* AND IT IS ONE LINE, BECAUSE EVERYTHING HERE IS.
                                This note is four sentences long and was drawn
                                in full: it wrapped to five lines in a modal
                                where every other row is one, pushed the prints
                                section under the fold and moved the dispense
                                button down the screen while somebody was still
                                reading the line above it. The lead sentence and
                                the reason are what decide anything, so they are
                                what is drawn, and the whole of it is on the
                                hover, so the ellipsis costs nothing. */}
                            {/* AND NOT ON A MANUAL CLAIM, WHERE IT IS SIMPLY
                                UNTRUE. "This claim will not reach a funder"
                                is a warning about routing: there is no fund
                                code, or no adapter, so nothing we send can
                                get there. On a claim recorded by hand the
                                funder already HAS it - somebody raised it on
                                their platform and is typing in what they
                                paid - so the sentence contradicts the thing
                                being done, in red, next to the amounts they
                                allowed. */}
                            {/* AND WHOSE WORD THAT CONVERSION IS.
                                Shown only where the claim is converted AND
                                the fund was OUR choice rather than the
                                funder's answer - at this pharmacy that is
                                442 patients of 5,482, and the number whose
                                fund the funder actually named is nought.
                                Not a hold: the claim still goes, and the
                                figure is usually right. It is here so that
                                nobody meets it for the first time on a
                                remittance. */}
                            {twoMonies && split?.money_is_theirs === false
                             && split?.money_said && (
                              <p className="fin-note is-warn is-oneline"
                                 title={split.money_said}>
                                <Warning size={13} weight="fill" />
                                <span>
                                  <b>This claim is priced on our record, not
                                  their answer.</b>{" "}{split.money_said}
                                </span>
                              </p>
                            )}
                            {split?.will_reach_funder === false && !manualClaim && (
                              <p className="fin-note is-warn is-oneline"
                                 title={"This claim will not reach a funder. "
                                   + (split.routing_said
                                      || "The reason was not recorded, which is "
                                         + "itself worth reporting.")
                                   + " The medicine can still go; the claim will"
                                   + " be settled here and no funder will see"
                                   + " it."}>
                                <Warning size={13} weight="fill" />
                                <span>
                                  <b>This claim will not reach a funder.</b>{" "}
                                  {split.routing_said
                                    || "The reason was not recorded, which is "
                                       + "itself worth reporting."}
                                </span>
                              </p>
                            )}
                          </section>

                          {/* COUNSELLING SITS WHERE THE PREDICTED FIGURE WAS. It was on the
                              left, under the medicines, and the card above it here was a
                              number this screen could not work out. Asked for from the
                              counter: "below 'The bill' in the right, you can put the
                              counselling from the left side and put it where we removed".
                          
                              It also reads in the right order now: the bill is what is being
                              handed over, and the counselling is what was said while handing
                              it over. */}
                          {/* What the patient was told, as it is handed over.
                              The points, not a box to type "counselled" into:
                              a box records that a key was pressed, the points
                              record what was said. Chips, so it costs one row
                              in a dialog that must not scroll. */}
                          <div className={`fin-counsel${counsellingMissing ? " is-needed" : ""}`}
                               id="finish-counselling">
                            <div className="fin-counsel-head">
                              <h4>Counselling</h4>
                              <span className="fin-counsel-state">
                                {counselPoints.length
                                  ? `${counselPoints.length} covered`
                                  : counsellingDemanded ? "Required" : "Optional"}
                              </span>
                            </div>
                            <div className="fin-counsel-points" role="group"
                                 aria-label="Points the patient was told">
                              {COUNSELLING_POINTS.map((p) => {
                                const on = counselPoints.includes(p.key);
                                return (
                                  <button key={p.key} type="button" role="checkbox" aria-checked={on}
                                          className={`fin-chip${on ? " is-on" : ""}`}
                                          onClick={() => setCounselPoints((cur) =>
                                            on ? cur.filter((k) => k !== p.key) : [...cur, p.key])}>
                                    {on && <Check size={11} weight="bold" />}
                                    {p.short}
                                  </button>
                                );
                              })}
                            </div>
                            <input id="finish-counsel-notes" className="fin-counsel-notes"
                                   value={counselNotes} maxLength={500}
                                   onChange={(e) => setCounselNotes(e.target.value)}
                                   placeholder="Anything else they were told"
                                   aria-label="Counselling notes" />
                          </div>

                          {/* What prints on dispense, as switches. Each says where
                              it goes; the defaults follow the script, and one
                              press changes one. */}
                          <section className="finish-sec fin-prints" aria-label="What prints on dispense">
                            <h4>
                              Prints on dispense
                              <span className="fin-prints-count">
                                {roll.DOC_KINDS.filter((d) => willPrint(d.kind)).length} of {roll.DOC_KINDS.length}
                              </span>
                            </h4>
                            <div className="fin-print-grid">
                              {roll.DOC_KINDS.map((d) => {
                                const on = willPrint(d.kind);
                                const Icon = d.kind === "label" ? Sticker : d.kind === "claim" ? FileText
                                  : d.kind === "delivery" ? Truck
                                  : d.kind === "barcode" ? Barcode
                                  : d.kind === "receipt" ? Receipt : Tag;
                                // Nothing to print rather than nowhere to print
                                // it, which are different sentences: one is a
                                // printer to set up and the other is a counter
                                // sale with no script behind it.
                                //
                                // AND THE CATALOGUE DOES NOT GET THE LAST WORD:
                                // `asAScript`, not the schedules on their own.
                                // A MIRENA imported at schedule 0 greyed this
                                // tile out in front of a dispenser who could
                                // see perfectly well it was a script - and the
                                // same reading was about to post the whole
                                // dispensing as a cash counter sale. Both come
                                // right together, because both now ask the
                                // same question.
                                //
                                // Still disabled for a real counter sale, and
                                // still for the original reason: that path
                                // writes no script, so there is nothing a
                                // label could be printed from. A tile that can
                                // be switched on and prints nothing is worse
                                // than one that explains itself.
                                const absent = d.kind === "label" && !asAScript
                                  ? "A counter sale has no script, so there is no "
                                    + "dispensing label to print. Name a "
                                    + "prescriber and this becomes a script."
                                  : "";
                                const where = absent ? absent
                                  : roll.goesStraightToPrinter(d.kind)
                                  ? (roll.printerFor(d.kind) || "Label printer")
                                  : d.paper === "page" ? "Opens as a PDF" : "Print dialog";
                                // AND WHEN, FOR THE ONE THAT NO LONGER GOES
                                // WITH THE REST. Five of these print the
                                // moment the dispensing comes back; the
                                // labels wait for Print labels on the
                                // result. A tile that reads exactly like its
                                // four neighbours while behaving differently
                                // is the tile somebody is surprised by.
                                const when = d.kind === "label"
                                  ? (on ? "Waits on the result for Print labels"
                                        : "No labels")
                                  : (on ? "Prints" : "Does not print");
                                // One word each. Five tiles across a dialog that
                                // may not grow, and the icon and tooltip say the
                                // rest.
                                const short = d.kind === "label" ? "Labels" : d.kind === "claim" ? "Claim"
                                  : d.kind === "delivery" ? "Delivery"
                                  : d.kind === "barcode" ? "Barcode"
                                  : d.kind === "receipt" ? "Receipt" : "Price";
                                return (
                                  <button key={d.kind} type="button" role="switch" aria-checked={on}
                                          disabled={!!absent}
                                          className={`fin-print is-${d.kind}${on ? " is-on" : ""}`}
                                          title={absent || `${d.hint} ${when} · ${where}`}
                                          onClick={() => setPrintPick((p) => ({ ...p, [d.kind]: !on }))}>
                                    <span className="fin-print-icon"><Icon size={16} weight={on ? "fill" : "regular"} /></span>
                                    {/* The name only. Where it comes out is on
                                        the control: five documents each carrying
                                        a second line of small print is two rows
                                        of dialog height spent saying "Print
                                        dialog" five times. */}
                                    <span className="fin-print-name">{short}</span>
                                    <span className="fin-print-tick" aria-hidden="true">
                                      {on && <Check size={10} weight="bold" />}
                                    </span>
                                  </button>
                                );
                              })}
                            </div>
                            {/* Why the defaults are what they are, in a line. */}
                            <p className="fin-note">
                              {[
                                // NOT "Labels always", WHICH IS NO LONGER
                                // TRUE OF THE MOMENT. The labels are still
                                // always made, and they still carry the
                                // script barcode; what changed is that
                                // Finish stops short of the roll and the
                                // result offers them. Said here because here
                                // is where somebody is deciding what will
                                // happen, and a line promising stickers that
                                // do not then appear is how a bag goes out
                                // bare.
                                "Labels wait on the result for Print labels, "
                                + "each carrying the script barcode",
                                printPick.claim === undefined && printDefault("claim")
                                  ? (split?.will_reach_funder === false
                                      // It is still worth printing - it is the
                                      // pharmacy's own record of what it
                                      // worked out - but it is not going to
                                      // anybody, and this line said it was.
                                      ? "claim copy for this pharmacy's file, "
                                        + "because no funder will see this claim"
                                      : `claim copy because the claim goes to `
                                        + `${split?.scheme || "the scheme"}`) : "",
                                printPick.delivery === undefined && printDefault("delivery")
                                  ? "delivery label because it goes with a driver" : "",
                                printPick.receipt === undefined && printDefault("receipt")
                                  ? "a receipt because the money is taken here" : "",
                              ].filter(Boolean).join(" · ")}.
                              {/* Whether the receipt names the medicines on it.
                                  Asked here because here is before it prints, and
                                  because the patient who needs it discreet is the
                                  one who will not ask in front of a queue. Kept on
                                  the sale, so a receipt printed later at the till
                                  honours it too. It rides this line rather than
                                  taking a row: on a controlled script being
                                  claimed, a row of its own is what pushes this
                                  dialog past the height of a short screen. */}
                              {willPrint("receipt") && (
                                <span className="fin-privacy">
                                  <span className="seg" role="radiogroup"
                                        aria-label="What the receipt shows">
                                    <button type="button" role="radio" aria-checked={!receiptPrivate}
                                            className={!receiptPrivate ? "on" : ""}
                                            title="Each medicine by name, quantity and price."
                                            onClick={() => setReceiptPrivate(false)}>
                                      Itemised
                                    </button>
                                    <button type="button" role="radio" aria-checked={receiptPrivate}
                                            className={receiptPrivate ? "on" : ""}
                                            title={"Totals, tax and the invoice number only. No medicine "
                                              + "is named on the slip. For a patient who would rather "
                                              + "the queue did not read it."}
                                            onClick={() => setReceiptPrivate(true)}>
                                      <EyeSlash size={12} /> Private
                                    </button>
                                  </span>
                                </span>
                              )}
                            </p>
                          </section>
                        </aside>
                          {needsCompliance && (
                            <section className="finish-sec fin-compliance" id="finish-compliance">
                              <h4>
                                Compliance record
                                {activePolicy && <span className="badge danger">{activePolicy.label}</span>}
                              </h4>
                              {/* Each tick is one the server will ask for, and only
                                  those: the pack decides what this schedule needs. */}
                              {needsScriptSighted && (
                                <Checkbox checked={scriptSighted} onChange={setScriptSighted}>Original prescription sighted and retained</Checkbox>
                              )}
                              {needsPrescriberVerified && (
                                <Checkbox checked={prescriberVerified} onChange={setPrescriberVerified}>Prescriber and practice number verified</Checkbox>
                              )}
                              {needsIdVerified && (
                                <Checkbox checked={idVerified} onChange={setIdVerified}>Patient identity document verified</Checkbox>
                              )}
                              <div className="field">
                                <label>ID sighted</label>
                                <input value={idNumber} onChange={(e) => setIdNumber(e.target.value)}
                                       placeholder="As per identity document" />
                              </div>
                              <div className="field">
                                <label>Notes</label>
                                <textarea rows={2} value={complianceNotes}
                                  onChange={(e) => setComplianceNotes(e.target.value)}
                                  placeholder={`e.g. Filed in the ${schedCode(6)} register folder, ref 2026/044`} />
                              </div>
                            </section>
                          )}
                      </div>
                    )}

                    {stage === "settle" ? (
                      <div className="finish-foot">
                        {held && (
                          <p className="disp-blocked">
                            <Warning size={14} weight="fill" /><span>{held}</span>
                          </p>
                        )}
                        <span className="finish-spacer" />
                        <button type="button" className="btn primary"
                                disabled={!!held} onClick={proceedToPay}>
                          Proceed to payment <ArrowRight size={14} weight="bold" />
                        </button>
                      </div>
                    ) : (
                      <div className="finish-foot">
                        {needsInitials && (
                          <div className={`lane-field finish-initials${initials.trim() ? " is-signed" : ""}`}>
                            <input id="finish-initials" value={initials} maxLength={8}
                              aria-label="Checked by: the initials of the pharmacist who checked this dispensing"
                              title={INITIALS_TITLE}
                              placeholder={initialsFocus === "finish" ? INITIALS_HINT : "Checked by"}
                              onFocus={() => setInitialsFocus("finish")}
                              onBlur={() => setInitialsFocus(null)}
                              onChange={(e) => setInitials(e.target.value.toUpperCase())} />
                            {initials.trim()
                              ? <Check className="lane-icon" size={14} weight="bold" aria-hidden="true" />
                              : <Signature className="lane-icon" size={15} aria-hidden="true" />}
                          </div>
                        )}
                        {/* THE PRESCRIBER IS CHOSEN HERE, not back on the lane.
                            "Choose the prescriber" was a sentence beside a
                            grey button, and the only way to answer it was to
                            close this dialog, scroll up, pick one, and open
                            the dialog again - with a patient waiting, for one
                            field. The field belongs next to the refusal, which
                            is where the initials box beside it already sits.
                            A searchable list of the shop's own prescribers,
                            because at a long list a dropdown is faster to tap
                            than a name is to type, and a till is tapped.
                            The practice number travels as the hint: a claim
                            naming a prescriber with no number on them is
                            adjudicated against nobody, so the person choosing
                            can see which record carries one.
                            Adding a prescriber who is on NOBODY'S list is
                            still the lane's job - it reaches the national
                            register and needs the room. This picks from what
                            the pharmacy already holds, which is the case that
                            was sending people back and forth. */}
                        {asAScript && doctorId === "" && (
                          <div className="field finish-prescriber"
                               id="finish-prescriber">
                            <Select
                              value={doctorId === "" ? "" : String(doctorId)}
                              onChange={(v) => {
                                const d = doctors.find((x) => String(x.id) === v);
                                if (d) chooseDoctor(d);
                              }}
                              placeholder="Choose the prescriber"
                              options={doctors.map((d) => ({
                                value: String(d.id),
                                label: d.name,
                                hint: [d.practice_number
                                        ? `Prac ${d.practice_number}`
                                        : "no practice no.",
                                       d.ahfoz_number
                                        ? `AHFoZ ${d.ahfoz_number}` : "",
                                       d.speciality || ""]
                                  .filter(Boolean).join(" · "),
                              }))}
                            />
                          </div>
                        )}
                        {/* ONE LINE, AND THE BUTTON STAYS BESIDE IT.
                            The footer wraps, so a long sentence pushed the
                            Dispense button onto a row of its own - the one
                            control somebody is reaching for, moved by the
                            text explaining why it is off. It is cut with an
                            ellipsis instead and carries the whole of itself
                            in its title, and the console's own footer below
                            still shows it in full. */}
                        {why && (
                          <p className="disp-blocked" title={why}>
                            <Warning size={14} weight="fill" /><span>{why}</span>
                          </p>
                        )}
                        <span className="finish-spacer" />
                        {/* One press: dispense, and print what is lit above. And it
                            says how many, so what comes off the printers is never a
                            surprise. */}
                        <button type="button"
                                className={`btn primary fin-dispense${
                                  manualClaim ? " is-manual" : ""}`}
                                disabled={busy || printing || !!why || !complianceReady}
                                title={manualClaim
                                  ? "Record what the funder paid, and print "
                                    + "what is switched on (F12)"
                                  : "Dispense, and print what is switched on (F12)"}
                                onClick={createAndDispense}>
                          <span className="fin-dispense-main">
                            {/* "Record", not "Dispense", and the medicine
                                still leaves the shelf either way. The word
                                names the part that is different: the claim
                                behind this one has already been answered, so
                                nothing is being sent and nothing is being
                                decided - what happens here is that it is
                                written down. */}
                            {/* WHAT THIS PRESS WILL ACTUALLY DO.
                                On a script opened through Alter, the lines
                                that have already gone out are not handed
                                over again - that would be a second bag and
                                a second claim - so where none is left the
                                press writes the correction and nothing
                                else, and says so. See `dispenseTheScript`,
                                which draws the same line. */}
                            {busy || printing ? "Working…"
                              : correctingOnly
                                ? "Write the correction"
                                : manualClaim
                                ? `Record ${toGo} item${toGo === 1 ? "" : "s"}`
                                : `Dispense ${toGo} item${toGo === 1 ? "" : "s"}`}
                          </span>
                          <span className="fin-dispense-sub">
                            {(() => {
                              const n = roll.DOC_KINDS.filter((d) => willPrint(d.kind)).length;
                              return n ? `and print ${n}` : "print nothing";
                            })()}
                          </span>
                        </button>
                      </div>
                    )}
                  </div>
                </div>
              );
            })()}

            {/* A prescriber who is not on file yet, written down at the counter
                where the script is being captured. Both numbers are asked for
                because a funder pays on them; neither is demanded, because a
                pharmacy holding a paper script cannot invent one it was not
                given, and a script with no prescriber at all is worse. */}
            {newDoctor && (
              <div className="modal-backdrop" role="dialog" aria-modal="true"
                   aria-labelledby="new-doc-title" onClick={() => setNewDoctor(null)}>
                <div className="modal disp-doctor-modal" onClick={(e) => e.stopPropagation()}>
                  <ModalClose onClose={() => setNewDoctor(null)} />
                  <h2 id="new-doc-title">Add a prescriber
                    <InfoHint>
                      They go on file for this script and every one after it.
                      The numbers can be filled in later from the
                      prescriber&rsquo;s own page.
                    </InfoHint>
                  </h2>
                  <div className="field">
                    <label htmlFor="new-doc-name">Name</label>
                    <input data-caps id="new-doc-name" value={newDoctor.name} maxLength={120} autoFocus
                           placeholder="As it appears on the script"
                           onChange={(e) => setNewDoctor({ ...newDoctor, name: e.target.value })} />
                  </div>
                  <div className="disp-doctor-nums">
                    <div className="field">
                      <label htmlFor="new-doc-practice">Practice number</label>
                      <input id="new-doc-practice" value={newDoctor.practice_number} maxLength={30}
                             placeholder="From their stationery"
                             onChange={(e) => setNewDoctor({ ...newDoctor, practice_number: e.target.value })} />
                    </div>
                    <div className="field">
                      <label htmlFor="new-doc-ahfoz">AHFoZ number</label>
                      <input id="new-doc-ahfoz" value={newDoctor.ahfoz_number} maxLength={40}
                             placeholder="What the funder pays on"
                             onChange={(e) => setNewDoctor({ ...newDoctor, ahfoz_number: e.target.value })} />
                    </div>
                  </div>
                  <div className="field">
                    <label htmlFor="new-doc-phone">Phone</label>
                    <input id="new-doc-phone" value={newDoctor.phone} maxLength={30}
                           placeholder="For queries about their scripts"
                           onChange={(e) => setNewDoctor({ ...newDoctor, phone: e.target.value })} />
                  </div>
                  {!newDoctor.ahfoz_number.trim() && (
                    <p className="fin-note is-warn">
                      <Warning size={13} weight="fill" />
                      <span>
                        Without an AHFoZ number a claim for this script may come back
                        unpaid. Add it when you have it.
                      </span>
                    </p>
                  )}
                  <div className="modal-actions">
                    <BusyButton className="btn primary" busyLabel="Saving…"
                                disabled={newDoctor.name.trim().length < 2} onClick={saveDoctor}><Plus size={14} weight="bold" /> 
                      Add prescriber
                    </BusyButton>
                  </div>
                </div>
              </div>
            )}

            {/* THE READER, ASKED FOR THE MEMBER'S PRINT.
                Over the finish dialog rather than inside it: the dialog
                behind is the bill, and somebody is holding a hand out at the
                sensor. Nothing it returns is stored - see
                components/FingerprintCheck.tsx. */}
            {takingPrint && (
              <FingerprintCheck
                scheme={schemeName}
                member={aidMember.trim()}
                onTaken={(taken) => {
                  setPrint(taken);
                  setNoPrint(false);
                  setTakingPrint(false);
                  toast.ok(`The print was taken${taken.quality
                    ? ` at ${taken.quality}% quality` : ""}. `
                    + "It goes with the claim and is kept nowhere.");
                  void matchPrint(taken);
                  // Opened by Recapture rather than by the bill, so the claim
                  // goes now, with this print on it. Handed the print rather
                  // than left to read it off state that has not settled.
                  if (recaptureWants) {
                    setRecaptureWants(false);
                    void sendClaimAgain(taken);
                  }
                }}
                onSkip={signing?.can_bypass ? () => {
                  setPrint(null);
                  setPrintCheck(null);
                  setNoPrint(true);
                  setTakingPrint(false);
                  setRecaptureWants(false);
                  toast.warn(`No print. This claim goes on ${schemeName}'s `
                             + "own bypass, which they may check.");
                // NOT OFFERED WHERE IT WOULD BE REFUSED. `FingerprintCheck`
                // draws "Carry on without a print" only when it is handed an
                // `onSkip`, so withholding it is how the reader stops
                // promising something the funder will not do.
                } : undefined}
                onClose={() => { setTakingPrint(false);
                                 setRecaptureWants(false); }}
              />
            )}

            {/* THE READER, TAKING THE SIX THEIR VAULT NEEDS TO HOLD SOMEBODY.
                Over the finish dialog for the same reason the verification is:
                the dialog behind is the bill, and somebody is holding a hand
                out at the sensor. Nothing it takes is stored at either end of
                this - see components/FingerprintEnrol.tsx. */}
            {enrolling && aidScheme !== "" && (
              <FingerprintEnrol
                scheme={schemeName}
                schemeId={Number(aidScheme)}
                member={aidMember.trim()}
                dependant={aidDep.trim() || "00"}
                patientId={patient?.id ?? null}
                onEnrolled={(said) => {
                  setEnrolling(false);
                  toast.ok(said || `${schemeName} have filed this member's `
                                   + "fingerprints.");
                  // THEIR OWN LOOKUP IS THE AUTHORITY ON WHO IS ENROLLED, so
                  // the answer is re-asked rather than assumed: the mode this
                  // screen shows comes back from them as a signed claim, and
                  // the print row appears under it. Assuming it here would be
                  // this software telling itself what the funder thinks.
                  asked.again();
                  // AND THE SECOND HALF OF THEIR SECTION 4, immediately. The
                  // patient's hand is still at the sensor and the claim they
                  // are standing there for needs a print on it; sending them
                  // away enrolled and unsigned would mean the claim still
                  // goes on the bypass that caused all this.
                  setTakingPrint(true);
                }}
                onClose={() => setEnrolling(false)}
              />
            )}


            {/* The prescriber's own record, opened from the lane. Saved
                straight onto the list the lane reads, so the AHFoZ number
                shows against them without the page being reloaded. */}
            {editingDoctor && (
              <PrescriberEdit
                who={{
                  id: editingDoctor.id,
                  name: editingDoctor.name,
                  ahfoz_number: editingDoctor.ahfoz_number || "",
                  practice_number: editingDoctor.practice_number || "",
                  phone: editingDoctor.phone || "",
                }}
                onClose={() => setEditingDoctor(null)}
                onSaved={(next) => {
                  setDoctors((was) => was.map((d) => (d.id === next.id
                    ? { ...d, name: next.name,
                        ahfoz_number: next.ahfoz_number,
                        practice_number: next.practice_number,
                        phone: next.phone }
                    : d)));
                  setEditingDoctor(null);
                  toast.ok(`${next.name} saved.`);
                }}
              />
            )}

            {unknownCode && (
              <AttachBarcode
                code={unknownCode}
                route=""
                onClose={() => setUnknownCode("")}
                onAttached={(product) => {
                  // Straight onto the script, as though it had been recognised:
                  // that is what the dispenser was doing when they scanned it.
                  void scanPack(unknownCode);
                }}
              />
            )}

            {/* The step-up prompt used to be rendered here. It is now at the
                foot of the component, because this subtree belongs to the
                prescription route and does not exist on the counter. See
                there. */}

            {/* Setting a price: the figure or the margin, and whether it
                outlives this script. Asked before the code, because a code
                typed before anybody has said what they want is a code typed
                for nothing. */}
            {pricingLine !== null && items[pricingLine] && (() => {
              const at = pricingLine;
              const line = items[at];
              return (
                <SetThePrice
                  name={line.product.name}
                  strength={line.product.strength}
                  quantity={line.quantity}
                  shelf={perUnit(line.product)}
                  cost={(line.product.cost_price ?? 0)
                    / Math.max(1, line.product.units_per_pack ?? 1)}
                  current={lineEach(line)}
                  busy={authorisingPrice === line.product.id}
                  onCancel={() => setPricingLine(null)}
                  onSet={(asked) => { setPricingLine(null); void setLinePrice(at, asked); }}
                />
              );
            })()}

            {cameraOpen && (
              <ScanCamera
                title="Scan the pack"
                onClose={() => setCameraOpen(false)}
                onScan={(code) => { setCameraOpen(false); void scanPack(code); }}
              />
            )}

            {/* Made up at the counter: the ingredients come off stock, and what
                comes back is an ordinary line on this script. */}
            <MixAtTheCounter
              open={mixing}
              onClose={() => setMixing(false)}
              onMade={(made: MadeUp) => {
                addItem({
                  id: made.product_id, name: made.name, strength: "",
                  dosage_form: "", schedule: made.schedule,
                  unit_price: made.unit_price, quantity_on_hand: made.quantity,
                  // AND AS A BRANCH FIGURE, which is the one the console
                  // reads. It was made up at this counter a second ago, so
                  // `here` is the whole of it; without this the line drew as
                  // short against a mixture that exists nowhere else.
                  here: made.quantity, here_undated: 0,
                } as any);
                // The directions it was made up with, and how much of it there
                // is: both were typed a moment ago and neither should be typed
                // again.
                window.setTimeout(() => {
                  setItems((current) => current.map((it) => (
                    it.product.id === made.product_id
                      ? { ...it, quantity: made.quantity,
                          dosage_instructions: made.directions || it.dosage_instructions }
                      : it)));
                }, 0);
              }}
            />

            {/* Cancelling a saved script: why, in a word or a sentence, and what
                happens. Said before the button, not discovered after it. */}
            {cancelTarget && (
              <div className="modal-backdrop" role="dialog" aria-modal="true"
                   aria-labelledby="cancel-title" onClick={() => setCancelTarget(null)}>
                <div className="modal disp-cancel-modal" onClick={(e) => e.stopPropagation()}>
                  <ModalClose onClose={() => setCancelTarget(null)} />
                  <h2 id="cancel-title">Cancel {cancelTarget.number}
                    <InfoHint>
                      It comes off the worklist and can&rsquo;t be dispensed.
                      Nothing on it has gone out, so no stock, sale or claim
                      is touched. The reason is kept on the script&rsquo;s
                      history.
                    </InfoHint>
                  </h2>
                  {/* Which script, in words. From the worklist it has not been
                      opened, and a row is one line of it. */}
                  {(cancelTarget.patient || cancelTarget.lines) && (
                    <p className="cancel-which">
                      {cancelTarget.patient && <b>{cancelTarget.patient}</b>}
                      {cancelTarget.product && <> · {cancelTarget.product}</>}
                      {cancelTarget.lines && cancelTarget.lines > 1 && (
                        <> · the whole script, all {cancelTarget.lines} lines</>
                      )}
                    </p>
                  )}
                  <div className="cancel-reasons" role="group" aria-label="Common reasons">
                    {["Captured twice by mistake", "Patient no longer wants it",
                      "Prescriber changed the script"].map((r) => (
                      <button key={r} type="button"
                              className={`hold-reason${cancelReason === r ? " is-on" : ""}`}
                              onClick={() => setCancelReason(r)}>
                        {r}
                      </button>
                    ))}
                  </div>
                  <div className="field">
                    <label htmlFor="cancel-reason">Why it is being cancelled</label>
                    <input id="cancel-reason" value={cancelReason} maxLength={240} autoFocus
                           onChange={(e) => setCancelReason(e.target.value)}
                           placeholder="Pick one above, or say it in your own words" />
                  </div>
                  <div className="modal-actions">
                    <button type="button" className="btn ghost" onClick={() => setCancelTarget(null)}><Check size={14} weight="bold" /> 
                      Keep the script
                    </button>
                    <BusyButton className="btn danger" busyLabel="Cancelling…"
                                disabled={cancelReason.trim().length < 3} onClick={cancelScript}><X size={14} weight="bold" /> 
                      Cancel script
                    </BusyButton>
                  </div>
                </div>
              </div>
            )}

            {/* Putting a script on hold: why, and a note. Short on purpose. The
                person holding it has just found a problem and is at the counter. */}
            {holding && fromRx && (
              <div className="modal-backdrop" role="dialog" aria-modal="true"
                   aria-labelledby="hold-title" onClick={() => setHolding(false)}>
                <div className="modal disp-hold-modal" onClick={(e) => e.stopPropagation()}>
                  <ModalClose onClose={() => setHolding(false)} />
                  <h2 id="hold-title">Hold {fromRx.number}
                    <InfoHint>
                      It stays on the worklist, marked, and can&rsquo;t be
                      dispensed until a pharmacist or a manager releases it.
                    </InfoHint>
                  </h2>
                  <div className="hold-reasons" role="radiogroup" aria-label="Why it is being held">
                    {holdReasons.map((r) => (
                      <button key={r.code} type="button" role="radio"
                              aria-checked={holdReason === r.code}
                              className={`hold-reason${holdReason === r.code ? " is-on" : ""}`}
                              onClick={() => setHoldReason(r.code)}>
                        {r.label}
                      </button>
                    ))}
                  </div>
                  <div className="field">
                    <label htmlFor="hold-note">Note</label>
                    <input id="hold-note" value={holdNote} maxLength={300}
                           onChange={(e) => setHoldNote(e.target.value)}
                           placeholder="e.g. Calling Dr Moyo about the dose" />
                  </div>
                  <div className="modal-actions">
                    <BusyButton className="btn primary" busyLabel="Holding…"
                                disabled={!holdReason} onClick={placeHold}><Pause size={14} weight="bold" /> 
                      Put on hold
                    </BusyButton>
                  </div>
                </div>
              </div>
            )}

            {/* A line's check, opened from its shield. */}
            {checking !== null && (() => {
              const idx = items.findIndex((i) => i.product.id === checking);
              if (idx < 0) return null;
              const it = items[idx];
              const c = lineChecks[it.product.id];
              const current = !!c && c.sig === basketSig;
              return (
                <LineCheckModal
                  name={lineName(it.product)}
                  schedule={it.product.schedule || 0}
                  loading={!current || c!.status === "loading"}
                  screen={current ? c!.screen ?? null : null}
                  error={current ? c!.error : undefined}
                  coverage={coverageFor(it.product.id)}
                  otherLines={items.length - 1}
                  hasPatient={!!patient}
                  ai={aiCheck}
                  aiShown={aiShown}
                  onAskAi={aiCheck.streaming ? aiCheck.stop : checkInteractions}
                  onRecheck={() => runLineCheck(it)}
                  onEdit={() => { setChecking(null); setOpenItem(idx); setEditing(idx); }}
                  onClose={() => setChecking(null)}
                />
              );
            })()}

            {/* THE DIAGNOSIS, OVER THE CELL IT BELONGS TO.
                The only piece of line metadata that is a search rather than a
                number, so it is the only one that cannot be an input the width
                of its column. Floated, because the grid it would sit inside
                scrolls and clips, and a picker cut off at the table's floor is
                a picker you cannot use. Anything outside it closes it, and so
                does Escape - the cell behind it is still legible either way. */}
            {dxPop && items[dxPop.idx]?.product.id === dxPop.id && (
              <>
                <div className="rx-dx-shade" aria-hidden="true"
                     onClick={() => setDxPop(null)} />
                <div className="rx-dx-pop" role="dialog" aria-label="Diagnosis for this line"
                     style={{ left: dxPop.x, top: dxPop.y }}
                     onKeyDown={(e) => {
                       // Handled here, so the page's own Escape - which clears
                       // the whole script when nothing is open - never sees it.
                       if (e.key === "Escape") {
                          // SPENT. `stopPropagation` alone is not the
                          // signal: modalEscape.ts sees the key in the
                          // capture phase, before this runs, and reads
                          // `defaultPrevented` afterwards.
                          e.preventDefault();
                          e.stopPropagation(); setDxPop(null);
                        }
                     }}>
                  <div className="rx-dx-pop-head">
                    <span>{items[dxPop.idx].product.name}</span>
                    <button type="button" className="rx-icon"
                            title="Close" aria-label="Close"
                            onClick={() => setDxPop(null)}>
                      <X size={14} />
                    </button>
                  </div>
                  <DiagnosisPicker autoFocus value={items[dxPop.idx].icd10_code}
                    onChange={(code) => {
                      updateItem(dxPop.idx, { icd10_code: code });
                      // Choosing one is the whole purpose of the panel, so it
                      // closes on the choice. Clearing it is not - the field
                      // cannot be left empty on a claim - so the panel stays
                      // open with the search in it.
                      if (code) setDxPop(null);
                    }} />
                  {!items[dxPop.idx].icd10_code && (
                    <p className="rx-dx-pop-note">
                      A claim line without a diagnosis is rejected by the scheme.
                    </p>
                  )}
                </div>
              </>
            )}

            {/* The full text of a truncated cell. */}
            {tip && (
              <div className={`cell-tip${tip.below ? " is-below" : ""}`} role="tooltip"
                   style={{ left: tip.x, top: tip.below ? tip.y + 34 : tip.y - 6 }}>
                <span>{tip.text}</span>
                {tip.sub && <small>{tip.sub}</small>}
              </div>
            )}

            {/* The patient box's history and details. */}
            {laneOpen === "history" && patient && (
              <PatientHistoryModal patient={patient} onClose={() => setLaneOpen(null)} />

            )}
            {laneOpen === "details" && patient && (
              <PatientCardModal patient={patient}
                                onClose={() => setLaneOpen(null)}
                                // A field typed over in the card is the lane's
                                // patient too, so the chips, the claim estimate
                                // and the finish dialog all read the new record
                                // inside the same script.
                                onSaved={setPatient}
                                // The card closes as the form opens. Both draw
                                // their own backdrop, so leaving it open would
                                // stack one dimmed sheet on another and the
                                // form would appear to float over a screen
                                // nobody can reach.
                                onEdit={() => { setLaneOpen(null); setEditPatient(true); }} />
            )}

            {/* What a lane chip stands for, in full. */}
            {(laneOpen === "repeats" || laneOpen === "insurance") && patient && (
              <div className="modal-backdrop" role="dialog" aria-modal="true"
                   aria-label={laneOpen === "repeats" ? "Repeats due" : "Medical aid standing"}
                   onClick={(e) => { if (e.target === e.currentTarget) setLaneOpen(null); }}>
                <div className={`modal disp-lane-modal${
                  laneOpen === "insurance" ? " is-standing" : ""}`}>
                  <ModalClose onClose={() => setLaneOpen(null)} />
                  <h2>
                    {laneOpen === "repeats" ? "Repeats due" : "Medical aid standing"}
                    <span className="disp-entry-of">{patient.first_name} {patient.last_name}</span>
                  </h2>
                  {laneOpen === "repeats" ? (
                    <RepeatsDue patientId={patient.id} skeleton
                                alreadyOn={items.map((i) => i.product.id)}
                                onAdd={addDueRepeat} />
                  ) : (
                    /* ONE SCROLLING BODY, NOT THREE PANELS FIGHTING FOR THE
                       HEIGHT.
                       The dialog is a fixed height and only its growing child
                       scrolls. With the funder's panel, ours and the scheme's
                       standing all sitting as direct children, the first two
                       took the room they needed and `InsuranceStanding` — the
                       only one marked as growable — absorbed every pixel that
                       was left. Adding "What we hold" left it about a hundred
                       and thirty short, so a panel with eight figures in it
                       was squashed into a strip at the bottom of the dialog
                       and scrolled inside itself.
                       Wrapped, the three stack at their natural heights and
                       the BODY scrolls, which is how every other dialog on
                       this screen behaves. */
                    <div className="ms-body">
                      {/* THEIR RECORD FIRST, OURS UNDER IT. Two different
                          questions wear the same word: "standing" above is
                          what the funder says about this membership, and the
                          panel below it is whether that scheme pays us. The
                          first is about the person at the counter and is the
                          one the card in their hand can be checked against. */}
                      <MemberRecord asked={asked} />
                      {/* AND OUR RECORD OF THE SAME CARD, CHANGED HERE.
                          Three facts, double-clicked and typed over exactly
                          as they are on the patient card - the same hook, so
                          one gesture and one save.

                          This panel is where a wrong one is FOUND: the funder
                          above has just refused a membership, and the three
                          commonest reasons are a digit out in the member
                          number, a dependant code belonging to somebody else
                          on the policy, and a sibling scheme. Reading them
                          here and having to leave for the full form to fix
                          them was the whole distance between noticing and
                          correcting.

                          `useMemberStanding` keys on the scheme and the
                          member number, so a corrected one asks the funder
                          again by itself. The panel above answers for the
                          record underneath it without anybody pressing
                          anything. */}
                      <section className="ms-record">
                        <h4>What we hold</h4>
                        {/* IN THE FUNDER'S OWN ORDER, ROW FOR ROW. Name, date
                            of birth, identity number, dependant code: the
                            same four they answer with, in the same sequence,
                            so the two lists are read down rather than hunted
                            through. The two below them are the cover itself,
                            which their panel does not repeat. */}
                        <dl>
                          <div>
                            <dt>Name</dt><dd>{cover.name}</dd>
                          </div>
                          <div>
                            <dt>Date of birth</dt><dd>{cover.dateOfBirth}</dd>
                          </div>
                          <div>
                            <dt>Identity number</dt>
                            <dd className="mono">{cover.idNumber}</dd>
                          </div>
                          <div>
                            {/* Monospaced like the funder's copy of the same
                                numbers above, because that is the whole act
                                here: reading one against the other,
                                character by character, off a card. */}
                            <dt>Dependant code</dt>
                            <dd className="mono">{cover.dependant}</dd>
                          </div>
                          <div>
                            <dt>Medical aid</dt><dd>{cover.scheme}</dd>
                          </div>
                          <div>
                            <dt>Member no.</dt>
                            <dd className="mono">{cover.memberNumber}</dd>
                          </div>
                        </dl>
                      </section>
                      <InsuranceStanding patientId={patient.id} skeleton
                                         onAddCover={() => {
                                           setLaneOpen(null); setEditPatient(true);
                                         }} />
                    </div>
                  )}
                  <div className="disp-edit-actions">
                    <span className="finish-spacer" />
                  </div>
                </div>
              </div>
            )}
          </div>

          {/* The third column is gone.
              It held three unrelated things because there was space for them: a
              second repeats list that asked the same question as the worklist
              and answered it differently (53 against 0, from a 14-day horizon
              against a 7-day one), a recent-scripts list whose "See all" linked
              to a route that does not exist, and a page of schedule rules.
              Reference material occupying a third of a console.

              None of it was actionable. Its one button posted a dispensing
              without the checking pharmacist's initials, which the server
              requires, so it returned 400 every single time it was pressed.

              Repeats now live in the worklist, which is where "what needs doing"
              already lived, and clicking one loads it into the form on the left
. Through the safety check, where the initials are captured. */}
        </div>

      {/* THE REGISTER LIVES ON ITS OWN SCREEN.
          A ninety-day copy of the dangerous drugs register used to sit here
          and take the whole middle of the tab, pushing the three steps this
          screen exists for into a strip at the top. It was also the lesser of
          two: Controlled Register in the sidebar is the same record with date
          ranges, a schedule filter, running balances and a printable document
          an inspector can be handed.

          Two screens showing one statutory record is one of them going stale.
          The link goes where the work is finished rather than duplicating it
          under the form. */}
      {needsCompliance && (
        <p className="muted small dd-register-link">
          Every hand-over is entered in the register as it is dispensed.{" "}
          <Link to="/register">Open the Controlled Register</Link> to read it,
          filter it by date or schedule, or print it.
        </p>
      )}
      {/* THE FUNCTION KEYS, AT THE FOOT OF THE WORK COLUMN.

          Inside this column rather than beside it. As a sibling of the whole
          row it was a strip under BOTH columns, which caused two faults at
          once: it could not fill its own width without running under the
          worklist, so it huddled at the left in a third of the space; and the
          worklist, sitting in the row above it, stopped short of the bottom of
          the window and left a band of empty page under the queue.

          The stylesheet already called it "the work column's footer". It
          simply was not one. Now it is: the keys spread across the column they
          belong to, and the queue reaches the floor.

          They began at the bottom of the safety band, inside a region that
          scrolls, so the strip was wherever the warnings had pushed it. The
          system this competes with runs F1 to F12 along the bottom and it does
          not move; a key strip that moves is one nobody learns. The numbers
          are theirs: Mix, WayBill, Auth, Repts, Hist, Finish. */}
      <KeyBar keys={bindings} />
      </div>

      {/* Created here, selected here, dispensed to here. A dialog that closes
          and leaves you to search for what you just made is barely better than
          the navigation it replaced. */}
      {/* THE SAME PATIENT, CHANGED WHERE THE CHANGE IS HEARD.
          A second mount of the same form rather than a second form: the
          register's pencil and this both PUT the whole record, so one of them
          growing a field and the other not is how a record loses one.

          `editing` is what turns it from a registration into an edit; without
          it the form POSTs and the pharmacy gets a duplicate patient, which is
          the exact fault its own duplicate check exists to prevent.

          What is saved comes straight back as the lane's patient, so the
          allergies chip, the cover chip, the claim estimate and the finish
          dialog are all reading the new record within the same script. That is
          the half that makes this worth having: an edit that persisted to the
          database and not to the screen in front of the dispenser would be a
          worse lie than no edit at all. */}
      {patient && (
        <PatientForm
          open={editPatient}
          editing={patient}
          initial={patientDraft}
          onClose={() => setEditPatient(false)}
          onSaved={(p) => { setPatient(p); setEditPatient(false); }}
        />
      )}
      <PatientForm
        open={newPatient}
        /* What the photograph read, where a photograph is what opened this.
           Otherwise whatever was typed into the search box, as before. */
        initial={shotDraft ?? draftFrom(patientQ)}
        /* ADDED IN THE BACKGROUND, FINISHED IN FRONT OF YOU. Null until the
           funder's answer has been written, so this is an Add; from the
           moment it is written the same dialog saves onto that record
           instead of creating a second patient with the same card. */
        editing={cardMade}
        title={cardMade ? "New patient" : undefined}
        onClose={() => {
          setNewPatient(false); setShotDraft(null);
          // Closing it is not cancelling the record - that was made the
          // moment the name was tapped. So the patient still gets chosen,
          // which is what closing used to do by never having opened.
          if (cardMade) { choosePatient(cardMade); setCardMade(null); }
        }}
        onSaved={(p) => {
          setPatient(p); clearPatients(); setShotDraft(null);
          setCardMade(null);
        }}
      />

      {altering && (
        /* THE SCRIPT ON THE SCREEN IS THE ONE BEING CORRECTED.
         *
         * Pressing Alter with a script open and being handed a search box is
         * the friction this whole dialog was built around: the thing to be
         * corrected is already on the counter in front of you. With nothing
         * open — a fresh capture, a quote, a draft that has no number yet —
         * there is no subject, and the picker is the way in. */
        /* THE PICKER HANDS THE SCRIPT TO THIS SCREEN.
         *
         * `rxId` is deliberately not passed any more. It used to mean "the
         * script on the counter is the subject, do not make them search" -
         * which was right while the correction happened inside the dialog.
         * It does not now: the dialog's job is to FIND a script, and the one
         * already open is the one case where there is nothing to find.
         *
         * `openQueued` is the same path the worklist uses, so this is not a
         * new way to load a script: same patient, same lines WITH THEIR OWN
         * ITEM IDS, same Rx number. Nothing is created, so there is no new
         * number to explain and no line that belongs to a different script.
         */
        <AlterScript onClose={() => setAltering(false)}
                     onAltered={() => setWorklistNonce((n) => n + 1)}
                     onOpenInConsole={(id, patientId) => {
                       // IN ALTERING MODE FROM HERE. Chosen through Alter, so
                       // every refusal that exists to stop a script going out
                       // a SECOND time is answering the wrong question.
                       setCorrectingRx(id);
                       void openQueued({ patient_id: patientId,
                                         prescription_id: id, schedule: 0 });
                     }} />
      )}

      {/* Correcting the shelf, from the search row or from the line editor.
          The new figure is written back into whatever is on screen — the search
          results and the basket both hold their own copy of the product — so
          nothing has to be looked up again and the dispenser carries on from
          where they were. */}
      {newMedicine && (
        <NewMedicine
          draft={newMedicine}
          onClose={() => { setNewMedicine(null); setShotAdding(null); }}
          // Straight onto the script that is already open, which is the whole
          // point of adding it from here.
          onAdded={(product) => {
            setProductQ("");
            setProductResults([]);
            // ADDED FROM A PHOTOGRAPHED LINE, so it lands with what the paper
            // said about it. `addItem` opens every line on a quantity of one
            // and no directions, which is right for a medicine somebody is
            // typing and wrong for one a script already specified.
            const from = shotAdding;
            if (from) {
              setShotAdding(null);
              void takeTheProduct(product.id, from);
            } else {
              addItem(product);
            }
          }}
          onRefused={(draft) => setNewMedicine(draft)}
        />
      )}

      {adjusting && (
        <AdjustStock
          product={adjusting}
          // Which script was on screen. A correction made while dispensing is
          // recorded against it, so the history can say so afterwards.
          prescriptionId={fromRx?.id ?? null}
          onClose={() => setAdjusting(null)}
          onAdjusted={(onHand, settled) => {
            const id = adjusting.id;
            const put = (p: Product): Product =>
              p.id === id ? { ...p, quantity_on_hand: onHand, here: onHand } : p;
            setProductResults((all) => all.map(put));
            setItems((all) => all.map((i) =>
              (i.product.id === id ? { ...i, product: put(i.product) } : i)));
            // AND THE OLD REFUSAL GOES NOW, NOT WHEN THE RE-CHECK ANSWERS.
            //
            // Reported a THIRD time, after two fixes that were both right
            // about the cause and both left this gap:
            //
            //     "it seems like the modal is not getting updated
            //     before/when we clik the 'finish' button that summons it"
            //
            // Exactly so. Correcting the stock bumps `stockSettled`, the
            // effect re-asks the server - behind a 250ms debounce, then a
            // round trip. A dispenser who corrects a line and goes straight
            // for Finish gets there first, and `blockedBecause` reads the
            // refusal recorded BEFORE the correction. The window is small,
            // and it is exactly the window a fast counter works in.
            //
            // A refusal about a figure somebody has just changed is stale the
            // moment they change it, whether or not its replacement has
            // arrived. So it is dropped here, on BOTH calls - the optimistic
            // one and the settled one - and the re-check puts it back if the
            // server still disagrees.
            //
            // NOTHING IS LET THROUGH BY THIS. The server checks the shelf
            // again when the dispensing is submitted and refuses it there;
            // `shortStock` exists to say so sooner and more kindly, not to be
            // the only one who knows. Clearing a stale line costs a worse
            // sentence in a rare case, which is the right way round.
            setShortStock((all) => all.filter((l) => l.product_id !== id));
            // The server has it now, so the shelf question is worth asking
            // again - and this is the ONLY moment at which its answer can
            // have changed. See `stockKey`.
            if (settled) setStockSettled((n) => n + 1);
          }}
        />
      )}

      <DispensaryWorklist
        reloadOn={worklistNonce}
        // Cancel straight from the queue, where the script is sitting — for
        // those who may; nobody else sees the control.
        leaving={cancelling}
        onCancel={mayCancelScript
          ? (row, lines) => openCancel({ id: row.prescription_id, number: row.rx_number,
                                         patient: row.patient, product: row.product, lines })
          : undefined}
        panel={worklistPanel}
        onPanelChange={setWorklistPanel}
        // WHO THE CONSOLE IS ON. The rail opens on what this patient has
        // had before, and falls back to the shop's own history when the
        // console is empty - which is the state it is in between scripts.
        forPatient={patient
          ? { id: patient.id,
              name: `${patient.first_name} ${patient.last_name}`.trim() }
          : null}
        onPickRepeat={(row) => {
          // Load the repeat into the form rather than dispensing it behind the
          // dispenser's back. A repeat still needs a safety check and a
          // pharmacist's initials; the shortcut this replaces skipped both and
          // was rejected by the server for exactly that reason.
          if (row.doctor_id) setDoctorId(row.doctor_id);
          api.get<Patient>(`/api/patients/${row.patient_id}`)
            .then((p) => { setPatient(p); setPatientQ(""); })
            .catch(() => toast.warn("Could not open that patient"));
          // The detail endpoint answers with an envelope — {product, batches,
          // movements, …} — not a bare product. Declaring `api.get<Product>`
          // made TypeScript agree with the wrong shape, and the item went into
          // the basket with `id: undefined`, which then asked the server for
          // /api/products/undefined/variants.
          api.get<{ product: Product }>(`/api/products/${row.product_id}`)
            .then(({ product }) => {
              setItems((current) =>
                current.some((it) => it.product.id === product.id)
                  ? current
                  : [...current, {
                      product,
                      quantity: row.quantity || 1,
                      dosage_instructions: row.dosage_instructions,
                      repeats_allowed: 0, repeat_interval_days: 30,
                      auto_refill: false, icd10_code: DEFAULT_DIAGNOSIS,
                    }]);
              toast.ok(`${product.name} loaded`);
            })
            .catch(() => toast.warn("Could not load that medicine"));
          window.scrollTo({ top: 0, behavior: "smooth" });
        }}
        onPick={(row) => openQueued(row)}
        // A SCRIPT OFF THE HISTORY OPENS LIKE A QUEUED ONE. Same loader:
        // it fetches the patient and the prescription and fills the
        // console from both, so a dispenser repeating a script does not
        // retype it. `schedule` is the queue's own sorting and means
        // nothing to a dispensed script.
        onPickPast={(row) => openQueued({ ...row, schedule: 0 })}
        // THE SAME DIALOG THE REST OF THIS PAGE USES. It already reloads
        // the rail on success - `setWorklistNonce` - which is what the
        // history watches, so a line taken back disappears from it
        // without anything new being wired.
        onUndispense={(id) => setCancelBag(id)}
        onPickDraft={(d) => {
          // A draft is a script somebody walked away from. Opening it puts the
          // patient and the lines back on screen so it can be finished rather
          // than started again beside it.
          openQueued({ patient_id: d.patient_id ?? d.patient?.id ?? null,
                       prescription_id: d.id, schedule: 0 });
        }}
      />
      </div>

      {/* THE PASSWORD PROMPT, AT THE TOP LEVEL, FOR EVERY ROUTE.
          It lived inside the prescription route's own subtree, which does not
          exist while the counter is open. So a counter sale that needed a
          supervisor asked the server, got its 428, and rendered the dialog
          into a tree nobody was looking at: the request simply hung with no
          way to answer it. Here it belongs to the screen rather than to one
          tab of it, and nothing that opens it unmounts while it is open, so
          whatever was being typed is still there afterwards. */}
      {stepUpPrompt}

      {/* WHAT THE TILL IS ASKED FOR, when the scheme left a figure with cents
          on it. At the top level for the same reason the password prompt is:
          it is raised from `createAndDispense`, which runs while the Finish
          dialog is being taken down, and a dialog rendered inside a subtree
          that is unmounting is a dialog nobody can answer.

          Answered, the dispensing carries straight on with the figure. Backed
          out of, nothing has happened yet and nothing is undone — the script
          is still on the screen. */}
      {/* THE SHORTFALL THE FUNDER ACTUALLY LEFT, after the claim has been
          captured and answered. Nothing is undone by closing it: the medicine
          has gone, the sale is waiting at the till, and the exact figure
          stands unless somebody moves it.

          `POST /api/pos/sales/{id}/rounding` refuses a figure further than the
          pharmacy allows, which is right from here - unlike the old prompt,
          this one is answered with the real number in front of the person
          answering, so a refusal is information rather than a dead end. */}
      {roundFor !== null && (
        <RoundToTill
          exact={roundFor.exact}
          offAid={roundFor.offAid}
          answered={roundFor.answered}
          who={patient ? `${patient.first_name} ${patient.last_name}`.trim() : ""}
          onDone={(to) => {
            const { saleId, said } = roundFor;
            setRoundFor(null);
            if (to === null) return;          // the exact figure stands
            // `/api/pos/sales/...`, WITH THE PREFIX, because that is where
            // the route is. It was posted to `/api/sales/{id}/rounding` -
            // which no router serves - so every rounding a pharmacist settled
            // at the dispensary 404d, the figure was never written to the
            // sale, and the till asked for the exact cents the claim left.
            // The cashier then had no coins for it. The toast said the figure
            // "could not be used", which was true and told nobody why.
            void api.post(`/api/pos/sales/${saleId}/rounding`, { to })
              .then(() => toast.ok(
                `${said || "That sale"} is ${money(to)} at the till.`))
              .catch((e) => toast.warn(errorText(
                e, "That figure could not be used, so the exact one stands.")));
          }}
          onCancel={() => setRoundFor(null)}
        />
      )}

      {/* The editor is drawn inside the console's working area above, as a
          mode of this screen. There is no dialog version of it here any more:
          two copies would drift apart at the first change. */}
    </div>
  );
}
