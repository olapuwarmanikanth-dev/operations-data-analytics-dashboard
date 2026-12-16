import { useState, type KeyboardEvent, type PointerEvent } from "react";
import { niceTicks, useWidth } from "./useWidth";

export interface LinePoint {
  key: string; // x value (ISO date)
  label: string; // x label for axis/tooltip
  value: number | null;
  detail?: string | null; // e.g. "312 of 400"
}

interface Props {
  points: LinePoint[];
  format: (v: number | null) => string;
  ariaLabel: string;
  height?: number;
}

const M = { top: 16, right: 64, bottom: 28, left: 52 };

/** Single-series line: 2px stroke, recessive grid, crosshair + tooltip on hover/arrow keys, end label. */
export function LineChart({ points, format, ariaLabel, height = 240 }: Props) {
  const { ref, width } = useWidth<HTMLDivElement>();
  const [active, setActive] = useState<number | null>(null);
  const plotW = width - M.left - M.right;
  const plotH = height - M.top - M.bottom;
  const max = Math.max(0, ...points.map((p) => p.value ?? 0));
  const ticks = niceTicks(max);
  const top = ticks[ticks.length - 1] || 1;
  const x = (i: number) => M.left + (points.length <= 1 ? plotW / 2 : (i * plotW) / (points.length - 1));
  const y = (v: number) => M.top + plotH - (v / top) * plotH;

  // Split into segments at missing values (gaps, never interpolated).
  const segments: string[] = [];
  let current = "";
  points.forEach((p, i) => {
    if (p.value === null) {
      if (current) segments.push(current);
      current = "";
    } else current += `${current ? "L" : "M"}${x(i).toFixed(1)},${y(p.value).toFixed(1)}`;
  });
  if (current) segments.push(current);

  const labelEvery = Math.max(1, Math.ceil(points.length / Math.max(2, Math.floor(plotW / 90))));
  const last = [...points].reverse().find((p) => p.value !== null);
  const lastIndex = last ? points.lastIndexOf(last) : -1;

  function pick(event: PointerEvent<SVGRectElement>) {
    const rect = event.currentTarget.getBoundingClientRect();
    const px = ((event.clientX - rect.left) / rect.width) * plotW;
    const i = points.length <= 1 ? 0 : Math.round((px / plotW) * (points.length - 1));
    setActive(Math.min(points.length - 1, Math.max(0, i)));
  }

  function onKey(event: KeyboardEvent<SVGSVGElement>) {
    if (!points.length) return;
    if (event.key === "ArrowRight" || event.key === "ArrowLeft") {
      event.preventDefault();
      const step = event.key === "ArrowRight" ? 1 : -1;
      setActive((a) => Math.min(points.length - 1, Math.max(0, (a ?? (step > 0 ? -1 : points.length)) + step)));
    } else if (event.key === "Escape") setActive(null);
  }

  const hovered = active !== null ? points[active] : null;
  const tipLeft = active !== null ? Math.min(Math.max(x(active), 90), width - 90) : 0;

  return (
    <div className="chart" ref={ref}>
      <svg
        width={width}
        height={height}
        role="img"
        aria-label={ariaLabel}
        tabIndex={0}
        onKeyDown={onKey}
        onBlur={() => setActive(null)}
      >
        {ticks.map((t) => (
          <g key={t}>
            <line className="grid" x1={M.left} x2={M.left + plotW} y1={y(t)} y2={y(t)} />
            <text className="tick" x={M.left - 8} y={y(t)} dy="0.32em" textAnchor="end">
              {format(t)}
            </text>
          </g>
        ))}
        <line className="baseline" x1={M.left} x2={M.left + plotW} y1={y(0)} y2={y(0)} />
        {points.map((p, i) =>
          i % labelEvery === 0 ? (
            <text key={p.key} className="tick" x={x(i)} y={height - 8} textAnchor="middle">
              {p.label}
            </text>
          ) : null,
        )}
        {segments.map((d) => (
          <path key={d} className="series-line" d={d} />
        ))}
        {last && lastIndex >= 0 && (
          <>
            <circle className="series-dot" cx={x(lastIndex)} cy={y(last.value!)} r={4} />
            <text className="end-label" x={x(lastIndex) + 8} y={y(last.value!)} dy="0.32em">
              {format(last.value)}
            </text>
          </>
        )}
        {hovered && hovered.value !== null && (
          <>
            <line className="crosshair" x1={x(active!)} x2={x(active!)} y1={M.top} y2={M.top + plotH} />
            <circle className="series-dot" cx={x(active!)} cy={y(hovered.value)} r={5} />
          </>
        )}
        <rect
          className="hit"
          x={M.left}
          y={M.top}
          width={Math.max(plotW, 1)}
          height={plotH}
          onPointerMove={pick}
          onPointerLeave={() => setActive(null)}
        />
      </svg>
      {hovered && (
        <div className="tooltip" style={{ left: tipLeft, top: M.top }} role="status">
          <strong>{format(hovered.value)}</strong>
          <span>{hovered.label}</span>
          {hovered.detail && <span className="muted">{hovered.detail}</span>}
        </div>
      )}
    </div>
  );
}
