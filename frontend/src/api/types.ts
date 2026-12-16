export interface Metric {
  value: number | null;
  numerator: number | null;
  denominator: number | null;
}

export type MetricKey =
  | "order_volume"
  | "cancellation_rate"
  | "completion_rate"
  | "on_time_rate"
  | "avg_processing_hours"
  | "backlog"
  | "defect_rate"
  | "rework_rate";

export type MetricSet = Record<MetricKey, Metric>;
export type RowMetrics = Omit<MetricSet, "backlog">;

export interface Window {
  start: string;
  end: string;
  days: number;
}

export interface KpiSummary {
  window: Window;
  prior_window: Window;
  current: MetricSet;
  prior: MetricSet;
  processing_hours: { median: number | null; p90: number | null };
}

export interface TrendPoint extends RowMetrics {
  period: string;
}

export interface BreakdownRow extends RowMetrics {
  key: string;
}

export interface FunnelStep {
  step: string;
  orders: number;
  share_of_placed: number;
}

export interface ExceptionCount {
  kind: string;
  label: string;
  orders: number;
}

export interface OrderRecord {
  order_id: string;
  placed_at: string;
  placed_date: string;
  region: string;
  warehouse: string;
  category: string;
  channel: string;
  status: string;
  quantity: number;
  order_value: number;
  promised_date: string;
  picked_at: string | null;
  packed_at: string | null;
  shipped_at: string | null;
  delivered_at: string | null;
  cancelled_at: string | null;
  return_reason: string | null;
  processing_hours: number | null;
  is_on_time: number;
  is_defect: number;
  is_reshipped: number;
  is_outlier: boolean;
  customer_id: string;
  source_file: string;
  source_row: number;
  delivery_note: string | null;
}

export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export interface Options {
  region: string[];
  warehouse: string[];
  category: string[];
  channel: string[];
  status: string[];
  date_min: string | null;
  date_max: string | null;
}

export interface Run {
  run_id: number;
  source_file: string;
  status: "running" | "succeeded" | "failed" | "skipped";
  started_at: string;
  finished_at: string | null;
  rows_read?: number;
  rows_loaded?: number;
  rows_rejected?: number;
  rows_warned?: number;
  message: string | null;
}

export interface PipelineStatus {
  state: "ok" | "stale" | "failed" | "empty";
  last_success: Run | null;
  last_attempt: Run | null;
  stale: boolean;
  stale_after_hours: number;
  data_as_of: string | null;
  fact_rows: number;
  checked_at: string;
}

export interface QualityCheck {
  dimension: string;
  check_name: string;
  scope: string;
  checked_rows: number;
  failed_rows: number;
  threshold: string | number;
  passed: boolean;
  detail: string | null;
  failure_ratio: number | null;
}

export interface RuleCount {
  severity: "rejected" | "warning";
  dimension: string;
  rule: string;
  issues: number;
  rows: number;
}

export interface QualitySummary {
  checks: QualityCheck[];
  by_rule: RuleCount[];
  runs: Run[];
  status: PipelineStatus;
}

export interface RowIssue {
  issue_id: number;
  run_id: number;
  source_file: string;
  source_row: number;
  order_id: string | null;
  severity: "rejected" | "warning";
  rule: string;
  dimension: string;
  field: string | null;
  detail: string;
}

export interface MetricDefinition {
  metric_key: MetricKey;
  label: string;
  meaning: string;
  formula: string;
  numerator: string | null;
  denominator: string | null;
  unit: string;
  grain: string;
  date_basis: string;
  filters: string;
  owner: string;
  caveats: string;
  higher_is_better: boolean | null;
}
