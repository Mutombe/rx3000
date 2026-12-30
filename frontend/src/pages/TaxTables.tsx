/** The PAYE bands the payroll works tax out from.
 *
 *  WHY THESE ARE DATA AND NOT CODE, AND WHY THAT IS NOT LAZINESS.
 *
 *  ZIMRA publish the tables annually, separately for USD and ZWG, and they
 *  have changed in every recent budget. A figure compiled into the product
 *  would mean every pharmacy waits for a release to pay people correctly in
 *  January, and would mean a payroll run in February silently using last
 *  year's bands - wrong and confident, which is worse than stopped, because
 *  nobody finds out until an audit.
 *
 *  SO THE PAYROLL REFUSES TO COMPUTE WITHOUT A TABLE. There is no sensible
 *  default for a tax band. The refusal names the currency and the period that
 *  is missing, and this screen is where somebody answers it.
 *
 *  AND THE BANDS ARE WRITTEN AS THE CIRCULAR WRITES THEM: a rate, and a
 *  deduction that makes the band continuous with the one below it. Accumulating
 *  each band in turn gives the same answer and cannot be checked against the
 *  printed page, and a table nobody can check is a table nobody trusts - and
 *  then payroll gets done in a spreadsheet beside the system.
 */
import { useEffect, useState } from "react";
import { Plus, Trash, Warning } from "@phosphor-icons/react";
import { api, errorText, fmtDate } from "../api";
import { Block } from "../components/Skeleton";
import SectionNav from "../components/SectionNav";
import { useToast } from "../components/Toast";
import { HR_TABS } from "../hrTabs";
import PageHead from "../components/PageHead";
import Th from "../components/Th";
import InfoHint from "../components/InfoHint";
import Field, { FormRow } from "../components/Field";
import Select from "../components/Select";
import BusyButton from "../components/BusyButton";
import ModalClose from "../components/ModalClose";
import DateField from "../components/DateField";

interface Band {
  id: number; from_amount: number; to_amount: number | null;
  rate_pct: number; deduct: number; says: string;
}
interface Table {
  id: number; name: string; currency_code: string; frequency: string;
  effective_from: string; effective_to: string;
  aids_levy_pct: number; current: boolean; note: string; bands: Band[];
}

