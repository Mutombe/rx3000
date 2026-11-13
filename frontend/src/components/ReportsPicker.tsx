/** The reports for the screen somebody is already standing on.
 *
 *  WHY THIS IS A COMPONENT AND NOT A LIST ON EACH PAGE.
 *
 *  Inventory has had one of these since the twenty-six stock reports were
 *  found to be reachable only through a nav item called "Analytics", gated on
 *  a money capability, with no link from the page the question is asked on -
 *  so they existed and could not be found, which for the person using them is
 *  the same as not existing. Every other module still had that problem, and
 *  the fix as written was a hand-kept list of report keys inside one page's
 *  source: a second place to edit every time a report is added, and one that
 *  nothing checks.
 *
 *  The catalogue already says which module every report belongs to, so that
 *  is where the list comes from. A screen names its module and gets all of
 *  them; a screen that knows better names the handful its tab actually leads
 *  to, in the order it wants them, and the rest stay behind "Everything
 *  else". Adding a report to `services/reports/definitions.py` makes it
 *  reachable from its own screen with nothing else to remember.
 *
 *  ASKED ONCE FOR THE WHOLE SESSION. Six screens mounting this is one request,
 *  not six: the promise is held at module scope, which is also what keeps the
 *  options from arriving after somebody has already opened the menu.
 */
import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import Select from "./Select";
import { api } from "../api";
import { moduleRank } from "../reportModules";

export interface CatalogueEntry {
  key: string;
  title: string;
  module: string;
  purpose: string;
}

let asked: Promise<CatalogueEntry[]> | null = null;

/** Every report the server will run, fetched at most once a session. */
export function catalogue(): Promise<CatalogueEntry[]> {
  if (!asked) {
    asked = api.get<{ reports: CatalogueEntry[] }>("/api/reports/catalogue")
      .then((r) => r.reports ?? [])
      // Deliberately swallowed. This is a way to reach a report, not the only
      // one, and a page that fails to load because its shortcut menu could
      // not be filled is a worse page than one without the shortcut.
      .catch(() => []);
  }
  return asked;
}

export default function ReportsPicker({
  module, first = [], label = "Reports…",
}: {
  /** The module name as the catalogue spells it: Stock, Till, Dispensary,
   *  Finance, Claims, Procurement, CRM. */
  module: string | string[];
  /** Report keys to put at the top, in this order. Anything named here that
   *  the catalogue does not have is left out rather than offered and broken. */
  first?: string[];
  label?: string;
}) {
  const navigate = useNavigate();
  const [all, setAll] = useState<CatalogueEntry[]>([]);
  useEffect(() => { catalogue().then(setAll); }, []);

  const wanted = Array.isArray(module) ? module : [module];
  const mine = all.filter((r) => wanted.includes(r.module));
  const ranked = [
    ...first
      .map((k) => mine.find((r) => r.key === k))
      .filter(Boolean) as CatalogueEntry[],
    // Where a screen draws on more than one module - the dispensary's
    // history offers both its own reports and the till's - they follow the
    // same order the chooser uses, rather than the order the catalogue
    // happened to return them in.
    ...mine.filter((r) => !first.includes(r.key))
           .sort((a, b) => moduleRank(a.module) - moduleRank(b.module)),
  ];
  if (!ranked.length) return null;

  return (
    <Select
      value=""
      placeholder={label}
      // A list of twenty-seven is its own kind of hiding. Searchable once it
      // is long enough that reading it is the slow part.
      searchable={ranked.length > 8}
      onChange={(key) => { if (key) navigate(`/reports?report=${key}`); }}
      options={ranked.map((r) => ({ value: r.key, label: r.title }))}
    />
  );
}
