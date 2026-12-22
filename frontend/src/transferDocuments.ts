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
 *  THE THIRD DOCUMENT IS FOR A THIRD READER.
 *
 *  Asked for: "we need a downloadable GRV in our IBT items". The note and the
 *  receipt are written for the two BRANCHES - what left, and what was counted
 *  - and neither is what accounts need, which is the stock that went onto a
 *  shelf, by batch and expiry, valued. That is the goods received voucher,
 *  and it is a third page rather than three more columns on the receipt
 *  because the receipt's whole job is keeping "agreed", "differed" and "never
 *  counted" apart, and a money column buried in it is a figure nobody finds.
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
  /** What actually went on the shelf. NOT the same fact as `counted`: a line
   *  where eleven were counted against ten sent puts TEN away, because only
   *  what was sent can be received here. The voucher is the document that
   *  turns on this figure, so it is named rather than inferred. */
  on_shelf?: number;
  cost?: number | null;
  retail?: number | null;
}

/** Which of the three documents is being asked for.
 *
 *  "sent" is the sender's note, "received" the receiving branch's count, and
 *  "grv" the goods received voucher accounts file. Three names rather than
 *  two booleans: "not the receipt and not the voucher" is a state a pair of
 *  flags can express and a name cannot, and the day they disagreed the app
 *  would ask for one document and save it under the other's name. */
export type TransferDocument = "sent" | "received" | "grv";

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
                                     lines?: { on_shelf?: number }[] }): {
  sent: boolean; received: boolean; grv: boolean;
} {
  const hasLines = (note.lines?.length ?? 0) > 0;
  // A VOUCHER FOR NOTHING IS A FALSE DOCUMENT. Counted, and none of it
  // arrived: there is no stock to post and a page totalling nought would be
  // filed as a receipt of nought rather than read as "nothing came". The
  // receipt still says what was counted, which is the true document there.
  //
  // Only where the lines are to hand. The feed carries them thin and does
  // not know what went on a shelf, so there the button shows and the server
  // says why in words - which is the same bargain the note itself makes.
  const wentOnAShelf = hasLines
    ? note.lines!.some((l) => (l.on_shelf ?? 0) > 0)
    : true;
  return {
    sent: hasLines || note.status !== "cancelled",
    received: Boolean(note.counted_at),
    grv: Boolean(note.counted_at) && wentOnAShelf,
  };
}

/** WHERE EACH OF THE TWO DOCUMENTS LIVES, AS A FILE.
 *
 *  Asked for: "the transfer note should be downloadable not printed, goes
 *  the same for the reciept". An IBT note travels with a driver between two
 *  shops and is argued about weeks later in a third place, so what the
 *  branches need is the file - to attach, to send on, to keep. Printing left
 *  them scanning their own document back in to send it.
 *
 *  The PDF is built on the SERVER, by `services/transfer_pdf`, from the same
 *  `_shape` this screen is given. That is the pattern the account statement
 *  already follows, and the reason is the same: a document assembled from a
 *  second calculation is a document that eventually disagrees with the
 *  system that produced it.
 *
 *  Named here rather than in the two screens that press it, because there are
 *  two of them - the feed and the count screen - and a path written out at
 *  each call site is a path that gets changed in one of them.
 */
export function noteFilePath(noteId: number,
                             which: TransferDocument): string {
  const file = { sent: "note.pdf", received: "received.pdf",
                 grv: "grv.pdf" }[which];
  return `/api/transfers/notes/${noteId}/${file}`;
}

/** What to call it while it is being fetched, in the words on the button. */
export function noteFileCalled(which: TransferDocument): string {
  return { sent: "the IBT note", received: "the receipt",
           grv: "the goods received voucher" }[which];
}

/** What to save it as if the server's own name does not survive the trip.
 *
 *  IT DID NOT, FOR THE WHOLE LIFE OF THIS FEATURE. `Content-Disposition` is
 *  not a simple response header, so a browser hides it from cross-origin
 *  JavaScript unless the API lists it in `expose_headers` - and this API did
 *  not. `fetchFile` fell through to its last resort, the button's own label
 *  with the spaces hyphenated, and an IBT note saved as "the-IBT-note" with
 *  NO EXTENSION. Windows will not open that, and it reads as a corrupt file
 *  rather than as a naming fault: "I don't understand the format of the IBT
 *  notes and receipts, why don't you just make them PDFs". They were PDFs.
 *
 *  The API exposes the header now, so the server's name - which carries the
 *  reference, and is the better one - comes through. This stays as the
 *  belt: a proxy that strips the header, or an older API behind a newer
 *  app, must not produce an extensionless file again. */
export function noteFileFallback(reference: string,
                                 which: TransferDocument): string {
  const safe = (reference || "transfer").replace(/[^\w.-]+/g, "-");
  // The same three words the server puts in `Content-Disposition`, so a
  // proxy that strips the header does not change what the file is called.
  const kind = { sent: "note", received: "received", grv: "grv" }[which];
  return `${safe}-${kind}.pdf`;
}

/* `printNoteDocument` WAS HERE, and it is gone rather than kept beside
   the download. It fetched the note, built the letterhead and rendered
   one of the two documents in the browser for the print dialogue - the
   whole of what was asked to change. Keeping it would leave two
   renderers for one document, which is the drift `services/transfer_pdf`
   was written to avoid, and the dead one is the one somebody copies.
   The imports it needed - `letterhead`, `currentCurrency`,
   `printTransferNote`, `printReceiptNote` - went with it. */
