/** The frame every detail page shares: trail, heading, key figures, panels.
 *
 *  Twelve records went from having no page at all to having one, and twelve
 *  hand-rolled layouts would have drifted apart inside a fortnight — different
 *  breadcrumb wording, different loading behaviour, three ideas about where the
 *  back link goes. The frame is here so each page is only the part that differs.
 *
 *  It handles the three states a record page is actually in — loading, failed,
 *  and loaded — because the failure state is the one that gets forgotten, and a
 *  blank screen with a toast that has already faded tells nobody anything.
 */
import type { ReactNode } from "react";
import Breadcrumbs, { Crumb } from "./Breadcrumbs";
import InfoHint from "./InfoHint";
import CopyNumber from "./CopyNumber";
import JitValue, { type Editable } from "./JitValue";
import type { Change } from "../editable";
import { Block } from "./Skeleton";
import { Highlights } from "./record";
import { labelTone } from "../entityTone";

export interface Fact {
  label: string;
  value: ReactNode;
  hint?: ReactNode;
  /** "ok" | "warn" | "bad" — for a figure that is the wrong way round.
   *
   *  Sparingly. If every highlight is coloured then none of them is, and the
   *  one that means somebody must act today stops being findable. */
  tone?: string;
}

/** An identifier: what this record IS, as against how it is doing.
 *
 *  WHY THIS IS NOT `facts`, AND NOT THE SUBTITLE
 *
 *  A patient's header read "PT260900073 · DOB 03 Mar, 1979 · 07719116611 ·
 *  AHSS Zimbabwe #HD-1166 · 0 loyalty pts": five different kinds of fact run
 *  together in one grey line with dots between them, which is a sentence to
 *  be read rather than a set of fields to be scanned. Nothing said which
 *  number was the profile number, so the eye had to parse the format of each
 *  one to find out.
 *
 *  These are not `facts` either. Facts are the figures a record is judged by
 *  and they get the big strip; an identifier is how somebody finds or quotes
 *  the record, and it belongs with the name.
 */
export interface Meta {
  label: string;
  value: ReactNode;
  /** A code, an account number, a barcode: set in the monospace face so the
   *  digits line up and a transposed pair is visible. */
  mono?: boolean;
  /** CHANGE IT HERE, RATHER THAN GOING TO FIND A FORM.
   *
   *  To correct a telephone number you went back to the list, searched for the
   *  record again, clicked Edit, found the field in a form of thirty, saved,
   *  and navigated back to where you already were — six steps to change eleven
   *  digits that were on the screen in front of you. An identifier is exactly
   *  the kind of fact that turns out to be wrong while somebody is looking at
   *  it, because it is the kind people read out and check.
   *
   *  Given here, the value takes a double-click and the right control for what
   *  it is. Left out, it is read-only exactly as before, so no page changes
   *  until it asks to. See JitValue. */
  edit?: Editable;
  /** THE SAME, WITH THE SERVER DECIDING WHAT THE FACT IS.
   *
   *  `edit` above makes the page state the label, the control and the save.
   *  That is four decisions per field on forty eight record pages, and the
   *  fourth one -- may this person change this -- was being answered in the
   *  browser, where it is a second opinion about a permission the server holds.
   *
   *  This names the record and the field and nothing else. See `editable.ts`.
   *  Prefer it; `edit` stays for the facts that are not plain columns on a
   *  record. */
  change?: Change;
}

