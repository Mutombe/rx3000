/** The code book, as one dispenser sees it, and theirs to change.
 *
 *  WHOSE BOOK IT IS
 *
 *  A dispensary's shorthand is inherited from wherever somebody trained. Two
 *  dispensers at one counter will disagree about what `bd` should print and
 *  both are right about their own habit, so a book with one global edit button
 *  is a book where the last person to touch it wins and everybody else is
 *  quietly slower for a week.
 *
 *  So a change here is the narrowest thing by default: this person, at this
 *  counter. An administrator can push the same change up to the branch or the
 *  whole pharmacy, and that is a different act with its own control.
 *
 *  REVERTING IS DELETING
 *
 *  There is no stored default to come back to. The installed book is what is
 *  left when the override is gone, which is why putting something back cannot
 *  half-work, and why the button says what it will actually do.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { ArrowCounterClockwise, Eye, MagnifyingGlass, PencilSimple,
         Printer } from "@phosphor-icons/react";

import { api, errorText } from "../api";
import ModalClose from "../components/ModalClose";
import RecordPage, { Panel } from "../components/RecordPage";
import { TableSkeleton } from "../components/Skeleton";
import Th from "../components/Th";
import { useToast } from "../components/Toast";

interface Code {
  code: string;
  expansion: string;
  meaning: string;
  caution: string;
  /** Where this wording came from, so a line can say it. */
  scope: string;
  /** What it was installed with, for the revert control to name. */
  standard: string;
}

interface Changed {
  code: string;
  expansion: string;
  hidden: boolean;
  scope: string;
  mine: boolean;
  set_by: string;
}

interface Book {
  book: { count: number; groups: Record<string, Code[]> };
  changed: Changed[];
  may_globalise: boolean;
  branch_id: number | null;
  says: string;
}

/** The scopes a change can be written at, narrowest first. */
const SCOPES = [
  { key: "mine here", label: "Me, at this counter",
    hint: "Nobody else is affected. This is the ordinary case." },
  { key: "mine", label: "Me, anywhere",
    hint: "Follows you to whichever branch you work at." },
  { key: "this branch", label: "Everyone at this branch",
    hint: "A house style one shop has agreed." },
  { key: "this pharmacy", label: "Everyone, everywhere",
    hint: "Every dispenser in the business, unless they have their own." },
];

/** How a group of codes is named on screen. */
const GROUPS: Record<string, string> = {
  quantity: "How much", frequency: "How often", timing: "When",
  route: "Where and how", form: "What it is", indication: "What it is for",
  caution: "Warnings", dispensary: "For the dispensary", greeting: "Greetings",
};

