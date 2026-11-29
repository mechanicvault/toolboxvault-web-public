/**
 * Express wizard (sheet row 240): the pieces the 3-step add flow
 * is built from — the lookup card, set pieces, the basics fields
 * (the site's real pickers), the optional sections, and the
 * field-choices prefs. Ported from the input lab's shared module;
 * every demo seam (demo save, name-only file picks, browser-kept
 * prefs) is replaced by the live one (real save in the page, the
 * staged-file pickers, account wizard defaults).
 */
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";

import {
  AiWorking,
  Alert,
  Button,
  Checkbox,
  DatePicker,
  Modal,
  Select,
  TextArea,
  TextInput,
  Toggle,
} from "../../../components";
import { api } from "../../../lib/api";
import { useT } from "../../../i18n/LocaleContext";
import { useAuth } from "../../core";
import { fetchLookupPhoto, searchManuals, type LookupResult, type ManualCandidate } from "../../catalog/api";
import { DealerPicker } from "../../dealers/components/DealerFields";
import {
  effectiveCustomOff,
  parseWizardDefaults,
  WIZARD_SECTIONS,
  type WizardDefaults,
} from "../wizardDefaults";
import { BrandPicker } from "../components/BrandPicker";
import { dealerContactText } from "../components/WarrantyFields";
import { FieldSuggest } from "../components/FieldSuggest";
import { CategoryPicker } from "../components/CategoryPicker";
import { CustomFieldInput } from "../components/CustomFieldInput";
import { LocationTreePicker } from "../components/LocationTreePicker";
import { StagedFilePicker } from "../components/StagedPhotoPicker";
import type { FieldDefinition, FieldType, Tag } from "../types";
import { lookupField, lookupName, money, pieceKey, setText, verdictOf, type Draft } from "./draft";
import type { LabLookup } from "./useLabLookup";

/* ------------------------------------------------------------------ */
/* Field choices (which optional sections a user wants to see)         */
/* ------------------------------------------------------------------ */

/** The user's chosen optional sections: their account wizard
 *  defaults — the same document the old wizard's include step and
 *  the Settings page edit — so a change here lands everywhere. */
export function useLabPrefs() {
  const { user, refreshUser } = useAuth();
  const defaults = useMemo(
    () => parseWizardDefaults(user?.wizard_defaults ?? null),
    [user?.wizard_defaults],
  );
  const [local, setLocal] = useState<string[] | null>(null);
  const sections = local ?? defaults.sections;
  // Rows 275/276: the per-custom-field off list rides the
  // same document; null until the account makes a per-field
  // choice (the legacy grouped key decides until then).
  const [localOff, setLocalOff] = useState<string[] | null>(null);
  const customOff = localOff ?? defaults.custom_off;
  const saveDoc = (patch: Partial<WizardDefaults>) => {
    const doc: WizardDefaults = {
      ...defaults,
      sections,
      custom_off: customOff,
      ...patch,
    };
    void api("/core/me", {
      method: "PATCH",
      body: JSON.stringify({ wizard_defaults: doc }),
    })
      .then(() => refreshUser())
      .catch(() => {
        /* the choice still holds for this visit */
      });
  };
  const setSections = (next: string[]) => {
    setLocal(next);
    saveDoc({ sections: next });
  };
  const setCustomOff = (next: string[]) => {
    setLocalOff(next);
    saveDoc({ custom_off: next });
  };
  return {
    sections,
    setSections,
    customOff,
    setCustomOff,
    defaultLocation: defaults.location_id,
    defaultDealer: defaults.dealer_company_id,
  };
}

function slugifyFieldName(label: string): string {
  const slug = label
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "")
    .replace(/_{2,}/g, "_");
  if (!slug) return "";
  return /^[a-z]/.test(slug) ? slug : `field_${slug}`;
}

