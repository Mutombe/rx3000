/**
 * Today at a glance: the shop's own numbers, on the phone of whoever owns it.
 *
 * WHY THIS IS NOT A DASHBOARD
 *
 * It reads `/api/reports/command-centre`, which is the same call the laptop's
 * command centre makes, and it computes nothing. Every figure is money or
 * leads to money, each one is compared with the period before it so it can be
 * read as good or bad, and the things to do about them arrive already ranked
 * by what they are worth and already worded. Two screens answering the same
 * question with their own arithmetic is how a pharmacy comes to trust neither.
 *
 * WHAT A PHONE GETS AND A LAPTOP DOES NOT
 *
 * A phone is read standing up, by somebody who is not at the shop. So it is
 * the four figures that would change what they do this morning, the branch
 * league under them, and the actions; not the fourteen day chart, which needs
 * a wide screen to say anything, and not the tables, which need a mouse.
 *
 * SCOPED SKELETONS, which is this app's rule. Every LABEL here is ours and is
 * drawn on the first frame. Only the figures wait, each at the width it will
 * be, so nothing on this screen moves when the reply lands.
 */
import React from "react";
import { View } from "react-native";

import { staff, type Glance } from "@rx5000/api";
import {
  Body,
  Bone,
  BoneCard,
  Card,
  Field,
  Nothing,
  Page,
  Row,
  Section,
  Small,
  Trouble,
  space,
  useColours,
} from "@rx5000/ui";
import {
  ArrowDown,
  ArrowUp,
  Buildings,
  Calendar,
  Clock,
  Package,
  Warning,
} from "phosphor-react-native";

import { useLoad } from "../lib/useLoad";
import { useWho } from "../lib/who";

/** Money, the way somebody says it out loud. */
function money(value: number | null | undefined): string {
  if (value === null || value === undefined) return "";
  const n = Math.abs(value);
  if (n >= 1000) return `$${(value / 1000).toFixed(1)}k`;
  return `$${value.toFixed(n < 100 ? 2 : 0)}`;
}

export default function Today() {
  const { held, signOut } = useWho();
  const c = useColours();
  const token = held.staff;

  const { data, loading, refreshing, error, refresh } = useLoad<Glance>(
    () => staff.glance(token!),
    [token],
    { enabled: !!token, onExpired: () => signOut("staff") },
  );

  if (!token) {
    return (
      <Page headered>
        <Nothing says="Sign in with your dispensary username to see today's figures." />
      </Page>
    );
  }

  const up = (data?.today.change ?? 0) >= 0;

  return (
    <Page headered refreshing={refreshing} onRefresh={refresh}>
      <Trouble says={error ?? undefined} />

      {/* ---------------------------------------------------- the takings */}
      <Card tinted>
        <View
          style={{ flexDirection: "row", alignItems: "center", gap: space.tight }}
        >
          <Calendar size={16} weight="bold" color={c.soft} />
          <Section>TAKINGS TODAY</Section>
        </View>
        {loading ? (
          <Bone w="46%" h={30} />
        ) : (
          <Body>{`${money(data?.today.value)}  ·  ${data?.today.sales ?? 0} sales`}</Body>
        )}
        {loading ? (
          <Bone w="62%" h={12} />
        ) : data?.today.change === null || data?.today.change === undefined ? (
          <Small>No figures for the same day last week to compare with.</Small>
        ) : (
          <View
            style={{ flexDirection: "row", alignItems: "center", gap: 6 }}
          >
            {up ? (
              <ArrowUp size={14} weight="bold" color={c.go} />
            ) : (
              <ArrowDown size={14} weight="bold" color={c.stop} />
            )}
            <Small>
              {`${Math.abs(Math.round(data.today.change))}% against ${data.today.compared_with}`}
            </Small>
          </View>
        )}
      </Card>

      {/* ------------------------------------------------- what needs doing */}
      <View style={{ flexDirection: "row", gap: space.wide }}>
        <Field
          label="Repeats due today"
          value={data ? `${data.repeats.due_today}` : undefined}
          waiting={loading}
          wide={34}
        />
        <Field
          label="Worth"
          value={data ? money(data.repeats.due_today_value) : undefined}
          waiting={loading}
          wide={60}
        />
      </View>

      <View style={{ flexDirection: "row", gap: space.wide }}>
        <Field
          label="Owed to the shop"
          value={data ? money(data.money.owed_to_us) : undefined}
          waiting={loading}
          wide={66}
        />
        <Field
          label="Accounts"
          value={data ? `${data.money.owed_to_us_count}` : undefined}
          waiting={loading}
          wide={34}
        />
      </View>

      {/* ------------------------------------------------------- the shelf */}
      <Card>
        <View
          style={{ flexDirection: "row", alignItems: "center", gap: space.tight }}
        >
          <Package size={16} weight="bold" color={c.soft} />
          <Section>THE SHELF</Section>
        </View>
        <View style={{ flexDirection: "row", gap: space.wide }}>
          <Field
            label="Short lines"
            value={data ? `${data.shelf.short_lines}` : undefined}
            waiting={loading}
            wide={34}
          />
          <Field
            label="To reorder"
            value={data ? money(data.shelf.reorder_cost) : undefined}
            waiting={loading}
            wide={60}
          />
        </View>
        <View
          style={{ flexDirection: "row", alignItems: "center", gap: space.tight }}
        >
          <Warning size={14} weight="fill" color={c.stop} />
          {loading ? (
            <Bone w="56%" h={12} />
          ) : (
            <Small>
              {`${data?.shelf.expiring_batches ?? 0} batches expiring, ${money(data?.shelf.expiring_value)} on the shelf`}
            </Small>
          )}
        </View>
      </Card>

      {/* ----------------------------------------------------- the branches */}
      <View
        style={{ flexDirection: "row", alignItems: "center", gap: space.tight }}
      >
        <Buildings size={16} weight="bold" color={c.soft} />
        <Section>{`BY BRANCH, LAST ${data?.days ?? 14} DAYS`}</Section>
      </View>
      {loading ? (
        <BoneCard lines={3} />
      ) : (data?.branches ?? []).length === 0 ? (
        <Nothing says="No takings at any branch in this window." />
      ) : (
        <View style={{ gap: space.snug }}>
          {(data?.branches ?? []).slice(0, 6).map((b) => (
            <Row
              key={b.branch_id}
              title={b.branch}
              note={`${money(b.value)} from ${b.count} sales`}
            />
          ))}
        </View>
      )}

      {/* ------------------------------------------------- what to do first */}
      <View
        style={{ flexDirection: "row", alignItems: "center", gap: space.tight }}
      >
        <Clock size={16} weight="bold" color={c.soft} />
        <Section>WORTH DOING FIRST</Section>
      </View>
      {loading ? (
        <>
          <BoneCard lines={2} />
          <BoneCard lines={2} />
        </>
      ) : (data?.actions ?? []).length === 0 ? (
        <Nothing says="Nothing is waiting. The shop is straight." />
      ) : (
        (data?.actions ?? []).slice(0, 5).map((a, i) => (
          <Card key={i}>
            {/* The server's own wording, shown and never rewritten: the
                laptop and the phone must not describe the same number
                differently. */}
            <Body>{a.title || a.says || "Something to look at"}</Body>
            {a.title && a.says ? <Small>{a.says}</Small> : null}
            {a.worth ? <Small>{`Worth ${money(a.worth)}`}</Small> : null}
          </Card>
        ))
      )}
    </Page>
  );
}
