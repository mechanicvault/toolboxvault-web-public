import { useCallback, useEffect, useState } from "react";

import {
  Alert,
  Badge,
  Button,
  Panel,
  Spinner,
  TextInput,
  Toggle,
  useToast,
} from "../../../components";
import { SideList, SideListRow } from "../../../components/SideList";
import { api, ApiError } from "../../../lib/api";
import { RequireAuth } from "../auth/RequireAuth";
import { useT } from "../../../i18n/LocaleContext";
import { AdminShell } from "./AdminShell";
import { MODULE_TIER_OPTIONS, humanizeCode } from "./AdminModulesPage";

/**
 * Admin → Access Settings (sheet row 340, owner 2026-11-24):
 * the operator's access control panel, a Side List like the
 * Modules tab beside it. Two modes, switched by the Tiers /
 * Users buttons above the list:
 *
 * - Tiers: the five tier levels on the left; on the right,
 *   every module with a toggle for the picked tier. These are
 *   the SAME tier switches the Modules tab carries — one
 *   store, two doors — so flipping here is flipping there.
 * - Users: every user's email on the left, alphabetical, with
 *   the search bar live; on the right, EVERY module and
 *   feature on the site for that user, each with the admin's
 *   toggle. Row 347 (the owner's correction, verbatim): "the
 *   admin can grant user access to things their tier level
 *   normally wouldn't give them. That is the whole point of
 *   this area. Or in reverse to take something away." A flip
 *   here writes a per-user verdict (grant / revoke) that sits
 *   above the tier and group layers; the site-wide module
 *   switch still wins over everything, and "Reset to tier
 *   default" clears a verdict.
 *
 * The search bar is greyed out in Tiers mode (there are five
 * tiers; nothing to search) and typable in Users mode, per
 * the owner's layout.
 */

interface AdminModuleState {
  id: string;
  name: string;
  version: string;
  description: string;
  provides: string[];
  depends_on: string[];
  default_groups: string[];
  nav: { label: string; path: string; order: number } | null;
  globally_enabled: boolean;
  groups: Record<string, boolean>;
  tiers: Record<string, boolean>;
  dependency_status: string;
}

interface AdminUserSummary {
  id: string;
  name: string;
  email: string;
  tier: string;
}

interface AdminUserPage {
  items: AdminUserSummary[];
  total: number;
}

function moduleLabel(module: AdminModuleState): string {
  return module.nav?.label ?? humanizeCode(module.name);
}

const TIER_BLURB: Record<string, string> = {
  moderator_admin: "Staff tier — user management and the operator's test seat.",
  moderator: "Staff tier — community moderation.",
  beta: "Beta testers — normal access plus modules lit for beta.",
  normal: "Everyone else — the standard account.",
  downloads:
    "The downloads level stands apart: it inherits nothing and nothing inherits it, so its switches alone decide — and lighting a module here announces it as a release.",
};

