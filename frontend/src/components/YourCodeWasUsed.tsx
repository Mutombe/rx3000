/* WHERE YOUR OWN CODE HAS BEEN USED.
 *
 *  The only answer there is to a watched code, and the cost it answers is
 *  worth stating plainly: four digits typed at a counter can be read over a
 *  shoulder, and once they have been, nothing the server can check will tell
 *  a real entry from a stolen one. The trail becomes CONFIDENTLY wrong about
 *  who did something rather than merely silent, which is worse - a record
 *  that names the wrong person is believed.
 *
 *  Exactly one person can tell the difference, instantly, from a time and a
 *  machine. This shows it to them and to nobody else.
 *
 *  SHOWN WHEN SOMEBODY NAMES THEMSELVES, which is the moment they are known
 *  to be standing there and the moment the question is live. On a till where
 *  nobody has named anybody, it answers about the signed-in person, which is
 *  the same question with the same person.
 *
 *  Dismissible, and the dismissal is a mark rather than a delete: the record
 *  stands and the screen stops offering what has already been read. A notice
 *  that cannot be put down is one people learn to look past, and this one is
 *  only worth anything if it is read the second time.
 */
import { useEffect, useState } from "react";
import { Warning } from "@phosphor-icons/react";
import { api, fmtDateTime, watchActing } from "../api";
import { useSession } from "../session";

interface Use {
  at: string;
  what: string;
  where: string;
  amount: number | null;
  refused: boolean;
  why?: string;
}

interface Answer {
  events: Use[];
  since: string | null;
  says: string;
  refused: number;
}

export default function YourCodeWasUsed() {
  const { me } = useSession();
  const [said, setSaid] = useState<Answer | null>(null);
  const [away, setAway] = useState(false);

  /* Re-asked whenever the named person changes, because the answer is about
     THEM: a cashier taking the till over should see her own, not the
     history of whoever handed it to her. `watchActing` fires on every
     confirmation and on every drop. */
  useEffect(() => {
    if (!me) return;
    let live = true;
    function ask() {
      api.get<Answer>("/api/auth/my-code")
        .then((r) => {
          if (!live) return;
          setSaid(r.events.length ? r : null);
          setAway(false);
        })
        /* A read that fails leaves this silent. It is a notice, not a
           control: a red box saying the notice could not load would be a
           fault report about a reassurance, which is worse than nothing on
           a screen somebody is working at. */
        .catch(() => { if (live) setSaid(null); });
    }
    ask();
    const stop = watchActing(ask);
    return () => { live = false; stop(); };
  }, [me]);

  async function seen() {
    setAway(true);
    /* Marked on the server, not in this tab. The point of the mark is that
       the same person at the same counter tomorrow is not shown what they
       read today, and a tab remembers neither. */
    try { await api.post("/api/auth/my-code/seen", {}); } catch { /* the
      notice is already down; failing to record that is not worth a message
      over a counter. */ }
  }

  if (!said || away) return null;

  return (
    <div className={`code-used${said.refused ? " code-used-refused" : ""}`}
         role="status">
      <div className="code-used-head">
        <Warning size={18} weight="bold" aria-hidden />
        <b>Your code has been used.</b>
        <button type="button" className="btn ghost small"
                onClick={seen}>I have read this</button>
      </div>
      <p className="code-used-says">{said.says}</p>
      <ul className="code-used-list">
        {said.events.map((u, i) => (
          <li key={i} className={u.refused ? "code-used-bad" : undefined}>
            <span className="code-used-when">{fmtDateTime(u.at)}</span>
            <span className="code-used-what">
              {u.what}
              {u.amount != null && <> ({u.amount.toFixed(2)})</>}
            </span>
            {/* Omitted rather than filled with a phrase. A refused attempt
                is recorded before any route runs, so no machine is attached
                to it, and the useful fact in that row is the refusal. */}
            {u.where && <span className="code-used-where">at {u.where}</span>}
            {u.refused && (
              <span className="code-used-flag">
                refused{u.why ? `: ${u.why}` : ""}
              </span>
            )}
          </li>
        ))}
      </ul>
      <p data-said className="code-used-foot">
        If you did not do one of these, say so now. Your code can be changed
        on the same screen you set it.
      </p>
    </div>
  );
}
