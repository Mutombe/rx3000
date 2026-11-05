import RecordPage from "../components/RecordPage";
/** One driver: what they are carrying, what they have carried, and their record.
 *
 *  The page a name in a delivery list should open onto, and did not — a driver
 *  was a string on a waybill and led nowhere.
 *
 *  Three questions, in the order somebody actually asks them:
 *
 *    is there a problem right now — money uncollected, a licence expired, a
 *    round that went out three hours ago and has not come back;
 *    how do I reach them;
 *    are they any good — how many deliveries fail, and why.
 */
import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ArrowLeft, Check, HandArrowDown, PencilSimple, Warning, X } from "@phosphor-icons/react";
import { api, errorText, fmtDate, fmtDateTime, money, prefetchRoute } from "../api";
import { useOptimistic } from "../hooks/useOptimistic";
import ModalClose from "../components/ModalClose";
import { EntityLink } from "../components/Filters";
import RowLink from "../components/RowLink";
import DriverRounds from "../components/DriverRounds";
import { Refreshable, TableSkeleton } from "../components/Skeleton";
import BusyButton from "../components/BusyButton";
import { useToast } from "../components/Toast";
import DriverForm from "../components/DriverForm";
import type { Driver } from "./Drivers";
import Th from "../components/Th";
import InfoHint from "../components/InfoHint";

/** One hand-in: a round of deliveries turned into money in a till. */
interface HandIn {
  settled_at: string;
  shift_id: number | null;
  deliveries: number;
  amount: number;
}

interface Waybill {
  id: number; waybill_number: string; status: string;
  patient_id: number | null; patient: string;
  recipient: string; address: string;
  delivery_fee: number; cod_amount: number; cod_collected: number;
  cod_outstanding: number; cod_settled_at: string | null;
  created_at: string; dispatched_at: string | null; delivered_at: string | null;
  failure_reason: string; received_by: string;
}
type Detail = Driver & { waybills: Waybill[]; fees_earned: number };

const STATUS: Record<string, string> = {
  pending: "muted", out: "warn", delivered: "ok", failed: "bad",
  cancelled: "muted",
};

const VEHICLE: Record<string, string> = {
  motorbike: "Motorbike", car: "Car", van: "Van",
  bicycle: "Bicycle", on_foot: "On foot",
};

