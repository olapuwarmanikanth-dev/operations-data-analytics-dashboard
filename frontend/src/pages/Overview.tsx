import { useState } from "react";
import { Link } from "react-router-dom";
import { get, qs } from "../api/client";
import type { BreakdownRow, ExceptionCount, FunnelStep, KpiSummary, Metric, MetricKey, RowMetrics, TrendPoint } from "../api/types";
import { BarChart } from "../charts/BarChart";
import { ChartCard } from "../charts/ChartCard";
import { LineChart } from "../charts/LineChart";
import { FilterBar } from "../components/FilterBar";
import { Empty, ErrorState, Loading } from "../components/States";
import { direction, fmtBasis, fmtCount, fmtDate, fmtDelta, fmtMetric, metaFor, METRICS } from "../format";
import { useAsync } from "../hooks/useAsync";
import { type Dimension, filterQuery, useFilters } from "../hooks/useFilters";

const ROW_METRICS = METRICS.filter((m) => m.key !== "backlog");
const BREAKDOWNS: Dimension[] = ["region", "warehouse", "category", "channel"];
const GRAINS = ["day", "week", "month"] as const;

/** Metric by key from a trend point or breakdown row (backlog is a window-level snapshot, not per row). */
const pick = (row: RowMetrics, key: MetricKey): Metric => (row as unknown as Record<MetricKey, Metric>)[key];

function KpiTiles({ data }: { data: KpiSummary }) {
  return (
    <>
      <p className="window-note">
        <strong>
          {fmtDate(data.window.start)} – {fmtDate(data.window.end)}
        </strong>{" "}
        ({data.window.days} days, UTC) compared with the {data.prior_window.days} days before:{" "}
        {fmtDate(data.prior_window.start)} – {fmtDate(data.prior_window.end)}.
      </p>
      <ul className="tiles" aria-label="Key metrics">
        {METRICS.map((meta) => {
          const current = data.current[meta.key];
          const prior = data.prior[meta.key];
          const dir = direction(meta, current.value, prior.value);
          const delta = fmtDelta(meta, current.value, prior.value);
          return (
            <li key={meta.key} className="tile">
              <span className="tile-label">{meta.label}</span>
              <span className="tile-value">{fmtMetric(meta.kind, current.value)}</span>
              <span className="tile-basis muted small">
                {fmtBasis(meta, current) ?? (meta.key === "backlog" ? "open at end of window" : "orders placed")}
              </span>
              {meta.key === "avg_processing_hours" && (
                <span className="muted small">
                  median {fmtMetric("hours", data.processing_hours.median)} · p90 {fmtMetric("hours", data.processing_hours.p90)}
                </span>
              )}
              {delta && (
                <span className={`delta delta-${dir}`}>
                  {dir === "better" ? "▲ " : dir === "worse" ? "▼ " : ""}
                  {delta}
                  <span className="sr-only"> versus prior period</span>
                  {(dir === "better" || dir === "worse") && <span className="delta-word"> {dir}</span>}
                </span>
              )}
            </li>
          );
        })}
      </ul>
    </>
  );
}

function MetricSelect({ value, onChange, label }: { value: MetricKey; onChange: (k: MetricKey) => void; label: string }) {
  return (
    <label className="field inline">
      <span>{label}</span>
      <select value={value} onChange={(e) => onChange(e.target.value as MetricKey)}>
        {ROW_METRICS.map((m) => (
          <option key={m.key} value={m.key}>
            {m.label}
          </option>
        ))}
      </select>
    </label>
  );
}

