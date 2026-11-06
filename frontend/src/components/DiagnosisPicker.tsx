/** ICD-10 picker.
 *
 *  A claim line without a diagnosis is rejected by the scheme, so this is not
 *  optional metadata — it sits on the script line itself.   Type a code or a
 *  description; the list is server-side because the full ICD-10 release is far
 *  too large to ship to the browser.
 *
 *  Two things were missing, and the endpoints written to supply them had never
 *  been called.
 *
 *  **The local table is a subset, not the release.** Searching for a code it
 *  does not hold used to end at "No matching diagnosis", which is a dead end in
 *  the one field a claim cannot go out without. The server distinguishes "we
 *  hold no description for this" from "this is not a real code" — the first is
 *  perfectly claimable, so a well-formed code in a real chapter is now offered
 *  with the caveat rather than refused.
 *
 *  **Nobody remembers codes.** Browsing by body system is what makes this a
 *  reference instead of a field you have to guess at, and the chapter list was
 *  published for exactly that.
 */
import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { DiagnosisCode } from "../types";
import Select from "./Select";

interface Chapter { range: string; title: string }

/** What the server can say about a code it was handed. */
interface Verdict {
  valid_structure: boolean; chapter: string | null; acceptable: boolean;
  in_local_table: boolean; description: string; note: string;
}

/** The ICD-10 chapters, fetched once for the whole session and shared.
 *  Same shape as `SigInput`'s dosage book, for the same reason. */
let chapters: Promise<Chapter[]> | null = null;
function chapterBook(): Promise<Chapter[]> {
  if (!chapters) {
    chapters = api.get<Chapter[]>("/api/claiming/diagnoses/chapters")
      .catch(() => [] as Chapter[]);
  }
  return chapters;
}

