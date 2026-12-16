import { get } from "../api/client";
import type { MetricDefinition } from "../api/types";
import { ErrorState, Loading } from "../components/States";
import { useAsync } from "../hooks/useAsync";

export default function Metrics() {
  const { data, error, reload } = useAsync(() => get<MetricDefinition[]>("/api/v1/metrics"), []);
  return (
    <>
      <h1>Metric dictionary</h1>
      <p className="muted">
        Every figure on the dashboard is defined here. Rates are the sum of the numerator divided by the sum of the
        denominator over the filtered orders - never an average of daily rates.
      </p>
      {error && <ErrorState message={error} onRetry={reload} />}
      {!data && !error && <Loading />}
      <div className="metric-list">
        {data?.map((m) => (
          <article key={m.metric_key} className="card metric" aria-labelledby={`m-${m.metric_key}`}>
            <h2 id={`m-${m.metric_key}`}>{m.label}</h2>
            <p>{m.meaning}</p>
            <dl className="kv">
              <div>
                <dt>Formula</dt>
                <dd className="mono">{m.formula}</dd>
              </div>
              {m.numerator && (
                <div>
                  <dt>Numerator</dt>
                  <dd>{m.numerator}</dd>
                </div>
              )}
              {m.denominator && (
                <div>
                  <dt>Denominator</dt>
                  <dd>{m.denominator}</dd>
                </div>
              )}
              <div>
                <dt>Unit / grain</dt>
                <dd>
                  {m.unit} · {m.grain}
                </dd>
              </div>
              <div>
                <dt>Date basis</dt>
                <dd>{m.date_basis}</dd>
              </div>
              <div>
                <dt>Filters</dt>
                <dd>{m.filters}</dd>
              </div>
              <div>
                <dt>Better when</dt>
                <dd>{m.higher_is_better === null ? "no preferred direction" : m.higher_is_better ? "higher" : "lower"}</dd>
              </div>
              <div>
                <dt>Owner</dt>
                <dd>{m.owner}</dd>
              </div>
              <div>
                <dt>Caveats</dt>
                <dd>{m.caveats}</dd>
              </div>
            </dl>
          </article>
        ))}
      </div>
    </>
  );
}
