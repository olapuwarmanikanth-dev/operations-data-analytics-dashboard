import { csvUrl, get, qs } from "../api/client";
import type { OrderRecord, Page } from "../api/types";
import { FilterBar } from "../components/FilterBar";
import { Empty, ErrorState, Loading } from "../components/States";
import { fmtCount, fmtMetric, fmtTime, TIMEZONES, zoneLabel } from "../format";
import { useAsync } from "../hooks/useAsync";
import { filterQuery, useFilters } from "../hooks/useFilters";

const EXCEPTIONS = [
  { value: "", label: "All orders" },
  { value: "late", label: "Delivered late" },
  { value: "stuck", label: "Stuck (not shipped 48 h+)" },
  { value: "defect", label: "Defect returns" },
  { value: "reshipped", label: "Re-shipped" },
  { value: "outlier", label: "Outliers" },
];
const SORTS = [
  { value: "placed_at", label: "Placed time" },
  { value: "order_value", label: "Order value" },
  { value: "processing_hours", label: "Processing time" },
  { value: "order_id", label: "Order id" },
];
const PAGE_SIZE = 50;
const money = new Intl.NumberFormat("en", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

function flags(r: OrderRecord): string[] {
  const out: string[] = [];
  if (r.status === "delivered" || r.status === "returned") out.push(r.is_on_time ? "on time" : "late");
  if (r.is_defect) out.push(`defect: ${r.return_reason}`);
  if (r.is_reshipped) out.push("re-shipped");
  if (r.is_outlier) out.push("outlier");
  return out;
}

export default function Orders() {
  const { filters, params, setParams } = useFilters();
  const exception = params.get("exception") ?? "";
  const sort = params.get("sort") ?? "placed_at";
  const desc = params.get("desc") !== "false";
  const tz = params.get("tz") ?? "UTC";
  const page = Math.max(1, Number(params.get("page") ?? "1") || 1);

  const base = { ...filterQuery(filters), exception, sort, desc: desc ? null : "false" };
  const query = qs({ ...base, page, page_size: PAGE_SIZE });
  const exportQuery = qs(base);
  const records = useAsync(() => get<Page<OrderRecord>>(`/api/v1/records${query}`), [query]);

  const set = (key: string, value: string | null) =>
    setParams((prev) => {
      const next = new URLSearchParams(prev);
      if (value) next.set(key, value);
      else next.delete(key);
      if (key !== "page" && key !== "tz") next.delete("page");
      return next;
    });

  const total = records.data?.total ?? 0;
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const zone = zoneLabel(tz);

  return (
    <>
      <h1>Orders</h1>
      <FilterBar />
      <div className="toolbar">
        <label className="field inline">
          <span>Show</span>
          <select value={exception} onChange={(e) => set("exception", e.target.value || null)}>
            {EXCEPTIONS.map((x) => (
              <option key={x.value} value={x.value}>
                {x.label}
              </option>
            ))}
          </select>
        </label>
        <label className="field inline">
          <span>Sort by</span>
          <select value={sort} onChange={(e) => set("sort", e.target.value)}>
            {SORTS.map((x) => (
              <option key={x.value} value={x.value}>
                {x.label}
              </option>
            ))}
          </select>
        </label>
        <label className="field inline">
          <span>Order</span>
          <select value={desc ? "desc" : "asc"} onChange={(e) => set("desc", e.target.value === "asc" ? "false" : null)}>
            <option value="desc">Descending</option>
            <option value="asc">Ascending</option>
          </select>
        </label>
        <label className="field inline">
          <span>Show times in</span>
          <select value={tz} onChange={(e) => set("tz", e.target.value === "UTC" ? null : e.target.value)}>
            {TIMEZONES.map((t) => (
              <option key={t.value} value={t.value}>
                {t.label}
              </option>
            ))}
          </select>
        </label>
        <a className="btn" href={csvUrl(exportQuery)} download>
          Export CSV ({fmtCount(total)} rows, UTC)
        </a>
      </div>

      {records.error && <ErrorState message={records.error} onRetry={records.reload} />}
      {!records.data && !records.error && <Loading label="Loading orders…" />}
      {records.data && records.data.total === 0 && (
        <Empty title="No orders match">Change the filters or pick a different list.</Empty>
      )}
      {records.data && records.data.total > 0 && (
        <section className="card" aria-label="Orders">
          <p className="muted small">
            {fmtCount(total)} orders · page {page} of {pages} · times shown in <strong>{zone}</strong> (stored in UTC) ·
            dates are placed dates in UTC
          </p>
          <div className="table-wrap" tabIndex={0} aria-label="Orders table">
            <table className="orders">
              <thead>
                <tr>
                  <th scope="col">Order</th>
                  <th scope="col">Placed ({zone})</th>
                  <th scope="col">Region / warehouse</th>
                  <th scope="col">Category</th>
                  <th scope="col">Channel</th>
                  <th scope="col">Status</th>
                  <th scope="col" className="num">
                    Value
                  </th>
                  <th scope="col">Promised</th>
                  <th scope="col">Delivered ({zone})</th>
                  <th scope="col" className="num">
                    Processing
                  </th>
                  <th scope="col">Flags</th>
                  <th scope="col">Delivery note</th>
                  <th scope="col">Source row</th>
                </tr>
              </thead>
              <tbody>
                {records.data.items.map((r) => (
                  <tr key={r.order_id}>
                    <th scope="row" className="mono">
                      {r.order_id}
                    </th>
                    <td>{fmtTime(r.placed_at, tz)}</td>
                    <td>
                      {r.region} / {r.warehouse}
                    </td>
                    <td>{r.category}</td>
                    <td>{r.channel}</td>
                    <td>{r.status}</td>
                    <td className="num">{money.format(r.order_value)}</td>
                    <td>{r.promised_date}</td>
                    <td>{fmtTime(r.delivered_at, tz)}</td>
                    <td className="num">{r.processing_hours === null ? "–" : fmtMetric("hours", r.processing_hours)}</td>
                    <td>{flags(r).join(", ")}</td>
                    <td>{r.delivery_note}</td>
                    <td className="mono small">
                      {r.source_file}:{r.source_row}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <nav className="pager" aria-label="Pages">
            <button type="button" className="btn" disabled={page <= 1} onClick={() => set("page", String(page - 1))}>
              Previous
            </button>
            <span>
              Page {page} of {pages}
            </span>
            <button type="button" className="btn" disabled={page >= pages} onClick={() => set("page", String(page + 1))}>
              Next
            </button>
          </nav>
        </section>
      )}
    </>
  );
}
