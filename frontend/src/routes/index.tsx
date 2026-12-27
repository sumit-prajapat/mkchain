import { useState } from "react";
import { createFileRoute, useNavigate } from "@tanstack/react-router";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Bell, Cpu, Database, FileDown, FileText, GitBranch, KeyRound, Lock, Network, ScrollText } from "lucide-react";
import { Button } from "@astryxdesign/core/Button";
import { Card } from "@astryxdesign/core/Card";
import { Divider } from "@astryxdesign/core/Divider";
import { Grid } from "@astryxdesign/core/Grid";
import { Heading } from "@astryxdesign/core/Heading";
import { Icon } from "@astryxdesign/core/Icon";
import { Link } from "@astryxdesign/core/Link";
import { List, ListItem } from "@astryxdesign/core/List";
import { Section } from "@astryxdesign/core/Section";
import { SegmentedControl, SegmentedControlItem } from "@astryxdesign/core/SegmentedControl";
import { Skeleton } from "@astryxdesign/core/Skeleton";
import { HStack, StackItem, VStack } from "@astryxdesign/core/Stack";
import { Text } from "@astryxdesign/core/Text";
import { Theme } from "@astryxdesign/core/theme";
import { TextInput } from "@astryxdesign/core/TextInput";
import { chainName } from "@/components/ChainIcon";
import { ChainDot } from "@/components/DataColor";
import { mkchainTheme } from "@/themes/mkchain/mkchain";
import { RiskBadge } from "@/components/RiskBadge";
import { endpoints } from "@/lib/api";
import { CHAINS, DEMO_WALLETS, validateAddress } from "@/lib/chain";
import type { Chain } from "@/lib/types";

export const Route = createFileRoute("/")({
  head: () => ({
    meta: [
      { title: "MKChain: blockchain forensics for investigators" },
      {
        name: "description",
        content:
          "Trace funds up to three hops across Ethereum, Bitcoin and Polygon, score wallet risk from 0 to 100 with the factors behind it, and export a PDF report.",
      },
      { property: "og:title", content: "MKChain: blockchain forensics for investigators" },
      {
        property: "og:description",
        content: "Trace where cryptocurrency went, see why a wallet scores high, and file the report.",
      },
    ],
  }),
  component: Home,
});

/** Page-width frame shared by every section. */
function Frame({ children, gap = 8 }: { children: React.ReactNode; gap?: 4 | 6 | 8 | 10 }) {
  return (
    <VStack gap={gap} className="mx-auto w-full max-w-7xl px-4 sm:px-6">
      {children}
    </VStack>
  );
}

/* ── Hero: the case dossier ─────────────────────────────────────────────── */

const HOP_NODES = [
  { id: "root", x: 36, y: 96, label: "0x098b", kind: "subject" },
  { id: "h1a", x: 172, y: 32, label: "Binance 14", kind: "exchange" },
  { id: "mixer", x: 172, y: 96, label: "Tornado Router", kind: "mixer" },
  { id: "h1c", x: 172, y: 160, label: "0xa40c", kind: "plain" },
  { id: "h2a", x: 308, y: 64, label: "0x5c1f", kind: "risk" },
  { id: "h2b", x: 308, y: 144, label: "Coinbase", kind: "exchange" },
  { id: "h3a", x: 444, y: 64, label: "0x7f2c", kind: "risk" },
  { id: "h3b", x: 444, y: 128, label: "0x2d07", kind: "plain" },
] as const;

const HOP_EDGES: Array<[string, string, boolean]> = [
  ["root", "h1a", false],
  ["root", "mixer", true],
  ["root", "h1c", false],
  ["h1a", "h2b", false],
  ["mixer", "h2a", true],
  ["h1c", "h2b", false],
  ["h2a", "h3a", true],
  ["h2a", "h3b", false],
];

