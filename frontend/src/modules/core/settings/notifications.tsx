import { useEffect, useState } from "react";
import { Alert, Checkbox, Panel, Spinner, useToast } from "../../../components";
import { type DictKey } from "../../../i18n/dictionaries";
import { api, ApiError } from "../../../lib/api";
import { useT } from "../../../i18n/LocaleContext";
import { isDealerOnlyAccount } from "../settingsMeta";
import { useAuth, type User } from "../AuthContext";
import { useMyModules } from "../MyModules";
import {
  getAlerts as getFlyerAlerts,
  putAlerts as putFlyerAlerts,
} from "../../flyers/api";
import {
  getContentAlerts,
  putContentAlert,
  type ContentAlertKind,
  type ContentAlertPrefs,
} from "../contentAlerts";

interface NotifChannelPref {
  category: string;
  email_enabled: boolean;
  system_enabled: boolean;
  app_enabled: boolean;
}

type NotifChannel = "email" | "system" | "app";

export function NotificationsSection() {
  const { user, refreshUser } = useAuth();
  const { toast } = useToast();
  const t = useT();
  const { loading: modulesLoading, has } = useMyModules();
  // Parked-module signs (owner directive, 2026-10-31): the
  // messaging clauses in the intro and the Messages email row
  // render only while messaging is effective for this viewer —
  // and return on their own when the module is unparked. The
  // stored preference itself is never touched.
  const messagingOn = !modulesLoading && has("messaging");
  const [saving, setSaving] = useState(false);
  const silenced = user?.silence_claim_readiness_nudges ?? false;

  /* New-flyer alerts (flyer module, 2026-11-06): the flyer
   * notification carries its OWN per-user switch in the flyers
   * module (default on) — this row is its settings home, shown
   * only while flyers is effective for this viewer. */
  /* Dealer-only accounts (owner sheet rows 27 + 28, 2026-11-15)
   * never see the new-flyer alerts row — the dealer is the one
   * who uploads the flyers — nor the flyer / shop-crew email
   * categories below: a dealer's account has no crew and takes
   * no flyer alerts. Multi-group accounts keep everything. */
  const dealerOnly = isDealerOnlyAccount(user?.account_types ?? []);
  const flyersOn = !modulesLoading && has("flyers") && !dealerOnly;
  const [flyerAlerts, setFlyerAlerts] = useState<boolean | null>(null);
  const [savingFlyerAlerts, setSavingFlyerAlerts] = useState(false);

  useEffect(() => {
    if (!flyersOn) return;
    let live = true;
    getFlyerAlerts()
      .then((d) => {
        if (live) setFlyerAlerts(d.enabled);
      })
      .catch(() => {
        if (live) setFlyerAlerts(null);
      });
    return () => {
      live = false;
    };
  }, [flyersOn]);

  async function flipFlyerAlerts(next: boolean) {
    setSavingFlyerAlerts(true);
    try {
      const saved = await putFlyerAlerts(next);
      setFlyerAlerts(saved.enabled);
    } catch {
      toast(t("settings.notifications.saveFailed"), { tone: "danger" });
    } finally {
      setSavingFlyerAlerts(false);
    }
  }

  /* New-content alerts (sweep E4, busy-work #6): the Downloads
   * and 3D Print Files inbox opt-ins (default OFF) mirror here
   * over the same core prefs the section pages carry. The
   * downloads box always renders (Downloads is always-on —
   * it is the downloads rung's own shelf); the prints box
   * renders only while prints is effective for this viewer. */
  const printsOn = !modulesLoading && has("prints");
  const [contentAlerts, setContentAlerts] = useState<ContentAlertPrefs | null>(null);
  const [savingContentAlert, setSavingContentAlert] = useState<ContentAlertKind | null>(null);

  useEffect(() => {
    let live = true;
    getContentAlerts()
      .then((d) => {
        if (live) setContentAlerts(d);
      })
      .catch(() => {
        if (live) setContentAlerts(null);
      });
    return () => {
      live = false;
    };
  }, []);

  async function flipContentAlert(kind: ContentAlertKind, next: boolean) {
    setSavingContentAlert(kind);
    try {
      const saved = await putContentAlert(kind, next);
      setContentAlerts(saved);
    } catch {
      toast(t("settings.notifications.saveFailed"), { tone: "danger" });
    } finally {
      setSavingContentAlert(null);
    }
  }

  /* Channel preferences (owner item 12, 2026-10-24; three
   * channels, sheet row 387, 2026-11-25): every category
   * carries an independent on/off per channel — email (the
   * email copy), system (the bell itself) and app (the phone
   * app, greyed out until it launches). Rows come from the
   * API in display order with effective values (stored flip
   * or the channel default). */
  const [prefs, setPrefs] = useState<NotifChannelPref[] | null>(null);
  const [prefsError, setPrefsError] = useState(false);
  const [savingKey, setSavingKey] = useState<string | null>(null);
  /* Reach gates (wizard reach filter, 2026-11-09 — settings
   * follow reach one level down, the messaging pattern above
   * extended): the claim-readiness row and each channel
   * category render only while the module that owns their
   * events is effective for this viewer. A downloads-level account's
   * Notifications step otherwise enumerated claims, borrowing,
   * truck accounts and dealer updates it can never reach.
   * Categories with no module owner (crew, announcements,
   * account & system) always render. Stored preferences are
   * never touched — a hidden row's flip survives as-is. */
  const inventoryOn = !modulesLoading && has("inventory");
  const claimsOn = !modulesLoading && has("claims");
  const supportOn = !modulesLoading && has("support");
  const communityOn =
    !modulesLoading && (has("forum") || has("feedback"));
  const CATEGORY_MODULES: Record<string, string[]> = {
    support: ["support"],
    claims: ["claims"],
    borrowing: ["borrowing"],
    sharing: ["inventory"],
    maintenance: ["maintenance"],
    community: ["forum", "feedback"],
    truck_accounts: ["truck"],
    dealers: ["dealers"],
    flyers: ["flyers"],
    prints: ["prints"],
  };
  const visiblePrefs =
    prefs?.filter((pref) => {
      if (dealerOnly && (pref.category === "flyers" || pref.category === "crew"))
        return false;
      if (pref.category === "messages") return messagingOn;
      const owners = CATEGORY_MODULES[pref.category];
      if (!owners) return true;
      return !modulesLoading && owners.some((m) => has(m));
    }) ?? null;
  // The intro's activity clause names only what this account
  // can actually be notified about (the inventory wording below
  // is the historical sentence, kept verbatim for accounts
  // that reach inventory).
  const activityParts: string[] = [];
  if (supportOn) activityParts.push(t("settings.notifications.activitySupport"));
  if (communityOn)
    activityParts.push(t("settings.notifications.activityCommunity"));
  if (messagingOn)
    activityParts.push(t("settings.notifications.activityMessages"));
  const activityClause = activityParts.join(", ");

  useEffect(() => {
    let live = true;
    api<NotifChannelPref[]>("/core/me/notification-preferences")
      .then((d) => {
        if (live) setPrefs(Array.isArray(d) ? d : []);
      })
      .catch(() => {
        if (live) setPrefsError(true);
      });
    return () => {
      live = false;
    };
  }, []);

  async function flipChannel(
    category: string,
    channel: NotifChannel,
    next: boolean,
  ) {
    setSavingKey(`${category}:${channel}`);
    try {
      const saved = await api<NotifChannelPref>(
        "/core/me/notification-preferences",
        {
          method: "PUT",
          body: JSON.stringify({
            category,
            channel,
            enabled: next,
          }),
        },
      );
      setPrefs((p) =>
        (p ?? []).map((x) => (x.category === category ? saved : x)),
      );
    } catch {
      toast(t("settings.notifications.saveFailed"), { tone: "danger" });
    } finally {
      setSavingKey(null);
    }
  }

  async function flipSilence(next: boolean) {
    setSaving(true);
    try {
      await api<User>("/core/me", {
        method: "PATCH",
        body: JSON.stringify({ silence_claim_readiness_nudges: next }),
      });
      await refreshUser();
      toast(
        next
          ? t("settings.notifications.claimSilencedToast")
          : t("settings.notifications.claimOnToast"),
        { tone: "success" },
      );
    } catch (err) {
      toast(
        err instanceof ApiError
          ? err.message
          : t("settings.notifications.saveFailed"),
        { tone: "danger" },
      );
    } finally {
      setSaving(false);
    }
  }

  return (
    <Panel title={t("settings.notifications.title")} variant="plate" className="tv-notif-settings">
      <div className="tv-settings-stack">
        <p className="tv-settings-intro">
          {inventoryOn ? (
            <>
              {t("settings.notifications.introInventoryLead")}
              {messagingOn && (
                <>{t("settings.notifications.introMessagingClause")}</>
              )}
              {" "}
              {t("settings.notifications.introInventoryTail")}
            </>
          ) : (
            <>
              {t("settings.notifications.introLead")}
              {activityClause ? ` — ${activityClause} — ` : " "}
              {t("settings.notifications.introAppearTicker")}
            </>
          )}
          {messagingOn && (
            <>
              {" "}
              {t("settings.notifications.introRequests")}
            </>
          )}
        </p>
        {(inventoryOn || claimsOn) && (
        <div
          className="tv-setting-row is-clickable"
          onClick={(e) => {
            /* Whole row drives its switch (same pattern as the
             * Modules rows): forward to the switch itself so the
             * saving state behaves exactly as a direct click. */
            if (
              (e.target as HTMLElement).closest(
                "button, a, input, select, textarea, label",
              )
            ) {
              return;
            }
            e.currentTarget
              .querySelector<HTMLInputElement>('input[type="checkbox"]')
              ?.click();
          }}
        >
          <div className="tv-setting-row-main">
            <p className="tv-setting-row-name">
              {t("settings.notifications.claimReadiness")}
            </p>
            <p className="tv-setting-row-desc">
              {t("settings.notifications.claimReadinessDesc")}
            </p>
          </div>
          <span className="tv-setting-row-state">
            <Checkbox
              bare
              face="medallion"
              checked={!silenced}
              onChange={(e) => void flipSilence(!e.currentTarget.checked)}
              disabled={saving}
              aria-label={t("settings.notifications.claimReadinessAria")}
            />
          </span>
        </div>
        )}
        {flyersOn && flyerAlerts !== null ? (
          <div
            className="tv-setting-row is-clickable"
            onClick={(e) => {
              if (
                (e.target as HTMLElement).closest(
                  "button, a, input, select, textarea",
                )
              ) {
                return;
              }
              e.currentTarget
                .querySelector<HTMLButtonElement>('[role="switch"]')
                ?.click();
            }}
          >
            <div className="tv-setting-row-main">
              <p className="tv-setting-row-name">{t("flyers.alerts")}</p>
              <p className="tv-setting-row-desc">{t("flyers.alertsHelp")}</p>
            </div>
            <span className="tv-setting-row-state">
              <Checkbox
                bare
                face="medallion"
                checked={flyerAlerts}
                disabled={savingFlyerAlerts}
                onChange={(e) => void flipFlyerAlerts(e.currentTarget.checked)}
                aria-label={t("flyers.alerts")}
              />
            </span>
          </div>
        ) : null}
        {contentAlerts !== null
          ? (["downloads", ...(printsOn ? ["prints"] : [])] as ContentAlertKind[]).map(
              (kind) => (
                <div
                  key={kind}
                  className="tv-setting-row is-clickable"
                  onClick={(e) => {
                    if (
                      (e.target as HTMLElement).closest(
                        "button, a, input, select, textarea",
                      )
                    ) {
                      return;
                    }
                    e.currentTarget
                      .querySelector<HTMLButtonElement>('[role="switch"]')
                      ?.click();
                  }}
                >
                  <div className="tv-setting-row-main">
                    <p className="tv-setting-row-name">{t(`alerts.${kind}` as DictKey)}</p>
                    <p className="tv-setting-row-desc">{t(`alerts.${kind}Help` as DictKey)}</p>
                  </div>
                  <span className="tv-setting-row-state">
                    <Checkbox
                      bare
                      face="medallion"
                      checked={contentAlerts[kind]}
                      disabled={savingContentAlert === kind}
                      onChange={(e) =>
                        void flipContentAlert(kind, e.currentTarget.checked)
                      }
                      aria-label={t(`alerts.${kind}` as DictKey)}
                    />
                  </span>
                </div>
              ),
            )
          : null}
        <div>
          {/* Flag header (owner, sheet row 191, 2026-11-19 —
              replaces the row 153 full-width banner): the
              category list opens with its title on the widget
              title flag, the intro back to plain section text
              under it — here in the wizard step and everywhere
              this section renders. Row 387 (2026-11-25): the
              section is the three-channel grid now — the title
              and intro explain Email / System / App. */}
          <div className="tv-email-head">
            <p className="tv-flag-title">
              {t("settings.notifications.channelsTitle")}
            </p>
            <p className="tv-settings-intro">
              {t("settings.notifications.channelsIntro")}
            </p>
          </div>
          {prefsError ? (
            <Alert tone="danger">
              {t("settings.notifications.loadFailed")}
            </Alert>
          ) : prefs === null ? (
            <Spinner />
          ) : (
            <div className="tv-inv-list tv-notif-list">
              {/* TRUE list (row 387): the header row titles the
                  three channel columns; each row is one
                  category with a medallion checkbox per
                  channel in its own column. The App column is
                  disabled on every row — its medallion renders
                  greyed — until the app launches. */}
              <div className="tv-notif-head">
                <span>{t("notifications.col.category")}</span>
                <span className="tv-notif-cell">
                  {t("settings.notifications.colEmail")}
                </span>
                <span className="tv-notif-cell">
                  {t("settings.notifications.colSystem")}
                </span>
                <span className="tv-notif-cell">
                  {t("settings.notifications.colApp")}
                  <small className="tv-notif-app-soon">
                    {t("settings.notifications.appSoon")}
                  </small>
                </span>
              </div>
              {(visiblePrefs ?? []).map((pref) => {
                const catName = t(
                  `settings.notifications.cat.${pref.category}` as DictKey,
                );
                return (
                  <div key={pref.category} className="tv-notif-row">
                    <div className="tv-setting-row-main">
                      <p className="tv-setting-row-name">{catName}</p>
                      <p className="tv-setting-row-desc">
                        {t(
                          `settings.notifications.catDesc.${pref.category}` as DictKey,
                        )}
                      </p>
                    </div>
                    <span className="tv-notif-cell">
                      <Checkbox
                        bare
                        face="medallion"
                        checked={pref.email_enabled}
                        disabled={savingKey !== null}
                        onChange={(e) =>
                          void flipChannel(
                            pref.category,
                            "email",
                            e.currentTarget.checked,
                          )
                        }
                        aria-label={`${catName} — ${t("settings.notifications.colEmail")}`}
                      />
                    </span>
                    <span className="tv-notif-cell">
                      <Checkbox
                        bare
                        face="medallion"
                        checked={pref.system_enabled}
                        disabled={savingKey !== null}
                        onChange={(e) =>
                          void flipChannel(
                            pref.category,
                            "system",
                            e.currentTarget.checked,
                          )
                        }
                        aria-label={`${catName} — ${t("settings.notifications.colSystem")}`}
                      />
                    </span>
                    <span className="tv-notif-cell">
                      <Checkbox
                        bare
                        face="medallion"
                        checked={pref.app_enabled}
                        disabled
                        aria-label={`${catName} — ${t("settings.notifications.colApp")}`}
                      />
                    </span>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>
    </Panel>
  );
}

