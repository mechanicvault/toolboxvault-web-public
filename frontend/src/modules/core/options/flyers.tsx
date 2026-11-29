import { useEffect, useState } from "react";

import { Checkbox, Radio } from "../../../components";
import { useT } from "../../../i18n/LocaleContext";
import { listSources as listFlyerSources } from "../../flyers/api";
import { sourceHasFlyers, type FlyerSource } from "../../flyers/types";
import { WidgetOptionsApi, OptionsGroup } from "./shared";

export function FlyersOptions({ api }: { api: WidgetOptionsApi }) {
  const t = useT();
  const [sources, setSources] = useState<FlyerSource[] | null>(null);
  useEffect(() => {
    let cancelled = false;
    listFlyerSources()
      .then((rows) => {
        if (!cancelled) setSources(rows);
      })
      .catch(() => {
        if (!cancelled) setSources([]);
      });
    return () => {
      cancelled = true;
    };
  }, []);
  // Row 362 (2026-11-25): the widget's dealers are chosen two
  // ways — a mode (every public dealer, or only the dealers
  // on the user's own dealer list) and a per-dealer on/off
  // toggle for EVERY dealer in the system that has flyers.
  // The toggle unit is the DEALER (the company): one switch
  // covers the company's own spot and all its agents' spots,
  // because an agent's flyers are the dealer's flyers.
  const mode =
    api.block.settings.flyerMode === "preferred" ? "preferred" : "all";
  const rawHidden = api.block.settings.hiddenCompanies;
  const hidden = new Set(Array.isArray(rawHidden) ? rawHidden : []);
  const toggle = (companyId: string, show: boolean) => {
    const next = new Set(hidden);
    if (show) next.delete(companyId);
    else next.add(companyId);
    api.setSetting(
      "hiddenCompanies",
      next.size > 0 ? Array.from(next) : undefined,
    );
  };
  // One row per DEALER that has flyers at all — a dealer
  // with none offers nothing to include or exclude (row 209).
  const companies: { id: string; name: string }[] = [];
  const seen = new Set<string>();
  for (const source of (sources ?? []).filter(sourceHasFlyers)) {
    if (seen.has(source.company_id)) continue;
    seen.add(source.company_id);
    companies.push({ id: source.company_id, name: source.company_name });
  }
  return (
    <>
      <OptionsGroup label={t("flyers.optMode")}>
        <Radio
          name="flyer-mode"
          value="all"
          label={t("flyers.optModeAll")}
          checked={mode === "all"}
          onChange={() => api.setSetting("flyerMode", "all")}
        />
        <Radio
          name="flyer-mode"
          value="preferred"
          label={t("flyers.optModePreferred")}
          checked={mode === "preferred"}
          onChange={() => api.setSetting("flyerMode", "preferred")}
        />
      </OptionsGroup>
      <OptionsGroup label={t("flyers.optDealers")}>
        {sources !== null && companies.length === 0 && (
          <p className="tv-muted">{t("flyers.optNoneAvailable")}</p>
        )}
        {companies.map((company) => (
          <Checkbox
            key={company.id}
            label={company.name}
            checked={!hidden.has(company.id)}
            onChange={(e) => toggle(company.id, e.target.checked)}
          />
        ))}
      </OptionsGroup>
    </>
  );
}

/** Admin widgets (admin lane, 2026-11-07; polish lane,
 *  2026-11-07): every stat ROW in every admin widget is its
 *  own toggle, all default ON — the seat hides what they
 *  don't watch, line by line; the admin lane's grouped Site
 *  Stats switches were retired by the polish lane (a saved
 *  group choice still reads as the per-line default until
 *  the line itself is toggled — see AdminSiteStatsOptions).
 *  The keys here are the same keys AdminWidgets reads. */