/** Three-hop trace drawn in code: the risky path through the mixer is the only red line. */
function HopGraph() {
  const at = (id: string) => HOP_NODES.find((n) => n.id === id)!;
  return (
    <svg viewBox="0 0 480 196" role="img" aria-label="Trace from 0x098b through Tornado Router to 0x7f2c in three hops" className="h-auto w-full">
      {[0, 1, 2, 3].map((hop) => (
        <text key={hop} x={36 + hop * 136} y={190} textAnchor="middle" className="fill-muted-foreground font-data" fontSize={10}>
          {hop === 0 ? "subject" : `hop ${hop}`}
        </text>
      ))}
      {HOP_EDGES.map(([from, to, risky]) => {
        const a = at(from);
        const b = at(to);
        const mid = (a.x + b.x) / 2;
        return (
          <path
            key={`${from}-${to}`}
            d={`M${a.x},${a.y} C${mid},${a.y} ${mid},${b.y} ${b.x},${b.y}`}
            fill="none"
            strokeWidth={risky ? 2 : 1}
            stroke={risky ? "url(#risk-path)" : undefined}
            className={risky ? undefined : "stroke-border"}
          />
        );
      })}
      <defs>
        <linearGradient id="risk-path" x1="0" x2="1" y1="0" y2="0">
          <stop offset="0%" stopColor="var(--warning)" />
          <stop offset="100%" stopColor="var(--danger)" />
        </linearGradient>
      </defs>
      {HOP_NODES.map((n) => (
        <g key={n.id}>
          {n.kind === "mixer" || n.id === "h3a" ? (
            <circle cx={n.x} cy={n.y} r={14} className="fill-danger" fillOpacity={0.12} />
          ) : null}
          {n.kind === "subject" ? <circle cx={n.x} cy={n.y} r={14} className="fill-primary" fillOpacity={0.15} /> : null}
          <circle
            cx={n.x}
            cy={n.y}
            r={n.kind === "subject" ? 7 : 5}
            strokeWidth={1.5}
            className={
              n.kind === "subject"
                ? "fill-primary stroke-primary"
                : n.kind === "mixer"
                  ? "fill-danger stroke-danger"
                  : n.kind === "risk"
                    ? "fill-card stroke-danger"
                    : n.kind === "exchange"
                      ? "fill-chain-eth stroke-chain-eth"
                      : "fill-card stroke-muted-foreground"
            }
          />
          <text x={n.x} y={n.y - 12} textAnchor="middle" className="fill-foreground font-data" fontSize={10}>
            {n.label}
          </text>
        </g>
      ))}
    </svg>
  );
}

const NODE_LEGEND = [
  { label: "Subject", dot: "bg-primary" },
  { label: "Mixer", dot: "bg-danger" },
  { label: "Flagged", dot: "border border-danger" },
  { label: "Exchange", dot: "bg-chain-eth" },
  { label: "Unlabelled", dot: "border border-muted-foreground" },
];

/** Score on a ring whose color runs along the risk scale, low (green) to critical (red). */
function ScoreRing({ score }: { score: number }) {
  const r = 34;
  const c = 2 * Math.PI * r;
  return (
    <svg viewBox="0 0 88 88" className="size-24 shrink-0" role="img" aria-label={`Risk score ${score} of 100`}>
      <defs>
        <linearGradient id="score-scale" x1="0" x2="1" y1="1" y2="0">
          <stop offset="0%" stopColor="var(--success)" />
          <stop offset="55%" stopColor="var(--warning)" />
          <stop offset="100%" stopColor="var(--danger)" />
        </linearGradient>
      </defs>
      <circle cx={44} cy={44} r={r} fill="none" strokeWidth={8} className="stroke-muted" />
      <circle
        cx={44}
        cy={44}
        r={r}
        fill="none"
        strokeWidth={8}
        strokeLinecap="round"
        stroke="url(#score-scale)"
        strokeDasharray={`${(score / 100) * c} ${c}`}
        transform="rotate(-90 44 44)"
      />
      <text x={44} y={50} textAnchor="middle" className="fill-foreground font-data" fontSize={20} fontWeight={500}>
        {score}
      </text>
    </svg>
  );
}

