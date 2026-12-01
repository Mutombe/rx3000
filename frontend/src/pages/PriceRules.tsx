/** The standing agreements about price, written down once.
 *
 *  WHAT THIS REPLACES
 *
 *  A pensioner discount, a promotion on a slow line, buy-two-get-one on
 *  something overstocked. All three were a cashier remembering, typing an
 *  override, and an authorisation code being approved by somebody who had to
 *  be found — for terms agreed months ago that apply every single time. A
 *  discount that depends on a cashier's memory is one the pharmacy honours
 *  unevenly, which is worse for the customer who does not get it than never
 *  offering it.
 *
 *  The override machinery stays exactly as it is. It is right for a one-off
 *  haggle at the counter, and recorded for that reason.
 *
 *  WHAT THE SCREEN HAS TO SAY, AND THE ORDER MATTERS
 *
 *  Which rules are working today, because that is the question somebody opens
 *  this with. Then what each one does, in a sentence — a row reading
 *  "percent_off 20.0" needs decoding, and this is a screen a pharmacist visits
 *  twice a year and has to re-understand each time. Then the order they apply
 *  in, because when two rules match one line only the higher wins and somebody
 *  will ask why the one they expected did not.
 */
import { useCallback, useEffect, useState } from "react";
import { Plus, Users } from "@phosphor-icons/react";

import { api, errorText } from "../api";
import { useRowWork } from "../hooks/useRowWork";
import { EntityLink } from "../components/Filters";
import NewPriceRule from "../components/NewPriceRule";
import PageHead from "../components/PageHead";
import Pager, { windowOf } from "../components/Pager";
import { Figure, TableSkeleton } from "../components/Skeleton";
import { Highlights } from "../components/record";
import Th from "../components/Th";
import { useToast } from "../components/Toast";
import InfoHint from "../components/InfoHint";

interface Rule {
  id: number;
  name: string;
  kind: string;
  how: string;
  starts_on: string | null;
  ends_on: string | null;
  active: boolean;
  priority: number;
  /** Already in words from the server, because the sentence belongs with the
   *  arithmetic rather than being rebuilt by every reader of it. */
  on: string;
  who: string;
  does: string;
  says: string;
  live: boolean;
}

interface Group {
  id: number;
  name: string;
  note: string;
  active: boolean;
  members: number;
}