function TierSettings({
  tier,
  modules,
  onSaved,
}: {
  tier: string;
  modules: AdminModuleState[];
  onSaved: (updated: AdminModuleState) => void;
}) {
  const { toast } = useToast();
  const tt = useT();
  const [busyId, setBusyId] = useState<string | null>(null);
  const [renderNonce, setRenderNonce] = useState(0);
  const tierLabel =
    MODULE_TIER_OPTIONS.find((o) => o.value === tier)?.label ?? tier;

  async function flip(module: AdminModuleState, enabled: boolean) {
    if (
      !enabled &&
      !window.confirm(
        tt("admin.confirm.moduleTierOff")
          .replace("{name}", moduleLabel(module))
          .replace("{tier}", tierLabel),
      )
    ) {
      setRenderNonce((n) => n + 1);
      return;
    }
    setBusyId(module.id);
    try {
      const updated = await api<AdminModuleState>(
        `/admin/modules/${module.id}/tiers/${tier}`,
        { method: "PUT", body: JSON.stringify({ enabled }) },
      );
      onSaved(updated);
      toast(
        `${moduleLabel(module)}: ${enabled ? "lit" : "darkened"} for ${tierLabel}.`,
        { tone: "success", duration: 8000 },
      );
    } catch (err) {
      toast(
        err instanceof ApiError ? err.message : "Couldn't save that change.",
        { tone: "danger" },
      );
    } finally {
      setBusyId(null);
    }
  }

  return (
    <Panel title={tierLabel} variant="plate">
      <div className="tv-settings-stack">
        <p className="tv-settings-intro">
          {TIER_BLURB[tier] ?? ""} Higher tiers include the tiers below
          them, and a module only reaches an account when its tier AND
          one of its groups allow it — the group switches live on the
          Modules tab.
        </p>
        <div>
          {modules.map((module) => (
            <div key={module.id} className="tv-setting-row">
              <div className="tv-setting-row-main">
                <p className="tv-setting-row-name">{moduleLabel(module)}</p>
                <p className="tv-setting-row-desc">{module.description}</p>
                {!module.globally_enabled && (
                  <p className="tv-setting-row-caption">
                    Off for the whole site right now — this switch still
                    sets the tier for when it comes back.
                  </p>
                )}
              </div>
              <span className="tv-setting-row-state">
                <span className="tv-setting-row-state-word">
                  {module.tiers[tier] ? "On" : "Off"}
                </span>
                <Toggle
                  key={`${module.id}-${renderNonce}`}
                  checked={!!module.tiers[tier]}
                  disabled={busyId !== null}
                  onChange={(v) => void flip(module, v)}
                  ariaLabel={`${moduleLabel(module)} for ${tierLabel}`}
                />
              </span>
            </div>
          ))}
        </div>
      </div>
    </Panel>
  );
}

/** One row of the Users-mode matrix (rows 340 + 347): every
 * module on the site for the picked user, with the layers the
 * admin decides between. */
interface AdminModuleAccessEntry {
  id: string;
  name: string;
  label: string;
  description: string;
  always_on: boolean;
  globally_enabled: boolean;
  tier_entitled: boolean;
  override: "grant" | "revoke" | null;
  user_enabled: boolean;
  effective: boolean;
  blocked_by: string | null;
}

function UserSettings({
  user,
  entries,
  onUpdated,
}: {
  user: AdminUserSummary;
  entries: AdminModuleAccessEntry[];
  onUpdated: (updated: AdminModuleAccessEntry) => void;
}) {
  const { toast } = useToast();
  const [busyId, setBusyId] = useState<string | null>(null);

  const labelOf = (id: string) =>
    entries.find((p) => p.id === id)?.label ?? humanizeCode(id);

  async function flip(entry: AdminModuleAccessEntry, enabled: boolean) {
    setBusyId(entry.id);
    try {
      const updated = await api<AdminModuleAccessEntry>(
        `/admin/users/${user.id}/module-prefs/${entry.id}`,
        { method: "PUT", body: JSON.stringify({ enabled }) },
      );
      onUpdated(updated);
      toast(
        `${entry.label}: ${enabled ? "granted to" : "taken from"} ${user.email}.`,
        { tone: "success", duration: 8000 },
      );
    } catch (err) {
      toast(
        err instanceof ApiError ? err.message : "Couldn't save that change.",
        { tone: "danger" },
      );
    } finally {
      setBusyId(null);
    }
  }

  async function reset(entry: AdminModuleAccessEntry) {
    setBusyId(entry.id);
    try {
      const updated = await api<AdminModuleAccessEntry>(
        `/admin/users/${user.id}/module-prefs/${entry.id}`,
        { method: "DELETE" },
      );
      onUpdated(updated);
      toast(
        `${entry.label}: back to the tier default for ${user.email}.`,
        { tone: "success", duration: 8000 },
      );
    } catch (err) {
      toast(
        err instanceof ApiError ? err.message : "Couldn't save that change.",
        { tone: "danger" },
      );
    } finally {
      setBusyId(null);
    }
  }

  function caption(entry: AdminModuleAccessEntry): string | null {
    if (entry.always_on) return "Always on";
    if (!entry.globally_enabled)
      return "Off for the whole site right now — the Modules tab switch wins over this one.";
    if (entry.override === "revoke")
      return entry.tier_entitled
        ? "Taken away by you — their tier includes it."
        : "Taken away by you.";
    if (entry.override === "grant")
      return entry.tier_entitled
        ? "Granted by you."
        : "Granted by you — not in their tier.";
    if (entry.blocked_by)
      return `Needs ${labelOf(entry.blocked_by)} on for this user first.`;
    if (!entry.tier_entitled) return "Not in their tier.";
    if (!entry.user_enabled) return "Off by the user.";
    return null;
  }

  return (
    <Panel title={user.email} variant="plate">
      <div className="tv-settings-stack">
        <p className="tv-settings-intro">
          {user.name} — every module and feature on the site for this
          user. Your toggle is the final word: on gives them the
          module even when their tier doesn't include it, off takes
          it away even when it does. A module switched off for the
          whole site on the Modules tab stays off from here too.
        </p>
        <div>
          {entries.map((entry) => {
            const note = caption(entry);
            return (
              <div key={entry.id} className="tv-setting-row">
                <div className="tv-setting-row-main">
                  <p className="tv-setting-row-name">{entry.label}</p>
                  <p className="tv-setting-row-desc">{entry.description}</p>
                  {note && <p className="tv-setting-row-caption">{note}</p>}
                  {entry.override && (
                    <p className="tv-setting-row-caption">
                      <Button
                        size="sm"
                        variant="ghost"
                        disabled={busyId !== null}
                        onClick={() => void reset(entry)}
                      >
                        Reset to tier default
                      </Button>
                    </p>
                  )}
                </div>
                <span className="tv-setting-row-state">
                  <span className="tv-setting-row-state-word">
                    {entry.effective ? "On" : "Off"}
                  </span>
                  <Toggle
                    checked={entry.effective}
                    disabled={
                      entry.always_on || !entry.globally_enabled || busyId !== null
                    }
                    onChange={(v) => void flip(entry, v)}
                    ariaLabel={`${entry.label} for ${user.email}`}
                  />
                </span>
              </div>
            );
          })}
        </div>
      </div>
    </Panel>
  );
}

