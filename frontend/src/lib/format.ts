export function fmtDate(value: string | null | undefined): string {
  if (!value) return "—";
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return value;
  return d.toLocaleString("en-GB", {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
    timeZone: "Asia/Kolkata",
  });
}

export function fmtScore(n: number | null | undefined): string {
  if (n === null || n === undefined) return "—";
  return Number.isInteger(n) ? String(n) : n.toFixed(1);
}

export function fmtPct(n: number | null | undefined): string {
  if (n === null || n === undefined) return "—";
  return `${Math.round(n * 100)}%`;
}

export function scoreClass(label: string | null | undefined): string {
  switch (label) {
    case "Hot":
      return "bg-red-50 text-red-700 border-red-200";
    case "Warm":
      return "bg-amber-50 text-amber-800 border-amber-200";
    case "Cold":
      return "bg-blue-50 text-blue-700 border-blue-200";
    default:
      return "bg-slate-50 text-slate-600 border-slate-200";
  }
}

export function statusTone(status: string): string {
  if (status.includes("HUMAN") || status.includes("REVIEW")) return "bg-purple-50 text-purple-700 border-purple-200";
  if (status.includes("MEETING") || status.includes("BOOKED")) return "bg-emerald-50 text-emerald-700 border-emerald-200";
  if (status.includes("ERROR") || status.includes("OPTED")) return "bg-red-50 text-red-700 border-red-200";
  if (status.includes("PARK") || status.includes("CLOSED")) return "bg-slate-100 text-slate-600 border-slate-200";
  return "bg-indigo-50 text-indigo-700 border-indigo-200";
}

export function uid(prefix: string): string {
  return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
}
