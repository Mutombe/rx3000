/** Branches: where stock is, and moving it between them.
 *
 *  Eight endpoints, three of them uncalled and two more only ever reached
 *  indirectly. A group with stock in Harare and a patient in Bulawayo could not
 *  move a box between them, and the branch record had no screen at all, which is
 *  why `city` and `responsible_pharmacist` sat empty on every branch while both
 *  were accepted by the API.
 *
 *  The responsible pharmacist is not an optional nicety. Every branch must name
 *  the pharmacist accountable for it, and that name belongs on the branch record
 *  rather than in somebody's memory, because it is what a regulator asks for.
 *
 *  Transfers are two movements, not one. Stock leaves the sending branch when the
 *  transfer is raised and arrives when the receiving branch confirms it, and in
 *  between it is in transit and belongs to neither. That is deliberate: a box on a
 *  bus is not on either shelf, and a system that moves it instantly cannot explain
 *  the shortfall when it never turns up.
 */
import React, { useCallback, useEffect, useMemo, useState } from "react";
import { api, errorText, fmtDate , sentence, money } from "../api";
import ModalClose from "../components/ModalClose";
import { useConfirm } from "../components/Confirm";
import { Figure, GhostRows, TableSkeleton } from "../components/Skeleton";
import { useToast } from "../components/Toast";
import { useOptimisticList, rowClass } from "../hooks/useOptimisticList";
import { Product } from "../types";
import Select from "../components/Select";
import IconButton from "../components/IconButton";
import { EntityLink } from "../components/Filters";
import { Link, useNavigate } from "react-router-dom";
import SectionNav from "../components/SectionNav";
import { BRANCH_TABS } from "../branchTabs";
import { useSearchParams } from "react-router-dom";
import {
  ArrowsLeftRight, Check, PencilSimple, Plus, Prohibit, Truck, X,
} from "@phosphor-icons/react";
import BusyButton from "../components/BusyButton";
import PageHead from "../components/PageHead";
import ExportButton from "../components/ExportButton";
import Th from "../components/Th";
import { useRowPicker } from "../hooks/useRowPicker";
import BulkAction from "../components/BulkAction";
import InfoHint from "../components/InfoHint";

/** A verdict, in the badge tone it deserves. Only two of the four are alarms:
 *  a shop that may not trade, and one that cannot prove it may. */
/** Keyed on what the SERVER sends, so these stay in its spelling. The words a
 *  person reads are capitalised where the badge is rendered. */
const VERDICT_TONE: Record<string, string> = {
  "cannot trade": "danger",
  "cannot be proved": "warn",
  "renewals due": "warn",
  "in order": "ok",
};

interface Standing {
  branch_id: number;
  verdict: string;
  says: string;
  next: { name: string; days: number } | null;
}

interface Branch {
  id: number; code: string; name: string; registration_no: string;
  phone: string; email: string; address: string; city: string;
  responsible_pharmacist: string; is_default: boolean; active: boolean;
}
interface StockLine {
  product_id: number; name: string; here: number; group_total: number;
  reorder_level: number; below_reorder: boolean;
}
interface BranchStock { branch_id: number; lines: StockLine[] }
/** As the server actually returns it: branch *names*, not ids, plus how long it
 *  has been in the gap. My first version of this interface invented
 *  from_branch_id/to_branch_id/created_at, and the confirmation dialog duly read
 *  "Confirms it arrived at #undefined" — the same mistake as the label field that
 *  read a `pharmacist` key nothing sends. Declaring your own interface means
 *  TypeScript cannot help. */
interface Transit {
  product_id: number;
  id: number; reference: string;
  /** Null for a transfer raised before a transfer was a document. */
  note_id: number | null;
  from_branch: string; to_branch: string;
  product: string; quantity: number;
  despatched_at: string | null; days_in_transit: number;
}
/** A transfer somebody started and has not sent. Nothing has left a shelf. */
interface Draft {
  id: number; reference: string;
  from_branch: string; to_branch: string;
  from_branch_id: number; to_branch_id: number;
  product_id: number; product: string; quantity: number;
  notes: string;
  started_at: string | null;
}
interface Asked {
  id: number; reference: string; from_branch: string; to_branch: string;
  product_id: number; product: string; quantity: number;
  notes: string; value: number;
  /** The document this line is on. Null on transfers older than notes. */
  note_id: number | null;
  from_branch_id: number;
}

