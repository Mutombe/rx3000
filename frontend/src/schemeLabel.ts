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

/** One option per medical aid society, for a picker.
 *
 *  WHY THIS EXISTS, in the user's words:
 *
 *      "you're still displaying funders instead of just main medical aid
 *       names. since we said the funder will be automatically found, didnt
 *       you promise that? then why am i still seeing funders in all modal
 *       outlets for selecting the medical aid"
 *
 *      "i'm tired of seeing the users asking patient if they use USD OR ZIG,
 *       and yet they have the patient's medical aid card"
 *
 *  Thirty-eight rows in the live register are about fourteen societies. Six
 *  are Cimas and five are First Mutual, and they differ by CURRENCY and by
 *  MECHANISM - "Usd Manual", "Zwl Manual", "Usd Biometric". Both of those are
 *  the funder's answer, which is why asking a sick patient which currency
 *  their card is in was never a question anybody should have had to ask.
 *
 *  THE FUNDER ROWS ARE NOT GOING ANYWHERE. Said plainly: "dont kill our
 *  funders because in the background they are the ones we will use to get the
 *  right funder". All thirty-eight rows stay, every claim still routes
 *  through one, and `patient.medical_aid_id` still points at one. This
 *  changes what a person is OFFERED, not what the system uses.
 *
 *  WHICH ROW A SOCIETY STANDS FOR. The oldest row of the society - the lowest
 *  id, which is the one this pharmacy's existing patients are already on. It
 *  is a starting point and not a verdict: `member_standing` overwrites
 *  `patient.funder_fund_code` with the fund the funder itself names, and
 *  `claim_switch.route_in` prefers that over anything chosen here.
 *
 *  AND NOTHING BECOMES UNFINDABLE. Each option is searched by every row it
 *  stands for - their names, their scheme codes and their funds - through
 *  `Option.search`, which matches without being drawn. So "Cellmed Zwl
 *  Manual" and "CELLMED ZWL", which a dispenser may have typed for two
 *  years, both still land on Cellmed.
 *
 *  Where a fund's own name differs from the pharmacy's - the case the rest
 *  of this file exists for - that name is in the search text too, so it is
 *  findable the moment the register carries it. It is worth being exact
 *  about this: in the register loaded here Cellmed's fund is "Cellmed CMED",
 *  not the "Cellmed Zesa Group" named above, and two of its three rows have
 *  no fund row at all. The mechanism holds; the example was not checked.
 */
export interface SchemeForPicking {
  id: number;
  name: string;
  society?: string;
  scheme_code?: string;
  /** Set only where an ACTIVE funder carries a fund code, so it is the test
   *  for whether this row can reach NH263 at all. */
  fund_code?: string;
  fund_name?: string;
  fund_currency?: string;
}

export function societyOptions(
  aids: SchemeForPicking[],
  current?: string | number | null,
): { value: string; label: string; hint?: string; search: string }[] {
  const bySociety = new Map<string, SchemeForPicking[]>();
  for (const aid of aids) {
    // A row nobody has grouped stands under its own name rather than being
    // filed under a society invented from its spelling. Four societies in
    // the live register exist only as variants, so a rule that demanded a
    // group would have dropped them off the list entirely.
    const key = (aid.society ?? "").trim() || aid.name;
    const have = bySociety.get(key);
    if (have) have.push(aid); else bySociety.set(key, [aid]);
  }

  // THE ROW THIS PATIENT IS ALREADY ON WINS, FOR HER OWN SOCIETY.
  //
  // Asked directly: "the patients that were linked correctly should stay
  // automatically linked to their funder in the BG and visually we will just
  // see the main medical aid name".
  //
  // That is the whole point, and without this line the opposite happened.
  // `Select` resolves what to display with
  // `options.find(o => o.value === value)`, so a patient sitting on "Fmh Usd
  // Manual" (#18) against a list offering only First Mutual Health (#6)
  // matched NOTHING - the control fell back to its placeholder and read as
  // though she had no medical aid at all. Twenty-four of the thirty-eight
  // rows are not their society's oldest, so that was most patients on a
  // scheme, and saving the form from that state would have moved her.
  //
  // So where the stored value is one of a society's rows, that society's
  // entry carries HER row id. She reads as "First Mutual Health" and her
  // link is the one it always was. Choosing a DIFFERENT society still starts
  // on its oldest row, and the funder's own answer still overrules both.
  const held = String(current ?? "").trim();

  const out = [];
  for (const [society, rows] of bySociety) {
    // THE OLDEST ROW THAT CAN ACTUALLY CARRY A CLAIM.
    //
    // "oldest" alone was wrong, and wrong in the worst direction. First
    // Mutual Health (#6) is the oldest of its five rows and has NO funder
    // and no fund code at all; the ones that can route are #7 and #31. So
    // the picker's First Mutual entry put every new patient on a row that
    // cannot claim, and the console said so:
    //
    //   "FIRST MUTUAL HEALTH has no NH263 fund code. FIRST MUTUAL HEALTH
    //    ZWG reaches First Mutual Health as FIRST MUTUAL HEALTH, but that
    //    fund cannot carry a claim either, so this was worked out here."
    //
    // Cimas is the same shape: the clean row #5 carries nothing and the
    // biometric rows carry CIMAS. The pharmacy's tidiest NAME is routinely
    // the row with no route behind it, because those rows predate the
    // switch.
    //
    // `fund_code` is set by `/medical-aids` only where an ACTIVE funder
    // carries one, so it is exactly the test for "this row can reach
    // NH263". Where no row in a society can - a wholly manual aid, which is
    // most of them - the oldest stands, because then there is nothing to
    // prefer and it is the row existing patients are on.
    const canRoute = rows.filter((r) => (r.fund_code ?? "").trim());
    const oldest = (canRoute.length ? canRoute : rows)
      .reduce((a, b) => (a.id <= b.id ? a : b));
    const hers = held && rows.some((r) => String(r.id) === held);
    out.push({
      value: hers ? held : String(oldest.id),
      label: society,
      // WHAT IT COVERS, not which one was chosen. Naming the row would be
      // telling the counter about a decision they are not being asked to
      // make, and the funder may overrule it a second later.
      hint: rows.length > 1
        ? `${rows.length} funds on file · the medical aid decides which`
        : schemeHint(oldest),
      search: rows.map((r) => [r.name, r.scheme_code ?? "", fundBehind(r)]
        .filter(Boolean).join(" ")).join(" "),
    });
  }
  return out.sort((a, b) => a.label.localeCompare(b.label));
}
