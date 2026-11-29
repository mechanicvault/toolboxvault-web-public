import { useRef, useState } from "react";
import type { MouseEvent as ReactMouseEvent } from "react";

import { formatDate } from "../../lib/format";
import { useT } from "../../i18n/LocaleContext";

/**
 * The 30-day signups graph (sheet row 50, owner 2026-11-15),
 * in two seats (row 349, owner 2026-11-24):
 *
 * - "widget": the Admin Overview widget's chart, with its
 *   label head and first/last date ends.
 * - "header": a shrunken copy inside the home page header for
 *   staff, drawn to fit the header's existing height — the
 *   header does not change size for it.
 *
 * The hover readout follows the mouse (row 349): the exact
 * date and signup count for the point under the cursor ride
 * in a small tooltip AT that point — never parked as a static
 * label elsewhere on the page. Dates come from the payload's
 * series start — index i is that date plus i days, never a
 * client guess.
 */
export function SignupsChart({
  series,
  startIso,
  variant,
}: {
  series: number[];
  startIso: string;
  variant: "widget" | "header";
}) {
  const t = useT();
  const [hover, setHover] = useState<number | null>(null);
  const tipRef = useRef<HTMLDivElement | null>(null);
  const W = 600;
  const H = 150;
  const PAD = 8;
  const max = Math.max(...series, 1);
  const last = series.length - 1;
  const x = (i: number) => PAD + (i / last) * (W - PAD * 2);
  const y = (v: number) => H - 12 - (v / max) * (H - 34);
  const points = series
    .map((v, i) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`)
    .join(" ");
  const dateFor = (i: number): string => {
    const [yy, mm, dd] = startIso.split("-").map(Number);
    const d = new Date(Date.UTC(yy, (mm || 1) - 1, (dd || 1) + i));
    return formatDate(d.toISOString().slice(0, 10));
  };
  const readout =
    hover === null
      ? ""
      : `${dateFor(hover)} · ${t(
          series[hover] === 1
            ? "home.panel.chartSignupOne"
            : "home.panel.chartSignupMany",
        ).replace("{count}", series[hover].toLocaleString("en-US"))}`;

  function onMove(e: ReactMouseEvent<SVGSVGElement>) {
    const rect = e.currentTarget.getBoundingClientRect();
    const frac = (e.clientX - rect.left) / rect.width;
    const i = Math.max(0, Math.min(last, Math.round(frac * last)));
    setHover(i);
    const tip = tipRef.current;
    if (tip) {
      const px = (x(i) / W) * rect.width;
      const py = (y(series[i]) / H) * rect.height;
      tip.style.left = `${px}px`;
      tip.style.top = `${py}px`;
      tip.dataset.align = px < 84 ? "start" : px > rect.width - 84 ? "end" : "mid";
    }
  }

  const chart = (
    <div
      className={
        variant === "header" ? "tv-signups-chart tv-signups-chart--header" : "tv-signups-chart"
      }
    >
      <svg
        className="tv-panel-chart-svg"
        viewBox={`0 0 ${W} ${H}`}
        preserveAspectRatio="none"
        role="img"
        aria-label={t("home.panel.signups30")}
        onMouseMove={onMove}
        onMouseLeave={() => setHover(null)}
      >
        <polygon
          points={`${PAD},${H - 4} ${points} ${W - PAD},${H - 4}`}
          fill="var(--accent)"
          opacity="0.16"
        />
        <polyline
          points={points}
          fill="none"
          stroke="var(--accent)"
          strokeWidth="2.5"
          strokeLinejoin="round"
          strokeLinecap="round"
        />
        {hover !== null && (
          <>
            <line
              x1={x(hover)}
              y1={6}
              x2={x(hover)}
              y2={H - 6}
              stroke="var(--text-muted)"
              strokeWidth="1"
              strokeDasharray="3 3"
            />
            <circle
              cx={x(hover)}
              cy={y(series[hover])}
              r="4.5"
              fill="var(--accent)"
              stroke="var(--surface)"
              strokeWidth="2"
            />
          </>
        )}
      </svg>
      <div
        className="tv-signups-tip"
        ref={tipRef}
        data-align="mid"
        hidden={hover === null}
      >
        {readout}
      </div>
    </div>
  );

  if (variant === "header") return chart;
  return (
    <div className="tv-panel-chart">
      <div className="tv-panel-chart-head">
        <span className="tv-panel-chart-label">{t("home.panel.signups30")}</span>
      </div>
      {chart}
      <div className="tv-panel-chart-ends">
        <span>{dateFor(0)}</span>
        <span>{dateFor(last)}</span>
      </div>
    </div>
  );
}
