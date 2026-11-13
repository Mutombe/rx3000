import { useCallback, Fragment, useEffect, useState } from "react";
import { useToast } from "../components/Toast";
import { Refreshable, TableSkeleton } from "../components/Skeleton";
import { api, fmtDateTime, money, errorText  } from "../api";
import NewOrder from "../components/NewOrder";
import { EntityLink, TableSearch, useSearch } from "../components/Filters";
import PageTabs, { TabDef, usePageTabs } from "../components/PageTabs";
import { Product, PurchaseOrder } from "../types";
import Pagination, { Paged } from "../components/Pagination";
import { useClientPage } from "../hooks/useClientPage";
import { Lightning, Plus } from "@phosphor-icons/react";
import BusyButton from "../components/BusyButton";
import BuyingSuggestion from "../components/BuyingSuggestion";
import OrderFile from "../components/OrderFile";
import ReceiveDelivery from "../components/ReceiveDelivery";
import PageHead from "../components/PageHead";
import ReportsPicker from "../components/ReportsPicker";
import ExportButton from "../components/ExportButton";
import Th from "../components/Th";
import { useRowWork } from "../hooks/useRowWork";

type Tab = "orders" | "low" | "approve";


interface Approvals {
  /** Below zero means this pharmacy has not asked for approvals at all. */
  threshold: number;
  count: number;
  orders: (PurchaseOrder & { value: number })[];
}


