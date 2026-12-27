import { useMemo, useState } from "react";
import { createFileRoute, useNavigate } from "@tanstack/react-router";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Search } from "lucide-react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Banner } from "@astryxdesign/core/Banner";
import { Button } from "@astryxdesign/core/Button";
import { Card } from "@astryxdesign/core/Card";
import { Divider } from "@astryxdesign/core/Divider";
import { EmptyState } from "@astryxdesign/core/EmptyState";
import { Grid, GridSpan } from "@astryxdesign/core/Grid";
import { Heading } from "@astryxdesign/core/Heading";
import { Icon } from "@astryxdesign/core/Icon";
import { Link } from "@astryxdesign/core/Link";
import { List, ListItem } from "@astryxdesign/core/List";
import { SegmentedControl, SegmentedControlItem } from "@astryxdesign/core/SegmentedControl";
import { Skeleton } from "@astryxdesign/core/Skeleton";
import { HStack, StackItem, VStack } from "@astryxdesign/core/Stack";
import { StatusDot } from "@astryxdesign/core/StatusDot";
import { Table, proportional } from "@astryxdesign/core/Table";
import { Text } from "@astryxdesign/core/Text";
import { TextInput } from "@astryxdesign/core/TextInput";
import { chainName } from "@/components/ChainIcon";
import { RiskBadge } from "@/components/RiskBadge";
import { useOrganization } from "@/contexts/OrganizationContext";
import { apiErrorMessage, endpoints } from "@/lib/api";
import { CHAINS, DEMO_WALLETS, formatDate, parseTimestamp, relativeTime, riskLabelFor, validateAddress } from "@/lib/chain";
import type { Analysis, Chain } from "@/lib/types";

export const Route = createFileRoute("/_authenticated/dashboard")({
  head: () => ({
    meta: [
      { title: "Dashboard · MKChain" },
      { name: "description", content: "Recent traces, risk scores and watchlist alerts for your workspace." },
    ],
  }),
  component: DashboardPage,
});

const CHART_DAYS = 14;
const isSevere = (a: Analysis) => {
  const label = a.risk_label ?? riskLabelFor(a.risk_score);
  return label === "CRITICAL" || label === "HIGH";
};

function shortAddress(address?: string) {
  if (!address) return "—";
  return address.length > 14 ? `${address.slice(0, 8)}…${address.slice(-4)}` : address;
}

/** One figure: label, number, and what it is measured against. */
const STAT_TONE = {
  accent: "border-l-primary",
  danger: "border-l-danger",
  info: "border-l-chain-eth",
  warning: "border-l-warning",
} as const;

function Stat({
  label,
  value,
  note,
  isLoading,
  tone,
}: {
  label: string;
  value: number;
  note: string;
  isLoading: boolean;
  tone: keyof typeof STAT_TONE;
}) {
  return (
    <Card padding={5} className={`border-l-4 ${STAT_TONE[tone]}`}>
      <VStack gap={1}>
        <Text type="supporting" color="secondary">{label}</Text>
        {isLoading ? <Skeleton width={48} height={32} /> : <Text type="display-3" hasTabularNumbers>{value.toLocaleString("en-US")}</Text>}
        <Text type="supporting" color="secondary">{note}</Text>
      </VStack>
    </Card>
  );
}

