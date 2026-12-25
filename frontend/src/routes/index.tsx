import { useState } from "react";
import { createFileRoute, Link, useNavigate } from "@tanstack/react-router";
import { useQuery } from "@tanstack/react-query";
import {
  Activity,
  AlertOctagon,
  AlertTriangle,
  ArrowRight,
  Bell,
  Binary,
  Building2,
  Check,
  CheckCircle2,
  Cpu,
  Database,
  ExternalLink,
  FileDown,
  FileText,
  Fingerprint,
  Gavel,
  GitBranch,
  Github,
  HelpCircle,
  Landmark,
  Layers,
  Lock,
  Network,
  Radar,
  ScanSearch,
  Search,
  Shield,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Zap,
} from "lucide-react";
import { AddressBadge } from "@/components/AddressBadge";
import { ChainIcon, chainName } from "@/components/ChainIcon";
import { CountUp, Reveal, useInView } from "@/components/Reveal";
import { RiskBadge } from "@/components/RiskBadge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { endpoints } from "@/lib/api";
import { CHAINS, DEMO_WALLETS, validateAddress } from "@/lib/chain";
import type { Chain } from "@/lib/types";
import { cn } from "@/lib/utils";

export const Route = createFileRoute("/")({
  head: () => ({
    meta: [
      { title: "MKChain — Blockchain Forensics & Cryptocurrency Intelligence Platform" },
      {
        name: "description",
        content:
          "Enterprise-grade blockchain forensics: multi-hop tracing across Ethereum, Bitcoin and Polygon, ML risk scoring, dark web OSINT matching, and audit-ready PDF reports.",
      },
      { property: "og:title", content: "MKChain — Blockchain Forensics Intelligence Platform" },
      {
        property: "og:description",
        content:
          "Trace cryptocurrency flows, detect mixers and peel chains, score risk 0–100 with explainable ML, and export evidentiary reports.",
      },
    ],
  }),
  component: Home,
});

/* ── 1. REPORT SIMULATOR PREVIEW ─────────────────────────────────────────── */

const PREVIEW_FACTORS = [
  { label: "OFAC sanctioned counterparty (Lazarus Group)", weight: "Critical", tone: "text-danger" },
  { label: "Mixer interaction (Tornado Cash Router)", weight: "High", tone: "text-danger" },
  { label: "Peel chain structure detected (4 hops)", weight: "Medium", tone: "text-warning" },
  { label: "Transaction velocity anomaly (>25 tx/min)", weight: "Low", tone: "text-muted-foreground" },
];

function ReportPreview() {
  return (
    <div className="panel overflow-hidden border border-border/80 bg-card/90 shadow-2xl backdrop-blur-md">
      <div className="flex items-center justify-between gap-3 border-b border-border bg-muted-surface/40 px-5 py-3.5">
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <span className="h-2 w-2 rounded-full bg-danger pulse-dot" />
            <p className="text-[11px] font-semibold tracking-wider text-muted-foreground uppercase">
              Forensic Case Dossier #2847
            </p>
          </div>
          <p className="mt-0.5 truncate font-data text-xs text-foreground">
            0x098b…2f96 · Ethereum Mainnet · 3 Hops Traced
          </p>
        </div>
        <span className="shrink-0 rounded-full bg-danger/10 px-2.5 py-1 text-[11px] font-bold text-danger uppercase tracking-wide">
          Critical Risk
        </span>
      </div>

      <div className="grid gap-6 px-5 py-6 sm:grid-cols-[auto_1fr] sm:items-center">
        <div className="flex items-center gap-4">
          <div className="relative flex h-24 w-24 flex-col items-center justify-center rounded-full border-4 border-danger/30 bg-danger/5 shadow-inner">
            <span className="font-data text-3xl font-extrabold text-danger">94</span>
            <span className="text-[10px] tracking-wider text-muted-foreground uppercase">Risk / 100</span>
          </div>
          <div className="space-y-1.5 text-xs text-muted-foreground">
            <p><strong className="font-data text-foreground font-semibold">412</strong> transactions indexed</p>
            <p><strong className="font-data text-foreground font-semibold">188</strong> counterparty nodes</p>
            <p><strong className="font-data text-danger font-semibold">4 / 9</strong> detectors triggered</p>
          </div>
        </div>

        <ul className="space-y-2 sm:border-l sm:border-border/80 sm:pl-6">
          {PREVIEW_FACTORS.map((f) => (
            <li key={f.label} className="flex items-center justify-between gap-3 text-xs">
              <span className="truncate text-foreground font-medium">{f.label}</span>
              <span className={cn("shrink-0 font-semibold text-[11px] uppercase tracking-wider", f.tone)}>
                {f.weight}
              </span>
            </li>
          ))}
        </ul>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border bg-muted-surface/50 px-5 py-3">
        <div className="flex items-center gap-1.5 text-xs text-muted-foreground">
          <ShieldAlert className="h-4 w-4 text-danger" />
          <span>Attribution: <strong>Lazarus Group APT (OFAC SDN Match)</strong></span>
        </div>
        <span className="inline-flex items-center gap-1.5 text-xs font-medium text-primary">
          <FileDown className="h-3.5 w-3.5" /> Evidentiary PDF Ready
        </span>
      </div>
    </div>
  );
}

