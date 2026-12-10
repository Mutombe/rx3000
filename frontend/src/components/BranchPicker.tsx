/** Which shops the figures on every screen are about.
 *
 *  WHY IT TAKES MORE THAN ONE NOW
 *
 *  Asked for by the client's accountants, who work across the whole group:
 *  "for debtors page or debtors in accounting, they should be able to filter
 *  by the branch, or use two of them or all of them".
 *
 *  Two of them was the case this could not express, and it is the ordinary
 *  one: a figure is only a comparison when there is something beside it.
 *  `branch_scope.py` has taken a SET since the day it was written - its own
 *  docstring names "the relief pharmacist covering two shops, the area
 *  manager" as one of three true cases - and the only thing standing between
 *  that and the screen was a parse that accepted one id. So this is not a
 *  filter added to the debtors page; it is the one chip the whole product
 *  already obeys, finally able to say what the server could always hear.
 *  Debtors, creditors, the ledger, reconciliation and every report get it at
 *  once, which is the only way it stays true as screens are added.
 *
 *  WHY THERE IS AN APPLY BUTTON, WHICH THE SINGLE-PICK VERSION DID NOT NEED
 *
 *  Choosing reloads: every figure on screen was fetched under the previous
 *  branch, and swapping the header without re-fetching leaves one branch's
 *  numbers under another branch's name. With one pick that is one reload. With
 *  several it would be a reload per tick - three of them to ask one question,
 *  each throwing away the answer being assembled. So the ticks are a draft and
 *  the button is the act, and the button is only there when the draft differs
 *  from what is in force.
 *
 *  WHY THIS IS NOT A `<select>`
 *
 *  It was one, and a native select is drawn by the operating system: on
 *  Windows it is a grey list in a different typeface with its own highlight
 *  colour and square corners, dropped over a dark interface. On the one chip
 *  in this product that changes what every number on the screen means, that
 *  reads as somebody else's control borrowed into the page — and a control
 *  that looks borrowed is one people hesitate over. A native multiple-select
 *  is worse again: it asks for a ctrl-click, which is a thing nobody at a
 *  counter knows.
 *
 *  It also could not carry the thing a group actually needs next to it. A
 *  pharmacy with one branch and a second one opening has nowhere to say so: a
 *  native select can hold options and nothing else, so "add a branch" had to
 *  live on some other screen that nobody goes looking for at the moment they
 *  want it. Here it sits under the list of shops, which is exactly where
 *  somebody is standing when the thought occurs.
 */
import { useEffect, useRef, useState } from "react";
import { Buildings, CaretDown, Check, Plus, Storefront } from "@phosphor-icons/react";

import { holdEscape } from "../escape";

/** Where a group goes to open another shop. Their own site rather than a
 *  screen in here: adding a branch is a thing that changes what they are
 *  billed, so it is a conversation with us and not a button. */
const ADD_A_BRANCH = "https://rx5000.com";

export interface BranchChoice {
  id: number | string;
  name: string;
}

/** What the chip says, in words rather than a count wherever words fit.
 *
 *  A chip reading "2 branches" is true and useless: the question somebody
 *  asks themselves when they look up from a column of figures is WHICH two.
 *  Two names fit; four do not, and at that point the count is the honest
 *  summary rather than a line of text nobody reads to the end.
 */
export function branchesSaid(choices: BranchChoice[], picked: string[]): string {
  const names = picked
    .map((id) => choices.find((b) => String(b.id) === id)?.name)
    .filter((n): n is string => !!n);
  if (!names.length) return "All branches";
  if (names.length === 1) return names[0];
  if (names.length === 2) return `${names[0]} and ${names[1]}`;
  return `${names.length} of ${choices.length} branches`;
}

const same = (a: string[], b: string[]) =>
  a.length === b.length && [...a].sort().join() === [...b].sort().join();

