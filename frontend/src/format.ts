import type { Metric, MetricKey } from "./api/types";

export interface MetricMeta {
  key: MetricKey;
  label: string;
  kind: "count" | "percent" | "hours";
  higherIsBetter: boolean | null;
}

/** Display order and formatting. Definitions live in the API's metric dictionary (Metrics page). */
export const METRICS: MetricMeta[] = [
  { key: "order_volume", label: "Order volume", kind: "count", higherIsBetter: null },
  { key: "completion_rate", label: "Completion rate", kind: "percent", higherIsBetter: true },
  { key: "on_time_rate", label: "On-time delivery rate", kind: "percent", higherIsBetter: true },
  { key: "avg_processing_hours", label: "Average processing time", kind: "hours", higherIsBetter: false },
  { key: "backlog", label: "Backlog at end of window", kind: "count", higherIsBetter: false },
  { key: "cancellation_rate", label: "Cancellation rate", kind: "percent", higherIsBetter: false },
  { key: "defect_rate", label: "Defect rate", kind: "percent", higherIsBetter: false },
  { key: "rework_rate", label: "Rework rate", kind: "percent", higherIsBetter: false },
];

export const metaFor = (key: MetricKey): MetricMeta => METRICS.find((m) => m.key === key)!;

const count = new Intl.NumberFormat("en", { maximumFractionDigits: 0 });
const one = new Intl.NumberFormat("en", { maximumFractionDigits: 1, minimumFractionDigits: 1 });

export const fmtCount = (n: number | null | undefined) => (n === null || n === undefined ? "–" : count.format(n));

export function fmtMetric(kind: MetricMeta["kind"], value: number | null): string {
  if (value === null || Number.isNaN(value)) return "n/a";
  if (kind === "percent") return `${one.format(value * 100)}%`;
  if (kind === "hours") return `${one.format(value)} h`;
  return count.format(value);
}

/** "312 of 400" or "1,234 h over 98 shipped orders" - the numbers behind a ratio. */
export function fmtBasis(meta: MetricMeta, m: Metric): string | null {
  if (m.numerator === null || m.denominator === null) return null;
  if (meta.kind === "hours") return `${count.format(m.numerator)} h ÷ ${count.format(m.denominator)} shipped`;
  return `${count.format(m.numerator)} of ${count.format(m.denominator)}`;
}

/** Change vs prior period: percentage points for rates, hours for time, % for counts. */
/** Smallest change that survives display rounding (0.1 pp, 0.1 h, 1 order). */
function displayStep(meta: MetricMeta): number {
  return meta.kind === "percent" ? 0.0005 : meta.kind === "hours" ? 0.05 : 0.5;
}

export function fmtDelta(meta: MetricMeta, current: number | null, prior: number | null): string | null {
  if (current === null || prior === null) return null;
  const raw = current - prior;
  const d = Math.abs(raw) < displayStep(meta) ? 0 : raw;
  const sign = d > 0 ? "+" : d < 0 ? "−" : "±";
  const abs = Math.abs(d);
  if (meta.kind === "percent") return `${sign}${one.format(abs * 100)} pp`;
  if (meta.kind === "hours") return `${sign}${one.format(abs)} h`;
  return prior ? `${sign}${count.format(abs)} (${sign}${one.format((abs / prior) * 100)}%)` : `${sign}${count.format(abs)}`;
}

/** better / worse / same / neutral (for metrics without a preferred direction). */
export function direction(meta: MetricMeta, current: number | null, prior: number | null) {
  if (current === null || prior === null || meta.higherIsBetter === null) return "neutral" as const;
  if (Math.abs(current - prior) < displayStep(meta)) return "same" as const;
  return current > prior === meta.higherIsBetter ? ("better" as const) : ("worse" as const);
}

export const TIMEZONES = [
  { value: "UTC", label: "UTC" },
  { value: "local", label: "My time zone" },
  { value: "Asia/Kolkata", label: "Asia/Kolkata (UTC+5:30)" },
  { value: "Europe/London", label: "Europe/London" },
  { value: "America/New_York", label: "America/New_York" },
];

export function resolveZone(tz: string): string {
  return tz === "local" ? Intl.DateTimeFormat().resolvedOptions().timeZone : tz;
}

/** Timestamps arrive in UTC; display them in the chosen zone, always with the zone shown. */
export function fmtTime(iso: string | null, tz: string): string {
  if (!iso) return "–";
  const zone = resolveZone(tz);
  return new Intl.DateTimeFormat("en-GB", {
    timeZone: zone,
    year: "numeric",
    month: "short",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(new Date(iso));
}

export function zoneLabel(tz: string): string {
  return tz === "local" ? resolveZone(tz) : tz;
}

export function fmtDate(iso: string): string {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d)).toLocaleDateString("en-GB", { day: "2-digit", month: "short", year: "numeric", timeZone: "UTC" });
}

export function ago(iso: string, now = Date.now()): string {
  const minutes = Math.round((now - new Date(iso).getTime()) / 60000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 48) return `${hours} h ago`;
  return `${Math.round(hours / 24)} days ago`;
}
