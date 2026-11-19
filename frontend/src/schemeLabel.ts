/** What to call a scheme in a picker, when the pharmacy's name for it is not
 *  the fund's.
 *
 *  THE PROBLEM THIS EXISTS FOR. `medical_aids.name` is the PHARMACY's name,
 *  carried over from whatever system came before, and at a real installation
 *  those names do not match NH263's register at all:
 *
 *      "Cellmed Zwl Manual"      is their  Cellmed Zesa Group
 *      "Bonvie Usd Manual"       is their  BonVie Platinum USD
 *      "Fmh Gold Usd Biometric"  is their  FMH Gold USD
 *      "Generation Health Usd"   is their  Generation Health Lite   <- note
 *      "Generation Health USD"   is their  Generation Health USD    <- and
 *
 *  The last pair is the sharp one: two rows, nearly the same name, different
 *  funds, different benefits. Reported from the counter:
 *
 *      "I was looking for CellMed Zesa and i couldnt see it in the dropdown,
 *      all dropdown ... we dont want to mislead the pharmacists"
 *
 *  It was in the dropdown. It was called "Cellmed Zwl Manual".
 *
 *  WHY THE PHARMACY'S NAME IS KEPT AND NOT REPLACED. It is the name on their
 *  shelf labels, their old statements and the card the patient is holding, and
 *  a dispenser who has typed "Cellmed Zwl Manual" for two years should still
 *  find it by typing that. So both are shown, their name second, and `Select`
 *  searches the hint as well as the label - which is what makes "Zesa" find a
 *  row that does not contain the word.
 */
import type { MedicalAid } from "./types";

/** A scheme as the funder knows it, or nothing if nobody has said.
 *
 *  Never a dash and never "Unknown": a scheme with no fund is a real and
 *  ordinary state - the pharmacy bills it on paper - and the screens that need
 *  to say so say it in words of their own.
 */
export function fundBehind(aid?: Partial<MedicalAid> | null): string {
  if (!aid) return "";
  const name = (aid.fund_name ?? "").trim();
  if (!name) return "";
  const currency = (aid.fund_currency ?? "").trim();
  // Their own names already carry the currency where they themselves
  // distinguish two funds by it ("Generation Health USD"), so it is added only
  // where it is not already said. Saying it twice reads as a mistake.
  return currency && !name.toUpperCase().includes(currency.toUpperCase())
    ? `${name} · ${currency}`
    : name;
}

/** The second line under a scheme in a picker.
 *
 *  The fund where there is one, otherwise the pharmacy's own code, which is
 *  what this hint carried before and is still the only other thing worth
 *  showing. Both where they differ and neither is redundant.
 */
export function schemeHint(aid?: Partial<MedicalAid> | null): string | undefined {
  if (!aid) return undefined;
  const fund = fundBehind(aid);
  const code = (aid.scheme_code ?? "").trim();
  const theirs = (aid.name ?? "").trim().toLowerCase();
  // A fund whose name the scheme already carries adds nothing to read.
  const worth = fund && fund.split(" · ")[0].toLowerCase() !== theirs;
  if (worth && code) return `${fund} · ${code}`;
  if (worth) return fund;
  return code || undefined;
}