/** Cases traced per day, split into critical or high (the only colored series) and the rest. */
function CasesChart({ analyses }: { analyses: Analysis[] }) {
  const data = useMemo(() => {
    const today = new Date();
    today.setHours(0, 0, 0, 0);
    const days = Array.from({ length: CHART_DAYS }, (_, i) => {
      const d = new Date(today);
      d.setDate(today.getDate() - (CHART_DAYS - 1 - i));
      return { key: d.toDateString(), day: d.toLocaleDateString("en-US", { month: "short", day: "numeric" }), severe: 0, other: 0 };
    });
    const byKey = new Map(days.map((d) => [d.key, d]));
    for (const a of analyses) {
      const when = parseTimestamp(a.created_at ?? a.analyzed_at);
      if (!when) continue;
      when.setHours(0, 0, 0, 0);
      const slot = byKey.get(when.toDateString());
      if (!slot) continue;
      if (isSevere(a)) slot.severe += 1;
      else slot.other += 1;
    }
    return days;
  }, [analyses]);

  const severeTotal = data.reduce((n, d) => n + d.severe, 0);
  const total = data.reduce((n, d) => n + d.severe + d.other, 0);

  return (
    <Card padding={6} height="100%">
      <VStack gap={5}>
        <HStack gap={4} justify="between" vAlign="start" wrap="wrap">
          <VStack gap={1}>
            <Text weight="medium">Cases traced, last {CHART_DAYS} days</Text>
            <Text type="supporting" color="secondary">
              {total.toLocaleString("en-US")} traced · {severeTotal.toLocaleString("en-US")} critical or high
            </Text>
          </VStack>
          <HStack gap={4} vAlign="center">
            <HStack gap={1.5} vAlign="center">
              <StatusDot variant="error" label="Critical or high" />
              <Text type="supporting" color="secondary">Critical or high</Text>
            </HStack>
            <HStack gap={1.5} vAlign="center">
              <StatusDot variant="accent" label="Medium or low" />
              <Text type="supporting" color="secondary">Medium or low</Text>
            </HStack>
          </HStack>
        </HStack>
        <ResponsiveContainer width="100%" height={300}>
          <BarChart data={data} margin={{ top: 4, right: 0, bottom: 0, left: -20 }} barCategoryGap="28%">
            <CartesianGrid vertical={false} stroke="var(--border)" />
            <XAxis
              dataKey="day"
              tickLine={false}
              axisLine={false}
              interval="preserveStartEnd"
              minTickGap={24}
              tick={{ fill: "var(--muted-foreground)", fontSize: 11, fontFamily: "var(--font-mono)" }}
            />
            <YAxis
              allowDecimals={false}
              tickLine={false}
              axisLine={false}
              tick={{ fill: "var(--muted-foreground)", fontSize: 11, fontFamily: "var(--font-mono)" }}
            />
            <Tooltip
              cursor={{ fill: "var(--muted)" }}
              contentStyle={{
                background: "var(--popover)",
                border: "1px solid var(--border)",
                borderRadius: 8,
                fontSize: 12,
                color: "var(--foreground)",
              }}
            />
            <Bar dataKey="severe" name="Critical or high" stackId="cases" fill="var(--danger)" />
            <Bar dataKey="other" name="Medium or low" stackId="cases" fill="var(--primary)" fillOpacity={0.55} radius={[4, 4, 0, 0]} />
          </BarChart>
        </ResponsiveContainer>
      </VStack>
    </Card>
  );
}

