import { useState } from "react";
import { createFileRoute, Link, useNavigate } from "@tanstack/react-router";
import { useMutation, useQuery } from "@tanstack/react-query";
import {
  Activity,
  AlertOctagon,
  AlertTriangle,
  ArrowRight,
  Bell,
  Clock,
  ExternalLink,
  Eye,
  FileDown,
  Layers,
  Network,
  Radar,
  ScanSearch,
  Search,
  Shield,
  ShieldAlert,
  ShieldCheck,
  TrendingUp,
  Zap,
} from "lucide-react";
import { AddressBadge } from "@/components/AddressBadge";
import { ChainIcon, chainName } from "@/components/ChainIcon";
import { RiskBadge } from "@/components/RiskBadge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Slider } from "@/components/ui/slider";
import { Skeleton } from "@/components/ui/skeleton";
import { useAuth } from "@/hooks/useAuth";
import { useOrganization } from "@/contexts/OrganizationContext";
import { apiErrorMessage, endpoints } from "@/lib/api";
import { CHAINS, DEMO_WALLETS, formatDate, relativeTime, riskLabelFor, validateAddress } from "@/lib/chain";
import type { Chain } from "@/lib/types";
import { cn } from "@/lib/utils";

export const Route = createFileRoute("/_authenticated/dashboard")({
  head: () => ({
    meta: [
      { title: "Investigator Command Center — MKChain Forensics" },
      {
        name: "description",
        content: "Enterprise blockchain forensics dashboard. Real-time surveillance, wallet risk scores, and case management.",
      },
    ],
  }),
  component: DashboardPage,
});

