import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import App from "../App";
import { LineChart } from "../charts/LineChart";
import { direction, fmtDelta, fmtTime, metaFor } from "../format";

const m = (value: number | null, numerator: number | null = null, denominator: number | null = null) => ({ value, numerator, denominator });
const rowMetrics = (orders: number, onTime: number, delivered: number) => ({
  order_volume: m(orders),
  cancellation_rate: m(0.04, 4, 100),
  completion_rate: m(0.9, 90, 100),
  on_time_rate: m(onTime / delivered, onTime, delivered),
  avg_processing_hours: m(18, 1800, 100),
  defect_rate: m(0.03, 3, 100),
  rework_rate: m(0.02, 2, 100),
});

const KPIS = {
  window: { start: "2026-11-01", end: "2026-11-30", days: 30 },
  prior_window: { start: "2026-10-02", end: "2026-10-31", days: 30 },
  current: { ...rowMetrics(6792, 4600, 5889), backlog: m(350), avg_processing_hours: m(18.1, 114294, 6306) },
  prior: { ...rowMetrics(6671, 4532, 6371), backlog: m(309), avg_processing_hours: m(19.9, 126910, 6371) },
  processing_hours: { median: 17.9, p90: 26.4 },
};

const STATUS_OK = {
  state: "ok",
  last_success: { run_id: 6, source_file: "orders_2026-11.csv", started_at: new Date().toISOString(), finished_at: new Date().toISOString(), status: "succeeded", message: null },
  last_attempt: null,
  stale: false,
  stale_after_hours: 24,
  data_as_of: "2026-11-30T23:59:00Z",
  fact_rows: 37366,
  checked_at: new Date().toISOString(),
};

const ORDER = {
  order_id: "ORD-0000042", placed_at: "2026-11-30T20:00:00Z", placed_date: "2026-11-30", region: "East", warehouse: "WH-E2",
  category: "Home", channel: "Web", status: "delivered", quantity: 1, order_value: 73.5, promised_date: "2026-12-03",
  picked_at: null, packed_at: null, shipped_at: "2026-12-01T08:00:00Z", delivered_at: "2026-12-04T09:00:00Z",
  cancelled_at: null, return_reason: null, processing_hours: 12, is_on_time: 0, is_defect: 0, is_reshipped: 0,
  is_outlier: false, customer_id: "CUST-00001", source_file: "orders_2026-11.csv", source_row: 7, delivery_note: "=HYPERLINK(\"x\")",
};

type Routes = Record<string, unknown | ((url: URL) => unknown)>;

function mockApi(overrides: Routes = {}) {
  const routes: Routes = {
    "/api/v1/status": STATUS_OK,
    "/api/v1/options": { region: ["East", "North"], warehouse: ["WH-E2"], category: ["Home"], channel: ["Web"], status: ["delivered"], date_min: "2026-06-01", date_max: "2026-11-30" },
    "/api/v1/kpis": KPIS,
    "/api/v1/trends": { grain: "day", points: [{ period: "2026-11-29", ...rowMetrics(200, 150, 190) }, { period: "2026-11-30", ...rowMetrics(210, 160, 180) }] },
    "/api/v1/breakdown": { by: "region", rows: [{ key: "East", ...rowMetrics(1486, 1000, 1200) }, { key: "North", ...rowMetrics(1640, 1300, 1500) }] },
    "/api/v1/funnel": [{ step: "Placed", orders: 100, share_of_placed: 1 }, { step: "Delivered", orders: 90, share_of_placed: 0.9 }],
    "/api/v1/exceptions": [{ kind: "late", label: "Delivered after the promised date", orders: 12 }, { kind: "stuck", label: "Stuck", orders: 0 }],
    "/api/v1/records": { items: [ORDER], total: 1, page: 1, page_size: 50 },
    "/api/v1/metrics": [{ metric_key: "on_time_rate", label: "On-time delivery rate", meaning: "Share delivered on time.", formula: "SUM(is_on_time) / SUM(is_delivered)", numerator: "on time", denominator: "delivered", unit: "percent", grain: "order", date_basis: "placed_date (UTC)", filters: "date range", owner: "Ops", caveats: "Only delivered orders.", higher_is_better: true }],
    "/api/v1/quality": {
      checks: [
        { dimension: "completeness", check_name: "source rows rejected for completeness", scope: "raw", checked_rows: 1000, failed_rows: 6, threshold: "0.01", passed: true, detail: null, failure_ratio: 0.006 },
        { dimension: "freshness", check_name: "last successful load within the freshness window", scope: "runs", checked_rows: 1, failed_rows: 1, threshold: "0", passed: false, detail: "evaluated now", failure_ratio: 1 },
      ],
      by_rule: [{ severity: "rejected", dimension: "validity", rule: "unknown_region", issues: 2, rows: 2 }],
      runs: [{ run_id: 1, source_file: "orders_2026-11.csv", status: "succeeded", started_at: "2026-12-16T10:00:00Z", finished_at: "2026-12-16T10:00:05Z", rows_read: 10, rows_loaded: 8, rows_rejected: 2, rows_warned: 0, message: null }],
      status: STATUS_OK,
    },
    "/api/v1/quality/issues": (url: URL) => ({
      items: [{ issue_id: 1, run_id: 1, source_file: "orders_2026-11.csv", source_row: 11, order_id: "T-010", severity: "rejected", rule: url.searchParams.get("rule") || "unknown_region", dimension: "validity", field: "region", detail: "region 'Atlantis' is not a known region" }],
      total: 1, page: 1, page_size: 25,
    }),
    "/api/v1/quality/source-row": { run_id: 1, source_file: "orders_2026-11.csv", source_row: 11, order_id: "T-010", region: "Atlantis", delivery_note: "" },
    ...overrides,
  };
  const calls: URL[] = [];
  const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
    const url = new URL(String(input), "http://localhost");
    calls.push(url);
    const route = routes[url.pathname];
    if (route === undefined) return new Response(JSON.stringify({ detail: "not mocked" }), { status: 404 });
    if (route instanceof Response) return route.clone();
    const body = typeof route === "function" ? (route as (u: URL) => unknown)(url) : route;
    if (body instanceof Response) return body;
    return new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
  });
  vi.stubGlobal("fetch", fetchMock);
  return calls;
}

