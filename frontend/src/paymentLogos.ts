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

/** The marks a payment method carries, in the order they are drawn.
 *
 *  A method with no entry here keeps its glyph. That is the honest default: an
 *  empty row would read as "this method accepts nothing".
 */
export const METHOD_LOGOS: Record<string, PaymentLogo[]> = {
  card: [
    { src: visaMastercard, name: "Visa and Mastercard" },
    { src: zimswitch, name: "ZimSwitch" },
  ],
  mobile_money: [
    { src: ecocash, name: "EcoCash" },
    { src: omari, name: "Omari" },
    { src: innbucks, name: "InnBucks" },
  ],
};

/** The marks for one method, or none. */
export function logosFor(method: string): PaymentLogo[] {
  return METHOD_LOGOS[(method || "").toLowerCase()] ?? [];
}
