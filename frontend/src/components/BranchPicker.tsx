/** Which shop the figures on every screen are about.
 *
 *  WHY THIS IS NOT A `<select>` ANY MORE
 *
 *  It was one, and a native select is drawn by the operating system: on
 *  Windows it is a grey list in a different typeface with its own highlight
 *  colour and square corners, dropped over a dark interface. On the one chip
 *  in this product that changes what every number on the screen means, that
 *  reads as somebody else's control borrowed into the page — and a control
 *  that looks borrowed is one people hesitate over.
 *
 *  It also could not carry the thing a group actually needs next to it. A
 *  pharmacy with one branch and a second one opening has nowhere to say so: a
 *  native select can hold options and nothing else, so "add a branch" had to
 *  live on some other screen that nobody goes looking for at the moment they
 *  want it. Here it sits under the list of shops, which is exactly where
 *  somebody is standing when the thought occurs.
 *
 *  Every figure below this chip — stock on hand, the takings, the cash-up —
 *  is the chosen branch's and not the group's, which is why choosing reloads
 *  rather than re-rendering: everything on screen was fetched under the
 *  previous branch, and swapping the header without re-fetching leaves one
 *  branch's numbers under another branch's name.
 */
import { useEffect, useRef, useState } from "react";
import { Buildings, CaretDown, Plus, Storefront } from "@phosphor-icons/react";

import { holdEscape } from "../escape";

/** Where a group goes to open another shop. Their own site rather than a
 *  screen in here: adding a branch is a thing that changes what they are
 *  billed, so it is a conversation with us and not a button. */
const ADD_A_BRANCH = "https://rx5000.com";

export interface BranchChoice {
  id: number | string;
  name: string;
}

export default function BranchPicker({ choices, viewing, onPick }: {
  choices: BranchChoice[];
  /** The id being viewed, as a string. "" is the whole group. */
  viewing: string;
  onPick: (value: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const wrap = useRef<HTMLDivElement>(null);
  const here = choices.find((b) => String(b.id) === viewing);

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

  function pick(value: string) {
    setOpen(false);
    if (value === viewing) return;
    onPick(value);
  }

  return (
    <div className="bp" ref={wrap}>
      <button
        type="button"
        className={`branch-chip is-pick${open ? " is-open" : ""}`}
        aria-haspopup="listbox"
        aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
        title="Which branch the figures on every screen are about"
      >
        {here
          ? <Storefront size={13} weight="fill" aria-hidden="true" />
          : <Buildings size={13} weight="fill" aria-hidden="true" />}
        <span className="branch-name">{here ? here.name : "All branches"}</span>
        <CaretDown size={11} weight="bold" aria-hidden="true" />
      </button>

      {open && (
        <div className="bp-menu" role="listbox"
             aria-label="Which branch the figures are about">
          {/* The group first, because it is the one answer that is not a
              place: it means every figure below is a total rather than a
              shop's own. */}
          <button
            type="button" role="option" aria-selected={viewing === ""}
            className={`bp-row${viewing === "" ? " is-on" : ""}`}
            onClick={() => pick("")}
          >
            <Buildings size={13} weight="fill" aria-hidden="true" />
            <span>All branches</span>
            <span className="bp-what">every shop, added up</span>
          </button>

          {choices.map((b) => (
            <button
              key={b.id}
              type="button" role="option"
              aria-selected={String(b.id) === viewing}
              className={`bp-row${String(b.id) === viewing ? " is-on" : ""}`}
              onClick={() => pick(String(b.id))}
            >
              <Storefront size={13} weight="fill" aria-hidden="true" />
              <span>{b.name}</span>
            </button>
          ))}

          {/* THE THING A NATIVE SELECT COULD NOT HOLD. Separated by a rule,
              because it is not a fourth shop to look at — it goes somewhere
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