function Where() {
  const location = useLocation();
  return <output data-testid="location">{location.pathname + location.search}</output>;
}

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="*" element={<><App /><Where /></>} />
      </Routes>
    </MemoryRouter>,
  );
}

describe("format helpers", () => {
  it("formats deltas and judges direction by the metric's preferred direction", () => {
    const onTime = metaFor("on_time_rate");
    expect(fmtDelta(onTime, 0.781, 0.711)).toBe("+7.0 pp");
    expect(direction(onTime, 0.781, 0.711)).toBe("better");
    const hours = metaFor("avg_processing_hours");
    expect(fmtDelta(hours, 18.1, 19.9)).toBe("−1.8 h");
    expect(direction(hours, 18.1, 19.9)).toBe("better");
    expect(direction(metaFor("backlog"), 350, 309)).toBe("worse");
    expect(direction(metaFor("order_volume"), 2, 1)).toBe("neutral");
    expect(fmtDelta(metaFor("order_volume"), 6792, 6671)).toBe("+121 (+1.8%)");
    // a change that rounds to zero is neither better nor worse
    expect(fmtDelta(metaFor("defect_rate"), 0.0314, 0.0317)).toBe("±0.0 pp");
    expect(direction(metaFor("defect_rate"), 0.0314, 0.0317)).toBe("same");
  });

  it("shows UTC timestamps in the chosen time zone", () => {
    expect(fmtTime("2026-11-30T20:00:00Z", "UTC")).toContain("20:00");
    expect(fmtTime("2026-11-30T20:00:00Z", "Asia/Kolkata")).toMatch(/01 Dec 2026.*01:30/);
    expect(fmtTime(null, "UTC")).toBe("–");
  });
});

describe("Overview", () => {
  it("shows KPI tiles with the numbers behind each rate and the change vs the prior window", async () => {
    mockApi();
    renderAt("/");
    const tiles = await screen.findByRole("list", { name: "Key metrics" });
    const onTime = within(tiles).getByText("On-time delivery rate").closest("li")!;
    expect(onTime).toHaveTextContent("78.1%");
    expect(onTime).toHaveTextContent("4,600 of 5,889");
    expect(onTime).toHaveTextContent("+7.0 pp");
    expect(onTime).toHaveTextContent("better");
    const backlog = within(tiles).getByText("Backlog at end of window").closest("li")!;
    expect(backlog).toHaveTextContent("worse");
    expect(screen.getByText(/compared with the 30 days before/)).toBeInTheDocument();
    expect(screen.getByText(/Up to date/)).toBeInTheDocument();
  });

  it("clicking a breakdown bar filters the whole page", async () => {
    const calls = mockApi();
    renderAt("/");
    const bar = await screen.findByRole("button", { name: "Filter to region East" });
    await userEvent.click(bar);
    await waitFor(() => expect(screen.getByTestId("location")).toHaveTextContent("region=East"));
    await waitFor(() => expect(calls.some((u) => u.pathname === "/api/v1/kpis" && u.searchParams.get("region") === "East")).toBe(true));
  });

  it("every chart has a table view", async () => {
    mockApi();
    renderAt("/");
    const card = await screen.findByRole("region", { name: "Fulfilment funnel" });
    await userEvent.click(within(card).getByRole("button", { name: "Table" }));
    const table = within(card).getByRole("table");
    expect(table).toHaveTextContent("Delivered");
    expect(table).toHaveTextContent("90.0%");
  });

  it("links exceptions to the matching orders", async () => {
    mockApi();
    renderAt("/?start=2026-11-01&end=2026-11-30");
    const link = await screen.findByRole("link", { name: /View 12 orders/ });
    expect(link).toHaveAttribute("href", "/orders?start=2026-11-01&end=2026-11-30&exception=late");
    expect(screen.queryByRole("link", { name: /View 0 orders/ })).toBeNull();
  });

  it("shows an empty state when nothing matches", async () => {
    mockApi({ "/api/v1/kpis": { ...KPIS, current: { ...KPIS.current, order_volume: m(0) } } });
    renderAt("/");
    expect(await screen.findByText("No orders match these filters")).toBeInTheDocument();
  });

  it("shows an error with retry when the API fails", async () => {
    mockApi({ "/api/v1/kpis": new Response(JSON.stringify({ detail: "start must be on or before end" }), { status: 422 }) });
    renderAt("/");
    expect(await screen.findByText("start must be on or before end")).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "Try again" }).length).toBeGreaterThan(0);
  });
});