export function FieldPrefsButton({
  sections,
  onChange,
  defs,
  onDefsChanged,
  customOff,
  onCustomOffChange,
}: {
  sections: string[];
  onChange: (next: string[]) => void;
  defs?: FieldDefinition[];
  onDefsChanged?: () => void;
  /** Rows 275/276: the account's per-field off list (null =
   *  never chosen; the legacy grouped key still decides). */
  customOff?: string[] | null;
  onCustomOffChange?: (next: string[]) => void;
}) {
  const t = useT();
  const [open, setOpen] = useState(false);
  /* Row 275 (owner, 2026-11-22): a field added in this
   * window shows in this window right away — the created
   * definition is kept locally and merged with the account
   * list, so the row is on screen the moment the add lands,
   * not after a close and reopen. */
  const [addedDefs, setAddedDefs] = useState<FieldDefinition[]>([]);
  const shownDefs = [
    ...(defs ?? []),
    ...addedDefs.filter((a) => !(defs ?? []).some((d) => d.id === a.id)),
  ];
  const offSet = effectiveCustomOff(
    { sections, custom_off: customOff ?? null },
    shownDefs.map((d) => d.id),
  );
  const toggleField = (def: FieldDefinition, on: boolean) => {
    const next = new Set(offSet);
    if (on) next.delete(def.id);
    else next.add(def.id);
    onCustomOffChange?.([...next]);
  };
  /* Row 269 (owner, 2026-11-22): a custom field can be added
   * right here in this window — name it, pick its kind, and it
   * is created on the account, switched on, and ready to fill
   * in on the basics page and the extras screen. */
  const [newLabel, setNewLabel] = useState("");
  const [newType, setNewType] = useState<FieldType>("text");
  const [newOptions, setNewOptions] = useState("");
  const [adding, setAdding] = useState(false);
  const [addError, setAddError] = useState("");
  const [justAdded, setJustAdded] = useState("");
  const addCustomField = async () => {
    const label = newLabel.trim();
    if (!label || adding) return;
    const options =
      newType === "dropdown"
        ? newOptions.split("\n").map((o) => o.trim()).filter(Boolean)
        : [];
    if (newType === "dropdown" && options.length === 0) {
      setAddError("A dropdown field needs at least one choice — one per line.");
      return;
    }
    setAdding(true);
    setAddError("");
    try {
      const created = await api<FieldDefinition>("/inventory/field-definitions", {
        method: "POST",
        body: JSON.stringify({
          item_type: "tool",
          name: slugifyFieldName(label),
          label,
          field_type: newType,
          required: false,
          searchable: true,
          options,
        }),
      });
      // Rows 275/276: the new field joins the window's list
      // immediately, switched ON; the per-field off list is
      // written out explicitly so every other field keeps
      // exactly the state it had.
      setAddedDefs((prev) => [...prev, created]);
      onCustomOffChange?.([...offSet]);
      onDefsChanged?.();
      setJustAdded(label);
      setNewLabel("");
      setNewOptions("");
      setNewType("text");
    } catch {
      setAddError("That field could not be added — a field with that name may already exist.");
    } finally {
      setAdding(false);
    }
  };
  return (
    <>
      <Button variant="secondary" size="sm" onClick={() => setOpen(true)}>
        Fields I use
      </Button>
      <Modal
        open={open}
        onClose={() => setOpen(false)}
        title="Fields I use"
        footer={<Button onClick={() => setOpen(false)}>Done</Button>}
      >
        <p className="lab-muted">
          Turn off what you never fill in and it disappears from the
          extras screen. The required fields (name and quantity)
          always stay. Your choices are kept on your account and
          apply everywhere you add a tool.
        </p>
        <div className="lab-pref-list">
          {WIZARD_SECTIONS.filter((s) => s.key !== "custom").map((s) => {
            const on = sections.includes(s.key);
            return (
              <div key={s.key} className="lab-pref-row">
                <div>
                  <div className="lab-pref-label">{t(s.labelKey)}</div>
                  <div className="lab-muted lab-small">{t(s.hintKey)}</div>
                </div>
                <Toggle
                  checked={on}
                  ariaLabel={t(s.labelKey)}
                  onChange={(v) =>
                    onChange(v ? [...sections, s.key] : sections.filter((k) => k !== s.key))
                  }
                />
              </div>
            );
          })}
        </div>
        <div className="lab-addfield">
          {/* Row 295 (owner, 2026-11-22): the Your custom
              fields title wears the site's steel-tag banner,
              same as the panel and widget titles. */}
          <div className="tv-panel-header">
            <h3 className="tv-panel-title">Your custom fields</h3>
          </div>
          {/* Row 276 (owner, 2026-11-22): every custom field
              carries its OWN on/off switch here — no grouped
              "Custom fields" toggle. A required field stays
              on; it leaves the user no real choice. */}
          {shownDefs.length > 0 ? (
            <div className="lab-pref-list">
              {shownDefs.map((def) => {
                const on = def.required || !offSet.has(def.id);
                return (
                  <div key={def.id} className="lab-pref-row">
                    <div>
                      <div className="lab-pref-label">{def.label}</div>
                      <div className="lab-muted lab-small">
                        {def.required ? "Required — always on" : "Custom field"}
                      </div>
                    </div>
                    <Toggle
                      checked={on}
                      disabled={def.required}
                      ariaLabel={def.label}
                      onChange={(v) => toggleField(def, v)}
                    />
                  </div>
                );
              })}
            </div>
          ) : (
            <p className="lab-muted lab-small">None yet — add your first one below.</p>
          )}
          <div className="lab-grid lab-grid--2">
            <LabField label="New field name" htmlFor="fiu-new-label">
              <TextInput
                id="fiu-new-label"
                value={newLabel}
                onChange={(e) => setNewLabel(e.target.value)}
                placeholder="e.g. Torque spec"
              />
            </LabField>
            <LabField label="Kind" htmlFor="fiu-new-type">
              <Select
                id="fiu-new-type"
                value={newType}
                onChange={(e) => setNewType(e.target.value as FieldType)}
              >
                <option value="text">Text</option>
                <option value="number">Number</option>
                <option value="date">Date</option>
                <option value="dropdown">Dropdown (pick from a list)</option>
                <option value="boolean">Yes / no</option>
              </Select>
            </LabField>
          </div>
          {newType === "dropdown" && (
            <LabField label="Choices (one per line)" htmlFor="fiu-new-options">
              <TextArea
                id="fiu-new-options"
                rows={3}
                value={newOptions}
                onChange={(e) => setNewOptions(e.target.value)}
              />
            </LabField>
          )}
          {addError && <Alert tone="danger">{addError}</Alert>}
          {justAdded && !addError && (
            <p className="lab-muted lab-small">
              Added “{justAdded}” — it is on the basics page and the extras screen now.
            </p>
          )}
          <Button size="sm" onClick={() => void addCustomField()} loading={adding} disabled={!newLabel.trim()}>
            Add custom field
          </Button>
        </div>
      </Modal>
    </>
  );
}

/* ------------------------------------------------------------------ */
/* Custom field definitions (the user's own fields)                    */
/* ------------------------------------------------------------------ */

export function useFieldDefs() {
  const [defs, setDefs] = useState<FieldDefinition[]>([]);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    let live = true;
    api<FieldDefinition[]>("/inventory/field-definitions?item_type=tool")
      .then((d) => live && setDefs(d))
      .catch(() => live && setDefs([]));
    return () => {
      live = false;
    };
  }, [tick]);
  return { defs, refresh: () => setTick((n) => n + 1) };
}

/* ------------------------------------------------------------------ */
/* Photos found by the lookup (fetched through the server: the site's  */
/* security policy blocks other sites' images)                         */
/* ------------------------------------------------------------------ */

const photoCache = new Map<string, Promise<string>>();

export function RemotePhoto({
  url,
  alt,
  className,
}: {
  url: string | null | undefined;
  alt: string;
  className?: string;
}) {
  const [src, setSrc] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let live = true;
    setSrc(null);
    setFailed(false);
    if (!url) return;
    let p = photoCache.get(url);
    if (!p) {
      p = fetchLookupPhoto(url).then((f) => URL.createObjectURL(f));
      photoCache.set(url, p);
      p.catch(() => photoCache.delete(url));
    }
    p.then((s) => live && setSrc(s)).catch(() => live && setFailed(true));
    return () => {
      live = false;
    };
  }, [url]);
  if (!url || failed) {
    return <div className={`lab-photo lab-photo--empty ${className ?? ""}`} aria-label="No photo">🔧</div>;
  }
  if (!src) return <div className={`lab-photo lab-photo--loading ${className ?? ""}`} aria-label="Loading photo" />;
  return <img className={`lab-photo ${className ?? ""}`} src={src} alt={alt} />;
}

