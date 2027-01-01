/** The wholesalers, and the ability to keep them right.
 *
 *  There was no supplier list. `POST`, `PUT` and `DELETE /suppliers` had all
 *  existed for some time with no caller anywhere, so a supplier could be
 *  reached only by following a link from an order, and could not be created,
 *  corrected or retired from the product at all. Adding one meant a developer.
 *
 *  THE BANK ACCOUNT IS THE POINT
 *
 *  The endpoint that updates a supplier carries a comment saying why: "a
 *  wholesaler changes its bank account, which they do, and which is exactly
 *  the message a fraudster imitates". The field was accepted on the way in and
 *  never returned, so a pharmacy could record the new number and had no way to
 *  read it back and check it — which is the whole reason for recording it. It
 *  is shown here, and changing it is deliberately a little louder than
 *  changing a phone number.
 *
 *  RETIRED, NEVER DELETED. Their name is on every order they ever filled, and
 *  the server refuses to retire one that is still owed money: a creditor that
 *  stops appearing on the ageing is a debt nobody pays.
 */
import { useEffect, useMemo, useState } from "react";
import Pagination from "../components/Pagination";
import { Archive, ArrowCounterClockwise, Barcode, PencilSimple, Plus, Receipt, Warning, X } from "@phosphor-icons/react";
import { Link } from "react-router-dom";

import { api, errorText } from "../api";
import ModalClose from "../components/ModalClose";
import { useConfirm } from "../components/Confirm";
import Checkbox from "../components/Checkbox";
import { EntityLink, FilterToggle } from "../components/Filters";
import { Refreshable, TableSkeleton } from "../components/Skeleton";
import { useToast } from "../components/Toast";
import SupplierCatalogue from "../components/SupplierCatalogue";
import BusyButton from "../components/BusyButton";
import { useOptimisticList, rowClass } from "../hooks/useOptimisticList";
import Person from "../components/Person";
import PageHead from "../components/PageHead";
import ReportsPicker from "../components/ReportsPicker";
import ExportButton from "../components/ExportButton";
import Th from "../components/Th";
import Proportions from "../components/Proportions";
import { useRowPicker } from "../hooks/useRowPicker";
import BulkAction from "../components/BulkAction";

interface Supplier {
  id: number;
  name: string;
  contact_person: string;
  phone: string;
  email: string;
  account_number: string;
  payment_terms: string;
  notes: string;
  vendor_number: string;
  vat_number: string;
  tin_number: string;
  address: string;
  bank_account_name: string;
  bank_name: string;
  bank_branch: string;
  active: boolean;
}

/** How a wholesaler has actually behaved, from the buying record. Loaded
 *  apart from the list on purpose: it is the more expensive query of the two,
 *  and a supplier list that will not open because a performance figure could
 *  not be worked out is a worse list than one without the figure. */
interface Behaviour {
  supplier_id: number;
  fill_rate: number | null;
  short_orders: number;
  avg_days: number | null;
  orders: number;
  units_outstanding: number;
  spend: number;
  delivers: boolean;
  few_orders: boolean;
}

/** One width per column, in column order, read by both the ghost and the
 *  table itself.
 *
 *  THE GHOST AND THE TABLE WERE TWO DIFFERENT SHAPES. This array already
 *  existed, beside the skeleton, and never reached the table - which declared
 *  its own widths as percentages in the stylesheet, and did not get them
 *  either, because five percentages summing to 93% cannot coexist with two
 *  columns measured in rem. See the note on `.sup-table` in styles.css.
 *
 *  `4rem` is what `.bulk-tick` measures and `11rem` the standing width of an
 *  action column - a floor, not the answer: `Proportions` reads the real
 *  figure out of `--actions-w`, which for this table is 27.5rem. */
const COLUMNS = ["4rem", "20ch", "18ch", "16ch", "10ch", "10ch", "11rem"];

const BLANK = {
  name: "", contact_person: "", phone: "", email: "",
  account_number: "", payment_terms: "", notes: "",
  // What the creditors ledger needs. Asked for by the accountants setting
  // that section up: "we need to create vendor numbers, put their Vat and
  // Tin numbers, addresses, contact details and bank details".
  vendor_number: "", vat_number: "", tin_number: "", address: "",
  bank_account_name: "", bank_name: "", bank_branch: "",
};

