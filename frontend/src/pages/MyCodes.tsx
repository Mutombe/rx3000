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
         Plus, Printer, Trash } from "@phosphor-icons/react";

import { api, errorText } from "../api";
import ModalClose from "../components/ModalClose";
import RecordPage, { Panel } from "../components/RecordPage";
import Select from "../components/Select";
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
  /** What it was installed with, for the revert control to name. Empty on a
   *  code this pharmacy invented: there is no installed wording behind it,
   *  and offering to "put it back" would offer to restore nothing. */
  standard: string;
  /** Written here rather than inferred from an empty `standard`, because a
   *  shipped code whose wording happens to be blank is a different thing
   *  from one nobody shipped. */
  own?: boolean;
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
  /** WRITING A CODE OF ONE'S OWN, which this page could not do.
   *
   *  It could change what an installed code prints and put it back, and that
   *  was the whole of it — so a dispensary with its own shorthand, which is
   *  every dispensary, had no way to teach it. The server has always taken a
   *  code it has never heard of (`set_override` writes one and `sig.table`
   *  expands it); the book simply never listed one, and no button made one.
   *  Asked for as "CRUD buttons to add custom directions, that one can then
   *  summon whenrever they write their directions". */
  const [adding, setAdding] = useState(false);
  const [newCode, setNewCode] = useState("");
  const [newWords, setNewWords] = useState("");
  const [newGroup, setNewGroup] = useState("dispensary");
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

  /** Put a code of this pharmacy's own into the book.
   *
   *  The same endpoint a change to an installed code uses, because from the
   *  server's point of view they are the same act: an override at a scope.
   *  The difference is only that nothing was there before, which is why the
   *  dialog asks for the code itself and for the group it belongs in.
   */
  function create() {
    const code = newCode.trim();
    if (!code || !newWords.trim()) return;
    setSaving(true);
    api.put<{ says: string }>(
      `/api/dosage-abbreviations/mine/${encodeURIComponent(code)}`,
      { expansion: newWords.trim(), scope, category: newGroup })
      .then((r) => {
        toast.ok(r.says);
        setAdding(false);
        setNewCode(""); setNewWords("");
        load();
      })
      /* The server refuses a code with a space in it or trailing
         punctuation, because neither could ever be found in a typed
         direction. Its sentence says which and what to do, so it is shown
         rather than replaced with a general failure. */
      .catch((e) => toast.error(errorText(e, "That code was not added.")))
      .finally(() => setSaving(false));
  }

  /** Take a code of one's own out of the book altogether.
   *
   *  Deleting an override IS deleting the code where nothing was installed
   *  underneath it, which is why this says "Delete" on one of these and
   *  "Put back" on a changed standard code. Same call; different truth about
   *  what is left afterwards.
   */
  function forget(code: string, at: string) {
    api.delete<{ says: string }>(
      `/api/dosage-abbreviations/mine/${encodeURIComponent(code)}`
      + `?scope=${encodeURIComponent(at)}`)
      .then(() => { toast.ok(`${code} is gone from your book.`); load(); })
      .catch((e) => toast.error(errorText(e, "That code was not removed.")));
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
              { label: "My Codes" }]}
      eyebrow="Dispensing shorthand"
      title="My Codes"
      subtitle={data?.says}
      error={error}
      loading={!data}
      /* THE ONE CONTROL THIS PAGE DID NOT HAVE. Primary, at the head, where
         the thing a page is for belongs - not a ghost link under four
         hundred rows. */
      actions={
        <button type="button" className="btn primary"
                onClick={() => { setAdding(true); setScope("mine here"); }}>
          <Plus size={15} weight="bold" /> New code
        </button>
      }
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
          <TableSkeleton cols={3}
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
          {/* AND THE OTHER ANSWER, WHICH IS THE POINT OF THE SEARCH FAILING.
              Somebody looking for a code that is not here usually wants one,
              and this is the moment they know it. The code they typed is
              carried into the dialog. */}
          <button type="button" className="btn primary small"
                  onClick={() => {
                    setNewCode(filter.trim());
                    setNewWords("");
                    setScope("mine here");
                    setAdding(true);
                  }}>
            <Plus size={14} weight="bold" /> Make
            &ldquo;{filter.trim()}&rdquo; a code
          </button>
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
                      {/* A CODE THIS PHARMACY INVENTED IS DELETED, NOT HIDDEN.
                          Hiding an installed code leaves it in the list at the
                          top to be put back; there is nothing underneath one of
                          our own to come back to, so offering to hide it would
                          leave a dead row nobody can explain. Two different
                          acts, and the control says which. */}
                      {c.own ? (
                        <button type="button" className="linkish mc-drop"
                                title={`Delete ${c.code}. It was not installed `
                                       + `with the book, so there is nothing `
                                       + `underneath it to come back to.`}
                                aria-label={`Delete the code ${c.code}`}
                                onClick={() => forget(c.code, c.scope)}>
                          <Trash size={14} />
                        </button>
                      ) : (
                        <button type="button" className="linkish"
                                title={`Stop offering ${c.code} to me. `
                                       + `It goes to the list at the top of this `
                                       + `page, where it can be put back.`}
                                aria-label={`Stop offering ${c.code} to me`}
                                onClick={() => hide(c, true)}>
                          <Eye size={14} />
                        </button>
                      )}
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

      {/* WRITING A NEW ONE. Same dialog shape as changing one, because it is
          the same decision plus the code itself: what to type, what it
          prints, and who it applies to. */}
      {adding && (
        <div className="modal-backdrop" onClick={() => setAdding(false)}>
          <div className="modal modal-narrow" onClick={(e) => e.stopPropagation()}>
            <ModalClose onClose={() => setAdding(false)} />
            <h3>A code of your own</h3>
            <p className="muted">
              Type it in a direction and it prints the words below. Anything
              the book does not hold prints exactly as typed, so a code is
              only ever a shortcut.
            </p>

            <div className="field">
              <label htmlFor="mc-new-code">What you will type</label>
              {/* ONE WORD, and the field says so before the server has to.
                  A direction is read a word at a time, so a code with a
                  space in it could never be found. */}
              <input id="mc-new-code" value={newCode} autoFocus
                     className="mono"
                     maxLength={20}
                     onChange={(e) => setNewCode(
                       e.target.value.replace(/\s+/g, ""))}
                     placeholder="prn2" />
              <span className="muted small">
                One word, no spaces. Case does not matter.
              </span>
            </div>

            <div className="field">
              <label htmlFor="mc-new-words">What it should print</label>
              <input id="mc-new-words" value={newWords}
                     maxLength={200}
                     onChange={(e) => setNewWords(e.target.value)}
                     placeholder="when required, up to twice a day" />
              {newWords.trim() && (
                <span className="muted small mc-preview">
                  prints {newWords.trim().toUpperCase()}
                </span>
              )}
            </div>

            <div className="field">
              <label htmlFor="mc-new-group">Where it belongs</label>
              {/* The group decides where it sits in the picker somebody
                  summons while writing a direction, which is the only place
                  the grouping is actually read. */}
              <Select id="mc-new-group" value={newGroup}
                      onChange={setNewGroup} ariaLabel="Where it belongs"
                      options={Object.entries(GROUPS).map(([key, label]) => (
                        { value: key, label }))} />
            </div>

            <div className="field">
              <label>Who this applies to</label>
              {allowed.map((sc) => (
                <label key={sc.key} className="mc-scope">
                  <input type="radio" name="mc-new-scope" value={sc.key}
                         checked={scope === sc.key}
                         onChange={() => setScope(sc.key)} />
                  <span>
                    <b>{sc.label}</b>
                    <span className="muted"> {sc.hint}</span>
                  </span>
                </label>
              ))}
            </div>

            <div className="modal-actions">
              <button type="button" className="btn primary"
                      disabled={saving || !newCode.trim() || !newWords.trim()}
                      onClick={create}>
                {saving ? "Adding\u2026" : "Add this code"}
              </button>
              <button type="button" className="btn secondary"
                      onClick={() => setAdding(false)}>
                Cancel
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
