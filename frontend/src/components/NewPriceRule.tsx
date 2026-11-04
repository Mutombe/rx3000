/** Writing a price rule, asking only what cannot be worked out.
 *
 *  WHAT THIS DELIBERATELY DOES NOT ASK
 *
 *  `kind` — group, promotion or bundle. The server stores it and this never
 *  asks for it, because it follows from the other answers: a rule aimed at a
 *  group is a group rule, a buy-n-pay-for-m is a bundle, and anything else is
 *  a promotion. A field whose value the system can derive is a field that gets
 *  answered wrong, and then a bundle sits in the list labelled "group".
 *
 *  `priority` — the number that decides which rule wins when two match. It
 *  defaults, and the service breaks a tie by specificity anyway, so a rule on
 *  one product already beats a rule on everything without anybody setting a
 *  number. It is on the form only when there is something to order against,
 *  which is when a rule already exists that this one could collide with.
 *
 *  WHAT IT MUST ASK, IN THIS ORDER
 *
 *  What it does and to whom, because that is the agreement. Then what it is
 *  on, then when — both of which have an answer that is almost always
 *  "everything" and "until I switch it off", so both default to that.
 *
 *  AND IT SHOWS THE ARITHMETIC BEFORE IT IS SAVED. A percentage typed into a
 *  box is not a price; the sentence under the form is what the customer will
 *  actually be charged, worked out on a real product.
 */
import { useCallback, useEffect, useState } from "react";
import { X } from "@phosphor-icons/react";

import { api, errorText } from "../api";
import ModalClose from "./ModalClose";
import { useJitAdd } from "../hooks/useJitAdd";
import LookupInput, { LookupItem } from "./LookupInput";
import Select from "./Select";
import { useToast } from "./Toast";

/** What a rule can do, said the way somebody describes the agreement. */
const HOWS = [
  { value: "percent_off", label: "Take a percentage off" },
  { value: "fixed_price", label: "Charge a fixed price" },
  { value: "buy_n_pay_for_m", label: "Give some free when several are bought" },
];

interface Group { id: number; name: string; members: number }
interface Aid { id: number; name: string }

