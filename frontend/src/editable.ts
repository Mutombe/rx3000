/** What may be changed where it is read, as the server describes it.
 *
 *  WHY THE BROWSER DOES NOT DECIDE
 *
 *  The gesture came first: double-click a value, change it, Enter. Each page
 *  that adopted it then had to answer the same four questions in its own code
 *  — what is this fact called, what control fits it, may this person change
 *  it, and where does the change go — and a permission answered in two places
 *  is one that disagrees with itself the first time either side changes.
 *
 *  So a screen says only which record and which field. Everything else comes
 *  from `GET /api/edit/{entity}`: the label, the control, the choices for a
 *  dropdown, and whether this particular person may change this particular
 *  fact. A pencil never appears over a value the server is going to refuse,
 *  which is the only honest way to offer an editor — the alternative looks
 *  available, takes the correction, and throws it away with a message about
 *  permissions.
 *
 *  ASKED ONCE PER KIND OF RECORD, NOT PER VALUE
 *
 *  A table of fifty products shows the same twenty-four facts fifty times. The
 *  answer is held against the entity name for the rest of the visit, and the
 *  promise itself is held rather than the result, so fifty cells mounting in
 *  the same tick share one request instead of starting fifty.
 */
import { useEffect, useState } from "react";
import { api } from "./api";
import type { Editable } from "./components/JitValue";

export interface Fact {
  field: string;
  label: string;
  kind: string;
  /** What the fact is for, where the name does not say. */
  note: string;
  max_length: number | null;
  options: { value: string; label: string; hint?: string }[] | null;
  /** Why this person may not change it. Empty when they may. */
  refuse: string;
}

export interface Facts {
  entity: string;
  noun: string;
  /** Keyed by field name, which is how every caller looks one up. */
  facts: Record<string, Fact>;
}

/** One corrected fact, named the way the server names it. */
export interface Change {
  /** "product", "patient", "supplier", "prescriber". */
  entity: string;
  id: number | string;
  field: string;
  /** The value as the control should receive it, which is not always the value
   *  as it is SHOWN: a date shows as "14 Mar 1984" and edits as "1984-03-14",
   *  a scheme shows as a name and edits as an id. */
  value?: string | number | null;
  /** Told what the server kept, so the screen can show it without refetching
   *  the record. `display` is the value in words — a scheme's name rather than
   *  its id. */
  onSaved?: (value: unknown, display: string) => void;
}

const held = new Map<string, Promise<Facts>>();

export function factsFor(entity: string): Promise<Facts> {
  const already = held.get(entity);
  if (already) return already;
  const asked = api
    .get<{ entity: string; noun: string; facts: Fact[] }>(`/api/edit/${entity}`)
    .then((answer) => ({
      entity: answer.entity,
      noun: answer.noun,
      facts: Object.fromEntries(answer.facts.map((f) => [f.field, f])),
    }))
    .catch((e) => {
      // Not cached as a failure. An older server has no such route and a
      // dropped connection is temporary; either way the next editable value
      // mounted may ask again, and until something answers nothing is
      // editable, which is how this behaved before any of it existed.
      held.delete(entity);
      throw e;
    });
  held.set(entity, asked);
  return asked;
}

/** Forget what the server said, for when a permission has just changed. */
export function forgetFacts(entity?: string) {
  if (entity) held.delete(entity);
  else held.clear();
}

export async function saveFact(change: Change, value: string) {
  return api.patch<{
    ok: boolean; changed: boolean; field: string;
    value: unknown; display: string; said: string;
  }>(`/api/edit/${change.entity}/${change.id}`,
     { field: change.field, value });
}

/** What may be changed on a kind of record, once the server has said.
 *
 *  Null until the answer lands, and null for good if it never does. A caller
 *  that cannot tell yet shows the value read-only, which is how every one of
 *  these screens behaved before any of this existed.
 */
export function useFacts(entity?: string): Facts | null {
  const [facts, setFacts] = useState<Facts | null>(null);

  useEffect(() => {
    if (!entity) return;
    let live = true;
    factsFor(entity)
      .then((f) => { if (live) setFacts(f); })
      .catch(() => { /* Said nowhere. Nothing is editable, which is safe. */ });
    return () => { live = false; };
  }, [entity]);

  return entity ? facts : null;
}

/** The `Editable` a change describes, once the server has said what it is.
 *
 *  Undefined until the answer lands, and undefined for good if the server does
 *  not offer that field. Both render the value exactly as it rendered before
 *  any of this existed: read-only, with no pencil and no gap where one would
 *  go. A fact that cannot be edited should look like a fact, not like a broken
 *  editor.
 */
export function useChange(change?: Change): Editable | undefined {
  const facts = useFacts(change?.entity);
  if (!change || !facts) return undefined;
  return asEditable(facts, change);
}

/** The same thing, for a caller that already holds the facts.
 *
 *  A table resolves them once for the whole list rather than once per cell:
 *  fifty rows times six columns is three hundred subscriptions to one answer,
 *  and the table also has to know, before it renders a cell, whether that cell
 *  is going to be editable at all. A cell that is not must stay the door it
 *  always was.
 */
export function asEditable(facts: Facts, change: Change): Editable | undefined {
  const fact = facts.facts[change.field];
  if (!fact) return undefined;

  return {
    label: fact.label,
    current: change.value === null || change.value === undefined
      ? "" : String(change.value),
    kind: fact.kind as Editable["kind"],
    options: fact.options ?? undefined,
    note: fact.note || undefined,
    refuse: fact.refuse || undefined,
    save: async (value: string) => {
      const kept = await saveFact(change, value);
      change.onSaved?.(kept.value, kept.display);
      // The server's own sentence, which names the record and says what the
      // value now is. Better than "Telephone number saved", which is true of
      // every save and says nothing about this one.
      return kept.said;
    },
  };
}
