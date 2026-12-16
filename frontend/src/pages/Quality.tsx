import { useState } from "react";
import { get, qs } from "../api/client";
import type { Page, QualitySummary, RowIssue } from "../api/types";
import { Empty, ErrorState, Loading, StatusPill } from "../components/States";
import { fmtCount, fmtTime } from "../format";
import { useAsync } from "../hooks/useAsync";

const pct = (v: number | null) => (v === null ? "n/a" : `${(v * 100).toFixed(2)}%`);

function SourceRow({ runId, row, onClose }: { runId: number; row: number; onClose: () => void }) {
  const source = useAsync(() => get<Record<string, string | number>>(`/api/v1/quality/source-row${qs({ run_id: runId, row })}`), [runId, row]);
  return (
    <section className="card source-row" aria-label={`Source row ${row}`}>
      <header className="card-head">
        <h3>Raw source row (exactly as received)</h3>
        <button type="button" className="btn btn-ghost" onClick={onClose}>
          Close
        </button>
      </header>
      {source.error && <ErrorState message={source.error} />}
      {!source.data && !source.error && <Loading />}
      {source.data && (
        <dl className="kv">
          {Object.entries(source.data).map(([k, v]) => (
            <div key={k}>
              <dt>{k}</dt>
              <dd className="mono">{v === "" ? <span className="muted">(empty)</span> : String(v)}</dd>
            </div>
          ))}
        </dl>
      )}
    </section>
  );
}