export default function DiagnosisPicker({ value, onChange, autoFocus }: {
  value: string;
  onChange: (code: string) => void;
  autoFocus?: boolean;
}) {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<DiagnosisCode[]>([]);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const [chosen, setChosen] = useState<DiagnosisCode | null>(null);
  const [chapters, setChapters] = useState<Chapter[]>([]);
  const [chapter, setChapter] = useState("");
  const [verdict, setVerdict] = useState<Verdict | null>(null);
  const [askFailed, setAskFailed] = useState(false);
  const boxRef = useRef<HTMLDivElement>(null);

  // Resolve an existing code to its description so the line reads properly.
  useEffect(() => {
    if (!value) { setChosen(null); return; }
    if (chosen?.code === value) return;
    api.get<DiagnosisCode>(`/api/claiming/diagnoses/${encodeURIComponent(value)}`)
      .then(setChosen).catch(() => setChosen(null));
  }, [value]);

  // Once per session, not once per mount. The comment below used to say
  // "fetched once and kept" and the effect fetched it again every time a
  // picker appeared — which is every line on every script. The chapter list
  // is the ICD-10 headings; they change when the WHO says so.
  // No catch: an unhandled rejection, and the body-system select silently
  // absent for somebody who does not already know the code.
  useEffect(() => { chapterBook().then(setChapters).catch(() => setChapters([])); }, []);

  useEffect(() => {
    if (query.trim().length < 2) {
      setResults([]); setVerdict(null); setAskFailed(false);
      return;
    }
    const t = setTimeout(() => {
      const q = new URLSearchParams({ q: query.trim() });
      if (chapter) q.set("chapter", chapter);
      api.get<DiagnosisCode[]>(`/api/claiming/diagnoses?${q}`)
        .then((r) => {
          setResults(r); setActive(0); setAskFailed(false);
          // Nothing found locally is not the same as nothing valid. Ask what
          // the code actually is before telling somebody they cannot use it.
          if (r.length === 0) {
            api.get<Verdict>(
              `/api/claiming/diagnoses/validate?code=${encodeURIComponent(query.trim())}`)
              .then((v) => { setVerdict(v); setAskFailed(false); })
              .catch(() => { setVerdict(null); setAskFailed(true); });
          } else {
            setVerdict(null);
          }
        })
        // "No matching diagnosis" is what stops somebody coding a claim. Said
        // off a failed lookup it condemns a code that may be perfectly valid,
        // and the line goes out uncoded or coded wrongly.
        .catch(() => { setResults([]); setAskFailed(true); });
    }, 180);
    return () => clearTimeout(t);
  }, [query, chapter]);

  useEffect(() => {
    function onPointer(e: MouseEvent) {
      if (!boxRef.current?.contains(e.target as Node)) setOpen(false);
    }
    document.addEventListener("mousedown", onPointer);
    return () => document.removeEventListener("mousedown", onPointer);
  }, []);

  function pick(code: DiagnosisCode) {
    onChange(code.code);
    setChosen(code);
    setQuery("");
    setOpen(false);
  }

  function onKeyDown(e: React.KeyboardEvent) {
    if (!open || results.length === 0) return;
    if (e.key === "ArrowDown") { e.preventDefault(); setActive((i) => Math.min(i + 1, results.length - 1)); }
    if (e.key === "ArrowUp") { e.preventDefault(); setActive((i) => Math.max(i - 1, 0)); }
    if (e.key === "Enter") { e.preventDefault(); pick(results[active]); }
    if (e.key === "Escape") { e.preventDefault(); setOpen(false); }
  }

  return (
    <div className="dx-picker" ref={boxRef}>
      {chosen ? (
        <div className="dx-chosen">
          <span className="mono dx-code">{chosen.code}</span>
          <span className="dx-desc" title={chosen.description}>{chosen.description}</span>
          <button type="button" className="ghost small" onClick={() => { onChange(""); setChosen(null); }}>
            Change
          </button>
        </div>
      ) : (
        <>
          <input
            autoFocus={autoFocus}
            value={query}
            placeholder="ICD-10 code or diagnosis…"
            onChange={(e) => { setQuery(e.target.value); setOpen(true); }}
            onFocus={() => setOpen(true)}
            onKeyDown={onKeyDown}
          />
          {open && results.length > 0 && (
            <div className="dx-list">
              {results.map((r, i) => (
                <div
                  key={r.code}
                  className={`dx-option${i === active ? " active" : ""}`}
                  onMouseEnter={() => setActive(i)}
                  onClick={() => pick(r)}
                >
                  <span className="mono dx-code">{r.code}</span>
                  <span className="dx-desc">{r.description}</span>
                </div>
              ))}
            </div>
          )}
          {open && query.trim().length >= 2 && results.length === 0 && (
            <div className="dx-list">
              {verdict?.acceptable ? (
                <div
                  className="dx-option"
                  onClick={() => {
                    onChange(query.trim().toUpperCase());
                    setChosen({
                      code: query.trim().toUpperCase(),
                      description: verdict.description
                        || "No description held locally",
                    } as DiagnosisCode);
                    setQuery("");
                    setOpen(false);
                  }}
                >
                  <span className="mono dx-code">{query.trim().toUpperCase()}</span>
                  <span className="dx-desc">
                    Use it anyway. Well formed and in a real chapter
                    <div className="muted small">{verdict.note}</div>
                  </span>
                </div>
              ) : (
                <div className="dx-empty">
                  {verdict && !verdict.valid_structure
                    ? "That is not the shape of an ICD-10 code."
                    : verdict && !verdict.chapter
                      ? "That code sits in no ICD-10 chapter."
                      : askFailed
                        ? "That could not be checked against the code book. "
                          + "This is not a verdict on the code."
                        : "No matching diagnosis"}
                </div>
              )}
            </div>
          )}

          {/* Browsing by body system, which is how somebody who does not
              already know the code finds one. */}
          {open && chapters.length > 0 && (
            <div className="dx-chapter">
              <Select value={chapter} onChange={setChapter} searchable
                      placeholder="Any body system"
                      ariaLabel="Narrow the list to one body system"
                      options={[
                        { value: "", label: "Any body system" },
                        ...chapters.map((c) => ({
                          value: c.range, label: c.title, hint: c.range })),
                      ]} />
            </div>
          )}
        </>
      )}
    </div>
  );
}