export default function RecordPage({
  trail, eyebrow, title, subtitle, meta, facts, error, loading, actions,
  copy, children,
}: {
  trail: Crumb[];
  /** What kind of thing this is — "Supplier", "Claim", "Batch". */
  eyebrow: string;
  title: ReactNode;
  subtitle?: ReactNode;
  /** THE NUMBER THIS RECORD IS QUOTED BY, so it can be taken.
   *
   *  An Rx number, an invoice number, a claim reference: the title of a record
   *  page is usually the string somebody is about to paste somewhere else, and
   *  on every one of these pages it had to be retyped by eye.
   *
   *  Handled here rather than by each page passing a button inside `title`,
   *  because of the one thing that goes wrong when a page does it itself: the
   *  button in front of the name pushes the name right and leaves the record
   *  type above it and the subtitle below it on the old edge, so a header
   *  that lined up stops lining up. The gutter belongs to the whole identity
   *  block — type, name, subtitle, identifiers — and the button hangs in it,
   *  level with the name. The gutter is held open from the first frame, so
   *  nothing moves when the number arrives. */
  copy?: { value?: string | null; what?: string };
  /** How this record is identified and quoted. Four or five at most: past
   *  that it stops being a header and becomes the record. */
  meta?: Meta[];
  /** The handful of numbers worth reading before anything else. */
  facts?: Fact[];
  error?: string;
  loading?: boolean;
  actions?: ReactNode;
  children?: ReactNode;
}) {
  if (error) {
    return (
      <>
        <Breadcrumbs trail={trail} />
        <div className="alert error">{error}</div>
        <p data-said className="muted">
          Nothing was loaded for this record. It may have been deleted, or the
          connection dropped on the way.
        </p>
      </>
    );
  }
  /* A RECORD PAGE IS NOT A DIFFERENT PAGE WHILE IT LOADS.
   *
   * This used to hand the whole header and body to `DetailSkeleton`, which
   * drew the trail and the record type for real and then two grey cards where
   * the record goes. So the page arrived as one shape and was replaced by
   * another: the identifiers, the highlights, the panel titles and the actions
   * all appeared at once, on twenty eight record pages.
   *
   * The frame is the same frame now, loaded or not. Three things on it are
   * genuinely unknown before the answer comes back, and those three pulse: the
   * record's name, its subtitle, and the values beside the identifier labels.
   * Everything else — the trail, the type, the labels themselves, the actions,
   * the cards below — is drawn at once because it was always known. */
  return (
    <>
      <Breadcrumbs trail={trail} />
      <div className="page-head rp-head">
        {/* ONE LEFT EDGE.
            The breadcrumb, the record type, the name, the identifiers and
            every card below all start at the same pixel. A product page put
            an avatar beside the title, which indented the name 58px further
            in than the trail above it and the card beneath it, and nothing
            on the screen lined up with anything else. */}
        <div className={`rp-ident${copy ? " has-copy" : ""}`}>
          {copy && (
            <CopyNumber value={copy.value} what={copy.what ?? "number"}
                        className="rp-copy" />
          )}
          {/* The record type, in its family colour. The word above a record
              page is where somebody confirms what they are looking at. */}
          <div className={`eyebrow ${labelTone(eyebrow)}`.trim()}>{eyebrow}</div>
          <h1>{loading ? <Block w="18ch" h="1em" className="sk-val" /> : title}</h1>
          {/* The subtitle's line is held open whether or not there is one yet,
              so the identifiers below do not move when it arrives. */}
          {(loading || subtitle) && (
            <div className="sub">
              {loading ? <Block w="26ch" h="1em" className="sk-val" /> : subtitle}
            </div>
          )}
          {meta && meta.length > 0 && (
            <dl className="rp-meta">
              {meta.map((m) => (
                <div key={m.label}>
                  {/* The label is written down by the caller and is the same
                      for every record of this kind. Only its value waits. */}
                  <dt>{m.label}</dt>
                  <dd className={m.mono ? "mono" : undefined}>
                    {loading
                      ? <Block w="8ch" h="1em" className="sk-val" />
                      : <JitValue edit={m.edit} change={m.change}>
                          {m.value}
                        </JitValue>}
                  </dd>
                </div>
              ))}
            </dl>
          )}
        </div>
        {/* GROUPED, NOT SPREAD.
            `.page-head` lays its children out with space between them, so a
            page passing three actions got them scattered across the width
            with the first one stranded in the middle of the header. Wrapped
            here rather than in each caller, because every record page wants
            the same thing and none of them should have to know this. */}
        {actions && <div className="page-actions">{actions}</div>}
      </div>
      {facts && facts.length > 0 && <Highlights items={facts} />}
      {children}
    </>
  );
}

/** A card with a heading and, when there is nothing in it, a reason. */
export function Panel({ title, hint, count, empty, children, aside, slim,
                        className = "" }: {
  title: string;
  /** What this section is, one hover away rather than a standing paragraph
   *  under the heading. See components/InfoHint for what does NOT go here:
   *  anything somebody needs in order not to make a mistake stays on screen. */
  hint?: ReactNode;
  count?: number;
  /** Said when the panel has nothing — never left blank. */
  empty?: ReactNode;
  children?: ReactNode;
  aside?: ReactNode;
  /** AN EMPTY SECTION IS A SENTENCE, NOT A ROOM.
   *
   *  The standing empty state is fourteen rems tall, which is right for a
   *  screen whose whole job is that one list and wrong for a section further
   *  down a record. On a dispensing with no claim and nothing else on the
   *  script, two of those stood one above the other: five hundred pixels of
   *  white holding two sentences, and the page read as broken rather than as
   *  quiet. With this the sentence takes the height of a sentence. */
  slim?: boolean;
  /** An extra class on the card, for a caller that has to place
   *  the panel in a layout of its own - the quotation preview sits
   *  beside the editor rather than under it. */
  className?: string;
}) {
  const bare = count === 0;
  return (
    <div className={`card${className ? " " + className : ""}`}>
      <div className="card-head">
        <h3>{title}
          {hint ? <InfoHint label={`What "${title}" is`}>{hint}</InfoHint> : null}
          {count !== undefined && count > 0 && (
            <span className="badge muted">{count}</span>)}</h3>
        {aside}
      </div>
      {bare
        ? <div className={`empty${slim ? " is-slim" : ""}`}>
            <p>{empty ?? "Nothing here yet."}</p>
          </div>
        : children}
    </div>
  );
}
