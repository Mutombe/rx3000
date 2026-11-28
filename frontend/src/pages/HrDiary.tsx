/** The dates in employing people that have consequences if they pass.
 *
 *  THE SCREEN THAT MAKES THE REST OF THE MODULE WORTH HAVING.
 *
 *  Everything on this page was already in the database the moment somebody
 *  typed it in. The contract has an end date. The practising certificate has
 *  an expiry. The payroll has a pay date and the tax withheld from it has a
 *  deadline. Nobody was ever going to look at any of them, because looking
 *  means a person deciding, on a Tuesday, to go and check a list.
 *
 *  So this is not a report. It is four lists of things that are about to go
 *  wrong, ordered by how soon, and the notice button pushes them to whoever
 *  can act on them so that nobody has to come here at all.
 *
 *  THE FIRST ONE IS NOT THE PAYROLL. A pharmacist whose practising
 *  certificate has lapsed may not dispense, and it is the pharmacy the
 *  regulator acts against. Certificates here run to the calendar year, so
 *  they all expire on the same day - the risk is not one person forgetting,
 *  it is the whole dispensary lapsing at once over a public holiday.
 */
import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  BellRinging, CalendarX, CheckCircle, IdentificationBadge, Money, Warning,
} from "@phosphor-icons/react";
import { api, errorText, money } from "../api";
import { Block, Figure } from "../components/Skeleton";
import SectionNav from "../components/SectionNav";
import { useToast } from "../components/Toast";
import { HR_TABS } from "../hrTabs";
import PageHead from "../components/PageHead";
import InfoHint from "../components/InfoHint";
import BusyButton from "../components/BusyButton";

interface Cert {
  employee_id: number; name: string; job_title: string; body: string;
  number: string; expires_on: string; days: number; lapsed: boolean;
  urgency: string; says: string;
}
interface Term {
  kind: string; employee_id: number; name: string; on: string;
  days: number; urgency: string; says: string;
}
interface Pay {
  kind: string; period?: string; run_id?: number; reference?: string;
  due_on?: string; days?: number; paye?: number; nssa?: number;
  currency?: string; urgency: string; says: string;
}
interface Leave {
  request_id: number; employee_id: number; name: string;
  from_date: string; days_of_leave: number; days: number;
  urgency: string; says: string;
}
interface Diary {
  today: string;
  certificates: Cert[]; contracts: Term[]; payroll: Pay[]; leave: Leave[];
  urgent: number; total: number; nothing: string;
}

