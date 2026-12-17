import { Badge } from "@/components/ui/badge";
import { scoreClass, statusTone } from "@/lib/format";
import { cn } from "@/lib/utils";

export function ScoreBadge({ label }: { label: string | null | undefined }) {
  return (
    <Badge variant="outline" className={cn("font-medium", scoreClass(label))}>
      {label || "Unscored"}
    </Badge>
  );
}

export function StatusBadge({ status }: { status: string }) {
  return (
    <Badge variant="outline" className={cn("font-medium", statusTone(status))}>
      {status}
    </Badge>
  );
}
