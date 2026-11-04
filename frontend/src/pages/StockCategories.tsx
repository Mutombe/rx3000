/** The pharmacy's own departments, and what sits in each.
 *
 *  Every pharmacy already groups its stock this way and calls it a department:
 *  dispensary, over the counter, cosmetics, consignment. It decides where a
 *  line sits on a stocktake sheet, which margin is expected of it, and which
 *  report it lands in.
 *
 *  Valued at cost as well as counted, because a count on its own compares the
 *  wrong things: fifteen hundred cosmetics lines worth two thousand dollars and
 *  eleven hundred dispensary lines worth fifteen thousand are not the same
 *  business, and only one of those numbers says so.
 *
 *  Anything nobody has filed is shown at the top rather than left out. An
 *  untagged line is invisible on every department report, and that is exactly
 *  how a product quietly stops being counted.
 */
import { useCallback, useEffect, useState } from "react";
import { ArrowClockwise, Eye, Plus, Warning, X } from "@phosphor-icons/react";
import { api, money } from "../api";
import ModalClose from "../components/ModalClose";
import BusyButton from "../components/BusyButton";
import Checkbox from "../components/Checkbox";
import { EntityLink } from "../components/Filters";
import { useOptimisticList, rowClass } from "../hooks/useOptimisticList";
import { Figure, Refreshable, TableSkeleton } from "../components/Skeleton";
import TagProducts from "../components/TagProducts";
import PageHead from "../components/PageHead";
import Th from "../components/Th";
import { useRowPicker } from "../hooks/useRowPicker";
import Proportions from "../components/Proportions";

/** The columns, and how much each of them holds.
 *
 *  The department's name is the only long thing on the row; the six figures beside it are all short and were each given the same room as the name.
 *
 *  ONE LIST, READ BY BOTH THE GHOST AND THE TABLE. These figures were here
 *  already and only the placeholder could see them, so it was drawn in this
 *  shape and the table beside it divided itself into equal columns — the
 *  shape change a reader sees as the screen settling. The leading figure is
 *  the column of ticks, which is a column whether or not it has a heading,
 *  and which nothing was counting.
 */
const COLUMNS = ["4rem", "20ch", "8ch", "10ch", "10ch", "10ch", "14ch",
                 "12ch", "6ch"];

interface Category {
  id: number; code: string; name: string; target_margin: number;
  /** How many days before expiry this department wants warning. Null means
   *  it takes the pharmacy's own setting, which is not the same as zero. */
  expiry_alert_days: number | null;
  /** Whether the dispensary offers what is filed here. */
  dispensable: boolean;
  active: boolean; products: number; in_stock: number; at_cost: number;
}