export default function HrDiary() {
  const [d, setD] = useState<Diary | null>(null);
  const [loading, setLoading] = useState(true);
  const toast = useToast();
  const go = useNavigate();

  function load() {
    setLoading(true);
    api.get<Diary>("/api/hr/diary")
      .then(setD)
      .catch((e) => toast.error(errorText(e)))
      .finally(() => setLoading(false));
  }
  useEffect(load, []);

  async function notify() {
    try {
      const res = await api.post<{ says: string }>("/api/hr/diary/notify");
      toast.ok(res.says);
    } catch (e) {
      toast.error(errorText(e));
    }
  }

  return (
    <>
      <PageHead
        title="Needs attention"
        hint={<>
          Every date here was already on a staff record. Nobody was going to
          look at them, because looking means somebody deciding to go and
          check a list — so this orders them by how soon they bite, and the
          notice button pushes them to whoever can act so that nobody has to
          open this page at all.
        </>}
        sub={d && d.urgent > 0
          ? `${d.urgent} of ${d.total} cannot wait`
          : undefined}
        count={<Figure ready={!loading} w="8ch">
          {d && (d.total === 0 ? "all clear" : `${d.total} to deal with`)}
        </Figure>}
        primary={d && d.total > 0 && (
          <BusyButton className="btn primary" busyLabel="Sending…"
                      onClick={notify}>
            <BellRinging size={14} weight="bold" /> Tell whoever can act
          </BusyButton>
        )}
      />
      <SectionNav tabs={HR_TABS} end="/people" />

      {loading && !d && <Block h={200} round="md" />}

      {d?.nothing && (
        <p className="alert">
          <CheckCircle size={16} weight="fill" />
          <span>{d.nothing}</span>
        </p>
      )}

      {/* ---- certificates, first and deliberately ----------------------- */}
      {!!d?.certificates.length && (
        <Group
          icon={<IdentificationBadge size={15} weight="bold" />}
          title="Practising certificates"
          why="A pharmacist on a lapsed certificate may not dispense, and the
               regulator acts against the pharmacy rather than the individual.
               They run to the calendar year here, so they all expire on the
               same day — the whole dispensary can lapse at once."
          count={d.certificates.length}
        >
          {d.certificates.map((c) => (
            <Row
              key={c.employee_id}
              urgent={c.urgency === "urgent"}
              who={c.name}
              aside={c.job_title || "no job title recorded"}
              says={c.says}
              act="Open their record"
              onAct={() => go(`/people/${c.employee_id}`)}
            />
          ))}
        </Group>
      )}

      {/* ---- contracts and probations ----------------------------------- */}
      {!!d?.contracts.length && (
        <Group
          icon={<CalendarX size={15} weight="bold" />}
          title="Contracts and probations"
          why="A fixed term that lapses without a decision is itself a
               decision: somebody who keeps working after it expires is not in
               limbo, and the pharmacy has usually chosen something it did not
               mean to choose."
          count={d.contracts.length}
        >
          {d.contracts.map((t) => (
            <Row
              key={`${t.kind}-${t.employee_id}`}
              urgent={t.urgency === "urgent"}
              who={t.name}
              aside={t.kind === "probation" ? "probation" : "fixed term"}
              says={t.says}
              act="Open their record"
              onAct={() => go(`/people/${t.employee_id}`)}
            />
          ))}
        </Group>
      )}

      {/* ---- the money ------------------------------------------------- */}
      {!!d?.payroll.length && (
        <Group
          icon={<Money size={15} weight="bold" />}
          title="Payroll and what was withheld"
          why="Two different deadlines, and they are often confused. Paying
               people is a date the staff know. Remitting what was withheld
               from them is a date only ZIMRA knows, it falls after pay day,
               and the money has already left the account by then unless
               somebody set it aside."
          count={d.payroll.length}
        >
          {d.payroll.map((p, i) => (
            <Row
              key={`${p.kind}-${p.run_id ?? i}`}
              urgent={p.urgency === "urgent"}
              who={p.kind === "not_run"
                ? `${p.period} has not been run`
                : p.reference!}
              aside={p.kind === "remittance" && p.paye != null
                ? `${money(p.paye, p.currency)} tax, `
                  + `${money(p.nssa, p.currency)} NSSA`
                : "no payslips computed"}
              says={p.says}
              act={p.kind === "not_run" ? "Open payroll" : "Open the run"}
              onAct={() => go(p.run_id ? `/payroll/${p.run_id}` : "/payroll")}
            />
          ))}
        </Group>
      )}

      {/* ---- leave ------------------------------------------------------ */}
      {!!d?.leave.length && (
        <Group
          icon={<Warning size={15} weight="bold" />}
          title="Leave nobody has answered"
          why="Ordered by how soon the leave starts rather than by when it was
               asked. A request for next March can wait; one for Monday
               cannot, and a request answered after the day it was for has
               been refused in practice without anybody saying so."
          count={d.leave.length}
        >
          {d.leave.map((l) => (
            <Row
              key={l.request_id}
              urgent={l.urgency === "urgent"}
              who={l.name}
              aside={`${l.days_of_leave} day(s) from ${l.from_date}`}
              says={l.says}
              act="Answer it"
              onAct={() => go("/people/leave")}
            />
          ))}
        </Group>
      )}
    </>
  );
}

/** One kind of thing that is about to go wrong.
 *
 *  THE EXPLANATION IS BEHIND THE ICON, not printed above the rows. Four
 *  standing paragraphs on one screen is furniture by the second visit, and
 *  the rows are what somebody came for.
 */
function Group({ icon, title, why, count, children }: {
  icon: React.ReactNode; title: string; why: string;
  count: number; children: React.ReactNode;
}) {
  return (
    <section className="dec-group">
      <h3>
        {icon} {title} <span className="muted">({count})</span>
        {" "}
        <InfoHint label={`Why ${title.toLowerCase()} matter`}>{why}</InfoHint>
      </h3>
      <ul className="diary-list">{children}</ul>
    </section>
  );
}

/** One row, and the sentence is the row.
 *
 *  The server writes the whole explanation - "expired 14 days ago, on
 *  2026-11-14. They may not dispense until it is renewed, and it is the
 *  pharmacy the regulator acts against, not them." A date and a tone would
 *  leave the reader to work that out, and the reader is a pharmacy manager
 *  with a queue at the counter.
 */
function Row({ urgent, who, aside, says, act, onAct }: {
  urgent: boolean; who: string; aside: string; says: string;
  act: string; onAct: () => void;
}) {
  return (
    <li className={urgent ? "is-bad" : "is-warn"}>
      <div className="diary-who">
        <b>{who}</b>
        <span className="muted sub">{aside}</span>
      </div>
      <p className="diary-says">{says}</p>
      <button className="btn small" onClick={onAct}>{act}</button>
    </li>
  );
}
