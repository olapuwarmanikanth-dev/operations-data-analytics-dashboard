import { useCallback, useMemo } from "react";
import { useSearchParams } from "react-router-dom";

export const DIMENSIONS = ["region", "warehouse", "category", "channel", "status"] as const;
export type Dimension = (typeof DIMENSIONS)[number];

export interface FilterState {
  start: string;
  end: string;
  region: string[];
  warehouse: string[];
  category: string[];
  channel: string[];
  status: string[];
}

/** Filters live in the URL, so every view is shareable and the back button works. */
export function useFilters() {
  const [params, setParams] = useSearchParams();
  const filters: FilterState = useMemo(
    () => ({
      start: params.get("start") ?? "",
      end: params.get("end") ?? "",
      region: params.getAll("region"),
      warehouse: params.getAll("warehouse"),
      category: params.getAll("category"),
      channel: params.getAll("channel"),
      status: params.getAll("status"),
    }),
    [params],
  );

  const update = useCallback(
    (changes: Partial<FilterState> & { page?: string }) => {
      setParams((prev) => {
        const next = new URLSearchParams(prev);
        for (const [key, value] of Object.entries(changes)) {
          next.delete(key);
          if (Array.isArray(value)) value.forEach((v) => next.append(key, v));
          else if (value) next.set(key, value);
        }
        if (!("page" in changes)) next.delete("page");
        return next;
      });
    },
    [setParams],
  );

  const clear = useCallback(() => {
    setParams((prev) => {
      const next = new URLSearchParams();
      const tz = prev.get("tz");
      if (tz) next.set("tz", tz);
      return next;
    });
  }, [setParams]);

  const active = DIMENSIONS.reduce((n, d) => n + filters[d].length, 0) + (filters.start || filters.end ? 1 : 0);
  return { filters, update, clear, active, params, setParams };
}

/** Query-string object for API calls (empty values are dropped by qs()). */
export function filterQuery(f: FilterState) {
  return { start: f.start, end: f.end, region: f.region, warehouse: f.warehouse, category: f.category, channel: f.channel, status: f.status };
}