describe("pipeline banner", () => {
  it.each([
    [{ ...STATUS_OK, state: "failed", last_attempt: { run_id: 9, source_file: "orders_bad.csv", status: "failed", started_at: "", finished_at: "", message: "ValueError: missing columns" } }, /Last pipeline run failed.*orders_bad.csv: ValueError: missing columns/],
    [{ ...STATUS_OK, state: "stale", stale: true }, /Stale data/],
    [{ ...STATUS_OK, state: "empty", last_success: null, data_as_of: null }, /No data yet/],
  ])("shows the %#th non-ok state", async (status, text) => {
    mockApi({ "/api/v1/status": status });
    const { container } = renderAt("/metrics");
    await waitFor(() => expect(container.querySelector(".banner")?.textContent ?? "").toMatch(text));
  });
});

describe("Orders", () => {
  it("lists orders with their source row and exports exactly the current filter", async () => {
    mockApi();
    renderAt("/orders?region=East&exception=late");
    const row = await screen.findByRole("row", { name: /ORD-0000042/ });
    expect(row).toHaveTextContent("orders_2026-11.csv:7");
    expect(row).toHaveTextContent("late");
    const link = screen.getByRole("link", { name: /Export CSV/ });
    expect(link.getAttribute("href")).toBe("/api/v1/records.csv?region=East&exception=late&sort=placed_at");
  });

  it("switches displayed times between time zones", async () => {
    mockApi();
    renderAt("/orders");
    const row = await screen.findByRole("row", { name: /ORD-0000042/ });
    expect(row).toHaveTextContent("30 Nov 2026, 20:00");
    fireEvent.change(screen.getByLabelText("Show times in"), { target: { value: "Asia/Kolkata" } });
    await waitFor(() => expect(screen.getByRole("row", { name: /ORD-0000042/ })).toHaveTextContent("01 Dec 2026, 01:30"));
    expect(screen.getByRole("columnheader", { name: "Placed (Asia/Kolkata)" })).toBeInTheDocument();
  });

  it("shows an empty state", async () => {
    mockApi({ "/api/v1/records": { items: [], total: 0, page: 1, page_size: 50 } });
    renderAt("/orders");
    expect(await screen.findByText("No orders match")).toBeInTheDocument();
  });
});

describe("Data quality", () => {
  it("shows checks with pass/fail labels and traces an issue to its raw source row", async () => {
    const calls = mockApi();
    renderAt("/quality");
    expect(await screen.findByText("source rows rejected for completeness")).toBeInTheDocument();
    expect(screen.getAllByText("Pass").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Fail").length).toBeGreaterThan(0);
    await userEvent.click(screen.getByRole("button", { name: "unknown_region" }));
    await waitFor(() => expect(calls.some((u) => u.searchParams.get("rule") === "unknown_region")).toBe(true));
    await userEvent.click(await screen.findByRole("button", { name: /Source row 11 of orders_2026-11.csv/ }));
    const panel = await screen.findByRole("region", { name: "Source row 11" });
    expect(await within(panel).findByText("Atlantis")).toBeInTheDocument();
    expect(within(panel).getByText("(empty)")).toBeInTheDocument();
  });
});

describe("Metric dictionary", () => {
  it("renders every definition field", async () => {
    mockApi();
    renderAt("/metrics");
    const card = await screen.findByRole("article", { name: "On-time delivery rate" });
    expect(card).toHaveTextContent("SUM(is_on_time) / SUM(is_delivered)");
    expect(card).toHaveTextContent("Only delivered orders.");
    expect(card).toHaveTextContent("higher");
  });
});

describe("LineChart", () => {
  it("reads values with the keyboard and labels the last point", async () => {
    render(
      <LineChart
        ariaLabel="On-time rate by day"
        format={(v) => (v === null ? "n/a" : `${v}%`)}
        points={[
          { key: "a", label: "1 Nov", value: 70, detail: "70 of 100" },
          { key: "b", label: "2 Nov", value: null },
          { key: "c", label: "3 Nov", value: 80, detail: "80 of 100" },
        ]}
      />,
    );
    const chart = screen.getByRole("img", { name: "On-time rate by day" });
    expect(chart).toHaveTextContent("80%"); // end label
    chart.focus();
    fireEvent.keyDown(chart, { key: "ArrowRight" });
    expect(screen.getByRole("status")).toHaveTextContent("70%1 Nov70 of 100");
    fireEvent.keyDown(chart, { key: "ArrowRight" });
    expect(screen.getByRole("status")).toHaveTextContent("n/a2 Nov");
  });
});