export default function BranchPicker({ choices, viewing, onPick }: {
  choices: BranchChoice[];
  /** The ids being viewed. An empty list is the whole group. */
  viewing: string[];
  onPick: (value: string[]) => void;
}) {
  const [open, setOpen] = useState(false);
  /** The ticks, before they are acted on. See the note above. */
  const [draft, setDraft] = useState<string[]>(viewing);
  const wrap = useRef<HTMLDivElement>(null);

  // Opening always starts from what is actually in force, so a draft somebody
  // walked away from cannot be sitting there a minute later looking like the
  // state of the screen.
  useEffect(() => {
    if (open) setDraft(viewing);
  }, [open, viewing.join(",")]);

  useEffect(() => {
    if (!open) return undefined;
    return holdEscape(() => setOpen(false), "the branch picker");
  }, [open]);

  useEffect(() => {
    if (!open) return undefined;
    const away = (e: MouseEvent) => {
      if (!wrap.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", away);
    return () => document.removeEventListener("mousedown", away);
  }, [open]);

  function toggle(id: string) {
    setDraft((was) => (was.includes(id)
      ? was.filter((x) => x !== id)
      : [...was, id]));
  }

  function apply(next: string[]) {
    setOpen(false);
    if (same(next, viewing)) return;
    onPick(next);
  }

  const label = branchesSaid(choices, viewing);
  const one = viewing.length === 1;
  const moved = !same(draft, viewing);

  return (
    <div className="bp" ref={wrap}>
      <button
        type="button"
        className={`branch-chip is-pick${open ? " is-open" : ""}`}
        aria-haspopup="listbox"
        aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
        title="Which branches the figures on every screen are about"
      >
        {one
          ? <Storefront size={13} weight="fill" aria-hidden="true" />
          : <Buildings size={13} weight="fill" aria-hidden="true" />}
        <span className="branch-name">{label}</span>
        <CaretDown size={11} weight="bold" aria-hidden="true" />
      </button>

      {open && (
        <div className="bp-menu" role="listbox" aria-multiselectable="true"
             aria-label="Which branches the figures are about">
          {/* The group first, because it is the one answer that is not a
              place: it means every figure below is a total rather than a
              shop's own. It ACTS IMMEDIATELY rather than joining the draft -
              "all of them" is the absence of a filter, so there is nothing
              to tick and nothing to confirm. */}
          <button
            type="button" role="option" aria-selected={!viewing.length}
            className={`bp-row${!viewing.length ? " is-on" : ""}`}
            onClick={() => apply([])}
          >
            <Buildings size={13} weight="fill" aria-hidden="true" />
            <span>All branches</span>
            <span className="bp-what">every shop, added up</span>
          </button>

          {choices.map((b) => {
            const id = String(b.id);
            const on = draft.includes(id);
            return (
              <button
                key={b.id}
                type="button" role="option" aria-selected={on}
                className={`bp-row is-tick${on ? " is-on" : ""}`}
                onClick={() => toggle(id)}
              >
                <span className="bp-box" aria-hidden="true">
                  {on && <Check size={11} weight="bold" />}
                </span>
                <span>{b.name}</span>
              </button>
            );
          })}

          {/* ONLY WHEN THE DRAFT HAS MOVED. A button that is always there and
              usually does nothing teaches people to press it twice. */}
          {moved && (
            <button type="button" className="bp-apply"
                    onClick={() => apply(draft)}>
              {draft.length
                ? `Show ${branchesSaid(choices, draft).toLowerCase()}`
                : "Show every shop, added up"}
            </button>
          )}

          {/* THE THING A NATIVE SELECT COULD NOT HOLD. Separated by a rule,
              because it is not another shop to look at — it goes somewhere
              else entirely, and a row that navigates away sitting flush under
              three rows that change a filter is how somebody leaves the page
              by accident. */}
          <a className="bp-add" href={ADD_A_BRANCH}
             target="_blank" rel="noopener noreferrer"
             onClick={() => setOpen(false)}>
            <Plus size={12} weight="bold" aria-hidden="true" />
            <span>Add a branch</span>
            <span className="bp-what">opens rx5000.com</span>
          </a>
        </div>
      )}
    </div>
  );
}