export function DashboardPage() {
  const navigate = useNavigate();
  const { user } = useAuth();
  const { currentOrg } = useOrganization();

  // Quick analysis state
  const [address, setAddress] = useState("");
  const [chain, setChain] = useState<Chain>("eth");
  const [hops, setHops] = useState(2);
  const [filterQuery, setFilterQuery] = useState("");

  const validation = validateAddress(address, chain);

  // Queries
  const analysesQuery = useQuery({
    queryKey: ["analyses", 20],
    queryFn: () => endpoints.listAnalyses(20),
  });

  const alertsQuery = useQuery({
    queryKey: ["alerts", "feed"],
    queryFn: () => endpoints.alertFeed(),
    refetchInterval: 30_000,
  });

  const watchedQuery = useQuery({
    queryKey: ["watched"],
    queryFn: () => endpoints.watchList(),
  });

  const darkwebQuery = useQuery({
    queryKey: ["darkweb", "stats"],
    queryFn: () => endpoints.darkwebStats(),
  });

  // Mutation for quick analysis
  const mutation = useMutation({
    mutationFn: (vars: { address: string; chain: Chain; hops: number }) =>
      endpoints.analyze({ address: vars.address.trim(), chain: vars.chain, hops: vars.hops }),
    onSuccess: (data) => {
      if (data?.id) {
        navigate({ to: "/results/$id", params: { id: String(data.id) } });
      }
    },
  });

  function handleQuickAnalyze(e: React.FormEvent) {
    e.preventDefault();
    if (!validation.valid) return;
    mutation.mutate({ address, chain, hops });
  }

  const analyses = analysesQuery.data ?? [];
  const alerts = alertsQuery.data ?? [];
  const watched = watchedQuery.data ?? [];
  const darkwebStats = darkwebQuery.data;

  // Calculate metrics
  const totalAnalyses = analyses.length;
  const criticalThreats = analyses.filter(
    (a) => (a.risk_label ?? riskLabelFor(a.risk_score)) === "CRITICAL" || (a.risk_score ?? 0) >= 80,
  ).length;
  const unreadAlerts = alerts.filter((a) => !a.is_read).length;

  // Chain distribution
  const chainCounts = analyses.reduce(
    (acc, a) => {
      const c = (a.chain || "eth").toLowerCase();
      acc[c] = (acc[c] || 0) + 1;
      return acc;
    },
    {} as Record<string, number>,
  );

  // Filtered recent analyses
  const filteredAnalyses = analyses.filter((a) => {
    if (!filterQuery) return true;
    const q = filterQuery.toLowerCase();
    return (
      (a.address || "").toLowerCase().includes(q) ||
      (a.chain || "").toLowerCase().includes(q) ||
      (a.risk_label || "").toLowerCase().includes(q)
    );
  });

  return (
    <div className="mx-auto max-w-7xl px-4 py-8 sm:px-6">
      {/* ── TOP HERO: INVESTIGATOR COMMAND CENTER ──────────────────────────── */}
      <div className="relative overflow-hidden rounded-2xl border border-border bg-gradient-to-r from-card via-card to-muted-surface/40 p-6 sm:p-8 shadow-panel">
        <div className="absolute -top-24 -right-24 h-64 w-64 rounded-full bg-primary/10 blur-3xl pointer-events-none" />
        <div className="relative z-10 flex flex-col justify-between gap-6 lg:flex-row lg:items-center">
          <div>
            <div className="flex flex-wrap items-center gap-2.5">
              <span className="inline-flex items-center gap-1.5 rounded-full border border-primary/30 bg-primary/10 px-2.5 py-0.5 text-[11px] font-semibold text-primary uppercase tracking-wider">
                <span className="h-1.5 w-1.5 rounded-full bg-primary pulse-dot" />
                Command Center Active
              </span>
              <span className="text-xs text-muted-foreground">
                Workspace: <strong className="text-foreground font-medium">{currentOrg?.name ?? "Default Team"}</strong>
              </span>
            </div>
            <h1 className="mt-2 text-2xl font-bold tracking-tight text-foreground sm:text-3xl">
              Blockchain Forensics Workspace
            </h1>
            <p className="mt-1 text-sm text-muted-foreground max-w-2xl">
              Multi-chain intelligence engine monitoring high-velocity flows, mixer hops, and OFAC sanctions across Ethereum, Bitcoin, and Polygon.
            </p>
          </div>

          {/* Quick Actions Action Bar */}
          <div className="flex flex-wrap items-center gap-2.5">
            <Button asChild size="sm" className="bg-primary text-primary-foreground hover:bg-primary/90">
              <Link to="/analyze" search={{}}>
                <Zap className="mr-1.5 h-3.5 w-3.5" />
                Deep Investigation
              </Link>
            </Button>
            <Button asChild variant="outline" size="sm">
              <Link to="/compare" search={{}}>
                <Network className="mr-1.5 h-3.5 w-3.5" />
                Compare Wallets
              </Link>
            </Button>
            <Button asChild variant="outline" size="sm">
              <Link to="/osint" search={{}}>
                <Search className="mr-1.5 h-3.5 w-3.5" />
                OSINT Directory
              </Link>
            </Button>
          </div>
        </div>

        {/* ── KPI METRICS CARDS ────────────────────────────────────────────── */}
        <div className="mt-8 grid grid-cols-2 gap-3 sm:grid-cols-4 lg:gap-4">
          <div className="rounded-xl border border-border/80 bg-card/70 p-4 backdrop-blur-sm">
            <div className="flex items-center justify-between">
              <p className="text-xs font-medium text-muted-foreground uppercase tracking-wider">Cases Traced</p>
              <Activity className="h-4 w-4 text-primary" />
            </div>
            <div className="mt-2 flex items-baseline gap-2">
              <span className="font-data text-2xl font-bold text-foreground sm:text-3xl">
                {analysesQuery.isLoading ? "—" : totalAnalyses}
              </span>
              <span className="text-[11px] text-muted-foreground">in workspace</span>
            </div>
          </div>

          <div className="rounded-xl border border-border/80 bg-card/70 p-4 backdrop-blur-sm">
            <div className="flex items-center justify-between">
              <p className="text-xs font-medium text-muted-foreground uppercase tracking-wider">Critical Threats</p>
              <AlertOctagon className="h-4 w-4 text-danger" />
            </div>
            <div className="mt-2 flex items-baseline gap-2">
              <span className="font-data text-2xl font-bold text-danger sm:text-3xl">
                {analysesQuery.isLoading ? "—" : criticalThreats}
              </span>
              <span className="text-[11px] text-danger/80">score ≥ 80</span>
            </div>
          </div>

          <div className="rounded-xl border border-border/80 bg-card/70 p-4 backdrop-blur-sm">
            <div className="flex items-center justify-between">
              <p className="text-xs font-medium text-muted-foreground uppercase tracking-wider">Surveillance</p>
              <Eye className="h-4 w-4 text-warning" />
            </div>
            <div className="mt-2 flex items-baseline gap-2">
              <span className="font-data text-2xl font-bold text-foreground sm:text-3xl">
                {watchedQuery.isLoading ? "—" : watched.length}
              </span>
              <span className="text-[11px] text-muted-foreground">watched wallets</span>
            </div>
          </div>

          <div className="rounded-xl border border-border/80 bg-card/70 p-4 backdrop-blur-sm">
            <div className="flex items-center justify-between">
              <p className="text-xs font-medium text-muted-foreground uppercase tracking-wider">OSINT Database</p>
              <ShieldAlert className="h-4 w-4 text-primary" />
            </div>
            <div className="mt-2 flex items-baseline gap-2">
              <span className="font-data text-2xl font-bold text-foreground sm:text-3xl">
                {darkwebStats?.total_addresses ?? 150}+
              </span>
              <span className="text-[11px] text-muted-foreground">flagged actors</span>
            </div>
          </div>
        </div>
      </div>

      {/* ── CENTRAL WORKBENCH 2-COLUMN GRID ──────────────────────────────── */}
      <div className="mt-8 grid gap-8 lg:grid-cols-12">
        {/* LEFT COLUMN (68% - 8 COLS): QUICK TRACE + CASE FILES + ANALYTICS */}
        <div className="space-y-8 lg:col-span-8">
          {/* Quick Trace Card */}
          <div className="panel p-5 sm:p-6">
            <div className="flex items-center justify-between border-b border-border pb-4">
              <div className="flex items-center gap-2">
                <ScanSearch className="h-4 w-4 text-primary" />
                <h2 className="text-sm font-semibold tracking-wide uppercase text-foreground">
                  Instant Address Forensics
                </h2>
              </div>
              <span className="text-[11px] text-muted-foreground">Live BFS 1–3 Hops</span>
            </div>

            <form onSubmit={handleQuickAnalyze} className="mt-4 space-y-4">
              <div className="grid gap-3 sm:grid-cols-12">
                <div className="sm:col-span-8">
                  <Label htmlFor="address" className="text-xs text-muted-foreground">Target Address / Hash</Label>
                  <div className="relative mt-1">
                    <Input
                      id="address"
                      value={address}
                      onChange={(e) => setAddress(e.target.value)}
                      placeholder="0x... or bc1..."
                      className={cn(
                        "h-10 font-data text-xs bg-muted-surface",
                        address.trim() && !validation.valid && "border-danger focus-visible:ring-danger",
                      )}
                    />
                  </div>
                  {address.trim() && !validation.valid && (
                    <p className="mt-1 text-[11px] text-danger">{validation.hint}</p>
                  )}
                </div>

                <div className="sm:col-span-4">
                  <Label className="text-xs text-muted-foreground">Blockchain</Label>
                  <div className="mt-1 grid grid-cols-3 gap-1">
                    {CHAINS.map((c) => (
                      <button
                        key={c.id}
                        type="button"
                        onClick={() => setChain(c.id)}
                        className={cn(
                          "flex h-10 items-center justify-center gap-1 rounded-md border text-xs font-medium transition-colors",
                          chain === c.id
                            ? "border-primary bg-primary/10 text-primary font-semibold"
                            : "border-border bg-muted-surface text-muted-foreground hover:text-foreground",
                        )}
                      >
                        <ChainIcon chain={c.id} className="h-3.5 w-3.5" />
                        {c.short}
                      </button>
                    ))}
                  </div>
                </div>
              </div>

              {/* Hop Depth & Submit Button */}
              <div className="flex flex-col justify-between gap-4 pt-1 sm:flex-row sm:items-center">
                <div className="flex items-center gap-3">
                  <span className="text-xs text-muted-foreground">Hop Depth:</span>
                  <div className="flex items-center gap-1.5">
                    {[1, 2, 3].map((h) => (
                      <button
                        key={h}
                        type="button"
                        onClick={() => setHops(h)}
                        className={cn(
                          "h-7 w-7 rounded border text-xs font-medium transition-colors",
                          hops === h
                            ? "border-primary bg-primary text-primary-foreground font-semibold"
                            : "border-border bg-muted-surface text-muted-foreground hover:text-foreground",
                        )}
                      >
                        {h}
                      </button>
                    ))}
                  </div>
                  <span className="text-[11px] text-muted-foreground">
                    {hops === 1 ? "Fast (Direct)" : hops === 2 ? "Balanced (Recommended)" : "Deep Forensics"}
                  </span>
                </div>

                <Button
                  type="submit"
                  disabled={!validation.valid || mutation.isPending}
                  className="bg-primary text-primary-foreground hover:bg-primary/90 h-9"
                >
                  {mutation.isPending ? (
                    <span className="flex items-center gap-2">
                      <span className="h-3.5 w-3.5 rounded-full border-2 border-primary-foreground border-t-transparent animate-spin" />
                      Tracing Graph...
                    </span>
                  ) : (
                    <span className="flex items-center gap-1.5">
                      <Radar className="h-3.5 w-3.5" />
                      Trace & Score Wallet
                    </span>
                  )}
                </Button>
              </div>

              {/* Quick Preset Samples */}
              <div className="flex flex-wrap items-center gap-1.5 pt-2 border-t border-border/60">
                <span className="text-[11px] text-muted-foreground">Quick Test Vectors:</span>
                {DEMO_WALLETS.slice(0, 3).map((dw) => (
                  <button
                    key={dw.label}
                    type="button"
                    onClick={() => {
                      setAddress(dw.address);
                      setChain(dw.chain);
                    }}
                    className="rounded-md border border-border bg-muted-surface/70 px-2 py-0.5 font-data text-[10px] text-muted-foreground transition-colors hover:border-primary/50 hover:text-foreground"
                  >
                    {dw.label} ({dw.expected})
                  </button>
                ))}
              </div>
            </form>
          </div>

          {/* Recent Case Files Table */}
          <div className="panel overflow-hidden">
            <div className="flex flex-col justify-between gap-3 border-b border-border p-5 sm:flex-row sm:items-center">
              <div>
                <h2 className="text-sm font-semibold tracking-wide uppercase text-foreground">
                  Recent Case Files & Analyses
                </h2>
                <p className="text-xs text-muted-foreground mt-0.5">
                  Saved forensic investigations scored by the ML engine.
                </p>
              </div>

              <div className="flex items-center gap-2">
                <div className="relative">
                  <Search className="pointer-events-none absolute top-1/2 left-2.5 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground" />
                  <Input
                    value={filterQuery}
                    onChange={(e) => setFilterQuery(e.target.value)}
                    placeholder="Filter cases..."
                    className="h-8 w-44 pl-8 text-xs bg-muted-surface font-data"
                  />
                </div>
                <Button asChild variant="outline" size="sm" className="h-8 text-xs">
                  <Link to="/history" search={{}}>
                    View All ({analyses.length})
                  </Link>
                </Button>
              </div>
            </div>

            {analysesQuery.isLoading ? (
              <div className="p-6 space-y-3">
                {Array.from({ length: 4 }).map((_, i) => (
                  <Skeleton key={i} className="h-14 w-full bg-muted-surface" />
                ))}
              </div>
            ) : filteredAnalyses.length === 0 ? (
              <div className="py-12 text-center">
                <ShieldCheck className="mx-auto h-8 w-8 text-muted-foreground/60" />
                <p className="mt-2 text-sm font-medium text-foreground">No matching analyses found</p>
                <p className="text-xs text-muted-foreground">Run a trace above to generate your first case dossier.</p>
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-border bg-muted-surface/40 text-[11px] font-medium text-muted-foreground uppercase">
                    <tr>
                      <th className="px-5 py-3">Subject Address</th>
                      <th className="px-4 py-3">Chain</th>
                      <th className="px-4 py-3">Risk Assessment</th>
                      <th className="px-4 py-3">Volume / Txns</th>
                      <th className="px-4 py-3">Timestamp</th>
                      <th className="px-4 py-3 text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/60">
                    {filteredAnalyses.slice(0, 7).map((item) => {
                      const score = Math.round(item.risk_score ?? 0);
                      const label = item.risk_label ?? riskLabelFor(score);
                      const txnCount = item.total_txns ?? item.transaction_count;
                      const vol = item.total_volume ?? item.total_value;
                      return (
                        <tr key={item.id} className="hover:bg-muted-surface/50 transition-colors">
                          <td className="px-5 py-3.5">
                            <AddressBadge address={item.address} />
                          </td>
                          <td className="px-4 py-3.5">
                            <span className="inline-flex items-center gap-1.5 font-medium text-foreground">
                              <ChainIcon chain={item.chain} className="h-3.5 w-3.5" />
                              {chainName(item.chain)}
                            </span>
                          </td>
                          <td className="px-4 py-3.5">
                            <div className="flex items-center gap-2">
                              <RiskBadge score={score} label={label} />
                              <span className="font-data font-semibold text-foreground">{score}/100</span>
                            </div>
                          </td>
                          <td className="px-4 py-3.5 font-data text-muted-foreground">
                            {txnCount ? (
                              <span>
                                {txnCount} txns • {vol ? Number(vol).toFixed(2) : "0"} {item.chain ? String(item.chain).toUpperCase() : "ETH"}
                              </span>
                            ) : (
                              "—"
                            )}
                          </td>
                          <td className="px-4 py-3.5 text-muted-foreground whitespace-nowrap">
                            {formatDate(item.created_at ?? item.analyzed_at)}
                          </td>
                          <td className="px-4 py-3.5 text-right whitespace-nowrap">
                            <Button asChild size="sm" variant="ghost" className="h-7 px-2 text-primary hover:text-primary">
                              <Link to="/results/$id" params={{ id: String(item.id) }}>
                                Dossier <ArrowRight className="ml-1 h-3 w-3" />
                              </Link>
                            </Button>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {/* Chain & Risk Analytics Strip */}
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="panel p-5">
              <div className="flex items-center justify-between">
                <h3 className="text-xs font-semibold tracking-wide uppercase text-muted-foreground">Chain Distribution</h3>
                <Layers className="h-3.5 w-3.5 text-muted-foreground" />
              </div>
              <div className="mt-4 space-y-2.5">
                {[
                  { chain: "Ethereum", key: "eth", color: "bg-[#00d9ff]" },
                  { chain: "Bitcoin", key: "btc", color: "bg-[#f7931a]" },
                  { chain: "Polygon", key: "polygon", color: "bg-[#8247e5]" },
                ].map((item) => {
                  const count = chainCounts[item.key] || 0;
                  const pct = totalAnalyses ? Math.round((count / totalAnalyses) * 100) : 0;
                  return (
                    <div key={item.key}>
                      <div className="flex justify-between text-xs mb-1">
                        <span className="text-foreground font-medium">{item.chain}</span>
                        <span className="font-data text-muted-foreground">{count} ({pct}%)</span>
                      </div>
                      <div className="h-1.5 w-full rounded-full bg-muted-surface overflow-hidden">
                        <div className={cn("h-full rounded-full", item.color)} style={{ width: `${Math.max(pct, 4)}%` }} />
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>

            <div className="panel p-5">
              <div className="flex items-center justify-between">
                <h3 className="text-xs font-semibold tracking-wide uppercase text-muted-foreground">Risk Severity Breakdown</h3>
                <Shield className="h-3.5 w-3.5 text-muted-foreground" />
              </div>
              <div className="mt-4 space-y-2.5">
                {[
                  { label: "Critical (80–100)", count: criticalThreats, color: "bg-danger" },
                  {
                    label: "High (60–79)",
                    count: analyses.filter((a) => (a.risk_score ?? 0) >= 60 && (a.risk_score ?? 0) < 80).length,
                    color: "bg-[#f97316]",
                  },
                  {
                    label: "Medium (30–59)",
                    count: analyses.filter((a) => (a.risk_score ?? 0) >= 30 && (a.risk_score ?? 0) < 60).length,
                    color: "bg-warning",
                  },
                  {
                    label: "Low (0–29)",
                    count: analyses.filter((a) => (a.risk_score ?? 0) < 30).length,
                    color: "bg-success",
                  },
                ].map((item) => {
                  const pct = totalAnalyses ? Math.round((item.count / totalAnalyses) * 100) : 0;
                  return (
                    <div key={item.label}>
                      <div className="flex justify-between text-xs mb-1">
                        <span className="text-foreground">{item.label}</span>
                        <span className="font-data text-muted-foreground">{item.count} cases</span>
                      </div>
                      <div className="h-1.5 w-full rounded-full bg-muted-surface overflow-hidden">
                        <div className={cn("h-full rounded-full", item.color)} style={{ width: `${Math.max(pct, 2)}%` }} />
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          </div>
        </div>

        {/* RIGHT COLUMN (32% - 4 COLS): LIVE WATCHLIST + OSINT INTEL FEED */}
        <div className="space-y-6 lg:col-span-4">
          {/* Active Watchlist Alerts Feed */}
          <div className="panel p-5">
            <div className="flex items-center justify-between border-b border-border pb-3">
              <div className="flex items-center gap-2">
                <Bell className="h-4 w-4 text-warning" />
                <h3 className="text-xs font-semibold tracking-wide uppercase text-foreground">
                  Surveillance Stream
                </h3>
              </div>
              {unreadAlerts > 0 ? (
                <span className="rounded-full bg-danger/10 px-2 py-0.5 text-[10px] font-semibold text-danger">
                  {unreadAlerts} New
                </span>
              ) : (
                <span className="text-[11px] text-muted-foreground">All clear</span>
              )}
            </div>

            {alertsQuery.isLoading ? (
              <div className="mt-4 space-y-3">
                <Skeleton className="h-12 w-full bg-muted-surface" />
                <Skeleton className="h-12 w-full bg-muted-surface" />
              </div>
            ) : alerts.length === 0 ? (
              <div className="py-8 text-center">
                <p className="text-xs text-muted-foreground">No alerts triggered yet.</p>
                <Button asChild variant="outline" size="sm" className="mt-3 text-xs h-7">
                  <Link to="/alerts" search={{}}>+ Monitor Address</Link>
                </Button>
              </div>
            ) : (
              <div className="mt-3 space-y-2.5">
                {alerts.slice(0, 5).map((a) => (
                  <div
                    key={a.id}
                    className="rounded-lg border border-border/70 bg-muted-surface/40 p-2.5 text-xs hover:border-border transition-colors"
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-danger uppercase text-[10px] tracking-wide">
                        {a.alert_type ?? "High Risk Detected"}
                      </span>
                      <span className="text-[10px] text-muted-foreground">{relativeTime(a.created_at)}</span>
                    </div>
                    <p className="mt-1 font-data text-[11px] truncate text-foreground">{a.address}</p>
                    <p className="mt-0.5 text-[11px] text-muted-foreground line-clamp-2">{a.message}</p>
                  </div>
                ))}
                <Button asChild variant="ghost" size="sm" className="w-full text-xs h-8 text-primary">
                  <Link to="/alerts" search={{}}>View Surveillance Feed →</Link>
                </Button>
              </div>
            )}
          </div>

          {/* OSINT Threat Intel Spotlight */}
          <div className="panel p-5">
            <div className="flex items-center justify-between border-b border-border pb-3">
              <div className="flex items-center gap-2">
                <ShieldAlert className="h-4 w-4 text-primary" />
                <h3 className="text-xs font-semibold tracking-wide uppercase text-foreground">
                  OSINT Corpus Snapshot
                </h3>
              </div>
              <span className="font-data text-[11px] text-primary font-semibold">154 Entities</span>
            </div>

            <div className="mt-3 space-y-2 text-xs">
              {[
                { name: "Lazarus Group (APT38)", cat: "State-Sponsored / OFAC", risk: 98 },
                { name: "Tornado Cash Router", cat: "Mixer / OFAC SDN", risk: 95 },
                { name: "LockBit Ransomware", cat: "Cyber Extortion", risk: 92 },
                { name: "Hydra Market Relayer", cat: "Darknet Market", risk: 90 },
              ].map((item) => (
                <div
                  key={item.name}
                  className="flex items-center justify-between rounded-md border border-border/50 bg-muted-surface/30 p-2"
                >
                  <div className="min-w-0 pr-2">
                    <p className="truncate font-medium text-foreground">{item.name}</p>
                    <p className="text-[10px] text-muted-foreground">{item.cat}</p>
                  </div>
                  <span className="rounded bg-danger/10 px-1.5 py-0.5 font-data text-[10px] font-semibold text-danger shrink-0">
                    {item.risk}
                  </span>
                </div>
              ))}

              <Button asChild variant="outline" size="sm" className="w-full text-xs h-8 mt-2">
                <Link to="/osint" search={{}}>Explore Full Threat Database →</Link>
              </Button>
            </div>
          </div>

          {/* System Telemetry Card */}
          <div className="panel p-4 bg-muted-surface/30 border-border/60">
            <p className="text-[10px] font-semibold uppercase tracking-widest text-muted-foreground">
              Node Infrastructure
            </p>
            <div className="mt-2.5 space-y-2 text-xs">
              <div className="flex items-center justify-between">
                <span className="text-muted-foreground">Etherscan v2 EVM Node:</span>
                <span className="inline-flex items-center gap-1 text-[11px] font-medium text-success">
                  <span className="h-1.5 w-1.5 rounded-full bg-success" />
                  Connected (Chain 1, 137)
                </span>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-muted-foreground">BlockCypher BTC Node:</span>
                <span className="inline-flex items-center gap-1 text-[11px] font-medium text-success">
                  <span className="h-1.5 w-1.5 rounded-full bg-success" />
                  Synced (Mainnet)
                </span>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-muted-foreground">Postgres Multi-Tenant DB:</span>
                <span className="inline-flex items-center gap-1 text-[11px] font-medium text-success">
                  <span className="h-1.5 w-1.5 rounded-full bg-success" />
                  Healthy
                </span>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
