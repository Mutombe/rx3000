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