export default function Suppliers() {
  const toast = useToast();
  const confirm = useConfirm();
  const [q, setQ] = useState("");
  /* A PAGE AT A TIME. CareXpress has 212 wholesalers on file and every one
   * was drawn on open - a table nobody scrolls to the end of, and 212 rows
   * of league figures rendered to show eleven.
   *
   * Paged HERE rather than at `/suppliers`, deliberately: that endpoint is
   * what every order screen's supplier dropdown reads, and a dropdown that
   * silently offers the first 25 wholesalers is a worse fault than the one
   * being fixed. The list is small enough to hold; it is the DRAWING that
   * needed bounding. */
  const [page, setPage] = useState(1);
  const [perPage, setPerPage] = useState(25);
  const [showRetired, setShowRetired] = useState(false);
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<Supplier | null>(null);
  /** The supplier whose catalogue numbers somebody is teaching us. */
  const [teaching, setTeaching] = useState<Supplier | null>(null);

  const list = useOptimisticList<Supplier>({
    load: () => api.get<Supplier[]>("/api/suppliers"),
    key: (s) => s.id,
  });

  const reload = list.reload;

  const [records, setRecords] = useState<Record<number, Behaviour> | null>(null);
  useEffect(() => {
    api.get<{ suppliers: Behaviour[] }>("/api/suppliers/league")
      .then((r) => setRecords(Object.fromEntries(
        r.suppliers.map((s) => [s.supplier_id, s]))))
      // Deliberately quiet, and the column says "not known" rather than
      // going blank: the list itself is unaffected and a toast about a
      // figure nobody asked for is noise on a screen somebody opened to
      // change a phone number.
      .catch(() => setRecords({}));
  }, []);

  const shown = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return list.items.filter((s) => {
      if (!showRetired && s.active === false) return false;
      if (!needle) return true;
      // A BOOKKEEPER SEARCHES BY THE NUMBER ON THE STATEMENT, which is the
      // vendor number far more often than the name - the statement says
      // "A/C 10042", and the name on it is abbreviated.
      return [s.name, s.contact_person, s.phone, s.email, s.account_number,
              s.vendor_number, s.vat_number, s.tin_number]
        .some((v) => (v || "").toLowerCase().includes(needle));
    });
  }, [list.items, q, showRetired]);

  async function retire(s: Supplier) {
    const ok = await confirm({
      title: `Retire ${s.name}?`,
      body: "They stay on every order they ever filled. They simply stop being "
          + "offered when a new order is raised. The server refuses this while "
          + "they are still owed money.",
      confirmLabel: "Retire them",
    });
    if (!ok) return;
    await list.update(
      s.id, { active: false } as Partial<Supplier>,
      () => api.delete(`/api/suppliers/${s.id}`),
      `${s.name} retired.`);
  }

  async function restore(s: Supplier) {
    await list.update(
      s.id, { active: true } as Partial<Supplier>,
      () => api.put(`/api/suppliers/${s.id}`, { active: true }),
      `${s.name} is back on the list.`);
  }

  /* A NARROWED LIST STARTS AT ITS FIRST PAGE, or typing a search while on
   * page 4 shows nothing and reads as "no supplier matches that". */
  useEffect(() => { setPage(1); }, [q, showRetired, perPage]);

  const pages = Math.max(1, Math.ceil(shown.length / perPage));
  const here = useMemo(
    () => shown.slice((page - 1) * perPage, page * perPage),
    [shown, page, perPage]);
  const meta = {
    total: shown.length, page, pages, per_page: perPage,
    showing_from: shown.length === 0 ? 0 : (page - 1) * perPage + 1,
    showing_to: Math.min(shown.length, page * perPage),
  };

  /* Ticks, the bar and the export. The rows passed are the ones ON
     SCREEN, so a filter or a page turn drops the ticks for anything
     that left; see hooks/useRowPicker.tsx. */
  /* THE BUTTONS FOLLOW THE TICKS, NOT THE PAGE.
     Retiring a supplier who is already retired is not an action, it is a
     refusal waiting to happen, and a bar offering both verbs at once makes the
     operator work out which of their eleven rows each one applies to. So each
     verb appears only while something ticked can take it, and acts only on
     those rows. Ticking the whole list with "show retired" on therefore offers
     both, and neither touches a row that is already the way it asks for. */
  const pick = useRowPicker(shown ?? [], (s) => s.id, {
    noun: "supplier",
    actions: (picked, picker) => {
      const working = picked.filter((s) => s.active !== false);
      const retired = picked.filter((s) => s.active === false);
      return (
        <>
          {working.length > 0 && (
            <BulkAction rows={working} label={`Retire ${working.length}`}
                        icon={<Archive size={14} weight="bold" />} tone="danger"
                        plan={{
                          ask: {
                            title: `Retire ${working.length} supplier`
                                 + `${working.length === 1 ? "" : "s"}?`,
                            body: "They stay on every order they ever filled. "
                                + "They simply stop being offered when a new "
                                + "order is raised. The server refuses this for "
                                + "anybody who is still owed money, and those "
                                + "are named afterwards and stay ticked.",
                            confirmLabel: "Retire them",
                            destructive: true,
                          },
                          each: (s) => api.delete(`/api/suppliers/${s.id}`),
                          name: (s) => s.name,
                          ok: (n) => `${n} supplier${n === 1 ? "" : "s"} retired.`,
                          refused: "are still owed money and stay on the list",
                          after: () => list.reload(),
                          settle: picker.keepOnly,
                        }} />
          )}
          {retired.length > 0 && (
            <BulkAction rows={retired} label={`Restore ${retired.length}`}
                        icon={<ArrowCounterClockwise size={14} weight="bold" />}
                        plan={{
                          each: (s) => api.put(`/api/suppliers/${s.id}`,
                                               { active: true }),
                          name: (s) => s.name,
                          ok: (n) => `${n} supplier${n === 1 ? "" : "s"} `
                                   + `back on the list.`,
                          refused: "could not be restored",
                          after: () => list.reload(),
                          settle: picker.keepOnly,
                        }} />
          )}
        </>
      );
    },
  });
  return (
    <>
      {teaching && (
        <SupplierCatalogue supplierId={teaching.id}
                           supplierName={teaching.name}
                           onClose={() => setTeaching(null)} />
      )}
      <PageHead
        title="Suppliers"
        hint="Who this pharmacy buys from, and how they are paid"
        // Account numbers and terms, which is what a bookkeeper setting up
        // payments asks for and what a new branch is opened with.
        take={<ExportButton dataset="suppliers" />}
        reports={
          <ReportsPicker module="Procurement" first={[
            "supplier_performance", "purchases_by_supplier",
            "order_price_difference"
          ]} />
        }
        primary={
          <button className="btn primary" onClick={() => setAdding(true)}>
            <Plus size={14} weight="bold" /> New supplier
          </button>
        }
      />

      <div className="card">
        <div className="toolbar">
          <input type="search" value={q} placeholder="Name, contact, phone or account…"
                 onChange={(e) => setQ(e.target.value)} />
          <FilterToggle checked={showRetired} onChange={setShowRetired}
                        hint="Include wholesalers this pharmacy no longer buys from">
            Show retired
          </FilterToggle>
        </div>

        {/* Six columns, because the table has six. It claimed five, so the
            ghost was a column short of the thing it stands in for and the
            page shifted sideways the moment the wholesalers landed. */}
        <Refreshable loading={list.loading} hasData={list.items.length > 0}
                     skeleton={<TableSkeleton cols={7}
                       headers={["", "Supplier", "Contact", "How they arrive",
                                 "Paid to", "Terms", ""]}
                       widths={COLUMNS} />}>
          {shown.length === 0 ? (
            <div className="empty">
              <b>No supplier matches that.</b>
              <p>Every wholesaler this pharmacy orders from should be here.</p>
            </div>
          ) : (
            <div className="table-wrap">
              {/* Widths given rather than left to the browser. Shared out by
                  content the contact column lost to two columns that are
                  mostly empty, and the email clipped mid-word with no
                  ellipsis — which reads as a rendering fault rather than as
                  a long address. */}
              <table className="dt sup-table">
                <Proportions widths={COLUMNS} />
                <thead>
                  <tr>
              {pick.head}
                    <Th>Supplier</Th><Th>Contact</Th>
                    {/* The column a buyer renewing terms argues from. It was
                        in the purchase orders all along and had no screen. */}
                    <Th>How they arrive</Th>
                    <Th>Paid to</Th>
                    <Th>Terms</Th><th className="actions" />
                  </tr>
                </thead>
                <tbody>
                  {here.map((s) => (
                    <tr key={s.id}
                        className={[s.active === false ? "is-muted" : "",
                                    rowClass(list.stateOf(s))]
                          .filter(Boolean).join(" ") || undefined}>
                {pick.cell(s)}
                      <td>
                        <EntityLink to={`/suppliers/${s.id}`}>{s.name}</EntityLink>
                        {s.active === false && <span className="badge">Retired</span>}
                        {s.notes && <div className="muted small wrap">{s.notes}</div>}
                      </td>
                      <td>
                        <Person name={s.contact_person} absent="Nobody named"
                                meta={s.phone || undefined} />
                        {/* Truncated with an ellipsis and its full value on
                            hover: an address that simply stops mid-word looks
                            broken, and one that wraps to three lines pushes
                            every row apart. */}
                        {s.email && (
                          <div className="muted small sup-email" title={s.email}>
                            {s.email}
                          </div>
                        )}
                      </td>
                      <td>
                        <SupplierRecord record={records?.[s.id]}
                                        loading={records === null} />
                      </td>
                      {/* The bank account, readable at last. A payment made
                          against a stale number is not a data-entry problem. */}
                      <td className="mono small">
                        {s.account_number || <span className="muted">Not recorded</span>}
                      </td>
                      <td className="small">
                        {s.payment_terms || <span className="muted">None agreed</span>}
                      </td>
                      <td className="actions">
                        <button className="btn ghost small"
                                disabled={list.isPending(s)}
                                onClick={() => setEditing(s)}><PencilSimple size={14} weight="bold" /> 
                          Edit
                        </button>
                        {/* What they call our lines. An order to them carries
                            their own catalogue number where we hold it, and
                            goes out with that column blank where we do not. */}
                        <button className="btn ghost small"
                                onClick={() => setTeaching(s)}>
                          <Barcode size={14} weight="bold" /> Their codes
                        </button>
                        {/* THE ROW COULD RETIRE THEM AND NOT SEND THEM A
                            STATEMENT, which is the wrong way round: one is
                            done once in a supplier's life and the other
                            every month. Asked in those words - "you're
                            leaving the buttons like Retire in the main page
                            list and yet you dont put Statement download".
                            It opens the record where the window is chosen,
                            because a statement with no period on it is not
                            the document a creditor is sent. */}
                        <Link className="btn ghost small"
                              to={`/suppliers/${s.id}?statement=1`}>
                          <Receipt size={14} weight="bold" /> Statement
                        </Link>
                        {s.active === false ? (
                          <button className="btn ghost small"
                                  disabled={list.isPending(s)}
                                  onClick={() => void restore(s)}><ArrowCounterClockwise size={14} weight="bold" /> 
                            Restore
                          </button>
                        ) : (
                          <button className="btn ghost small"
                                  disabled={list.isPending(s)}
                                  onClick={() => void retire(s)}><Archive size={14} weight="bold" /> 
                            Retire
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
                    {pick.bar}
      </table>
            {/* Under the table, on its own answer. The whole filtered list
                is what the pager counts, because that is what somebody is
                paging THROUGH - the tick-all above deliberately still
                reaches every filtered row, which is why it says how many. */}
            {shown.length > perPage && (
              <Pagination meta={meta} onPage={setPage}
                          onPerPage={(size) => { setPerPage(size); setPage(1); }}
                          noun="supplier" />
            )}
            </div>
          )}
        </Refreshable>
      </div>

      {(adding || editing) && (
        <SupplierForm
          supplier={editing}
          onClose={() => { setAdding(false); setEditing(null); }}
          onSaved={() => { setAdding(false); setEditing(null); void reload(); }}
        />
      )}
    </>
  );
}

/** Add or correct one supplier. */
function SupplierForm({ supplier, onClose, onSaved }: {
  supplier: Supplier | null;
  onClose: () => void;
  onSaved: () => void;
}) {
  const toast = useToast();
  // FROM BLANK OUTWARDS, so a field added to the record is a field this
  // form carries. Listing them by hand is how the editor silently stopped
  // offering half of a supplier: anything not named here read as empty on
  // open and was saved back as empty.
  const [form, setForm] = useState(() => supplier
    ? { ...BLANK,
        name: supplier.name, contact_person: supplier.contact_person,
        phone: supplier.phone, email: supplier.email,
        account_number: supplier.account_number,
        payment_terms: supplier.payment_terms, notes: supplier.notes,
        vendor_number: supplier.vendor_number || "",
        vat_number: supplier.vat_number || "",
        tin_number: supplier.tin_number || "",
        address: supplier.address || "",
        bank_account_name: supplier.bank_account_name || "",
        bank_name: supplier.bank_name || "",
        bank_branch: supplier.bank_branch || "" }
    : { ...BLANK });

  const set = (k: keyof typeof form) => (v: string) =>
    setForm((f) => ({ ...f, [k]: v }));

  /* Changing a bank account is the one field worth a second look. The reason
     is in the endpoint's own comment: it is precisely the change a fraudster
     imitates, and the pharmacy pays whatever number is on file. */
  const accountChanged = Boolean(
    supplier && form.account_number.trim() !== (supplier.account_number || "").trim());

  async function save() {
    const name = form.name.trim();
    if (name.length < 2) {
      toast.error("A supplier needs a name. It is on every order they send.");
      return;
    }
    try {
      if (supplier) {
        await api.put(`/api/suppliers/${supplier.id}`, { ...form, name });
        toast.ok(`${name} updated.`);
      } else {
        await api.post("/api/suppliers", { ...form, name });
        toast.ok(`${name} added.`);
      }
      onSaved();
    } catch (e) {
      toast.error(errorText(e, "That supplier could not be saved."));
    }
  }

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <ModalClose onClose={onClose} />
        <h2>{supplier ? supplier.name : "New supplier"}</h2>
        <p className="muted">
          Who they are, and where their money goes.
        </p>

        <div className="form-row">
          <div className="field span-7">
            <label htmlFor="sup-name">Name</label>
            <input data-caps id="sup-name" value={form.name} autoFocus maxLength={160}
                   onChange={(e) => set("name")(e.target.value)}
                   placeholder="e.g. Pharmanova" />
          </div>
          <div className="field span-5">
            <label htmlFor="sup-contact">Contact</label>
            <input data-caps id="sup-contact" value={form.contact_person} maxLength={120}
                   onChange={(e) => set("contact_person")(e.target.value)}
                   placeholder="who to ring" />
          </div>
        </div>

        <div className="form-row">
          <div className="field span-6">
            <label htmlFor="sup-phone">Phone</label>
            <input id="sup-phone" value={form.phone} maxLength={30}
                   onChange={(e) => set("phone")(e.target.value)} />
          </div>
          <div className="field span-6">
            <label htmlFor="sup-email">Email</label>
            <input id="sup-email" value={form.email} maxLength={120}
                   onChange={(e) => set("email")(e.target.value)} />
          </div>
        </div>

        {/* THEIR CODE AND THEIR TAX NUMBERS, which is what a creditors
            ledger is reconciled on. A statement from a wholesaler is headed
            with the vendor number, not with the name as this register
            spells it. */}
        <div className="form-row">
          <div className="field span-4">
            <label htmlFor="sup-vendor">Vendor number</label>
            <input id="sup-vendor" className="mono" value={form.vendor_number}
                   maxLength={40}
                   onChange={(e) => set("vendor_number")(e.target.value)}
                   placeholder="their code for this account" />
          </div>
          <div className="field span-4">
            <label htmlFor="sup-vat">VAT number</label>
            <input id="sup-vat" className="mono" value={form.vat_number}
                   maxLength={40}
                   onChange={(e) => set("vat_number")(e.target.value)} />
          </div>
          <div className="field span-4">
            <label htmlFor="sup-tin">TIN</label>
            <input id="sup-tin" className="mono" value={form.tin_number}
                   maxLength={40}
                   onChange={(e) => set("tin_number")(e.target.value)} />
          </div>
        </div>

        <div className="form-row">
          <div className="field span-12">
            <label htmlFor="sup-address">Address</label>
            <input id="sup-address" value={form.address} maxLength={400}
                   onChange={(e) => set("address")(e.target.value)}
                   placeholder="where a remittance advice and a return go" />
          </div>
        </div>

        <div className="form-row">
          <div className="field span-7">
            <label htmlFor="sup-account">Bank account</label>
            <input id="sup-account" className="mono" value={form.account_number}
                   maxLength={60}
                   onChange={(e) => set("account_number")(e.target.value)}
                   placeholder="the account payments go to" />
            <span className="hint">
              Every payment goes here. Check a change against something other
              than the message that asked for it.
            </span>
          </div>
          <div className="field span-5">
            <label htmlFor="sup-terms">Payment terms</label>
            <input id="sup-terms" value={form.payment_terms} maxLength={60}
                   onChange={(e) => set("payment_terms")(e.target.value)}
                   placeholder="e.g. 30 days" />
          </div>
        </div>

        {/* WHOSE ACCOUNT IT IS, WHICH IS THE CHECK. The warning below says a
            wholesaler changing its bank account is indistinguishable from a
            fraudster pretending to - but a clerk can only tell them apart
            against something, and a number on its own matches nothing. A
            payment to a personal name on a wholesaler's invoice is the thing
            somebody is supposed to notice. */}
        <div className="form-row">
          <div className="field span-5">
            <label htmlFor="sup-acctname">Account name</label>
            <input id="sup-acctname" value={form.bank_account_name}
                   maxLength={120}
                   onChange={(e) => set("bank_account_name")(e.target.value)}
                   placeholder="as the bank has it" />
          </div>
          <div className="field span-4">
            <label htmlFor="sup-bank">Bank</label>
            <input id="sup-bank" value={form.bank_name} maxLength={120}
                   onChange={(e) => set("bank_name")(e.target.value)} />
          </div>
          <div className="field span-3">
            <label htmlFor="sup-branch">Branch</label>
            <input id="sup-branch" value={form.bank_branch} maxLength={120}
                   onChange={(e) => set("bank_branch")(e.target.value)} />
          </div>
        </div>

        {accountChanged && (
          <div className="alert warn">
            <Warning size={15} weight="fill" /> You are changing where{" "}
            {supplier?.name} gets paid. A wholesaler really does change its bank
            account, and it is also exactly the message a fraudster sends.
            Confirm it by ringing the number you already had, not one in the
            message.
          </div>
        )}

        <div className="field">
          <label htmlFor="sup-notes">Notes <span className="muted">optional</span></label>
          <input id="sup-notes" value={form.notes} maxLength={400}
                 onChange={(e) => set("notes")(e.target.value)}
                 placeholder="delivery days, minimum order, anything worth knowing" />
        </div>

        <div className="modal-foot">
          <BusyButton className="btn primary" onClick={save}
                      disabled={form.name.trim().length < 2}
                      busyLabel="Saving…">
            {supplier ? "Save" : "Add supplier"}
          </BusyButton>
        </div>
      </div>
    </div>
  );
}

/** One wholesaler's delivery record, in the width of a table cell.
 *
 *  Two facts and no score: what arrived of what was asked for, and how long
 *  it took. See services/supplier_record for why there is no number out of
 *  five, and why a blended one would be worse than either fact alone.
 */
function SupplierRecord({ record, loading }: {
  record: Behaviour | undefined;
  loading: boolean;
}) {
  if (loading) return <span className="muted small">…</span>;
  if (!record || !record.orders) {
    return <span className="muted small">Never ordered from</span>;
  }
  // Waiting on them is not failing. An order still in transit used to drag
  // this to a red "0% arrives", which branded most of the supplier list as
  // total failures on the strength of having ordered from them yesterday.
  if (record.fill_rate === null) {
    // Longer than the column, and a sentence rather than a figure: shortened
    // with the whole of it on the hover, which is a shortened cell rather than
    // text that stops mid word.
    const said = record.units_outstanding
      ? `${record.units_outstanding} unit(s) still to come`
      : `${record.orders} order(s), none delivered yet`;
    return <span className="muted small clip" title={said}>{said}</span>;
  }
  return (
    <div className="sup-record">
      <span className={`badge ${record.delivers ? "ok" : "bad"}`}>
        {Math.round(record.fill_rate * 100)}% arrives
      </span>
      <span className="muted small">
        {[
          record.avg_days !== null ? `${record.avg_days} days` : "",
          record.short_orders ? `${record.short_orders} short` : "",
          record.few_orders ? `${record.orders} order(s) only` : "",
        ].filter(Boolean).join(" · ")}
      </span>
    </div>
  );
}