function AccessSection() {
  const [mode, setMode] = useState<"tiers" | "users">("tiers");
  const [modules, setModules] = useState<AdminModuleState[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [selectedTier, setSelectedTier] = useState(
    MODULE_TIER_OPTIONS[0].value,
  );
  const [search, setSearch] = useState("");
  const [users, setUsers] = useState<AdminUserSummary[] | null>(null);
  const [selectedUserId, setSelectedUserId] = useState<string | null>(null);
  const [prefs, setPrefs] = useState<AdminModuleAccessEntry[] | null>(null);
  const [prefsError, setPrefsError] = useState<string | null>(null);

  const loadModules = useCallback(async () => {
    try {
      setModules(await api<AdminModuleState[]>("/admin/modules"));
      setLoadError(null);
    } catch (err) {
      setLoadError(
        err instanceof ApiError ? err.message : "Couldn't load the modules.",
      );
    }
  }, []);

  useEffect(() => {
    void loadModules();
  }, [loadModules]);

  /* The user directory: the admin directory endpoint answers
   * newest-first; this list is alphabetical by email (the
   * owner's order), so it sorts on arrival. The fetch caps at
   * 100 — past that the search narrows the field. */
  const loadUsers = useCallback(async (q: string) => {
    try {
      const page = await api<AdminUserPage>(
        `/admin/users?limit=100${q ? `&q=${encodeURIComponent(q)}` : ""}`,
      );
      const sorted = [...page.items].sort((a, b) =>
        a.email.localeCompare(b.email),
      );
      setUsers(sorted);
      setLoadError(null);
    } catch (err) {
      setLoadError(
        err instanceof ApiError ? err.message : "Couldn't load the users.",
      );
    }
  }, []);

  useEffect(() => {
    if (mode !== "users") return;
    const t = setTimeout(() => void loadUsers(search), 250);
    return () => clearTimeout(t);
  }, [mode, search, loadUsers]);

  const selectedUser =
    users?.find((u) => u.id === selectedUserId) ?? users?.[0] ?? null;

  const loadPrefs = useCallback(
    async (userId: string, clearFirst: boolean) => {
      if (clearFirst) {
        setPrefs(null);
        setPrefsError(null);
      }
      try {
        setPrefs(
          await api<AdminModuleAccessEntry[]>(
            `/admin/users/${userId}/module-prefs`,
          ),
        );
      } catch (err) {
        setPrefsError(
          err instanceof ApiError
            ? err.message
            : "Couldn't load that user's switches.",
        );
      }
    },
    [],
  );

  useEffect(() => {
    if (mode !== "users" || !selectedUser) {
      setPrefs(null);
      return;
    }
    void loadPrefs(selectedUser.id, true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mode, selectedUser?.id]);

  return (
    <AdminShell>
      <div className="tv-admin-access-stack">
        <div className="tv-admin-access-tools">
          <div className="tv-admin-access-tools-left">
            <div className="tv-admin-access-switches">
              <Button
                size="sm"
                variant={mode === "tiers" ? "primary" : "secondary"}
                onClick={() => setMode("tiers")}
              >
                Tiers
              </Button>
              <Button
                size="sm"
                variant={mode === "users" ? "primary" : "secondary"}
                onClick={() => setMode("users")}
              >
                Users
              </Button>
            </div>
            <TextInput
              type="search"
              placeholder={
                mode === "users" ? "Search users by email…" : "Search users…"
              }
              aria-label="Search users"
              value={search}
              disabled={mode === "tiers"}
              onChange={(e) => setSearch(e.target.value)}
            />
          </div>
          <p className="tv-admin-access-blurb">
            {mode === "tiers"
              ? "Pick a tier level on the left, then flip its module switches on the right. These are the same switches as the Modules tab — one store, worked from the tier side."
              : "Pick a user on the left, then flip their own module switches on the right — the same switches the user has in their Settings, worked from the admin side."}
          </p>
        </div>

        {loadError && (
          <Alert tone="danger">
            {loadError} Try reloading the page — if it persists, the admin
            API may be down.
          </Alert>
        )}

        {mode === "tiers" &&
          (!modules ? (
            <p className="tv-admin-access-loading">
              <Spinner size="sm" /> Loading modules…
            </p>
          ) : (
            <SideList
              listLabel="Tier levels"
              list={MODULE_TIER_OPTIONS.map((option) => (
                <SideListRow
                  key={option.value}
                  selected={option.value === selectedTier}
                  onSelect={() => setSelectedTier(option.value)}
                  title={option.label}
                  sub={option.value}
                />
              ))}
              panel={
                <TierSettings
                  key={selectedTier}
                  tier={selectedTier}
                  modules={modules}
                  onSaved={(updated) =>
                    setModules((current) =>
                      (current ?? []).map((m) =>
                        m.id === updated.id ? updated : m,
                      ),
                    )
                  }
                />
              }
            />
          ))}

        {mode === "users" &&
          (!users ? (
            <p className="tv-admin-access-loading">
              <Spinner size="sm" /> Loading users…
            </p>
          ) : users.length === 0 ? (
            <Panel>
              <p className="tv-setting-row-desc">
                No users match{search ? ` “${search}”` : ""}.
              </p>
            </Panel>
          ) : (
            <SideList
              listLabel="Users"
              list={users.map((user) => (
                <SideListRow
                  key={user.id}
                  selected={selectedUser?.id === user.id}
                  onSelect={() => setSelectedUserId(user.id)}
                  title={user.email}
                  sub={user.name}
                  trailing={<Badge tone="neutral">{user.tier}</Badge>}
                />
              ))}
              panel={
                selectedUser ? (
                  prefsError ? (
                    <Alert tone="danger">{prefsError}</Alert>
                  ) : !prefs ? (
                    <p className="tv-admin-access-loading">
                      <Spinner size="sm" /> Loading switches…
                    </p>
                  ) : (
                    <UserSettings
                      key={selectedUser.id}
                      user={selectedUser}
                      entries={prefs}
                      onUpdated={(updated) => {
                        // The flipped row lands at once; then the
                        // whole matrix reloads — a flip can move
                        // OTHER rows too (revoking a module hides
                        // everything that depends on it).
                        setPrefs((current) =>
                          (current ?? []).map((p) =>
                            p.id === updated.id ? updated : p,
                          ),
                        );
                        void loadPrefs(selectedUser.id, false);
                      }}
                    />
                  )
                ) : null
              }
            />
          ))}
      </div>
    </AdminShell>
  );
}

export default function AdminAccessSettingsPage() {
  return (
    <RequireAuth>
      <AccessSection />
    </RequireAuth>
  );
}
