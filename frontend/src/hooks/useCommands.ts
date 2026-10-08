/** Register a screen's commands for as long as it is on screen.
 *
 *  One call does three things, which is the point: the commands become
 *  searchable in the palette, listed in the key map, and bound to their keys.
 *  A screen that calls this cannot end up with a key that works and no entry
 *  in the key map, or an entry that does nothing, because both come from the
 *  same array.
 *
 *  The keys themselves are still bound by `useHotkeys`, which already knows the
 *  rules that keep a shortcut from becoming a hazard — function keys fire while
 *  typing because that is where a pharmacist's hands are, bare letters do not,
 *  a spent Escape is left alone. Those rules live in one place and this is not
 *  a second copy of them.
 */
import { useEffect, useMemo, useRef } from "react";

import { Command, available, register } from "../commands";
import { Hotkey, useHotkeys } from "./useHotkeys";

export function useCommands(commands: Command[], enabled = true) {
  // WHY THE REGISTRY HOLDS A WRAPPER AND NOT THE COMMAND ITSELF.
  //
  // `run` is a closure over this render's state. Registering it directly means
  // the registry holds whichever render happened to be current when the
  // registration effect last ran, and the palette then acts on a script that
  // has moved on — adding a line to a patient who has since been replaced.
  // The effect cannot re-run on every render either, or the registry churns
  // sixty times a second.
  //
  // So the registry holds a stable wrapper that reads through this ref, and
  // the ref is refreshed on every render. The registration is re-done only
  // when the shape changes.
  const latest = useRef(commands);
  latest.current = commands;

  // The shape: which commands exist and what key each wants. Deliberately not
  // availability — a command going from runnable to not must not re-register
  // the lot, and `available` is read through the ref at the moment it matters.
  const shape = commands.map((c) => `${c.id}|${c.keys ?? ""}|${c.title}`).join(";");

  useEffect(() => {
    if (!enabled) return undefined;
    const live = (id: string) => latest.current.find((c) => c.id === id);
    const wrapped: Command[] = latest.current.map((c) => ({
      ...c,
      run: () => live(c.id)?.run(),
      when: () => {
        const now = live(c.id);
        if (!now) return false;
        return now.when ? now.when() : true;
      },
    }));
    return register(wrapped);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [shape, enabled]);

  // The ones that asked for a key. A command without one is reached through
  // the palette, which is the ordinary way in and has no budget.
  const bindings: Hotkey[] = useMemo(
    () => commands
      .filter((c) => c.keys)
      .map((c) => ({
        combo: c.keys as string,
        label: c.title,
        short: c.short,
        group: c.group,
        disabled: !available(c),
        run: c.run,
      })),
    // Rebound when the shape or any availability changes, which is what
    // `useHotkeys` already keys its own effect on.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [shape, commands.map((c) => (available(c) ? 1 : 0)).join("")],
  );

  useHotkeys(bindings, enabled);

  return bindings;
}
