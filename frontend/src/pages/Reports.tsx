/** Reports.
 *
 *  WHAT THIS PAGE USED TO BE
 *
 *  Five tabs. "All reports", which was the catalogue of a hundred-odd, and
 *  then four screens each hand-built around a single report: daily takings,
 *  a VAT summary, a stock valuation and a patient's tax statement.
 *
 *  Every one of those four already existed in the catalogue - `daily_totals`,
 *  `vat_return`, `stock_valuation` - drawn by the same engine, with the same
 *  comparison panel, the same chart rules and a real document behind the PDF
 *  button. The hand-built versions had their own fetch, their own table,
 *  their own print path and their own idea of what a column was worth, and
 *  they were the only four reports in the product that worked that way. So
 *  four screens were maintained to do worse what a hundred others did well,
 *  and a manager landing here met four arbitrary reports before they met the
 *  ninety-eight others.
 *
 *  The VAT tab carried its own warning that the figure on it is NOT the
 *  return to file - that one is under Periods, drawn from the posted accounts
 *  - which is the clearest possible sign that it was a report wearing a
 *  screen's clothes.
 *
 *  WHAT IT IS NOW
 *
 *  The catalogue, and the catalogue's own modules as the tabs. A pharmacy
 *  opens Reports and sees what it does: the dispensary, the till, the shelf,
 *  the funders, the books, the orders, the customers. Every report in every
 *  tab carries its own CSV, Excel and PDF, because they come from the one
 *  renderer rather than from four hand-written print functions.
 */
import PageTabs, { TabDef, usePageTabs } from "../components/PageTabs";
import ReportCatalogue from "../components/ReportCatalogue";
import PageHead from "../components/PageHead";
import { MODULE_ORDER, contextFor } from "../reportModules";

/** "all", or one of the catalogue's module names. */
type Tab = string;

export default function Reports() {
  // The tabs are the modules, in the order a working day runs - dispensary,
  // till, shelf, funders, books, orders, customers - and named the way the
  // documents name them, so "Claims" reads as Claiming and nobody is handed
  // a tab called CRM. See reportModules.
  const TABS: TabDef<Tab>[] = [
    { key: "all", label: "Everything",
      hint: "Every report in the system, grouped by what it is about" },
    ...MODULE_ORDER.map((module) => ({
      key: module,
      label: contextFor(module).kicker.replace(/ report$/, ""),
      hint: contextFor(module).drawn,
    })),
  ];
  const [tab, setTab] = usePageTabs<Tab>(TABS, "all");

  return (
    <>
      <PageHead title="Reports" />
      <PageTabs tabs={TABS} tab={tab} setTab={setTab} />
      {/* Keyed on the tab so switching categories starts a fresh list rather
          than leaving the previous tab's search in the box. */}
      <ReportCatalogue key={tab} module={tab === "all" ? undefined : tab} />
    </>
  );
}
