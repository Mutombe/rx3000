/** One repeat: what it is worth, how it has actually run, and whether it can be filled.
 *
 *  The repeats book listed lines and opened patients. Clicking a repeat took
 *  you to the person holding it, which answers a different question — the one
 *  being asked is about *this line*: how many are left, when it is due, what it
 *  is worth, and whether there is stock to fill it this morning.
 *
 *  Two things here are not on the list and are the reason the page is worth
 *  having:
 *
 *  **What it is worth.** A repeat book is money. A queue that does not say what
 *  a line is worth cannot be worked in the order that pays, and that is the
 *  order a short-staffed shop should work.
 *
 *  **The gap the patient actually keeps.** Two fills 45 days apart on a 30-day
 *  script is somebody running out for a fortnight every month. The script says
 *  30, the behaviour says 45, and nothing anywhere compared the two.
 */
import { useCallback, useEffect, useState } from "react";
import RepeatValue from "../components/RepeatValue";
import { Link, useNavigate, useParams } from "react-router-dom";
import { ArrowSquareOut, Bell, CheckCircle, Pill, Warning } from "@phosphor-icons/react";
import { api, errorText, fmtDate, fmtDateTime, money } from "../api";
import { EntityLink } from "../components/Filters";
import RecordPage, { Panel } from "../components/RecordPage";
import { Figure, GhostRows } from "../components/Skeleton";
import BusyButton from "../components/BusyButton";
import { useToast } from "../components/Toast";
import Person from "../components/Person";
import Th from "../components/Th";

interface Detail {
  item_id: number;
  patient: { id: number | null; name: string; phone: string };
  product: { id: number; name: string; form: string; schedule: number;
             unit_price: number } | null;
  prescription: { id: number; number: string; date: string;
                  doctor: string; doctor_id: number | null } | null;
  directions: string; icd10_code: string;
  /** Null on a repeat brought over from the pharmacy's previous system,
      whose export had no quantity column. */
  quantity: number | null; supply_days: number | null; interval_days: number;
  auto_refill: boolean;
  allowed: number; used: number; left: number; exhausted: boolean;
  next_due: string | null; overdue_days: number;
  value_per_fill: number; value_remaining: number; value_filled: number;
  /** True holds it, false does not, **null means the line never said how
      much**, so the shelf cannot be held up against it. */
  on_hand: number; can_supply: boolean | null; supply_says: string;
  average_gap_days: number | null; keeping_up: boolean | null;
  fills: { id: number; quantity: number; dispensed_at: string;
           collected_at: string | null; by: string; is_repeat: boolean }[];
}