/* ── 2. HERO SECTION ─────────────────────────────────────────────────────── */

function QuickScan() {
  const navigate = useNavigate();
  const [address, setAddress] = useState("");
  const [chain, setChain] = useState<Chain>("eth");

  const value = address.trim();
  const validation = validateAddress(value, chain);

  function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!validation.valid) return;
    navigate({ to: "/analyze", search: { address: value, chain, hops: 2, autorun: true } });
  }

  return (
    <form onSubmit={submit} className="mt-8 rounded-xl border border-border/80 bg-card/80 p-3 shadow-lg backdrop-blur-sm">
      <div className="flex flex-col gap-2 sm:flex-row">
        <div className="flex gap-1 rounded-lg border border-border bg-muted-surface p-1">
          {CHAINS.map((c) => (
            <button
              key={c.id}
              type="button"
              onClick={() => setChain(c.id)}
              aria-pressed={chain === c.id}
              className={cn(
                "flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-semibold transition-colors",
                chain === c.id
                  ? "bg-primary text-primary-foreground shadow-sm"
                  : "text-muted-foreground hover:text-foreground",
              )}
            >
              <ChainIcon chain={c.id} className="h-3 w-3" />
              {c.short}
            </button>
          ))}
        </div>
        <Input
          value={address}
          onChange={(e) => setAddress(e.target.value)}
          spellCheck={false}
          aria-label="Address to scan"
          placeholder={chain === "btc" ? "bc1... / 1... / 3..." : "0x..."}
          className="h-10 min-w-0 flex-1 bg-muted-surface font-data text-xs"
        />
        <Button
          type="submit"
          disabled={!validation.valid}
          className="h-10 bg-primary font-semibold text-primary-foreground hover:bg-primary/90 disabled:opacity-40 px-5"
        >
          Trace <ArrowRight className="h-4 w-4 ml-1" />
        </Button>
      </div>

      <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 px-1 text-[11px]">
        <p className={value ? (validation.valid ? "text-success font-medium" : "text-danger") : "text-muted-foreground"}>
          {value ? validation.hint : "Paste any Ethereum, Bitcoin, or Polygon address to begin forensic trace."}
        </p>
        <div className="flex items-center gap-1.5 text-muted-foreground">
          <span>Preset test vectors:</span>
          {DEMO_WALLETS.slice(0, 2).map((dw) => (
            <button
              key={dw.label}
              type="button"
              onClick={() => {
                setAddress(dw.address);
                setChain(dw.chain);
              }}
              className="font-data text-primary hover:underline"
            >
              {dw.label}
            </button>
          ))}
        </div>
      </div>
    </form>
  );
}

