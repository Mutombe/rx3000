/** What has been scanned here, and the packs nothing answered to.
 *
 *  WHY A SCREEN FOR THIS AT ALL
 *
 *  A scan that misses is a tiny event with a long tail. Somebody at the
 *  counter reads a pack, the system says it is not stocked, and the dialog
 *  that offers to attach it is dismissed because there is a patient waiting.
 *  That was the end of it: the code was never written down, so the same pack
 *  wasted the same twenty seconds the next afternoon, and nobody could ever
 *  answer "what are we scanning that we do not sell?".
 *
 *  So the misses come first on this screen, newest at the top, with how many
 *  times each one has been read. That ordering is the whole opinion: the list
 *  is a worklist before it is a log, and a code scanned eleven times is
 *  eleven interruptions somebody can end with two taps.
 *
 *  WHAT LEAVES THE LIST, AND WHEN
 *
 *  Nothing is ticked off by hand. A code is on the list because the catalogue
 *  has no answer for it, so the moment it is attached to a product or a
 *  product is created with it, it is gone — from one source of truth, checked
 *  when the list is read rather than remembered from when the pack was
 *  scanned.
 *
 *  THE SECOND VIEW IS THE ONE THAT SETTLES ARGUMENTS
 *
 *  Everything scanned, misses and hits together, with who read it and what it
 *  came back as. It answers the two questions that have no other answer: *who
 *  taught this code the wrong medicine*, and *the phone says it sent it and
 *  nothing happened*. It is paged, because it grows by a row per scan.
 */
import { useCallback, useEffect, useState } from "react";
import { Barcode, Link as LinkIcon } from "@phosphor-icons/react";

import { api, errorText, fmtDate, fmtDateTime } from "../api";
import AttachBarcode from "./AttachBarcode";
import { EntityLink } from "./Filters";
import Pagination, { Paged } from "./Pagination";
import { TabStrip } from "./PageTabs";
import { GhostRows } from "./Skeleton";
import Th from "./Th";
import { useToast } from "./Toast";

interface Unknown {
  code: string;
  times_seen: number;
  first_seen: string | null;
  last_seen: string | null;
  context: string;
  source: string;
  symbology: string;
  batch_number: string;
  expiry_date: string | null;
  by: string;
}

interface Event {
  id: number;
  code: string;
  raw: string;
  symbology: string;
  kind: string;
  context: string;
  source: string;
  found: boolean;
  matched_on: string;
  product_id: number | null;
  product: string;
  batch_number: string;
  expiry_date: string | null;
  by: string;
  at: string | null;
}

/** Where the scan happened, in the words the screen itself uses. The stored
 *  value is one word and "pos" is not one of them anywhere a person reads. */
const WHERE: Record<string, string> = {
  pos: "the till",
  stock: "inventory",
  receive: "a delivery",
  dispense: "dispensing",
};

/** How it was read. The difference matters: a decoder either decodes or stays
 *  silent, while the camera reading printed digits misreads confidently. */
const HOW: Record<string, string> = {
  barcode: "scanned",
  ocr: "read off the print",
  typed: "typed in",
};

function said(map: Record<string, string>, key: string, fallback: string) {
  return map[key] || (key ? key : fallback);
}

