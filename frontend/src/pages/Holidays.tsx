/** The days the pharmacy does not open, and what they cost a leave request.
 *
 *  WHY THIS SCREEN EARNS ITS PLACE.
 *
 *  Nobody opens a holiday calendar for its own sake. This one exists because
 *  of a figure on another screen: before it, a leave request was counted as
 *  the span between two dates. Somebody taking the 22nd to the 28th of
 *  December lost seven days of a thirty-day entitlement, where Unity Day,
 *  Christmas, Boxing Day and a weekend mean three were owed. There was no
 *  error and no refusal — just a balance that ran out in November, every
 *  year, for everybody, by an amount depending on when they took their
 *  leave.
 *
 *  So every row here is worth a few days of somebody's year, and the page is
 *  written to say so rather than to look like a calendar.
 *
 *  TWO FACTS, KEPT APART. A day can be a public holiday AND a day this
 *  dispensary opens — a shopping-centre pharmacy trades on most of them.
 *  "On the calendar" and "closed" are therefore separate, because treating
 *  the first as the second hands out leave nobody is entitled to.
 *
 *  WHAT IS OFFERED AND WHAT IS ASSERTED. Easter is arithmetic, so the dates
 *  hanging off it are given as settled. Heroes' Day, Defence Forces Day and
 *  a fixed holiday falling on a Sunday are conventions a government notice
 *  overrides — and in Zimbabwe it does, sometimes inside a week. Those are
 *  marked on screen and in the row itself, because a pharmacy that closed on
 *  the wrong day because this page looked confident is worse off than one
 *  with no calendar at all.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  CalendarCheck, CalendarX, Plus, Storefront, Trash, Warning,
} from "@phosphor-icons/react";
import { api, errorText } from "../api";
import { Figure, TableSkeleton } from "../components/Skeleton";
import SectionNav from "../components/SectionNav";
import { useToast } from "../components/Toast";
import { HR_TABS } from "../hrTabs";
import PageHead from "../components/PageHead";
import Th from "../components/Th";
import { EmptyRow } from "../components/Empty";
import InfoHint from "../components/InfoHint";
import Field, { FormRow, CheckRow } from "../components/Field";
import Select from "../components/Select";
import BusyButton from "../components/BusyButton";
import ModalClose from "../components/ModalClose";
import { useCan } from "../session";
import DateField from "../components/DateField";

interface Day {
  id: number;
  name: string;
  on_date: string;
  weekday: string;
  kind: string;
  closed: boolean;
  note: string;
  past: boolean;
}
interface Calendar {
  year: number;
  works_saturdays: boolean;
  items: Day[];
  says: string;
}
interface Offer {
  name: string; on_date: string; weekday: string;
  certain: boolean; note: string; already: boolean;
}
interface Proposed {
  year: number; items: Offer[]; missing: number; says: string;
}

const HEADS = ["Date", "Day", "What it is", "Whose", "Open?", "Note", ""];

/** The years worth offering: a couple back for a correction, a year ahead
 *  for planning. Not a free-text box — a holiday calendar for 1987 is a
 *  typing mistake, not a request. */
function years(): number[] {
  const now = new Date().getFullYear();
  return [now + 1, now, now - 1, now - 2];
}

