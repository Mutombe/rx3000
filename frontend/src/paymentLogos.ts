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
 *  and there are thirty-eight of them. So does an account: the mark that
 *  matters there is the customer's name.
 *
 *  AND NO MARK RIDES ON A METHOD KEY ANY MORE. This file once put the Visa,
 *  Mastercard and ZimSwitch marks on the "Card" button of the payment panel.
 *  It was asked for from a counter and then asked to be taken away again,
 *  and the second ask is the right one for the same reason the mobile
 *  wallets' marks came off that row: a logo answers "is this the thing in
 *  the customer's hand?", and the method key is not where that thing is
 *  chosen. "Card" is a category; Visa is not chosen until the slip details,
 *  and `cardLogo` puts the mark there, where the choice is. Three marks of
 *  different weights crammed above one word also made that one key read
 *  heavier than the three beside it, on a row whose whole design rule is
 *  that no key may look like the answer.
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

