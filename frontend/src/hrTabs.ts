/** The employing-people family.
 *
 *  THE ORDER IS THE WORKFLOW, not the size of the screens. A pharmacy does
 *  these in this order and in this order only: get the staff file right, see
 *  what is about to go wrong, pay people, answer their leave, and keep the
 *  tax tables the payroll reads from.
 *
 *  THE DIARY IS SECOND, NOT LAST. It is the screen that makes the rest of the
 *  module worth having: the contract end dates, the probation dates and the
 *  practising certificates were all already in the database and nobody was
 *  ever going to go and look at them. Putting it behind the payroll would
 *  make it a report, and a report is a thing somebody has to decide to open.
 *
 *  Defined outside the pages because each one draws the whole strip including
 *  its own entry, and a list living inside one of them makes the others
 *  import a page in order to render their navigation.
 */
import type { SectionTab } from "./components/SectionNav";

export const HR_TABS: SectionTab[] = [
  { to: "/people", label: "Staff File",
    hint: "Everybody who works here, what they do and how to reach them" },
  { to: "/people/diary", label: "Needs Attention",
    hint: "Certificates, contracts, probations and deadlines about to pass" },
  { to: "/payroll", label: "Payroll",
    hint: "Work out a month's pay, check it, approve it" },
  { to: "/people/leave", label: "Leave",
    hint: "Who has asked for time off, and who has had an answer" },
  { to: "/people/holidays", label: "Holidays",
    hint: "The days the pharmacy is closed, and what they cost a leave "
          + "request" },
  { to: "/payroll/tax-tables", label: "PAYE tables",
    hint: "The bands the payroll works tax out from, as ZIMRA publish them" },
];
