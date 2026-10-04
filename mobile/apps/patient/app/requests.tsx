/**
 * What you have asked for, and where each one got to.
 *
 * THE SERVER OWNS THE WORDING. Each row arrives with a `says` sentence
 * already written, so this screen does not turn a status word into English
 * and the app and the pharmacy's own screens cannot describe the same state
 * differently. A refusal carries the pharmacist's reason, which is the whole
 * difference between a "no" and a phone call to find out why.
 */
import React, { useCallback, useState } from "react";
import { useFocusEffect } from "expo-router";
import { View } from "react-native";

import { ApiError, patient, type RepeatRequest } from "@rx5000/api";
import {
  Body,
  Button,
  Card,
  Nothing,
  Page,
  Small,
  Trouble,
  Waiting,
  space,
} from "@rx5000/ui";

import { useSession } from "../lib/session";

export default function Requests() {
  const { token, signOut } = useSession();
  const [rows, setRows] = useState<RepeatRequest[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [trouble, setTrouble] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!token) return;
    setBusy(true);
    try {
      setRows((await patient.repeats(token)).requests);
      setTrouble(null);
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) return void signOut();
      setTrouble(e instanceof ApiError ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }, [token, signOut]);

  useFocusEffect(
    useCallback(() => {
      load();
    }, [load]),
  );

  const drop = async (row: RepeatRequest) => {
    if (!token) return;
    try {
      await patient.unask(token, row.id, row.pharmacy_id);
    } catch (e) {
      setTrouble(e instanceof ApiError ? e.message : String(e));
    }
    load();
  };

  if (!rows && busy) return <Waiting says="One moment" />;

  return (
    <Page headered busy={busy} onRefresh={load}>
      <Trouble says={trouble} />

      {rows && rows.length === 0 ? (
        <Nothing says="You have not asked for anything yet." />
      ) : null}

      <View style={{ gap: space.snug }}>
        {(rows ?? []).map((r) => (
          <Card key={`${r.pharmacy_id}-${r.id}`}>
            <Body>{r.product}</Body>
            <Small>{`${r.says} · ${r.pharmacy}`}</Small>
            {r.status === "asked" ? (
              <Button quiet onPress={() => drop(r)}>
                Cancel
              </Button>
            ) : null}
          </Card>
        ))}
      </View>
    </Page>
  );
}