/* ------------------------------------------------------------------ */
/* The lookup card                                                     */
/* ------------------------------------------------------------------ */

export function AiChip() {
  return (
    <span className="lab-ai-chip" title="Filled in by the AI lookup">
      AI
    </span>
  );
}

/** Row 245 (owner-directed 2026-11-21): the full-details wait
 *  is a progress bar with a percent, not a spinner line, so the
 *  user can see it moving and working. The full pass is one
 *  server call with no progress feed, so while it runs the
 *  percent is an honest ease: it advances on a curve shaped
 *  for a big set (minutes), slows as it climbs, and holds
 *  under 100%. Row 261 (2026-11-22): when the answer lands
 *  the bar sweeps to a real 100% before the result replaces
 *  it, and the whole showing lasts at least one second —
 *  even when the library answers in a split second. The fill
 *  is driven through refs so the bar never trips the
 *  inline-style ratchet and never re-renders the form. */
export function LookupProgress({
  finishing = false,
  onFinished,
  complete = false,
  label,
}: {
  finishing?: boolean;
  onFinished?: () => void;
  /** Row 263: the finished bar — pinned at 100%, stays on
   *  screen with the result until a new lookup starts. */
  complete?: boolean;
  /** Row 333: a caller-named run — the head line and the
   *  aria label say what THIS bar is doing (the Find more
   *  matches bar reads "Searching for additional matches..")
   *  instead of the full-details wording. */
  label?: string;
}) {
  const barRef = useRef<HTMLDivElement | null>(null);
  const fillRef = useRef<HTMLDivElement | null>(null);
  const pctRef = useRef<HTMLSpanElement | null>(null);
  const mountedAt = useRef(Date.now());
  const pctNow = useRef(2);
  const finishingRef = useRef(false);
  const finishedRef = useRef(false);
  const onFinishedRef = useRef(onFinished);
  onFinishedRef.current = onFinished;

  const apply = (pct: number) => {
    pctNow.current = pct;
    if (fillRef.current) fillRef.current.style.width = `${pct}%`;
    if (pctRef.current) pctRef.current.textContent = `${pct}%`;
    if (barRef.current)
      barRef.current.setAttribute("aria-valuenow", String(pct));
  };

  useEffect(() => {
    if (complete) {
      // Row 263: a fresh mount of the finished bar (the
      // status moved to a new parent) starts pinned at 100%.
      apply(100);
      return;
    }
    const start = Date.now();
    const tick = () => {
      if (finishingRef.current) return;
      const t = (Date.now() - start) / 1000;
      apply(Math.max(2, Math.min(96, Math.round(96 * (1 - Math.exp(-t / 90))))));
    };
    apply(2);
    const id = window.setInterval(tick, 200);
    return () => window.clearInterval(id);
  }, []);

  /* Row 261: the answer has landed — sweep the bar to 100%
   * and only then hand over. The sweep is timed so the bar
   * has been up at least one second in total: a split-second
   * library answer still gets a full 0→100% run, and a slow
   * pass just gets a short completion glide. */
  useEffect(() => {
    if (!finishing) return;
    finishingRef.current = true;
    const from = pctNow.current;
    const elapsed = Date.now() - mountedAt.current;
    const duration = Math.max(240, Math.min(1000, 1000 - elapsed));
    const sweepStart = Date.now();
    const id = window.setInterval(() => {
      const p = Math.min(1, (Date.now() - sweepStart) / duration);
      const eased = 1 - (1 - p) * (1 - p);
      apply(Math.round(from + (100 - from) * eased));
      if (p >= 1) {
        window.clearInterval(id);
        if (!finishedRef.current) {
          finishedRef.current = true;
          onFinishedRef.current?.();
        }
      }
    }, 16);
    return () => window.clearInterval(id);
  }, [finishing]);
  return (
    <div
      className="lab-progress"
      role="progressbar"
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={complete ? 100 : 2}
      aria-label={label ?? (complete ? "Full details loaded" : "Getting the full details and set pieces")}
      ref={barRef}
    >
      <div className="lab-progress-head">
        <span>{label ?? (complete ? "Full details loaded." : "Getting the full details and set pieces. Big sets can take a few minutes")}</span>
        <span className="lab-progress-pct" ref={pctRef}>
          {complete ? "100%" : "2%"}
        </span>
      </div>
      <div className="lab-progress-track">
        <div className="lab-progress-fill" ref={fillRef} />
      </div>
    </div>
  );
}

export function LookupStatus({
  lk,
  hideCompleted,
}: {
  lk: LabLookup;
  /** Row 305 (owner, 2026-11-23): the finished bar belongs
   *  with the result on the Find it step — a status shown on
   *  a LATER step (the Set pieces panel on Confirm) must not
   *  carry it across the page change. The running bar still
   *  shows there while a deep pass launched from that step
   *  is in flight. */
  hideCompleted?: boolean;
}) {
  if (lk.aiConfigured === false && lk.phase === "idle")
    return <p className="lab-muted lab-small">The AI lookup is switched off on this server; you can still type everything in.</p>;
  if (lk.phase === "identifying") return <AiWorking label="Reading it" />;
  if (lk.phase === "searching") return <AiWorking label="Looking it up" />;
  if (lk.phase === "deep")
    return <LookupProgress finishing={lk.finishing} onFinished={lk.finishDeep} />;
  // Row 263: the finished bar stays with the result at 100%
  // until a new lookup starts.
  if (lk.phase === "done" && lk.deepDone)
    return hideCompleted ? null : <LookupProgress complete />;
  if (lk.phase === "error") return <p className="lab-error">{lk.error}</p>;
  return null;
}

