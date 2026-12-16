import { get } from "../api/client";
import type { PipelineStatus } from "../api/types";
import { ago, fmtTime } from "../format";
import { useAsync } from "../hooks/useAsync";
import { StatusPill } from "./States";

/** Freshness and failure state of the pipeline, shown on every page. */
export function PipelineBanner() {
  const { data, error } = useAsync(() => get<PipelineStatus>("/api/v1/status"), []);
  if (error) {
    return (
      <div className="banner banner-critical" role="alert">
        <StatusPill kind="critical">API unavailable</StatusPill> {error}
      </div>
    );
  }
  if (!data) return null;
  const asOf = data.data_as_of ? `Data through ${fmtTime(data.data_as_of, "UTC")} UTC` : "";
  const loaded = data.last_success?.finished_at ? `last successful load ${ago(data.last_success.finished_at)}` : "";
  if (data.state === "empty") {
    return (
      <div className="banner banner-warning" role="status">
        <StatusPill kind="warning">No data yet</StatusPill> The pipeline has not loaded any orders. Run{" "}
        <code>opsdash run</code> to generate and load the sample data.
      </div>
    );
  }
  if (data.state === "failed") {
    return (
      <div className="banner banner-critical" role="alert">
        <StatusPill kind="critical">Last pipeline run failed</StatusPill>{" "}
        {data.last_attempt?.source_file}: {data.last_attempt?.message}. Figures below are from the last successful load
        {loaded ? ` (${loaded})` : ""}.
      </div>
    );
  }
  if (data.state === "stale") {
    return (
      <div className="banner banner-warning" role="status">
        <StatusPill kind="warning">Stale data</StatusPill> No successful load in the last {data.stale_after_hours} hours ({loaded}). {asOf}.
      </div>
    );
  }
  return (
    <div className="banner banner-ok" role="status">
      <StatusPill kind="good">Up to date</StatusPill> {asOf}; {loaded}.
    </div>
  );
}