function QuickTrace() {
  const navigate = useNavigate();
  const [address, setAddress] = useState("");
  const [chain, setChain] = useState<Chain>("eth");
  const [hops, setHops] = useState("2");
  const validation = validateAddress(address.trim(), chain);

  const mutation = useMutation({
    mutationFn: (vars: { address: string; chain: Chain; hops: number }) =>
      endpoints.analyze({ address: vars.address.trim(), chain: vars.chain, hops: vars.hops }),
    onSuccess: (data) => {
      if (data?.id) navigate({ to: "/results/$id", params: { id: String(data.id) } });
    },
  });

  function submit(e?: React.FormEvent) {
    e?.preventDefault();
    if (!validation.valid || mutation.isPending) return;
    mutation.mutate({ address, chain, hops: Number(hops) });
  }

  return (
    <Card padding={6}>
      <form onSubmit={submit}>
        <VStack gap={4}>
          <VStack gap={1}>
            <Text weight="medium">Trace an address</Text>
            <Text type="supporting" color="secondary">Scores the wallet and opens the result</Text>
          </VStack>
          <TextInput
            label="Address"
            value={address}
            onChange={(v) => setAddress(v)}
            onEnter={() => submit()}
            placeholder={chain === "btc" ? "bc1…, 1… or 3…" : "0x…"}
            {...(address.trim() ? { description: validation.hint } : {})}
            hasSpellCheck={false}
            controlClassName="font-data"
          />
          <HStack gap={6} wrap="wrap" vAlign="end">
            <SegmentedControl label="Chain" value={chain} onChange={(v) => setChain(v as Chain)} size="sm">
              {CHAINS.map((c) => (
                <SegmentedControlItem key={c.id} value={c.id} label={c.short} />
              ))}
            </SegmentedControl>
            <SegmentedControl label="Hops" value={hops} onChange={setHops} size="sm">
              <SegmentedControlItem value="1" label="1" />
              <SegmentedControlItem value="2" label="2" />
              <SegmentedControlItem value="3" label="3" />
            </SegmentedControl>
            <StackItem size="fill">
              <HStack justify="end">
                <Button
                  type="submit"
                  label={mutation.isPending ? "Tracing" : "Trace"}
                  variant="primary"
                  isLoading={mutation.isPending}
                  isDisabled={!validation.valid}
                />
              </HStack>
            </StackItem>
          </HStack>
          {mutation.isError ? (
            <Banner status="error" title="Trace failed" description={apiErrorMessage(mutation.error)} />
          ) : null}
          <HStack gap={2} vAlign="center" wrap="wrap">
            <Text type="supporting" color="secondary">Try</Text>
            {DEMO_WALLETS.slice(0, 3).map((dw) => (
              <Button
                key={dw.label}
                label={dw.label}
                variant="ghost"
                size="sm"
                onClick={() => {
                  setAddress(dw.address);
                  setChain(dw.chain);
                }}
              />
            ))}
          </HStack>
        </VStack>
      </form>
    </Card>
  );
}

function CaseTable({ analyses, isLoading }: { analyses: Analysis[]; isLoading: boolean }) {
  const [filter, setFilter] = useState("");
  const q = filter.trim().toLowerCase();
  const rows = analyses
    .filter(
      (a) =>
        !q ||
        (a.address ?? "").toLowerCase().includes(q) ||
        (a.chain ?? "").toLowerCase().includes(q) ||
        (a.risk_label ?? riskLabelFor(a.risk_score)).toLowerCase().includes(q),
    )
    .slice(0, 8) as unknown as Array<Analysis & Record<string, unknown>>;

  return (
    <Card padding={0}>
      <VStack gap={0}>
        <HStack gap={4} justify="between" vAlign="center" wrap="wrap" className="px-6 py-4">
          <VStack gap={1}>
            <Text weight="medium">Recent cases</Text>
            <Text type="supporting" color="secondary">Newest first, scored when traced</Text>
          </VStack>
          <HStack gap={3} vAlign="center">
            <TextInput
              label="Filter cases"
              isLabelHidden
              value={filter}
              onChange={(v) => setFilter(v)}
              placeholder="Filter"
              startIcon={<Icon icon={Search} size="sm" color="secondary" />}
              size="sm"
              width={200}
            />
            <Link href="/history">All cases</Link>
          </HStack>
        </HStack>
        <Divider />
        {isLoading ? (
          <VStack gap={3} className="p-6">
            {[0, 1, 2, 3].map((i) => (
              <Skeleton key={i} width="100%" height={40} index={i} />
            ))}
          </VStack>
        ) : rows.length === 0 ? (
          <EmptyState
            isCompact
            title={q ? "No cases match this filter" : "No cases yet"}
            description={q ? "Try an address prefix, a chain or a risk level" : "Trace an address above and it will appear here"}
          />
        ) : (
          <Table
            data={rows}
            idKey="id"
            density="balanced"
            dividers="rows"
            hasHover
            columns={[
              {
                key: "address",
                header: "Address",
                width: proportional(3),
                renderCell: (a) => <Text type="code">{shortAddress(a.address)}</Text>,
              },
              {
                key: "chain",
                header: "Chain",
                width: proportional(2),
                renderCell: (a) => <Text type="supporting">{chainName(a.chain)}</Text>,
              },
              {
                key: "risk",
                header: "Risk",
                width: proportional(2),
                renderCell: (a) => <RiskBadge score={a.risk_score} label={a.risk_label} />,
              },
              {
                key: "created_at",
                header: "Traced",
                width: proportional(3),
                renderCell: (a) => (
                  <Text type="supporting" color="secondary" hasTabularNumbers>
                    {formatDate(a.created_at ?? a.analyzed_at)}
                  </Text>
                ),
              },
              {
                key: "open",
                header: "",
                width: proportional(1),
                align: "end",
                renderCell: (a) => (
                  <Link href={`/results/${encodeURIComponent(String(a.id))}`} aria-label={`Open case ${shortAddress(a.address)}`}>
                    Open
                  </Link>
                ),
              },
            ]}
          />
        )}
      </VStack>
    </Card>
  );
}