function Hero() {
  return (
    <section className="bg-hero-visible relative border-b border-border bg-card overflow-hidden">
      <div className="absolute top-1/4 -left-48 h-96 w-96 rounded-full bg-primary/10 blur-3xl pointer-events-none" />
      <div className="absolute bottom-10 right-10 h-80 w-80 rounded-full bg-accent/20 blur-3xl pointer-events-none" />

      <div className="bg-layer-content relative z-10 mx-auto grid max-w-7xl gap-12 px-4 py-16 sm:px-6 lg:grid-cols-2 lg:items-center lg:gap-16 lg:py-24">
        <div>
          <span className="inline-flex items-center gap-2 rounded-full border border-primary/30 bg-primary/10 px-3.5 py-1 text-primary">
            <span className="h-1.5 w-1.5 rounded-full bg-primary pulse-dot" aria-hidden />
            <span className="text-xs font-semibold tracking-wide uppercase">Next-Gen Blockchain Intelligence</span>
          </span>

          <h1 className="mt-6 text-4xl leading-[1.15] font-extrabold tracking-tight text-foreground sm:text-5xl">
            Uncover Financial Crime with <span className="text-primary">AI-Powered Forensics</span>.
          </h1>

          <p className="mt-6 max-w-xl text-base leading-relaxed text-muted-foreground">
            Multi-chain forensics platform detecting money laundering, mixer hops, peel chains, and OFAC sanctioned
            entities in real-time. Built for compliance officers, investigators, and security researchers.
          </p>

          <div className="mt-8 flex flex-wrap items-center gap-3">
            <Button asChild size="lg" className="h-11 bg-primary px-6 font-semibold text-primary-foreground hover:bg-primary/90">
              <Link to="/analyze" search={{}}>
                <ScanSearch className="mr-2 h-4 w-4" /> Start Deep Analysis
              </Link>
            </Button>
            <Button asChild variant="outline" size="lg" className="h-11 px-6 font-semibold">
              <Link to="/osint" search={{}}>
                <Database className="mr-2 h-4 w-4" /> Explore OSINT Corpus
              </Link>
            </Button>
            <Button asChild variant="ghost" size="lg" className="h-11 px-4 text-muted-foreground hover:text-foreground">
              <Link to="/login" search={{}}>Investigator Portal →</Link>
            </Button>
          </div>

          <QuickScan />
        </div>

        <div>
          <ReportPreview />
        </div>
      </div>
    </section>
  );
}

/* ── 3. STATS STRIP ──────────────────────────────────────────────────────── */

function StatsStrip() {
  const stats = useQuery({ queryKey: ["darkweb", "stats"], queryFn: endpoints.darkwebStats, retry: 1 });

  const cards = [
    { icon: Fingerprint, value: stats.data?.total_addresses ?? 154, label: "Flagged Threat Addresses" },
    { icon: ShieldAlert, value: stats.data?.total_entities ?? 32, label: "Sanctioned & Threat Entities" },
    { icon: Layers, value: 3, label: "Supported Blockchains" },
    { icon: GitBranch, value: 9, label: "Automated Pattern Detectors" },
    { icon: Binary, value: 21, label: "ML Engineered Features" },
  ];

  return (
    <section aria-label="Platform statistics" className="border-b border-border bg-muted-surface/30">
      <div className="mx-auto max-w-7xl px-4 py-8 sm:px-6">
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
          {cards.map((c, i) => (
            <Reveal key={c.label} delay={i * 50} className="panel p-4 bg-card/70 border-border/80">
              <span className="flex h-8 w-8 items-center justify-center rounded-lg border border-border bg-muted-surface text-primary">
                <c.icon className="h-4 w-4" />
              </span>
              <p className="mt-3 font-data text-2xl font-bold tracking-tight text-foreground sm:text-3xl">
                {typeof c.value === "number" ? <CountUp value={c.value} /> : "—"}
              </p>
              <p className="mt-1 text-[11px] font-semibold tracking-wider text-muted-foreground uppercase">{c.label}</p>
            </Reveal>
          ))}
        </div>
      </div>
    </section>
  );
}

/* ── 4. PLATFORM CAPABILITIES GRID ───────────────────────────────────────── */

