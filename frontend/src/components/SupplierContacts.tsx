/** The people a pharmacy actually deals with at one wholesaler.
 *
 *  `Supplier` carries one name, one telephone number and one address, and a
 *  wholesaler has none of those singular: the person who takes an order, the
 *  person who answers a query about an invoice and the person who
 *  reschedules a delivery are three people. Asked for in those words.
 *
 *  THE PRIMARY IS MARKED AND IS NOT A PREFERENCE. It is the one the orders,
 *  the remittances and the portal invitation actually go to - the server
 *  mirrors it onto the supplier's own columns - so the row says so plainly
 *  rather than leaving somebody to guess which of four addresses is live.
 */
import { useCallback, useEffect, useState } from "react";
import { Plus, Star, Trash } from "@phosphor-icons/react";
import { api, errorText } from "../api";
import { Panel } from "./RecordPage";
import { GhostRows } from "./Skeleton";
import BusyButton from "./BusyButton";
import Th from "./Th";
import { useToast } from "./Toast";
import { useConfirm } from "./Confirm";

interface Contact {
  id: number; name: string; role: string; email: string; phone: string;
  is_primary: boolean; notes: string;
}

const BLANK = { name: "", role: "", email: "", phone: "" };

export default function SupplierContacts({ supplierId, mayEdit }: {
  supplierId: number | string;
  mayEdit: boolean;
}) {
  const toast = useToast();
  const confirm = useConfirm();
  const [rows, setRows] = useState<Contact[] | null>(null);
  const [adding, setAdding] = useState(false);
  const [draft, setDraft] = useState(BLANK);

  const load = useCallback(() => {
    api.get<{ items: Contact[] }>(`/api/suppliers/${supplierId}/contacts`)
      .then((r) => setRows(r.items))
      .catch(() => setRows([]));
  }, [supplierId]);

  useEffect(() => { load(); }, [load]);

  async function add() {
    try {
      await api.post(`/api/suppliers/${supplierId}/contacts`, draft);
      setDraft(BLANK);
      setAdding(false);
      load();
    } catch (e) {
      toast.error(errorText(e, "That contact could not be added."));
    }
  }

  async function promote(c: Contact) {
    try {
      await api.put(`/api/suppliers/contacts/${c.id}`, { is_primary: true });
      toast.ok(`${c.name || "That contact"} is who this supplier is reached on.`);
      load();
    } catch (e) {
      toast.error(errorText(e, "That contact could not be made the main one."));
    }
  }

  async function drop(c: Contact) {
    const ok = await confirm({
      title: `Remove ${c.name || "this contact"}?`,
      body: c.is_primary
        ? "They are the one this supplier is reached on. Somebody else takes "
          + "that over, and the supplier's own details follow them."
        : "Nothing else changes.",
      confirmLabel: "Remove",
      destructive: true,
    });
    if (!ok) return;
    try {
      await api.delete(`/api/suppliers/contacts/${c.id}`);
      load();
    } catch (e) {
      toast.error(errorText(e, "That contact could not be removed."));
    }
  }

  return (
    <Panel
      title="Who to ring there"
      count={rows?.length}
      empty={rows && rows.length === 0 && !adding
        ? "Nobody is recorded at this supplier yet. The orders use whatever "
          + "is on the supplier's own details."
        : undefined}
      /* PRIMARY, FOR THE SAME REASON AS "Record an invoice" ON THE PANEL
         ABOVE. A ghost button has neither fill nor border, so the one thing
         a panel invites somebody to do read as a grey caption. These were
         the only two panel asides in the product still drawn that way. */
      aside={mayEdit && !adding ? (
        <button type="button" className="btn primary small"
                onClick={() => setAdding(true)}>
          <Plus size={14} weight="bold" /> Add somebody
        </button>
      ) : undefined}
    >
      <table className="dt">
        <thead>
          <tr>
            <Th>Name</Th><Th>What for</Th><Th>Telephone</Th><Th>Email</Th>
            <Th>{" "}</Th>
          </tr>
        </thead>
        {rows === null ? (
          <GhostRows cols={5} rows={2}
                     widths={["55%", "40%", "50%", "60%", "30%"]} />
        ) : (
          <tbody>
            {rows.map((c) => (
              <tr key={c.id}>
                <td>
                  {c.name || <span className="muted">No name given</span>}
                  {c.is_primary && (
                    <span className="badge ok sc-primary" title={
                      "Orders, remittances and the portal invitation go to "
                      + "this one."}>
                      <Star size={11} weight="fill" /> Main
                    </span>
                  )}
                </td>
                <td>{c.role || <span className="muted">Not said</span>}</td>
                <td className="mono">
                  {c.phone || <span className="muted">None</span>}
                </td>
                <td className="mono">
                  {c.email || <span className="muted">None</span>}
                </td>
                <td className="num">
                  {mayEdit && (
                    <span className="sc-acts">
                      {!c.is_primary && (
                        <button type="button" className="btn ghost small"
                                onClick={() => promote(c)}>
                          Make main
                        </button>
                      )}
                      <button type="button" className="btn ghost small"
                              aria-label={`Remove ${c.name || "this contact"}`}
                              onClick={() => drop(c)}>
                        <Trash size={13} />
                      </button>
                    </span>
                  )}
                </td>
              </tr>
            ))}
            {adding && (
              <tr className="sc-new">
                <td><input autoFocus value={draft.name} placeholder="Their name"
                           onChange={(e) => setDraft({ ...draft, name: e.target.value })} /></td>
                <td><input value={draft.role} placeholder="Orders, Accounts…"
                           onChange={(e) => setDraft({ ...draft, role: e.target.value })} /></td>
                <td><input value={draft.phone} placeholder="077…" inputMode="tel"
                           onChange={(e) => setDraft({ ...draft, phone: e.target.value })} /></td>
                <td><input value={draft.email} placeholder="name@supplier.co.zw"
                           onChange={(e) => setDraft({ ...draft, email: e.target.value })} /></td>
                <td className="num">
                  <span className="sc-acts">
                    <BusyButton className="btn small primary" busyLabel="Adding…"
                                onClick={add}>Add</BusyButton>
                    <button type="button" className="btn ghost small"
                            onClick={() => { setAdding(false); setDraft(BLANK); }}>
                      Never mind
                    </button>
                  </span>
                </td>
              </tr>
            )}
          </tbody>
        )}
      </table>
    </Panel>
  );
}