export default function NewPriceRule({ onClose, onSaved }: {
  onClose: () => void;
  onSaved: () => void;
}) {
  const toast = useToast();
  const [name, setName] = useState("");
  const [how, setHow] = useState("percent_off");
  const [percent, setPercent] = useState("10");
  const [amount, setAmount] = useState("");
  const [buyN, setBuyN] = useState("3");
  const [payForM, setPayForM] = useState("2");
  const [minQuantity, setMinQuantity] = useState("1");

  /** Who pays it: "" for everybody, "g:<id>" a group, "a:<id>" a scheme. */
  const [who, setWho] = useState("");
  /** What it is on: "" everything, "c:<id>" a category, "p:<id>" a product. */
  const [onWhat, setOnWhat] = useState("");
  const [productId, setProductId] = useState("");
  const [categoryId, setCategoryId] = useState("");

  const [startsOn, setStartsOn] = useState("");
  const [endsOn, setEndsOn] = useState("");

  const [groups, setGroups] = useState<Group[]>([]);
  const [aids, setAids] = useState<Aid[]>([]);
  const [categories, setCategories] = useState<{ id: number; name: string }[]>([]);
  const [saving, setSaving] = useState(false);
  /** The products a rule would sell under cost, when the server refuses it.
   *  Held so the refusal can be shown with its reason and then overridden
   *  deliberately, rather than the pharmacist being told no twice. */
  const [underCost, setUnderCost] = useState("");

  const loadGroups = useCallback(() => {
    api.get<{ groups: Group[] }>("/api/pricing/groups")
      .then((d) => setGroups(d.groups)).catch(() => setGroups([]));
  }, []);
  const loadCategories = useCallback(() => {
    api.get<{ items?: { id: number; name: string }[] }>("/api/stock-categories")
      .then((d) => setCategories(d.items ?? []))
      .catch(() => setCategories([]));
  }, []);

  useEffect(() => {
    loadGroups();
    loadCategories();
    api.get<Aid[]>("/api/medical-aids")
      .then((d) => setAids(Array.isArray(d) ? d : [])).catch(() => setAids([]));
  }, [loadGroups, loadCategories]);

  /* A group that nobody is in yet is the right thing to make here, which is
     not true of most lists: a group IS its terms, and the terms are the rule
     being written on this screen. The endpoint says as much - "Start a group.
     The terms come after, as rules on it." The customers go in afterwards,
     on the price rules screen, which is where they were always put.

     The scheme half of this same picker gets no offer. A funder is not a list
     this pharmacy owns: it has a code, a claim route and a card, and a
     half-made one claims wrongly in silence. See hooks/useJitAdd. */
  const newGroup = useJitAdd<{ id: number; name: string }>({
    noun: "customer group",
    path: "/api/pricing/groups",
    option: (g) => ({ value: `g:${g.id}`, label: `${g.name} (nobody in it yet)` }),
    after: loadGroups,
    fields: [
      { key: "name", label: "What the group is called", required: true,
        hint: "Staff, pensioners, the clinic up the road" },
    ],
  });

  const newDepartment = useJitAdd<{ id: number; name: string }>({
    noun: "department",
    path: "/api/stock-categories",
    option: (c) => ({ value: String(c.id), label: c.name }),
    after: loadCategories,
    fields: [{ key: "name", label: "Name", required: true }],
  });

  /** A product, searched rather than remembered. */
  const findProduct = async (q: string): Promise<LookupItem[]> => {
    if (q.trim().length < 2) return [];
    const d = await api.get<{ products?: any[] } | any[]>(
      `/api/products?q=${encodeURIComponent(q)}&limit=12`);
    const rows = Array.isArray(d) ? d : (d.products ?? []);
    return rows.map((p: any) => {
      // A SCHEDULED MEDICINE IS SHOWN AND REFUSED, not hidden and not
      // pickable. Hidden, somebody searches for it, finds nothing, and
      // concludes the product is missing from the catalogue. Pickable, the
      // rule saves and then never applies to anything, which is worse — it
      // sits in the list looking live. So it appears, greyed, with the reason.
      const regulated = (p.schedule ?? 0) >= 2;
      return {
        value: String(p.id),
        label: p.name,
        usable: !regulated,
        hint: regulated
          ? `S${p.schedule}: priced from the single exit price and the `
            + `professional fee, so no price rule applies to it`
          : p.unit_price != null
            ? `${Number(p.unit_price).toFixed(2)} on the shelf`
            : "no shelf price on file",
      };
    });
  };

  /** What the customer ends up paying, on an example, before anything is
   *  saved. A percentage in a box is not a price. */
  const worked = (() => {
    const shelf = 10;
    if (how === "percent_off") {
      const pct = Number(percent) || 0;
      if (pct <= 0 || pct > 100) return "A discount is more than nothing and at most 100 percent.";
      return `Something at 10.00 would be charged at `
        + `${(shelf * (1 - pct / 100)).toFixed(2)}.`;
    }
    if (how === "fixed_price") {
      const each = Number(amount) || 0;
      if (each <= 0) return "A fixed price has to be more than nothing.";
      return `Everything this applies to would be charged ${each.toFixed(2)} `
        + `each, whatever the shelf says.`;
    }
    const buy = Number(buyN) || 0;
    const pay = Number(payForM) || 0;
    if (!(buy > pay && pay >= 0)) {
      return "A bundle has to give something away: buy more than you pay for.";
    }
    const ten = Math.floor(10 / buy) * pay + (10 % buy);
    return `Buying ${buy} would charge for ${pay}. Ten of them would charge `
      + `for ${ten}, because the leftover ${10 % buy} are at full price.`;
  })();

  const ready = name.trim().length > 1 && !worked.startsWith("A ");

  async function save(allowBelowCost: boolean) {
    setSaving(true);
    setUnderCost("");
    try {
      const body: Record<string, unknown> = {
        name: name.trim(),
        // DERIVED, NOT ASKED. A rule aimed at a group is a group rule, a
        // bundle is a bundle, anything else is a promotion.
        kind: how === "buy_n_pay_for_m" ? "bundle"
          : who.startsWith("g:") ? "group" : "promotion",
        how,
        percent: how === "percent_off" ? Number(percent) : 0,
        amount: how === "fixed_price" ? Number(amount) : 0,
        buy_n: how === "buy_n_pay_for_m" ? Number(buyN) : 0,
        pay_for_m: how === "buy_n_pay_for_m" ? Number(payForM) : 0,
        min_quantity: Math.max(1, Number(minQuantity) || 1),
        price_group_id: who.startsWith("g:") ? Number(who.slice(2)) : null,
        medical_aid_id: who.startsWith("a:") ? Number(who.slice(2)) : null,
        product_id: onWhat === "p" && productId ? Number(productId) : null,
        category_id: onWhat === "c" && categoryId ? Number(categoryId) : null,
        starts_on: startsOn || null,
        ends_on: endsOn || null,
        allow_below_cost: allowBelowCost,
      };
      const saved = await api.post<{ says: string }>("/api/pricing/rules", body);
      toast.ok(saved.says || "The rule is written.");
      onSaved();
      onClose();
    } catch (e) {
      const said = errorText(e, "That rule could not be written.");
      if (said.includes("below what they cost")) {
        // Not an error to dismiss: a decision to take. The products are named
        // so the pharmacist can see what they are about to do.
        setUnderCost(said);
      } else {
        toast.error(said);
      }
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <ModalClose onClose={onClose} />
        <div className="imp-head">
          <h2>Write a price rule</h2>
          <button className="btn ghost sm" onClick={onClose} aria-label="Close">
            <X size={14} />
          </button>
        </div>

        <div className="form-grid">
          <label htmlFor="pr-name">
            What to call it
            <input id="pr-name" value={name} autoFocus
                   onChange={(e) => setName(e.target.value)}
                   placeholder="Pensioners, 10% off the front shop" />
            <span className="muted small">
              A name somebody will recognise on a receipt in six months.
            </span>
          </label>

          <label htmlFor="pr-how">
            What it does
            <Select id="pr-how" value={how} onChange={setHow} options={HOWS} />
          </label>

          {how === "percent_off" && (
            <label htmlFor="pr-pct">
              How much off
              <input id="pr-pct" type="number" min="1" max="100" value={percent}
                     onChange={(e) => setPercent(e.target.value)} />
              <span className="muted small">Per cent.</span>
            </label>
          )}
          {how === "fixed_price" && (
            <label htmlFor="pr-amt">
              The price to charge
              <input id="pr-amt" type="number" min="0" step="0.01" value={amount}
                     onChange={(e) => setAmount(e.target.value)} />
              <span className="muted small">Each, whatever the shelf says.</span>
            </label>
          )}
          {how === "buy_n_pay_for_m" && (
            <>
              <label htmlFor="pr-buy">
                Buy this many
                <input id="pr-buy" type="number" min="2" value={buyN}
                       onChange={(e) => setBuyN(e.target.value)} />
              </label>
              <label htmlFor="pr-pay">
                Pay for this many
                <input id="pr-pay" type="number" min="1" value={payForM}
                       onChange={(e) => setPayForM(e.target.value)} />
              </label>
            </>
          )}

          <label htmlFor="pr-who">
            Who pays it
            <Select id="pr-who" value={who} onChange={setWho}
                    onCreate={newGroup.onCreate} createLabel={newGroup.label}
                    options={newGroup.with([
              { value: "", label: "Everybody" },
              ...groups.map((g) => ({
                value: `g:${g.id}`,
                label: `${g.name} (${g.members} customer${
                  g.members === 1 ? "" : "s"})`,
              })),
              ...aids.map((a) => ({ value: `a:${a.id}`,
                                    label: `Patients on ${a.name}` })),
            ])} />
            {groups.length === 0 && (
              <span className="muted small">
                No customer group exists yet. Type a name into the list to
                start one, or leave this as everybody or a scheme.
              </span>
            )}
          </label>

          <label htmlFor="pr-on">
            On what
            <Select id="pr-on" value={onWhat} onChange={setOnWhat} options={[
              { value: "", label: "Everything the pharmacy sells" },
              { value: "c", label: "One department" },
              { value: "p", label: "One product" },
            ]} />
          </label>

          {onWhat === "c" && (
            <label htmlFor="pr-cat">
              Which department
              <Select id="pr-cat" value={categoryId} onChange={setCategoryId}
                      onCreate={newDepartment.onCreate}
                      createLabel={newDepartment.label}
                      options={newDepartment.with(
                        [{ value: "", label: "Choose one" },
                         ...categories.map((c) => ({
                           value: String(c.id), label: c.name }))])} />
            </label>
          )}
          {onWhat === "p" && (
            <label htmlFor="pr-prod">
              Which product
              <LookupInput id="pr-prod" value={productId}
                           onChange={setProductId} search={findProduct}
                           placeholder="Start typing a product name"
                           emptyLabel="Nothing by that name is on file" />
            </label>
          )}

          <label htmlFor="pr-min">
            Smallest quantity that qualifies
            <input id="pr-min" type="number" min="1" value={minQuantity}
                   onChange={(e) => setMinQuantity(e.target.value)} />
            <span className="muted small">
              One, unless the agreement is about buying several.
            </span>
          </label>

          <label htmlFor="pr-from">
            Starts
            <input id="pr-from" type="date" value={startsOn}
                   onChange={(e) => setStartsOn(e.target.value)} />
            <span className="muted small">Leave blank to start at once.</span>
          </label>
          <label htmlFor="pr-to">
            Ends
            <input id="pr-to" type="date" value={endsOn}
                   onChange={(e) => setEndsOn(e.target.value)} />
            <span className="muted small">
              Leave blank to run until it is switched off.
            </span>
          </label>
        </div>

        {/* THE ARITHMETIC, BEFORE IT IS SAVED. A percentage in a box is not a
            price, and this is the sentence the customer will experience. */}
        <p className={worked.startsWith("A ") ? "alert warn" : "alert"}>
          {worked}
        </p>

        {underCost && (
          <div className="alert error">
            <b>This would sell below cost.</b>
            <p>{underCost}</p>
            <p className="muted">
              A loss leader is a real decision. If that is what this is, say so
              and it will be recorded as deliberate.
            </p>
            <button className="btn danger small" disabled={saving}
                    onClick={() => save(true)}>
              Write it anyway, as a loss leader
            </button>
          </div>
        )}

        <div className="modal-actions">
          <button className="btn" disabled={!ready || saving}
                  onClick={() => save(false)}>
            {saving ? "Writing it" : "Write the rule"}
          </button>
        </div>
        {newGroup.modal}
        {newDepartment.modal}
      </div>
    </div>
  );
}