export default function TaxTables() {
  const [tables, setTables] = useState<Table[] | null>(null);
  const [nothing, setNothing] = useState("");
  const [adding, setAdding] = useState(false);
  const toast = useToast();

  function load() {
    api.get<{ tables: Table[]; nothing: string }>("/api/hr/tax-tables")
      .then((a) => { setTables(a.tables); setNothing(a.nothing); })
      .catch((e) => toast.error(errorText(e)));
  }
  useEffect(load, []);

  const current = (tables ?? []).filter((t) => t.current);
  const missing = ["USD", "ZWG"].filter(
    (c) => !current.some((t) => t.currency_code === c));

  return (
    <>
      <PageHead
        title="PAYE tables"
        hint={<>
          ZIMRA publish these every year and separately for each currency, so
          they are entered here rather than compiled into the product — a
          payroll that quietly used last year's bands would be wrong and
          confident, and nobody would find out until an audit. The payroll
          refuses to compute tax when the table for a currency and period is
          missing, and names what is missing.
        </>}
        count={tables ? `${tables.length} on file` : undefined}
        primary={
          <button className="btn primary" onClick={() => setAdding(true)}>
            <Plus size={14} weight="bold" /> Enter a table
          </button>
        }
      />
      <SectionNav tabs={HR_TABS} end="/payroll" />

      {nothing && <p className="alert warn">
        <Warning size={16} weight="fill" /><span>{nothing}</span>
      </p>}

      {/* WHICH CURRENCY CANNOT BE PAID TODAY, said before somebody discovers
          it halfway through a payroll run. */}
      {tables !== null && !nothing && missing.length > 0 && (
        <p className="alert warn">
          <Warning size={16} weight="fill" />
          <span>
            No table is in force today for {missing.join(" or ")}. A payroll in
            {" "}{missing.length === 1 ? "that currency" : "those currencies"}
            {" "}will refuse to compute rather than guess at a band.
          </span>
        </p>
      )}

      {tables === null && <Block h={200} round="md" />}

      {tables?.map((t) => (
        <section key={t.id} className="dec-group">
          <h3>
            {t.name}
            {" "}
            <span className="muted">
              {t.currency_code} · {t.frequency} · from
              {" "}{fmtDate(t.effective_from)}
              {t.effective_to && <> to {fmtDate(t.effective_to)}</>}
            </span>
            {t.current && <span className="tone-ok"> · in force today</span>}
          </h3>
          {t.note && <p className="muted">{t.note}</p>}
          <div className="dt-scroll">
            <table className="dt">
              <thead>
                <tr>
                  <Th className="num">From</Th>
                  <Th className="num">To</Th>
                  <Th className="num">Rate</Th>
                  <Th className="num">Less</Th>
                  <Th>As the circular reads</Th>
                </tr>
              </thead>
              <tbody>
                {t.bands.map((b) => (
                  <tr key={b.id}>
                    <td className="num">{b.from_amount.toFixed(2)}</td>
                    <td className="num">
                      {b.to_amount === null
                        ? <span className="muted">and above</span>
                        : b.to_amount.toFixed(2)}
                    </td>
                    <td className="num">{b.rate_pct}%</td>
                    <td className="num">
                      {b.deduct
                        ? b.deduct.toFixed(2)
                        : <span className="muted">nothing</span>}
                    </td>
                    <td className="muted">{b.says}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="muted">
            The AIDS levy on this table is <b>{t.aids_levy_pct}%</b>, charged
            on the PAYE itself and not on income.
            {" "}
            <InfoHint label="Why that distinction matters">
              Three per cent of somebody's tax and three per cent of their
              income differ by a factor of thirty, and both produce a payslip
              that adds up. It is charged on the tax.
            </InfoHint>
          </p>
        </section>
      ))}

      {adding && (
        <TableForm
          onClose={() => setAdding(false)}
          onSaved={(says) => {
            setAdding(false);
            toast.ok(says);
            load();
          }}
        />
      )}
    </>
  );
}

/** Entering a table off the circular.
 *
 *  THE TOP BAND HAS NO UPPER BOUND, and the form says so rather than letting
 *  somebody type a large number into it. A table whose last row has a ceiling
 *  taxes the highest earner on the wrong band, and the amount it happens at
 *  is precisely where nobody is testing.
 */
function TableForm({ onClose, onSaved }: {
  onClose: () => void; onSaved: (says: string) => void;
}) {
  const year = new Date().getFullYear();
  const [f, setF] = useState({
    name: `ZIMRA ${year} monthly`,
    currency_code: "USD",
    frequency: "monthly",
    effective_from: `${year}-01-01`,
    effective_to: "",
    aids_levy_pct: "3",
    note: "",
  });
  const [bands, setBands] = useState([
    { from_amount: "0", to_amount: "", rate_pct: "0", deduct: "0" },
  ]);
  const toast = useToast();

  function setBand(i: number, key: string, value: string) {
    setBands((old) => old.map((b, j) =>
      j === i ? { ...b, [key]: value } : b));
  }

  async function save() {
    try {
      const res = await api.post<{ says: string }>("/api/hr/tax-tables", {
        ...f,
        effective_to: f.effective_to || null,
        aids_levy_pct: Number(f.aids_levy_pct || 0),
        bands: bands.map((b, i) => ({
          from_amount: Number(b.from_amount || 0),
          /* THE LAST ROW IS THE TOP BAND and carries no ceiling. */
          to_amount: i === bands.length - 1
            ? null
            : (b.to_amount ? Number(b.to_amount) : null),
          rate_pct: Number(b.rate_pct || 0),
          deduct: Number(b.deduct || 0),
        })),
      });
      onSaved(res.says);
    } catch (e) {
      toast.error(errorText(e));
    }
  }

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true"
         aria-labelledby="tax-title" onClick={onClose}>
      <div className="modal emp-modal" onClick={(e) => e.stopPropagation()}>
        <ModalClose onClose={onClose} />
        <div className="attach-head">
          <div>
            <h2 id="tax-title">Enter a PAYE table</h2>
            <p className="muted">
              Copy the bands off ZIMRA's own circular, in the order they are
              printed. Check it line by line before a payroll is built on it.
            </p>
          </div>
        </div>
        <div>
          <FormRow>
            <Field label="What to call it" span={6} required>
              <input value={f.name}
                     onChange={(e) => setF({ ...f, name: e.target.value })} />
            </Field>
            <Field label="Currency" span={3} required>
              <Select
                value={f.currency_code}
                onChange={(v) => setF({ ...f, currency_code: v })}
                ariaLabel="Currency"
                options={[
                  { value: "USD", label: "USD" },
                  { value: "ZWG", label: "ZWG" },
                ]}
              />
            </Field>
            <Field label="Basis" span={3} required>
              <Select
                value={f.frequency}
                onChange={(v) => setF({ ...f, frequency: v })}
                ariaLabel="Basis"
                options={[
                  { value: "monthly", label: "Monthly" },
                  { value: "annual", label: "Annual" },
                ]}
              />
            </Field>
          </FormRow>
          <FormRow>
            <Field label="In force from" span={4} required>
              <DateField value={f.effective_from}
                     onChange={(e) =>
                       setF({ ...f, effective_from: e.target.value })} />
            </Field>
            <Field label="Until" span={4}
                   hint="Leave empty while it is the current table">
              <DateField value={f.effective_to}
                     onChange={(e) =>
                       setF({ ...f, effective_to: e.target.value })} />
            </Field>
            <Field label="AIDS levy %" span={4}
                   hint="Charged on the PAYE, not on income">
              <input type="number" step="0.1" className="num"
                     value={f.aids_levy_pct}
                     onChange={(e) =>
                       setF({ ...f, aids_levy_pct: e.target.value })} />
            </Field>
          </FormRow>

          <h3 className="form-head">The bands</h3>
          <div className="dt-scroll">
            <table className="dt">
              <thead>
                <tr>
                  <Th className="num">From</Th>
                  <Th className="num">To</Th>
                  <Th className="num">Rate %</Th>
                  <Th className="num">Less</Th>
                  <th className="actions" />
                </tr>
              </thead>
              <tbody>
                {bands.map((b, i) => (
                  <tr key={i}>
                    <td>
                      <input type="number" step="0.01" className="num"
                             value={b.from_amount}
                             onChange={(e) =>
                               setBand(i, "from_amount", e.target.value)} />
                    </td>
                    <td>
                      {i === bands.length - 1 ? (
                        <span className="muted">and above</span>
                      ) : (
                        <input type="number" step="0.01" className="num"
                               value={b.to_amount}
                               onChange={(e) =>
                                 setBand(i, "to_amount", e.target.value)} />
                      )}
                    </td>
                    <td>
                      <input type="number" step="0.1" className="num"
                             value={b.rate_pct}
                             onChange={(e) =>
                               setBand(i, "rate_pct", e.target.value)} />
                    </td>
                    <td>
                      <input type="number" step="0.01" className="num"
                             value={b.deduct}
                             onChange={(e) =>
                               setBand(i, "deduct", e.target.value)} />
                    </td>
                    <td className="actions">
                      {bands.length > 1 && (
                        <button className="btn small ghost"
                                onClick={() => setBands(
                                  bands.filter((_, j) => j !== i))}>
                          <Trash size={12} />
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <button
            className="btn small"
            onClick={() => setBands([...bands, {
              from_amount: "", to_amount: "", rate_pct: "", deduct: "",
            }])}
          >
            <Plus size={12} weight="bold" /> Another band
          </button>
          <p className="alert">
            The last row is the top band and has no upper limit, which is why
            its “to” is fixed. A top band with a ceiling taxes the highest
            earner on the wrong one, and the amount it goes wrong at is
            exactly where nobody is looking.
            {" "}
            <InfoHint label="What the 'less' column is">
              ZIMRA publish each band as a rate and a deduction that makes it
              continuous with the band below. Applying the rate and
              subtracting that figure gives the same answer as accumulating
              each band in turn, and only this way can be checked against the
              printed page.
            </InfoHint>
          </p>
          <FormRow>
            <Field label="Anything worth noting" span={12}>
              <input value={f.note}
                     onChange={(e) => setF({ ...f, note: e.target.value })}
                     placeholder="From the 2026 budget circular, page 3" />
            </Field>
          </FormRow>
        </div>
        <div className="modal-actions">
          <button className="btn ghost" onClick={onClose}>Cancel</button>
          <BusyButton className="btn primary" busyLabel="Saving…"
                      disabled={!f.name.trim()} onClick={save}>
            Save the table
          </BusyButton>
        </div>
      </div>
    </div>
  );
}
