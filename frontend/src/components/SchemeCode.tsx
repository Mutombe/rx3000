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
  /** The standing-in code cannot be a NAPPI at all — a four-digit catalogue
   *  number in the NAPPI field, say. It LOOKS answered, and the funder rejects
   *  it exactly as it rejects a blank, so it is marked exactly as a blank is.
   *  Never said of a code the funder published or a dispenser typed. */
  doubtful?: boolean;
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
  return !known || known.origin === "none" || known.doubtful === true;
}

export function NoCodeMark({ known, scheme, onFix }: {
  known?: SchemeCode;
  scheme: string;
  onFix: () => void;
}) {
  if (!known || !unclaimable(known)) return null;
  const why = known.doubtful && known.said
    ? known.said
    : `${scheme} has no code for this medicine, so this line will be rejected.`;
  return (
    <span
      className="rx-nocode"
      role="button"
      tabIndex={-1}
      title={`${why}\n` + "Click to say what it is."}
      aria-label={`${known.doubtful
        ? "The code on this line cannot be a NAPPI"
        : `No ${scheme} code`}. This line will be rejected. Fix it`}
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
}: {
  medicalAidId: number;
  scheme: string;
  productId: number;
  productName: string;
  known?: SchemeCode;
  onSaved: () => void;
  /** One line, for the billing list, rather than a labelled field. */
  compact?: boolean;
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
  const doubtful = known?.doubtful === true;
  // ONE STATE ON THE SCREEN, because the dispenser's job is the same in both:
  // read the NAPPI off the box and type it. Two warnings that ask for the same
  // action are one warning with extra reading.
  const missing = blank || doubtful;
  const borrowed = known?.origin === "general" && !doubtful;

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

  const field = (
    <span className={`sc-field${missing ? " is-missing" : ""}`}>
      <input
        className="sc-input"
        inputMode="numeric"
        maxLength={24}
        value={typed}
        disabled={busy}
        placeholder="Not known"
        aria-label={`${scheme} code for ${productName}`}
        onChange={(e) => setTyped(e.target.value.replace(/[^0-9]/g, ""))}
        onKeyDown={(e) => {
          if (e.key === "Enter") { e.preventDefault(); void save(); }
          if (e.key === "Escape") { e.preventDefault(); setTyped(known?.code ?? ""); setOpen(false); }
        }}
        onBlur={() => void save()}
      />
    </span>
  );

  if (compact) {
    // The billing list: the code, or the reason there is none, on one line.
    if (missing && !open) {
      // Two words, because this sits in the width of the field it replaces and
      // a scheme called "AHSS Zimbabwe" would push the medicine's name off the
      // row. The whole sentence is on the control for anybody who wants it.
      return (
        <button type="button" className="sc-missing" onClick={() => setOpen(true)}
                title={doubtful && known?.said
                  ? `${known.said} Type it from the box.`
                  : `${scheme} has no code for ${productName}, so this line `
                    + "will be rejected. Type it from the box."}>
          <Warning size={12} weight="fill" /> {doubtful ? "fix code" : "add code"}
        </button>
      );
    }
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
      <span className="hint">
        {doubtful
          ? <><Warning size={12} weight="fill" /> Not a NAPPI
              <WhyMark said={`${known?.said || ""} Type it from the box.`} /></>
          : blank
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