export default function MyCodes() {
  const [data, setData] = useState<Book | null>(null);
  const [error, setError] = useState("");
  const [filter, setFilter] = useState("");
  const [editing, setEditing] = useState<Code | null>(null);
  const [words, setWords] = useState("");
  const [scope, setScope] = useState("mine here");
  const [saving, setSaving] = useState(false);
  const toast = useToast();

  const load = useCallback(() => {
    setError("");
    api.get<Book>("/api/dosage-abbreviations/mine")
      .then(setData)
      .catch((e) => setError(errorText(e, "Your codes could not be read.")));
  }, []);
  useEffect(load, [load]);

  /** Only the lines worth showing, which on 440 codes is the whole point. */
  const groups = useMemo(() => {
    if (!data) return [];
    const q = filter.trim().toLowerCase();
    return Object.entries(data.book.groups)
      .map(([name, codes]) => [
        name,
        q ? codes.filter((c) => c.code.toLowerCase().includes(q)
                             || c.expansion.toLowerCase().includes(q))
          : codes,
      ] as [string, Code[]])
      .filter(([, codes]) => codes.length > 0);
  }, [data, filter]);

  const hits = groups.reduce((n, [, codes]) => n + codes.length, 0);

  function open(c: Code) {
    setEditing(c);
    setWords(c.expansion);
    setScope("mine here");
  }

  function save() {
    if (!editing) return;
    setSaving(true);
    api.put<{ says: string }>(
      `/api/dosage-abbreviations/mine/${encodeURIComponent(editing.code)}`,
      { expansion: words, scope })
      .then((r) => { toast.ok(r.says); setEditing(null); load(); })
      .catch((e) => toast.error(errorText(e, "That code was not changed.")))
      .finally(() => setSaving(false));
  }

  function hide(c: Code, hidden: boolean) {
    const call = hidden
      ? api.put<{ says: string }>(
          `/api/dosage-abbreviations/mine/${encodeURIComponent(c.code)}`,
          { hidden: true, scope: "mine here" })
      : api.delete<{ says: string }>(
          `/api/dosage-abbreviations/mine/${encodeURIComponent(c.code)}`
          + "?scope=mine%20here");
    call.then((r) => { toast.ok(r.says); load(); })
      .catch((e) => toast.error(errorText(e, "That did not work.")));
  }

  function revert(code: string, at: string) {
    api.delete<{ says: string }>(
      `/api/dosage-abbreviations/mine/${encodeURIComponent(code)}`
      + `?scope=${encodeURIComponent(at)}`)
      .then((r) => { toast.ok(r.says); load(); })
      .catch((e) => toast.error(errorText(e, "That was not put back.")));
  }

  function revertAll() {
    api.delete<{ says: string }>("/api/dosage-abbreviations/mine")
      .then((r) => { toast.ok(r.says); load(); })
      .catch((e) => toast.error(errorText(e, "Nothing was put back.")));
  }

  const mine = data?.changed.filter((c) => c.mine) ?? [];
  const allowed = SCOPES.filter(
    (s) => data?.may_globalise
        || (s.key !== "this branch" && s.key !== "this pharmacy"));

  return (
    <RecordPage
      trail={[{ label: "Dispensary", to: "/dispense" },
              { label: "My codes" }]}
      eyebrow="Dispensing shorthand"
      title="My codes"
      subtitle={data?.says}
      error={error}
      loading={!data}
    >
      {/* WHAT HAS BEEN CHANGED, first and on its own. This is the question
          somebody arrives with when they want to put something back, and
          hunting for it down a list of four hundred is not an answer. */}
      {data && data.changed.length > 0 && (
        <Panel title="What is not the installed wording"
               count={data.changed.length}>
          <table className="dt">
            <thead>
              <tr>
                <Th>Code</Th>
                <Th>Prints</Th>
                <Th>Applies to</Th>
                <Th className="num">Put back</Th>
              </tr>
            </thead>
            <tbody>
              {data.changed.map((c) => (
                <tr key={`${c.code}-${c.scope}`}>
                  <td className="mono"><b>{c.code}</b></td>
                  <td>
                    {c.hidden
                      ? <span className="muted">not offered at all</span>
                      /* CAPITALS, because a direction is read in capitals
                         everywhere else it appears and the codes page is
                         where somebody decides what one will say. The book
                         is stored in sentence case; the rule is applied
                         where it is read. */
                      : c.expansion.toUpperCase()}
                  </td>
                  <td>
                    <span className={`badge ${c.mine ? "" : "warn"}`}>
                      {c.scope === "mine here" ? "me, at this counter"
                        : c.scope}
                    </span>
                    {c.set_by && !c.mine && (
                      <span className="muted"> set by {c.set_by}</span>
                    )}
                  </td>
                  <td className="num">
                    {/* Only what this person may undo. A branch-wide wording
                        is an administrator's to put back, and a button that
                        would be refused is not drawn. */}
                    {(c.mine || data.may_globalise) ? (
                      <button type="button" className="btn secondary small"
                              onClick={() => revert(c.code, c.scope)}>
                        <ArrowCounterClockwise size={13} /> Put back
                      </button>
                    ) : (
                      <span className="muted">an administrator's to undo</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {mine.length > 1 && (
            <p className="mc-all">
              <button type="button" className="linkish" onClick={revertAll}>
                Put all {mine.length} of my own changes back
              </button>
              <span className="muted"> · leaves anything set for everyone
                alone</span>
            </p>
          )}
        </Panel>
      )}

      <div className="card">
        <div className="mc-find">
          <MagnifyingGlass size={15} />
          <input value={filter} onChange={(e) => setFilter(e.target.value)}
                 placeholder="Find a code, or the words it prints"
                 aria-label="Find a code" />
          {/* NOT A DASH. The count is the useful thing while filtering. */}
          <span className="muted">
            {filter.trim()
              ? `${hits} of ${data?.book.count ?? 0}`
              : `${data?.book.count ?? 0} codes`}
          </span>
        </div>
      </div>

      {!data && !error && (
        <div className="card">
          <TableSkeleton cols={3} rowHeight={38}
            headers={["Code", "Prints", "Change"]} />
        </div>
      )}

      {data && hits === 0 && (
        <div className="card">
          <p className="muted">
            Nothing matches &ldquo;{filter.trim()}&rdquo;. A code the book does
            not hold prints exactly as it is typed, so nothing is lost by
            typing the words out.
          </p>
        </div>
      )}

      {groups.map(([name, codes]) => (
        <Panel key={name} title={GROUPS[name] ?? name} count={codes.length}>
          <table className="dt">
            <thead>
              <tr>
                <Th>Code</Th>
                <Th>What it prints</Th>
                <Th className="num">Mine</Th>
                <Th className="num">Offered</Th>
              </tr>
            </thead>
            <tbody>
              {codes.map((c) => {
                const own = c.scope !== "the standard book";
                return (
                  <tr key={c.code} className={own ? "is-mine" : undefined}>
                    <td className="mono"><b>{c.code}</b></td>
                    <td>
                      {c.expansion.toUpperCase()}
                      {/* WHAT IT WAS, where somebody changed it. Without this
                          a dispenser cannot tell their own wording from the
                          installed one, and cannot decide whether to keep it. */}
                      {own && c.standard !== c.expansion && (
                        <div className="mc-was">
                          installed as &ldquo;{c.standard.toUpperCase()}&rdquo;
                        </div>
                      )}
                      {c.caution && (
                        <div className="mc-caution">{c.caution}</div>
                      )}
                    </td>
                    <td className="num">
                      <button type="button" className="btn secondary small"
                              onClick={() => open(c)}>
                        <PencilSimple size={13} />
                        {own ? " Change" : " Make it mine"}
                      </button>
                    </td>
                    <td className="num">
                      {/* THIS ONLY EVER HIDES, and the control now says so.
                          It was written as a toggle with an "offer it again"
                          branch that can never run: a hidden code is left out
                          of this list altogether, so no row here is ever a
                          hidden one. Putting it back is done from the panel at
                          the top, which is where somebody looks for it. */}
                      <button type="button" className="linkish"
                              title={`Stop offering ${c.code} to me. `
                                     + `It goes to the list at the top of this `
                                     + `page, where it can be put back.`}
                              aria-label={`Stop offering ${c.code} to me`}
                              onClick={() => hide(c, true)}>
                        <Eye size={14} />
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </Panel>
      ))}

      {/* CHANGING ONE, in a dialog, because the scope is the decision and it
          needs room to be read rather than guessed from a dropdown. */}
      {editing && (
        <div className="modal-backdrop" onClick={() => setEditing(null)}>
          <div className="modal modal-narrow" onClick={(e) => e.stopPropagation()}>
            <ModalClose onClose={() => setEditing(null)} />
            <h3><span className="mono">{editing.code}</span></h3>
            <p className="muted">
              Installed as &ldquo;{editing.standard}&rdquo;.
            </p>

            <div className="field">
              <label htmlFor="mc-words">What it should print</label>
              <input id="mc-words" value={words} autoFocus
                     onChange={(e) => setWords(e.target.value)}
                     placeholder={editing.standard} />
            </div>

            <div className="field">
              <label>Who this applies to</label>
              {allowed.map((s) => (
                <label key={s.key} className="mc-scope">
                  <input type="radio" name="mc-scope" value={s.key}
                         checked={scope === s.key}
                         onChange={() => setScope(s.key)} />
                  <span>
                    <b>{s.label}</b>
                    <span className="muted"> {s.hint}</span>
                  </span>
                </label>
              ))}
              {!data?.may_globalise && (
                <p className="muted">
                  Setting a code for everyone is an administrator's to do.
                </p>
              )}
            </div>

            <div className="modal-actions">
              <button type="button" className="btn"
                      disabled={saving || !words.trim()}
                      onClick={save}>
                {saving ? "Saving…" : "Save this wording"}
              </button>
            </div>
          </div>
        </div>
      )}

      <p className="mc-sheet muted">
        <Printer size={14} />{" "}
        The printed sheet carries the installed book, not these changes, because
        it is what an inspector is handed and what a new dispenser learns from.
      </p>
    </RecordPage>
  );
}
