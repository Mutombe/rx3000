/** Key map overlay.
 *
 *  Generated from the same bindings that are actually registered, so a shortcut
 *  cannot exist without appearing here, and cannot appear here without working.
 */
import { Hotkey, useKeyMap } from "../hooks/useHotkeys";
import ModalClose from "./ModalClose";
import InfoHint from "./InfoHint";

export function KeyCap({ combo }: { combo: string }) {
  return (
    <span className="keycap">
      {combo.split("+").map((part, i) => (
        <span key={i}>{i > 0 && <em>+</em>}{part}</span>
      ))}
    </span>
  );
}

/** The always-visible strip of primary actions along the bottom of a workflow. */
export function KeyBar({ keys }: { keys: Hotkey[] }) {
  // IN KEY ORDER, not in the order the screen happened to declare them. The
  // strip's whole value is that a key is always in the same place, and the
  // dispensary declares its eleven bound hotkeys first and the rest of the
  // flow after, which put F7, F10 and F11 on the far side of F12. Sorting
  // here means a screen can add a key wherever it reads best in its own
  // source and the strip still comes out F1 to F12.
  const strip = keys
    .filter((k) => /^F\d{1,2}$/i.test(k.combo))
    .sort((a, b) => Number(a.combo.slice(1)) - Number(b.combo.slice(1)));
  return (
    <div className="keybar">
      {strip.map((k) => (
        <button
          key={k.combo}
          className="keybar-item"
          onClick={k.run}
          disabled={k.disabled}
          // The full wording is still one hover away.
          title={k.label}
        >
          <KeyCap combo={k.combo} />
          <span className="keybar-label">{k.short ?? k.label}</span>
        </button>
      ))}
    </div>
  );
}

export default function KeyMap({ keys, open, onClose }: {
  keys: Hotkey[];
  open: boolean;
  onClose: () => void;
}) {
  const groups = useKeyMap(keys);
  if (!open) return null;
  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal keymap" onClick={(e) => e.stopPropagation()} style={{ maxWidth: 620 }}>
        <ModalClose onClose={onClose} />
        <h2>Keyboard shortcuts
          <InfoHint>
            Function keys work while you are typing, so your hands never leave
            the keyboard.
          </InfoHint>
        </h2>
        {groups.map((g) => (
          <div key={g.name} className="keymap-group">
            <h4>{g.name}</h4>
            {g.items.map((k) => (
              <div key={k.combo} className={`keymap-row${k.disabled ? " disabled" : ""}`}>
                <KeyCap combo={k.combo} />
                <span>{k.label}</span>
              </div>
            ))}
          </div>
        ))}
        <div className="modal-actions">
        </div>
      </div>
    </div>
  );
}
