/** Describing how a wholesaler wants an order file.
 *
 *  WHY THIS SCREEN IS THE CLAIM
 *
 *  The system this product competes with has one menu item per wholesaler —
 *  X-Procure, Orderwise, Order Direct, Order Dynamics and three more — and a
 *  function behind each. Seven took twenty years to accumulate, and the eighth
 *  is a release with a version number and a deployment.
 *
 *  Here the eighth is typed on this screen in a few minutes by whoever has the
 *  wholesaler's sample file in front of them. That is only true if somebody
 *  can actually do it, so this exists.
 *
 *  THE FILE IS SHOWN WHILE IT IS BEING DESCRIBED
 *
 *  Building a description blind, saving it, sending an order and finding out
 *  from the wholesaler's error report is the loop the whole feature exists to
 *  end — and a builder that only shows its work after saving would put that
 *  loop back, one step shorter. So every change redraws the file, against a
 *  sample carrying the three things a format gets wrong: a medicine with a
 *  comma in its name, a line with no catalogue number, and a supplier pack
 *  that makes their quantity differ from ours.
 *
 *  A COLUMN NAMES A FACT, AND THE LIST COMES FROM THE SERVER
 *
 *  `/facts` answers from the document itself, so a fact added there appears
 *  here without anybody remembering, and one removed stops being offered
 *  rather than becoming a blank column somebody has to explain.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { ArrowDown, ArrowUp, Plus, Trash, Warning } from "@phosphor-icons/react";

import { api, errorText } from "../api";
import BusyButton from "./BusyButton";
import Select from "./Select";
import { useToast } from "./Toast";
import InfoHint from "./InfoHint";

interface Field {
  source: string;
  heading: string;
  width: number;
  align: string;
  decimals: number | null;
  letter_case: string;
  when_missing: string;
  literal: string;
}

interface Format {
  id: number | null;
  handle: string;
  name: string;
  kind: string;
  direction: string;
  delimiter: string;
  quote: string;
  line_ending: string;
  encoding: string;
  has_header: boolean;
  filename: string;
  source: string;
  notes: string;
  editable: boolean;
  fields: Field[];
}

const BLANK_FIELD: Field = {
  source: "", heading: "", width: 0, align: "left", decimals: null,
  letter_case: "none", when_missing: "", literal: "",
};

function blank(): Format {
  return {
    id: null, handle: "", name: "", kind: "order", direction: "out",
    delimiter: ",", quote: '"', line_ending: "\r\n", encoding: "utf-8",
    has_header: true, filename: "{kind}-{number}.csv", source: "", notes: "",
    editable: true, fields: [{ ...BLANK_FIELD, source: "line.their_code" }],
  };
}

export default function WholesalerFormats() {
  const [formats, setFormats] = useState<Format[] | null>(null);
  const [draft, setDraft] = useState<Format | null>(null);
  const [facts, setFacts] = useState<{ key: string; says: string }[]>([]);
  const [written, setWritten] = useState<{ written: string; filename: string;
                                           note: string; unknown: string[] } | null>(null);
  const [busy, setBusy] = useState(false);
  const toast = useToast();
  const redraw = useRef(0);

  const load = useCallback(() => {
    api.get<{ formats: Format[] }>("/api/order-formats")
      .then((d) => setFormats(d.formats ?? []))
      .catch((e) => { setFormats([]); toast.error(errorText(e)); });
  }, [toast]);

  useEffect(() => {
    load();
    api.get<{ facts: { key: string; says: string }[] }>("/api/order-formats/facts")
      .then((d) => setFacts(d.facts ?? []))
      .catch(() => setFacts([]));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  /* THE FILE, REDRAWN AS IT IS DESCRIBED.
     Debounced, because this fires on every keystroke in a heading and the
     answer is cheap but not free. Two hundred milliseconds is below the point
     anybody notices and above the point every letter costs a request. */
  useEffect(() => {
    if (!draft) { setWritten(null); return; }
    window.clearTimeout(redraw.current);
    redraw.current = window.setTimeout(() => {
      api.post<{ written: string; filename: string; note: string;
                 unknown: string[] }>("/api/order-formats/preview", draft)
        .then(setWritten)
        .catch(() => setWritten(null));
    }, 200);
    return () => window.clearTimeout(redraw.current);
  }, [draft]);

  function change(patch: Partial<Format>) {
    setDraft((was) => (was ? { ...was, ...patch } : was));
  }

  function changeField(at: number, patch: Partial<Field>) {
    setDraft((was) => was && ({
      ...was,
      fields: was.fields.map((f, n) => (n === at ? { ...f, ...patch } : f)),
    }));
  }

  function move(at: number, by: number) {
    setDraft((was) => {
      if (!was) return was;
      const to = at + by;
      if (to < 0 || to >= was.fields.length) return was;
      const fields = [...was.fields];
      [fields[at], fields[to]] = [fields[to], fields[at]];
      return { ...was, fields };
    });
  }

  async function save() {
    if (!draft) return;
    setBusy(true);
    try {
      const said = draft.id
        ? await api.put<Format>(`/api/order-formats/${draft.id}`, draft)
        : await api.post<Format>("/api/order-formats", draft);
      toast.ok(`${said.name} is described.`);
      setDraft(null);
      load();
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  async function retire(format: Format) {
    try {
      const said = await api.delete<{ message: string }>(
        `/api/order-formats/${format.id}`);
      toast.ok(said.message);
      load();
    } catch (e) {
      toast.error(errorText(e));
    }
  }

  if (draft) {
    return (
      <div className="card wf-build">
        <h3>{draft.id ? `Editing ${draft.name}` : "A new wholesaler's file"}
          <InfoHint>
            Leave "between fields" empty for a fixed width file, and give
            every column a width instead. Leave "quote with" empty and nothing
            is quoted, which is what a fixed width or tab separated file
            wants.
          </InfoHint>
        </h3>

        <div className="wf-head">
          <label>Wholesaler
            <input value={draft.name} autoFocus
                   placeholder="X-Procure"
                   onChange={(e) => change({ name: e.target.value })} />
          </label>
          <label>Between fields
            <input value={draft.delimiter} className="wf-thin"
                   placeholder="," maxLength={4}
                   onChange={(e) => change({ delimiter: e.target.value })} />
          </label>
          <label>Quote with
            <input value={draft.quote} className="wf-thin" maxLength={2}
                   placeholder="none"
                   onChange={(e) => change({ quote: e.target.value })} />
          </label>
          <label>Called
            <input value={draft.filename}
                   onChange={(e) => change({ filename: e.target.value })} />
          </label>
          <label className="wf-check">
            <input type="checkbox" checked={draft.has_header}
                   onChange={(e) => change({ has_header: e.target.checked })} />
            A heading row
          </label>
        </div>

        <table className="dt wf-table">
          <thead>
            <tr>
              <th>Column holds</th><th>Heading</th><th className="num">Width</th>
              <th>Align</th><th className="num">Decimals</th><th>Case</th>
              <th>When missing</th><th />
            </tr>
          </thead>
          <tbody>
            {draft.fields.map((field, at) => (
              <tr key={at}>
                <td className="wf-source">
                  <Select
                    value={field.source}
                    onChange={(v) => changeField(at, { source: v })}
                    searchable
                    placeholder="Choose what it holds"
                    /* THE SHORT NAME ON THE TRIGGER, THE SENTENCE UNDER IT.
                       `FACTS` describes each one for somebody choosing — "Their
                       catalogue number, where we hold it" — which is the right
                       thing to read in a list and too long for the closed
                       control, where it came out as "Their catal…" on every
                       row. The first clause is the name; the rest explains. */
                    options={facts.map((f) => ({
                      value: f.key,
                      label: f.says.split(",")[0],
                      hint: f.says.includes(",")
                        ? f.says.slice(f.says.indexOf(",") + 1).trim()
                        : f.key,
                    }))} />
                </td>
                <td><input value={field.heading} placeholder="(its name)"
                           onChange={(e) => changeField(at, { heading: e.target.value })} /></td>
                <td className="num"><input type="number" min={0} className="wf-thin"
                           value={field.width || ""}
                           onChange={(e) => changeField(at, { width: Number(e.target.value) || 0 })} /></td>
                <td>
                  <Select value={field.align}
                          onChange={(v) => changeField(at, { align: v })}
                          options={[{ value: "left", label: "Left" },
                                    { value: "right", label: "Right" }]} />
                </td>
                <td className="num"><input type="number" min={0} max={6} className="wf-thin"
                           value={field.decimals ?? ""}
                           onChange={(e) => changeField(at, {
                             decimals: e.target.value === "" ? null : Number(e.target.value) })} /></td>
                <td>
                  <Select value={field.letter_case}
                          onChange={(v) => changeField(at, { letter_case: v })}
                          options={[{ value: "none", label: "As it is" },
                                    { value: "upper", label: "UPPER" },
                                    { value: "lower", label: "lower" }]} />
                </td>
                <td><input value={field.when_missing} placeholder="(blank)"
                           onChange={(e) => changeField(at, { when_missing: e.target.value })} /></td>
                <td className="actions">
                  <button className="icon-btn" aria-label="Move up"
                          onClick={() => move(at, -1)}><ArrowUp size={13} /></button>
                  <button className="icon-btn" aria-label="Move down"
                          onClick={() => move(at, 1)}><ArrowDown size={13} /></button>
                  <button className="icon-btn is-danger" aria-label="Remove"
                          onClick={() => change({
                            fields: draft.fields.filter((_f, n) => n !== at) })}>
                    <Trash size={13} />
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        <button className="btn ghost small"
                onClick={() => change({ fields: [...draft.fields, { ...BLANK_FIELD }] })}>
          <Plus size={13} weight="bold" /> Another column
        </button>

        {/* The file, as it is being described. */}
        {written && (
          <div className="wf-shows">
            <div className="of-said">
              <span><b>{written.filename}</b></span>
              <span className="muted">What it will write</span>
            </div>
            <pre className="of-preview">{written.written || "(nothing yet)"}</pre>
            <p className={written.unknown?.length ? "alert warn" : "muted small"}>
              {written.unknown?.length ? <Warning size={14} weight="fill" /> : null}
              {written.note}
            </p>
          </div>
        )}

        <label>Where this description came from
          <input value={draft.source}
                 placeholder="A sample of their file, or their documentation"
                 onChange={(e) => change({ source: e.target.value })} />
        </label>

        {/* LEFT, NOT RIGHT. `.modal-actions` pushes buttons to the right
            edge, which is where the assistant dock sits: in a modal that is
            fine because the dock is behind the backdrop, and on a panel in a
            page it is not. The save button was genuinely unclickable under
            it, which a headless run found by failing to click it. */}
        <div className="wf-actions">
          <button className="btn ghost" onClick={() => setDraft(null)}>
            Leave it
          </button>
          <BusyButton className="btn primary" busyLabel="Saving…"
                      disabled={busy || draft.name.trim().length < 2}
                      onClick={save}>
            Save this format
          </BusyButton>
        </div>
      </div>
    );
  }

  return (
    <div className="card">
      <h3>Wholesaler files
        <InfoHint>
          How each wholesaler wants an order written. Adding one is a few
          minutes with their sample file in front of you, not a new version of
          the software.
        </InfoHint>
      </h3>

      <table className="dt">
        <thead>
          <tr>
            <th>Wholesaler</th><th>Writes</th><th className="num">Columns</th>
            <th>Described from</th><th />
          </tr>
        </thead>
        <tbody>
          {(formats ?? []).map((f) => (
            <tr key={f.handle}>
              <td>{f.name}</td>
              <td className="muted small">
                {f.kind} {f.direction === "in" ? "read in" : "written out"}
                {f.delimiter ? "" : ", fixed width"}
              </td>
              <td className="num">{f.fields.length}</td>
              {/* NOT A DASH. A format whose description nobody can
                  account for is one nobody should send a real order
                  through, and a dash says that as decoration. */}
              <td className="muted small">
                {f.source || (f.editable ? "Nobody said" : "Built in")}
              </td>
              <td className="actions">
                {f.editable ? (
                  <>
                    <button className="btn ghost small"
                            onClick={() => setDraft({ ...f })}>Edit</button>
                    <button className="btn ghost small"
                            onClick={() => void retire(f)}>Retire</button>
                  </>
                ) : (
                  <span className="muted small">Built in</span>
                )}
              </td>
            </tr>
          ))}
          {formats && formats.length === 0 && (
            <tr><td colSpan={5} className="muted pad">
              No wholesaler file is described yet.
            </td></tr>
          )}
        </tbody>
      </table>

      <button className="btn primary" onClick={() => setDraft(blank())}>
        <Plus size={14} weight="bold" /> Describe a wholesaler's file
      </button>
    </div>
  );
}