/**
 * Row 328 (owner, 2026-11-23): the matches list — the
 * lookup results area rebuilt as a true list under the
 * dropdown and text boxes. The box is headed "Matches
 * for:" + the part number; one row per match carries its
 * photo, name, source information (with row 326's
 * not-from-the-manufacturer warning in it) and set count
 * in columns, and Report / Accept / Full details buttons
 * on the right, each with a mouseover tooltip saying what
 * it does. "Find more matches" (row 327) appends further
 * matches to this same list from its footer.
 */
export function MatchesList({
  lk,
  matches,
  onAccept,
  onFullDetails,
  onReport,
  onFindMore,
  onWholeSet,
}: {
  lk: LabLookup;
  matches: LookupResult[];
  onAccept: (m: LookupResult) => void;
  onFullDetails: (m: LookupResult) => void;
  onReport?: (m: LookupResult) => void;
  onFindMore?: () => void;
  onWholeSet?: (model: string) => void;
}) {
  const t = useT();
  const [memberAnswered, setMemberAnswered] = useState<Set<string>>(new Set());
  const partNumber =
    lk.query.model || (matches[0] ? lookupField(matches[0], "model") : "");
  const matchKey = (m: LookupResult) =>
    [lookupField(m, "brand"), lookupField(m, "model"), m.source_url ?? ""].join("|");
  return (
    <section className="lab-matches">
      <h3 className="lab-matches-title">
        {t("catalog.matchesFor")} {partNumber}
      </h3>
      <div className="lab-matches-cols" aria-hidden="true">
        <span />
        <span>{t("catalog.matchColumn")}</span>
        <span>{t("catalog.matchSourceColumn")}</span>
        <span>{t("catalog.matchSetCountColumn")}</span>
        <span />
      </div>
      {matches.map((m) => {
        const name = lookupName(m) || "(name not confirmed)";
        const verdict = verdictOf(m);
        const pieces = m.pieces ?? [];
        const setCount =
          pieces.length > 0
            ? pieces.length
            : (m.piece_count ?? 0) > 1
              ? (m.piece_count as number)
              : null;
        const key = matchKey(m);
        const msrp = lookupField(m, "msrp");
        return (
          <div key={key}>
            <div className="lab-match-row">
              <RemotePhoto
                url={m.image_url ?? m.photos?.[0]}
                alt={name}
                className="lab-match-photo"
              />
              <div className="lab-match-name">
                {verdict === "partial" && (
                  <span className="lab-pill lab-pill--warn">Partial match</span>
                )}
                {m.model_mismatch && m.found_model && (
                  <span className="lab-pill lab-pill--warn">
                    Found {m.found_model}, a close variant
                  </span>
                )}
                <div className="lab-match-name-text">{name}</div>
                <div className="lab-card-facts">
                  {[lookupField(m, "brand"), lookupField(m, "model"), lookupField(m, "size")]
                    .filter(Boolean)
                    .join(" · ")}
                  {msrp && <span className="lab-card-price">{money(msrp)}</span>}
                </div>
              </div>
              <div className="lab-match-source">
                {m.source_name && (
                  <div className="lab-small">
                    {m.source_url ? (
                      <a href={m.source_url} target="_blank" rel="noreferrer">
                        {m.source_name}
                      </a>
                    ) : (
                      m.source_name
                    )}
                  </div>
                )}
                {m.from_manufacturer === false && (
                  <div className="lab-match-warn">
                    <span aria-hidden="true">⚠</span>{" "}
                    {t("catalog.notFromManufacturer")}
                  </div>
                )}
              </div>
              <div className="lab-match-set">
                {setCount ? `${setCount} ${t("catalog.matchPiecesWord")}` : "—"}
              </div>
              <div className="lab-match-actions">
                {onReport && (
                  <Button
                    size="sm"
                    variant="secondary"
                    title={t("catalog.matchReportTip")}
                    onClick={() => onReport(m)}
                  >
                    {t("catalog.matchReport")}
                  </Button>
                )}
                <Button
                  size="sm"
                  title={t("catalog.matchAcceptTip")}
                  onClick={() => onAccept(m)}
                >
                  {t("catalog.matchAccept")}
                </Button>
                <Button
                  size="sm"
                  variant="secondary"
                  title={t("catalog.matchFullDetailsTip")}
                  onClick={() => onFullDetails(m)}
                >
                  {t("catalog.matchFullDetails")}
                </Button>
              </div>
            </div>
            {m.member_of && !memberAnswered.has(key) && onWholeSet && (
              <div className="lab-member">
                <div>
                  <strong>This is one piece of a set:</strong>{" "}
                  {m.member_of.name || m.member_of.model} ({m.member_of.model}).
                </div>
                <div className="lab-row">
                  <Button
                    size="sm"
                    onClick={() => {
                      setMemberAnswered((s) => new Set(s).add(key));
                      onWholeSet(m.member_of!.model);
                    }}
                  >
                    Add the whole set
                  </Button>
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={() => setMemberAnswered((s) => new Set(s).add(key))}
                  >
                    Just this piece
                  </Button>
                </div>
              </div>
            )}
          </div>
        );
      })}
      {lk.phase === "working" && (
        <p className="lab-muted lab-small lab-matches-note">
          Still checking in the background; this list will update.
        </p>
      )}
      {lk.phase === "deep" && (
        <LookupProgress finishing={lk.finishing} onFinished={lk.finishDeep} />
      )}
      {lk.moreBusy && (
        <div className="lab-more-progress">
          <LookupProgress label={t("catalog.searchingMoreMatches")} />
        </div>
      )}
      {onFindMore && (
        <div className="lab-matches-foot">
          {lk.moreExhausted ? (
            <p className="lab-muted lab-small">{t("catalog.noMoreMatches")}</p>
          ) : (
            <>
              <Button variant="secondary" loading={lk.moreBusy} onClick={onFindMore}>
                {t("catalog.findMoreMatches")}
              </Button>
              <p className="lab-muted lab-small">{t("catalog.findMoreMatchesHint")}</p>
            </>
          )}
        </div>
      )}
    </section>
  );
}