export default function RepeatDetail() {
  const { id } = useParams();
  const [r, setData] = useState<Detail | null>(null);
  const [error, setError] = useState("");
  const navigate = useNavigate();
  const toast = useToast();

  const load = useCallback(() => {
    api.get<Detail>(`/api/repeats/item/${id}`)
      .then(setData)
      .catch((e) => setError(errorText(e)));
  }, [id]);
  useEffect(load, [load]);

  /** Supply it, and hand over to the till.
   *
   *  The page said what the repeat was worth and offered no way to fill it, so
   *  reading it ended in going back to the list to press the button there —
   *  which is a detail page behaving like a printout.
   *
   *  Dispensing raises a sale that is still waiting to be paid, so this ends at
   *  the till with that sale in the address rather than at a toast. The patient
   *  is standing there; it is one movement of work, not two.
   */
  /** Ring them, from the page that says what the call is worth. */
  async function remind() {
    if (!r?.patient.id) return;
    try {
      await api.post("/api/messages", {
        patient_id: r.patient.id,
        channel: "sms",
        subject: "Your repeat is due",
        body: `Good day ${r.patient.name}. Your ${r.product?.name ?? "repeat"} `
            + "is due for collection. Please come in when you can.",
      });
      toast.ok(`Reminder sent to ${r.patient.name}.`);
    } catch (e) {
      toast.error(errorText(e, "The reminder could not be sent."));
    }
  }

  const due = r?.next_due ? new Date(r.next_due) : null;
  const dueSoon = !!r && due !== null && !r.overdue_days
    && (due.getTime() - Date.now()) / 86400000 <= 7;

  return (
    <RecordPage
      trail={[{ label: "Repeats", to: "/repeats" },
              { label: r?.product?.name ?? "Repeat" }]}
      eyebrow="Repeat"
      title={r?.product?.name ?? "Repeat"}
      subtitle={r && (
        <>
          For {r.patient.name}
          {r.quantity ? ` · ${r.quantity} every ${r.interval_days || "none"} days` : ""}
          {r.auto_refill && " · auto-refill on"}
        </>
      )}
      loading={!r && !error}
      error={error}
      // In the header, where somebody looks for what they can do. Ordered by
      // how often it is the answer: most repeats are supplied as written, some
      // need changing first, and the rest are people who have not come in.
      actions={r && (
        <div className="page-actions">
          {/* THE SAME PRESS AS ON THE REPEATS LIST, going to the same
              place. This page had a one-press supply beside an "Alter in the
              dispensary" button, so the list and the detail of the same
              repeat dispensed two different ways - one of them hard-coding
              cash, no batch and no claim. A dispensing is a dispensing
              wherever it is started from. */}
          {!r.exhausted && r.can_supply && r.prescription && (
            <button className="btn primary"
              onClick={() => navigate(`/dispense?rx=${r.prescription!.id}`)}>
              <Pill size={14} weight="bold" />{" "}
              Dispense {money(r.value_per_fill)}
            </button>
          )}
          {/* NOT A WALL, AND NOT THE SAME BUTTON. The dispensary refuses a
              line with no quantity on it - it prices, owes and bills against
              that number - so the press goes to the same screen and the label
              says what has to be put right there. */}
          {!r.exhausted && r.can_supply === null && r.prescription && (
            <button className="btn"
              onClick={() => navigate(`/dispense?rx=${r.prescription!.id}`)}>
              <Pill size={14} weight="bold" /> Say how many
            </button>
          )}
          {r.patient.phone && (r.overdue_days > 0 || dueSoon) && (
            <BusyButton className="btn secondary" onClick={remind}
                        busyLabel="Sending…"><Bell size={14} weight="bold" /> 
              Remind them
            </BusyButton>
          )}
        </div>
      )}
      facts={[
        /* Four labels every repeat has, up before the repeat itself, with only
           the counts and the dates waiting. Two things are deliberately not
           frame: the second label reads Overdue since only once the page knows
           it is late, and the collection rhythm is a fifth tile only for
           repeats that have been collected more than once. */
        { label: "Repeats used",
          value: <Figure ready={!!r} w="8ch">{r && `${r.used} of ${r.allowed}`}</Figure>,
          hint: <Figure ready={!!r} w="10ch">
            {r && (r.exhausted ? "None left" : `${r.left} left`)}
          </Figure>,
          tone: r?.exhausted ? "warn" : undefined },
        { label: r?.overdue_days ? "Overdue since" : "Next due",
          value: <Figure ready={!!r} w="11ch">
            {r && (r.next_due ? fmtDate(r.next_due) : "No date")}
          </Figure>,
          hint: <Figure ready={!!r} w="10ch">
            {r && (r.overdue_days ? `${r.overdue_days} days`
              : dueSoon ? "this week" : "not yet due")}
          </Figure>,
          tone: !r ? undefined : r.overdue_days ? "bad" : dueSoon ? "warn" : undefined },
        { label: "Each fill is worth",
          value: <Figure ready={!!r} w="9ch">{r && money(r.value_per_fill)}</Figure>,
          hint: <><Figure ready={!!r} w="9ch">{r && money(r.value_remaining)}</Figure>
            {" "}still to come</> },
        { label: "In unexpired stock",
          value: <Figure ready={!!r} w="5ch">{r?.on_hand}</Figure>,
          // Unexpired batches, which is what dispensing draws from. The
          // product's own count is what most screens show and the one
          // dispensing does not obey — reading that said "none on hand" for a
          // medicine with 267 usable units.
          hint: <Figure ready={!!r} w="16ch">
            {r && (r.can_supply === null
                     ? "the line does not say how many"
                     : r.can_supply ? "enough to fill it"
                     : `${r.quantity} needed`)}
          </Figure>,
          // `!r.can_supply` painted every brought-over repeat red, which
          // says the pharmacy cannot fill it. Nobody knows that yet.
          tone: r && r.can_supply === false ? "bad" : undefined },
        ...(r && r.average_gap_days !== null ? [{
          label: "Actually collected every",
          value: `${r.average_gap_days} days`,
          hint: r.interval_days ? `the script says ${r.interval_days}` : undefined,
          tone: r.keeping_up === false ? "bad" : undefined,
        }] : []),
      ]}
    >
      {/* The figure this page exists for, said once at the top and in the
          same shape it appears in everywhere else. */}
      <p>
        <Figure ready={!!r} w="14ch">
          {r && <RepeatValue size="hero" value={r.value_per_fill}
                  remaining={r.value_remaining}
                  used={r.used} allowed={r.allowed} />}
        </Figure>
        <span className="muted small">
          {" "}each collection · <Figure ready={!!r} w="2ch">{r?.left}</Figure>
          {" "}still to come
        </span>
      </p>

      {/* The three panel headings, the eight field labels and the five column
          heads of the fill history are the questions this page asks of any
          repeat, so they are drawn before the answers come. Held back with
          everything else, a dispenser working the book in value order saw a
          blank page between one repeat and the next.

          The alerts below are different and stay behind the fetch: overdue,
          exhausted and out of stock are three accusations, and a page that has
          not heard back may not make any of them. */}
      {r && (
        <>
          {/* Overdue, exhausted and out of stock are three different problems
              with three different answers. Putting them in one grey line is how
              none of them gets acted on. */}
          {r.overdue_days > 0 && (
            <div className="alert error">
              <Warning size={16} weight="fill" />{" "}
              <b>{r.overdue_days} days overdue.</b> {r.patient.name} should have
              collected this on {fmtDate(r.next_due!)}. Worth{" "}
              {money(r.value_per_fill)} to the shop and, more to the point,
              they are not taking it.
              {r.patient.phone && (
                <> Ring <a href={`tel:${r.patient.phone}`}>{r.patient.phone}</a>.</>
              )}
            </div>
          )}
          {r.exhausted && (
            <div className="alert warn">
              <Warning size={16} weight="fill" />{" "}
              Every repeat on this script has been used. The patient needs a new
              one from {r.prescription?.doctor || "their prescriber"} before this
              can be filled again.
            </div>
          )}
          {!r.exhausted && r.can_supply === false && (
            <div className="alert warn">
              <Warning size={16} weight="fill" />{" "}
              {r.on_hand} in unexpired stock against {r.quantity} needed. This
              cannot be filled today. Order it before the patient arrives
              rather than after.
            </div>
          )}
          {/* The line itself is incomplete, which is a different thing from
              the shelf being short, and it is fixable here and now. */}
          {!r.exhausted && r.can_supply === null && (
            <div className="alert">
              <Warning size={16} weight="fill" />{" "}
              This repeat does not say how many, so nothing can tell whether
              the {r.on_hand} in unexpired stock covers it - and it cannot be
              dispensed until it does. It came over from the pharmacy's
              previous system, whose export carried no quantity.
            </div>
          )}
        </>
      )}

      <div className="grid cols-2">
        <Panel title="The line">
          <dl className="kv">
            <dt>Medicine</dt>
            <dd>
              <Figure ready={!!r} w="20ch">
                {r && (
                  <>
                    {r.product
                      ? <EntityLink kind="product" id={r.product.id}>
                          {r.product.name}
                        </EntityLink>
                      : "none"}
                    {r.product?.form && (
                      <span className="muted"> · {r.product.form}</span>
                    )}
                    {(r.product?.schedule ?? 0) > 0 && (
                      <span className="badge warn"> S{r.product!.schedule}</span>
                    )}
                  </>
                )}
              </Figure>
            </dd>
            <dt>Directions</dt>
            <dd className="wrap">
              <Figure ready={!!r} w="34ch">
                {r && (r.directions || <span className="muted">None recorded</span>)}
              </Figure>
            </dd>
            <dt>Quantity each time</dt>
            <dd>
              <Figure ready={!!r} w="18ch">
                {r && (
                  <>
                    {r.quantity}
                    {r.supply_days ? ` · ${r.supply_days} days of supply` : ""}
                  </>
                )}
              </Figure>
            </dd>
            <dt>Diagnosis</dt>
            <dd className="mono">
              <Figure ready={!!r} w="8ch">
                {r && (r.icd10_code || <span className="muted">None</span>)}
              </Figure>
            </dd>
            <dt>Patient</dt>
            <dd>
              <Figure ready={!!r} w="18ch">
                {r && (
                  <>
                    {r.patient.id
                      ? <EntityLink kind="patient" id={r.patient.id}><Person name={r.patient.name} /></EntityLink>
                      : r.patient.name}
                    {r.patient.phone && (
                      <div className="muted small">
                        <a href={`tel:${r.patient.phone}`}>{r.patient.phone}</a>
                      </div>
                    )}
                  </>
                )}
              </Figure>
            </dd>
            <dt>Script</dt>
            <dd>
              <Figure ready={!!r} w="18ch">
                {r && (r.prescription ? (
                  <>
                    <EntityLink kind="prescription" id={r.prescription.id}>
                      {r.prescription.number || `#${r.prescription.id}`}
                    </EntityLink>
                    {r.prescription.date && (
                      <span className="muted"> · {fmtDate(r.prescription.date)}</span>
                    )}
                    {r.prescription.doctor && (
                      <div className="muted small">
                        {r.prescription.doctor_id
                          ? <EntityLink kind="prescriber" id={r.prescription.doctor_id}><Person kind="prescriber" name={r.prescription.doctor} /></EntityLink>
                          : r.prescription.doctor}
                      </div>
                    )}
                  </>
                ) : <span className="muted">None</span>)}
              </Figure>
            </dd>
          </dl>
        </Panel>

        <Panel
          title="Is the patient keeping up?"
          aside={<span className="muted small">
            What the script asks for, against what they do
          </span>}
        >
          {/* The judgement waits for the fills. Saying a pattern cannot be
              seen yet is itself a finding, and it needs the history to make. */}
          <Figure ready={!!r} w="38ch">
            {r && (r.average_gap_days === null ? (
              <p className="muted">
                {/* Not "0% adherence". One fill is not a pattern, and a page
                    that invents a judgement from a single data point teaches
                    people to distrust the judgements that are real. */}
                Filled {r.used === 1 ? "once" : `${r.used} times`}, which is
                not enough to see a pattern. A gap needs two fills to
                measure.
              </p>
            ) : (
              <p className={`st-note ${r.keeping_up ? "is-ok" : "is-bad"}`}>
                {r.keeping_up ? (
                  <>
                    <CheckCircle size={14} weight="fill" /> Collecting every{" "}
                    {r.average_gap_days} days against a {r.interval_days}-day
                    supply. Roughly on time. Nothing to chase.
                  </>
                ) : (
                  <>
                    Running {r.average_gap_days - (r.interval_days || 0)} days
                    late between fills. On a {r.interval_days}-day supply that
                    is the same number of days every month with no medicine,
                    which is a clinical problem before it is a commercial one.
                  </>
                )}
              </p>
            ))}
          </Figure>
          <dl className="kv">
            <dt>Taken so far</dt>
            <dd>
              <Figure ready={!!r} w="20ch">
                {r && <>{money(r.value_filled)} across {r.used} fill(s)</>}
              </Figure>
            </dd>
            <dt>Still to come</dt>
            <dd>
              <Figure ready={!!r} w="20ch">
                {r && <>{money(r.value_remaining)} over {r.left} fill(s)</>}
              </Figure>
            </dd>
          </dl>
        </Panel>
      </div>

      <Panel
        title="Every fill"
        count={r?.fills.length}
        /* Only once the fills are in hand. A page that has not been told
           anything must not tell a dispenser the patient went elsewhere. */
        empty={r ? "This line has never been dispensed. If the script is old, the patient took it somewhere else."
                 : undefined}
      >
        <div className="dt-scroll">
          <table className="dt">
            <thead>
              <tr>
                <Th>Dispensed</Th><Th className="num">Qty</Th>
                <Th>By</Th><Th>Collected</Th><th className="actions" />
              </tr>
            </thead>
            {!r ? (
              <GhostRows cols={5} rows={3} widths={["70%", "30%", "50%", "55%", "40%"]} />
            ) : (
              <tbody>
                {r.fills.map((f) => (
                  <tr key={f.id}>
                    <td>
                      {fmtDateTime(f.dispensed_at)}
                      {f.is_repeat && <span className="badge"> Repeat</span>}
                    </td>
                    <td className="num">{f.quantity}</td>
                    <td>{f.by || <span className="muted">None</span>}</td>
                    <td>
                      {f.collected_at
                        ? fmtDate(f.collected_at)
                        : <span className="badge warn">On the shelf</span>}
                    </td>
                    <td className="actions">
                      <Link className="btn ghost sm" to={`/dispensings/${f.id}`}><ArrowSquareOut size={14} weight="bold" /> 
                        Open
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            )}
          </table>
        </div>
      </Panel>
    </RecordPage>
  );
}