/** Ranked rows with thin bars: smaller and different in kind from the main chart. */
/** Full class strings so Tailwind sees them; each color is a risk level or a chain. */
const BAR_TONE = {
  critical: "[&::-moz-progress-bar]:bg-critical [&::-webkit-progress-value]:bg-critical",
  high: "[&::-moz-progress-bar]:bg-risk-high [&::-webkit-progress-value]:bg-risk-high",
  medium: "[&::-moz-progress-bar]:bg-warning [&::-webkit-progress-value]:bg-warning",
  low: "[&::-moz-progress-bar]:bg-success [&::-webkit-progress-value]:bg-success",
  eth: "[&::-moz-progress-bar]:bg-chain-eth [&::-webkit-progress-value]:bg-chain-eth",
  btc: "[&::-moz-progress-bar]:bg-chain-btc [&::-webkit-progress-value]:bg-chain-btc",
  polygon: "[&::-moz-progress-bar]:bg-chain-polygon [&::-webkit-progress-value]:bg-chain-polygon",
} as const;
type BarTone = keyof typeof BAR_TONE;
const DOT_TONE: Record<BarTone, string> = {
  critical: "bg-critical",
  high: "bg-risk-high",
  medium: "bg-warning",
  low: "bg-success",
  eth: "bg-chain-eth",
  btc: "bg-chain-btc",
  polygon: "bg-chain-polygon",
};

function Breakdown({ title, rows, total }: { title: string; rows: Array<{ label: string; count: number; tone: BarTone }>; total: number }) {
  return (
    <Card padding={6}>
      <VStack gap={4}>
        <Text weight="medium">{title}</Text>
        <VStack gap={3}>
          {rows.map((r) => {
            const pct = total ? Math.round((r.count / total) * 100) : 0;
            return (
              <VStack key={r.label} gap={1.5}>
                <HStack justify="between" vAlign="center">
                  <HStack gap={2} vAlign="center">
                    <span aria-hidden className={`size-2 rounded-full ${DOT_TONE[r.tone]}`} />
                    <Text type="supporting">{r.label}</Text>
                  </HStack>
                  <Text type="supporting" color="secondary" hasTabularNumbers className="font-data">
                    {r.count} · {pct}%
                  </Text>
                </HStack>
                <progress
                  value={pct}
                  max={100}
                  aria-label={`${r.label} ${pct}%`}
                  className={
                    "h-1.5 w-full appearance-none overflow-hidden rounded-full bg-muted [&::-moz-progress-bar]:rounded-full [&::-webkit-progress-bar]:bg-muted [&::-webkit-progress-value]:rounded-full " +
                    BAR_TONE[r.tone]
                  }
                />
              </VStack>
            );
          })}
        </VStack>
      </VStack>
    </Card>
  );
}

