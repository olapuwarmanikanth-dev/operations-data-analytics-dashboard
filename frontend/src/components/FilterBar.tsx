import { get } from "../api/client";
import type { Options } from "../api/types";
import { useAsync } from "../hooks/useAsync";
import { DIMENSIONS, type Dimension, useFilters } from "../hooks/useFilters";

const LABELS: Record<Dimension, string> = {
  region: "Region",
  warehouse: "Warehouse",
  category: "Category",
  channel: "Channel",
  status: "Status",
};

function shift(iso: string, days: number): string {
  const d = new Date(`${iso}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}

/** One row above the charts; scopes everything below it. Dates are UTC calendar days, inclusive. */
export function FilterBar() {
  const { filters, update, clear, active } = useFilters();
  const { data: options } = useAsync(() => get<Options>("/api/v1/options"), []);
  const max = options?.date_max ?? "";
  const min = options?.date_min ?? "";
  const presets = max
    ? [
        { label: "Last 7 days", start: shift(max, -6), end: max },
        { label: "Last 30 days", start: shift(max, -29), end: max },
        { label: "Last 90 days", start: shift(max, -89), end: max },
        { label: "Whole period", start: min, end: max },
      ]
    : [];
  const preset = presets.find((p) => p.start === filters.start && p.end === filters.end);
  const presetValue = !filters.start && !filters.end ? "Last 30 days" : (preset?.label ?? "custom");

  return (
    <form className="filterbar" aria-label="Filters" onSubmit={(e) => e.preventDefault()}>
      <label className="field">
        <span>Date range (UTC)</span>
        <select
          value={presetValue}
          onChange={(e) => {
            const p = presets.find((x) => x.label === e.target.value);
            if (p) update({ start: p.start, end: p.end });
          }}
        >
          {presets.map((p) => (
            <option key={p.label}>{p.label}</option>
          ))}
          <option value="custom" disabled>
            Custom
          </option>
        </select>
      </label>
      <label className="field">
        <span>From</span>
        <input type="date" min={min} max={max} value={filters.start || (max ? shift(max, -29) : "")} onChange={(e) => update({ start: e.target.value })} />
      </label>
      <label className="field">
        <span>To</span>
        <input type="date" min={min} max={max} value={filters.end || max} onChange={(e) => update({ end: e.target.value })} />
      </label>
      {DIMENSIONS.map((dim) => {
        const selected = filters[dim];
        return (
          <details key={dim} className="multi">
            <summary>
              {LABELS[dim]}
              {selected.length ? `: ${selected.length === 1 ? selected[0] : `${selected.length} selected`}` : ": all"}
            </summary>
            <fieldset>
              <legend className="sr-only">{LABELS[dim]}</legend>
              {(options?.[dim] ?? []).map((value) => (
                <label key={value} className="check">
                  <input
                    type="checkbox"
                    checked={selected.includes(value)}
                    onChange={(e) =>
                      update({ [dim]: e.target.checked ? [...selected, value] : selected.filter((v) => v !== value) })
                    }
                  />
                  {value}
                </label>
              ))}
            </fieldset>
          </details>
        );
      })}
      {active > 0 && (
        <button type="button" className="btn btn-ghost" onClick={clear}>
          Clear filters
        </button>
      )}
    </form>
  );
}
