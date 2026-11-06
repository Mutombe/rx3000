/** The settings screen: what each figure does, and what it is currently set to.
 *
 *  Built from the server's declaration rather than hand-written, so a setting
 *  added in the backend appears here without anybody remembering to add it. A
 *  hand-built settings form drifts from the settings that exist, and the fields
 *  that go missing are the ones added last, which are the ones nobody has
 *  reviewed.
 *
 *  Each row leads with the effect rather than the label. "Minimum lay-by
 *  deposit: 20%" tells somebody nothing about what happens if they set it to
 *  zero, and the person most likely to set it to zero is the one who has just
 *  lost an argument at the counter.
 */
import { useCallback, useEffect, useState } from "react";
import { api, errorText } from "../api";
import { useStepUp, CANCELLED } from "./StepUp";
import { Block } from "./Skeleton";
import { useToast } from "./Toast";
import Select from "./Select";
import InfoHint from "./InfoHint";
import { Check } from "@phosphor-icons/react";

interface Row {
  key: string; label: string; kind: string; unit: string; effect: string;
  value: string | number | boolean; default: string | number | boolean;
  is_set: boolean;
}
/** A setting this screen knows about but does not edit, because the choice
 *  only makes sense beside something else. Named so nobody has to wonder
 *  whether it is live: the warning below says stray keys are "being
 *  ignored", and these are not. */
interface Elsewhere { key: string; where: string; value: string }

/** How many setting rows to hold open while the declaration is fetched. Six is
 *  roughly the shortest group, so the list grows downward rather than shrinking
 *  under the reader. */
const GHOST_SETTINGS = [0, 1, 2, 3, 4, 5];

interface Payload {
  groups: Record<string, Row[]>;
  unrecognised: string[];
  set_elsewhere?: Elsewhere[];
}