export default function StockCategories() {
  /* Null until the catalogue has answered. Nought is "every line is filed",
     which is a finding, and starting there meant the screen quietly said so
     on every visit before it had asked. */
  const [untagged, setUntagged] = useState<number | null>(null);
  const [spinning, setSpinning] = useState(false);
  const [adding, setAdding] = useState(false);
  const [form, setForm] = useState({ name: "", code: "", target_margin: "" });

  const list = useOptimisticList<Category>({
    load: useCallback(async () => {
      const d = await api.get<{ items: Category[]; untagged: number }>(
        "/api/stock-categories");
      setUntagged(d.untagged ?? 0);
      return d.items ?? [];
    }, []),
    key: (c) => c.id,
  });
  const rows = list.items;

  function refresh() {
    setSpinning(true);
    list.reload().finally(() => window.setTimeout(() => setSpinning(false), 350));
  }

  /** The dialog closes on the press; the row is already there.
   *
   *  Adding a department is a one-line write that cannot fail for any reason
   *  the person could have prevented, so making them watch a spinner buys
   *  nothing. If the server does refuse it, the row goes away again and says
   *  why, and the figures beside it were never wrong, because the counts a
   *  new department starts with are all nought.
   */
  function create() {
    const name = form.name.trim();
    setAdding(false);
    setForm({ name: "", code: "", target_margin: "" });
    list.create(
      {
        id: 0, name, code: form.code.trim(),
        target_margin: Number(form.target_margin) || 0,
        // A new department inherits the pharmacy's warning until somebody
        // decides otherwise. Null, not zero: they are different answers.
        expiry_alert_days: null,
        dispensable: true, active: true, products: 0, in_stock: 0, at_cost: 0,
      },
      () => api.post<Category>("/api/stock-categories", {
        name, code: form.code.trim(),
        target_margin: Number(form.target_margin) || 0,
      }),
      `${name} added.`,
    );
  }

  const totalLines = rows.reduce((n, r) => n + r.products, 0);
  const totalValue = rows.reduce((n, r) => n + r.at_cost, 0);
  const totalStocked = rows.reduce((n, r) => n + r.in_stock, 0);
  /* True once the departments are in hand, and still true through a refresh:
     a band that goes back to a grey bar because somebody pressed Refresh
     reads as the page breaking. */
  const known = !list.loading || rows.length > 0;

  /* Ticks, the bar and the export. The rows passed are the ones ON
     SCREEN, so a filter or a page turn drops the ticks for anything
     that left; see hooks/useRowPicker.tsx. */
  const pick = useRowPicker(rows ?? [], (c) => c.id, { noun: "stock category" });
  return (
    <>
      <PageHead
        title="Stock departments"
        hint="How this pharmacy groups what it sells"
        /* The chip keeps its place from the first frame and only the number in
           it waits, so the title does not move when the departments land. */
        count={<><Figure ready={!list.loading} w="3ch">{!list.loading && rows.length}</Figure>{" "}departments</>}
        also={
          <button className="btn secondary" onClick={refresh}>
            <ArrowClockwise size={15} className={spinning ? "spin" : ""} /> Refresh
          </button>
        }
        primary={
          <button className="btn primary" onClick={() => setAdding(true)}><Plus size={14} weight="bold" /> 
            New department
          </button>
        }
      />

      {list.error && <div className="alert error">{list.error}</div>}

      {/* The four words are written here and the four figures are not, so the
          words stand and the figures pulse. They used to read nought, nought,
          nought and nothing at cost until the departments landed, which is a
          statement about this pharmacy rather than about the wait. */}
      <div className="wc-bands">
        <div className="wl-stat">
          <b><Figure ready={known} w="3ch">{rows.length}</Figure></b>
          <span>Departments</span>
        </div>
        <div className="wl-stat">
          <b><Figure ready={known} w="6ch">{totalLines.toLocaleString()}</Figure></b>
          <span>Lines catalogued</span>
        </div>
        <div className="wl-stat">
          <b><Figure ready={known} w="6ch">{totalStocked.toLocaleString()}</Figure></b>
          <span>With stock on hand</span>
        </div>
        <div className="wl-stat">
          <b><Figure ready={known} w="9ch">{money(totalValue)}</Figure></b>
          <span>On the shelf, at cost</span>
        </div>
      </div>

      {untagged !== null && untagged > 0 && (
        <div className="alert warn">
          <Warning size={16} weight="fill" />
          <span>
            <b>{untagged.toLocaleString()} {untagged === 1 ? "line is" : "lines are"} filed
            under no department.</b> They will not appear on any departmental
            report. Not the stocktake sheet, not the margin comparison, not the
            valuation. That is how a product stops being counted without anybody
            deciding it should.{" "}
            <EntityLink to="/stock">Open the catalogue</EntityLink> to file them
            one at a time, or use the rules below to do most of it at once.
          </span>
        </div>
      )}

      {/* Ten thousand untagged lines is not a list anybody works through by
          hand, and it is not a problem MISC solves either. */}
      {untagged !== null && untagged > 0 && <TagProducts onDone={() => list.reload()} />}

      <div className="card">
        <Refreshable
          loading={list.loading}
          hasData={rows.length > 0}
          skeleton={<TableSkeleton cols={COLUMNS.length}
            headers={["", "Department", "Lines", "With stock", "At cost",
                      "Target margin", "Warn (days)", "In the dispensary", ""]}
            widths={COLUMNS} />}
        >
        <table className="dt dt-wider">
          <Proportions widths={COLUMNS} />
          <thead>
            <tr>
              {pick.head}
              <Th className="col-med">Department</Th>
              <Th className="num">Lines</Th>
              <Th className="num">With stock</Th>
              <Th className="num">At cost</Th>
              <Th className="num">Target margin</Th>
              {/* Ninety days is right for tablets and useless at either end of
                  a catalogue. A fridge line with six weeks of shelf life needs
                  telling at thirty; consignment stock nobody reorders is worth
                  knowing about at six months. */}
              <Th className="num">Warn (days)</Th>
              <Th className="col-when">In the dispensary</Th>
              <th className="actions" />
            </tr>
          </thead>
          <tbody>
            {rows.map((c) => (
              <tr key={c.id} className={rowClass(list.stateOf(c))}>
                {pick.cell(c)}
                <td>
                  <b>{c.name}</b>
                  {c.code && <div className="muted small mono">{c.code}</div>}
                </td>
                <td className="num">{c.products.toLocaleString()}</td>
                <td className="num">
                  {c.in_stock.toLocaleString()}
                  {/* A department where almost nothing is in stock is either
                      seasonal or badly ordered, and the proportion says which
                      faster than the two counts side by side do. */}
                  {c.products > 0 && (
                    <div className="muted small">
                      {Math.round((100 * c.in_stock) / c.products)}% of the range
                    </div>
                  )}
                </td>
                <td className="num"><b>{money(c.at_cost)}</b></td>
                {/* Edited where it is read. A target margin is a commercial
                    decision that moves. A department carrying more
                    consignment stock this quarter than last should not be
                    measured against a figure somebody typed once, and it
                    could be set when the department was created and never
                    again. The change shows at once and reverts if the server
                    refuses it. */}
                <td className="num">
                  <input
                    type="number" min={0} max={100} className="sc-margin"
                    /* Keyed on the value it is showing. The field is
                       uncontrolled so typing stays smooth, which means a
                       rollback restores the row in state and leaves the
                       refused number sitting in the box — the screen saying
                       77 while the record says 42. Re-keying remounts it with
                       whatever the row actually holds. */
                    key={`${c.id}-${c.target_margin}`}
                    defaultValue={c.target_margin || ""}
                    placeholder="Not set"
                    disabled={list.isPending(c)}
                    onBlur={(e) => {
                      const next = Number(e.target.value) || 0;
                      if (next === (c.target_margin || 0)) return;
                      list.update(
                        c.id,
                        { target_margin: next },
                        () => api.put(`/api/stock-categories/${c.id}`,
                                      { target_margin: next }),
                        `${c.name} now aims at ${next}%.`,
                      );
                    }}
                  />
                </td>
                {/* HOW EARLY THIS DEPARTMENT WANTS TELLING.
                    Empty means it takes the pharmacy's own setting, which is
                    not the same as zero — so the box says what it inherits
                    rather than pretending the department has decided. */}
                <td className="num">
                  <input
                    type="number" min={1} max={720} className="sc-days-box"
                    key={`${c.id}-exp-${c.expiry_alert_days ?? ""}`}
                    defaultValue={c.expiry_alert_days ?? ""}
                    /* Short, because the column is narrow and a placeholder
                       that clips reads as a broken field rather than as an
                       inherited value. The unit is in the header. */
                    placeholder="default"
                    title="Days before expiry this department wants warning. Empty takes the pharmacy's own setting."
                    disabled={list.isPending(c)}
                    onBlur={(e) => {
                      const raw = e.target.value.trim();
                      const next = raw === "" ? null : Number(raw);
                      if ((next ?? null) === (c.expiry_alert_days ?? null)) return;
                      // The range is the server's rule and is not repeated
                      // here. A refusal rolls the row back and shows what it
                      // said, which is one rule rather than two that can
                      // drift apart.
                      list.update(
                        c.id,
                        { expiry_alert_days: next },
                        () => api.put(`/api/stock-categories/${c.id}`,
                                      { name: c.name, expiry_alert_days: next }),
                        next === null
                          ? `${c.name} goes back to the pharmacy's own warning.`
                          : `${c.name} is now flagged ${next} days before expiry.`,
                      );
                    }}
                  />
                </td>
                {/* What a dispenser is offered while a patient waits.
                    Switched off, the department's lines stay on every stock
                    screen and every report and simply stop appearing in the
                    medicine search. Which is what keeps crisps and phone
                    credit off a prescription. */}
                <td>
                  {!list.isPending(c) && (
                    <label className="dept-dispensable">
                      <Checkbox
                        checked={c.dispensable}
                        onChange={(on) => list.update(
                          c.id, { dispensable: on },
                          () => api.put(`/api/stock-categories/${c.id}`, { dispensable: on }),
                          on
                            ? `${c.name} is now searched when dispensing.`
                            : `${c.name} no longer appears in the medicine search.`,
                        )}
                      >
                        {c.dispensable ? "Dispensed here" : "Shop only"}
                      </Checkbox>
                    </label>
                  )}
                </td>
                <td className="actions">
                  {/* Nothing to look at yet on a department the server has not
                      confirmed, and its id is a placeholder, so the link would
                      filter the catalogue by a number that does not exist. */}
                  {!list.isPending(c) && (
                    <EntityLink to={`/stock?category_id=${c.id}`}>
                      <button className="btn small secondary"><Eye size={14} weight="bold" /> See the lines</button>
                    </EntityLink>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
              {pick.bar}
      </table>
        </Refreshable>
        {rows.length === 0 && !list.loading && (
          <div className="empty">
            No departments yet. Every pharmacy groups its stock somehow. Adding
            those groups here is what makes the stocktake and the margin reports
            mean anything.
          </div>
        )}
      </div>

      {adding && (
        <div className="modal-backdrop" onClick={() => setAdding(false)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <ModalClose onClose={() => setAdding(false)} />
            <h2>New department</h2>
            <label className="field">
              Name
              <input value={form.name} autoFocus
                     onChange={(e) => setForm({ ...form, name: e.target.value })}
                     placeholder="e.g. Dispensary" />
            </label>
            <div className="form-row">
              <div className="field">
                <label>Your code</label>
                <input value={form.code}
                       onChange={(e) => setForm({ ...form, code: e.target.value })}
                       placeholder="as it appears on your own reports" />
              </div>
              <div className="field">
                <label>Target margin %</label>
                <input type="number" value={form.target_margin}
                       onChange={(e) => setForm({ ...form, target_margin: e.target.value })}
                       placeholder="optional" />
              </div>
            </div>
            <div className="modal-actions">
              <button className="btn ghost" onClick={() => setAdding(false)}><X size={14} weight="bold" /> Cancel</button>
              <BusyButton disabled={form.name.trim().length < 2} onClick={create}>
                Add it
              </BusyButton>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
