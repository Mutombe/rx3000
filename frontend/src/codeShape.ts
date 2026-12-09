/** Whether what landed in a box is a scanned code or somebody searching.
 *
 *  ONE FIELD, AND IT WORKS OUT WHICH.
 *
 *  A wedge scanner types its digits into whatever has the cursor and presses
 *  Enter. A person looking for a medicine types letters and reads the list as
 *  it narrows. Those are the same gesture into the same box, and the only
 *  thing that tells them apart is the shape of what arrived — so the box can
 *  be one box, and nothing has to be chosen, switched or aimed at first.
 *
 *  That is why the inventory screen no longer carries a scan bar above its
 *  search bar: two fields, stacked, one of which was wrong for whatever the
 *  operator was about to do.
 *
 *  WHERE THIS RULE IS ASKED. Only on Enter, never while typing. Every
 *  keystroke narrows the list; pressing Enter on something code-shaped
 *  resolves it as a pack. Pressing Enter on a name does nothing, which is
 *  what it should do — resolving "amoxicillin" against the catalogue's
 *  barcodes would miss, and a miss offers to create a product.
 *
 *  Kept in one file because both the dispensary bench and the inventory
 *  screen ask it, and two copies of this would be two answers to "is this a
 *  barcode" on two screens that must behave the same way.
 */

/** ASCII 29, the GS1 group separator, written as an escape rather than
 *  pasted in. A control character sitting invisibly in source is a thing
 *  nobody can see, review or grep for — `qa/no-control-character-hides-in-
 *  source.py` exists because of that class of bug. */
const GROUP_SEPARATOR = "\x1d";

export function looksLikeCode(text: string): boolean {
  const t = text.trim();
  // A GS1 string announces itself: an application identifier, the symbology
  // identifier a scanner prefixes, or the separator between its fields.
  if (t.startsWith("(01)") || t.startsWith("]C1")
      || t.includes(GROUP_SEPARATOR)) return true;
  // Eight to fourteen digits is a retail barcode, EAN-8 up to GTIN-14.
  // Anything shorter is somebody typing, and anything longer is not a pack.
  return /^\d{8,14}$/.test(t);
}


/** Whether what landed in a box is a NUMBER OFF A PIECE OF PAPER.
 *
 *  THE SAME IDEA ONE STEP OUT. `looksLikeCode` above tells a scanned pack
 *  from somebody typing. This tells a reference somebody is reading aloud
 *  from a document - a script number, a claim number, an invoice number -
 *  from somebody typing a medicine or a surname.
 *
 *  A LETTERED PREFIX AND DIGITS, rather than a list of prefixes. The till
 *  tested `/^rx[- ]?\d{3,}$/` and the comment above it already said the
 *  prescriber portal writes DR-prefixed numbers, which should have been read
 *  as a bug report: a DR script typed into the till fell through to the
 *  medicine search, found nothing called DR261200114, and said it could not
 *  be read - about a number printed on the label in the cashier's hand. Claim
 *  numbers (CLM...) were never offered at all.
 *
 *  Two to four letters and at least one digit takes RX, DR, CLM, INV and
 *  whatever the next portal writes, without this line being edited again.
 *
 *  ONE DIGIT, SO THE LIST FILTERS AS SOMEBODY TYPES. Three was the first
 *  version and it meant nothing appeared until the fourth keystroke after the
 *  prefix, which does not read as a search narrowing - it reads as a box that
 *  ignores you and then suddenly answers.
 *
 *  AND IT DOES NOT DECIDE ANYTHING ON ITS OWN. It very deliberately CANNOT
 *  tell a reference from a product code - "ORS200", "AMOX500", "VIT1000" and
 *  "BP200" are honestly both - so no caller may use it to choose which search
 *  to run and hide the other. It says "this might be a reference, ask about
 *  that TOO". The till shipped for a few hours doing it the other way and the
 *  medicine search went silent on exactly those strings.
 *
 *  A BARE RUN OF DIGITS IS STILL NOT HERE, and that is the division between
 *  this and `looksLikeCode`: six digits is as likely to be a pack as a
 *  reference, and the box a scanner types into has to keep believing the
 *  scanner. Bare digits go to `/api/scan`, which knows the difference.
 *
 *  Kept here for the reason this file was created: the till asks it, the
 *  dispensary asks it, and two copies would be two answers on two screens
 *  that must behave the same way.
 */
export function looksLikeAPaperNumber(text: string): boolean {
  return /^[a-z]{2,4}[- ]?\d+$/i.test(text.trim());
}