export default function GlobalSettings() {
  const toast = useToast();
  const [data, setData] = useState<Payload | null>(null);
  const [draft, setDraft] = useState<Record<string, string>>({});
  const { guarded, prompt } = useStepUp();
  const [busy, setBusy] = useState("");

  const load = useCallback(() => {
    api.get<Payload>("/api/settings")
      .then((p) => { setData(p); setDraft({}); })
      .catch((e) => toast.error(errorText(e, "Settings could not be loaded.")));
  }, [toast]);

  useEffect(load, [load]);

  async function save(key: string) {
    const value = draft[key];
    if (value === undefined) return;
    setBusy(key);
    try {
      // `guarded` deals with the password entirely: it tries the save, and only
      // if the server answers 428 does it raise the prompt and retry with the
      // token. The alternative — this screen deciding for itself when authority
      // is needed — duplicates a rule the server already owns, and drifts from
      // it the moment the rule changes.
      //
      // PUT, because the endpoint is a PUT. A POST here returned 405 and the
      // screen reported it as a failed save.
      const res = await guarded(
        "settings.global",
        (token) => api.put<{ message: string }>(
          `/api/settings/${key}`, { value }, token,
        ),
        key,
      );
      if (res === CANCELLED) return;  // still on the old value; say nothing
      toast.ok(res.message);
      load();
    } catch (e: any) {
      toast.error(errorText(e, "That setting could not be saved."));
    } finally {
      setBusy("");
    }
  }

  function render(row: Row) {
    const current = draft[row.key] ?? String(row.value);
    const dirty = draft[row.key] !== undefined && draft[row.key] !== String(row.value);

    return (
      <div key={row.key} className="gs-row">
        <div className="gs-main">
          <label className="gs-label" htmlFor={row.key}>
            {row.label}
            {/* THE EFFECT IS BEHIND THE MARK, NOT UNDER THE LABEL.
                This screen declares thirty settings in seven groups, and every
                one of them carried its paragraph on the screen at all times:
                903 words, measured, with the longest at 102 and five of them
                over forty. That is a page and a half of standing prose between
                somebody and the four figures they came to change, and the one
                sentence that matters to them is buried in the middle of it
                rather than standing out.
                The cost is real and is taken deliberately: the words were
                written so that nobody sets a deposit to zero without reading
                what happens, and behind a mark they can be skipped. They are
                one press away on the row itself, which is where somebody about
                to change a figure is already looking. */}
            {/* A value somebody chose reads differently from one that merely
                matches the default. That is the difference between reviewed
                and never looked at. */}
            {!row.is_set && <span className="gs-flag">not set</span>}
            <InfoHint label={`What ${row.label} does`}>{row.effect}</InfoHint>
          </label>
        </div>

        <div className="gs-control">
          {row.kind === "bool" ? (
            <Select
              value={String(current === "true" || current === "1" ? "true" : "false")}
              onChange={(__value) => setDraft((d) => ({ ...d, [row.key]: __value }))}
              options={[{ value: "true", label: "Yes" }, { value: "false", label: "No" }]} id={row.key}
            />
          ) : (
            <div className="gs-input">
              <input
                id={row.key}
                type={row.kind === "text" ? "text" : "number"}
                step={row.kind === "money" ? "0.01" : "1"}
                value={current}
                onChange={(e) => setDraft((d) => ({ ...d, [row.key]: e.target.value }))}
                onKeyDown={(e) => { if (e.key === "Enter") save(row.key); }}
              />
              {row.unit && <span className="gs-unit">{row.unit}</span>}
            </div>
          )}
          <button
            className="btn secondary small"
            disabled={!dirty || busy === row.key}
            onClick={() => save(row.key)}
          >
            {busy === row.key ? "Saving…" : "Save"}
          </button>
        </div>
      </div>
    );
  }

  return (
    <>
      {prompt}

      {/* SCOPED LOADING.
          A grey two-column table used to stand in for the whole screen, which
          resembled nothing that came after it: settings are rows of a label
          and a control, not cells. So the shape of a setting
          is drawn instead, with its box and its Save button already there at the
          size they will be, and only the words a server declares are ghosted.

          The two warnings above stay out of it. "Nothing is unrecognised" and
          "we have not asked yet" are different states, and a screen that has not
          been answered must not reassure anybody. */}
      {!data && (
        <div className="card" aria-busy="true">
          <h3><Block w="12ch" h="1em" className="sk-val" /></h3>
          <div className="gs-list">
            {GHOST_SETTINGS.map((i) => (
              <div key={i} className="gs-row">
                <div className="gs-main">
                  <span className="gs-label"><Block w="20ch" h="1em" className="sk-val" /></span>
                </div>
                <div className="gs-control">
                  <div className="gs-input">
                    <input disabled aria-label="A setting still being read" />
                  </div>
                  <button className="btn secondary small" disabled><Check size={14} weight="bold" /> Save</button>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {data && data.unrecognised.length > 0 && (
        // Surfaced, not hidden. A stray key is almost always a typo that has
        // been quietly doing nothing since somebody set it.
        <p className="st-note is-bad">
          {data.unrecognised.length} stored setting(s) are not recognised by this
          version and are being ignored: {data.unrecognised.join(", ")}.
        </p>
      )}

      {data && (data.set_elsewhere?.length ?? 0) > 0 && (
        // Live, and set on a better screen. Said plainly, because the
        // warning above it is about keys that do nothing, and somebody who
        // confuses the two deletes a setting a nightly job depends on.
        <p className="st-note">
          {data.set_elsewhere!.length} setting(s) are in force but changed
          elsewhere:{" "}
          {data.set_elsewhere!.map((e, i) => (
            <span key={e.key}>
              {i > 0 && "; "}
              <b>{e.key}</b> is <b>{e.value || "Not set"}</b>, on {e.where}
            </span>
          ))}
          .
        </p>
      )}

      {Object.entries(data?.groups ?? {}).map(([group, rows]) => (
        <div className="card" key={group}>
          <h3>{group}</h3>
          <div className="gs-list">{rows.map(render)}</div>
        </div>
      ))}
    </>
  );
}