const CAPABILITIES = [
  {
    icon: Network,
    title: "Multi-Hop Graph Engine",
    metric: "3-Hop Traversal",
    body: "Breadth-first search traverses counterparty linkages across Ethereum, Bitcoin, and Polygon to map complete fund dissemination trees.",
  },
  {
    icon: Cpu,
    title: "ML Behavior Scoring",
    metric: "21 Behavioral Features",
    body: "Random Forest model calibrated on over 2,300 profiles evaluates volume velocity, dormancy shifts, fan-out ratios, and structuring.",
  },
  {
    icon: Database,
    title: "OSINT & OFAC Intelligence",
    metric: "150+ Monitored Entities",
    body: "Cross-checks counterparties against live OFAC SDN lists, FBI advisories, ransomware rings (LockBit, Conti), and state-sponsored groups (Lazarus).",
  },
  {
    icon: GitBranch,
    title: "Forensic Pattern Detectors",
    metric: "9 Real-Time Detectors",
    body: "Automated heuristics detect Tornado Cash contracts, Wasabi/JoinMarket mixers, sequential peel chains, round-value structuring, and layering.",
  },
  {
    icon: Bell,
    title: "Real-Time Watchlist Surveillance",
    metric: "<100ms Ingestion",
    body: "Monitor high-risk wallets 24/7. Automatically receive event feeds when target addresses execute incoming or outgoing transactions.",
  },
  {
    icon: FileText,
    title: "Court-Ready Forensic Reports",
    metric: "Audit-Grade PDF Export",
    body: "Generate comprehensive evidentiary dossiers with executive summaries, pattern breakdowns, full transaction ledgers, and evidentiary hashes.",
  },
];

function Capabilities() {
  return (
    <section className="bg-features border-b border-border py-16 sm:py-20">
      <div className="bg-layer-content mx-auto max-w-7xl px-4 sm:px-6">
        <div className="max-w-2xl">
          <span className="text-[11px] font-semibold tracking-wider text-primary uppercase">Platform Capabilities</span>
          <h2 className="mt-2 text-3xl font-bold tracking-tight text-foreground sm:text-4xl">
            Enterprise Cryptocurrency Forensics Suite
          </h2>
          <p className="mt-3 text-sm leading-relaxed text-muted-foreground">
            Purpose-built for investigators who need auditable proof and verifiable scoring rather than black-box assumptions.
          </p>
        </div>

        <div className="mt-10 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {CAPABILITIES.map((c, i) => (
            <Reveal key={c.title} delay={i * 40} className="panel p-6 bg-card/80 border-border/80 hover:border-primary/50 transition-all hover:shadow-xl">
              <div className="flex items-center justify-between">
                <span className="flex h-10 w-10 items-center justify-center rounded-lg border border-border bg-muted-surface text-primary">
                  <c.icon className="h-5 w-5" />
                </span>
                <span className="rounded-full bg-primary/10 px-2.5 py-0.5 font-data text-[10px] font-semibold text-primary">
                  {c.metric}
                </span>
              </div>
              <h3 className="mt-4 text-base font-bold text-foreground">{c.title}</h3>
              <p className="mt-2 text-xs leading-relaxed text-muted-foreground">{c.body}</p>
            </Reveal>
          ))}
        </div>
      </div>
    </section>
  );
}

/* ── 5. INTERACTIVE CASE STUDY SIMULATOR ─────────────────────────────────── */

const DEMO_CASES = [
  {
    name: "Lazarus Group (North Korea)",
    address: "0x098B716B8Aaf21512996dC57EB0615e2383E2f96",
    chain: "eth" as Chain,
    category: "OFAC SDN Sanctioned",
    risk: 98,
    label: "CRITICAL",
    detectors: ["OFAC SDN Direct Match", "Mixer Interaction (Tornado Cash)", "Peel Chain Structuring"],
    summary: "High-value laundering vector linked to state-sponsored cryptocurrency theft operations.",
  },
  {
    name: "Tornado Cash Router",
    address: "0x722122df12d4e14e13ac3b6895a86e84145b6967",
    chain: "eth" as Chain,
    category: "Mixer Service",
    risk: 95,
    label: "CRITICAL",
    detectors: ["OFAC Sanctioned Contract", "Cryptographic Anonymization Pool", "High Inflow Velocity"],
    summary: "Primary router contract for zero-knowledge privacy pool mixer sanctioned under Executive Order 13694.",
  },
  {
    name: "BitMEX Exchange Hot Wallet",
    address: "3BMEX14H3b5mKfvfXF9j5W7GfH37tXpS9t",
    chain: "btc" as Chain,
    category: "Centralized Exchange",
    risk: 42,
    label: "MEDIUM",
    detectors: ["Exchange Aggregation", "High Volume Fan-in", "Clean Counterparties"],
    summary: "High transaction volume wallet with typical centralized exchange settlement patterns.",
  },
  {
    name: "Binance Hot Wallet 14",
    address: "0x28c6c06298d514db089934071355e5743bf21d60",
    chain: "eth" as Chain,
    category: "Legitimate Exchange",
    risk: 18,
    label: "LOW",
    detectors: ["KYC Exchange Entity", "Balanced Inflow/Outflow", "No Sanctions Proximity"],
    summary: "Institutional liquidity pool with verified custodial counterparty registrations.",
  },
];