export function PiecesEditor({
  draft,
  onChange,
  dense,
}: {
  draft: Draft;
  onChange: (d: Draft) => void;
  dense?: boolean;
}) {
  const pieces = draft.pieces;
  const kept = pieces.filter((p) => p.include).length;
  const stated = draft.piece_count;
  const update = (key: string, patch: Partial<(typeof pieces)[number]>) =>
    onChange({ ...draft, pieces: pieces.map((p) => (p.key === key ? { ...p, ...patch } : p)) });
  return (
    <div className="lab-pieces">
      <div className="lab-pieces-head">
        <strong>
          Set pieces · {kept} of {pieces.length} selected
        </strong>
        {stated != null && stated !== pieces.length && (
          <span className="lab-pill lab-pill--warn">
            Page says {stated}; {Math.abs(stated - pieces.length)} {stated > pieces.length ? "missing" : "extra"}
          </span>
        )}
        {stated != null && stated === pieces.length && pieces.length > 0 && (
          <span className="lab-pill lab-pill--ok">Matches the stated {stated}</span>
        )}
        <span className="lab-spacer" />
        {pieces.length > 0 && (
          <>
            <Button size="sm" variant="ghost" onClick={() => onChange({ ...draft, pieces: pieces.map((p) => ({ ...p, include: true })) })}>
              All
            </Button>
            <Button size="sm" variant="ghost" onClick={() => onChange({ ...draft, pieces: pieces.map((p) => ({ ...p, include: false })) })}>
              None
            </Button>
          </>
        )}
      </div>
      {pieces.length === 0 && (
        <p className="lab-muted lab-small">
          No pieces yet. Use “Get full details + set pieces”, or add them by hand.
        </p>
      )}
      <div className={`lab-piece-list ${dense ? "lab-piece-list--dense" : ""}`}>
        {pieces.length > 0 && (
          <div className="lab-piece lab-piece--head" aria-hidden="true">
            <span />
            {!dense && <span />}
            <span>Piece name</span>
            <span className="lab-piece-model">Part number</span>
            <span>Price</span>
          </div>
        )}
        {pieces.map((p) => (
          <div key={p.key} className={`lab-piece ${p.include ? "" : "is-off"}`}>
            <Checkbox
              name={`piece-${p.key}`}
              label=""
              checked={p.include}
              onChange={(e) => update(p.key, { include: e.target.checked })}
            />
            {!dense && (
              <label className="lab-piece-photo-cell" title="Add a photo for this piece">
                <RemotePhoto url={p.photo_file ? URL.createObjectURL(p.photo_file) : p.image_url} alt={p.name} className="lab-piece-photo" />
                <span className="lab-piece-photo-cap">
                  {p.photo_file || p.image_url ? "Photo ✓" : "+ Photo"}
                </span>
                <input
                  type="file"
                  accept="image/*"
                  className="lab-visually-hidden"
                  onChange={(e) => update(p.key, { photo_file: e.target.files?.[0] ?? null })}
                />
              </label>
            )}
            <TextInput aria-label="Piece name" placeholder="Piece name" value={p.name} onChange={(e) => update(p.key, { name: e.target.value })} />
            <TextInput aria-label="Part number" placeholder="Part number" className="lab-piece-model" value={p.model} onChange={(e) => update(p.key, { model: e.target.value })} />
            <TextInput aria-label="Price" placeholder="Price" className="lab-piece-price" inputMode="decimal" value={p.msrp} onChange={(e) => update(p.key, { msrp: e.target.value })} />
          </div>
        ))}
      </div>
      <div>
        <Button
          onClick={() =>
            onChange({
              ...draft,
              is_set: true,
              pieces: [...pieces, { key: pieceKey(), name: "", model: "", msrp: "", image_url: null, photo_file: null, include: true }],
            })
          }
        >
          + Add a piece
        </Button>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Required + common fields                                            */
/* ------------------------------------------------------------------ */

/** A labeled field with the AI chip and required star. */
export function LabField({
  label,
  htmlFor,
  required,
  error,
  ai,
  hint,
  children,
}: {
  label: string;
  htmlFor?: string;
  required?: boolean;
  error?: string;
  ai?: boolean;
  hint?: string;
  children: ReactNode;
}) {
  return (
    <div className={`lab-field ${error ? "has-error" : ""}`}>
      <label className="lab-field-label" htmlFor={htmlFor}>
        {label}
        {required && <span className="lab-req" aria-hidden="true"> *</span>}
        {ai && <AiChip />}
      </label>
      {children}
      {hint && <div className="lab-muted lab-small">{hint}</div>}
      {error && (
        <div className="lab-error lab-small" role="alert">
          {error}
        </div>
      )}
    </div>
  );
}

export function BasicsFields({
  draft,
  onChange,
  errors,
  prefix,
  onDealerAvailability,
  defs,
}: {
  draft: Draft;
  onChange: (d: Draft) => void;
  errors?: Record<string, string>;
  prefix: string;
  onDealerAvailability?: (available: boolean) => void;
  defs?: FieldDefinition[];
}) {
  const id = (k: string) => `${prefix}-${k}`;
  return (
    <div className="lab-grid lab-grid--2">
      <LabField label="Name" ai={draft.ai.includes("name")} htmlFor={id("name")} required error={errors?.name}>
        <TextInput id={id("name")} value={draft.name} invalid={!!errors?.name} onChange={(e) => onChange(setText(draft, "name", e.target.value))} />
      </LabField>
      <LabField label="Dealer (bought from)" hint="The company you bought it from — used for dealer contacts and warranty help." required error={errors?.dealer}>
        <DealerPicker
          id={id("dealer")}
          label={null}
          ariaLabel="Dealer (bought from)"
          value={draft.dealer_company_id}
          onChange={(companyId) => onChange({ ...draft, dealer_company_id: companyId })}
          onAvailability={onDealerAvailability}
          onCompany={(company) => {
            // Row 249: brand matches the DEALER. A manufacturer
            // dealer's name becomes the brand — even over an
            // AI-filled brand (the AI never outranks the dealer);
            // a brand the USER typed is left alone. While the
            // brand is still the dealer-set value, switching
            // dealers moves it to the new dealer. NO dealer picked
            // (the picker's load fire, or the user untagging) never
            // touches an AI-filled or user-typed brand — it only
            // clears a brand a dealer pick itself had set.
            // Row 309: the same dealer resolution also prefills
            // the warranty provider (the dealer's name) and the
            // warranty contact (the dealer's contact info, via
            // the item forms' dealerContactText), under the same
            // ownership rule — a field still showing a previous
            // dealer's prefill, an AI fill, or nothing follows
            // the dealer; a field the user typed in never moves.
            let next = draft;
            const clearIfDealerSet = (
              field: "brand" | "warranty_provider" | "warranty_contact",
              tracker:
                | "brand_from_dealer"
                | "warranty_provider_from_dealer"
                | "warranty_contact_from_dealer",
            ) => {
              if (next[tracker] !== "" && next[field] === next[tracker])
                next = { ...setText(next, field, ""), [tracker]: "" };
            };
            if (!company) {
              clearIfDealerSet("brand", "brand_from_dealer");
              clearIfDealerSet("warranty_provider", "warranty_provider_from_dealer");
              clearIfDealerSet("warranty_contact", "warranty_contact_from_dealer");
              if (next !== draft) onChange(next);
              return;
            }
            const candidate =
              company.kind === "manufacturer" ? company.name : "";
            if (
              next.brand === next.brand_from_dealer ||
              next.brand.trim() === "" ||
              next.ai.includes("brand")
            ) {
              if (next.brand !== candidate)
                next = {
                  ...setText(next, "brand", candidate),
                  brand_from_dealer: candidate,
                };
              else if (next.brand_from_dealer !== candidate)
                next = { ...next, brand_from_dealer: candidate };
            }
            const fillFromDealer = (
              field: "warranty_provider" | "warranty_contact",
              tracker:
                | "warranty_provider_from_dealer"
                | "warranty_contact_from_dealer",
              want: string,
            ) => {
              if (next[field] === want) {
                // Already showing this dealer's value: adopt it
                // as the prefill baseline (the item forms' rule).
                if (next[tracker] !== want) next = { ...next, [tracker]: want };
                return;
              }
              if (
                next[field] === "" ||
                next[field] === next[tracker] ||
                next.ai.includes(field)
              )
                next = { ...setText(next, field, want), [tracker]: want };
            };
            fillFromDealer(
              "warranty_provider",
              "warranty_provider_from_dealer",
              company.name,
            );
            fillFromDealer(
              "warranty_contact",
              "warranty_contact_from_dealer",
              dealerContactText(company),
            );
            if (next !== draft) onChange(next);
          }}
        />
      </LabField>
      <LabField label="Brand (manufacturer)" ai={draft.ai.includes("brand")} htmlFor={id("brand")}>
        <BrandPicker id={id("brand")} value={draft.brand} onChange={(v) => onChange(setText(draft, "brand", v))} />
      </LabField>
      <LabField label="Model / part number" ai={draft.ai.includes("model")} htmlFor={id("model")}>
        <TextInput id={id("model")} value={draft.model} onChange={(e) => onChange(setText(draft, "model", e.target.value))} />
      </LabField>
      <LabField label="Category" ai={draft.ai.includes("category")} htmlFor={id("category")}>
        <CategoryPicker id={id("category")} value={draft.category} onChange={(v) => onChange(setText(draft, "category", v))} />
      </LabField>
      <LabField label="Storage location" htmlFor={id("location")}>
        <LocationTreePicker
          id={id("location")}
          value={draft.location_id || null}
          onChange={(locationId) => onChange({ ...draft, location_id: locationId ?? "" })}
        />
      </LabField>
      <LabField label="Purchase price (each)" ai={draft.ai.includes("purchase_price")} htmlFor={id("price")} required error={errors?.purchase_price}>
        <TextInput id={id("price")} inputMode="decimal" value={draft.purchase_price} invalid={!!errors?.purchase_price} onChange={(e) => onChange(setText(draft, "purchase_price", e.target.value))} />
      </LabField>
      <LabField label="Quantity" htmlFor={id("qty")} required error={errors?.quantity}>
        <TextInput id={id("qty")} inputMode="numeric" value={draft.quantity} invalid={!!errors?.quantity} onChange={(e) => onChange(setText(draft, "quantity", e.target.value))} />
      </LabField>
      <LabField label="Purchase date" htmlFor={id("pdate")} required error={errors?.purchase_date}>
        <DatePicker id={id("pdate")} value={draft.purchase_date} onChange={(v) => onChange({ ...draft, purchase_date: v })} required />
      </LabField>
      <LabField label="Serial number" htmlFor={id("serial")}>
        <TextInput id={id("serial")} value={draft.serial} onChange={(e) => onChange(setText(draft, "serial", e.target.value))} />
      </LabField>
      {/* Row 267 (owner, 2026-11-22): Size sits on the main
          input page. It is the ever-growing dropdown — the
          user's own saved sizes are offered, typing a new one
          adds it to their list for next time — and the lookup
          fills it when it finds one (draft fill already maps
          size; the AI marker shows here now). */}
      <LabField label="Size" ai={draft.ai.includes("size")} htmlFor={id("size")}>
        <FieldSuggest field="size" id={id("size")} value={draft.size} onChange={(v) => onChange(setText(draft, "size", v))} placeholder="e.g. 1/2 in drive, 10 mm" />
      </LabField>
      {/* Row 269 (owner, 2026-11-22): the user's custom fields
          show up here on the main basics page too, not only in
          the Extras custom section. Row 306 (owner,
          2026-11-23): they render BEFORE the full-width
          checkbox rows, so the first custom field packs up
          into the open cell beside Size instead of sitting
          below two full-width rows with dead space above it. */}
      {(defs ?? []).map((def) => (
        <CustomFieldInput
          key={def.id}
          def={def}
          value={draft.custom_data[def.id]}
          onChange={(value) =>
            onChange({ ...draft, custom_data: { ...draft.custom_data, [def.id]: value } })
          }
        />
      ))}
      <div className="lab-span">
        <Checkbox
          name={id("bizuse")}
          label="Business use"
          checked={draft.business_use}
          onChange={(e) => onChange({ ...draft, business_use: e.target.checked })}
        />
      </div>
      <div className="lab-span">
        <Checkbox
          name={id("isset")}
          label="This is a set (a kit with its own pieces)"
          checked={draft.is_set}
          onChange={(e) => onChange({ ...draft, is_set: e.target.checked })}
        />
      </div>
      {/* Row 309 (owner, 2026-11-23): Notes lives on the
          Basics step, not in Extras. */}
      <div className="lab-span">
        <LabField label="Notes" ai={draft.ai.includes("notes")} htmlFor={id("notes")}>
          <TextArea id={id("notes")} rows={3} value={draft.notes} onChange={(e) => onChange(setText(draft, "notes", e.target.value))} />
        </LabField>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Optional sections                                                   */
/* ------------------------------------------------------------------ */

export function useSectionLabel() {
  const t = useT();
  return (key: string) => {
    const s = WIZARD_SECTIONS.find((x) => x.key === key);
    return s ? t(s.labelKey) : key;
  };
}

/** Is this optional section already filled in? (for summaries) */
export function sectionFilled(d: Draft, key: string): boolean {
  switch (key) {
    case "numbers":
      return !!d.upc;
    case "warranty":
      return !!(d.warranty_type || d.warranty_months || d.warranty_terms || d.warranty_provider || d.warranty_contact);
    case "photos":
      return d.photos.length + d.photo_files.length > 0;
    case "documents":
      return d.doc_files.length > 0;
    case "receipts":
      return d.receipt_files.length > 0;
    case "manuals":
      return d.manual_files.length > 0 || !!d.manual_pick || !!d.manual_link.trim();
    case "size":
      return !!d.size;
    case "tags":
      return d.tag_ids.length > 0;
    case "costs":
      return !!(d.msrp || d.replacement_cost);
    case "usage":
      return d.consumable || !!d.rebuy_store || !!d.rebuy_url || !!d.rebuy_sku;
    case "schedule":
      return !!(d.sched_interval || d.sched_due || d.sched_label);
    default:
      return false;
  }
}

function TagsFields({ draft, onChange }: { draft: Draft; onChange: (d: Draft) => void }) {
  const [tags, setTags] = useState<Tag[] | null>(null);
  const [newTag, setNewTag] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    let live = true;
    api<Tag[]>("/inventory/tags")
      .then((rows) => live && setTags(rows))
      .catch(() => live && setTags([]));
    return () => {
      live = false;
    };
  }, []);
  const toggle = (tagId: string, on: boolean) =>
    onChange({
      ...draft,
      tag_ids: on ? [...draft.tag_ids, tagId] : draft.tag_ids.filter((x) => x !== tagId),
    });
  const create = async () => {
    const name = newTag.trim();
    if (!name || busy) return;
    setBusy(true);
    try {
      const tag = await api<Tag>("/inventory/tags", {
        method: "POST",
        body: JSON.stringify({ name }),
      });
      setTags((rows) => [...(rows ?? []), tag]);
      setNewTag("");
      toggle(tag.id, true);
    } catch {
      /* the name may already exist — the list above still works */
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="lab-stack">
      <div className="lab-chips">
        {(tags ?? []).map((tag) => {
          const on = draft.tag_ids.includes(tag.id);
          return (
            <button
              key={tag.id}
              type="button"
              className={`lab-chip ${on ? "is-on" : ""}`}
              onClick={() => toggle(tag.id, !on)}
            >
              {tag.name}
            </button>
          );
        })}
        {tags === null && <span className="lab-muted lab-small">Loading…</span>}
        {tags !== null && tags.length === 0 && (
          <span className="lab-muted lab-small">No tags yet — add the first one below.</span>
        )}
      </div>
      <div className="lab-row">
        <TextInput
          aria-label="New tag"
          placeholder="New tag"
          value={newTag}
          onChange={(e) => setNewTag(e.target.value)}
        />
        <Button size="sm" variant="secondary" loading={busy} onClick={() => void create()}>
          Add tag
        </Button>
      </div>
    </div>
  );
}

function ManualsFields({ draft, onChange, prefix }: { draft: Draft; onChange: (d: Draft) => void; prefix: string }) {
  const [results, setResults] = useState<ManualCandidate[] | null>(null);
  const [searching, setSearching] = useState(false);
  const [searched, setSearched] = useState(false);
  const search = async () => {
    if (searching) return;
    setSearching(true);
    try {
      const r = await searchManuals(draft.brand, draft.model);
      setResults(r.candidates.length ? r.candidates : r.links);
    } catch {
      setResults([]);
    } finally {
      setSearching(false);
      setSearched(true);
    }
  };
  return (
    <div className="lab-stack">
      {draft.manual_pick ? (
        <p className="lab-small">
          Manual picked: <strong>{draft.manual_pick.title}</strong> ({draft.manual_pick.source_name}){" "}
          <button type="button" className="lab-link" onClick={() => onChange({ ...draft, manual_pick: null })}>
            Clear
          </button>
        </p>
      ) : (
        <>
          <div className="lab-row">
            <Button size="sm" variant="secondary" loading={searching} onClick={() => void search()}>
              Find the manual
            </Button>
            {searched && results !== null && results.length === 0 && (
              <span className="lab-muted lab-small">No manual found for this brand + part number.</span>
            )}
          </div>
          {(results ?? []).map((c) => (
            <div key={c.source_url} className="lab-row">
              <span className="lab-small">
                {c.title} <span className="lab-muted">({c.source_name})</span>
              </span>
              <Button
                size="sm"
                onClick={() =>
                  onChange({
                    ...draft,
                    manual_pick: { title: c.title, source_name: c.source_name, source_url: c.source_url },
                  })
                }
              >
                Use this manual
              </Button>
            </div>
          ))}
        </>
      )}
      <LabField label="…or paste a link to the manual" htmlFor={`${prefix}-manuals-link`}>
        <TextInput
          id={`${prefix}-manuals-link`}
          value={draft.manual_link}
          onChange={(e) => onChange({ ...draft, manual_link: e.target.value })}
        />
      </LabField>
      <StagedFilePicker
        kind="manual"
        files={draft.manual_files}
        onChange={(files) => onChange({ ...draft, manual_files: files })}
      />
    </div>
  );
}

export function SectionFields({
  section,
  draft,
  onChange,
  prefix,
}: {
  section: string;
  draft: Draft;
  onChange: (d: Draft) => void;
  prefix: string;
}) {
  const id = (k: string) => `${prefix}-${section}-${k}`;
  const txt = (k: Parameters<typeof setText>[1], label: string, mode?: "decimal" | "numeric") => (
    <LabField label={label} ai={draft.ai.includes(k)} htmlFor={id(k)}>
      <TextInput id={id(k)} inputMode={mode} value={draft[k] as string} onChange={(e) => onChange(setText(draft, k, e.target.value))} />
    </LabField>
  );
  switch (section) {
    case "numbers":
      /* Row 266 (owner, 2026-11-22): one model number and one
       * serial number per item — the extra-numbers textareas
       * are gone; a second number belongs on a set piece or
       * an addon piece. The section keeps the barcode. */
      return (
        <div className="lab-grid lab-grid--2">
          {txt("upc", "Barcode / UPC")}
        </div>
      );
    case "warranty":
      return (
        <div className="lab-grid lab-grid--2">
          <LabField label="Warranty type" ai={draft.ai.includes("warranty_type")} htmlFor={id("wtype")}>
            <Select id={id("wtype")} value={draft.warranty_type} onChange={(e) => {
              // Row 309: a lifetime warranty has no term — the
              // months clear when lifetime is picked (the item
              // forms' rule), and the box below greys out.
              const v = e.target.value;
              let d = setText(draft, "warranty_type", v);
              if (v === "lifetime" && d.warranty_months !== "")
                d = setText(d, "warranty_months", "");
              onChange(d);
            }}>
              <option value="">—</option>
              <option value="lifetime">Lifetime</option>
              <option value="limited">Limited</option>
              <option value="term">Term</option>
            </Select>
          </LabField>
          {/* Row 309 (owner, 2026-11-23): the term box can only
              be typed in when the warranty type is limited or
              term; for lifetime (or no type yet) it is greyed
              out. */}
          <LabField label="Months (for a term warranty)" ai={draft.ai.includes("warranty_months")} htmlFor={id("warranty_months")}>
            <TextInput id={id("warranty_months")} inputMode="numeric" value={draft.warranty_months} disabled={draft.warranty_type !== "limited" && draft.warranty_type !== "term"} onChange={(e) => onChange(setText(draft, "warranty_months", e.target.value))} />
          </LabField>
          {txt("warranty_provider", "Who stands behind it")}
          {txt("warranty_contact", "Warranty contact")}
          {txt("warranty_terms", "Terms")}
        </div>
      );
    case "photos":
      return (
        <div className="lab-stack">
          {draft.photos.length > 0 && (
            <div className="lab-photo-row">
              {draft.photos.slice(0, 6).map((u) => (
                <RemotePhoto key={u} url={u} alt="Found photo" className="lab-thumb" />
              ))}
              <span className="lab-muted lab-small">{draft.photos.length} found by the lookup — the main one is added when you use the result</span>
            </div>
          )}
          <StagedFilePicker
            kind="photo"
            files={draft.photo_files}
            onChange={(files) => onChange({ ...draft, photo_files: files })}
          />
        </div>
      );
    case "documents":
      return (
        <StagedFilePicker
          kind="document"
          files={draft.doc_files}
          onChange={(files) => onChange({ ...draft, doc_files: files })}
        />
      );
    case "receipts":
      return (
        <StagedFilePicker
          kind="receipt"
          files={draft.receipt_files}
          onChange={(files) => onChange({ ...draft, receipt_files: files })}
        />
      );
    case "manuals":
      return <ManualsFields draft={draft} onChange={onChange} prefix={prefix} />;
    // Row 308: no "size" case — the section no longer exists
    // (Size lives on the Basics step only).
    case "tags":
      return <TagsFields draft={draft} onChange={onChange} />;
    case "costs":
      return <div className="lab-grid lab-grid--2">{txt("msrp", "List price (MSRP)", "decimal")}{txt("replacement_cost", "Replacement cost", "decimal")}</div>;
    case "usage":
      return (
        <div className="lab-stack">
          <Checkbox name={id("cons")} label="Consumable (used up in the work)" checked={draft.consumable} onChange={(e) => onChange({ ...draft, consumable: e.target.checked })} />
          {txt("rebuy_store", "Where to re-buy")}
          {txt("rebuy_url", "Re-buy link")}
          {txt("rebuy_sku", "Re-buy SKU")}
          {txt("rebuy_notes", "Re-buy notes")}
        </div>
      );
    case "schedule":
      return (
        <div className="lab-grid lab-grid--2">
          <LabField label="Kind" htmlFor={id("skind")}>
            <Select
              id={id("skind")}
              value={draft.sched_kind}
              onChange={(e) => onChange({ ...draft, sched_kind: e.target.value as Draft["sched_kind"] })}
            >
              <option value="service">Service</option>
              <option value="calibration">Calibration</option>
              <option value="inspection">Inspection</option>
              <option value="other">Other</option>
            </Select>
          </LabField>
          {txt("sched_label", "Label")}
          {txt("sched_interval", "Every (days)", "numeric")}
          <LabField label="First due date" htmlFor={id("sdue")}>
            <DatePicker id={id("sdue")} value={draft.sched_due} onChange={(v) => onChange({ ...draft, sched_due: v })} clearable />
          </LabField>
        </div>
      );
    // Row 309: no "notes" or "custom" cases — Notes and the
    // custom fields live on the Basics step only.
    default:
      return null;
  }
}
