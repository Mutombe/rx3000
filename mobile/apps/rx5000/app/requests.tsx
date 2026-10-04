/**
 * What you have asked for, and where each one got to.
 *
 * THE SERVER OWNS THE WORDING. Each row arrives with a `says` sentence
 * already written, so this screen does not turn a status word into English
 * and the app and the pharmacy's own screens cannot describe the same state
 * differently. A refusal carries the pharmacist's reason, which is the whole
 * difference between a "no" and a phone call to find out why.
 */
import React from "react";
import { View } from "react-native";

import {
  ApiError,
  patient,
  type PatientMessage,
  type RepeatRequest,
} from "@rx5000/api";
import {
  Body,
  BoneCard,
  Button,
  Card,
  Nothing,
  Page,
  Small,
  Trouble,
  space,
  useColours,
} from "@rx5000/ui";
import {
  CheckCircle,
  ChatCircleText,
  Hourglass,
  Prohibit,
  XCircle,
} from "phosphor-react-native";

import { useLoad } from "../lib/useLoad";
import { usePatient } from "../lib/who";

type Both = {
  requests: RepeatRequest[];
  messages: PatientMessage[];
};

export default function Requests() {
  const { token, signOut } = usePatient();
  const c = useColours();
  const { data, loading, refreshing, error, refresh, reload } = useLoad<Both>(
    async () => {
      const [repeats, messages] = await Promise.all([
        patient.repeats(token!),
        patient.messages(token!),
      ]);
      return { requests: repeats.requests, messages: messages.messages };
    },
    [token],
    { enabled: !!token, onExpired: signOut },
  );

  const rows = data?.requests ?? [];
  const said = data?.messages ?? [];

  const drop = async (row: RepeatRequest) => {
    if (!token) return;
    await patient.unask(token, row.id, row.pharmacy_id).catch(() => {});
    reload();
  };

  return (
    <Page headered refreshing={refreshing} onRefresh={refresh}>
      <Trouble says={error ?? undefined} />

      {loading ? (
        <>
          <BoneCard lines={2} />
          <BoneCard lines={2} />
          <BoneCard lines={3} />
        </>
      ) : null}

      {!loading && rows.length === 0 && said.length === 0 ? (
        <Nothing says="You have not asked for anything yet." />
      ) : null}

      {/* Questions and corrections, with the pharmacy's own words where they
          have replied. The reply is shown HERE and never in a notification:
          a pharmacist's answer is the one genuinely private thing in this
          feature, and a locked screen is where it would be read out. */}
      <View style={{ gap: space.snug }}>
        {said.map((m) => (
          <Card key={`m-${m.pharmacy_id}-${m.id}`} tinted>
            <Lead
              icon={
                m.status === "answered" || m.status === "applied" ? (
                  <CheckCircle size={20} weight="fill" color={c.go} />
                ) : m.status === "declined" ? (
                  <Prohibit size={20} color={c.stop} />
                ) : m.status === "withdrawn" ? (
                  <XCircle size={20} color={c.faint} />
                ) : (
                  <ChatCircleText size={20} color={c.navy} />
                )
              }
            >
              {m.kind === "detail"
                ? `${m.field_said}: ${m.proposed}`
                : m.body}
            </Lead>
            <Small>{`${m.says} · ${m.pharmacy}`}</Small>
            {m.reply ? <Body>{m.reply}</Body> : null}
            {m.status === "asked" ? (
              <Button
                quiet
                onPress={async () => {
                  if (!token) return;
                  await patient
                    .withdraw(token, m.id, m.pharmacy_id)
                    .catch(() => {});
                  reload();
                }}
              >
                Withdraw
              </Button>
            ) : null}
          </Card>
        ))}
      </View>

      <View style={{ gap: space.snug }}>
        {rows.map((r) => (
          <Card key={`${r.pharmacy_id}-${r.id}`}>
            <Lead
              icon={
                r.status === "ready" || r.status === "collected" ? (
                  <CheckCircle size={20} weight="fill" color={c.go} />
                ) : r.status === "declined" ? (
                  <Prohibit size={20} color={c.stop} />
                ) : r.status === "cancelled" ? (
                  <XCircle size={20} color={c.faint} />
                ) : (
                  <Hourglass size={20} color={c.navy} />
                )
              }
            >
              {r.product}
            </Lead>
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

/**
 * A line with its state as a mark beside it.
 *
 * THE MARK IS NOT THE ONLY THING SAYING IT. The sentence under every row is
 * the server's own wording and says the state in words; the icon is there so
 * the state can be found by eye down a list of twenty. Colour alone would
 * leave a colour blind reader with a list of identical cards, and an icon
 * alone would leave anybody else guessing which of two circles meant no.
 */
function Lead({
  icon,
  children,
}: {
  icon: React.ReactNode;
  children: React.ReactNode;
}) {
  return (
    <View style={{ flexDirection: "row", alignItems: "center", gap: space.step }}>
      {icon}
      <View style={{ flex: 1 }}>
        <Body>{children}</Body>
      </View>
    </View>
  );
}