export default function DriverDetail() {
  const { id } = useParams();
  const [driver, setDriver] = useState<Detail | null>(null);
  const [loading, setLoading] = useState(true);
  const [editing, setEditing] = useState(false);
  const [handingIn, setHandingIn] = useState(false);
  const [counted, setCounted] = useState("");
  const toast = useToast();
  const run = useOptimistic();
  const [handIns, setHandIns] = useState<HandIn[] | null>(null);
  const [handInsUnknown, setHandInsUnknown] = useState(false);

  const load = useCallback(() => {
    setLoading(true);
    api.get<Detail>(`/api/drivers/${id}`)
      .then(setDriver)
      .catch((e) => toast.error(errorText(e)))
      .finally(() => setLoading(false));
    // The account is a second request rather than a fatter first one: the
    // driver record is what the page needs to render at all, and a hand-in
    // history that cannot be fetched must not blank the page.
    api.get<{ hand_ins: HandIn[] }>(`/api/drivers/${id}/account`)
      .then((a) => { setHandIns(a.hand_ins ?? []); setHandInsUnknown(false); })
      // "Nothing has been handed in yet" is an accusation when it is wrong,
      // and it was being made off a read that failed.
      .catch(() => { setHandIns([]); setHandInsUnknown(true); });
  }, [id]);
  useEffect(load, [load]);

  function handIn() {
    run({
      shut: () => setHandingIn(false),
      // The counted figure is the whole point of a hand-over, so a refusal
      // puts the dialog back rather than making somebody count again.
      restore: () => setHandingIn(true),
      work: handItIn,
    });
  }

  /** The hand-in itself, behind a dialog that has already gone. */
  async function handItIn() {
      const r = await api.post<{
        message: string;
        sales_settled: { sale_number: string; applied: number }[];
        could_not_settle: string[];
      }>("/api/deliveries/hand-in", {
        driver_profile_id: Number(id),
        // Counted, not assumed. The whole reason to count at a hand-over is
        // that the two figures sometimes differ, and a system that writes the
        // expected figure over the counted one has thrown the difference away.
        counted: counted === "" ? null : Number(counted),
      });
      // What the hand-in actually closed. Until now the money reached the till
      // and the sales stayed pending, so the patient went on owing what they
      // had already paid, and the message said nothing either way.
      const closed = r.sales_settled?.length ?? 0;
      toast.ok(r.message
        + (closed ? ` ${closed} sale${closed === 1 ? "" : "s"} settled.` : ""));
      // A collection that would not fit its sale is not a detail. Somebody has
      // the money and the books do not agree about it.
      (r.could_not_settle ?? []).forEach((why) => toast.error(why));
      setCounted("");
      load();
  }

  if (loading && !driver) {
    return <div className="page"><TableSkeleton cols={5} /></div>;
  }
  if (!driver) return <div className="page"><div className="empty">Driver not found.</div></div>;

  return (
    <RecordPage
      trail={[{ label: "Dashboard", to: "/" },
              { label: "Drivers", to: "/drivers" },
              { label: driver.full_name }]}
      eyebrow="Driver"
      title={driver.full_name}
      meta={[
        { label: "Vehicle",
          value: VEHICLE[driver.vehicle_type] || driver.vehicle_type },
        // A number plate read off a vehicle in the yard, by somebody standing
        // at this screen. It was six steps from here to change it.
        ...(driver.vehicle_registration
          ? [{ label: "Registration", value: driver.vehicle_registration,
               mono: true,
               edit: {
                 label: "Registration",
                 current: driver.vehicle_registration,
                 save: async (v: string) => {
                   const saved = await api.put<Detail>(
                     `/api/drivers/${driver.id}`,
                     { ...driver, vehicle_registration: v });
                   setDriver(saved);
                 },
               } }] : []),
        ...(driver.branch ? [{ label: "Branch", value: driver.branch }] : []),
        { label: "Standing",
          value: driver.active
            ? <span className="badge ok">on the road</span>
            : <span className="badge muted">retired</span> },
      ]}
      actions={<>
          {driver.cash_holding > 0 && (
            <button className="btn primary" onClick={() => setHandingIn(true)}><HandArrowDown size={14} weight="bold" /> 
              Hand in {money(driver.cash_holding)}
            </button>
          )}
          <button className="btn secondary" onClick={() => setEditing(true)}>
            <PencilSimple size={14} weight="bold" /> Edit
          </button>
        </>}
    >

      {/* Anything that should stop a round leaving, said before the numbers.
          Both of these are refused at dispatch as well. A warning nothing
          enforces is a warning people learn to scroll past. */}
      {driver.licence_expired && (
        <p className="alert bad">
          <Warning size={16} weight="fill" />
          <span>
            This licence expired on {fmtDate(driver.licence_expiry!)}. Deliveries
            cannot be dispatched to {driver.full_name} until it is renewed.
          </span>
        </p>
      )}
      {driver.over_cod_limit && (
        <p className="alert warn">
          <Warning size={16} weight="fill" />
          <span>
            Carrying {money(driver.cash_holding)} against a limit of{" "}
            {money(driver.cod_limit)}. Nothing further will be dispatched until
            this is handed in.
          </span>
        </p>
      )}

      <div className="wc-bands">
        <div className="wl-stat">
          <b>{driver.out}</b><span>Out right now</span>
        </div>
        <div className={`wl-stat${driver.cash_holding ? " wc-abandoned" : ""}`}>
          <b className={driver.cash_holding ? "tone-danger" : undefined}>
            {money(driver.cash_holding)}
          </b>
          <span>Collected, not handed in</span>
        </div>
        <div className="wl-stat">
          <b>{money(driver.cod_to_collect)}</b><span>Still to collect</span>
        </div>
        <div className="wl-stat">
          <b>{driver.delivered}</b><span>Delivered</span>
        </div>
        <div className="wl-stat">
          <b className={driver.failure_rate && driver.failure_rate > 10
            ? "tone-danger" : undefined}>
            {driver.failure_rate === null
              ? <span className="muted">No deliveries yet</span>
              : `${driver.failure_rate}%`}
          </b>
          <span>Of attempts failed</span>
        </div>
        <div className="wl-stat">
          <b>{money(driver.fees_earned)}</b><span>In delivery fees carried</span>
        </div>
      </div>

      <div className="card">
        <div className="card-head"><h3>Contact and vehicle</h3></div>
        <dl className="kv">
          <dt>Phone</dt><dd><a href={`tel:${driver.phone}`}>{driver.phone}</a></dd>
          {driver.alternate_phone && (
            <>
              <dt>Other number</dt>
              <dd><a href={`tel:${driver.alternate_phone}`}>{driver.alternate_phone}</a></dd>
            </>
          )}
          {driver.national_id && (<><dt>National ID</dt><dd className="mono">{driver.national_id}</dd></>)}
          <dt>Licence</dt>
          <dd>
            {driver.licence_number || <span className="muted">Not recorded</span>}
            {driver.licence_expiry && ` · expires ${fmtDate(driver.licence_expiry)}`}
          </dd>
          <dt>Cash float</dt><dd className="mono">{money(driver.cash_float)}</dd>
          <dt>COD limit</dt>
          <dd className="mono">
            {driver.cod_limit ? money(driver.cod_limit)
              : <span className="muted">No limit set</span>}
          </dd>
          {driver.notes && (<><dt>Notes</dt><dd>{driver.notes}</dd></>)}
        </dl>
      </div>

      {/* What has already been handed in. A balance with no history behind it
          is a number somebody has to take on trust, and this is the record a
          driver points at when a figure is disputed. */}
      <div className="card">
        <div className="card-head">
          <h3>Handed in</h3>
          <span className="muted small">
            Each round this driver has brought back and paid over
          </span>
        </div>
        {handIns === null ? <TableSkeleton cols={4}
                              headers={["When", "Deliveries", "Amount", "Into till"]} />
          : handInsUnknown ? (
            <div className="empty">
              <p data-said>
                What this driver has handed in could not be read. Nothing here
                says they have brought nothing back.
              </p>
            </div>
          ) : handIns.length === 0 ? (
            <div className="empty">
              <p data-said>
                Nothing has been handed in yet. Money collected at a door sits
                on this driver&rsquo;s account until they bring it to a till.
              </p>
            </div>
          ) : (
            <table className="dt">
              <thead>
                <tr>
                  <Th>When</Th><Th className="num">Deliveries</Th>
                  <Th className="num">Amount</Th><Th>Into till</Th>
                </tr>
              </thead>
              <tbody>
                {handIns.map((h, i) => (
                  <tr key={i}>
                    <td>{fmtDateTime(h.settled_at)}</td>
                    <td className="num">{h.deliveries}</td>
                    <td className="num">{money(h.amount)}</td>
                    <td className="muted">
                      {h.shift_id
                        ? <Link to={`/shifts/${h.shift_id}`}>shift {h.shift_id}</Link>
                        : "none"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
      </div>

      <div className="card">
        <div className="card-head">
          <h3>Deliveries</h3>
          <span className="muted small">
            {driver.total_runs} carried, most recent first
          </span>
        </div>
        <Refreshable loading={loading} hasData={driver.waybills.length > 0}
          skeleton={<TableSkeleton cols={7}
                      headers={["Waybill", "To", "Status", "Fee", "To collect",
                                "Collected", "When"]} />}>
          <div className="dt-scroll">
            <table className="dt">
              <thead>
                <tr>
                  <Th>Waybill</Th><Th>To</Th><Th>Status</Th>
                  <Th className="num">Fee</Th>
                  <Th className="num">To collect</Th>
                  <Th className="num">Collected</Th>
                  <Th>When</Th>
                </tr>
              </thead>
              <tbody>
                {driver.waybills.map((w) => (
                  <RowLink key={w.id} to={`/waybills/${w.id}`} prefetch={prefetchRoute}>
                    <td className="mono">
                      <EntityLink kind="waybill" id={w.id}>{w.waybill_number}</EntityLink>
                    </td>
                    <td>
                      {w.patient_id
                        ? <EntityLink kind="patient" id={w.patient_id}>
                            {w.patient || w.recipient}
                          </EntityLink>
                        : w.recipient}
                      <div className="muted small">{w.address}</div>
                    </td>
                    <td>
                      <span className={`badge ${STATUS[w.status] ?? "muted"}`}>
                        {w.status}
                      </span>
                      {w.failure_reason && (
                        <div className="muted small">{w.failure_reason}</div>
                      )}
                    </td>
                    <td className="num mono">
                      {w.delivery_fee ? money(w.delivery_fee) : <span className="muted">None</span>}
                    </td>
                    <td className="num mono">
                      {w.cod_amount ? money(w.cod_amount) : <span className="muted">None</span>}
                    </td>
                    <td className="num mono">
                      {w.cod_collected ? money(w.cod_collected) : <span className="muted">None</span>}
                      {/* Handed in or still on them. The distinction is the
                          entire reason both figures are kept. */}
                      {w.cod_collected > 0 && !w.cod_settled_at && (
                        <div><span className="badge warn">Not handed in</span></div>
                      )}
                    </td>
                    <td className="muted small">
                      {fmtDateTime(w.delivered_at || w.dispatched_at || w.created_at)}
                    </td>
                  </RowLink>
                ))}
                {!driver.waybills.length && (
                  <tr><td colSpan={7} className="muted pad">
                    Nothing carried yet.
                  </td></tr>
                )}
              </tbody>
            </table>
          </div>
        </Refreshable>
      </div>

      {editing && (
        <DriverForm driver={driver} onClose={() => setEditing(false)}
          onSaved={() => { setEditing(false); load(); }} />
      )}

      {handingIn && (
        <div className="modal-backdrop" onClick={() => setHandingIn(false)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <ModalClose onClose={() => setHandingIn(false)} />
            <h2>Hand in the round
              <InfoHint>
                Count it rather than accepting the figure. If the two differ,
                the difference is recorded. That is the only fact a hand-over
                produces that is worth keeping.
              </InfoHint>
            </h2>
            <p className="muted">
              {driver.full_name} is holding {money(driver.cash_holding)} from
              deliveries already made. It lands in your open till and the
              deliveries are stamped with which cash-up received them.
            </p>
            <label>
              Counted at the hand-over
              <input type="number" step="0.01" autoFocus value={counted}
                onChange={(e) => setCounted(e.target.value)}
                placeholder={String(driver.cash_holding.toFixed(2))} />
            </label>
            <div className="modal-actions">
              <BusyButton className="btn primary" onClick={handIn} busyLabel="Recording…"><Check size={14} weight="bold" /> 
                Record the hand-in
              </BusyButton>
            </div>
          </div>
        </div>
      )}

      {/* Where they have been, under the money and the parcels. A driver's
          record answered "what do they owe" and "what are they carrying" and
          not "where did they go", which is the question that settles a
          disputed delivery and a fuel claim both. */}
      <DriverRounds driverId={Number(id)} />
    </RecordPage>
  );
}
