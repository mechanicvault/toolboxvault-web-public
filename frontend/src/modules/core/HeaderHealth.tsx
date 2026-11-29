import { useT } from "../../i18n/LocaleContext";
import {
  HEALTH_NAME_KEYS,
  HEALTH_STATUS_KEYS,
  useAdminPanel,
} from "./admin/panelShared";

/**
 * System Health merged into the home header (sheet row 350,
 * owner 2026-11-24): for the admin, under the header stats,
 * the health widget's % ring, and to its right the health
 * checks stacked in columns of two — each with its glowing
 * bulb (the shared .tv-panel-dot colors) and its name. A
 * check's status — the word, its value, and its detail —
 * appears in a tooltip on mouse hover over the title.
 *
 * Rendered only for operators (HomeShell gates it): the data
 * rides the same cached /admin/panel payload the widgets use,
 * so the header adds no extra fetch when the widgets are on
 * the page, and the widget itself stays where it was.
 */
export function HeaderHealth() {
  const t = useT();
  const { panel } = useAdminPanel();
  const health = panel?.health;
  if (!health || health.total === 0) return null;
  const firstIssue = health.checks.find((c) => c.status !== "ok");
  const ring = health.ok_count / health.total;
  const R = 25;
  const CIRC = 2 * Math.PI * R;
  return (
    <div className="tv-head-health">
      <span className="tv-panel-ring tv-head-health-ring">
        <svg viewBox="0 0 60 60" width="60" height="60" aria-hidden="true">
          <circle
            cx="30"
            cy="30"
            r={R}
            fill="none"
            stroke="var(--edge)"
            strokeWidth="5"
          />
          <circle
            cx="30"
            cy="30"
            r={R}
            fill="none"
            stroke={firstIssue ? "var(--accent)" : "var(--success)"}
            strokeWidth="5"
            strokeLinecap="round"
            strokeDasharray={`${(ring * CIRC).toFixed(1)} ${CIRC.toFixed(1)}`}
            transform="rotate(-90 30 30)"
          />
        </svg>
        <span className="tv-panel-ring-text">
          {health.ok_count}/{health.total}
        </span>
      </span>
      <div className="tv-head-health-checks">
        {health.checks.map((check) => (
          <span className="tv-head-health-item" key={check.key} tabIndex={0}>
            <span
              className="tv-panel-dot"
              data-status={check.status}
              aria-hidden="true"
            />
            <span className="tv-head-health-name">
              {t(HEALTH_NAME_KEYS[check.key])}
            </span>
            <span className="tv-head-health-tip" role="tooltip">
              <span className="tv-head-health-tip-status">
                {t(HEALTH_STATUS_KEYS[check.status])}
                {check.value ? ` · ${check.value}` : ""}
              </span>
              {check.detail ? (
                <span className="tv-head-health-tip-detail">{check.detail}</span>
              ) : null}
            </span>
          </span>
        ))}
      </div>
    </div>
  );
}
