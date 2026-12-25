import { cn } from "@/lib/utils";

/** Background class for each chain's brand-derived color. */
export const CHAIN_BG: Record<string, string> = {
  eth: "bg-chain-eth",
  btc: "bg-chain-btc",
  polygon: "bg-chain-polygon",
};

/** Background class for each risk level, from low (green) to critical (red). */
export const RISK_BG: Record<string, string> = {
  CRITICAL: "bg-critical",
  HIGH: "bg-risk-high",
  MEDIUM: "bg-warning",
  LOW: "bg-success",
};

export function ChainDot({ chain, className }: { chain?: string; className?: string }) {
  return (
    <span
      aria-hidden
      className={cn("inline-block size-2 shrink-0 rounded-full", CHAIN_BG[(chain ?? "eth").toLowerCase()] ?? "bg-muted-foreground", className)}
    />
  );
}