const DOSSIER_FACTORS = [
  { label: "OFAC SDN counterparty (Lazarus Group)", level: "CRITICAL" },
  { label: "Mixer interaction (Tornado Cash Router)", level: "HIGH" },
  { label: "Peel chain across 3 hops", level: "MEDIUM" },
  { label: "Velocity spike, 25+ tx in 10 minutes", level: "LOW" },
];

function CaseDossier() {
  return (
    <Card padding={0} elevation="low">
      <VStack gap={0}>
        <HStack gap={3} justify="between" vAlign="center" className="rounded-t-xl bg-danger/5 px-5 py-4">
          <VStack gap={1}>
            <Text type="supporting" color="secondary" className="font-data">
              Case 2847 · Ethereum · traced 3 hops
            </Text>
            <Text type="code">0x098b716b…2f96</Text>
          </VStack>
          <RiskBadge score={94} />
        </HStack>
        <Divider />
        <VStack gap={3} className="px-5 py-4">
          <HopGraph />
          <HStack gap={4} wrap="wrap" vAlign="center">
            {NODE_LEGEND.map((l) => (
              <HStack key={l.label} gap={1.5} vAlign="center">
                <span aria-hidden className={`size-2 rounded-full ${l.dot}`} />
                <Text type="supporting" color="secondary">{l.label}</Text>
              </HStack>
            ))}
          </HStack>
          <Text type="code" color="secondary">
            0x098b → Tornado Router → 0x5c1f → 0x7f2c · hop 3/3
          </Text>
        </VStack>
        <Divider />
        <Grid columns={{ minWidth: 200, max: 2 }} gap={5} className="px-5 py-4">
          <HStack gap={4} vAlign="center">
            <ScoreRing score={94} />
            <VStack gap={1}>
              <Text type="supporting" color="secondary">Risk score of 100</Text>
              <Text type="supporting" className="font-data">4 of 9 detectors</Text>
              <Text type="supporting" color="secondary" className="font-data">412 transactions</Text>
            </VStack>
          </HStack>
          <VStack gap={2}>
            {DOSSIER_FACTORS.map((f) => (
              <HStack key={f.label} gap={3} justify="between" vAlign="center">
                <Text type="supporting" maxLines={1}>{f.label}</Text>
                <RiskBadge label={f.level} showScore={false} />
              </HStack>
            ))}
          </VStack>
        </Grid>
        <Divider />
        <HStack gap={2} justify="between" vAlign="center" wrap="wrap" className="px-5 py-3">
          <Text type="supporting" color="secondary">Attribution: Lazarus Group, OFAC SDN match</Text>
          <HStack gap={1.5} vAlign="center">
            <Icon icon={FileDown} size="sm" color="accent" />
            <Text type="supporting" color="accent">PDF report ready</Text>
          </HStack>
        </HStack>
      </VStack>
    </Card>
  );
}

