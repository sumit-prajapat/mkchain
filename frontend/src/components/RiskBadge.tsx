import { riskLabelFor } from "@/lib/chain";
import { cn } from "@/lib/utils";

interface Props {
  score?: number | undefined;
  label?: string | undefined;
  showScore?: boolean | undefined;
  className?: string | undefined;
}

const LEVELS: Record<string, { text: string; dot: string }> = {
  CRITICAL: { text: "Critical", dot: "bg-critical" },
  HIGH: { text: "High", dot: "bg-risk-high" },
  MEDIUM: { text: "Medium", dot: "bg-warning" },
  LOW: { text: "Low", dot: "bg-success" },
};

/**
 * Risk level as quiet text with a small status dot. Color lives only in the dot,
 * so a table full of scores stays readable; the score sits beside it in mono.
 */
export function RiskBadge({ score, label, showScore = true, className }: Props) {
  const key = (label ?? riskLabelFor(score)).toUpperCase();
  const level = LEVELS[key] ?? { text: label ?? key, dot: "bg-muted-foreground" };
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-md border border-border bg-card px-2 py-0.5 text-xs font-medium whitespace-nowrap text-foreground",
        className,
      )}
    >
      <span aria-hidden className={cn("size-1.5 shrink-0 rounded-full", level.dot)} />
      {level.text}
      {showScore && typeof score === "number" ? (
        <span className="font-data text-muted-foreground">{Math.round(score)}</span>
      ) : null}
    </span>
  );
}
