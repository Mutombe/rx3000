/** The order, written out ready to paste into whatever the supplier uses.
 *
 *  WHY A PHARMACY NEEDS THIS AT ALL.
 *
 *  The Send button emails the order to the address on the supplier, and
 *  refuses without one. At the live pharmacy there are 190 suppliers and not
 *  one has an email address or a telephone number on file — so Send can reach
 *  none of them, and across the whole estate no order has ever actually been
 *  transmitted. The supplier a Zimbabwean pharmacy buys from is on WhatsApp,
 *  or it is a phone call, or it is a rep who comes on Tuesdays.
 *
 *  So this is not a fallback for a broken channel. For most of this
 *  pharmacy's suppliers it is the only channel, and it is the thing that turns
 *  an order raised in RX5000 into an order somebody has actually received.
 *
 *  IT DOES NOT CLAIM THE ORDER WENT. Pressing Copy writes nothing: `sent_at`
 *  is still set only by the Send button, because an order log that says
 *  "transmitted" on the strength of somebody having copied some text is
 *  worse than one that says nothing. The card says so in words, so nobody has
 *  to deduce it.
 */
import { useEffect, useState } from "react";
import { Copy, WhatsappLogo } from "@phosphor-icons/react";
import { api } from "../api";
import Choice from "./Choice";
import InfoHint from "./InfoHint";
import { Block } from "./Skeleton";
import { useToast } from "./Toast";

interface Written {
  label: string;
  subject: string;
  body: string;
}

interface Ready {
  order_number: string;
  supplier: string;
  email_to: string;
  phone: string;
  whatsapp_to: string;
  terms: string;
  lines: number;
  total: number;
  says: string;
  can_send_from_here: boolean;
  messages: { email: Written; whatsapp: Written; sms: Written };
}

type Which = "whatsapp" | "email" | "sms";

export default function OrderMessages({ orderId }: { orderId: number | string }) {
  const [ready, setReady] = useState<Ready | null>(null);
  const [failed, setFailed] = useState("");
  /* WHATSAPP FIRST, because it is the one that will be used. The order of
     these keys is a claim about what the counter does, and emailing is the
     exception here rather than the rule. */
  const [which, setWhich] = useState<Which>("whatsapp");
  const toast = useToast();

  useEffect(() => {
    let live = true;
    api.get<Ready>(`/api/orders/${orderId}/messages`)
      .then((r) => { if (live) setReady(r); })
      .catch(() => {
        /* A failed read must not render as "there is nothing to copy": the
           counter would conclude the order cannot be sent and ring it
           through from a screen that was simply not loaded. */
        if (live) setFailed("The messages could not be written out. Reload "
                            + "the order before telephoning this one through.");
      });
    return () => { live = false; };
  }, [orderId]);

  async function copy(text: string, said: string) {
    try {
      await navigator.clipboard.writeText(text);
      toast.ok(said);
    } catch {
      // Refused on an insecure origin and in some embedded browsers. Said
      // rather than failing silently, because somebody is about to paste.
      toast.warn("This browser would not let us copy. Select the text and "
                 + "copy it by hand.");
    }
  }

  if (failed) {
    return (
      <div className="card">
        <div className="card-head"><h3>Send it yourself</h3></div>
        <div className="empty">{failed}</div>
      </div>
    );
  }

  const picked = ready?.messages[which];
  const whole = picked
    ? (picked.subject ? `${picked.subject}\n\n${picked.body}` : picked.body)
    : "";

  return (
    <div className="card">
      <div className="card-head">
        <div>
          <h3>
            Send it yourself
            <InfoHint label="What this is for">
              The Send button emails the order to the address on the supplier.
              Most suppliers here have no address on file, and plenty take
              their orders on WhatsApp whether they have one or not.
              <br /><br />
              These are the same order written out three ways, ready to paste.
              Copying one does <b>not</b> mark the order as sent — only the
              Send button does that, because an order log that claims a
              transmission nobody made is worse than one that says nothing.
            </InfoHint>
          </h3>
          <span className="muted small">
            {ready ? ready.says : <Block w="34ch" h={13} />}
          </span>
        </div>
      </div>

      <div className="om-pick">
        <Choice value={which}
                onChange={(v) => setWhich(v as Which)}
                ariaLabel="Which message to copy"
                options={[
                  { value: "whatsapp", label: "WhatsApp" },
                  { value: "email", label: "Email" },
                  { value: "sms", label: "SMS" },
                ]} />
      </div>

      {!ready ? (
        <Block w="100%" h={180} />
      ) : (
        <>
          {which === "email" && (
            <div className="om-field">
              <span className="muted small">Subject</span>
              <div className="om-subject">{picked?.subject}</div>
            </div>
          )}
          <pre className="om-body">{picked?.body}</pre>

          <div className="om-acts">
            <button type="button" className="btn small"
                    onClick={() => void copy(whole,
                      `The ${picked?.label} message is on the clipboard`)}>
              <Copy size={14} weight="bold" /> Copy the message
            </button>

            {/* STRAIGHT INTO WHATSAPP where there is a number to open it
                with. The message rides in the link, so the counter does not
                have to paste at all. */}
            {which === "whatsapp" && ready.whatsapp_to && (
              <a className="btn secondary small"
                 href={`https://wa.me/${ready.whatsapp_to}`
                       + `?text=${encodeURIComponent(picked?.body ?? "")}`}
                 target="_blank" rel="noreferrer">
                <WhatsappLogo size={14} weight="bold" /> Open WhatsApp
              </a>
            )}
            {which === "whatsapp" && !ready.whatsapp_to && (
              <span className="muted small">
                No telephone number on file for {ready.supplier}, so this
                cannot be opened for you — paste it into the chat you already
                have with them.
              </span>
            )}
            {which === "email" && ready.email_to && (
              <a className="btn secondary small"
                 href={`mailto:${ready.email_to}`
                       + `?subject=${encodeURIComponent(picked?.subject ?? "")}`
                       + `&body=${encodeURIComponent(picked?.body ?? "")}`}>
                Open an email to {ready.email_to}
              </a>
            )}
            {which === "email" && !ready.email_to && (
              <span className="muted small">
                No email address on file for {ready.supplier}.
              </span>
            )}
            {which === "sms" && !ready.phone && (
              <span className="muted small">
                No telephone number on file for {ready.supplier}.
              </span>
            )}
          </div>
        </>
      )}
    </div>
  );
}