export default function Orders() {
  const [orders, setOrders] = useState<PurchaseOrder[]>([]);
  /* A wholesaler rings about one order number, or somebody asks what is
     outstanding with one supplier. The status tabs answer neither. */
  const { q, setQ, shown } = useSearch(orders, (o) =>
    [o.order_number, o.supplier?.name, o.status]);
  const [loading, setLoading] = useState(true);
  const [meta, setMeta] = useState<Paged<PurchaseOrder> | null>(null);
  const [page, setPage] = useState(1);
  const [perPage, setPerPage] = useState(50);
  // Null until the shelf has answered. An empty array meant the reorder tab
  // could say nothing was low before it had asked, which is how a shelf runs
  // out.
  const [lowStock, setLowStock] = useState<Product[] | null>(null);
  const [lowUnknown, setLowUnknown] = useState(false);
  // A reorder sheet needs every shortfall to decide from; the DOM does not.
  const lowStockRows = useClientPage<Product>(lowStock ?? [], 25);
  const [expanded, setExpanded] = useState<number | null>(null);
  const toast = useToast();
  const work = useRowWork();
  /** Orders over the pharmacy's threshold that nobody has signed off. */
  const [approvals, setApprovals] = useState<Approvals | null>(null);

  const loadApprovals = useCallback(() => {
    api.get<Approvals>("/api/orders/awaiting-approval")
      .then(setApprovals)
      .catch(() => {
        // Deliberately silent: where a pharmacy has not asked for approvals
        // this is simply empty, and the rest of the page is unaffected.
      });
  }, []);
  useEffect(loadApprovals, [loadApprovals]);

  /** Sign one off. The server refuses if you raised it yourself, which is
   *  the whole of the control, and says so. */
  async function approve(order: PurchaseOrder) {
    // An order sits in somebody's approval queue and is approved with a press.
    // The row said nothing while the server thought about it, so a buyer
    // clearing a queue could not tell an approved order from one they had not
    // pressed yet.
    await work.run(order.id, "Approving it…",
      () => api.post<{ message: string }>(`/api/orders/${order.id}/approve`),
      { ok: (said) => said.message,
        failed: `${order.order_number} was not approved. It is still waiting.`,
        after: () => { loadApprovals(); load(); } });
  }
  const [raising, setRaising] = useState(false);
  const [receiving, setReceiving] = useState<PurchaseOrder | null>(null);

  const TABS: TabDef<Tab>[] = [
    { key: "orders", label: "Purchase orders", count: loading ? null : orders.length },
    { key: "low", label: "Reorder needs",
      count: lowUnknown ? undefined : lowStock ? lowStock.length : null,
      hint: "Products at or below their reorder level" },
    /* THE QUEUE. Without one, approval is a thing somebody discovers at the
       moment they try to send — the worst time, and usually the wrong
       person. Hidden entirely where the pharmacy has not asked for
       approvals, because an empty tab that can never fill is clutter. */
    ...(approvals && approvals.threshold >= 0
      ? [{ key: "approve" as Tab, label: "Waiting for approval",
           count: approvals.count,
           hint: `Orders worth more than ${money(approvals.threshold)}` }]
      : []),
  ];
  const [tab, setTab] = usePageTabs<Tab>(TABS, "orders");

  function load() {
    setLoading(true);
    api
      .get<Paged<PurchaseOrder>>(`/api/orders/paged?page=${page}&per_page=${perPage}`)
      .then((r) => {
        setOrders(r.items);
        setMeta(r);
        if (r.page !== page) setPage(r.page);
      })
      .catch((e) => toast.error(errorText(e)))
      .finally(() => setLoading(false));
    api.get<Product[]>("/api/products?low_stock=true")
      .then((r) => { setLowStock(r); setLowUnknown(false); })
      // What is low is the reason somebody opened this screen. An empty list
      // read as "nothing needs ordering", which is how a shelf runs out.
      .catch(() => { setLowStock([]); setLowUnknown(true); });
  }

  useEffect(load, [page, perPage]);

  /* THE SWEEP PROPOSES; THE BUYER DECIDES.
   *
   * This used to raise a purchase order per supplier on one press and report
   * a count. The first sight of what had been decided was a list of drafts
   * already in the database, and the only way to disagree with a line was to
   * cancel an order. A suggestion nobody sees before it happens is not a
   * suggestion, and what people do with one is take all of it or none of it.
   *
   * The lines that could not be decided — no supplier on record, a count
   * below nothing, a maximum level set under what a line sells — are shown
   * on the proposal itself, which is the only place anybody would see them.
   */
  const [suggesting, setSuggesting] = useState(false);
  /** The order somebody is looking at as a file, if any. */
  const [asFile, setAsFile] = useState<PurchaseOrder | null>(null);

  /** Send it for real. This used to set the status to "sent" and the order
   *  never left the building. */
  async function send(order: PurchaseOrder) {
    await work.run(order.id, "Sending it to the supplier…",
      () => api.post<{ message: string }>(`/api/orders/${order.id}/send`),
      { ok: (said) => said.message,
        failed: `${order.order_number} was not sent. It is still here to send.`,
        after: load });
  }

  async function setStatus(order: PurchaseOrder, status: string) {
    await work.run(order.id, `Marking it ${status}…`,
      () => api.post(`/api/orders/${order.id}/status?status=${status}`),
      { failed: `${order.order_number} is still ${order.status}.`, after: load });
  }

  const badge = (s: string) =>
    s === "received" ? "ok" : s === "sent" ? "warn" : s === "cancelled" ? "danger" : "muted";

  return (
    <>
      {suggesting && (
        <BuyingSuggestion
          onClose={() => setSuggesting(false)}
          onRaised={(message) => {
            setSuggesting(false);
            toast.ok(message);
            load();
          }}
        />
      )}
      {asFile && (
        <OrderFile orderId={asFile.id} orderNumber={asFile.order_number}
                   onClose={() => setAsFile(null)} />
      )}
      <PageHead
        title="Procurement"
        hint="Purchase orders fully integrated with stock control"
        // What was ordered, what it cost and what has not arrived. A buyer
        // argues with a wholesaler from a sheet, not from a screen.
        take={<ExportButton dataset="orders" />}
        // The sweep covers the routine.
        also={
          <button className="btn secondary" onClick={() => setSuggesting(true)}>
            <Lightning size={15} weight="fill" /> What is worth buying
          </button>
        }
        reports={
          <ReportsPicker module="Procurement" first={[
            "purchase_orders", "goods_received_not_invoiced",
            "order_price_difference"
          ]} />
        }
        // This covers every reason a pharmacy actually telephones a
        // wholesaler, none of which is routine.
        primary={
          <button className="btn primary" onClick={() => setRaising(true)}>
            <Plus size={15} weight="bold" /> New order
          </button>
        }
      />

      {raising && (
        <NewOrder onClose={() => setRaising(false)} onCreated={load} />
      )}

      <PageTabs tabs={TABS} tab={tab} setTab={setTab} />

      {tab === "orders" && (
        <div className="card">
          {/* The search comes before the ghost table rather than inside
              it: the field and its placeholder are the same on every visit
              and can be typed into before a row has landed. Only the count
              beside them is fetched. */}
          <TableSearch ready={!loading} value={q} onChange={setQ}
                         placeholder="Find an order or a supplier…"
                         shown={shown.length} total={orders.length} />
          <Refreshable
            loading={loading}
            hasData={orders.length > 0}
            skeleton={<TableSkeleton cols={8} rowHeight={55}
              headers={["", "Order", "Supplier", "Status", "Raised", "Lines",
                        "Value", ""]}
              widths={["3ch", "14ch", "20ch", "12ch", "16ch", "7ch", "12ch", "10ch"]} />}
          >
            <table>
              <thead>
                <tr>
                  {/* Measured: the chevron wants 35px, the order number 95,
                      the status 97, the date 149, the count 74 and the value
                      89. They say so, and the supplier takes the rest —
                      "UPD (United Pharmaceutical Distributors)" is the
                      longest value in the table and the one nobody can do
                      without. Equal shares gave it 108px. */}
                  <th className="ord-open" />
                  <Th className="ord-no">Order</Th>
                  <Th>Supplier</Th>
                  <Th className="ord-state">Status</Th>
                  <Th className="ord-when">Raised</Th>
                  <Th className="num col-count">Lines</Th>
                  <Th className="num ord-value">Value</Th>
                  <th className="actions" />
                </tr>
              </thead>
              <tbody>
                {shown.map((o) => {
                  const open = expanded === o.id;
                  const value = o.items.reduce((s, i) => s + i.unit_cost * i.quantity_ordered, 0);
                  return (
                    <Fragment key={o.id}>
                      <tr className="row-click" onClick={() => setExpanded(open ? null : o.id)}>
                        <td style={{ width: 22 }} className="muted">{open ? "▾" : "▸"}</td>
                        <td><EntityLink to={`/orders/${o.id}`}><span className="mono">{o.order_number}</span></EntityLink></td>
                        <td><EntityLink kind="supplier" id={o.supplier_id}>{o.supplier?.name}</EntityLink></td>
                        <td><span className={`badge ${badge(o.status)}`}>{o.status}</span></td>
                        <td className="muted">{fmtDateTime(o.created_at)}</td>
                        <td className="num">{o.items.length}</td>
                        <td className="num">{money(value)}</td>
                        <td className="actions" onClick={(e) => e.stopPropagation()}>
                          {/* The order as the wholesaler's own system reads
                              it. Offered on every order, not only a draft: the
                              question "what exactly did we send them" is asked
                              about one already sent. */}
                          <button className="ghost small"
                                  onClick={() => setAsFile(o)}>File</button>
                          {o.status === "draft" && <BusyButton className="small" busyLabel="Sending…" onClick={() => send(o)}>Send</BusyButton>}
                          {o.status === "sent" && <button className="small" onClick={() => setReceiving(o)}>Receive</button>}
                          {o.status !== "received" && o.status !== "cancelled" && (
                            <BusyButton className="ghost small" onClick={() => setStatus(o, "cancelled")}>Cancel</BusyButton>
                          )}
                        </td>
                      </tr>
                      {open && (
                        <tr className="detail-row">
                          <td colSpan={8}>
                            {o.notes && <div className="muted" style={{ marginBottom: 8 }}>{o.notes}</div>}
                            <div className="line-list">
                              {o.items.map((i) => (
                                <div key={i.id}>
                                  <span>{i.product?.name} {i.product?.strength}</span>
                                  <span className="muted">{i.quantity_received}/{i.quantity_ordered} received</span>
                                  <span className="num">{money(i.unit_cost)} ea</span>
                                  <b className="num">{money(i.unit_cost * i.quantity_ordered)}</b>
                                </div>
                              ))}
                            </div>
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  );
                })}
              </tbody>
            </table>
            {meta && (
            <Pagination
              meta={meta}
              noun="orders"
              onPage={setPage}
              onPerPage={(n) => { setPerPage(n); setPage(1); }}
            />
          )}
        </Refreshable>
          {!loading && orders.length === 0 && (
            <div className="empty">No purchase orders yet, generate them from reorder levels.</div>
          )}
        </div>
      )}

      {tab === "approve" && (
        <div className="card">
          <div className="card-head">
            <div>
              <h3>Waiting for a second signature</h3>
              <span className="muted small">
                This pharmacy asks somebody else to sign off an order worth
                more than {money(approvals?.threshold ?? 0)}. You cannot
                approve one you raised yourself.
              </span>
            </div>
          </div>
          {(approvals?.orders.length ?? 0) === 0 ? (
            <div className="empty">
              <b>Nothing is waiting.</b>
              <p>Orders under the threshold go straight out.</p>
            </div>
          ) : (
            <div className="table-wrap">
              <table className="dt">
                <thead>
                  <tr>
                    <Th>Order</Th><Th>Supplier</Th><Th>Raised</Th>
                    <Th className="num">Worth</Th><th className="actions" />
                  </tr>
                </thead>
                <tbody>
                  {approvals!.orders.map((o) => (
                    <tr key={o.id}>
                      <td>
                        <EntityLink to={`/orders/${o.id}`}>{o.order_number}</EntityLink>
                      </td>
                      <td>{o.supplier?.name ?? <span className="muted">None</span>}</td>
                      <td className="small">{fmtDateTime(o.created_at)}</td>
                      <td className="num"><b>{money(o.value)}</b></td>
                      <td className="actions">
                        <BusyButton className="small" busyLabel="Approving…"
                                    onClick={() => approve(o)}>
                          Approve
                        </BusyButton>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {tab === "low" && (
        <div className="card">
          <table>
            <thead><tr><Th>Product</Th><Th className="num">On hand</Th><Th className="num">Reorder level</Th><Th className="num">Suggested qty</Th></tr></thead>
            <tbody>
              {lowStockRows.items.map((p: Product) => (
                <tr key={p.id}>
                  <td>{p.name} {p.strength}</td>
                  <td className="num"><span className="badge danger">{p.quantity_on_hand}</span></td>
                  <td className="num">{p.reorder_level}</td>
                  <td className="num">{Math.max(p.reorder_quantity, p.reorder_level - p.quantity_on_hand)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <Pagination meta={lowStockRows.meta} onPage={lowStockRows.setPage} noun="products" />
          {lowUnknown ? (
            <div className="empty">
              What is low could not be read, so this is not a statement that
              nothing needs ordering. Reload the page.
            </div>
          ) : lowStock && lowStock.length === 0 && (
            <div className="empty">Nothing is at or below its reorder level</div>
          )}
        </div>
      )}

      {receiving && (
        <ReceiveDelivery
          order={receiving}
          onCancel={() => setReceiving(null)}
          onDone={(said) => { setReceiving(null); toast.ok(said); load(); }}
        />
      )}
    </>
  );
}