export default function PriceRules() {
  const [rules, setRules] = useState<{ rules: Rule[]; live: number;
                                       total: number } | null>(null);
  const [groups, setGroups] = useState<{ groups: Group[] } | null>(null);
  const [failed, setFailed] = useState(false);
  const [page, setPage] = useState(1);
  const [writing, setWriting] = useState(false);
  /** The group being named, or null. A whole screen for one field is a screen
   *  nobody goes to; the field appears where the groups are listed. */
  const [newGroup, setNewGroup] = useState<string | null>(null);
  const work = useRowWork<number>();
  const toast = useToast();

  const load = useCallback(() => {
    setRules(null);
    setFailed(false);
    api.get<{ rules: Rule[]; live: number; total: number }>("/api/pricing/rules")
      .then(setRules)
      .catch((e) => {
        setFailed(true);
        toast.error(errorText(e, "The price rules could not be read."));
      });
    api.get<{ groups: Group[] }>("/api/pricing/groups")
      .then(setGroups)
      .catch(() => { /* the rules are the page; groups are beside it */ });
  }, [toast]);
  useEffect(load, [load]);

  /** Start a group, with the field closed before the write is sent.
   *
   *  The same gesture as the picker in the new-rule dialog, which offers to
   *  start a group from the field it was searched in: the press is the end of
   *  it, and the group appearing in the list below is the confirmation. A
   *  failure says so and puts the name back in the box, because a group
   *  somebody typed and did not get is one they will write a rule against.
   */
  function makeGroup() {
    const name = (newGroup || "").trim();
    if (!name) return;
    setNewGroup(null);
    api.post("/api/pricing/groups", { name, note: "" })
      .then(() => {
        toast.ok(`${name} exists. Put customers in it, then write its terms `
          + `as a rule aimed at it.`);
        load();
      })
      .catch((e) => {
        toast.error(errorText(e, `${name} could not be made.`));
        setNewGroup(name);
      });
  }

  /** Switch a rule on or off, saying so on the row it is happening to.
   *
   *  A rule that goes on looking exactly as it did is one somebody presses
   *  again, and the second press switches it back - at the till, on every
   *  sale, until somebody notices. */
  function flip(rule: Rule) {
    void work.run(rule.id,
      rule.active ? "Switching it off" : "Switching it on",
      () => api.put(`/api/pricing/rules/${rule.id}`, { active: !rule.active }),
      {
        ok: `"${rule.name}" is ${rule.active ? "switched off" : "live"}.`,
        failed: `"${rule.name}" was left as it was.`,
        after: load,
      });
  }

  const shown = windowOf(rules?.rules ?? [], page, 25);

  return (
    <>
      <PageHead
        title="Price Rules"
        hint="What a customer pays when it is not the shelf price, and who decided"
        primary={
          <button className="btn" onClick={() => setWriting(true)}>
            <Plus size={15} weight="bold" /> Write a rule
          </button>
        }
      />

      {writing && (
        <NewPriceRule onClose={() => setWriting(false)} onSaved={load} />
      )}

      {/* Drawn at once: these three labels are written here and never change,
          so only the counts wait. */}
      <div className="card">
        <Highlights items={[
          { label: "Working today", tone: rules?.live ? "ok" : undefined,
            value: <Figure ready={!!rules} w="4ch">{rules?.live}</Figure>,
            hint: "in force at the till right now" },
          { label: "Written in total",
            value: <Figure ready={!!rules} w="4ch">{rules?.total}</Figure>,
            hint: "including the ones switched off" },
          { label: "Customer groups",
            value: <Figure ready={!!groups} w="4ch">{groups?.groups.length}</Figure>,
            hint: groups
              ? `${groups.groups.reduce((n, g) => n + g.members, 0)
                  .toLocaleString()} customers between them`
              : "pensioners, staff, accounts" },
        ]} />
      </div>

      {failed && (
        <div className="alert error">
          The price rules could not be read, so the till is charging shelf
          prices. Nothing has been lost; try again.
        </div>
      )}

      {/* WHY ONLY ONE RULE APPLIES, said once, here, rather than being
          discovered when somebody queries a receipt. */}
      <div className="alert">
        When two rules match one line, <b>the higher priority wins outright</b>
        {" "}and the other is passed over — they never stack, because twenty
        percent off thirty percent off is forty four percent off and nobody
        agreed to that. A scheduled medicine is never touched: its price is
        derived from the single exit price and the professional fee.
      </div>

      {rules === null && !failed && (
        <div className="card">
          <TableSkeleton cols={6}
            headers={["Rule", "Who pays it", "On what", "What it does",
                      "When", ""]} />
        </div>
      )}

      {rules && rules.total === 0 && (
        <div className="card">
          <h2>No price rule has been written yet</h2>
          {/* An empty state: the sentence IS the card. There is nothing else
              in it to read, so there is nothing for it to be in the way of. */}
          <p className="muted" data-said>
            Every customer pays the shelf price, and a discount at the counter
            is a price override on an authorisation code — which is right for a
            one-off and wrong for an agreement that applies every time. Write
            the standing ones here.
          </p>
          <button className="btn" onClick={() => setWriting(true)}>
            <Plus size={15} weight="bold" /> Write the first one
          </button>
        </div>
      )}

      {rules && rules.total > 0 && (
        <div className="card">
          <table className="dt">
            <thead>
              <tr>
                <Th>Rule</Th>
                <Th>Who pays it</Th>
                <Th>On what</Th>
                <Th>What it does</Th>
                <Th>When</Th>
                <th className="actions" />
              </tr>
            </thead>
            <tbody>
              {shown.rows.map((rule) => (
                <tr key={rule.id}
                    className={`${rule.live ? "" : "is-off"} `
                               + work.rowClass(rule.id)}>
                  <td>
                    <b>{rule.name}</b>
                    <div className="muted small">
                      {rule.kind} · priority {rule.priority}
                    </div>
                  </td>
                  <td>
                    <span className="clip">{rule.who}</span>
                  </td>
                  <td>
                    <span className="clip">{rule.on}</span>
                  </td>
                  <td>{rule.does}</td>
                  <td>
                    {/* NOT A DASH. A rule with no dates runs until somebody
                        switches it off, and that is an answer. */}
                    {rule.starts_on || rule.ends_on
                      ? [rule.starts_on && `from ${rule.starts_on}`,
                         rule.ends_on && `until ${rule.ends_on}`]
                          .filter(Boolean).join(", ")
                      : <span className="muted">until switched off</span>}
                    {!rule.live && rule.active && (
                      <div className="muted small">outside its dates</div>
                    )}
                  </td>
                  <td className="actions">
                    <button className="btn ghost small" onClick={() => flip(rule)}
                            disabled={work.busy(rule.id)}
                            title={rule.active
                              ? "Stop applying this at the till"
                              : "Apply this at the till again"}>
                      {work.saidFor(rule.id)
                        || (rule.active ? "Switch off" : "Switch on")}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <Pager page={shown.page} pageCount={shown.pageCount} from={shown.from}
                 to={shown.to} total={shown.total} perPage={25} noun="rules"
                 onPage={setPage} />
        </div>
      )}

      {groups && (
        <div className="card">
          <div className="card-head">
            <h2><Users size={16} weight="bold" /> Customer groups
              <InfoHint>
                The group is what the pharmacy negotiated with, so the terms
                change once and apply to everybody in it.
              </InfoHint>
            </h2>
            {newGroup === null ? (
              <button className="btn secondary small"
                      onClick={() => setNewGroup("")}>
                <Plus size={14} weight="bold" /> New group
              </button>
            ) : (
              /* THE FIELD WHERE THE GROUPS ARE, not a screen of its own. A
                 whole page for one text box is a page nobody visits. */
              <span className="inline-form">
                <input value={newGroup} autoFocus
                       placeholder="Pensioners, Staff, St Anne's clinic"
                       onChange={(e) => setNewGroup(e.target.value)}
                       onKeyDown={(e) => {
                         if (e.key === "Enter") makeGroup();
                         // SPENT: this cancels the inline form, not the page.
                         if (e.key === "Escape") {
                           e.preventDefault(); setNewGroup(null);
                         }
                       }} />
                <button className="btn small" onClick={makeGroup}
                        disabled={!newGroup.trim()}>Make it</button>
                <button className="btn ghost small"
                        onClick={() => setNewGroup(null)}>Leave it</button>
              </span>
            )}
          </div>

          {groups.groups.length === 0 && (
            <p data-said className="muted">
              None yet. A group is how a pensioner or staff discount stops
              depending on a cashier remembering it.
            </p>
          )}
          {groups.groups.length > 0 && <table className="dt">
            <thead>
              <tr>
                <Th>Group</Th>
                <Th className="num">Customers</Th>
                <Th>Why it exists</Th>
              </tr>
            </thead>
            <tbody>
              {groups.groups.map((group) => (
                <tr key={group.id}>
                  <td><b>{group.name}</b></td>
                  <td className="num">{group.members.toLocaleString()}</td>
                  <td>
                    {group.note
                      ? <span className="clip-2">{group.note}</span>
                      : <span className="muted">
                          Nobody wrote down why, so somebody will have to ask
                        </span>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>}
        </div>
      )}
    </>
  );
}
