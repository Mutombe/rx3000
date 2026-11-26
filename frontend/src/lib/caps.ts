/**
 * Names are typed in capitals, as they are typed.
 *
 * WHAT THIS IS, AND WHAT IT IS NOT.
 *
 * The server stores product, patient, prescriber and medical aid names in
 * capitals whatever path they arrive by - see `app/caps.py`, which does it
 * on the session's flush so an imported spreadsheet obeys the same rule as
 * a form. THAT is what makes it true.
 *
 * This is the courtesy half: the field shows capitals while you type, so
 * nobody types a name in title case, saves it, and comes back to find the
 * software "changed" it. It is a mirror of the rule, never the rule.
 *
 * WHY A LISTENER RATHER THAN A COMPONENT. A `<CapsInput>` only helps the
 * screens somebody remembers to convert, and names are typed on the
 * dispensary console, the patient modal, six stock screens, the supplier
 * and company screens and the quotation builder. One listener in the
 * capture phase catches every field marked `data-caps`, including ones
 * written after this, and costs one attribute per field.
 *
 * WHY NOT `text-transform: uppercase`. Because it is a lie: the box shows
 * capitals and the form submits whatever was typed. The two then disagree
 * on any screen that echoes the value back before saving.
 */

/** The native setter, so React is told the value really changed. */
function setValue(el: HTMLInputElement | HTMLTextAreaElement, value: string) {
  const proto =
    el instanceof HTMLTextAreaElement
      ? HTMLTextAreaElement.prototype
      : HTMLInputElement.prototype;
  const setter = Object.getOwnPropertyDescriptor(proto, "value")?.set;
  // React installs its own value tracker on the node and skips the change
  // event when it thinks nothing moved. Going through the prototype's setter
  // is what tells it otherwise; assigning `el.value` directly is silently
  // swallowed and the field reverts on the next render.
  if (setter) setter.call(el, value);
  else el.value = value;
}

function handle(event: Event) {
  const el = event.target as HTMLInputElement | HTMLTextAreaElement | null;
  if (!el || !("value" in el)) return;
  if (!el.matches?.("[data-caps]")) return;
  if (el instanceof HTMLInputElement) {
    // A password or a number field has no capitals to speak of, and an
    // email's local part is case-sensitive by the standard.
    const kind = (el.type || "text").toLowerCase();
    if (kind !== "text" && kind !== "search") return;
  }

  const was = el.value;
  const now = was.toUpperCase();
  if (now === was) return;

  // KEEP THE CARET WHERE IT WAS. Uppercasing is the same length, so the
  // position is simply restored - but it has to be restored, because
  // writing `value` sends the caret to the end and typing a name in the
  // middle of a field becomes impossible.
  const start = el.selectionStart;
  const end = el.selectionEnd;
  setValue(el, now);
  if (start !== null && end !== null) {
    try {
      el.setSelectionRange(start, end);
    } catch {
      // Some input types refuse a selection range. The value is right,
      // which is the part that matters.
    }
  }
  // DELIBERATELY NO RE-DISPATCH. This runs in the capture phase, so the
  // field already holds capitals by the time the event reaches React's own
  // handler, and going through the prototype setter above defeats React's
  // value tracker so that handler still fires. Dispatching a second `input`
  // here would simply run every onChange twice.
}

let installed = false;

/** Called once, from the app shell. */
export function watchForNames() {
  if (installed || typeof document === "undefined") return;
  installed = true;
  // Capture, so the field is already in capitals by the time React's own
  // onChange runs and puts the value into state.
  document.addEventListener("input", handle, true);
}

/** Spread onto a field whose value is a name: `<input {...caps} />`. */
export const caps = { "data-caps": true } as const;