export default function Quality() {
  const summary = useAsync(() => get<QualitySummary>("/api/v1/quality"), []);
  const [rule, setRule] = useState<string>("");
  const [page, setPage] = useState(1);
  const [open, setOpen] = useState<{ runId: number; row: number } | null>(null);
  const issues = useAsync(() => get<Page<RowIssue>>(`/api/v1/quality/issues${qs({ rule, page, page_size: 25 })}`), [rule, page]);

  if (summary.error) return <ErrorState message={summary.error} onRetry={summary.reload} />;
  if (!summary.data) return <Loading label="Loading data quality…" />;
  const { checks, by_rule, runs } = summary.data;
  const pages = Math.max(1, Math.ceil((issues.data?.total ?? 0) / 25));

  return (
    <>
      <h1>Data quality</h1>
      <p className="muted">
        Rejected rows never reach the dashboard figures but stay in the raw layer; warnings are kept and flagged. Every
        issue points to its source file and row.
      </p>
      {checks.length === 0 ? (
        <Empty title="No quality results yet">Run the pipeline to produce them.</Empty>
      ) : (
        <section className="card" aria-labelledby="checks-title">
          <h2 id="checks-title">Checks</h2>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th scope="col">Dimension</th>
                  <th scope="col">Check</th>
                  <th scope="col" className="num">
                    Failed / checked
                  </th>
                  <th scope="col" className="num">
                    Ratio
                  </th>
                  <th scope="col" className="num">
                    Allowed
                  </th>
                  <th scope="col">Result</th>
                </tr>
              </thead>
              <tbody>
                {checks.map((c) => (
                  <tr key={`${c.dimension}-${c.check_name}`}>
                    <td>{c.dimension}</td>
                    <td>
                      {c.check_name}
                      {c.detail && <div className="muted small">{c.detail}</div>}
                    </td>
                    <td className="num">
                      {fmtCount(c.failed_rows)} / {fmtCount(c.checked_rows)}
                    </td>
                    <td className="num">{pct(c.failure_ratio)}</td>
                    <td className="num">{pct(Number(c.threshold))}</td>
                    <td>{c.passed ? <StatusPill kind="good">Pass</StatusPill> : <StatusPill kind="critical">Fail</StatusPill>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      <div className="grid-rules">
        <section className="card" aria-labelledby="rules-title">
          <h2 id="rules-title">Issues by rule</h2>
          <p className="muted small">Current source files. Choose a rule to list its rows.</p>
          <ul className="rules">
            <li>
              <button type="button" className={rule === "" ? "linkish active" : "linkish"} aria-pressed={rule === ""} onClick={() => { setRule(""); setPage(1); }}>
                All issues
              </button>
            </li>
            {by_rule.map((r) => (
              <li key={`${r.severity}-${r.rule}`}>
                <button
                  type="button"
                  className={rule === r.rule ? "linkish active" : "linkish"}
                  aria-pressed={rule === r.rule}
                  onClick={() => {
                    setRule(r.rule);
                    setPage(1);
                  }}
                >
                  {r.rule}
                </button>{" "}
                <span className="muted small">
                  {r.dimension} · {r.severity === "warning" ? "kept (warning)" : "rejected"} · {fmtCount(r.rows)} rows
                </span>
              </li>
            ))}
          </ul>
        </section>

        <section className="card" aria-labelledby="issues-title">
          <h2 id="issues-title">{rule ? `Rows broken by ${rule}` : "All row issues"}</h2>
          {issues.error && <ErrorState message={issues.error} onRetry={issues.reload} />}
          {!issues.data && !issues.error && <Loading />}
          {issues.data && issues.data.total === 0 && <Empty title="No issues">Nothing was rejected or flagged.</Empty>}
          {issues.data && issues.data.total > 0 && (
            <>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th scope="col">Source</th>
                      <th scope="col">Order</th>
                      <th scope="col">Problem</th>
                      <th scope="col">
                        <span className="sr-only">Actions</span>
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {issues.data.items.map((i) => (
                      <tr key={i.issue_id}>
                        <td className="mono small">
                          {i.source_file}:{i.source_row}
                        </td>
                        <td className="mono">{i.order_id ?? <span className="muted">(none)</span>}</td>
                        <td>
                          {i.severity === "warning" ? <StatusPill kind="warning">Kept</StatusPill> : <StatusPill kind="critical">Rejected</StatusPill>}{" "}
                          {i.detail}
                        </td>
                        <td>
                          <button
                            type="button"
                            className="btn btn-ghost"
                            aria-label={`Source row ${i.source_row} of ${i.source_file}`}
                            onClick={() => setOpen({ runId: i.run_id, row: i.source_row })}
                          >
                            Source row
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <nav className="pager" aria-label="Issue pages">
                <button type="button" className="btn" disabled={page <= 1} onClick={() => setPage(page - 1)}>
                  Previous
                </button>
                <span>
                  Page {page} of {pages} ({fmtCount(issues.data.total)} issues)
                </span>
                <button type="button" className="btn" disabled={page >= pages} onClick={() => setPage(page + 1)}>
                  Next
                </button>
              </nav>
            </>
          )}
        </section>
      </div>
      {open && <SourceRow runId={open.runId} row={open.row} onClose={() => setOpen(null)} />}

      <section className="card" aria-labelledby="runs-title">
        <h2 id="runs-title">Pipeline runs</h2>
        <p className="muted small">Times in UTC. A file whose content was already loaded is recorded as skipped.</p>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th scope="col">Run</th>
                <th scope="col">File</th>
                <th scope="col">Status</th>
                <th scope="col">Started (UTC)</th>
                <th scope="col" className="num">
                  Read
                </th>
                <th scope="col" className="num">
                  Loaded
                </th>
                <th scope="col" className="num">
                  Rejected
                </th>
                <th scope="col" className="num">
                  Warnings
                </th>
                <th scope="col">Message</th>
              </tr>
            </thead>
            <tbody>
              {runs.map((r) => (
                <tr key={r.run_id}>
                  <td>{r.run_id}</td>
                  <td className="mono small">{r.source_file}</td>
                  <td>
                    {r.status === "succeeded" ? (
                      <StatusPill kind="good">succeeded</StatusPill>
                    ) : r.status === "failed" ? (
                      <StatusPill kind="critical">failed</StatusPill>
                    ) : (
                      <span className="muted">{r.status}</span>
                    )}
                  </td>
                  <td>{fmtTime(r.started_at, "UTC")}</td>
                  <td className="num">{fmtCount(r.rows_read)}</td>
                  <td className="num">{fmtCount(r.rows_loaded)}</td>
                  <td className="num">{fmtCount(r.rows_rejected)}</td>
                  <td className="num">{fmtCount(r.rows_warned)}</td>
                  <td className="small">{r.message}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </>
  );
}
