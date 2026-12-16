import { useState } from "react";
import { niceTicks, useWidth } from "./useWidth";

export interface Bar {
  key: string;
  label: string;
  value: number | null;
  detail?: string | null;
}

interface Props {
  bars: Bar[];
  format: (v: number | null) => string;
  ariaLabel: string;
  onSelect?: (key: string) => void;
  selectLabel?: (bar: Bar) => string;
}

const BAR = 18;
const GAP = 10;
const LABEL_W = 116;
const VALUE_W = 64;

/** Horizontal bars, one series: value at the tip, 4px rounded data end, tooltip with the basis. */
export function BarChart({ bars, format, ariaLabel, onSelect, selectLabel }: Props) {
  const { ref, width } = useWidth<HTMLDivElement>();
  const [active, setActive] = useState<string | null>(null);
  const plotW = Math.max(40, width - LABEL_W - VALUE_W);
  const max = Math.max(0, ...bars.map((b) => b.value ?? 0));
  const top = niceTicks(max).at(-1) || 1;
  const height = bars.length * (BAR + GAP) + GAP;
  const hovered = bars.find((b) => b.key === active);

  return (
    <div className="chart" ref={ref}>
      <svg width={width} height={height} role="img" aria-label={ariaLabel}>
        <line className="baseline" x1={LABEL_W} x2={LABEL_W} y1={0} y2={height} />
        {bars.map((b, i) => {
          const y = GAP + i * (BAR + GAP);
          const w = b.value ? Math.max(2, (b.value / top) * plotW) : 0;
          const r = Math.min(4, w / 2);
          // Rounded only at the data end; flat against the baseline.
          const d = `M${LABEL_W},${y}h${w - r}a${r},${r} 0 0 1 ${r},${r}v${BAR - 2 * r}a${r},${r} 0 0 1 ${-r},${r}h${-(w - r)}z`;
          return (
            <g
              key={b.key}
              className={onSelect ? "bar-row clickable" : "bar-row"}
              onPointerEnter={() => setActive(b.key)}
              onPointerLeave={() => setActive(null)}
              onClick={onSelect ? () => onSelect(b.key) : undefined}
              onKeyDown={onSelect ? (e) => (e.key === "Enter" || e.key === " ") && onSelect(b.key) : undefined}
              onFocus={() => setActive(b.key)}
              onBlur={() => setActive(null)}
              tabIndex={onSelect ? 0 : undefined}
              role={onSelect ? "button" : undefined}
              aria-label={onSelect ? (selectLabel?.(b) ?? b.label) : undefined}
            >
              <rect className="hit" x={0} y={y - GAP / 2} width={width} height={BAR + GAP} />
              <text className="bar-label" x={LABEL_W - 8} y={y + BAR / 2} dy="0.32em" textAnchor="end">
                {b.label}
              </text>
              {w > 0 && <path className={active === b.key ? "bar active" : "bar"} d={d} />}
              <text className="bar-value" x={LABEL_W + w + 6} y={y + BAR / 2} dy="0.32em">
                {format(b.value)}
              </text>
            </g>
          );
        })}
      </svg>
      {hovered && hovered.detail && (
        <div
          className="tooltip"
          style={{ left: Math.min(LABEL_W + plotW / 2, width - 90), top: GAP + bars.indexOf(hovered) * (BAR + GAP) + BAR + 4 }}
          role="status"
        >
          <strong>{format(hovered.value)}</strong>
          <span>{hovered.label}</span>
          <span className="muted">{hovered.detail}</span>
        </div>
      )}
    </div>
  );
}