function QuickScan() {
  const navigate = useNavigate();
  const [address, setAddress] = useState("");
  const [chain, setChain] = useState<Chain>("eth");

  const value = address.trim();
  const validation = validateAddress(value, chain);

  function submit(e?: React.FormEvent) {
    e?.preventDefault();
    if (!validation.valid) return;
    navigate({ to: "/analyze", search: { address: value, chain, hops: 2, autorun: true } });
  }

  return (
    <form onSubmit={submit}>
      <VStack gap={3}>
        <SegmentedControl label="Chain" value={chain} onChange={(v) => setChain(v as Chain)} size="sm">
          {CHAINS.map((c) => (
            <SegmentedControlItem key={c.id} value={c.id} label={c.name} icon={<ChainDot chain={c.id} />} />
          ))}
        </SegmentedControl>
        <HStack gap={2} vAlign="end" wrap="wrap">
          <StackItem size="fill">
            <TextInput
              label="Address"
              isLabelHidden
              value={address}
              onChange={(v) => setAddress(v)}
              onEnter={() => submit()}
              placeholder={chain === "btc" ? "bc1…, 1… or 3…" : "0x…"}
              description={value ? validation.hint : "An Ethereum, Bitcoin or Polygon address"}
              hasSpellCheck={false}
              controlClassName="font-data"
            />
          </StackItem>
          <Button type="submit" label="Trace" variant="primary" isDisabled={!validation.valid} endContent={<Icon icon={ArrowRight} size="sm" />} />
        </HStack>
        <HStack gap={2} vAlign="center" wrap="wrap">
          <Text type="supporting" color="secondary">Try</Text>
          {DEMO_WALLETS.slice(0, 2).map((dw) => (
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
  );
}

function Hero() {
  return (
    <Section variant="transparent" dividers={["bottom"]} paddingBlock={10} className="bg-primary/5 bg-graph-paper">
      <Frame>
        <Grid columns={{ minWidth: 380, max: 2 }} gap={10} align="center" className="py-6 lg:py-10">
          <VStack gap={6}>
            <Heading level={1} type="display-1" weight="medium">
              Trace where the crypto went, <span className="text-primary">and file the evidence</span>
            </Heading>
            <Text type="large" color="secondary">
              Follow funds up to three hops across Ethereum, Bitcoin and Polygon. Every wallet gets a risk score from 0
              to 100 with the factors behind it, and a PDF report you can hand to compliance or counsel.
            </Text>
            <QuickScan />
            <Link href="/osint">Browse the threat database</Link>
          </VStack>
          <CaseDossier />
        </Grid>
      </Frame>
    </Section>
  );
}

/* ── Figures ────────────────────────────────────────────────────────────── */

function Figure({ label, value, note }: { label: string; value: React.ReactNode; note?: React.ReactNode }) {
  return (
    <VStack gap={1}>
      <Text type="supporting" color="secondary">{label}</Text>
      <Text type="display-3" hasTabularNumbers>{value}</Text>
      {typeof note === "string" ? <Text type="supporting" color="secondary">{note}</Text> : note ?? null}
    </VStack>
  );
}

function StatsStrip() {
  const stats = useQuery({ queryKey: ["darkweb", "stats"], queryFn: endpoints.darkwebStats, retry: 1 });
  const fmt = (n?: number) => (typeof n === "number" ? n.toLocaleString("en-US") : "—");
  const live = (n?: number) =>
    stats.isLoading ? <Skeleton width={64} height={32} /> : fmt(n);
  const liveNote = stats.isError ? "Database unreachable" : "From the threat database";

  return (
    <Section variant="transparent" aria-label="Platform figures" dividers={["bottom"]} paddingBlock={8}>
      <Frame>
        <Grid columns={{ minWidth: 160 }} gap={6}>
          <Figure label="Flagged addresses" value={live(stats.data?.total_addresses)} note={liveNote} />
          <Figure label="Tracked entities" value={live(stats.data?.total_entities)} note={liveNote} />
          <Figure
            label="Chains"
            value="3"
            note={
              <HStack gap={2} wrap="wrap">
                {CHAINS.map((c) => (
                  <HStack key={c.id} gap={1} vAlign="center">
                    <ChainDot chain={c.id} />
                    <Text type="supporting" color="secondary">{c.short}</Text>
                  </HStack>
                ))}
              </HStack>
            }
          />
          <Figure label="Pattern detectors" value="9" note="Run on every trace" />
          <Figure label="Model features" value="21" note="Behind each score" />
        </Grid>
      </Frame>
    </Section>
  );
}

/* ── Capabilities ───────────────────────────────────────────────────────── */

const CAPABILITIES = [
  {
    icon: Network,
    title: "Multi-hop tracing",
    meta: "1 to 3 hops",
    body: "A breadth-first search follows counterparties across Ethereum, Bitcoin and Polygon and draws the graph of where funds went.",
  },
  {
    icon: Cpu,
    title: "Explainable risk scoring",
    meta: "21 features",
    body: "A Random Forest model weighs velocity, dormancy, fan-out and structuring, and lists the factors behind every score.",
  },
  {
    icon: Database,
    title: "OSINT and sanctions matching",
    meta: "Curated threat list",
    body: "Counterparties are checked against addresses drawn from OFAC SDN entries, FBI advisories and public research, including Lazarus Group and Conti.",
  },
  {
    icon: GitBranch,
    title: "Pattern detectors",
    meta: "9 detectors",
    body: "Mixer interaction and proximity, layered mixer routing, peel chains, fan-out, fan-in, velocity spikes, round-amount structuring and dormancy followed by sudden activity.",
  },
  {
    icon: Bell,
    title: "Watchlist alerts",
    meta: "Checked every 5 minutes",
    body: "Add a wallet to the watchlist and get an alert when it sends or receives funds, or touches a mixer or a flagged address.",
  },
  {
    icon: FileText,
    title: "PDF reports",
    meta: "7 sections",
    body: "Each report covers the subject wallet, the score and its factors, detected patterns, OFAC and dark web matches, and the network summary.",
  },
];

function Capabilities() {
  return (
    <Section variant="transparent" dividers={["bottom"]} paddingBlock={10}>
      <Frame gap={10}>
        <VStack gap={3} className="max-w-2xl">
          <Heading level={2} type="display-3" weight="medium">What a trace gives you</Heading>
          <Text color="secondary">
            Each step is shown, so you can check the score instead of taking it on trust.
          </Text>
        </VStack>
        <Grid columns={{ minWidth: 300 }} columnGap={10} rowGap={8}>
          {CAPABILITIES.map((c) => (
            <HStack key={c.title} gap={3} vAlign="start">
              <HStack hAlign="center" vAlign="center" className="size-10 shrink-0 rounded-lg bg-primary/10">
                <Icon icon={c.icon} size="md" color="accent" />
              </HStack>
              <VStack gap={1.5}>
                <Text weight="medium">{c.title}</Text>
                <Text type="supporting" color="accent" className="font-data">{c.meta}</Text>
                <Text type="supporting" color="secondary">{c.body}</Text>
              </VStack>
            </HStack>
          ))}
        </Grid>
      </Frame>
    </Section>
  );
}

/* ── Known addresses ────────────────────────────────────────────────────── */

const DEMO_CASES = [
  {
    name: "Lazarus Group",
    address: "0x098B716B8Aaf21512996dC57EB0615e2383E2f96",
    chain: "eth" as Chain,
    category: "OFAC SDN sanctioned",
    risk: 98,
    detectors: ["OFAC SDN direct match", "Mixer interaction (Tornado Cash)", "Peel chain structuring"],
    summary: "Laundering wallet linked to state-sponsored cryptocurrency theft.",
  },
  {
    name: "Tornado Cash Router",
    address: "0x722122df12d4e14e13ac3b6895a86e84145b6967",
    chain: "eth" as Chain,
    category: "Mixer",
    risk: 95,
    detectors: ["OFAC sanctioned contract", "Anonymization pool", "High inflow velocity"],
    summary: "Router contract for the Tornado Cash privacy pools, sanctioned in August 2022.",
  },
  {
    name: "BitMEX hot wallet",
    address: "3BMEX14H3b5mKfvfXF9j5W7GfH37tXpS9t",
    chain: "btc" as Chain,
    category: "Exchange",
    risk: 42,
    detectors: ["Exchange aggregation", "High-volume fan-in", "Clean counterparties"],
    summary: "High-volume wallet with the settlement pattern of a centralized exchange.",
  },
  {
    name: "Binance hot wallet 14",
    address: "0x28c6c06298d514db089934071355e5743bf21d60",
    chain: "eth" as Chain,
    category: "Exchange",
    risk: 18,
    detectors: ["Known exchange entity", "Balanced inflow and outflow", "No sanctions proximity"],
    summary: "Exchange liquidity wallet with registered custodial counterparties.",
  },
];

function KnownAddresses() {
  const navigate = useNavigate();
  const [selected, setSelected] = useState(0);
  const active = DEMO_CASES[selected] ?? DEMO_CASES[0]!;

  return (
    <Section variant="transparent" dividers={["bottom"]} paddingBlock={10}>
      <Frame gap={10}>
        <VStack gap={3} className="max-w-2xl">
          <Heading level={2} type="display-3" weight="medium">Try it on a known address</Heading>
          <Text color="secondary">
            Pick one to see what a trace usually finds, then run it live against current chain data.
          </Text>
        </VStack>
        <Grid columns={{ minWidth: 340, max: 2 }} gap={6} align="start">
          <Card padding={2}>
            <List density="balanced" hasDividers>
              {DEMO_CASES.map((c, i) => (
                <ListItem
                  key={c.name}
                  label={c.name}
                  description={`${chainName(c.chain)} · ${c.category}`}
                  isSelected={i === selected}
                  startContent={<ChainDot chain={c.chain} />}
                  onClick={() => setSelected(i)}
                  endContent={<RiskBadge score={c.risk} />}
                />
              ))}
            </List>
          </Card>
          <Card padding={6}>
            <VStack gap={5}>
              <HStack gap={3} justify="between" vAlign="start" wrap="wrap">
                <VStack gap={1}>
                  <Text type="supporting" color="secondary">Typical result</Text>
                  <Heading level={3} weight="medium">{active.name}</Heading>
                </VStack>
                <RiskBadge score={active.risk} />
              </HStack>
              <VStack gap={1.5}>
                <HStack gap={1.5} vAlign="center">
                  <ChainDot chain={active.chain} />
                  <Text type="supporting" color="secondary">Address on {chainName(active.chain)}</Text>
                </HStack>
                <Text type="code" wordBreak="break-all">{active.address}</Text>
              </VStack>
              <VStack gap={2}>
                <Text type="supporting" color="secondary">What the trace flags</Text>
                {active.detectors.map((d) => (
                  <HStack key={d} gap={2} vAlign="center">
                    <span aria-hidden className={`size-1.5 rounded-full ${active.risk >= 70 ? "bg-danger" : active.risk >= 40 ? "bg-warning" : "bg-success"}`} />
                    <Text type="supporting">{d}</Text>
                  </HStack>
                ))}
              </VStack>
              <Text type="supporting" color="secondary">{active.summary}</Text>
              <HStack justify="end">
                <Button
                  label="Run a live trace"
                  variant="primary"
                  endContent={<Icon icon={ArrowRight} size="sm" />}
                  onClick={() =>
                    navigate({ to: "/analyze", search: { address: active.address, chain: active.chain, autorun: true } })
                  }
                />
              </HStack>
            </VStack>
          </Card>
        </Grid>
      </Frame>
    </Section>
  );
}

/* ── Pricing: limits come from the billing plans in the backend ─────────── */

const TIERS = [
  {
    name: "Community",
    price: "$0",
    desc: "For individual researchers",
    features: ["10 analyses a month", "100 API calls an hour", "7-day data retention", "2D transaction graph", "Community support"],
    cta: "Start free",
    isFeatured: false,
  },
  {
    name: "Professional",
    price: "$49",
    period: "a month",
    desc: "For compliance officers and investigators",
    features: [
      "100 analyses a month",
      "1,000 API calls an hour",
      "30-day data retention",
      "3D graph and wallet comparison",
      "AI summaries and PDF reports",
      "Email support",
    ],
    cta: "Choose Professional",
    isFeatured: true,
  },
  {
    name: "Enterprise",
    price: "$299",
    period: "a month",
    desc: "For teams at exchanges and agencies",
    features: ["Unlimited analyses", "5,000 API calls an hour", "365-day data retention", "Every feature in Professional and more"],
    cta: "Choose Enterprise",
    isFeatured: false,
  },
];

function Pricing() {
  return (
    <Section variant="transparent" dividers={["bottom"]} paddingBlock={10}>
      <Frame gap={10}>
        <VStack gap={3} className="max-w-2xl">
          <Heading level={2} type="display-3" weight="medium">Plans</Heading>
          <Text color="secondary">Billed monthly. Change or cancel from the billing page.</Text>
        </VStack>
        <Grid columns={{ minWidth: 280, max: 3, repeat: "fit" }} gap={6} align="stretch">
          {TIERS.map((t) => (
            <Card
              key={t.name}
              padding={6}
              variant={t.isFeatured ? "default" : "muted"}
              elevation={t.isFeatured ? "low" : "none"}
              className={t.isFeatured ? "border-t-4 border-t-primary" : undefined}
            >
              <VStack gap={6} height="100%">
                <VStack gap={2}>
                  <Text weight="medium" color={t.isFeatured ? "accent" : "primary"}>{t.name}</Text>
                  <Text type="supporting" color="secondary">{t.desc}</Text>
                  <HStack gap={1.5} vAlign="end">
                    <Text type="display-3" hasTabularNumbers>{t.price}</Text>
                    {t.period ? <Text type="supporting" color="secondary">{t.period}</Text> : null}
                  </HStack>
                </VStack>
                <Divider />
                <StackItem size="fill">
                  <VStack gap={2}>
                    {t.features.map((f) => (
                      <Text key={f} type="supporting">{f}</Text>
                    ))}
                  </VStack>
                </StackItem>
                <Button label={t.cta} href="/billing" variant={t.isFeatured ? "primary" : "secondary"} width="100%" />
              </VStack>
            </Card>
          ))}
        </Grid>
      </Frame>
    </Section>
  );
}

/* ── Trust ──────────────────────────────────────────────────────────────── */

const TRUST = [
  { icon: Lock, title: "Read-only", body: "Reads public chain data and never holds funds or keys" },
  { icon: ScrollText, title: "Audit log", body: "Sign-ins and changes are recorded per organization" },
  { icon: KeyRound, title: "Two-factor sign-in", body: "Authenticator app codes, turned on per account" },
  { icon: FileText, title: "Dated reports", body: "Each PDF records when and how the trace ran" },
];

function TrustSignals() {
  return (
    <Section variant="transparent" paddingBlock={10}>
      <Frame>
        <Theme theme={mkchainTheme} mode="dark">
        <VStack gap={8} className="rounded-2xl bg-ink bg-graph-paper p-8 text-ink-foreground sm:p-10">
        <HStack gap={6} justify="between" vAlign="center" wrap="wrap">
          <VStack gap={2}>
            <Heading level={2} type="display-3" weight="medium">Start with one address</Heading>
            <Text color="secondary">Paste it, pick a chain, and see every hop and factor behind the score.</Text>
          </VStack>
          <Button label="Trace an address" variant="primary" href="/analyze" endContent={<Icon icon={ArrowRight} size="sm" />} />
        </HStack>
        <Divider />
        <Grid columns={{ minWidth: 220, max: 4, repeat: "fit" }} gap={6}>
          {TRUST.map((t) => (
            <HStack key={t.title} gap={3} vAlign="start">
              <Icon icon={t.icon} size="sm" color="accent" />
              <VStack gap={0.5}>
                <Text type="supporting" weight="medium">{t.title}</Text>
                <Text type="supporting" color="secondary">{t.body}</Text>
              </VStack>
            </HStack>
          ))}
        </Grid>
        </VStack>
        </Theme>
      </Frame>
    </Section>
  );
}

function Home() {
  return (
    <VStack gap={0}>
      <Hero />
      <StatsStrip />
      <Capabilities />
      <KnownAddresses />
      <Pricing />
      <TrustSignals />
    </VStack>
  );
}
