import { useEffect, useState } from "react";
import { api } from "../api";

/** Who this installation actually is.
 *
 *  Receipts used to be printed with the string "RX3000 Pharmacy" hardcoded at
 *  every call site — the name of the software, in the place a customer looks for
 *  the name of the shop. It is the same defect as any other value nobody writes:
 *  it renders, it looks deliberate, and it is wrong at every pharmacy that is not
 *  us. The backend has always known the answer, on /api/jurisdiction.
 *
 *  Fetched once per page load and shared, because every till would otherwise ask
 *  for it on each sale.
 */
export interface PharmacyIdentity {
  /** The trading name: what is over the door, and what the patient knows. */
  name: string;
  /** The registered company, printed under it. A real till slip carries both:
   *  the licence is held by one and the customer recognises the other. */
  registeredName: string;
  /** WHICH SHOP, where the business has more than one and this till stands in
   *  one of them. The name over the door is the group's and prints on every
   *  slip in the group; this is the line that says which counter served the
   *  customer, and the address under it is that counter's. Empty for a
   *  single-shop pharmacy, and for anybody who covers several shops - naming
   *  one of two would be a guess. */
  branch: string;
  regNo: string;
  address: string;
  city: string;
  phone: string;
  /** What makes a slip a TAX invoice rather than a till roll. Empty until the
   *  pharmacy fills them in, and left empty rather than defaulted: a blank
   *  line is a gap somebody notices, a plausible wrong number is not. */
  vatNo: string;
  tin: string;
  /** The wordmark, as a data URI, for the head of a printed slip. Empty where
   *  none has been uploaded, which is a slip with a name and no picture rather
   *  than a slip with a gap in it. */
  logo?: string;
}

const FALLBACK: PharmacyIdentity = {
  name: "", registeredName: "", branch: "", regNo: "", address: "", city: "",
  phone: "", vatNo: "", tin: "",
};

let cached: Promise<PharmacyIdentity> | null = null;

export function pharmacyIdentity(): Promise<PharmacyIdentity> {
  if (!cached) {
    cached = api
      .get<{
        pharmacy_name?: string; pharmacy_reg_no?: string;
        pharmacy_registered_name?: string; pharmacy_branch?: string;
        pharmacy_address?: string;
        pharmacy_city?: string; pharmacy_phone?: string;
        pharmacy_vat_no?: string; pharmacy_tin?: string;
        pharmacy_logo?: string;
      }>("/api/jurisdiction")
      .then((d) => ({
        name: d.pharmacy_name ?? "",
        registeredName: d.pharmacy_registered_name ?? "",
        branch: d.pharmacy_branch ?? "",
        regNo: d.pharmacy_reg_no ?? "",
        address: d.pharmacy_address ?? "",
        city: d.pharmacy_city ?? "",
        phone: d.pharmacy_phone ?? "",
        vatNo: d.pharmacy_vat_no ?? "",
        tin: d.pharmacy_tin ?? "",
        logo: d.pharmacy_logo ?? "",
      }))
      .catch(() => {
        // A failed lookup must not be remembered as "this pharmacy has no name" —
        // the next receipt should try again rather than print a blank header.
        cached = null;
        return FALLBACK;
      });
  }
  return cached;
}

export function usePharmacy(): PharmacyIdentity {
  const [identity, setIdentity] = useState<PharmacyIdentity>(FALLBACK);
  useEffect(() => {
    let live = true;
    pharmacyIdentity()
      .then((v) => { if (live) setIdentity(v); })
      // FALLBACK is already the honest answer when the shop's own details are
      // not known, so there is nothing to change here — but an unhandled
      // rejection is not how a screen chooses a fallback.
      .catch(() => undefined);
    return () => { live = false; };
  }, []);
  return identity;
}
