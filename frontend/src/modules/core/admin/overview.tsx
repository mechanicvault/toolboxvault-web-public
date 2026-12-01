import { useState } from "react";
import { Link } from "react-router-dom";
import { useT } from "../../../i18n/LocaleContext";

import { optBool } from "../widgetOptions";
import { Settings, AdminShell } from "./shared";
import { useAdminPanel, fmtNum, ChangeChip, PanelWindow } from "./panelShared";

export function AdminOverviewWidget({
  editing = false,
  settings = {},
}: {
  editing?: boolean;
  settings?: Settings;
}) {
  const t = useT();
  const { panel, failed } = useAdminPanel();
  const [window, setWindow] = useState<PanelWindow>("last_7_days");
  const data = panel?.overview;
  const tiles = data?.tiles[window];
  const changes =
    window === "today" ? null : data?.tile_changes[window];
  const memberPct = (n: number) =>
    data && data.users_total > 0
      ? `${Math.round((n / data.users_total) * 100)}% ${t("home.panel.ofMembers")}`
      : "";
  const windowLabel =
    window === "today"
      ? t("home.panel.today")
      : window === "last_7_days"
        ? t("home.panel.last7")
        : t("home.panel.last30");
  return (
    <AdminShell
      titleKey="home.widget.adminOverview"
      icon="adminShield"
      tone="info"
      door="/admin"
      editing={editing}
      failed={failed}
      loading={!panel && !failed}
    >
      {data && tiles && (
        <>
          {/* Row 490 (owner, 2026-11-30 — supersedes the row
              483 top row): the hero is two lines. Line 1: the
              TOTAL USERS label at the left; the window buttons
              all the way to the right, with the new-this-week
              pill after them. Line 2: the number, with the
              "new in the last 30 days" line beside it. The
              buttons steer the tiles, so their row renders even
              when the hero is switched off. */}
          <div className="tv-panel-heroline1">
            {optBool(settings, "showHero", true) && (
              <span className="tv-panel-hero-label">
                {t("home.panel.totalUsers")}
              </span>
            )}
            <div className="tv-panel-heroline1-right">
              <div className="tv-panel-tabs" role="tablist">
                {(["today", "last_7_days", "last_30_days"] as PanelWindow[]).map(
                  (w) => (
                    <button
                      key={w}
                      type="button"
                      role="tab"
                      aria-selected={window === w}
                      className="tv-panel-tab"
                      data-active={window === w}
                      onClick={() => setWindow(w)}
                    >
                      {w === "today"
                        ? t("home.panel.today")
                        : w === "last_7_days"
                          ? t("home.panel.days7")
                          : t("home.panel.days30")}
                    </button>
                  ),
                )}
              </div>
              {optBool(settings, "showHero", true) && (
                <span className="tv-panel-chip" data-tone="good">
                  +{fmtNum(data.new_last_7_days)} {t("home.panel.thisWeek")}
                </span>
              )}
            </div>
          </div>
          {optBool(settings, "showHero", true) && (
            <div className="tv-panel-heroline2">
              <span className="tv-panel-hero-value">
                {fmtNum(data.users_total)}
              </span>
              <span className="tv-panel-hero-sub">
                {t("home.panel.newIn30").replace(
                  "{count}",
                  fmtNum(data.new_last_30_days),
                )}
              </span>
            </div>
          )}
          <div className="tv-panel-tiles">
            {optBool(settings, "showPaying", true) && (
              <div className="tv-panel-tile">
                <span className="tv-panel-tile-label">
                  {t("home.panel.payingMembers")}
                </span>
                <span className="tv-panel-tile-value">
                  {fmtNum(data.paying_users)}
                </span>
                <span className="tv-panel-tile-sub">
                  {memberPct(data.paying_users)}
                </span>
              </div>
            )}
            {optBool(settings, "showRevenue", true) && (
              <div className="tv-panel-tile">
                <span className="tv-panel-tile-label">
                  {t("home.panel.monthlyRevenue")}
                </span>
                <span className="tv-panel-tile-value">
                  ${fmtNum(Math.round(Number(data.mrr)))}
                </span>
                <span className="tv-panel-tile-sub">
                  {t("home.panel.recurring")}
                </span>
              </div>
            )}
            {optBool(settings, "showFree", true) && (
              <div className="tv-panel-tile">
                <span className="tv-panel-tile-label">
                  {t("home.panel.freeMembers")}
                </span>
                <span className="tv-panel-tile-value">
                  {fmtNum(data.free_users)}
                </span>
                <span className="tv-panel-tile-sub">
                  {memberPct(data.free_users)}
                </span>
              </div>
            )}
            {optBool(settings, "showDownloadsTile", true) && (
              <div className="tv-panel-tile">
                <span className="tv-panel-tile-label">
                  {t("home.panel.downloads")} · {windowLabel}
                </span>
                <span className="tv-panel-tile-value">
                  {fmtNum(tiles.downloads)}
                </span>
                {changes ? (
                  <ChangeChip
                    pct={changes.downloads}
                    goodWhen="up"
                    current={tiles.downloads}
                  />
                ) : (
                  <span className="tv-panel-tile-sub">
                    {t("home.panel.soFarToday")}
                  </span>
                )}
              </div>
            )}
            {optBool(settings, "showToolsTile", true) && (
              <div className="tv-panel-tile">
                <span className="tv-panel-tile-label">
                  {t("home.panel.toolsLogged")} · {windowLabel}
                </span>
                <span className="tv-panel-tile-value">
                  {fmtNum(tiles.tools_logged)}
                </span>
                {changes ? (
                  <ChangeChip
                    pct={changes.tools_logged}
                    goodWhen="up"
                    current={tiles.tools_logged}
                  />
                ) : (
                  <span className="tv-panel-tile-sub">
                    {t("home.panel.soFarToday")}
                  </span>
                )}
              </div>
            )}
            {optBool(settings, "showAiTile", true) && (
              <div className="tv-panel-tile">
                <span className="tv-panel-tile-label">
                  {t("home.panel.aiCost")} · {windowLabel}
                </span>
                <span className="tv-panel-tile-value">
                  {fmtNum(tiles.ai_credits)}
                  <span className="tv-panel-tile-unit">
                    {" "}
                    {t("home.panel.credits")}
                  </span>
                </span>
                {changes ? (
                  <ChangeChip
                    pct={changes.ai_credits}
                    goodWhen="down"
                    current={tiles.ai_credits}
                  />
                ) : (
                  <span className="tv-panel-tile-sub">
                    {t("home.panel.soFarToday")}
                  </span>
                )}
              </div>
            )}
          </div>
          {optBool(settings, "showAttention", true) && (
            <>
              <div className="tv-admin-subhead">
                {t("home.panel.needsAttention")}
              </div>
              <div className="tv-panel-attention">
                <Link to="/admin/support" className="tv-panel-attn">
                  <span className="tv-panel-attn-value">
                    {fmtNum(data.attention.tickets_open)}
                  </span>
                  <span className="tv-panel-attn-label">
                    {t("home.panel.openTickets")}
                  </span>
                  {data.attention.tickets_over_24h > 0 && (
                    <span className="tv-panel-attn-sub" data-warn="true">
                      {t("home.panel.waiting24").replace(
                        "{count}",
                        fmtNum(data.attention.tickets_over_24h),
                      )}
                    </span>
                  )}
                </Link>
                <Link to="/moderation" className="tv-panel-attn">
                  <span className="tv-panel-attn-value">
                    {fmtNum(data.attention.flagged_posts)}
                  </span>
                  <span className="tv-panel-attn-label">
                    {t("home.panel.flaggedPosts")}
                  </span>
                </Link>
                <Link to="/moderation" className="tv-panel-attn">
                  <span className="tv-panel-attn-value">
                    {fmtNum(data.attention.held_posts)}
                  </span>
                  <span className="tv-panel-attn-label">
                    {t("home.panel.heldPosts")}
                  </span>
                </Link>
                <Link to="/help#bugs" className="tv-panel-attn">
                  <span className="tv-panel-attn-value">
                    {fmtNum(data.attention.bug_reports_open)}
                  </span>
                  <span className="tv-panel-attn-label">
                    {t("home.panel.openBugs")}
                  </span>
                  {data.attention.bug_reports_high > 0 && (
                    <span className="tv-panel-attn-sub" data-warn="true">
                      {t("home.panel.highPriority").replace(
                        "{count}",
                        fmtNum(data.attention.bug_reports_high),
                      )}
                    </span>
                  )}
                </Link>
              </div>
            </>
          )}
        </>
      )}
    </AdminShell>
  );
}
