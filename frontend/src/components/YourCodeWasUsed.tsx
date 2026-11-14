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
 *  ONE LINE UNTIL IT IS ASKED FOR.
 *
 *  This was a block: a heading, a sentence, a list of every event and a
 *  closing paragraph, sitting at the top of a working screen. On a notice
 *  that fires as rarely as this one should, that was defensible. It was not
 *  what the product was doing - see the server, which was reporting ordinary
 *  signed-in work as code use on every row it had - so staff met a paragraph
 *  of alarm several times a day and learned the shape of it.
 *
 *  So: one line with a count, and the detail behind a disclosure. The whole
 *  record is on the activity log, which is where somebody actually
 *  investigating should be, and the line says so rather than reproducing it.
 *
 *  AND IT GOES AWAY BY ITSELF, WITHOUT MARKING ITSELF READ.
 *
 *  Those are two different acts and only one of them is the operator's. A
 *  notice that holds the top of the screen until it is clicked gets clicked
 *  to make it go away, which is the same as not reading it. A notice that
 *  marks itself read on a timer is worse: the record quietly moves past
 *  something nobody saw. So the bar retires after a while and comes BACK
 *  next time, every time, until somebody actually says they have read it.
 *  Opening the detail stops the clock - that is somebody reading.
 */
import { useEffect, useRef, useState } from "react";
import { CaretDown, Warning } from "@phosphor-icons/react";
import { Link } from "react-router-dom";
import { api, fmtDateTime, watchActing } from "../api";
import { useSession } from "../session";

/** How long the bar holds the screen before retiring itself.
 *
 *  Long enough to be read twice at a counter somebody is working at, short
 *  enough not to become furniture. It is not a dismissal: see the header. */
const RETIRES_AFTER = 25_000;

interface Use {
  at: string;
  what: string;
  where: string;
  amount: number | null;
  refused: boolean;
  why?: string;
  /** "confirmed" - a code was entered. "named" - a name taken on trust while
   *  the line was down, which is not a code use and must not be called one. */
  basis?: string;
  audit_id?: number | null;
}

interface Answer {
  events: Use[];
  since: string | null;
  says: string;
  refused: number;
  on_trust?: number;
}

export default function YourCodeWasUsed() {
  const { me } = useSession();
  const [said, setSaid] = useState<Answer | null>(null);
  const [away, setAway] = useState(false);
  const [open, setOpen] = useState(false);
  const [retired, setRetired] = useState(false);
  const opened = useRef(false);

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
          setOpen(false);
          setRetired(false);
          opened.current = false;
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

  /* The clock. Stopped the moment somebody opens the detail, because that is
     a person reading rather than a person being talked at. */
  useEffect(() => {
    if (!said || away || retired || open) return;
    const t = window.setTimeout(() => {
      if (!opened.current) setRetired(true);
    }, RETIRES_AFTER);
    return () => window.clearTimeout(t);
  }, [said, away, retired, open]);

  async function seen() {
    setAway(true);
    /* Marked on the server, not in this tab. The point of the mark is that
       the same person at the same counter tomorrow is not shown what they
       read today, and a tab remembers neither. */
    try { await api.post("/api/auth/my-code/seen", {}); } catch { /* the
      notice is already down; failing to record that is not worth a message
      over a counter. */ }
  }

  if (!said || away || retired) return null;

  const n = said.events.length;
  /* WORDED FOR WHAT IT WAS. A name taken on trust while the line was down is
     not somebody using a code, and telling staff it was sends them to change
     a code nobody has touched. */
  const allOnTrust = (said.on_trust ?? 0) === n && n > 0;
  const headline = said.refused
    ? `${said.refused} refused attempt${said.refused === 1 ? "" : "s"} on your code`
    : allOnTrust
      ? `${n} thing${n === 1 ? "" : "s"} done in your name while offline`
      : `Your code was used ${n} time${n === 1 ? "" : "s"}`;

  return (
    <div className={`code-used${said.refused ? " code-used-refused" : ""}`
                    + (open ? " is-open" : "")}
         role="status">
      <div className="code-used-bar">
        <Warning size={15} weight="bold" aria-hidden />
        <button type="button" className="code-used-toggle"
                aria-expanded={open}
                onClick={() => { opened.current = true; setOpen((o) => !o); }}>
          <b>{headline}</b>
          <span className="code-used-when">
            {fmtDateTime(said.events[0].at)}
          </span>
          <CaretDown size={13} weight="bold" className="code-used-caret"
                     aria-hidden />
        </button>
        <button type="button" className="btn ghost small"
                onClick={seen}>I have read this</button>
      </div>

      {open && (
        <div className="code-used-detail">
          <p className="code-used-says">{said.says}</p>
          <ul className="code-used-list">
            {said.events.map((u, i) => (
              <li key={i} className={u.refused ? "code-used-bad" : undefined}>
                <span className="code-used-when">{fmtDateTime(u.at)}</span>
                {/* THE WHOLE RECORD IS ONE CLICK AWAY, rather than copied
                    into here. A refused attempt has no audit row behind it -
                    it is recorded before any route runs - so that one is
                    words, not a link, and does not pretend to lead anywhere. */}
                {u.audit_id ? (
                  <Link className="code-used-what" to={`/audit/${u.audit_id}`}>
                    {u.what}
                    {u.amount != null && <> ({u.amount.toFixed(2)})</>}
                  </Link>
                ) : (
                  <span className="code-used-what">
                    {u.what}
                    {u.amount != null && <> ({u.amount.toFixed(2)})</>}
                  </span>
                )}
                {/* Omitted rather than filled with a phrase. A refused attempt
                    is recorded before any route runs, so no machine is attached
                    to it, and the useful fact in that row is the refusal. */}
                {u.where && <span className="code-used-where">at {u.where}</span>}
                {u.basis === "named" && (
                  <span className="code-used-flag">
                    no code checked, the line was down
                  </span>
                )}
                {u.refused && (
                  <span className="code-used-flag">
                    refused{u.why ? `: ${u.why}` : ""}
                  </span>
                )}
              </li>
            ))}
          </ul>
          <p data-said className="code-used-foot">
            If you did not do one of these, say so now. Your code can be
            changed on the same screen you set it, and any line above opens
            the full record of what was done.
          </p>
        </div>
      )}
    </div>
  );
}
