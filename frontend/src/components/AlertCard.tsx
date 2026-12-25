import { ActivityIcon, Check, Globe, ShieldAlert, Waves } from "lucide-react";
import { AddressBadge } from "@/components/AddressBadge";
import { Button } from "@/components/ui/button";
import { relativeTime } from "@/lib/chain";
import type { AlertItem } from "@/lib/types";
import { cn } from "@/lib/utils";

// Icons stay in the muted text color; only high-risk and mixer alerts get a colored dot.
const TYPES: Record<string, { label: string; icon: typeof Waves; dot?: string }> = {
  new_tx: { label: "New transaction", icon: ActivityIcon },
  high_risk: { label: "High risk", icon: ShieldAlert, dot: "bg-danger" },
  mixer: { label: "Mixer", icon: Waves, dot: "bg-warning" },
  darkweb: { label: "Dark web", icon: Globe, dot: "bg-purple" },
};

export function AlertCard({ alert, onRead }: { alert: AlertItem; onRead?: (a: AlertItem) => void }) {
  const type = (alert.alert_type ?? alert.type ?? "new_tx").toLowerCase();
  const meta = TYPES[type] ?? TYPES["new_tx"]!;
  const Icon = meta.icon;
  const read = alert.is_read ?? alert.read ?? false;

  return (
    <div className={cn("panel p-4 transition-colors", !read && "border-primary/30")}>
      <div className="flex items-start gap-3">
        <span className="mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-md border border-border bg-muted text-muted-foreground">
          <Icon className="size-4" strokeWidth={1.5} />
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2 text-xs">
            {meta.dot ? <span aria-hidden className={cn("size-1.5 rounded-full", meta.dot)} /> : null}
            <span className="font-medium text-foreground">{meta.label}</span>
            <span className="font-data text-muted-foreground">{relativeTime(alert.created_at ?? alert.timestamp)}</span>
            {!read ? <span className="text-primary">Unread</span> : null}
          </div>
          <p className="mt-2 text-sm break-words text-foreground">{alert.message ?? "Activity detected on a watched address."}</p>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            {alert.address ? <AddressBadge address={alert.address} /> : null}
            {alert.value !== undefined && alert.value !== null ? (
              <span className="font-data text-xs text-muted-foreground">value {String(alert.value)}</span>
            ) : null}
          </div>
        </div>
        {!read && onRead ? (
          <Button variant="ghost" size="sm" className="min-h-11 shrink-0" onClick={() => onRead(alert)}>
            <Check className="size-4" strokeWidth={1.5} /> Mark read
          </Button>
        ) : null}
      </div>
    </div>
  );
}
