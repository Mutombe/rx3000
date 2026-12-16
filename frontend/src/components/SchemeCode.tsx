/** What the funder calls this medicine, where the dispenser can fix it.
 *
 *  A claim line is adjudicated on a NAPPI code. The funder matches the code,
 *  not the name: a line with none is rejected outright, and the pharmacy finds
 *  out weeks later in a remittance, when the medicine is gone and so is the
 *  patient. Cimas publishes a list; most schemes never say anything, and none of
 *  them tell a pharmacy when a code changes.
 *
 *  Three rules decide everything here, and the first is the one that keeps the
 *  screen simple:
 *
 *  1. **It only exists when there is a scheme.** On a cash script — most of them
 *     — the code is nowhere at all. Nothing to read, nothing to skip past.
 *  2. **Silence when it is known, a mark when it is not.** A column of codes
 *     that are nearly always right is a column nobody reads. What earns space is
 *     the line that will be rejected.
 *  3. **Fixing it teaches the catalogue.** The code is the same on every script
 *     that medicine will ever appear on, so it is kept against the product and
 *     the next dispenser is answered — the way an unrecognised barcode is.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { Info, Warning } from "@phosphor-icons/react";
import { api, errorText } from "../api";
import { useToast } from "./Toast";

/** What the national code book offers for one medicine.
 *
 *  `confidence` is how much it rests on, strongest first: "confirmed" where
 *  the book's name match lands on the code the medicine already carries once
 *  its leading zeros are put back - two answers from different starting
 *  points - then name-and-strength, then name alone, then "several", which is
 *  shown and never picked because those are pack sizes the name cannot tell
 *  apart.
 */
export interface Suggestion {
  product_id: number;
  confidence: "confirmed" | "name and strength" | "name" | "several" | "nothing";
  codes: string[];
  says: { code: string; descriptions: string[]; listed_by: string[] }[];
  said: string;
}

export interface SchemeCode {
  product_id: number;
  code: string;
  /** "scheme" — this funder's own; "general" — the pharmacy's NAPPI standing
   *  in; "none" — nothing, and the claim line will be rejected. */
  origin: "scheme" | "general" | "none";
  source: string;
  set_by: string;
  updated_at: string;
  /* `doubtful` was here - whether the code could be a NAPPI by its length.
     Removed with the rule that set it: on this production estate four-digit
     codes appear in APPROVED claims 69% of the time against 45% for six-digit
     ones, and 5,875 of the catalogue's own entries are four digits, so it
     marked most of the shop. The server no longer sends it. */
  /** Why, in the words to show the dispenser. */
  said?: string;
}

/** Every line's code in one call, refreshed when the basket or the scheme moves.
 *
 *  One request for the basket rather than one per line: this is read while a
 *  script is being typed, and a round trip a line on the dispensary screen is
 *  the difference between a list that keeps up and one that flickers.
 */
