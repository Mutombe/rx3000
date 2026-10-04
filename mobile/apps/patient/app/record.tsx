/**
 * The record: what is on file at each pharmacy.
 *
 * DIVIDED BY PHARMACY HERE, unlike the home screen, and for the opposite
 * reason. Home answers "what do I need to do", where the pharmacy is a detail
 * on the line. This answers "what does my pharmacy have on me", where the
 * pharmacy is the question, and a merged list would be a record belonging to
 * nobody that no pharmacist could be asked about.
 *
 * ALLERGIES FIRST, always. It is the one line on here that matters in an
 * emergency, and it is the one a person is most often asked to recite.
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
  Title,
  Trouble,
  Waiting,
  space,
} from "@rx5000/ui";

import { useSession } from "../lib/session";

export default function RecordScreen() {
  const { token } = useSession();
  const [mine, setMine] = useState<Mine | null>(null);
  const [busy, setBusy] = useState(true);
  const [trouble, setTrouble] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!token) return;
    try {
      setMine(await patient.me(token));
    } catch (e) {
      setTrouble(e instanceof ApiError ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }, [token]);

  useEffect(() => {
    load();
  }, [load]);

  if (busy) return <Waiting says="Fetching your record" />;

  return (
    <Page>
      <Title>My record</Title>
      <Trouble says={trouble} />

      {(mine?.pharmacies ?? []).length === 0 ? (
        <Nothing says="Add a pharmacy and what they hold for you will show here." />
      ) : null}

      {(mine?.pharmacies ?? []).map((shop) => {
        if (shop.unavailable) {
          return (
            <Card key={shop.link_id} tinted>
              <Section>{shop.pharmacy.toUpperCase()}</Section>
              <Body soft>{shop.unavailable}</Body>
            </Card>
          );
        }
        const r = shop.record ?? {};
        const scripts = (r.scripts as Record<string, unknown>[]) ?? [];
        const history = (r.history as Record<string, unknown>[]) ?? [];
        return (
          <View key={shop.link_id} style={{ gap: space.step }}>
            <Section>{shop.pharmacy.toUpperCase()}</Section>

            <Card tinted>
              <Field
                label="Allergies"
                value={r.allergies as string}
                missing="none recorded"
              />
              <Field
                label="Ongoing conditions"
                value={r.chronic_conditions as string}
                missing="none recorded"
              />
              {typeof r.owed === "number" && r.owed > 0 ? (
                <Field label="Owing" value={`$${r.owed.toFixed(2)}`} />
              ) : null}
            </Card>

            {scripts.length > 0 ? (
              <Card>
                <Field label="Scripts on file" value={scripts.length} />
                {scripts.slice(0, 6).map((s, i) => (
                  <View key={i} style={{ gap: space.hair }}>
                    <Body>
                      {String(
                        s.what ??
                          (Array.isArray(s.items)
                            ? (s.items as unknown[]).length + " item(s)"
                            : "A script"),
                      )}
                    </Body>
                    <Small>
                      {String(s.date_prescribed ?? s.when ?? "")}
                      {s.doctor ? ` · ${String(s.doctor)}` : ""}
                    </Small>
                  </View>
                ))}
                {scripts.length > 6 ? (
                  <Small>{`and ${scripts.length - 6} more`}</Small>
                ) : null}
              </Card>
            ) : null}

            {history.length > 0 ? (
              <Card>
                <Field label="Dispensed" value={`${history.length} recently`} />
                {history.slice(0, 8).map((h, i) => (
                  <View key={i} style={{ gap: space.hair }}>
                    <Body>{String(h.what ?? h.product ?? "A medicine")}</Body>
                    <Small>{String(h.when ?? h.dispensed_at ?? "")}</Small>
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
