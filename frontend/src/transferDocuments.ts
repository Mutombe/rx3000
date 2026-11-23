/** Getting a transfer's paper, from either end, from any screen that has an id.
 *
 *  WHY THIS IS SEPARATE FROM `transferPaper.ts`
 *
 *  That file knows how the three documents LOOK. This one knows how to get
 *  the facts they need and who is allowed to ask. They were one thing for as
 *  long as there was exactly one screen that printed a transfer - the
 *  receiving branch's count sheet - and the moment the feed needed the same
 *  paper, the glue was the part that had nowhere to live.
 *
 *  THE PROBLEM THIS SOLVES, WHICH IS NOT COSMETIC
 *
 *  The feed lists notes with four fields a row: an id, a product name, what
 *  was sent and what was counted. The paper needs the stock code, the pack
 *  size, the cost and the retail on every line, plus the driver, the vehicle
 *  and the two signatures at the foot. A list endpoint that carried all of
 *  that would be sending a van's worth of pricing to draw a summary nobody
 *  has asked to print yet.
 *
 *  So the list stays thin and the document is fetched when somebody asks for
 *  it. One call, on a click, for the note they named.
 *
 *  BOTH SIDES GET BOTH DOCUMENTS, which is the point.
 *
 *  A transfer has a sender and a receiver and they argue about it later. The
 *  note says what left and who had custody; the receipt says what arrived and
 *  where the two disagree. Until now the sender could see neither - both
 *  buttons lived on the receiver's count screen - so the shop whose stock had
 *  gone was the only party with no copy of the paperwork. Each side can now
 *  take either document at any point in the note's life where it means
 *  something.
 */
import { api, currentCurrency } from "./api";
import { letterhead } from "./letterhead";
import {
  printReceiptNote, printTransferNote, type PaperLine, type PaperNote,
} from "./transferPaper";

/** The note as `transfer_notes_router._shape` returns it.
 *
 *  Named here rather than imported from a page, because two pages now read
 *  it and a type that lives in whichever screen happened to need it first is
 *  a type the other one copies. */
export interface FullNoteLine {
  id: number;
  product: string;
  stock_code?: string;
  pack_size?: number;
  sent: number;
  counted: number | null;
  cost?: number | null;
  retail?: number | null;
}

export interface FullNote {
  id: number;
  reference: string;
  status: string;
  from_branch: string;
  to_branch: string;
  station_no?: string;
  order_no?: string;
  company_reference?: string;
  notes?: string;
  driver_name?: string;
  vehicle_registration?: string;
  security_signed_by?: string;
  despatched_at?: string | null;
  counted_at?: string | null;
  raised_by?: string;
  counted_by?: string;
  lines: FullNoteLine[];
}

/** THE ONE MAPPER, so two screens cannot produce two different documents.
 *
 *  `undefined` rather than `null` for the two prices, because
 *  `transferPaper.amount` prints "no price recorded" for a missing one and a
 *  null would reach `toFixed`. A nought in a money column reads as free.
 */
export function toPaperNote(note: FullNote): PaperNote {
  const lines: PaperLine[] = note.lines.map((l) => ({
    stock_code: l.stock_code || "",
    product: l.product,
    pack_size: l.pack_size || 1,
    sent: l.sent,
    counted: l.counted,
    cost: typeof l.cost === "number" ? l.cost : undefined,
    retail: typeof l.retail === "number" ? l.retail : undefined,
  }));
  return {
    reference: note.reference,
    status: note.status,
    from_branch: note.from_branch,
    to_branch: note.to_branch,
    station_no: note.station_no || "",
    order_no: note.order_no || "",
    company_reference: note.company_reference || "",
    notes: note.notes || "",
    driver_name: note.driver_name || "",
    vehicle_registration: note.vehicle_registration || "",
    security_signed_by: note.security_signed_by || "",
    despatched_at: note.despatched_at,
    counted_at: note.counted_at,
    raised_by: note.raised_by,
    counted_by: note.counted_by,
    lines,
  };
}

/** Which documents a note can honestly produce right now.
 *
 *  NOT A PERMISSION QUESTION - a truthfulness one. A receipt note prints
 *  "sent" and "counted" side by side and summarises how many lines agree;
 *  asked for before anybody has counted, every line reads as a disagreement
 *  with nothing, which is a document that says something false about the
 *  branch that has not counted yet rather than nothing at all.
 *
 *  The transfer note is available from the moment there are lines, including
 *  while a request is still waiting to be agreed - that is exactly when a
 *  branch wants to put the list in front of somebody.
 */
export function documentsFor(note: { status: string; counted_at?: string | null;
                                     lines?: unknown[] }): {
  sent: boolean; received: boolean;
} {
  const hasLines = (note.lines?.length ?? 0) > 0;
  return {
    sent: hasLines || note.status !== "cancelled",
    received: Boolean(note.counted_at),
  };
}

/** Fetch a note and put one of its documents on paper.
 *
 *  Throws rather than toasting. The caller is a button that knows what it
 *  was trying to do and which screen it is on; a helper that handles its own
 *  errors is a helper whose failures all read the same.
 */
export async function printNoteDocument(
  noteId: number, which: "sent" | "received",
): Promise<void> {
  const note = await api.get<FullNote>(`/api/transfers/notes/${noteId}`);
  const head = await letterhead();
  const paper = toPaperNote(note);
  if (which === "sent") {
    const { symbol, decimals } = currentCurrency();
    const money = (v: number) => `${symbol}${v.toFixed(decimals ?? 2)}`;
    await printTransferNote(head, paper, money);
    return;
  }
  await printReceiptNote(head, paper);
}