function InteractiveCases() {
  const [selectedCase, setSelectedCase] = useState<(typeof DEMO_CASES)[number]>(DEMO_CASES[0] as (typeof DEMO_CASES)[number]);
  const activeCase = selectedCase || DEMO_CASES[0];

  return (
    <section className="border-b border-border bg-card py-16 sm:py-20">
      <div className="mx-auto max-w-7xl px-4 sm:px-6">
        <div className="max-w-2xl">
          <span className="text-[11px] font-semibold tracking-wider text-primary uppercase">Interactive Simulation</span>
          <h2 className="mt-2 text-3xl font-bold tracking-tight text-foreground sm:text-4xl">
            See Forensic Detection in Action
          </h2>
          <p className="mt-3 text-sm text-muted-foreground">
            Select a verified case profile below to examine automated pattern detection and ML risk scoring.
          </p>
        </div>

        <div className="mt-10 grid gap-6 lg:grid-cols-12">
          {/* Case Selector Buttons */}
          <div className="space-y-3 lg:col-span-5">
            {DEMO_CASES.map((c) => (
              <button
                key={c.name}
                type="button"
                onClick={() => setSelectedCase(c)}
                className={cn(
                  "w-full text-left rounded-xl border p-4 transition-all",
                  activeCase.name === c.name
                    ? "border-primary bg-primary/10 shadow-md ring-1 ring-primary"
                    : "border-border bg-muted-surface/40 hover:bg-muted-surface",
                )}
              >
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-foreground text-sm">{c.name}</span>
                  <span
                    className={cn(
                      "rounded-full px-2 py-0.5 font-data text-[10px] font-bold uppercase",
                      c.risk >= 80 ? "bg-danger/20 text-danger" : c.risk >= 40 ? "bg-warning/20 text-warning" : "bg-success/20 text-success",
                    )}
                  >
                    Risk: {c.risk}
                  </span>
                </div>
                <div className="mt-1.5 flex items-center gap-2 text-xs text-muted-foreground">
                  <ChainIcon chain={c.chain} className="h-3 w-3" />
                  <span>{chainName(c.chain)}</span>
                  <span>•</span>
                  <span>{c.category}</span>
                </div>
              </button>
            ))}
          </div>

          {/* Active Case Inspection Dossier */}
          <div className="panel p-6 lg:col-span-7 bg-muted-surface/20 border-border/80">
            <div className="flex flex-col justify-between gap-3 border-b border-border pb-4 sm:flex-row sm:items-center">
              <div>
                <span className="text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
                  Simulated Analysis Dossier
                </span>
                <h3 className="mt-1 text-lg font-bold text-foreground">{activeCase.name}</h3>
              </div>
              <div className="flex items-center gap-2">
                <span className="font-data text-xs text-muted-foreground">Chain: {activeCase.chain.toUpperCase()}</span>
                <span
                  className={cn(
                    "rounded-md px-2.5 py-1 font-data text-xs font-bold",
                    activeCase.risk >= 80 ? "bg-danger text-white" : activeCase.risk >= 40 ? "bg-warning text-black" : "bg-success text-white",
                  )}
                >
                  SCORE: {activeCase.risk}/100
                </span>
              </div>
            </div>

            <div className="mt-5 space-y-4">
              <div>
                <p className="text-xs font-semibold text-muted-foreground uppercase tracking-wider">Subject Address</p>
                <p className="mt-1 font-data text-xs bg-muted-surface p-2.5 rounded-lg border border-border text-foreground break-all">
                  {activeCase.address}
                </p>
              </div>

              <div>
                <p className="text-xs font-semibold text-muted-foreground uppercase tracking-wider">Triggered Detectors</p>
                <div className="mt-2 space-y-2">
                  {activeCase.detectors.map((d) => (
                    <div key={d} className="flex items-center gap-2 rounded-md border border-border/70 bg-card p-2 text-xs">
                      <AlertTriangle className="h-3.5 w-3.5 text-warning shrink-0" />
                      <span className="font-medium text-foreground">{d}</span>
                    </div>
                  ))}
                </div>
              </div>

              <div>
                <p className="text-xs font-semibold text-muted-foreground uppercase tracking-wider">Investigative Conclusion</p>
                <p className="mt-1.5 text-xs leading-relaxed text-muted-foreground bg-card/60 p-3 rounded-lg border border-border">
                  {activeCase.summary}
                </p>
              </div>

              <div className="pt-2 flex justify-end">
                <Button asChild size="sm" className="bg-primary text-primary-foreground hover:bg-primary/90">
                  <Link to="/analyze" search={{ address: activeCase.address, chain: activeCase.chain, autorun: true }}>
                    Execute Live Trace <ArrowRight className="ml-1.5 h-3.5 w-3.5" />
                  </Link>
                </Button>
              </div>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}

/* ── 6. ENTERPRISE PRICING SECTION ───────────────────────────────────────── */

function PricingSection() {
  const tiers = [
    {
      name: "Community",
      price: "$0",
      desc: "For individual researchers and academic analysis.",
      features: [
        "10 analyses per month",
        "Up to 2 hops traversal",
        "Public OSINT corpus access",
        "Community support",
        "Standard web dashboard",
      ],
      cta: "Get Started Free",
      popular: false,
    },
    {
      name: "Professional",
      price: "$49",
      period: "/month",
      desc: "For compliance officers and active investigators.",
      features: [
        "100 analyses per month",
        "Deep 3-hop graph traversal",
        "Unlimited PDF dossier exports",
        "Real-time watchlist alerts",
        "AI summary generation (Llama-3)",
        "Priority email support",
      ],
      cta: "Start 14-Day Trial",
      popular: true,
    },
    {
      name: "Enterprise",
      price: "$299",
      period: "/month",
      desc: "For institutional teams, exchanges, and law enforcement.",
      features: [
        "Unlimited monthly analyses",
        "Deep 3-hop multi-chain tracing",
        "Programmatic REST API keys",
        "Team workspaces & RBAC (50 seats)",
        "SOC 2 & audit log exports",
        "Dedicated account manager",
      ],
      cta: "Contact Enterprise Sales",
      popular: false,
    },
  ];

  return (
    <section className="border-b border-border bg-muted-surface/20 py-16 sm:py-20">
      <div className="mx-auto max-w-7xl px-4 sm:px-6">
        <div className="text-center max-w-2xl mx-auto">
          <span className="text-[11px] font-semibold tracking-wider text-primary uppercase">Transparent Pricing</span>
          <h2 className="mt-2 text-3xl font-bold tracking-tight text-foreground sm:text-4xl">
            Fair Plans for Teams of Any Scale
          </h2>
          <p className="mt-3 text-sm text-muted-foreground">
            No six-figure lock-in contracts. Upgrade or cancel anytime with full multi-tenant workspace management.
          </p>
        </div>

        <div className="mt-12 grid gap-6 sm:grid-cols-2 lg:grid-cols-3">
          {tiers.map((t) => (
            <div
              key={t.name}
              className={cn(
                "relative flex flex-col rounded-2xl border bg-card p-7 shadow-lg transition-all",
                t.popular ? "border-primary ring-2 ring-primary/40 shadow-primary/10" : "border-border",
              )}
            >
              {t.popular && (
                <span className="absolute -top-3 left-1/2 -translate-x-1/2 rounded-full bg-primary px-3 py-0.5 text-[10px] font-bold text-primary-foreground uppercase tracking-widest">
                  Most Popular
                </span>
              )}

              <div>
                <h3 className="text-lg font-bold text-foreground">{t.name}</h3>
                <p className="mt-1 text-xs text-muted-foreground">{t.desc}</p>
                <div className="mt-5 flex items-baseline">
                  <span className="font-data text-4xl font-extrabold text-foreground">{t.price}</span>
                  {t.period && <span className="text-xs text-muted-foreground ml-1">{t.period}</span>}
                </div>
              </div>

              <div className="my-6 border-t border-border" />

              <ul className="space-y-3 text-xs flex-1">
                {t.features.map((f) => (
                  <li key={f} className="flex items-center gap-2.5">
                    <CheckCircle2 className="h-4 w-4 text-primary shrink-0" />
                    <span className="text-foreground">{f}</span>
                  </li>
                ))}
              </ul>

              <div className="mt-8">
                <Button
                  asChild
                  className={cn(
                    "w-full font-semibold h-11",
                    t.popular ? "bg-primary text-primary-foreground hover:bg-primary/90" : "variant-outline",
                  )}
                >
                  <Link to="/billing">{t.cta}</Link>
                </Button>
              </div>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}

/* ── 7. TRUST & COMPLIANCE SIGNALS ───────────────────────────────────────── */

function TrustSignals() {
  return (
    <section className="border-b border-border bg-card py-12">
      <div className="mx-auto max-w-7xl px-4 sm:px-6">
        <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
          <div className="flex items-center gap-3 p-3">
            <ShieldCheck className="h-6 w-6 text-primary shrink-0" />
            <div>
              <p className="text-xs font-bold text-foreground">SOC 2 Type II Ready</p>
              <p className="text-[11px] text-muted-foreground">Rigorous data controls</p>
            </div>
          </div>
          <div className="flex items-center gap-3 p-3">
            <Lock className="h-6 w-6 text-primary shrink-0" />
            <div>
              <p className="text-xs font-bold text-foreground">Zero Custody & Non-Custodial</p>
              <p className="text-[11px] text-muted-foreground">Read-only chain indexing</p>
            </div>
          </div>
          <div className="flex items-center gap-3 p-3">
            <FileText className="h-6 w-6 text-primary shrink-0" />
            <div>
              <p className="text-xs font-bold text-foreground">Chain of Custody</p>
              <p className="text-[11px] text-muted-foreground">Audit-ready timestamping</p>
            </div>
          </div>
          <div className="flex items-center gap-3 p-3">
            <Activity className="h-6 w-6 text-primary shrink-0" />
            <div>
              <p className="text-xs font-bold text-foreground">99.9% Uptime SLA</p>
              <p className="text-[11px] text-muted-foreground">High availability nodes</p>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}

/* ── 8. FOOTER ───────────────────────────────────────────────────────────── */

function HomeFooter() {
  return (
    <footer className="bg-card text-muted-foreground border-t border-border">
      <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-6 px-4 py-10 sm:px-6">
        <div className="flex items-center gap-3">
          <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-primary text-primary-foreground">
            <Shield className="h-4 w-4" />
          </span>
          <div>
            <p className="font-semibold text-foreground text-sm">MKChain Forensics</p>
            <p className="text-[11px] text-muted-foreground">Enterprise Blockchain Intelligence Suite</p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-6 text-xs">
          <Link to="/analyze" className="hover:text-foreground transition-colors">Analyzer</Link>
          <Link to="/osint" className="hover:text-foreground transition-colors">Threat Database</Link>
          <Link to="/compare" className="hover:text-foreground transition-colors">Compare</Link>
          <Link to="/alerts" className="hover:text-foreground transition-colors">Alerts</Link>
          <Link to="/billing" className="hover:text-foreground transition-colors">Plans</Link>
          <a
            href="https://github.com/sumit-prajapat/mkchain"
            target="_blank"
            rel="noreferrer noopener"
            className="flex items-center gap-1 hover:text-foreground transition-colors"
          >
            <Github className="h-3.5 w-3.5" /> Open Source
          </a>
        </div>

        <p className="text-[11px] text-muted-foreground">
          © {new Date().getFullYear()} MKChain Platform. MIT Licensed.
        </p>
      </div>
    </footer>
  );
}

/* ── 9. MAIN PAGE ────────────────────────────────────────────────────────── */

function Home() {
  return (
    <div className="min-h-screen bg-background">
      <Hero />
      <StatsStrip />
      <Capabilities />
      <InteractiveCases />
      <PricingSection />
      <TrustSignals />
      <HomeFooter />
    </div>
  );
}