export default function ScanLog({ onNew }: {
  /** Open a new product with this code already on it. Passed by the page
   *  rather than done here, because the product form and the first stock
   *  receipt live on the page, and a second copy of them here is a second
   *  copy to keep right. Left out where the person may not create a product,
   *  and then the dialog offers attaching alone. */
  onNew?: (code: string, batch: string, expiry: string) => void;
}) {
  const toast = useToast();
  const [view, setView] = useState<"missed" | "all">("missed");

  // Null until the server has answered rather than an empty array, because an
  // empty array is what puts "nothing has been scanned here" on the screen and
  // that is a statement, not a loading state.
  const [misses, setMisses] = useState<Unknown[] | null>(null);
  const [events, setEvents] = useState<Paged<Event> | null>(null);
  const [page, setPage] = useState(1);
  const [failed, setFailed] = useState(false);
  const [attaching, setAttaching] = useState<Unknown | null>(null);

  const loadMisses = useCallback(() => {
    api.get<{ items: Unknown[] }>("/api/scan/unknown")
      .then((r) => { setMisses(r.items); setFailed(false); })
      .catch((e) => {
        setFailed(true);
        toast.error(errorText(e, "The unrecognised codes could not be read."));
      });
  }, [toast]);

  const loadEvents = useCallback(() => {
    api.get<Paged<Event>>(`/api/scan/history?page=${page}&per_page=50`)
      .then((r) => { setEvents(r); setFailed(false); })
      .catch((e) => {
        setFailed(true);
        toast.error(errorText(e, "The scanning history could not be read."));
      });
  }, [page, toast]);

  useEffect(() => {
    if (view === "missed") loadMisses();
    else loadEvents();
  }, [view, loadMisses, loadEvents]);

  return (
    <>
      <TabStrip>
        <button className={view === "missed" ? "active" : ""}
                onClick={() => setView("missed")}>
          Not recognised
        </button>
        <button className={view === "all" ? "active" : ""}
                onClick={() => setView("all")}>
          Everything scanned
        </button>
      </TabStrip>

      {view === "missed" ? (
        failed && !misses ? (
          <div className="empty">
            <b>The unrecognised codes could not be read</b>
            <p>
              That is not the same as there being none. The list simply did not
              come back. Try again in a moment.
            </p>
          </div>
        ) : misses && misses.length === 0 ? (
          <div className="empty">
            <b>Every pack scanned here is one we stock</b>
            <p>
              A code read anywhere in the shop that the catalogue has no answer
              for appears here, with how many times it has been read, so a pack
              that keeps interrupting the counter can be attached to the
              product it belongs to or added as a new one. Codes taught since
              they were scanned have already gone from this list.
            </p>
          </div>
        ) : (
          <>
            <p className="muted">
              {misses
                ? `${misses.length} code${misses.length === 1 ? "" : "s"} `
                  + `scanned in the last three months that nothing in the `
                  + `catalogue answers to. Each one is either a line the shop `
                  + `sells and has never catalogued, or a second code on a `
                  + `pack it does sell.`
                : "Reading the codes nothing answered to…"}
            </p>
            <div className="dt-scroll">
              {/* NO `dt-wider`. That class sets a 78rem minimum, which on a
                  laptop pushes the last column off the right-hand edge — and
                  the last column here is the button the whole screen exists
                  for. Five short columns fit; the widths are declared because
                  these tables lay out fixed and size every column from the
                  header row alone. */}
              <table className="dt">
                <thead>
                  <tr>
                    <Th className="sl-code">Code</Th>
                    <Th className="num sl-times">Times read</Th>
                    <Th className="sl-when">Last read</Th>
                    <Th className="sl-who">Who read it</Th>
                    <Th>What the pack carried</Th>
                    <th className="actions" />
                  </tr>
                </thead>
                {!misses ? (
                  <GhostRows cols={6} rows={5}
                             widths={["16ch", "6ch", "12ch", "12ch", "16ch", "10ch"]} />
                ) : (
                  <tbody>
                    {misses.map((m) => (
                      <tr key={m.code}>
                        <td className="mono">
                          {m.code}
                          {/* `cell-note` rather than a bare muted div. A muted
                              block inside a cell is flattened onto the value's
                              line by the house rule, which is right for a
                              qualifier and wrong for a second fact: it ran the
                              code and the symbology together into one
                              unreadable string. */}
                          {m.symbology && m.symbology !== "plain" && (
                            <div className="cell-note">{m.symbology}</div>
                          )}
                        </td>
                        <td className="num">{m.times_seen.toLocaleString()}</td>
                        <td>
                          {m.last_seen ? fmtDate(m.last_seen) : "not recorded"}
                          <div className="cell-note">
                            {said(HOW, m.source, "read")} at{" "}
                            {said(WHERE, m.context, "the counter")}
                          </div>
                        </td>
                        <td>{m.by || <span className="muted">not recorded</span>}</td>
                        <td className="wrap-cell">
                          {m.batch_number || m.expiry_date ? (
                            <>
                              {m.batch_number && (
                                <span className="mono small">
                                  batch {m.batch_number}
                                </span>
                              )}
                              {m.expiry_date && (
                                <div className="cell-note">
                                  expires {fmtDate(m.expiry_date)}
                                </div>
                              )}
                            </>
                          ) : (
                            <span className="muted small">
                              No batch or expiry on the code.
                            </span>
                          )}
                        </td>
                        <td className="actions">
                          <button className="btn small ghost"
                                  onClick={() => setAttaching(m)}
                                  title={onNew
                                    ? "Attach this code to the product it belongs to, or add it as a new product"
                                    : "Attach this code to the product it belongs to"}>
                            <LinkIcon size={14} weight="bold" />{" "}
                            {onNew ? "Attach or add" : "Attach"}
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                )}
              </table>
            </div>
          </>
        )
      ) : failed && !events ? (
        <div className="empty">
          <b>The scanning history could not be read</b>
          <p data-said>Nothing has been ruled out; the list simply did not come back.</p>
        </div>
      ) : events && events.total === 0 ? (
        <div className="empty">
          <b>Nothing has been scanned here in the last month</b>
          <p>
            Every code read at the till, in inventory, on a delivery or against
            a script is recorded here with who read it and what it came back
            as, whether or not it was recognised.
          </p>
        </div>
      ) : (
        <>
          <div className="dt-scroll">
            <table className="dt">
              <thead>
                <tr>
                  <Th className="sl-when">When</Th>
                  <Th className="sl-code">Code</Th>
                  <Th>What it came back as</Th>
                  <Th className="sl-where">Where</Th>
                  <Th className="sl-who">Who</Th>
                </tr>
              </thead>
              {!events ? (
                <GhostRows cols={5} rows={8}
                           widths={["14ch", "16ch", "24ch", "10ch", "12ch"]} />
              ) : (
                <tbody>
                  {events.items.map((e) => (
                    <tr key={e.id}>
                      <td>{e.at ? fmtDateTime(e.at) : "not recorded"}</td>
                      <td className="mono">
                        {e.code || "nothing readable"}
                        {/* The whole string off the reader, where it carried
                            more than the article number. This is what answers
                            "the scanner is reading one digit short". */}
                        {e.raw && (
                          <div className="cell-note" title={e.raw}>{e.raw}</div>
                        )}
                      </td>
                      <td className="wrap-cell">
                        {e.found ? (
                          e.kind === "prescription" ? (
                            <span className="badge ok">A script of ours</span>
                          ) : e.product_id ? (
                            <>
                              <EntityLink kind="product" id={e.product_id}>
                                {e.product}
                              </EntityLink>
                              {e.matched_on && (
                                <span className="muted small">
                                  {" "}by its {e.matched_on}
                                </span>
                              )}
                            </>
                          ) : (
                            <span className="badge ok">Recognised</span>
                          )
                        ) : (
                          <>
                            <span className="badge warn">Not stocked</span>
                            <span className="muted small">
                              {" "}nothing answered to it
                            </span>
                          </>
                        )}
                      </td>
                      <td>
                        {said(WHERE, e.context, "the counter")}
                        <div className="cell-note">{said(HOW, e.source, "read")}</div>
                      </td>
                      <td>{e.by || <span className="muted">not recorded</span>}</td>
                    </tr>
                  ))}
                </tbody>
              )}
            </table>
          </div>
          {events && events.pages > 1 && (
            <Pagination meta={events} onPage={setPage} noun="scans" />
          )}
        </>
      )}

      {attaching && (
        <AttachBarcode
          code={attaching.code}
          scope="catalogue"
          carried={{ batch: attaching.batch_number,
                     expiry: attaching.expiry_date }}
          onClose={() => setAttaching(null)}
          onAttached={(p) => {
            // The row goes because the reason it was there has gone. No
            // reload of the page, no tick to clear: the list is derived from
            // the catalogue, and the catalogue now has an answer.
            setMisses((all) => (all ?? []).filter((m) => m.code !== attaching.code));
            setAttaching(null);
            toast.ok(`${p.name} now answers to ${attaching.code}.`);
          }}
          onNew={onNew ? () => {
            const m = attaching;
            setMisses((all) => (all ?? []).filter((x) => x.code !== m.code));
            setAttaching(null);
            onNew(m.code, m.batch_number, m.expiry_date || "");
          } : undefined}
        />
      )}
    </>
  );
}