export function useSchemeCodes(medicalAidId: number | null, productIds: number[]) {
  const [codes, setCodes] = useState<Record<number, SchemeCode>>({});
  const key = `${medicalAidId ?? ""}|${productIds.join(",")}`;

  const reload = useCallback(async () => {
    if (!medicalAidId || productIds.length === 0) { setCodes({}); return; }
    try {
      const said = await api.post<{ codes: SchemeCode[] }>("/api/scheme-codes", {
        medical_aid_id: medicalAidId, product_ids: productIds,
      });
      const next: Record<number, SchemeCode> = {};
      for (const row of said.codes || []) next[row.product_id] = row;
      setCodes(next);
    } catch {
      // A code that cannot be read must never stop anybody dispensing. It
      // simply does not appear, and the claim carries what the server decides.
      setCodes({});
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  useEffect(() => { void reload(); }, [reload]);
  return { codes, reload };
}

/** Save a code against a medicine for this funder, for good. */
export async function rememberCode(medicalAidId: number, productId: number, code: string) {
  return api.put<SchemeCode & { message?: string }>(
    `/api/scheme-codes/${medicalAidId}/${productId}`, { code });
}

/** The mark on a script line that will be rejected as it stands.
 *
 *  Drawn when the line cannot be claimed as it stands, which is TWO cases and
 *  not one: no code at all, or a standing-in code that cannot be a NAPPI. A
 *  line on the pharmacy's own NAPPI where that NAPPI could be one is not
 *  marked — it has a code, the claim will carry it, and a warning that fires on
 *  the ordinary case is a warning people learn to look past.
 *
 *  The second case is the expensive one. At one pharmacy on this installation
 *  6,078 of 7,833 coded products carry a four-digit catalogue number in the
 *  NAPPI field. Those lines read as answered on every screen, and the funder
 *  answered them "Drug/Tariff code/ICD not found".
 */
/** The reasoning, one hover away, so a field keeps its one line.
 *
 *  `data-tip` is all this needs: the application mounts one Tooltips listener
 *  that adopts anything carrying it, so there is no popover to wire up and no
 *  second tooltip fighting the browser's own.
 */
export function WhyMark({ said }: { said: string }) {
  if (!said.trim()) return null;
  return (
    <button type="button" className="why-mark" data-tip={said}
            aria-label={said} onClick={(e) => e.preventDefault()}>
      <Info size={12} weight="fill" />
    </button>
  );
}

export function unclaimable(known?: SchemeCode) {
  // A code is there or it is not. `doubtful` used to be read here too - a
  // length rule that marked 5,875 of the catalogue's own entries, while the
  // production claim log shows four-digit codes approved MORE often than
  // six-digit ones. It is gone; see `services/scheme_codes.nappi_shaped`.
  return !known || known.origin === "none";
}

/** The mark on a line carrying OUR number rather than the funder's.
 *
 *  WHY THIS IS A SECOND MARK AND NOT THE SAME ONE.
 *
 *  `NoCodeMark` means "this will be rejected" and is red. A line standing on
 *  the pharmacy's own catalogue number is not that: it has a code, the claim
 *  carries it, and most of the time it is paid. It is simply more likely to
 *  come back about the code - measured over every claim CareXpress has filed,
 *  16 December 2026:
 *
 *      a code the funder published     819 lines    28 complaints   3.4%
 *      our own catalogue number        415 lines    65 complaints  15.7%
 *
 *  Four and a half times, and every "A21 Drug/Tariff code/ICD not found" bar
 *  one sits on our own number. 214 of the 767 (scheme, medicine) pairs this
 *  pharmacy has claimed go out that way, and the screen said nothing at all.
 *
 *  SO IT IS QUIET, DELIBERATELY. It marks about a quarter of claim lines, and
 *  a red warning on a quarter of the work is a warning people learn to look
 *  past - which is how the length rule that stood here before stopped working
 *  and had to be taken out. This is ink, not alarm: it says whose number the
 *  line is carrying, and pressing it is how somebody who has the box in their
 *  hand fixes it for everybody, for good.
 */
export function BorrowedCodeMark({ known, scheme, onFix }: {
  known?: SchemeCode;
  scheme: string;
  onFix: () => void;
}) {
  if (!known || known.origin !== "general") return null;
  const why =
    `${scheme} has not told us what they call this medicine, so the claim `
    + `carries this pharmacy's own number (${known.code}). It is usually `
    + `paid; it is also four times more likely to come back about the code.`;
  return (
    <span
      className="rx-ourcode"
      role="button"
      tabIndex={-1}
      title={`${why}\nClick to say what ${scheme} call it.`}
      aria-label={`Our own code for ${scheme}, not theirs. Correct it`}
      onClick={(e) => { e.stopPropagation(); onFix(); }}
    >
      {known.code}
    </span>
  );
}

export function NoCodeMark({ known, scheme, onFix }: {
  known?: SchemeCode;
  scheme: string;
  onFix: () => void;
}) {
  if (!known || !unclaimable(known)) return null;
  // One reason, because there is now one cause: nothing has been said. The
  // other branch was a code the length rule disbelieved, and that rule is
  // gone - see `services/scheme_codes.nappi_shaped`.
  const why =
    `${scheme} has no code for this medicine, so this line will be rejected.`;
  return (
    <span
      className="rx-nocode"
      role="button"
      tabIndex={-1}
      title={`${why}\n` + "Click to say what it is."}
      aria-label={`No ${scheme} code. This line will be rejected. Fix it`}
      onClick={(e) => { e.stopPropagation(); onFix(); }}
    >
      <Warning size={13} weight="fill" />
    </span>
  );
}

/** The field itself: read it, correct it, and it is kept for everybody.
 *
 *  Used in the line editor, where the dispenser is holding the box, and on the
 *  billing step, where the claim is about to go.
 */
export default function SchemeCodeField({
  medicalAidId, scheme, productId, productName, known, onSaved, compact,
  autoFocus,
}: {
  medicalAidId: number;
  scheme: string;
  productId: number;
  productName: string;
  known?: SchemeCode;
  onSaved: () => void;
  /** One line, for the billing list, rather than a labelled field. */
  compact?: boolean;
  /** Start here. The billing list passes it to the FIRST line with no code,
   *  so a dialog that opens with something to type opens with the cursor in
   *  it. Nothing is passed when every line already has one, and then nothing
   *  is focused - a dialog that takes the cursor for a field nobody needs is
   *  a dialog that has to be clicked out of. */
  autoFocus?: boolean;
}) {
  const toast = useToast();
  const [typed, setTyped] = useState(known?.code ?? "");
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState(false);
  /** WHAT THE NATIONAL CODE BOOK OFFERS, when there is nothing to show.
   *
   *  The dispenser still reads the code off the box - that is the authority
   *  and it is what this field has always asked for. What the book saves is
   *  typing six digits from memory when the box is not in front of you, which
   *  is most of a repeat. Offered with what it rests on, because the book
   *  cannot tell a 10ml syringe from a box of needles and says so.
   */
  const [book, setBook] = useState<Suggestion | null>(null);

  useEffect(() => { setTyped(known?.code ?? ""); }, [known?.code, productId]);

  const blank = !known || known.origin === "none";
  /* `doubtful` was read here - a code the length rule said could not be a
     NAPPI. It is gone, measured rather than argued: on the production estate
     four-digit codes are in APPROVED claims 69% of the time against 45% for
     six-digit ones, and 5,875 of this catalogue's entries are four digits, so
     the rule marked most of the shop and was wrong about nearly all of it.
     See `services/scheme_codes.nappi_shaped`. */
  const missing = blank;
  const borrowed = known?.origin === "general";

  /* ASKED ONLY WHEN IT IS WANTED: when this line has no usable code AND the
     dispenser has the field open. An ordinary line, which is most of them,
     costs no request at all, and a basket of eight does not fetch eight
     proposals nobody will read. */
  useEffect(() => {
    if (!missing || (!open && !compact)) { return; }
    let live = true;
    api.get<Suggestion>(`/api/scheme-codes/suggest/${productId}`)
      .then((s) => { if (live) setBook(s); })
      // A book we could not reach is not a book that says nothing. Left null,
      // so the field asks for the code off the box exactly as it always did.
      .catch(() => { if (live) setBook(null); });
    return () => { live = false; };
  }, [productId, missing, open, compact]);

  /** What was last sent, so blur does not send it again.
   *
   *  THIS FIELD SAVED TWICE, AND THE SECOND ONE 500ed.
   *
   *  Enter saves, and the success then closes the field - which blurs it,
   *  which saves. `busy` did not stop it: the flag is false again by the time
   *  blur arrives, and the guard below compared against `known`, a prop that
   *  has not refreshed yet, so the new code still looked like a change. Where
   *  the two requests overlapped they both inserted, one lost the unique
   *  constraint, and the counter got a success toast and "Something went
   *  wrong at our end" about the same keystroke.
   *
   *  The server no longer breaks on the race - see `scheme_codes.remember` -
   *  but the second request should not be made at all. It is the same
   *  sentence said twice to somebody who typed once.
   */
  const sent = useRef<string | null>(null);

  async function take(code: string) {
    setTyped(code);
    // Tapping the book's offer closes the field too, so this is the same
    // double-send as Enter and is marked the same way before it goes.
    if (busy || sent.current === code.trim()) return;
    sent.current = code.trim();
    setBusy(true);
    try {
      const said = await rememberCode(medicalAidId, productId, code);
      toast.ok(said?.message || `${scheme} will be billed ${code} for ${productName}.`);
      onSaved();
      setOpen(false);
    } catch (e) {
      toast.error(errorText(e));
      setTyped(known?.code ?? "");
      sent.current = null;
    } finally {
      setBusy(false);
    }
  }


  async function save() {
    const next = typed.trim();
    if (next === (known?.code ?? "").trim()) { setOpen(false); return; }
    // Already sent, or being sent. Either way it is said.
    if (busy || sent.current === next) { setOpen(false); return; }
    sent.current = next;
    setBusy(true);
    try {
      const said = await rememberCode(medicalAidId, productId, next);
      toast.ok(said?.message || `${scheme} will be billed ${next} for ${productName}.`);
      onSaved();
      setOpen(false);
    } catch (e) {
      toast.error(errorText(e));
      setTyped(known?.code ?? "");
      // It did not land, so it is not sent. Retyping the same digits must be
      // allowed to try again.
      sent.current = null;
    } finally {
      setBusy(false);
    }
  }

  /* WHAT THE BOOK OFFERS, under the field.
     Only ONE code is ever offered as a tap, and only where the book rests on
     more than a coincidence. "several" is deliberately not tappable: those are
     the pack sizes of one medicine, and which pack this shelf line is cannot
     be read off its name - so it says so and sends the dispenser to the box,
     which is what it would have had to do anyway. */
  const offer = book && book.codes.length === 1
    && (book.confidence === "confirmed"
        || book.confidence === "name and strength"
        || book.confidence === "name")
    ? book : null;
  /* AND IN THE BILLING LIST, ONLY THE OFFER IS DRAWN.
     The "several codes" sentence is four lines of prose, and the billing list
     gives it a column about 130px wide. It wrapped to nine lines, shoved
     "Erythromycin 250mg" sideways, and made the one row a dispenser can do
     nothing about the loudest thing in the dialog — while the two rows that
     DO want a tap, "add code", sat quietly underneath it.

     It is the same mistake, in the same column, that the note a few lines
     below this one already records about "the shop's own": a caption on a row
     in a narrow list is a caption nobody reads and everybody has to look past.
     So the sentence goes where that one went — onto the control's title — and
     the list keeps the short tappable offer, which is the only part of this
     that is an action. */
  const fromTheBook = missing && book && (offer || !compact) && (
    <span className={`sc-book${offer ? "" : " is-note"}`}>
      {offer ? (
        <>
          <button type="button" className="sc-take" disabled={busy}
                  title={book.said}
                  onClick={() => void take(offer.codes[0])}>
            Use {offer.codes[0]}
          </button>
          <span className="sc-book-what">
            {book.says[0]?.descriptions[0] ?? "from the national code book"}
            {book.says[0]?.listed_by?.length
              ? ` · ${book.says[0].listed_by.join(", ")}`
              : ""}
          </span>
        </>
      ) : (
        <span className="sc-book-what">{book.said}</span>
      )}
    </span>
  );

  /** The next code field on this list with nothing in it.
   *
   *  Enter goes there, so a dialog with three codes to type is three numbers
   *  and three Enters and never a click. Found in the DOM rather than plumbed
   *  through a prop, because what counts as "next" is the order the list is
   *  drawn in and nothing else knows that.
   */
  function goToTheNextEmptyOne(from: HTMLInputElement) {
    const list = from.closest(".fin-code-list") ?? document;
    const all = Array.from(
      list.querySelectorAll<HTMLInputElement>("input.sc-input"));
    const here = all.indexOf(from);
    // The ones after this first, then round to the start, so somebody who
    // began in the middle is still shown the ones above before being let go.
    const order = [...all.slice(here + 1), ...all.slice(0, Math.max(0, here))];
    const next = order.find((el) => !el.value.trim() && !el.disabled);
    if (next) next.focus();
    else from.blur();
  }

  const field = (
    <span className={`sc-field${missing ? " is-missing" : ""}`}>
      <input
        className="sc-input"
        inputMode="numeric"
        maxLength={24}
        value={typed}
        disabled={busy}
        autoFocus={autoFocus}
        // "Not known" was here. A placeholder is a sentence sitting in the
        // box: on a row whose code is known it is never seen, and on one
        // where it is not, an empty box already says so. The field reads as
        // the number, or as nothing.
        placeholder=""
        aria-label={`${scheme} code for ${productName}`}
        onChange={(e) => setTyped(e.target.value.replace(/[^0-9]/g, ""))}
        onKeyDown={(e) => {
          if (e.key === "Enter") {
            e.preventDefault();
            const box = e.currentTarget;
            void save().then(() => goToTheNextEmptyOne(box));
          }
          if (e.key === "Escape") { e.preventDefault(); setTyped(known?.code ?? ""); setOpen(false); }
        }}
        onBlur={() => void save()}
      />
    </span>
  );

  if (compact) {
    /* THE FIELD IS ALWAYS THE FIELD.
     *
     * A line with no code used to draw a button reading "add code" or "fix
     * code", which had to be clicked before anything could be typed into the
     * box it was standing in front of. Reported from the counter:
     *
     *     "stop putting 'FIX CODE' on top of the code field, [in the PAY &
     *     DISPENSE] modal, the number should show if its in or show empty
     *     field if not in, thats all we dont have to double click to use
     *     that field, and if the modal open while one of the fields has no
     *     code, it should be in focus and it should proceed to the next
     *     empty one when we fill and press enter"
     *
     * So: the number, or an empty box. The first empty one takes the cursor
     * as the dialog opens, and Enter walks to the next empty one. What the
     * button carried is not lost - `is-missing` still colours the box, and
     * how many lines the funder cannot identify is in the panel's heading,
     * where it does not cost a row its shape.
     */
    return (
      <span className="sc-compact">
        {/* "the shop's own" was here, beside the code.
            It is true - this is the pharmacy's NAPPI standing in because the
            scheme has published none - and on a 180px column it wrapped to
            three lines, pushing the medicine's name sideways and making the
            row that needs attention look like the row that does not. The fact
            is kept where there is room for it: on the field's own title, and
            in the mark that appears when a code CANNOT be claimed. A caption
            on every ordinary line is a caption nobody reads. */}
        <span className="sc-field-wrap" title={
          // What the book found, where there is room for a sentence. The list
          // itself has none, and this is the one place it can be read without
          // costing the row its shape.
          (book && !offer && book.said) || (borrowed
            ? "The pharmacy's own NAPPI, standing in. No code has been "
              + "published or typed for this scheme."
            : undefined)}>
          {field}
        </span>
        {fromTheBook}
      </span>
    );
  }

  return (
    <div className="field sc-line">
      <label htmlFor={`sc-${productId}`}>{scheme} code</label>
      {field}
      {fromTheBook}
      {/* THE SENTENCE WAS THREE LINES UNDER A ONE-LINE FIELD.
          "20299 is the pharmacy's catalogue number, not a NAPPI - a funder
          cannot identify the medicine from it and will reject the line. The
          NAPPI is on the box." All of that is true and all of it is needed
          the first time somebody meets it; by the tenth line of a script it
          is prose to read past, and it pushed Repeats and Duration off the
          screen. The verdict stays visible in four words, and the reasoning
          is on the mark beside it. */}
      {/* "Not a NAPPI" was the first branch here, on a code the length rule
          disbelieved. Gone with the rule: short codes are approved more often
          than long ones on this estate, so the mark was wrong about most of
          the lines it appeared on, and a mark that is usually wrong teaches
          people to look past the one that is right. */}
      <span className="hint">
        {blank
          ? <><Warning size={12} weight="fill" /> No {scheme} code
              <WhyMark said={`${scheme} cannot identify this medicine from `
                + `what is on this line, so the claim line is rejected. `
                + `The code is on the box.`} /></>
          : borrowed
            ? <>The pharmacy's own NAPPI, standing in
                <WhyMark said={`This is the pharmacy's own NAPPI rather than `
                  + `${scheme}'s. It will be sent as it is. Type ${scheme}'s `
                  + `own code over it if theirs differs.`} /></>
            : <>Kept for every script{known?.set_by ? `, set by ${known.set_by}` : ""}
                {known?.source ? ` · ${known.source}` : ""}</>}
      </span>
    </div>
  );
}