export default function Branches() {
  const toast = useToast();
  const navigate = useNavigate();
  const confirm = useConfirm();
  /* Null until the answer is in. An empty array is "nothing is on a bus",
     which is a statement about this group's stock, and it is not one the page
     may make before it has asked. */
  const [transit, setTransit] = useState<Transit[] | null>(null);
  const [asked, setAsked] = useState<Asked[]>([]);
  const [busy, setBusy] = useState("");

  const [viewing, setViewing] = useState<number | null>(null);
  const [stock, setStock] = useState<BranchStock | null>(null);

  const [editing, setEditing] = useState<Branch | null>(null);
  const [form, setForm] = useState<Partial<Branch>>({});

  // transfer
  const [moving, setMoving] = useState(false);
  /** This person's unsent transfers, and the one being edited back. */
  const [drafts, setDrafts] = useState<Draft[]>([]);
  const [resuming, setResuming] = useState<number | null>(null);
  const [fromId, setFromId] = useState<number | "">("");
  const [toId, setToId] = useState<number | "">("");
  /* ARRIVING HERE WITH A PRODUCT ALREADY IN MIND.
   *
   * Stock performance prices dead stock in real money and then says "the
   * decision belongs to somebody who knows the shop" — with no way to take
   * one. The commonest decision about a line that will not move here is that
   * it moves somewhere it does: the medicine exists, it is in the wrong shop,
   * and the fix is a transfer this afternoon rather than an order next week.
   *
   * So this screen accepts the product as a question it has been asked, and
   * opens the transfer form on it with every branch's holding beside it. The
   * deciding still happens here, by somebody looking at both shelves.
   */
  const [params] = useSearchParams();
  const askedFor = Number(params.get("move") || 0);
  const [productQ, setProductQ] = useState("");
  const [products, setProducts] = useState<Product[]>([]);
  const [product, setProduct] = useState<Product | null>(null);
  const [quantity, setQuantity] = useState("1");
  const [notes, setNotes] = useState("");

  const list = useOptimisticList<Branch>({
    load: () => api.get<Branch[]>("/api/branches"),
    key: (b) => b.id,
  });
  const branches = list.items;

  const load = useCallback(() => {
    list.reload();
    api.get<Asked[]>("/api/branches/transfers/awaiting-approval")
      .then(setAsked)
      /* An empty queue is the ordinary state and the card simply does not
         appear, so a failed read hides work somebody is waiting on. The card
         is new enough that nobody has learned to distrust it yet, which is
         exactly when to get this right. */
      .catch((e) => {
        setAsked([]);
        toast.error(errorText(e, "Transfers waiting to be agreed could not be "
            + "read, so any that exist are not shown."));
      });
    api.get<Transit[]>("/api/branches/transfers/in-transit")
      .then(setTransit)
      /* Said out loud, for the same reason the queue above says it: a box on
         a bus that the page cannot read about is not a box that arrived. */
      .catch((e) => {
        setTransit([]);
        toast.error(errorText(e, "Stock in transit could not be read, so any "
            + "that is out is not shown."));
      });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  /** This person's unsent transfers.
   *
   *  Quiet on failure, and the only list on this page that is. The two
   *  above say so out loud because a transfer waiting to be agreed or a box
   *  on a bus is stock the page is accountable for; a draft is work on
   *  somebody's own desk, and a toast about it on every page load is noise
   *  in front of the two that matter.
   */
  const loadDrafts = useCallback(() => {
    api.get<Draft[]>("/api/branches/transfers/drafts")
      .then(setDrafts)
      .catch(() => setDrafts([]));
  }, []);

  useEffect(load, [load]);
  useEffect(loadDrafts, [loadDrafts]);

  /* SAVED ON THE WAY OUT, NOT LOST.
   *
   * Somebody half-fills this form and the phone rings. Closing the dialog
   * used to throw the work away silently - and the work is a branch, a
   * branch, a product and a quantity that somebody went and looked up.
   *
   * Only where there is something worth keeping, and only when it is not
   * already a draft being edited: resuming a draft and closing it again
   * would otherwise leave two.
   */
  const keepOnTheWayOut = useCallback(() => {
    if (!moving || resuming !== null || !worthKeeping()) return;
    api.post("/api/branches/transfers", {
      from_branch_id: Number(fromId), to_branch_id: Number(toId),
      product_id: product!.id, quantity: Number(quantity) || 1,
      notes: notes.trim(), draft: true,
    }).then(() => {
      toast.ok("Kept as a draft. Nothing has left the shelf.");
      loadDrafts();
    }).catch(() => undefined);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [moving, resuming, fromId, toId, product, quantity, notes, loadDrafts]);

  function closeMoving() {
    keepOnTheWayOut();
    setMoving(false);
    setResuming(null);
  }

  /** Put a draft back in the form so it can be finished. */
  function resume(d: Draft) {
    setFromId(d.from_branch_id);
    setToId(d.to_branch_id);
    // Only the id and the name are needed to re-send it; the picker
    // fills the rest in if somebody changes the product.
    setProduct({ id: d.product_id, name: d.product } as NonNullable<
      typeof product>);
    setProductQ(d.product);
    setQuantity(String(d.quantity));
    setNotes(d.notes || "");
    setResuming(d.id);
    setMoving(true);
  }

  async function sendDraft(d: Draft) {
    setBusy(`draft-${d.id}`);
    try {
      const res = await api.post<{ message?: string }>(
        `/api/branches/transfers/${d.id}/send`, {});
      toast.ok(res.message ?? `${d.reference} sent.`);
      loadDrafts();
      load();
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy("");
    }
  }

  async function dropDraft(d: Draft) {
    setBusy(`draft-${d.id}`);
    try {
      await api.delete(`/api/branches/transfers/${d.id}`);
      toast.ok(`${d.reference} thrown away. Nothing had left the shelf.`);
      loadDrafts();
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy("");
    }
  }

  /** Each branch's licence standing, for the column on its row.
   *
   *  One request for every branch, not one per row: this table is read by a
   *  manager comparing shops, and a query per row is the thing that makes a
   *  page slower every time the business grows.
   */
  const [standing, setStanding] = useState<Record<number, Standing>>({});
  useEffect(() => {
    let live = true;
    api.get<{ branches: Standing[] }>("/api/compliance/overview")
      .then((d) => {
        if (!live) return;
        setStanding(Object.fromEntries(d.branches.map((b) => [b.branch_id, b])));
      })
      // The column stays blank. A licence figure that cannot be fetched must
      // not take down the page somebody opened to move stock.
      .catch(() => undefined);
    return () => { live = false; };
  }, []);

  useEffect(() => {
    if (productQ.trim().length < 2) { setProducts([]); return; }
    api.get<Product[]>(`/api/products?q=${encodeURIComponent(productQ)}&limit=6`)
      .then(setProducts).catch(() => setProducts([]));
  }, [productQ]);

  const nameOf = (id: number) => branches?.find((b) => b.id === id)?.name ?? `#${id}`;

  function showStock(b: Branch) {
    if (viewing === b.id) { setViewing(null); setStock(null); return; }
    setViewing(b.id);
    setStock(null);
    api.get<BranchStock>(`/api/branches/${b.id}/stock?limit=200`)
      .then(setStock)
      .catch((e) => toast.error(errorText(e, "That branch's stock could not be read.")));
  }

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!editing) return;
    setBusy("save");
    try {
      const patch = {
        code: form.code ?? editing.code,
        name: form.name ?? editing.name,
        registration_no: form.registration_no ?? "",
        phone: form.phone ?? "", email: form.email ?? "",
        address: form.address ?? "", city: form.city ?? "",
        responsible_pharmacist: form.responsible_pharmacist ?? "",
      };

      /* A BRANCH COULD BE EDITED, FROZEN, PINNED AND CLOSED, BUT NOT MADE.
       *
       * `POST /api/branches` has existed all along with no caller anywhere,
       * so the second shop a pharmacy opened had to be inserted by whoever
       * ran the database. The form is the same one that edits: the endpoint
       * takes exactly the fields this modal already collects, and a second
       * form for the same eight fields is a second place for them to drift.
       */
      if (!editing.id) {
        await api.post<Branch>("/api/branches", patch);
        setEditing(null);
        toast.ok(`${patch.name} is open. Stock can be transferred to it and `
                 + "its licences are expected from today.");
        load();
        return;
      }

      const was = editing;
      setEditing(null);
      // The row shows the new name straight away and goes back to the old one
      // if the server refuses. `update` keeps the snapshot to do that with.
      const ok = await list.update(
        was.id, patch as Partial<Branch>,
        () => api.put<Branch>(`/api/branches/${was.id}`, patch),
        `${patch.name} saved.`);
      if (!ok) setEditing(was);
    } finally {
      setBusy("");
    }
  }

  /** Agree to a transfer, or turn it down.
   *
   *  Both answers are one press and neither asks for a confirmation. Agreeing
   *  sends stock that somebody has already decided to send and which can be
   *  refused at the far end; refusing moves nothing at all, which is what the
   *  endpoint's own docstring says: "Nothing moved, so nothing has to move
   *  back." A dialogue in front of either would be asking somebody to agree
   *  with the button they have just pressed.
   */
  async function decide(a: Asked, how: "approve" | "refuse") {
    try {
      const said = await api.post<{ message: string }>(
        `/api/branches/transfers/${a.id}/${how}`, {});
      toast.ok(said.message);
      load();
    } catch (e) {
      toast.error(errorText(e, how === "approve"
        ? "That transfer could not be sent."
        : "That transfer could not be refused."));
    }
  }

  /**
   * A WHOLE DOCUMENT, AGREED OR TURNED DOWN IN ONE PRESS.
   *
   * The list below is lines, because that is what is waiting. But a note
   * with fourteen lines on it was fourteen rows and fourteen presses, and
   * agreeing eleven of them loads a van with part of a document - the far
   * end then counts against a manifest that does not describe what arrived,
   * which is the disagreement this whole module exists to stop making.
   *
   * So where the lines belong to a note, the note is the unit. The server
   * refuses the lot if any line is short rather than sending what it can.
   */
  async function decideNote(noteId: number, how: "agree" | "turn-down") {
    try {
      const said = await api.post<{ said: string }>(
        `/api/transfers/notes/${noteId}/${how}`, {});
      toast.ok(said.said);
      load();
    } catch (e) {
      toast.error(errorText(e, how === "agree"
        ? "That note could not be sent."
        : "That note could not be turned down."));
    }
  }

  /** The waiting lines, gathered into the documents they are lines of. */
  const askedDocs = useMemo(() => {
    const docs = new Map<number, { note_id: number; reference: string;
                                   from_branch: string; to_branch: string;
                                   lines: Asked[]; value: number }>();
    const loose: Asked[] = [];
    for (const a of asked) {
      if (!a.note_id) { loose.push(a); continue; }
      const had = docs.get(a.note_id);
      if (had) { had.lines.push(a); had.value += a.value; continue; }
      docs.set(a.note_id, {
        note_id: a.note_id, reference: a.reference,
        from_branch: a.from_branch, to_branch: a.to_branch,
        lines: [a], value: a.value,
      });
    }
    return { docs: [...docs.values()], loose };
  }, [asked]);

  useEffect(() => {
    if (!askedFor) return;
    api.get<{ product: Product }>(`/api/products/${askedFor}`)
      .then((r) => {
        if (!r.product) return;
        setProduct(r.product);
        setMoving(true);
        setFromId(branches?.find((b) => b.is_default)?.id ?? "");
      })
      // Deliberately silent: a link carrying a product that has since been
      // retired opens the transfer form with nothing picked, which is exactly
      // what it looks like when somebody opens it from the header.
      .catch(() => undefined);
    // Once, on arrival. Re-running it would reopen the form somebody closed.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [askedFor]);

  async function makeDefault(b: Branch) {
    setBusy(`default-${b.id}`);
    try {
      await api.post(`/api/branches/${b.id}/make-default`, {});
      toast.ok(`${b.name} is now the default branch.`);
      load();
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy("");
    }
  }

  async function close(b: Branch) {
    const ok = await confirm({
      title: `Close ${b.name}?`,
      body: "A closed branch takes no more sales and cannot be the default. Its "
          + "stock and history stay exactly where they are.",
      confirmLabel: "Close the branch",
      destructive: true,
    });
    if (!ok) return;
    setBusy(`close-${b.id}`);
    try {
      await api.post(`/api/branches/${b.id}/close`, {});
      toast.ok(`${b.name} closed.`);
      load();
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy("");
    }
  }

  /** Enough has been typed for there to be something worth keeping. */
  function worthKeeping(): boolean {
    return fromId !== "" && toId !== "" && !!product;
  }

  async function transfer(e: React.FormEvent | null, asDraft = false) {
    e?.preventDefault();
    if (!worthKeeping()) return;
    setBusy(asDraft ? "draft" : "transfer");
    try {
      const res = await api.post<{ message?: string }>("/api/branches/transfers", {
        from_branch_id: Number(fromId), to_branch_id: Number(toId),
        product_id: product!.id, quantity: Number(quantity) || 1,
        notes: notes.trim(), draft: asDraft,
      });
      // A DRAFT HAS NOT GONE ANYWHERE AND THE MESSAGE MUST NOT SAY IT HAS.
      // "In transit until received" over a transfer still on the desk is how
      // a receiving branch comes to chase a van that was never loaded.
      toast.ok(res.message
        ?? (asDraft
          ? `Saved as a draft. Nothing has left ${nameOf(Number(fromId))}.`
          : `${quantity} × ${product!.name} sent from ${nameOf(Number(fromId))} `
            + `to ${nameOf(Number(toId))}. It is in transit until received.`));
      setMoving(false);
      setProduct(null); setProductQ(""); setNotes(""); setQuantity("1");
      setResuming(null);
      load();
      loadDrafts();
      if (viewing) {
        api.get<BranchStock>(`/api/branches/${viewing}/stock?limit=200`)
          .then(setStock).catch(() => undefined);
      }
    } catch (err) {
      toast.error(errorText(err));
    } finally {
      setBusy("");
    }
  }

  async function receive(t: Transit) {
    // A LINE THAT BELONGS TO A NOTE IS COUNTED, NOT CONFIRMED.
    //
    // The dialog below is what this whole piece of work exists to replace:
    // one button, and a request meaning "all of it", so somebody holding
    // nine boxes could confirm ten or do nothing. It stays only for
    // transfers raised before a transfer was a document, which have no
    // manifest to count against and no second line to disagree with.
    if (t.note_id) {
      navigate(`/branches/transfers/${t.note_id}`);
      return;
    }
    const ok = await confirm({
      title: `Receive ${t.quantity} × ${t.product}?`,
      body: `Confirms it arrived at ${t.to_branch} and puts it on that `
          + `shelf. Only confirm what is physically in your hands, this is the `
          + `point at which a box that never arrived stops being invisible.`,
      confirmLabel: "Confirm it arrived",
    });
    if (!ok) return;
    setBusy(`receive-${t.id}`);
    try {
      await api.post(`/api/branches/transfers/${t.id}/receive`, {});
      toast.ok("Received into stock.");
      load();
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy("");
    }
  }

  /* Ticks, the bar and the export. The rows passed are the ones ON
     SCREEN, so a filter or a page turn drops the ticks for anything
     that left; see hooks/useRowPicker.tsx. */
  /* A branch that has been short all week asks for six things, and whoever
     holds the stock answers all six in one sitting. That was six round trips
     through two buttons at the end of a row. Approving sends the stock, so the
     count and the value are put in front of somebody first; refusing takes
     nothing away and says so without asking twice. */
  const pick = useRowPicker(asked ?? [], (a) => a.id, {
    noun: "request",
    actions: (picked, picker) => {
      const worth = picked.reduce((sum, a) => sum + (a.value || 0), 0);
      return (
        <>
          <BulkAction rows={picked} label={`Approve ${picked.length}`}
                      icon={<Check size={14} weight="bold" />}
                      plan={{
                        ask: {
                          title: `Send stock for ${picked.length} request`
                               + `${picked.length === 1 ? "" : "s"}?`,
                          body: `${money(worth)} of stock leaves the branches `
                              + `holding it and goes on the road. A request `
                              + `whose branch no longer has the quantity is `
                              + `refused by the server, named afterwards, and `
                              + `stays ticked.`,
                          confirmLabel: "Send them",
                        },
                        each: (a) => api.post(
                          `/api/branches/transfers/${a.id}/approve`, {}),
                        name: (a) => a.reference,
                        ok: (n) => `${n} transfer${n === 1 ? "" : "s"} sent.`,
                        refused: "could not be sent",
                        after: load, settle: picker.keepOnly,
                      }} />
          <BulkAction rows={picked} label="Refuse" tone="danger"
                      icon={<Prohibit size={14} weight="bold" />}
                      plan={{
                        ask: {
                          title: `Refuse ${picked.length} request`
                               + `${picked.length === 1 ? "" : "s"}?`,
                          body: "No stock moves. The branch that asked can ask "
                              + "again, so this is a no for today rather than a "
                              + "no for good.",
                          confirmLabel: "Refuse them",
                          destructive: true,
                        },
                        each: (a) => api.post(
                          `/api/branches/transfers/${a.id}/refuse`, {}),
                        name: (a) => a.reference,
                        ok: (n) => `${n} request${n === 1 ? "" : "s"} refused.`,
                        refused: "could not be refused",
                        after: load, settle: picker.keepOnly,
                      }} />
        </>
      );
    },
  });
  return (
    <>
      <PageHead
        title="Branches"
        hint="Each branch, who is accountable for it, what is on its shelves, and stock moving between them"
        count={<><Figure ready={!list.loading} w="3ch">{!list.loading && branches.length}</Figure>{" "}branches</>}
        // Who is accountable for which premises, which is what a group is
        // asked for and what it cannot produce from a screen.
        take={<ExportButton dataset="branches" />}
        also={
          <button className="btn secondary" onClick={() => {
            setForm({}); setEditing({ id: 0 } as Branch);
          }}>
            <Plus size={14} weight="bold" /> New branch
          </button>
        }
        primary={
          <>
            {/* The quick form stays as the secondary: one product run across
                town is most of what happens, and making every one of those
                open a page would be a worse product for the common case.
                The note is primary because the expensive case - a van, many
                products, a gate - is the one that was going wrong. */}
            <button className="btn ghost" onClick={() => {
              setMoving(true);
              setFromId(branches?.find((b) => b.is_default)?.id ?? "");
            }}><ArrowsLeftRight size={14} weight="bold" /> 
              One product
            </button>
            <button className="btn primary"
                    onClick={() => navigate("/branches/transfers/new")}>
              <Truck size={14} weight="bold" /> Send a transfer note
            </button>
          </>
        }
      />

      {/* The family this page belongs to. It used to sit in the
          page's action slot beside a primary button, and on Authorisations
          beside a search box as well, so three different kinds of control
          shared one corner and wrapped the header to 176px against 76 on an
          ordinary page. Navigation is not an action. */}
      <SectionNav tabs={BRANCH_TABS} end="/branches" />

      {/* A QUEUE A PHARMACY CREATES BY TURNING ON A SETTING.
          `stock.transfer_threshold` makes a transfer above a certain value a
          request rather than a despatch, which is the right control: moving
          four hundred dollars of stock between shops should be somebody's
          decision. The endpoints to approve or refuse one have existed since
          that was written and nothing listed the requests, so on any pharmacy
          that set the threshold a valuable transfer went into "requested" and
          stayed there. The stock never moved, and the screen that sent it
          reported nothing wrong. */}
      {/* STARTED AND NOT SENT. Above the two queues on purpose: these are
          the only rows on this page that are somebody's own unfinished work
          rather than something the group is waiting on, and they are the
          ones that go stale if nobody is reminded of them. */}
      {drafts.length > 0 && (
        <div className="card">
          <h3>Your drafts
            <InfoHint>
              Transfers you started and have not sent. Nothing has left any
              shelf, nobody has been asked to agree to anything, and only you
              can see them. Send one when the stock actually goes.
            </InfoHint>
          </h3>
          <div className="cu-scroll">
            <table className="dt">
              <thead><tr>
                <Th>Reference</Th><Th>From</Th><Th>To</Th>
                <Th>Medicine</Th><Th className="num">Quantity</Th>
                <th className="actions" />
              </tr></thead>
              <tbody>
                {drafts.map((d) => (
                  <tr key={d.id}>
                    <td className="mono">{d.reference}</td>
                    <td>{d.from_branch}</td>
                    <td>{d.to_branch}</td>
                    <td>{d.product}</td>
                    <td className="num">{d.quantity}</td>
                    <td className="actions">
                      <button type="button" className="btn ghost small"
                        disabled={busy === `draft-${d.id}`}
                        title="Put it back in the form to finish it"
                        onClick={() => resume(d)}>
                        Carry on
                      </button>
                      <button type="button" className="btn small"
                        disabled={busy === `draft-${d.id}`}
                        title="Send it. This is when the stock leaves the shelf."
                        onClick={() => sendDraft(d)}>
                        {busy === `draft-${d.id}` ? "Working…" : "Send it"}
                      </button>
                      {/* Throwing a draft away costs nothing, because nothing
                          has moved - so no confirmation and no ceremony. A
                          sent transfer has no delete at all; it is refused or
                          reversed, which is a different button on a different
                          row. */}
                      <button type="button" className="btn ghost small is-danger"
                        disabled={busy === `draft-${d.id}`}
                        title="Throw this draft away. Nothing has left the shelf."
                        onClick={() => dropDraft(d)}>
                        Delete
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {asked.length > 0 && (
        <div className="card">
          <h3>Waiting to be agreed
            <InfoHint>
              Worth more than this pharmacy moves without asking, so nothing
              has left the shelf yet. Agreeing sends it; refusing costs
              nothing, because nothing has moved.
            </InfoHint>
          </h3>
          <div className="cu-scroll">
            <table>
              <thead>
                <tr>
              {pick.head}
                  <Th className="mono">Reference</Th><Th>Item</Th>
                  <Th className="num">Quantity</Th><Th className="num">Worth</Th>
                  <Th>From</Th><Th>To</Th><th className="actions" />
                </tr>
              </thead>
              <tbody>
                {/* A DOCUMENT AT A TIME, where the lines are on one. Its
                    own lines are listed under it so whoever decides can see
                    what they are agreeing to, and the two buttons sit on the
                    document's row because the document is what they act on:
                    the server sends all of it or none of it. */}
                {askedDocs.docs.map((doc) => (
                  <React.Fragment key={`note-${doc.note_id}`}>
                    <tr className="asked-doc">
                  {pick.cell(doc.lines[0])}
                      <td className="mono">{doc.reference}</td>
                      <td>
                        <strong>
                          {doc.lines.length} line
                          {doc.lines.length === 1 ? "" : "s"} on one note
                        </strong>
                        {doc.lines[0].notes && (
                          <div className="muted small">
                            {doc.lines[0].notes}
                          </div>
                        )}
                      </td>
                      <td className="num">
                        {doc.lines.reduce((n, l) => n + l.quantity, 0)}
                      </td>
                      <td className="num">{money(doc.value)}</td>
                      <td>{doc.from_branch}</td>
                      <td>{doc.to_branch}</td>
                      <td className="actions">
                        <BusyButton
                          className="btn sm primary"
                          busyLabel="Sending it..."
                          onClick={() => decideNote(doc.note_id, "agree")}
                        >
                          <Check size={14} weight="bold" /> Agree and send
                        </BusyButton>
                        <BusyButton
                          className="btn sm ghost"
                          busyLabel="Turning it down..."
                          onClick={() => decideNote(doc.note_id, "turn-down")}
                        >
                          <Prohibit size={14} weight="bold" /> Turn down
                        </BusyButton>
                      </td>
                    </tr>
                    {doc.lines.map((a) => (
                      <tr key={a.id} className="asked-doc-line">
                    {pick.cell(a)}
                        <td />
                        <td>
                          <EntityLink kind="product" id={a.product_id}>
                            {a.product}
                          </EntityLink>
                        </td>
                        <td className="num">{a.quantity}</td>
                        <td className="num">{money(a.value)}</td>
                        <td colSpan={3} />
                      </tr>
                    ))}
                  </React.Fragment>
                ))}
                {/* And every transfer raised before notes existed, which
                    genuinely is one line and keeps its own two buttons. */}
                {askedDocs.loose.map((a) => (
                  <tr key={a.id}>
                {pick.cell(a)}
                    <td className="mono">{a.reference}</td>
                    <td>
                      <EntityLink kind="product" id={a.product_id}>
                        {a.product}
                      </EntityLink>
                      {a.notes && <div className="muted small">{a.notes}</div>}
                    </td>
                    <td className="num">{a.quantity}</td>
                    <td className="num">{money(a.value)}</td>
                    <td>{a.from_branch}</td>
                    <td>{a.to_branch}</td>
                    <td className="actions">
                      <BusyButton
                        className="btn sm primary"
                        busyLabel="Sending it..."
                        onClick={() => decide(a, "approve")}
                      >
                        <Check size={14} weight="bold" /> Agree and send
                      </BusyButton>
                      <BusyButton
                        className="btn sm ghost"
                        busyLabel="Refusing..."
                        onClick={() => decide(a, "refuse")}
                      >
                        <Prohibit size={14} weight="bold" /> Refuse
                      </BusyButton>
                    </td>
                  </tr>
                ))}
              </tbody>
                  {pick.bar}
      </table>
          </div>
        </div>
      )}

      {/* THE CARD IS NOT A LOADING STATE EITHER.
          This whole panel hung on the array having something in it, so the
          heading, the sentence under it and seven column heads — none of which
          are fetched — were absent on arrival and appeared together once the
          transfers landed. The frame stands from the first frame now, the
          rows pulse, and "nothing is out" waits for the answer that says so. */}
      <div className="card">
        <h3>In transit
          <InfoHint>
            Sent and not yet confirmed as arrived. Stock here is on neither
            shelf.
          </InfoHint>
        </h3>
        {transit !== null && transit.length === 0 ? (
          <div className="empty">Nothing is out between branches.</div>
        ) : (
          <div className="cu-scroll">
          <table>
            <thead>
              <tr>
                <Th className="mono">Reference</Th><Th>Item</Th><Th className="num">Quantity</Th>
                <Th>From</Th><Th>To</Th><Th>Sent</Th>
                <Th className="num">Days out</Th><th className="actions" />
              </tr>
            </thead>
            {!transit ? (
              <GhostRows cols={8} rows={3}
                         widths={["10ch", "20ch", "4ch", "12ch", "12ch", "10ch",
                                  "4ch", "12ch"]} />
            ) : (
            <tbody>
              {transit.map((t) => (
                <tr key={t.id} className={t.days_in_transit >= 7 ? "is-off" : ""}>
                  <td className="mono">{t.reference}</td>
                  <td>
                    <EntityLink kind="product" id={t.product_id}>
                      <span className="clip" title={t.product}>{t.product}</span>
                    </EntityLink>
                  </td>
                  <td className="num">{t.quantity}</td>
                  <td><span className="clip" title={t.from_branch}>{t.from_branch}</span></td>
                  <td><span className="clip" title={t.to_branch}>{t.to_branch}</span></td>
                  <td className="muted">
                    {t.despatched_at ? fmtDate(t.despatched_at) : "No date"}
                  </td>
                  {/* A week on a bus is stock nobody has. Flagged, because the
                      alternative is finding it at the next stock take. */}
                  <td className={`num${t.days_in_transit >= 7 ? " cu-diff" : ""}`}>
                    {t.days_in_transit}
                  </td>
                  <td className="num lb-actions">
                    <button className="small" disabled={busy === `receive-${t.id}`}
                      onClick={() => receive(t)}>
                      {busy === `receive-${t.id}` ? "Receiving…" : "Confirm arrival"}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
            )}
          </table>
          </div>
        )}
      </div>

      <div className="card">
        <h3>Branches</h3>
        {/* `branches` is the hook's array and is never absent, so `!branches`
            meant this skeleton had never once been drawn and an empty table
            stood in for a list still being fetched. It waits on the load now,
            at the seven columns the table below actually has. */}
        {list.loading && !branches.length ? (
          <TableSkeleton cols={5}
            headers={["Branch", "City", "Responsible pharmacist",
                      "Licences", ""]} />
        ) : (
          <div className="cu-scroll">
            <table>
              <thead>
                {/* FIVE COLUMNS, NOT SEVEN, BECAUSE SEVEN DID NOT FIT.
                    Code 7rem + Branch 13 + City 8.5 + Pharmacist 13 +
                    Registration 13 + Licences 13 + three action buttons 19
                    is 86rem of declared width in a card that is about 65 on
                    a laptop. The table did not clip any cell - the sweep in
                    a-cell-is-not-cut-off agrees - it scrolled sideways, and
                    the actions were the half that went off the edge. A row
                    of buttons you have to find by scrolling is a row of
                    buttons nobody presses.

                    The code and the registration number are how a branch is
                    IDENTIFIED, not how it is read: nobody scans down a
                    column of MCAZ numbers. They belong under the name, which
                    is where you look once you have found the row. That frees
                    20rem and the five that are left are all things somebody
                    actually compares between shops. */}
                <tr>
                  <Th className="br-col-who">Branch</Th><Th className="col-city">City</Th>
                  <Th className="br-col-who-pharmacist">Responsible pharmacist</Th>
                  {/* Whether the shop may lawfully open. It was three sections
                      away under its own sidebar entry, so a manager reading
                      this table had no way to know that the branch on row two
                      has no premises licence on file. */}
                  <Th className="br-col-who-licences">Licences</Th><th className="actions" />
                </tr>
              </thead>
              <tbody>
                {branches.map((b) => (
                  <tr key={b.id}
                      className={`${b.active ? "" : "is-off"} ${rowClass(list.stateOf(b))}`.trim()}>
                    <td className="br-name">
                      {/* A way into the shop. The table offered a row of
                          actions and no way to look at the thing they act
                          on. */}
                      <EntityLink kind="branch" id={b.id}>{b.name}</EntityLink>
                      {b.is_default && <span className="badge ok">Default</span>}
                      {!b.active && <span className="badge muted">Closed</span>}
                      {/* WHAT IDENTIFIES IT, under what it is called. Two
                          columns of reference data nobody reads down, put
                          where somebody looks once they have the row. */}
                      <span className="br-ref mono">
                        {b.code}
                        {b.registration_no
                          ? <> · {b.registration_no}</>
                          : <span className="muted"> · no registration number</span>}
                      </span>
                    </td>
                    <td><span className="clip" title={b.city}>
                      {b.city || <span className="muted">None</span>}</span></td>
                    <td>
                      {/* Empty is worth pointing at rather than leaving blank: a
                          branch with nobody named is a compliance gap, not a
                          missing nicety. */}
                      <span className="br-wrap" title={b.responsible_pharmacist}>
                        {b.responsible_pharmacist || (
                          <span className="cu-diff">Nobody named</span>
                        )}
                      </span>
                    </td>
                    <td>
                      {/* The one figure that decides whether the shop opens,
                          linked to the register that explains it. Silent while
                          it loads rather than showing a reassuring dash: a
                          blank that means "not known yet" and a blank that
                          means "nothing wrong" must not look the same on a
                          compliance column. */}
                      {standing[b.id] ? (
                        <Link to={`/compliance?branch=${b.id}`}
                              className="lic-cell"
                              title={standing[b.id]!.says}>
                          <span className={`badge ${
                            VERDICT_TONE[standing[b.id]!.verdict] ?? "muted"}`}>
                            {sentence(standing[b.id]!.verdict)}
                          </span>
                          {standing[b.id]!.next && (
                            <span className="muted small">
                              {standing[b.id]!.next!.name} in{" "}
                              {standing[b.id]!.next!.days} days
                            </span>
                          )}
                        </Link>
                      ) : <span className="muted">None</span>}
                    </td>
                    <td className="num lb-actions">
                      <button className="small ghost" onClick={() => showStock(b)}>
                        {viewing === b.id ? "Hide stock" : "Stock"}
                      </button>
                      <IconButton action="edit" title="Edit this branch" onClick={() => {
                        setEditing(b); setForm({ ...b });
                      }} />
                      {b.active && !b.is_default && (
                        <>
                          <button className="small ghost" disabled={busy === `default-${b.id}`}
                            onClick={() => makeDefault(b)}>
                            Make default
                          </button>
                        </>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {viewing !== null && (
        <div className="card">
          <h3>Stock at {nameOf(viewing)}</h3>
          {stock && stock.lines.length >= 200 && (
            <p className="muted small">
              The first 200 lines. This is a shelf list, not a stock report, use
              Analytics for the whole branch.
            </p>
          )}
          {!stock ? (
            <TableSkeleton cols={4}
              headers={["Product", "Here", "Group total", "Reorder at"]} />
          ) : stock.lines.length === 0 ? (
            <div className="empty">Nothing on this branch's shelves.</div>
          ) : (
            <div className="cu-scroll">
              <table>
                <thead>
                  <tr>
                    <Th>Product</Th><Th className="num">Here</Th>
                    <Th className="num">Group total</Th><Th className="num">Reorder at</Th>
                  </tr>
                </thead>
                <tbody>
                  {stock.lines.map((l) => (
                    <tr key={l.product_id} className={l.below_reorder ? "is-off" : ""}>
                      <td><span className="clip" title={l.name}>{l.name}</span></td>
                      <td className={`num${l.below_reorder ? " cu-diff" : ""}`}>{l.here}</td>
                      {/* The group total answers the question a branch actually
                          asks when it runs low: is there any elsewhere? */}
                      <td className="num muted">{l.group_total}</td>
                      <td className="num muted">{l.reorder_level}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {editing && (
        <div className="modal-backdrop" onClick={() => setEditing(null)}>
          <form className="modal" onClick={(e) => e.stopPropagation()} onSubmit={save}>
          <ModalClose onClose={() => setEditing(null)} />
            <h2>{editing.id ? editing.name : "New branch"}</h2>
            {!editing.id && (
              <p className="muted">
                A code and a name are enough to open it. The responsible
                pharmacist matters more than it looks: a branch with nobody
                named is a compliance gap rather than a missing nicety.
              </p>
            )}
            <div className="form-row">
              <div className="field">
                <label>Code</label>
                <input value={form.code ?? ""}
                  onChange={(e) => setForm({ ...form, code: e.target.value })} required />
              </div>
              <div className="field">
                <label>Name</label>
                <input value={form.name ?? ""}
                  onChange={(e) => setForm({ ...form, name: e.target.value })} required />
              </div>
            </div>
            <div className="form-row">
              <div className="field">
                <label>City</label>
                <input value={form.city ?? ""}
                  onChange={(e) => setForm({ ...form, city: e.target.value })} />
              </div>
              <div className="field">
                <label>Registration number</label>
                <input value={form.registration_no ?? ""}
                  onChange={(e) => setForm({ ...form, registration_no: e.target.value })} />
              </div>
            </div>
            <label>
              Responsible pharmacist
              <input value={form.responsible_pharmacist ?? ""}
                onChange={(e) => setForm({ ...form, responsible_pharmacist: e.target.value })}
                placeholder="The pharmacist accountable for this branch" />
            </label>
            <div className="form-row">
              <div className="field">
                <label>Phone</label>
                <input value={form.phone ?? ""}
                  onChange={(e) => setForm({ ...form, phone: e.target.value })} />
              </div>
              <div className="field">
                <label>Email</label>
                <input value={form.email ?? ""}
                  onChange={(e) => setForm({ ...form, email: e.target.value })} />
              </div>
            </div>
            <label>
              Address
              <textarea rows={2} value={form.address ?? ""}
                onChange={(e) => setForm({ ...form, address: e.target.value })} />
            </label>
            <div className="modal-actions">
              <button type="submit" className="btn primary" disabled={busy === "save"}>
                {busy === "save" ? "Saving…" : "Save"}
              </button>
            </div>
          </form>
        </div>
      )}

      {moving && branches && (
        <div className="modal-backdrop" onClick={closeMoving}>
          <form className="modal" onClick={(e) => e.stopPropagation()} onSubmit={transfer}>
            <ModalClose onClose={closeMoving} />
            <h2>Transfer stock
              <InfoHint>
                Leaves the sending branch now and arrives when the receiving
                branch confirms it. Until then it is in transit and on neither
                shelf.
              </InfoHint>
            </h2>
            <div className="form-row">
              <div className="field">
                <label>From</label>
                <Select
                  value={String(fromId ?? "")}
                  onChange={(__value) => setFromId(__value === "" ? "" : Number(__value))}
                  options={[{ value: "", label: "Choose…" }, ...branches.filter((b) => b.active).map((b) => ({ value: String(b.id), label: b.name }))]}
                />
              </div>
              <div className="field">
                <label>To</label>
                <Select
                  value={String(toId ?? "")}
                  onChange={(__value) => setToId(__value === "" ? "" : Number(__value))}
                  options={[{ value: "", label: "Choose…" }, ...branches.filter((b) => b.active && b.id !== fromId).map((b) => ({ value: String(b.id), label: b.name }))]}
                />
              </div>
            </div>

            <label>
              Product
              {product ? (
                <div className="st-picked">
                  <b>{product.name}</b>
                  <button type="button" className="btn ghost small"
                    onClick={() => { setProduct(null); setProductQ(""); }}><PencilSimple size={14} weight="bold" /> Change</button>
                </div>
              ) : (
                <input value={productQ} onChange={(e) => setProductQ(e.target.value)}
                  placeholder="Search for a product" />
              )}
            </label>
            {!product && products.length > 0 && (
              <ul className="st-results">
                {products.map((p) => (
                  <li key={p.id}>
                    <button type="button" onClick={() => { setProduct(p); setProducts([]); }}>
                      {p.name}
                    </button>
                  </li>
                ))}
              </ul>
            )}

            <div className="form-row">
              <div className="field">
                <label>Quantity</label>
                <input type="number" min="1" step="1" value={quantity}
                  onChange={(e) => setQuantity(e.target.value)} />
              </div>
              <div className="field">
                <label>Notes</label>
                <input value={notes} onChange={(e) => setNotes(e.target.value)}
                  placeholder="e.g. sent with the Friday driver" />
              </div>
            </div>

            <div className="modal-actions">
              {/* KEEP IT is offered even though closing the dialog keeps it
                  anyway. Somebody who means to come back to a transfer
                  should be able to say so and see it confirmed, rather than
                  having to trust that walking away did the right thing. */}
              <button type="button" className="btn ghost"
                disabled={busy !== "" || !product || fromId === "" || toId === ""}
                title="Save it without sending. Nothing leaves the shelf."
                onClick={() => transfer(null, true)}>
                {busy === "draft" ? "Keeping…" : "Keep as a draft"}
              </button>
              <button type="submit" className="btn primary"
                disabled={busy === "transfer" || !product || fromId === "" || toId === ""}>
                {busy === "transfer" ? "Sending…" : "Send it"}
              </button>
            </div>
          </form>
        </div>
      )}
    </>
  );
}