export default function Overview() {
  const { filters, update } = useFilters();
  const query = qs(filterQuery(filters));
  const [trendMetric, setTrendMetric] = useState<MetricKey>("on_time_rate");
  const [grain, setGrain] = useState<(typeof GRAINS)[number]>("day");
  const [by, setBy] = useState<Dimension>("region");
  const [barMetric, setBarMetric] = useState<MetricKey>("on_time_rate");

  const kpis = useAsync(() => get<KpiSummary>(`/api/v1/kpis${query}`), [query]);
  const trend = useAsync(
    () => get<{ points: TrendPoint[] }>(`/api/v1/trends${query}${query ? "&" : "?"}grain=${grain}`),
    [query, grain],
  );
  const breakdown = useAsync(
    () => get<{ rows: BreakdownRow[] }>(`/api/v1/breakdown${query}${query ? "&" : "?"}by=${by}`),
    [query, by],
  );
  const funnel = useAsync(() => get<FunnelStep[]>(`/api/v1/funnel${query}`), [query]);
  const exceptions = useAsync(() => get<ExceptionCount[]>(`/api/v1/exceptions${query}`), [query]);

  const trendMeta = metaFor(trendMetric);
  const barMeta = metaFor(barMetric);
  const noOrders = kpis.data?.current.order_volume.value === 0;

  return (
    <>
      <h1>Overview</h1>
      <FilterBar />
      {kpis.error && <ErrorState message={kpis.error} onRetry={kpis.reload} />}
      {!kpis.data && !kpis.error && <Loading label="Loading metrics…" />}
      {kpis.data && <KpiTiles data={kpis.data} />}
      {noOrders ? (
        <Empty title="No orders match these filters">Widen the date range or clear a filter.</Empty>
      ) : (
        <div className="grid-2">
          <ChartCard
            title={`${trendMeta.label} over time`}
            subtitle={
              `By ${grain} the order was placed (UTC). Hover or use arrow keys for values.` +
              (["completion_rate", "on_time_rate", "defect_rate"].includes(trendMetric)
                ? " The last few days rest on few delivered orders (many still in transit), so they swing widely."
                : "")
            }
            controls={
              <>
                <MetricSelect label="Metric" value={trendMetric} onChange={setTrendMetric} />
                <label className="field inline">
                  <span>Grain</span>
                  <select value={grain} onChange={(e) => setGrain(e.target.value as (typeof GRAINS)[number])}>
                    {GRAINS.map((g) => (
                      <option key={g}>{g}</option>
                    ))}
                  </select>
                </label>
              </>
            }
            table={
              <table>
                <thead>
                  <tr>
                    <th scope="col">Period start</th>
                    <th scope="col">{trendMeta.label}</th>
                    <th scope="col">Basis</th>
                  </tr>
                </thead>
                <tbody>
                  {(trend.data?.points ?? []).map((p) => (
                    <tr key={p.period}>
                      <td>{p.period}</td>
                      <td className="num">{fmtMetric(trendMeta.kind, pick(p, trendMetric).value)}</td>
                      <td className="num">{fmtBasis(trendMeta, pick(p, trendMetric)) ?? ""}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            }
          >
            {trend.error ? (
              <ErrorState message={trend.error} onRetry={trend.reload} />
            ) : !trend.data ? (
              <Loading />
            ) : (
              <LineChart
                ariaLabel={`${trendMeta.label} by ${grain}`}
                format={(v) => fmtMetric(trendMeta.kind, v)}
                points={trend.data.points.map((p) => {
                  const m = pick(p, trendMetric);
                  return { key: p.period, label: fmtDate(p.period).slice(0, 6), value: m.value, detail: fmtBasis(trendMeta, m) };
                })}
              />
            )}
          </ChartCard>

          <ChartCard
            title={`${barMeta.label} by ${by}`}
            subtitle="Click a bar to filter the whole page to it."
            controls={
              <>
                <MetricSelect label="Metric" value={barMetric} onChange={setBarMetric} />
                <label className="field inline">
                  <span>By</span>
                  <select value={by} onChange={(e) => setBy(e.target.value as Dimension)}>
                    {BREAKDOWNS.map((d) => (
                      <option key={d}>{d}</option>
                    ))}
                  </select>
                </label>
              </>
            }
            table={
              <table>
                <thead>
                  <tr>
                    <th scope="col">{by}</th>
                    <th scope="col">Orders</th>
                    <th scope="col">{barMeta.label}</th>
                    <th scope="col">Basis</th>
                  </tr>
                </thead>
                <tbody>
                  {(breakdown.data?.rows ?? []).map((r) => {
                    const m = pick(r, barMetric);
                    return (
                      <tr key={r.key}>
                        <td>{r.key}</td>
                        <td className="num">{fmtCount(r.order_volume.value)}</td>
                        <td className="num">{fmtMetric(barMeta.kind, m.value)}</td>
                        <td className="num">{fmtBasis(barMeta, m) ?? ""}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            }
          >
            {breakdown.error ? (
              <ErrorState message={breakdown.error} onRetry={breakdown.reload} />
            ) : !breakdown.data ? (
              <Loading />
            ) : (
              <BarChart
                ariaLabel={`${barMeta.label} by ${by}`}
                format={(v) => fmtMetric(barMeta.kind, v)}
                onSelect={(key) => update({ [by]: [key] })}
                selectLabel={(b) => `Filter to ${by} ${b.label}`}
                bars={breakdown.data.rows.map((r) => {
                  const m = pick(r, barMetric);
                  return { key: r.key, label: r.key, value: m.value, detail: fmtBasis(barMeta, m) };
                })}
              />
            )}
          </ChartCard>

          <ChartCard
            title="Fulfilment funnel"
            subtitle="Orders placed in the window that reached each step (by the data cut-off)."
            table={
              <table>
                <thead>
                  <tr>
                    <th scope="col">Step</th>
                    <th scope="col">Orders</th>
                    <th scope="col">Share of placed</th>
                  </tr>
                </thead>
                <tbody>
                  {(funnel.data ?? []).map((s) => (
                    <tr key={s.step}>
                      <td>{s.step}</td>
                      <td className="num">{fmtCount(s.orders)}</td>
                      <td className="num">{fmtMetric("percent", s.share_of_placed)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            }
          >
            {funnel.error ? (
              <ErrorState message={funnel.error} onRetry={funnel.reload} />
            ) : !funnel.data ? (
              <Loading />
            ) : (
              <BarChart
                ariaLabel="Fulfilment funnel"
                format={(v) => fmtCount(v)}
                bars={funnel.data.map((s) => ({
                  key: s.step,
                  label: s.step,
                  value: s.orders,
                  detail: `${fmtMetric("percent", s.share_of_placed)} of placed`,
                }))}
              />
            )}
          </ChartCard>

          <section className="card" aria-labelledby="exceptions-title">
            <header className="card-head">
              <div>
                <h2 id="exceptions-title">Exceptions</h2>
                <p className="muted small">Orders in the window that need attention. Open a list to see the rows.</p>
              </div>
            </header>
            {exceptions.error ? (
              <ErrorState message={exceptions.error} onRetry={exceptions.reload} />
            ) : !exceptions.data ? (
              <Loading />
            ) : (
              <ul className="exceptions">
                {exceptions.data.map((e) => (
                  <li key={e.kind}>
                    <span className="exc-count">{fmtCount(e.orders)}</span>
                    <span className="exc-label">{e.label}</span>
                    {e.orders > 0 && (
                      <Link to={`/orders${query}${query ? "&" : "?"}exception=${e.kind}`} aria-label={`View ${e.orders} orders: ${e.label}`}>
                        View orders
                      </Link>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>
      )}
    </>
  );
}
