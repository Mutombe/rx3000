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
import React, { useCallback, useEffect, useState } from "react";
import { View } from "react-native";

import { ApiError, patient, type Mine } from "@rx5000/api";
import {
  Body,
  Card,
  Field,
  Nothing,
  Page,
  Section,
  Small,
  Trouble,
  Waiting,
  space,
} from "@rx5000/ui";

import { useSession } from "../lib/session";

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

export default function RecordScreen() {
  const { token, signOut } = useSession();
  const [mine, setMine] = useState<Mine | null>(null);
  const [busy, setBusy] = useState(true);
  const [trouble, setTrouble] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!token) return;
    setBusy(true);
    try {
      setMine(await patient.me(token));
      setTrouble(null);
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) return void signOut();
      setTrouble(e instanceof ApiError ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }, [token, signOut]);

  useEffect(() => {
    load();
  }, [load]);

  if (busy && !mine) return <Waiting says="Fetching your record" />;

  const shops = mine?.pharmacies ?? [];

  return (
    <Page headered busy={busy} onRefresh={load}>
      <Trouble says={trouble} />

      {shops.length === 0 ? (
        <Nothing says="Add a pharmacy to see what they hold." />
      ) : null}

      {shops.map((shop) => {
        if (shop.unavailable) {
          return (
            <Card key={shop.link_id} tinted>
              <Section>{shop.pharmacy}</Section>
              <Body soft>{shop.unavailable}</Body>
            </Card>
          );
        }
        const r = shop.record;
        if (!r) return null;
        return (
          <View key={shop.link_id} style={{ gap: space.step }}>
            <Section>{shop.pharmacy}</Section>

            <Card tinted>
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
                <Field label="Scripts" value={r.scripts.length} />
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
                <Field label="Dispensed" value={r.history.length} />
                {r.history.slice(0, 8).map((h, i) => (
                  <View key={`${h.product}-${i}`} style={{ gap: 2 }}>
                    <Body>{`${h.product}  ${h.quantity}`}</Body>
                    <Small>{[when(h.on), h.how].filter(Boolean).join(" · ")}</Small>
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
