/** The mark each way of paying actually shows on the counter.
 *
 *  WHY A LOGO AND NOT A GLYPH
 *
 *  The till asked "How is the patient paying?" over four identical line
 *  drawings — a banknote, a phone, a card, a first-aid kit. A cashier does not
 *  look for "the card one", they look for the Visa mark, because that is what
 *  is printed on the thing in the customer's hand. The logo answers the
 *  question the glyph only described.
 *
 *  It also answers a question the glyph could not: *which* cards, and *which*
 *  wallets. "Card" tells somebody holding a ZimSwitch card nothing. The
 *  ZimSwitch mark on the button tells them everything.
 *
 *  CASH KEEPS ITS DRAWING, deliberately: cash has no brand, and inventing one
 *  for it would be the only made-up mark on the screen. Medical aid keeps its
 *  drawing for the same reason — the scheme is named in words a line below,
 *  and there are thirty-eight of them.
 *
 *  ONE PLACE DECIDES. The method buttons and the wallet picker both draw these,
 *  and a logo list written out twice is a logo list that disagrees with itself
 *  the first time a wallet is added.
 */
import ecocash from "./assets/payments/ecocash.png";
import innbucks from "./assets/payments/innbucks.png";
import omari from "./assets/payments/omari.png";
import visaMastercard from "./assets/payments/visa-mastercard.png";
import zimswitch from "./assets/payments/zimswitch.png";

export interface PaymentLogo {
  /** The file, hashed and bundled by Vite — never a path assembled at runtime. */
  src: string;
  /** What it is, for a screen reader and for the moment the image fails. */
  name: string;
}

/** Each mobile wallet's own mark, by the id in `MobileMoney.WALLETS`.
 *
 *  Keyed by wallet id rather than by name so that renaming a wallet on screen
 *  cannot silently blank its logo.
 */
export const WALLET_LOGO: Record<string, PaymentLogo> = {
  ecocash: { src: ecocash, name: "EcoCash" },
  omari: { src: omari, name: "Omari" },
  innbucks: { src: innbucks, name: "InnBucks" },
};

/** Each card network's own mark, by the name in `Tenders.CARD_NETWORKS`.
 *
 *  Visa and Mastercard share a file because they are printed together on the
 *  one sticker a Zimbabwean terminal carries, and splitting them would mean
 *  inventing two marks nobody has seen.
 */
export const CARD_LOGO: Record<string, PaymentLogo> = {
  visa: { src: visaMastercard, name: "Visa" },
  mastercard: { src: visaMastercard, name: "Mastercard" },
  zimswitch: { src: zimswitch, name: "ZimSwitch" },
};

/** The mark for a named card network, or none — banks have no mark on file. */
export function cardLogo(scheme: string): PaymentLogo | undefined {
  return CARD_LOGO[(scheme || "").trim().toLowerCase()];
}

/** The marks a payment METHOD carries — the four keys at the top of the till's
 *  payment panel.
 *
 *  A method with no entry here keeps its glyph. That is the honest default: an
 *  empty row would read as "this method accepts nothing".
 *
 *  MOBILE MONEY USED TO BE IN HERE AND IS NOT ANY MORE, and the reason is the
 *  rule this file is for. A logo answers "is this the thing in the customer's
 *  hand?", and it can only answer it where that thing is actually being
 *  chosen. EcoCash, Omari and InnBucks are not chosen at this step - the step
 *  is "mobile money", and the wallet is the very next question - so three
 *  wallet marks on the category key put InnBucks at the top of the panel,
 *  nowhere near the InnBucks button, and left the InnBucks button itself as a
 *  bare word. Reported from a counter in exactly those terms: the logos are
 *  not in their respective places.
 *
 *  So each wallet's mark now rides on its own key in the wallet picker
 *  (`WALLET_LOGO`, drawn by `Choice`), and the category keeps its phone glyph.
 *
 *  CARD STAYS, and the difference is worth stating because it looks like an
 *  inconsistency. There is no card-network step on the critical path: the
 *  network is part of the slip details, which are deliberately folded away and
 *  optional, so "which cards do you take" has nowhere else to be answered.
 *  Where a network IS named - inside those details - it now carries its own
 *  mark too, via `cardLogo`.
 */
export const METHOD_LOGOS: Record<string, PaymentLogo[]> = {
  card: [
    { src: visaMastercard, name: "Visa and Mastercard" },
    { src: zimswitch, name: "ZimSwitch" },
  ],
};

/** The marks for one method, or none. */
export function logosFor(method: string): PaymentLogo[] {
  return METHOD_LOGOS[(method || "").toLowerCase()] ?? [];
}