export function DashboardPage() {
  const navigate = useNavigate();
  const { currentOrg } = useOrganization();

  const analysesQuery = useQuery({ queryKey: ["analyses", 20], queryFn: () => endpoints.listAnalyses(20) });
  const alertsQuery = useQuery({ queryKey: ["alerts", "feed"], queryFn: () => endpoints.alertFeed(), refetchInterval: 30_000 });
  const watchedQuery = useQuery({ queryKey: ["watched"], queryFn: () => endpoints.watchList() });
  const darkwebQuery = useQuery({ queryKey: ["darkweb", "stats"], queryFn: () => endpoints.darkwebStats() });

  const analyses = analysesQuery.data ?? [];
  const alerts = alertsQuery.data ?? [];
  const watched = watchedQuery.data ?? [];
  const darkweb = darkwebQuery.data;

  const total = analyses.length;
  const severe = analyses.filter(isSevere).length;
  const unread = alerts.filter((a) => !(a.is_read ?? a.read)).length;
  const byLabel = (label: string) => analyses.filter((a) => (a.risk_label ?? riskLabelFor(a.risk_score)) === label).length;
  const byChain = (id: string) => analyses.filter((a) => (a.chain || "eth").toLowerCase() === id).length;

  const categories =
    darkweb?.categories && !Array.isArray(darkweb.categories)
      ? Object.entries(darkweb.categories)
          .sort((a, b) => b[1] - a[1])
          .slice(0, 4)
      : [];

  const today = new Date().toLocaleDateString("en-US", { weekday: "long", month: "long", day: "numeric" });

  return (
    <VStack gap={8} className="mx-auto w-full max-w-7xl px-4 py-8 sm:px-6">
      <HStack gap={4} justify="between" vAlign="end" wrap="wrap" className="rounded-2xl border border-primary/15 bg-primary/5 bg-graph-paper px-6 py-6">
        <VStack gap={1}>
          <Text type="supporting" color="secondary">
            {currentOrg?.name ?? "Personal workspace"} · {today}
          </Text>
          <Heading level={1} type="display-3" weight="medium">Dashboard</Heading>
        </VStack>
        <HStack gap={2}>
          <Button label="Compare wallets" variant="secondary" onClick={() => navigate({ to: "/compare", search: {} })} />
          <Button label="New investigation" variant="primary" onClick={() => navigate({ to: "/analyze", search: {} })} />
        </HStack>
      </HStack>

      {analysesQuery.isError ? (
        <Banner status="error" title="Cases didn't load" description={apiErrorMessage(analysesQuery.error)} />
      ) : null}

      <Grid columns={{ minWidth: 200 }} gap={4}>
        <Stat label="Cases traced" value={total} note={total >= 20 ? "Latest 20 loaded" : "In this workspace"} isLoading={analysesQuery.isLoading} tone="accent" />
        <Stat label="Critical or high" value={severe} note={total ? `${Math.round((severe / total) * 100)}% of traced cases` : "No cases yet"} isLoading={analysesQuery.isLoading} tone="danger" />
        <Stat label="Watched wallets" value={watched.length} note="Checked every 5 minutes" isLoading={watchedQuery.isLoading} tone="info" />
        <Stat label="Unread alerts" value={unread} note={`of ${alerts.length} in the feed`} isLoading={alertsQuery.isLoading} tone="warning" />
      </Grid>

      <Grid columns={3} gap={4} align="stretch" className="max-lg:!grid-cols-1">
        <GridSpan columns={2} className="max-lg:!col-span-1">
          {analysesQuery.isLoading ? <Skeleton width="100%" height={400} /> : <CasesChart analyses={analyses} />}
        </GridSpan>
        <Card padding={0} height="100%">
          <VStack gap={0} height="100%">
            <HStack justify="between" vAlign="center" className="px-5 py-4">
              <Text weight="medium">Alerts</Text>
              <Text type="supporting" color="secondary" hasTabularNumbers>
                {unread ? `${unread} unread` : "All read"}
              </Text>
            </HStack>
            <Divider />
            {alertsQuery.isLoading ? (
              <VStack gap={3} className="p-5">
                <Skeleton width="100%" height={40} index={0} />
                <Skeleton width="100%" height={40} index={1} />
              </VStack>
            ) : alerts.length === 0 ? (
              <EmptyState
                isCompact
                title="No alerts yet"
                description="Watch a wallet to hear when it moves funds"
                actions={<Button label="Watch a wallet" variant="secondary" size="sm" href="/alerts" />}
              />
            ) : (
              <StackItem size="fill">
                <List density="compact" hasDividers>
                  {alerts.slice(0, 6).map((a) => (
                    <ListItem
                      key={a.id}
                      label={a.message ?? "Activity on a watched address"}
                      description={`${shortAddress(a.address)} · ${relativeTime(a.created_at ?? a.timestamp)}`}
                      startContent={
                        <StatusDot
                          variant={(a.alert_type ?? "").toLowerCase() === "high_risk" ? "error" : (a.is_read ?? a.read) ? "neutral" : "accent"}
                          label={(a.is_read ?? a.read) ? "Read" : "Unread"}
                        />
                      }
                      href="/alerts"
                    />
                  ))}
                </List>
              </StackItem>
            )}
            <Divider />
            <HStack className="px-5 py-3">
              <Link href="/alerts">All alerts and watchlist</Link>
            </HStack>
          </VStack>
        </Card>
      </Grid>

      <QuickTrace />

      <CaseTable analyses={analyses} isLoading={analysesQuery.isLoading} />

      <Grid columns={{ minWidth: 280 }} gap={4}>
        <Breakdown
          title="Risk levels"
          total={total}
          rows={[
            { label: "Critical, 85 to 100", count: byLabel("CRITICAL"), tone: "critical" },
            { label: "High, 70 to 84", count: byLabel("HIGH"), tone: "high" },
            { label: "Medium, 40 to 69", count: byLabel("MEDIUM"), tone: "medium" },
            { label: "Low, 0 to 39", count: byLabel("LOW"), tone: "low" },
          ]}
        />
        <Breakdown
          title="Chains"
          total={total}
          rows={CHAINS.map((c) => ({ label: c.name, count: byChain(c.id), tone: c.id as BarTone }))}
        />
        <Card padding={6}>
          <VStack gap={4}>
            <HStack justify="between" vAlign="center">
              <Text weight="medium">Threat database</Text>
              <Link href="/osint">Browse</Link>
            </HStack>
            {darkwebQuery.isError ? (
              <Text type="supporting" color="secondary">The database didn't respond. Matching still runs during traces once it's back.</Text>
            ) : (
              <>
                <HStack gap={8}>
                  <VStack gap={1}>
                    <Text type="supporting" color="secondary">Addresses</Text>
                    {darkwebQuery.isLoading ? <Skeleton width={48} height={24} /> : (
                      <Text type="large" hasTabularNumbers>{(darkweb?.total_addresses ?? 0).toLocaleString("en-US")}</Text>
                    )}
                  </VStack>
                  <VStack gap={1}>
                    <Text type="supporting" color="secondary">Entities</Text>
                    {darkwebQuery.isLoading ? <Skeleton width={48} height={24} /> : (
                      <Text type="large" hasTabularNumbers>{(darkweb?.total_entities ?? 0).toLocaleString("en-US")}</Text>
                    )}
                  </VStack>
                </HStack>
                {categories.length ? (
                  <VStack gap={2}>
                    {categories.map(([name, count]) => (
                      <HStack key={name} justify="between">
                        <Text type="supporting">{name.replace(/_/g, " ")}</Text>
                        <Text type="supporting" color="secondary" hasTabularNumbers className="font-data">{count}</Text>
                      </HStack>
                    ))}
                  </VStack>
                ) : null}
              </>
            )}
            <Divider />
            <HStack gap={2} vAlign="center">
              <StatusDot
                variant={darkwebQuery.isError ? "error" : darkwebQuery.isSuccess ? "success" : "neutral"}
                label="API status"
              />
              <Text type="supporting" color="secondary">
                API {darkwebQuery.isError ? "unreachable" : darkwebQuery.isSuccess ? "reachable" : "checking"} · data from Etherscan and BlockCypher
              </Text>
            </HStack>
          </VStack>
        </Card>
      </Grid>
    </VStack>
  );
}
