/** The top of a list page: what this screen is, and what you can do to it.
 *
 *  WHY THIS EXISTS.
 *
 *  Fifty-eight list pages hand-rolled this block, sixty-one times, and they
 *  had drifted the way sixty-one copies of anything drift. Forty-one opened
 *  with `<div>` and seventeen with `<header>`, so the same heading was a
 *  landmark to a screen reader on some pages and not on others. One page wrote
 *  its subtitle as `page-sub` rather than `sub`, which is styled nowhere, so
 *  it rendered at body size on a screen where every other subtitle is smaller
 *  and quieter. Only thirty-six wrapped their actions in `.page-actions`; the
 *  rest dropped bare buttons into a flex row and relied on `space-between`,
 *  which is precisely the bug `RecordPage` carries a comment about having
 *  fixed for detail pages — two buttons push apart instead of sitting
 *  together, and a third lands in the middle of the title.
 *
 *  Detail pages have had `RecordPage` for this all along. List pages had
 *  nothing, which is why they are the ones that drifted.
 *
 *  THE COUNT BELONGS UP HERE.
 *
 *  Every one of the sixteen interfaces studied states the size of the list
 *  near its name: "120 Results", "324 Customer", "661". It answers the first
 *  question anybody has about a list before they have to scroll to find out,
 *  and it gives the page somewhere honest to say "of 4,812" when it is showing
 *  fifty. Given as a `count`, it sits against the title as a chip.
 */
import { ReactNode } from "react";
import { useLocation } from "react-router-dom";

import InfoHint from "./InfoHint";

import { pathTone } from "../entityTone";

export default function PageHead({
  title, sub, hint, count, eyebrow, bring, take, reports, also, primary,
}: {
  title: ReactNode;
  /** One line saying what this screen is for, ON the screen.
   *
   *  Use this only where the line changes with what is loaded — "50 of 4,812",
   *  "3 waiting since Tuesday". A standing explanation of what the page is
   *  belongs in `hint`, where it is one hover away instead of two permanent
   *  lines above the thing somebody came for. */
  sub?: ReactNode;
  /** THE SAME SENTENCE, BEHIND THE ICON.
   *
   *  Forty-one list pages opened with a fixed paragraph describing the screen.
   *  Each was worth writing and each is furniture by the tenth visit, which is
   *  the complaint: "why do we have too many descriptional text... just put an
   *  info icon in front of the title and when someone hovers or clicks, then
   *  they may read." */
  hint?: ReactNode;
  /** How many things are in the list. A number, or a phrase where the number
   *  needs qualifying ("50 of 4,812"). */
  count?: ReactNode;
  /** What kind of thing this page is about, above the title. */
  eyebrow?: ReactNode;

  /* FOUR SLOTS, IN ONE ORDER, AND A PAGE FILLS THE ONES IT HAS.
   *
   * The space between the title and the far edge was empty on twenty pages
   * and held a single button on twenty-six more, and the commonest thing in
   * it across the whole product was Refresh — a control that says the page
   * might be stale and you should not trust it, sitting where the eye goes
   * first.
   *
   * Filling it by hand, page by page, is how fifty-six headers end up in
   * fifty-six arrangements, which is the drift this component was written to
   * stop. So the slots are named and ordered here, and a page chooses what
   * goes in them rather than where.
   *
   * Left to right, quietest to loudest, because the last thing before the
   * edge is the thing somebody came to do:
   *
   *   bring    work arriving from outside: import, receive, fetch.
   *   take     work leaving: export, print. ONE control, not three.
   *   reports  the questions this screen's subject leads to.
   *   also     the second thing somebody would start here.
   *   primary  the one thing this page exists to let you start.
   *
   * TWO THINGS THAT DO NOT BELONG HERE, AND WHY.
   *
   * An action on ROWS goes in the bulk bar, which appears when something is
   * ticked. "Export selected" in the header would be a button that is wrong
   * most of the time it is visible.
   *
   * An action that NARROWS the list goes in the rail above the table with
   * the search and the count. A filter in the header reads as something that
   * changes the records rather than the view of them.
   */
  bring?: ReactNode;
  take?: ReactNode;
  /** THE FIFTH KIND OF ACTION, WHICH IS WHY IT HAS A NAME.
   *
   *  A `ReportsPicker` goes here. It is not work leaving - `take` is this
   *  screen's own rows as a file - and it is not the second thing somebody
   *  would start, which is what `also` means everywhere else. It is the move
   *  from looking at records to asking a question about them, and it is the
   *  same move on every screen that has records.
   *
   *  Inventory had one of these in `also` because there was nowhere else to
   *  put it, which is how a slot quietly acquires a second meaning. */
  reports?: ReactNode;
  also?: ReactNode;
  primary?: ReactNode;

  /* THERE IS NO `children` ANY MORE, AND THAT IS THE POINT.
   *
   * It existed for one pass, while fifty-six pages were moved over, and every
   * page is now on the slots. Leaving it would leave the drift a door: a page
   * added next month would pass its actions as children, land in the same
   * visual place, and be indistinguishable on screen from a page using the
   * slots — which is exactly how sixty-one hand-rolled headers happened the
   * first time. Nine of those pages had ALSO wrapped their children in a
   * second `.page-actions`, nesting one flex row inside another, so the gap
   * between their buttons came from the inner one and did not match the rest
   * of the product.
   *
   * A page with an action that fits none of the four names is a page that has
   * found a fifth kind of action, and that is worth a name here rather than an
   * escape hatch. */
}) {
  const slots = [bring, take, reports, also, primary].filter(Boolean);
  /* THE PAGE WEARS ITS SUBJECT'S COLOUR, AND IT IS THE SAME COLOUR THE
     SIDEBAR ENTRY HAD.
     Both come from `entityTone`, keyed on the route, so the mark somebody just
     clicked and the heading they land on cannot disagree — which is the whole
     point of a colour language and is exactly what sixty-one hand-rolled page
     heads could never promise. A screen with no single subject, like the
     dashboard, resolves to nothing and stays grey, which is the honest answer
     rather than a fifth meaning. */
  const tone = pathTone(useLocation().pathname);

  return (
    <header className={`page-head ${tone}`.trim()}>
      <div className="page-head-said">
        {eyebrow ? <div className="page-eyebrow">{eyebrow}</div> : null}
        <h1>
          {title}
          {hint ? <InfoHint label="What this page is">{hint}</InfoHint> : null}
          {count !== undefined && count !== null
            ? <span className="page-count">{count}</span> : null}
        </h1>
        {sub ? <div className="sub">{sub}</div> : null}
      </div>
      {slots.length > 0 ? (
        <div className="page-actions">
          {bring}
          {take}
          {reports}
          {also}
          {primary}
        </div>
      ) : null}
    </header>
  );
}
