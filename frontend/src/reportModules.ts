/** What a report's module means, in one place.
 *
 *  The catalogue groups a hundred-odd reports by a single word - Stock, Till,
 *  Dispensary - and that word was doing no work beyond sorting them. It is
 *  actually the most useful thing the catalogue knows: it says which part of
 *  the pharmacy a report is about, which screen somebody would be standing on
 *  when the question occurred to them, and therefore what the report's own
 *  page should look like and offer.
 *
 *  Declared here rather than inside the catalogue screen because the runner,
 *  the chooser and the per-screen picker all need the same answer, and three
 *  copies of it would drift.
 */

/** The order the modules are shown in, most-opened first.
 *
 *  NOT ALPHABETICAL AND NOT BY COUNT. This list came out ordered by how many
 *  reports happened to be in each group, which put Stock first because thirty
 *  reports had accumulated there - a ranking of the catalogue's own history
 *  rather than of the pharmacy's day. The two things a pharmacy looks at
 *  every single morning are what went out of the dispensary and what came
 *  through the till. Those go at the top, and the rest follow the shape of a
 *  working day: what was dispensed, what was taken, what is on the shelf, who
 *  owes for it, what it adds up to, what has been ordered, and who has been
 *  spoken to.
 */
export const MODULE_ORDER = [
  "Dispensary", "Till", "Stock", "Claims", "Finance", "Procurement", "CRM",
];

/** Sort key for a module name. An unknown module sorts after the known ones
 *  rather than disappearing: a report added under a new module must still be
 *  reachable the day it is written. */
export function moduleRank(name: string): number {
  const at = MODULE_ORDER.indexOf(name);
  return at === -1 ? MODULE_ORDER.length : at;
}

export interface ModuleContext {
  /** What this family of reports is called on its own page, above the title.
   *  The same words the printed document puts in its kicker, so the screen
   *  and the paper announce themselves identically. */
  kicker: string;
  /** The screen the question is usually asked on, offered from the report so
   *  that reading a figure and acting on it are one step apart. */
  screen?: { to: string; label: string };
  /** One line saying what this family of reports is drawn from. Answers the
   *  question somebody asks of an unfamiliar report before they trust it:
   *  where did these numbers come from. */
  drawn: string;
}

export const MODULES: Record<string, ModuleContext> = {
  Dispensary: {
    kicker: "Dispensary report",
    screen: { to: "/dispensing-history", label: "Dispensing History" },
    drawn: "Drawn from what was actually dispensed and handed over, not from "
         + "what was prescribed.",
  },
  Till: {
    kicker: "Till report",
    screen: { to: "/shifts", label: "Shifts and cash-ups" },
    drawn: "Drawn from completed sales. A sale that was voided or credited is "
         + "not counted as takings.",
  },
  Stock: {
    kicker: "Stock report",
    screen: { to: "/stock", label: "Inventory" },
    drawn: "Drawn from the shelf as it stands now and every movement on and "
         + "off it.",
  },
  Claims: {
    kicker: "Claiming report",
    screen: { to: "/claiming", label: "Claiming" },
    drawn: "Drawn from what was sent to the funders and what they answered. "
         + "A claim they have not answered is not yet money.",
  },
  Finance: {
    kicker: "Accounts report",
    screen: { to: "/ledger", label: "Ledger" },
    drawn: "Drawn from the posted accounts. Anything unposted is not in these "
         + "figures.",
  },
  Procurement: {
    kicker: "Purchasing report",
    screen: { to: "/orders", label: "Orders" },
    drawn: "Drawn from orders placed and goods received against them.",
  },
  CRM: {
    kicker: "Customer report",
    screen: { to: "/leads", label: "Leads" },
    drawn: "Drawn from the people on file and what has been said to them.",
  },
};

/** The context for a module, or a plain one for a module nobody has described
 *  yet. A report in a new module gets an ordinary page rather than a broken
 *  one. */
export function contextFor(module: string): ModuleContext {
  return MODULES[module] ?? { kicker: "Report", drawn: "" };
}
