/**
 * The record: what each pharmacy holds on you.
 *
 * DIVIDED BY PHARMACY, unlike home. Home answers "what must I do", where the
 * pharmacy is a detail on the line. This answers "what do they have on me",
 * where the pharmacy IS the question, and a merged list would be a record
 * belonging to nobody that no pharmacist could be asked about.
 *
 * ALLERGIES FIRST. It is the one line here that matters in an emergency and
 * the one a person is most often asked to recite.
 */
import React from "react";
import { View } from "react-native";

import { patient, type Fill, type Mine } from "@rx5000/api";
import {
  Avatar,
  Body,
  Bone,
  BoneCard,
  Card,
  Field,
  Nothing,
  Page,
  Section,
  Small,
  Stars,
  Trouble,
  space,
  useColours,
} from "@rx5000/ui";
import {
  Pill,
  Prescription,
  Storefront,
  Warning,
} from "phosphor-react-native";

import { useLoad } from "../lib/useLoad";
import { usePatient } from "../lib/who";

/** "2026-09-17 09:41:00" or "2026-09-18" as somebody would say it. */
function when(value?: string | null): string {
  if (!value) return "";
  const at = new Date(value.replace(" ", "T"));
  if (Number.isNaN(at.getTime())) return value;
  return at.toLocaleDateString(undefined, {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}

/**
 * The four facts that follow a dispensing, as one line somebody can read.
 *
 * IN THE SERVER'S WORDS, NOT THIS SCREEN'S. `how` and `paid` arrive already
 * worded: "Over the counter", "Collected later", "Delivered", "Cash",
 * "Medical aid", "Not yet paid". The vocabulary lives in
 * backend/app/services/supply_facts.py, which is also what the staff screens
 * and the printed documents read, so a patient and a pharmacist describing
 * the same handover use the same phrase. Re-wording it here would be a second
 * vocabulary to disagree with the first.
 *
 * WHAT IS LEFT OUT RATHER THAN FILLED IN. A fact the system does not have
 * about this line is dropped from the sentence; it is never a dash and never
 * "unknown". An older dispensing from before these were recorded says the date
 * and nothing else, which is the truth about it.
 *
 * `signed` IS ONLY EVER WORTH SAYING WHEN TRUE. The server sets it for a
 * delivery that somebody signed for, which is the delivery that can be
 * defended if it is ever disputed. "Not signed for" on a patient's own
 * history would read as an accusation about their own parcel, and the person
 * who needs that gap is the pharmacy, on the waybill, where it is shown.
 */
function said(h: Fill): string {
  return [
    when(h.on),
    h.how,
    h.paid,
    h.signed ? "Signed for" : "",
  ]
    .filter(Boolean)
    .join(" · ");
}

export default function RecordScreen() {
  const { token, signOut } = usePatient();
  const c = useColours();
  const { data: mine, loading, refreshing, error, refresh } = useLoad<Mine>(
    () => patient.me(token!),
    [token],
    { enabled: !!token, onExpired: signOut },
  );

  const shops = mine?.pharmacies ?? [];
  const named = mine?.account.display_name ?? "";

  return (
    <Page headered refreshing={refreshing} onRefresh={refresh}>
      {/* WHOSE RECORD THIS IS, said once at the top. A record screen that
          does not name the person it belongs to is a screen somebody has to
          take on trust, and more than one person uses a handset here. The
          name is fetched, so the name's spot waits; the avatar is drawn from
          the name, so it waits with it. */}
      <View
        style={{ flexDirection: "row", alignItems: "center", gap: space.step }}
      >
        {loading ? (
          <Bone w={40} h={40} round={20} />
        ) : (
          <Avatar seed={named || "rx5000"} size={40} />
        )}
        <View style={{ flex: 1 }}>
          {loading ? <Bone w="52%" h={16} /> : <Body>{named || "Your record"}</Body>}
          <Small>
            {loading
              ? ""
              : shops.length === 1
                ? "One pharmacy"
                : `${shops.length} pharmacies`}
          </Small>
        </View>
      </View>

      <Trouble says={error ?? undefined} />

      {/* The heading of each pharmacy's block is not drawn here because it
          is not known yet either; what IS known is that there will be
          blocks, and roughly how tall. */}
      {loading ? (
        <>
          <BoneCard lines={3} />
          <BoneCard lines={4} />
        </>
      ) : null}

      {shops.length === 0 ? (
        <Nothing says="Add a pharmacy." />
      ) : null}

      {shops.map((shop) => {
        if (shop.unavailable) {
          return (
            <Card key={shop.link_id} tinted>
              <Shop name={shop.pharmacy} colour={c.soft} />
              <Body soft>{shop.unavailable}</Body>
            </Card>
          );
        }
        const r = shop.record;
        if (!r) return null;
        return (
          <View key={shop.link_id} style={{ gap: space.step }}>
            <Shop name={shop.pharmacy} colour={c.navy} />

            <Card tinted>
              {r.allergies ? (
                <View
                  style={{
                    flexDirection: "row",
                    alignItems: "center",
                    gap: space.tight,
                  }}
                >
                  <Warning size={16} weight="fill" color={c.stop} />
                  <Section>ALLERGIES</Section>
                </View>
              ) : null}
              <Field label="Allergies" value={r.allergies} missing="none" />
              <Field label="Conditions" value={r.conditions} missing="none" />
              {r.medical_aid ? (
                <Field
                  label="Medical aid"
                  value={`${r.medical_aid}  ${r.member_number}`.trim()}
                />
              ) : null}
              {r.owed > 0 ? (
                <Field label="Owing" value={`$${r.owed.toFixed(2)}`} />
              ) : null}
            </Card>

            {r.scripts.length > 0 ? (
              <Card>
                <View
                  style={{
                    flexDirection: "row",
                    alignItems: "center",
                    gap: space.tight,
                  }}
                >
                  <Prescription size={16} weight="bold" color={c.soft} />
                  <Field label="Scripts" value={r.scripts.length} />
                </View>
                {r.scripts.slice(0, 5).map((s) => (
                  <View key={s.rx_number} style={{ gap: 2 }}>
                    <Body>
                      {s.items.map((i) => i.product).join(", ") || s.rx_number}
                    </Body>
                    <Small>
                      {[when(s.date), s.doctor, s.status]
                        .filter(Boolean)
                        .join(" · ")}
                    </Small>
                  </View>
                ))}
                {r.scripts.length > 5 ? (
                  <Small>{`and ${r.scripts.length - 5} more`}</Small>
                ) : null}
              </Card>
            ) : null}

            {r.history.length > 0 ? (
              <Card>
                <View
                  style={{
                    flexDirection: "row",
                    alignItems: "center",
                    gap: space.tight,
                  }}
                >
                  <Pill size={16} weight="bold" color={c.soft} />
                  <Field label="Dispensed" value={r.history.length} />
                </View>
                {r.history.slice(0, 8).map((h, i) => (
                  <View key={`${h.product}-${i}`} style={{ gap: 2 }}>
                    <Body>{`${h.product}  ${h.quantity}`}</Body>
                    <Small>{said(h)}</Small>
                    {/* The rating they left, where they left one. Reported
                        rather than asked for: the asking happens once, on
                        home, about the whole handover. */}
                    {h.rating > 0 ? (
                      <Stars value={h.rating} size={13} />
                    ) : null}
                  </View>
                ))}
              </Card>
            ) : null}
          </View>
        );
      })}
    </Page>
  );
}

/** A pharmacy's name as the heading of its own block. */
function Shop({ name, colour }: { name: string; colour: string }) {
  return (
    <View
      style={{ flexDirection: "row", alignItems: "center", gap: space.tight }}
    >
      <Storefront size={16} weight="bold" color={colour} />
      <Section>{name}</Section>
    </View>
  );
}