export default function Holidays() {
  /** WHETHER THE WRITE CONTROLS ARE DRAWN AT ALL.
   *
   *  This screen opens on `hr.view`, which the client's
   *  accountants hold so they can read the HR numbers. They may
   *  not add a public holiday, and the server refuses it whatever is on
   *  screen - so the button is not offered. A control that always
   *  says no is read as the software being broken.
   */
  const mayChange = useCan("hr.manage");
  const [year, setYear] = useState(new Date().getFullYear());
  const [d, setD] = useState<Calendar | null>(null);
  const [offer, setOffer] = useState<Proposed | null>(null);
  const [loading, setLoading] = useState(true);
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<Day | null>(null);
  const toast = useToast();

  const load = useCallback(() => {
    setLoading(true);
    // TWO REQUESTS, ONE WAIT. The calendar is the page; what is missing from
    // it is an offer above the page. They are separate endpoints because the
    // second is a comparison against a national calendar and has no business
    // slowing the first, but neither is useful alone, so the screen settles
    // once rather than twice.
    Promise.all([
      api.get<Calendar>(`/api/hr/holidays?year=${year}`),
      api.get<Proposed>(`/api/hr/holidays/proposed?year=${year}`),
    ])
      .then(([cal, prop]) => { setD(cal); setOffer(prop); })
      .catch((e) => toast.error(errorText(e)))
      .finally(() => setLoading(false));
    // `toast` is stable; listing it would reload the page on every render.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [year]);
  useEffect(load, [load]);

  const closedDays = useMemo(
    () => (d?.items ?? []).filter((h) => h.closed).length, [d]);

  /** Add the Zimbabwean holidays this calendar does not have. */
  async function seed() {
    try {
      const res = await api.post<{ added: number; says: string }>(
        `/api/hr/holidays/seed?year=${year}`);
      toast.ok(res.says);
      load();
    } catch (e) {
      toast.error(errorText(e));
    }
  }

  /** Open on a day, or close on it — changed on screen before the server
   *  has answered.
   *
   *  OPTIMISTIC BECAUSE IT IS A TOGGLE AND IT IS REVERSIBLE. Somebody going
   *  down a seeded calendar marking the four days this branch trades through
   *  does it four times in a row, and a spinner between each one turns a
   *  ten-second job into a minute of waiting. The row flips at once; if the
   *  server refuses, it flips back and says why — which is the honest
   *  behaviour, because the screen was telling the truth about an intention
   *  and is now telling the truth about an outcome.
   */
  async function toggleOpen(day: Day) {
    const want = !day.closed;
    setD((was) => was && {
      ...was,
      items: was.items.map((h) =>
        h.id === day.id ? { ...h, closed: want } : h),
    });
    try {
      await api.patch(`/api/hr/holidays/${day.id}`, {
        name: day.name, on_date: day.on_date, kind: day.kind,
        closed: want, note: day.note,
      });
    } catch (e) {
      setD((was) => was && {
        ...was,
        items: was.items.map((h) =>
          h.id === day.id ? { ...h, closed: day.closed } : h),
      });
      toast.error(errorText(e, "That day could not be changed."));
    }
  }

  /** Take a day off the calendar.
   *
   *  THE ROW GOES AT ONCE AND COMES BACK IF THE SERVER REFUSES — and it is
   *  put back where it was, not appended, because a calendar out of order is
   *  a calendar nobody can read.
   */
  async function remove(day: Day) {
    const was = d;
    setD((prev) => prev && {
      ...prev, items: prev.items.filter((h) => h.id !== day.id),
    });
    try {
      const res = await api.delete<{ says: string }>(
        `/api/hr/holidays/${day.id}`);
      toast.ok(res.says);
      // The offer above the table is now out of date: this day is missing
      // from the calendar again and should be offered back.
      api.get<Proposed>(`/api/hr/holidays/proposed?year=${year}`)
        .then(setOffer).catch(() => {});
    } catch (e) {
      setD(was);
      toast.error(errorText(e, "That day could not be removed."));
    }
  }

  const unsure = (offer?.items ?? []).filter((o) => !o.certain && !o.already);

  return (
    <>
      <PageHead
        title="Holidays"
        hint={<>
          A day on this calendar is a day that does not come off anybody's
          leave. Without it, a week over Christmas costs five days of a
          person's entitlement instead of two — quietly, and differently for
          everybody depending on when they took it.
        </>}
        count={<>
          <Figure ready={!loading} w="4ch">{d && d.items.length}</Figure>
          {" "}day{d && d.items.length === 1 ? "" : "s"} in {year}
        </>}
        sub={d
          ? `${closedDays} closed · ${d.items.length - closedDays} open for `
            + `business${d.works_saturdays ? " · Saturdays are worked" : ""}`
          : undefined}
        also={
          <Select
            value={String(year)}
            onChange={(v) => setYear(Number(v))}
            ariaLabel="Which year's calendar"
            options={years().map((y) => ({ value: String(y), label: String(y) }))}
          />
        }
        primary={mayChange ? (
          <button className="btn primary" onClick={() => setAdding(true)}>
            <Plus size={14} weight="bold" /> Add a day
          </button>
        ) : undefined}
      />
      <SectionNav tabs={HR_TABS} end="/people" />

      {/* WHAT IS MISSING, OFFERED ONCE. Not a nag: it disappears the moment
          the calendar is complete, and it says how many of the dates it is
          offering are conventions rather than arithmetic. */}
      {!loading && offer && offer.missing > 0 && (
        <p className="alert warn">
          <Warning size={16} weight="fill" />
          <span>
            {offer.says}{" "}
            <BusyButton className="btn sm" busyLabel="Adding…" onClick={seed}>
              Add the {offer.missing} missing
            </BusyButton>
            {unsure.length > 0 && (
              <>
                {" "}
                <InfoHint label="Which dates move">
                  {unsure.map((o) => o.name).join(", ")}
                  {unsure.length === 1 ? " is" : " are"} observed by
                  convention rather than fixed by date — Heroes' Day falls on
                  the second Monday of August, and a fixed holiday landing on
                  a Sunday is customarily taken on the Monday. A government
                  notice overrides both, sometimes inside a week. Add them,
                  then check them against this year's notice and correct the
                  date here.
                </InfoHint>
              </>
            )}
          </span>
        </p>
      )}

      <div className="card">
        <div className="dt-scroll">
          {loading && !d ? (
            <TableSkeleton cols={HEADS.length} headers={HEADS} rows={8} />
          ) : (
            <table className="dt">
              <thead>
                <tr>
                  <Th>Date</Th>
                  <Th>Day</Th>
                  <Th>What it is</Th>
                  <Th>
                    Whose{" "}
                    <InfoHint label="Whose holiday this is">
                      <b>Public</b> is a statutory holiday — somebody else's
                      decision, and the one to check against a government
                      notice each year. <b>Pharmacy</b> is a day this branch
                      closed of its own accord: a stock take, a funeral, the
                      week between Christmas and the new year. Both stop a
                      day being a working day; only the first is out of your
                      hands.
                    </InfoHint>
                  </Th>
                  <Th>
                    Open?{" "}
                    <InfoHint label="Open on a public holiday">
                      A public holiday the dispensary trades through still
                      belongs on this calendar — it changes what the day is
                      paid at, not whether anybody worked. Marking it open
                      means it keeps costing a working day of leave, which is
                      right: nobody had the day off.
                    </InfoHint>
                  </Th>
                  <Th>Note</Th>
                  <th className="actions" />
                </tr>
              </thead>
              <tbody>
                {!d?.items.length && (
                  <EmptyRow
                    cols={HEADS.length}
                    title={`Nothing on the ${year} calendar`}
                    action={
                      <BusyButton className="btn primary" busyLabel="Adding…"
                                  onClick={seed}>
                        Add the Zimbabwean holidays
                      </BusyButton>
                    }
                  >
                    Until there is a calendar, a week of leave over Christmas
                    costs five days of somebody's entitlement instead of two.
                  </EmptyRow>
                )}
                {d?.items.map((h) => (
                  <tr key={h.id} className={h.past ? "is-past" : undefined}>
                    <td><b>{h.on_date.slice(8)} {MONTHS[
                      Number(h.on_date.slice(5, 7)) - 1]}</b></td>
                    <td className="muted">{h.weekday}</td>
                    <td>{h.name}</td>
                    <td>
                      <span className={`pill ${h.kind === "public"
                        ? "" : "pill-soft"}`}>
                        {h.kind === "public" ? "Public" : "Pharmacy"}
                      </span>
                    </td>
                    <td>
                      {/* The control IS the answer, so there is no separate
                          edit step for the commonest change on this page. */}
                      <button
                        className={`btn ghost sm ${h.closed
                          ? "" : "tone-ok"}`}
                        onClick={() => void toggleOpen(h)}
                        title={h.closed
                          ? "Closed — this day costs nobody a day of leave. "
                            + "Press to say the dispensary opens."
                          : "Open — this day still costs a working day of "
                            + "leave. Press to say the dispensary closes."}
                      >
                        {h.closed
                          ? <><CalendarX size={14} weight="bold" /> Closed</>
                          : <><Storefront size={14} weight="bold" /> Open</>}
                      </button>
                    </td>
                    <td className="muted">
                      {/* LONG PROSE GOES BEHIND THE ICON. A seeded note
                          explaining that Heroes' Day moves is three lines,
                          and three lines in a cell turns every row on the
                          page into three rows. */}
                      {h.note
                        ? (h.note.length > 48
                            ? <InfoHint label="About this day">{h.note}</InfoHint>
                            : h.note)
                        : <span className="muted">nothing noted</span>}
                    </td>
                    <td className="actions">
                      <button className="btn ghost sm"
                              title={`Change ${h.name}`}
                              onClick={() => setEditing(h)}>
                        Edit
                      </button>
                      {/* GHOST, NOT `danger`. `.btn.danger` is a solid
                          red fill, so every row on a thirteen-row calendar
                          carried a red block - which reads as thirteen
                          warnings rather than thirteen holidays. The house
                          row-level delete is a plain ghost with a bin on
                          it; the colour belongs on the thing that is
                          actually wrong. */}
                      <button className="btn ghost sm"
                              title={`Remove ${h.name} from the calendar. `
                                     + `Leave taken across that date will `
                                     + `then count it as a working day.`}
                              onClick={() => void remove(h)}>
                        <Trash size={14} weight="bold" />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </div>

      {/* No pager. A year has a dozen holidays and the point of the screen is
          to see the year at once — a pager over thirteen rows is a control
          whose only effect is to hide something. */}

      {(adding || editing) && (
        <DayForm
          day={editing}
          year={year}
          onClose={() => { setAdding(false); setEditing(null); }}
          onSaved={() => { setAdding(false); setEditing(null); load(); }}
        />
      )}
    </>
  );
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
                "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

function DayForm({ day, year, onClose, onSaved }: {
  day: Day | null;
  year: number;
  onClose: () => void;
  onSaved: () => void;
}) {
  const [name, setName] = useState(day?.name ?? "");
  const [on, setOn] = useState(day?.on_date ?? `${year}-01-01`);
  const [kind, setKind] = useState(day?.kind ?? "pharmacy");
  const [closed, setClosed] = useState(day?.closed ?? true);
  const [note, setNote] = useState(day?.note ?? "");
  const [error, setError] = useState("");
  const toast = useToast();

  async function save() {
    if (!name.trim()) { setError("Give the day a name."); return; }
    setError("");
    try {
      const body = { name: name.trim(), on_date: on, kind, closed, note };
      const res = day
        ? await api.patch<{ says: string }>(`/api/hr/holidays/${day.id}`, body)
        : await api.post<{ says: string }>("/api/hr/holidays", body);
      toast.ok(res.says);
      onSaved();
    } catch (e) {
      // SHOWN IN THE FORM, not thrown at the corner of the screen. The
      // commonest refusal here is "that date is already on the calendar as
      // Christmas Day", which is about the field the person is looking at.
      setError(errorText(e, "That day could not be saved."));
    }
  }

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true"
         aria-labelledby="day-title" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <ModalClose onClose={onClose} />
        <div className="attach-head">
          <div>
            <h2 id="day-title">
              {day ? `Change ${day.name}` : "Add a day to the calendar"}
            </h2>
            <p className="muted">
              A day here does not come off anybody's leave, so this is worth
              getting right to the date.
            </p>
          </div>
        </div>

        <FormRow>
          <Field label="What it is" required span={2}>
            <input value={name} onChange={(e) => setName(e.target.value)}
                   placeholder="Stock take, Good Friday, day of mourning" />
          </Field>
          <Field label="Date" required>
            <DateField value={on}
                   onChange={(e) => setOn(e.target.value)} />
          </Field>
          <Field label="Whose holiday"
                 hint="Public is statutory; pharmacy is your own closure">
            <Select
              value={kind} onChange={setKind} ariaLabel="Whose holiday"
              options={[
                { value: "public", label: "Public holiday" },
                { value: "pharmacy", label: "This pharmacy's own closure" },
              ]}
            />
          </Field>
        </FormRow>

        <CheckRow checked={closed} onChange={setClosed}>
          The dispensary is closed on this day
          <span className="muted">
            {" — "}
            {closed
              ? "nobody's leave is charged for it."
              : "on the calendar, but open for business, so it still costs a "
                + "working day of leave: nobody had the day off."}
          </span>
        </CheckRow>

        <Field label="Note" hint="Only if the date needs explaining">
          <input value={note} onChange={(e) => setNote(e.target.value)}
                 placeholder="Moved by notice of 3 August" />
        </Field>

        {error && (
          <p className="alert danger">
            <Warning size={16} weight="fill" /><span>{error}</span>
          </p>
        )}

        <div className="modal-actions">
          <button className="btn" onClick={onClose}>Cancel</button>
          <BusyButton className="btn primary" busyLabel="Saving…"
                      onClick={save}>
            <CalendarCheck size={14} weight="bold" />
            {day ? " Save the change" : " Add the day"}
          </BusyButton>
        </div>
      </div>
    </div>
  );
}
