/** The counting family.
 *
 *  Listed once so the strip is identical on every page in the group, and
 *  defined outside the pages themselves because each one renders the whole
 *  strip including its own entry - a list living inside one of them makes the
 *  others import a page in order to draw their navigation.
 *
 *  THE ORDER IS THE WORKFLOW, and it is the order the job actually happens
 *  in: decide what to count, then count it, then look at what past counts
 *  found. The page that was here first was the middle one, and without the
 *  first one nobody could answer "what should I count" except by walking to
 *  whichever shelf was nearest.
 */
import type { SectionTab } from "./components/SectionNav";

export const COUNT_TABS: SectionTab[] = [
  { to: "/stock-take/coverage", label: "What to count next",
    hint: "How long since each shelf was actually counted" },
  { to: "/stock-take", label: "Count",
    hint: "Plan a count, print the sheet, and type in what the shelf says" },
  { to: "/stock?tab=reconcile", label: "Stock on hand",
    hint: "Each product's own count against the batches behind it" },
];
