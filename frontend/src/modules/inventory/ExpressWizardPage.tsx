/**
 * Add a tool — the 3-step express wizard (sheet row 240,
 * 2026-11-21). Ryan picked the input lab's "3-step express"
 * layout (Find it → Confirm → Extras) to REPLACE the old
 * step-by-step wizard, and directed the battery option removed:
 * this page adds tools only; existing batteries keep their own
 * pages. The screens are the lab's; everything under them is the
 * live machinery — the real lookup, the old wizard's save
 * contract (payload, duplicate check, staged uploads, manual
 * import, truck-account charge, share prompt, discard guard).
 */
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";

import {
  Alert,
  Button,
  Checkbox,
  FormField,
  Modal,
  Panel,
  Select,
  TextInput,
  Toggle,
  useDraftDirty,
  useToast,
  useUnsavedWorkGuard,
} from "../../components";
import { api, ApiError } from "../../lib/api";
import { useT } from "../../i18n/LocaleContext";
import {
  accountTypeLabel,
  enabledShareGroups,
  RequireAuth,
  useAuth,
  type ShareGroupState,
  type SharingOverview,
} from "../core";
import { useMyModules } from "../core/MyModules";
import {
  fetchLookupPhoto,
  importManual,
  importManualLink,
  type LookupResult,
} from "../catalog/api";
import { effectiveCustomOff, WIZARD_SECTIONS } from "./wizardDefaults";
import { uploadDraftPiecePhotos } from "./piecePhotoUpload";
import { readQuickAddSeed } from "./quickAddSeed";
import type { Tool } from "./types";
import {
  type DuplicateHit,
  type TruckWizardAgent,
  type TruckWizardContext,
} from "./wizardShared";
import {
  fileFailureToast,
  uploadStagedFiles,
  type StagedFile,
} from "./components/StagedPhotoPicker";
import "./express/express.css";
import { newDraft, requiredProblems, type Draft } from "./express/draft";
import { LookupStrip } from "./express/LookupStrip";
import {
  BasicsFields,
  FieldPrefsButton,
  LookupStatus,
  MatchesList,
  PiecesEditor,
  SectionFields,
  useFieldDefs,
  useLabPrefs,
  useSectionLabel,
} from "./express/shared";
import { useApplied } from "./express/useApplied";
import { useLabLookup } from "./express/useLabLookup";
import { money } from "./format";

const STEPS = ["Find it", "Confirm", "Extras"];

let stagedSeq = 0;
function stageFile(file: File): StagedFile {
  stagedSeq += 1;
  return {
    id: `express-${Date.now()}-${stagedSeq}`,
    file,
    previewUrl: URL.createObjectURL(file),
    status: "staged",
    progress: 0,
  };
}

export default function ExpressWizardPage() {
  const t = useT();
  const navigate = useNavigate();
  const location = useLocation();
  const { toast } = useToast();
  const { user } = useAuth();
  const prefs = useLabPrefs();
  const { defs, refresh: refreshDefs } = useFieldDefs();
  const lk = useLabLookup();
  const [draft, setDraft] = useState<Draft>(() =>
    newDraft({
      location_id: prefs.defaultLocation,
      dealer_company_id: prefs.defaultDealer,
      // Row 246: shop accounts buy for the business by default —
      // Business use starts checked (the user can uncheck it).
      business_use: (user?.account_types ?? []).includes("shop_company"),
    }),
  );
  const applied = useApplied(lk, setDraft);
  const [step, setStep] = useState(0);
  // Row 450 (owner, 2026-11-29): the "How finding a tool works"
  // guidance sits behind this toggle — the wizard opens straight
  // at the work with the guidance hidden, and the switch in the
  // header brings the full guidance back. The choice persists
  // per browser, like the site's other view preferences.
  const [showGuide, setShowGuide] = useState<boolean>(() => {
    try {
      return localStorage.getItem("tv-wizard-guide") === "1";
    } catch {
      return false;
    }
  });
  const flipGuide = (on: boolean) => {
    setShowGuide(on);
    try {
      localStorage.setItem("tv-wizard-guide", on ? "1" : "0");
    } catch {
      /* the toggle still works for this visit */
    }
  };
  // Row 274 (owner, 2026-11-22): "Gather Full Tool details"
  // runs the deep lookup and, when it lands, moves the user
  // to step 2 on its own — no second click on the result.
  const [gatherAdvance, setGatherAdvance] = useState(false);
  const extrasGridRef = useRef<HTMLDivElement | null>(null);
  /* Row 268 (owner, 2026-11-22): pack the Extras boxes upward
   * with no dead space — the grid runs on 1px rows (see
   * express.css), so each panel gets a row span measured from
   * its real height (+16px of spacing) and dense flow pulls
   * it up against the box above. Re-measured whenever a box's
   * content changes height (staged files, opened folds). */
  useLayoutEffect(() => {
    const grid = extrasGridRef.current;
    if (!grid || step !== 2) return;
    const pack = () => {
      for (const child of Array.from(grid.children) as HTMLElement[]) {
        const h = child.getBoundingClientRect().height;
        child.style.gridRowEnd = `span ${Math.max(1, Math.ceil(h + 16))}`;
      }
    };
    pack();
    const ro = new ResizeObserver(pack);
    const watch = () => {
      ro.disconnect();
      ro.observe(grid);
      for (const child of Array.from(grid.children)) ro.observe(child);
    };
    watch();
    const mo = new MutationObserver(() => {
      pack();
      watch();
    });
    mo.observe(grid, { childList: true });
    return () => {
      ro.disconnect();
      mo.disconnect();
    };
  }, [step, draft]);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [uploadingFiles, setUploadingFiles] = useState(false);
  const busyRef = useRef(false);
  const failedFileNames = useRef<string[] | null>(null);
  const [duplicate, setDuplicate] = useState<DuplicateHit[]>([]);
  const [dealersAvailable, setDealersAvailable] = useState(false);
  // Row 301: whether the Find-it strip's dealer pick list
  // loaded — the photo search gates on it like the strip's
  // own submit does.
  const [stripDealersOk, setStripDealersOk] = useState(true);
  const label = useSectionLabel();

  /* ---- discard guard (row 234: the centered warning) -------- */
  const serialized = useMemo(
    () =>
      JSON.stringify({
        ...draft,
        photo_files: draft.photo_files.map((f) => `${f.file.name}:${f.file.size}`),
        doc_files: draft.doc_files.map((f) => `${f.file.name}:${f.file.size}`),
        receipt_files: draft.receipt_files.map((f) => `${f.file.name}:${f.file.size}`),
        manual_files: draft.manual_files.map((f) => `${f.file.name}:${f.file.size}`),
        pieces: draft.pieces.map((p) => ({
          ...p,
          photo_file: p.photo_file ? `${p.photo_file.name}:${p.photo_file.size}` : null,
        })),
      }),
    [draft],
  );
  const dirty = useDraftDirty(serialized, true);
  const guard = useUnsavedWorkGuard(dirty, "/inventory");

  /* ---- the dealer pick (row 242/249) -------------------------- */
  // Picking a dealer also sets the brand to the dealer's
  // manufacturer name — unless the user typed a brand
  // themselves. The pick replaces an empty, AI-filled, or
  // previously dealer-set brand. Shared by the strip's pick
  // handler and the Quick Add seed (row 301) so both apply a
  // dealer in exactly the same way.
  const applyDealerPick = (
    company: { id: string; name: string; kind: string } | null,
  ) => {
    const candidate =
      company && company.kind === "manufacturer" ? company.name : "";
    setDraft((d) => {
      const next = { ...d, dealer_company_id: company?.id ?? "" };
      if (
        company &&
        (d.brand.trim() === "" ||
          d.ai.includes("brand") ||
          d.brand === d.brand_from_dealer)
      ) {
        next.brand = candidate;
        next.brand_from_dealer = candidate;
        next.ai = d.ai.filter((f) => f !== "brand");
      }
      return next;
    });
  };

  /* ---- Quick Add seed (name and/or one photo) ---------------- */
  const seedRef = useRef(false);
  useEffect(() => {
    if (seedRef.current) return;
    seedRef.current = true;
    const seed = readQuickAddSeed(location.state);
    if (!seed) return;
    // Row 301: the widget's dealer pick applies first, so the
    // search below runs with the dealer already on the draft.
    if (seed.dealer) applyDealerPick(seed.dealer);
    if (seed.photo) {
      const file = seed.photo;
      setDraft((d) => ({ ...d, photo_files: [...d.photo_files, stageFile(file)] }));
      void lk.identify(file);
    } else if (seed.model) {
      // The widget's model / part number runs the same lookup
      // the strip's submit runs (barcode and link shapes too).
      const m = seed.model;
      const brand =
        seed.dealer && seed.dealer.kind === "manufacturer"
          ? seed.dealer.name
          : "";
      if (/^\d{12,14}$/.test(m)) void lk.run({ upc: m });
      else if (/^https?:\/\//i.test(m)) void lk.run({ link: m });
      else void lk.run({ brand, model: m });
    } else if (seed.name) {
      void lk.byName(seed.name);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  /* ---- truck-account charge (the old wizard's block) --------- */
  const myModules = useMyModules();
  const truckModuleOn = myModules.has("truck_accounts");
  const truckCompanyId = draft.dealer_company_id;
  const truckPrice = draft.purchase_price;
  const [truckCtx, setTruckCtx] = useState<TruckWizardContext | null>(null);
  const [truckYes, setTruckYes] = useState(false);
  const [truckAmount, setTruckAmount] = useState("");
  const [truckAccountId, setTruckAccountId] = useState("");
  const [truckAgentKey, setTruckAgentKey] = useState("");
  const truckAgentKeyOf = (a: TruckWizardAgent) =>
    a.agent_user_id ?? a.private_agent_id ?? "";
  const truckAgents = truckCtx?.agents ?? [];
  const selectedTruckAgent =
    truckAgents.find((a) => truckAgentKeyOf(a) === truckAgentKey) ?? null;
  const truckActiveAccounts = selectedTruckAgent
    ? selectedTruckAgent.active_accounts
    : (truckCtx?.active_accounts ?? []);

  useEffect(() => {
    setTruckYes(false);
    setTruckAmount("");
    setTruckAccountId("");
    setTruckAgentKey("");
    setTruckCtx(null);
    if (!truckModuleOn || !truckCompanyId) return;
    let live = true;
    api<TruckWizardContext>(
      `/truck-accounts/wizard-context?company_id=${encodeURIComponent(truckCompanyId)}`,
    )
      .then((ctx) => {
        if (!live) return;
        setTruckCtx(ctx);
        const agents = ctx.agents ?? [];
        const def = agents.find((a) => a.is_default) ?? agents[0];
        if (def) setTruckAgentKey(def.agent_user_id ?? def.private_agent_id ?? "");
      })
      .catch(() => {
        if (live) setTruckCtx(null);
      });
    return () => {
      live = false;
    };
  }, [truckCompanyId, truckModuleOn]);

  function truckChargeValid(): boolean {
    if (!truckYes) return true;
    const amount = Number(truckAmount);
    const price = Number(truckPrice);
    return (
      Number.isFinite(amount) &&
      amount > 0 &&
      Number.isFinite(price) &&
      amount <= price
    );
  }

  function truckPayload(): {
    amount: number;
    account_id: string | null;
    agent_user_id: string | null;
    private_agent_id: string | null;
  } | null {
    if (!truckYes) return null;
    return {
      amount: Number(truckAmount),
      account_id: truckAccountId || null,
      agent_user_id: selectedTruckAgent?.agent_user_id ?? null,
      private_agent_id: selectedTruckAgent?.private_agent_id ?? null,
    };
  }

  function renderTruckCharge() {
    const price = Number(truckPrice);
    if (!dealersAvailable || !truckCtx || !truckCompanyId || !(price > 0))
      return null;
    const dealerName = truckCtx.company_name;
    const active = truckActiveAccounts;
    const newAgentName = selectedTruckAgent
      ? selectedTruckAgent.name
      : truckCtx.new_account_agent_name;
    return (
      <Panel title={t("wizard.truckQuestion").replace("{dealer}", dealerName)}>
        <div className="lab-stack">
          <Checkbox
            name="ex-truck-charge"
            label={t("wizard.truckQuestion").replace("{dealer}", dealerName)}
            checked={truckYes}
            onChange={(e) => {
              setTruckYes(e.target.checked);
              if (e.target.checked) {
                setTruckAmount(truckPrice);
                if (active.length === 1) setTruckAccountId(active[0].id);
              }
            }}
          />
          {truckYes && (
            <>
              {truckAgents.length > 1 && (
                <FormField label={t("wizard.truckWhichAgent")} htmlFor="ex-truck-agent">
                  <Select
                    id="ex-truck-agent"
                    value={truckAgentKey}
                    onChange={(e) => {
                      setTruckAgentKey(e.target.value);
                      setTruckAccountId("");
                    }}
                  >
                    {truckAgents.map((a) => (
                      <option key={truckAgentKeyOf(a)} value={truckAgentKeyOf(a)}>
                        {a.name}
                        {a.is_preferred ? " ★" : ""}
                      </option>
                    ))}
                  </Select>
                </FormField>
              )}
              {active.length > 1 && (
                <FormField label={t("wizard.truckWhich")} htmlFor="ex-truck-account">
                  <Select
                    id="ex-truck-account"
                    value={truckAccountId}
                    onChange={(e) => setTruckAccountId(e.target.value)}
                  >
                    <option value="">—</option>
                    {active.map((a) => (
                      <option key={a.id} value={a.id}>
                        {t("wizard.truckAccountOption")
                          .replace("{agent}", a.agent_name)
                          .replace("{balance}", money(a.balance))}
                      </option>
                    ))}
                  </Select>
                </FormField>
              )}
              <FormField
                label={t("wizard.truckAmount")}
                htmlFor="ex-truck-amount"
                error={!truckChargeValid() ? t("wizard.truckAmountInvalid") : undefined}
              >
                <TextInput
                  id="ex-truck-amount"
                  type="number"
                  min="0"
                  step="any"
                  invalid={!truckChargeValid()}
                  value={truckAmount}
                  onChange={(e) => setTruckAmount(e.target.value)}
                />
              </FormField>
              {truckChargeValid() && (
                <p className="lab-muted lab-small">
                  {active.length > 0
                    ? t("wizard.truckWillCharge")
                        .replace("{amount}", money(truckAmount))
                        .replace("{dealer}", dealerName)
                    : newAgentName
                      ? t("wizard.truckWillOpenAgent")
                          .replace("{amount}", money(truckAmount))
                          .replace("{dealer}", dealerName)
                          .replace("{agent}", newAgentName)
                      : t("wizard.truckWillOpen")
                          .replace("{amount}", money(truckAmount))
                          .replace("{dealer}", dealerName)}
                </p>
              )}
              {truckCtx.invited_exists && (
                <p className="lab-muted lab-small">{t("wizard.truckInvitedNote")}</p>
              )}
            </>
          )}
        </div>
      </Panel>
    );
  }

  /* ---- save --------------------------------------------------- */
  // Rows 275/276 (owner, 2026-11-22): custom fields are on
  // or off ONE BY ONE — the forms show only the fields that
  // are on (a required field is always on: it leaves the
  // user no real choice, the old wizard's rule).
  const customOffSet = useMemo(
    () =>
      effectiveCustomOff(
        { sections: prefs.sections, custom_off: prefs.customOff },
        defs.map((d) => d.id),
      ),
    [prefs.sections, prefs.customOff, defs],
  );
  const visibleDefs = useMemo(
    () => defs.filter((d) => d.required || !customOffSet.has(d.id)),
    [defs, customOffSet],
  );
  // Row 309: the Extras sections are exactly the user's
  // chosen sections — custom fields are NOT an Extras section
  // any more (they live on the Basics step).
  const sections = useMemo(
    () => new Set(prefs.sections),
    [prefs.sections],
  );

  function confirmOk(): boolean {
    // Row 244: the dealer pick is required whenever the dealer
    // pick list loaded (dealersAvailable) — the save cannot
    // proceed without it, and the pick is the saved tool's
    // dealer. When the list can't load (dealers module off)
    // there is nothing to pick from and the save omits the
    // field entirely, as before.
    const e = requiredProblems(draft, dealersAvailable);
    setErrors(e);
    return !Object.keys(e).length;
  }

  async function save(force = false) {
    if (busyRef.current) return;
    if (!confirmOk()) {
      setStep(1);
      return;
    }
    if (!truckChargeValid()) {
      setStep(1);
      setError(t("wizard.truckAmountInvalid"));
      return;
    }
    if (sections.has("custom")) {
      const missing = defs.filter((def) => {
        if (!def.required) return false;
        const v = draft.custom_data[def.id];
        return (
          v === null ||
          v === undefined ||
          v === "" ||
          (def.field_type === "boolean" && v !== true && v !== false)
        );
      });
      if (missing.length > 0) {
        setStep(2);
        setError(`${missing[0].label} is required.`);
        return;
      }
    }
    busyRef.current = true;
    setBusy(true);
    setError("");
    const inc = (key: string) => sections.has(key);
    const cleanList = (list: string[]) =>
      list.map((v) => v.trim()).filter((v, i, all) => v && all.indexOf(v) === i);
    /* Row 266 (owner, 2026-11-22): one model number and one
     * serial number per item — no extras are collected. */
    const modelNumbers = cleanList([draft.model]);
    const serialNumbers = cleanList([draft.serial]);
    const payload: Record<string, unknown> = {
      name: draft.name.trim(),
      brand: draft.brand.trim(),
      model: modelNumbers[0] ?? "",
      serial_number: serialNumbers[0] ?? "",
      model_numbers: modelNumbers,
      serial_numbers: serialNumbers,
      category: draft.category.trim(),
      location_id: draft.location_id || null,
      notes: inc("notes") ? draft.notes : "",
      purchase_price: draft.purchase_price === "" ? null : draft.purchase_price,
      purchase_date: draft.purchase_date === "" ? null : draft.purchase_date,
      replacement_cost: inc("costs")
        ? draft.replacement_cost === ""
          ? null
          : draft.replacement_cost
        : null,
      msrp: inc("costs") ? (draft.msrp === "" ? null : draft.msrp) : null,
      warranty_months: inc("warranty")
        ? draft.warranty_months === ""
          ? null
          : Number(draft.warranty_months)
        : null,
      warranty_provider: inc("warranty") ? draft.warranty_provider.trim() : "",
      warranty_contact: inc("warranty") ? draft.warranty_contact.trim() : "",
      warranty_terms: inc("warranty") ? draft.warranty_terms.trim() : "",
      warranty_type: inc("warranty")
        ? draft.warranty_type === ""
          ? null
          : draft.warranty_type
        : null,
      quantity: Number(draft.quantity) || 1,
      upc: draft.upc.trim(),
      size: inc("size") ? draft.size.trim() : "",
      consumable: inc("usage") ? draft.consumable : false,
      business_use: draft.business_use,
      rebuy_store: inc("usage") ? draft.rebuy_store.trim() : "",
      rebuy_url: inc("usage") ? draft.rebuy_url.trim() : "",
      rebuy_sku: inc("usage") ? draft.rebuy_sku.trim() : "",
      rebuy_notes: inc("usage") ? draft.rebuy_notes.trim() : "",
      is_set: draft.is_set,
      tag_ids: inc("tags") ? draft.tag_ids : [],
      // Rows 275/276: a switched-off custom field saves
      // nothing — its input was never shown.
      custom_data: inc("custom")
        ? Object.fromEntries(
            Object.entries(draft.custom_data).filter(([k]) =>
              visibleDefs.some((d) => d.id === k),
            ),
          )
        : {},
    };
    if (dealersAvailable) {
      payload.dealer_company_id = draft.dealer_company_id || null;
    }
    const truck = truckPayload();
    if (truck) payload.truck_charge = truck;
    // Row 325: when this tool's details came from a lookup,
    // saving is the user's acceptance of that result's data —
    // the server credits it toward library admission when
    // the result's source was a third party.
    if (lk.result?.job_id) payload.lookup_job_id = lk.result.job_id;
    if (draft.is_set) {
      payload.pieces = draft.pieces
        .filter((p) => p.include)
        .map((p, i) => ({
          kind: "core" as const,
          name: p.name.trim(),
          part_number: p.model.trim(),
          serial_number: "",
          status: "present" as const,
          price: p.msrp === "" ? null : p.msrp,
          purchase_date: null,
          sort_order: i,
          photo_url: p.photo_file ? null : p.image_url || null,
        }));
    }
    if (
      inc("schedule") &&
      (draft.sched_interval.trim() || draft.sched_due || draft.sched_label.trim())
    ) {
      payload.initial_schedule = {
        kind: draft.sched_kind,
        label: draft.sched_label.trim(),
        interval_days: draft.sched_interval ? Number(draft.sched_interval) : null,
        due_date: draft.sched_due || null,
      };
    }
    try {
      const created = await api<Tool>(
        force ? "/inventory?force=true" : "/inventory",
        { method: "POST", body: JSON.stringify(payload) },
      );
      const staged: {
        kind: "photo" | "document" | "receipt" | "manual";
        files: StagedFile[];
        apply: (n: StagedFile[]) => void;
      }[] = [
        {
          kind: "photo",
          files: draft.photo_files,
          apply: (n) => setDraft((d) => ({ ...d, photo_files: n })),
        },
        {
          kind: "document",
          files: draft.doc_files,
          apply: (n) => setDraft((d) => ({ ...d, doc_files: n })),
        },
        {
          kind: "receipt",
          files: draft.receipt_files,
          apply: (n) => setDraft((d) => ({ ...d, receipt_files: n })),
        },
        {
          kind: "manual",
          files: draft.manual_files,
          apply: (n) => setDraft((d) => ({ ...d, manual_files: n })),
        },
      ];
      const failedNames: string[] = [];
      if (staged.some((s) => s.files.length > 0)) {
        setUploadingFiles(true);
        for (const group of staged) {
          if (group.files.length === 0) continue;
          const { failed } = await uploadStagedFiles(
            `/inventory/${created.id}`,
            group.kind,
            group.files,
            group.apply,
          );
          failedNames.push(...failed.map((f) => f.file.name));
        }
        setUploadingFiles(false);
      }
      if (inc("manuals") && draft.manual_pick) {
        try {
          await importManual(
            "tools",
            created.id,
            draft.manual_pick.source_url,
            draft.manual_pick.source_name,
          );
        } catch {
          failedNames.push(draft.manual_pick.title);
        }
      }
      if (inc("manuals") && draft.manual_link.trim()) {
        try {
          await importManualLink("tools", created.id, draft.manual_link.trim());
        } catch {
          failedNames.push(draft.manual_link.trim());
        }
      }
      failedFileNames.current = failedNames.length > 0 ? failedNames : null;
      if (draft.is_set) {
        await uploadDraftPiecePhotos(
          created.id,
          draft.pieces
            .filter((p) => p.include)
            .map((p) => ({
              kind: "core" as const,
              name: p.name.trim(),
              photo_file: p.photo_file,
            })),
        );
      }
      await afterCreate(created.id, created.name, created.category ?? "");
    } catch (err) {
      if (err instanceof ApiError && err.code === "possible_duplicate" && !force) {
        const existing = err.detail?.existing;
        setDuplicate(Array.isArray(existing) ? (existing as DuplicateHit[]) : []);
        return;
      }
      setError(err instanceof ApiError ? err.message : "Couldn't save the tool.");
    } finally {
      setBusy(false);
      busyRef.current = false;
    }
  }

  /* ---- after create: share prompt, then the tool's page ------- */
  const [sharePrompt, setSharePrompt] = useState<{
    id: string;
    name: string;
    category: string;
    groups: ShareGroupState[];
  } | null>(null);
  const [promptChecked, setPromptChecked] = useState<Set<string>>(new Set());
  const [promptRuleChecked, setPromptRuleChecked] = useState<Set<string>>(new Set());
  const [promptBusy, setPromptBusy] = useState(false);
  const [promptError, setPromptError] = useState<string | null>(null);

  async function afterCreate(id: string, name: string, category: string) {
    guard.disarm();
    let enabled: ShareGroupState[] = [];
    try {
      const overview = await api<SharingOverview>("/core/sharing");
      enabled = enabledShareGroups(overview);
    } catch {
      enabled = [];
    }
    if (enabled.length > 0) {
      setPromptChecked(
        new Set(
          enabled
            .filter((g) => !(g.resolved_items ?? []).some((r) => r.id === id))
            .map((g) => g.recipient_group),
        ),
      );
      setPromptRuleChecked(new Set());
      setSharePrompt({ id, name, category, groups: enabled });
    } else {
      landOnItem(id);
    }
  }

  function landOnItem(id: string) {
    navigate(`/inventory/${id}`, { replace: true });
    const failed = failedFileNames.current;
    failedFileNames.current = null;
    if (failed && failed.length > 0) {
      const { title, message } = fileFailureToast("tool", "file", failed);
      toast(message, { title, tone: "warning", duration: 12000 });
    }
  }

  function skipSharePrompt() {
    if (!sharePrompt) return;
    const { id } = sharePrompt;
    setSharePrompt(null);
    landOnItem(id);
  }

  async function confirmSharePrompt() {
    if (!sharePrompt) return;
    setPromptError(null);
    setPromptBusy(true);
    try {
      for (const group of sharePrompt.groups) {
        if (promptRuleChecked.has(group.recipient_group) && sharePrompt.category) {
          await api(`/core/sharing/${group.recipient_group}/rules`, {
            method: "POST",
            body: JSON.stringify({
              scope: "category",
              scope_value: sharePrompt.category,
              include_addons: false,
            }),
          });
        }
        if (!promptChecked.has(group.recipient_group)) continue;
        await api(`/core/sharing/${group.recipient_group}/items`, {
          method: "PUT",
          body: JSON.stringify({
            tool_ids: [...group.shared_tool_ids, sharePrompt.id],
            battery_ids: group.shared_battery_ids,
            set_choices: group.set_choices,
          }),
        });
      }
      const { id } = sharePrompt;
      setSharePrompt(null);
      landOnItem(id);
    } catch (err) {
      setPromptError(
        err instanceof ApiError
          ? err.message
          : "Couldn't update the shared list. The item itself is saved.",
      );
    } finally {
      setPromptBusy(false);
    }
  }

  /* ---- step 1 actions ------------------------------------------ */
  const useResult = (r: LookupResult) => {
    applied.useResult(r);
    const url = r.image_url ?? r.photos?.[0];
    if (url) {
      void fetchLookupPhoto(url)
        .then((file) =>
          setDraft((d) =>
            d.photo_files.some((f) => f.file.name === file.name)
              ? d
              : { ...d, photo_files: [...d.photo_files, stageFile(file)] },
          ),
        )
        .catch(() => {
          /* the save's server attach stays the fallback */
        });
    }
    setStep(1);
  };
  const onUse = () => {
    if (lk.result) useResult(lk.result);
  };
  /* Row 327: picking one of the further matches — it takes
   * the working-result seat, then applies like any Use. */
  const useMatch = (m: LookupResult) => {
    lk.promote(m);
    useResult(m);
  };
  /* Row 328: the matches list's row actions. Accept uses
   * the match's basic details and moves to the next step;
   * Full details promotes the match (when it isn't the
   * working result already) and runs the full gather,
   * which advances on its own when it lands. */
  const matches =
    lk.result && Object.keys(lk.result.fields ?? {}).length > 0
      ? [lk.result, ...lk.more]
      : [];
  const onAcceptMatch = (m: LookupResult) => {
    if (m === lk.result) onUse();
    else useMatch(m);
  };
  const onFullDetailsMatch = (m: LookupResult) => {
    if (m !== lk.result) lk.promote(m);
    setGatherAdvance(true);
    void lk.deep();
  };
  const onUseRef = useRef(onUse);
  onUseRef.current = onUse;
  // Row 307 (owner, 2026-11-23): a step change is a page
  // change — it lands at the TOP of the next step. (Clicking
  // "Add extras" used to leave the user at the bottom of the
  // Extras page, wherever the Confirm page had been scrolled
  // to.) The settled site rule: navigation always lands at
  // the top of the page.
  useEffect(() => {
    window.scrollTo(0, 0);
  }, [step]);
  // Row 274: the gather choice auto-advances when the deep
  // lookup lands; a fresh lookup or an error calls it off.
  useEffect(() => {
    if (!gatherAdvance) return;
    if (lk.phase === "done" && lk.deepDone) {
      setGatherAdvance(false);
      onUseRef.current();
    } else if (
      lk.phase === "searching" ||
      lk.phase === "identifying" ||
      lk.phase === "error" ||
      lk.phase === "idle"
    ) {
      setGatherAdvance(false);
    }
  }, [gatherAdvance, lk.phase, lk.deepDone]);
  return (
    <RequireAuth>
      <div className="lab-page">
        <div className="lab-head">
          <div>
            <h1 className="lab-title">{"Add a tool"}</h1>
            <p className="lab-muted">
              {"Find it, confirm it, extras. Never more than three screens."}
            </p>
          </div>
          <div className="lab-head-actions">
            <Toggle checked={showGuide} onChange={flipGuide} label={t("wizard.guideToggle")} />
            <FieldPrefsButton sections={prefs.sections} onChange={prefs.setSections} defs={defs} onDefsChanged={refreshDefs} customOff={prefs.customOff} onCustomOffChange={prefs.setCustomOff} />
          </div>
        </div>

        <ol className="lab-steps">
          {STEPS.map((s, i) => (
            <li key={s} className={i === step ? "is-current" : i < step ? "is-done" : ""}>
              <button type="button" disabled={i > step} onClick={() => setStep(i)}>
                <span className="lab-step-num">{i < step ? "✓" : i + 1}</span>
                {s}
              </button>
            </li>
          ))}
        </ol>

        {step === 0 && (
          <Panel
            title="Find it"
            className="lab-findit-panel"
            actions={
              /* Row 403 (owner, 2026-11-26): the AI-access
                 warning — some sites (Amazon named) ban AI
                 access, so their matches never come back; the
                 reader needs it BEFORE they search. Ryan's
                 wording, word for word. Row 409 (owner, same
                 day): the amber box blended into the theme —
                 the warning now rides the panel's TITLE ROW,
                 centered to the panel, plain text with no
                 highlighted box, a warning triangle on BOTH
                 sides of the text. */
              <span className="lab-titlewarn" role="note">
                <span className="lab-titlewarn-icon" aria-hidden="true">⚠</span>
                <span>{t("catalog.aiAccessWarning")}</span>
                <span className="lab-titlewarn-icon" aria-hidden="true">⚠</span>
              </span>
            }
          >
            {/* Row 323 (owner, 2026-11-23): the AI
                double-check warning sits in the step's
                title header — first thing under "Find it",
                above the inputs — instead of closing the
                result card where it was easy to miss. It
                shows once a lookup has filled something in,
                the same condition the card showed it under. */}
            {lk.result && (
              <p className="lab-disclaimer lab-disclaimer--instep" role="note">
                <span className="lab-disclaimer-icon" aria-hidden="true">⚠</span>
                <span>{t("catalog.aiDisclaimer")}</span>
              </p>
            )}
            <LookupStrip
              lk={lk}
              dealerId={draft.dealer_company_id}
              onDealerChange={applyDealerPick}
              onDealerAvailability={setStripDealersOk}
              onSkip={() => setStep(1)}
            />
            <div className="lab-row">
              <label className="lab-link">
                Use a photo instead
                <input
                  type="file"
                  accept="image/*"
                  className="lab-visually-hidden"
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f) {
                      // Row 301: the photo search is a match
                      // search too — no dealer, no search.
                      if (stripDealersOk && !draft.dealer_company_id) {
                        toast(t("wizard.find.dealerRequired"));
                      } else {
                        setDraft((d) => ({ ...d, photo_files: [...d.photo_files, stageFile(f)] }));
                        void lk.identify(f);
                      }
                    }
                    e.target.value = "";
                  }}
                />
              </label>
            </div>
            {/* Row 328 (owner, 2026-11-23): the results area
                is a true list — "Matches for: <part number>",
                one row per match with photo, name, source
                and set count in columns and Report / Accept /
                Full details on the right. Rows 326 (warning)
                and 327 (Find more matches) ride this list. */}
            {matches.length > 0 ? (
              <MatchesList
                lk={lk}
                matches={matches}
                onAccept={onAcceptMatch}
                onFullDetails={onFullDetailsMatch}
                onReport={(m) => lk.reportMatch(m)}
                onFindMore={() => void lk.findMore()}
                onWholeSet={(m) => void lk.run({ brand: lk.query.brand, model: m })}
              />
            ) : lk.result && lk.phase !== "deep" ? (
              <div className="lab-card lab-card--miss">
                <strong>
                  {lk.verdict === "linkfail"
                    ? "Couldn't read that page."
                    : "No match found."}
                </strong>
                {lk.verdict === "linkfail" || lk.phase !== "done" ? (
                  <p className="lab-muted lab-small">
                    Check the part number, try adding the brand, or skip the
                    lookup and type the details in.
                  </p>
                ) : lk.deepDone ? (
                  <p className="lab-muted lab-small">
                    The Full Search didn't find this one either. Check the
                    part number, try adding the brand, or skip the lookup
                    and type the details in.
                  </p>
                ) : (
                  <p className="lab-muted lab-small">
                    The Quick Search didn't find this one. Run a Full
                    Search — it digs deeper, checking the manufacturer's
                    website and more sources, and can take a little longer.
                  </p>
                )}
                <div className="lab-row">
                  {lk.verdict !== "linkfail" &&
                    lk.phase === "done" &&
                    !lk.deepDone && (
                      <Button size="sm" onClick={() => void lk.deep()}>
                        {t("catalog.matchFullDetails")}
                      </Button>
                    )}
                  <Button variant="secondary" size="sm" onClick={() => lk.reset()}>
                    Try again
                  </Button>
                </div>
              </div>
            ) : (
              <LookupStatus lk={lk} />
            )}
            {/* Row 274 (owner, 2026-11-22): the overview —
                the whole entry system explained, so a user
                knows one piece can pull a whole set.
                Row 296 (owner, 2026-11-22): it lives UNDER
                the input fields now, rebuilt as a step
                list — bright lead lines, readable text,
                real spacing; no fine print.
                Row 450 (owner, 2026-11-29): the guidance is
                behind the header's Guidance toggle — hidden
                until the user asks for it, so the wizard
                opens straight at the work. The full text
                below is unchanged. */}
            {showGuide && (
            <div className="lab-howto">
              <h3 className="lab-howto-title">How finding a tool works</h3>
              <ol className="lab-howto-steps">
                <li className="lab-howto-step">
                  <span className="lab-howto-dot" aria-hidden="true" />
                  <div>
                    <strong className="lab-howto-lead">Pick your dealer first.</strong>
                    <p>
                      Choose the dealer this tool came from. The pick tells
                      the system whose catalog to search, and it's the
                      dealer the tool is recorded under.
                    </p>
                  </div>
                </li>
                <li className="lab-howto-step">
                  <span className="lab-howto-dot" aria-hidden="true" />
                  <div>
                    <strong className="lab-howto-lead">Quick Search.</strong>
                    <p>
                      Type a part number — or paste a link to the product —
                      and press Quick Search. The system checks its library
                      and the manufacturer's website and fills in the basic
                      information for you: name, brand, price and photo, in
                      seconds.
                    </p>
                  </div>
                </li>
                <li className="lab-howto-step">
                  <span className="lab-howto-dot" aria-hidden="true" />
                  <div>
                    <strong className="lab-howto-lead">Or use a photo instead.</strong>
                    <p>
                      No part number? Snap or upload a photo of the tool
                      and the system identifies it, then looks it up the
                      same way.
                    </p>
                  </div>
                </li>
                <li className="lab-howto-step">
                  <span className="lab-howto-dot" aria-hidden="true" />
                  <div>
                    <strong className="lab-howto-lead">Your matches.</strong>
                    <p>
                      Matches appear in a list under the search box, each
                      one showing where it came from. A warning marks any
                      match that didn't come from the manufacturer.
                    </p>
                  </div>
                </li>
                <li className="lab-howto-step">
                  <span className="lab-howto-dot" aria-hidden="true" />
                  <div>
                    <strong className="lab-howto-lead">Accept.</strong>
                    <p>
                      Press Accept on the right match to use its basic
                      details and move on to the next step.
                    </p>
                  </div>
                </li>
                <li className="lab-howto-step">
                  <span className="lab-howto-dot" aria-hidden="true" />
                  <div>
                    <strong className="lab-howto-lead">Full Search.</strong>
                    <p>
                      Press Full Search when you want everything: the full
                      details, and for a set, every piece with its own part
                      number and price. It digs deeper than a Quick Search
                      and can take a little longer. If a Quick Search finds
                      no match, the page offers you a Full Search right
                      there.
                    </p>
                  </div>
                </li>
                <li className="lab-howto-step">
                  <span className="lab-howto-dot" aria-hidden="true" />
                  <div>
                    <strong className="lab-howto-lead">Find more matches.</strong>
                    <p>
                      Not the right one? Find more matches searches again
                      and adds the next match to the list — the
                      manufacturer's website is always searched first.
                    </p>
                  </div>
                </li>
                <li className="lab-howto-step">
                  <span className="lab-howto-dot" aria-hidden="true" />
                  <div>
                    <strong className="lab-howto-lead">Report.</strong>
                    <p>
                      Press Report on a match that isn't right for your
                      search. When 5 users report the same match, it stops
                      showing for everyone.
                    </p>
                  </div>
                </li>
                <li className="lab-howto-step">
                  <span className="lab-howto-dot" aria-hidden="true" />
                  <div>
                    <strong className="lab-howto-lead">One piece finds the whole set.</strong>
                    <p>
                      Enter the number from just one piece of a set and the
                      system can pull the whole set — every piece, with its
                      own part number and price — and ask whether you want
                      the whole set or just that piece.
                    </p>
                  </div>
                </li>
                <li className="lab-howto-step">
                  <span className="lab-howto-dot" aria-hidden="true" />
                  <div>
                    <strong className="lab-howto-lead">Confirm, then extras.</strong>
                    <p>
                      Check the basics on the next screen and fix anything
                      that's off, then add extras like photos, receipts
                      and warranty details before you save.
                    </p>
                  </div>
                </li>
              </ol>
            </div>
            )}
          </Panel>
        )}

        {step === 1 && (
          <div className="lab-stack">
            <Panel title="Confirm the basics">
              <BasicsFields
                draft={draft}
                onChange={setDraft}
                errors={errors}
                prefix="ex"
                onDealerAvailability={setDealersAvailable}
                defs={visibleDefs}
              />
            </Panel>
            {renderTruckCharge()}
            {draft.is_set && (
              <Panel title="Set pieces">
                <PiecesEditor draft={draft} onChange={setDraft} />
                {applied.applied && !lk.deepDone && lk.phase !== "deep" && (
                  <Button size="sm" variant="secondary" onClick={() => void lk.deep()}>
                    Get the set pieces
                  </Button>
                )}
                {/* Row 305: the finished progress bar stays
                    on Find it; it does not follow the page
                    change onto Confirm. */}
                <LookupStatus lk={lk} hideCompleted />
              </Panel>
            )}
            {duplicate.length > 0 && (
              <Panel title="You already have one like this">
                {duplicate.map((existing) => (
                  <p key={existing.id}>
                    <strong>{existing.name}</strong> — {existing.brand} {existing.model}
                    {existing.serial_number ? `, serial ${existing.serial_number}` : ""}
                    <span className="lab-muted"> (matched on the {existing.matched_on})</span>
                  </p>
                ))}
                <div className="lab-row">
                  <Button variant="secondary" onClick={() => { setDuplicate([]); void save(true); }}>
                    Add anyway
                  </Button>
                  <Button
                    variant="secondary"
                    onClick={() =>
                      guard.requestExit(() => navigate(`/inventory/${duplicate[0].id}`))
                    }
                  >
                    Open the existing one
                  </Button>
                  <Button variant="secondary" onClick={() => setDuplicate([])}>
                    Keep editing
                  </Button>
                </div>
              </Panel>
            )}
            {error && <Alert tone="danger">{error}</Alert>}
            <div className="lab-savebar">
              <Button variant="ghost" onClick={() => setStep(0)}>
                ← Back
              </Button>
              <Button
                variant="ghost"
                onClick={() => guard.requestExit(() => navigate("/inventory"))}
              >
                Cancel
              </Button>
              <span className="lab-spacer" />
              <Button
                variant="secondary"
                loading={busy}
                onClick={() => void save()}
              >
                {busy ? (uploadingFiles ? "Uploading files…" : "Saving…") : "Save now"}
              </Button>
              {prefs.sections.length > 0 && (
                <Button
                  onClick={() => {
                    if (confirmOk()) setStep(2);
                  }}
                >
                  Add extras →
                </Button>
              )}
            </div>
          </div>
        )}

        {step === 2 && (
          <div className="lab-stack">
            {/* Row 252: Extras is a grid of headed section panels —
                the site's own Panel language, two to a row, file
                sections full width — never one scattered sprawl of
                borderless blocks inside a single panel. */}
            <div className="lab-extras-grid" ref={extrasGridRef}>
              {WIZARD_SECTIONS.map((s) => s.key).filter((k) => sections.has(k)).map((k) => (
                <Panel
                  key={k}
                  title={label(k)}
                  className={
                    ["photos", "documents", "receipts", "manuals"].includes(k)
                      ? "lab-extra--wide"
                      : undefined
                  }
                >
                  <SectionFields section={k} draft={draft} onChange={setDraft} prefix="ex" />
                </Panel>
              ))}
            </div>
            {error && <Alert tone="danger">{error}</Alert>}
            <div className="lab-savebar">
              <Button variant="ghost" onClick={() => setStep(1)}>
                ← Back
              </Button>
              <Button
                variant="ghost"
                onClick={() => guard.requestExit(() => navigate("/inventory"))}
              >
                Cancel
              </Button>
              <span className="lab-spacer" />
              <Button
                loading={busy}
                onClick={() => void save()}
              >
                {busy ? (uploadingFiles ? "Uploading files…" : "Saving…") : "Save tool"}
              </Button>
            </div>
          </div>
        )}
      </div>

      <Modal
        open={sharePrompt !== null}
        onClose={skipSharePrompt}
        title="Add to your shared list?"
        footer={
          <>
            <Button variant="secondary" onClick={skipSharePrompt} disabled={promptBusy}>
              Not now
            </Button>
            <Button onClick={() => void confirmSharePrompt()} loading={promptBusy}>
              Add
            </Button>
          </>
        }
      >
        {sharePrompt && (
          <div className="lab-stack">
            <p className="lab-muted">
              You're sharing your list with{" "}
              {sharePrompt.groups.map((g) => accountTypeLabel(g.recipient_group)).join(" and ")}.
              Add “{sharePrompt.name}” to the shared items?
            </p>
            {promptError && <Alert tone="danger">{promptError}</Alert>}
            <div className="lab-stack">
              {sharePrompt.groups.map((g) => {
                const alreadyShared = (g.resolved_items ?? []).some(
                  (r) => r.id === sharePrompt.id,
                );
                const category = (sharePrompt.category ?? "").trim();
                const hasCategoryRule = (g.rules ?? []).some(
                  (r) =>
                    r.scope === "category" &&
                    r.scope_value.trim().toLowerCase() === category.toLowerCase(),
                );
                return (
                  <div key={g.recipient_group}>
                    {alreadyShared ? (
                      <p className="lab-muted lab-small">
                        Already shared with {accountTypeLabel(g.recipient_group)} —
                        one of your sharing rules covers it.
                      </p>
                    ) : (
                      <Checkbox
                        name={`ex-share-prompt-${g.recipient_group}`}
                        label={`Share with ${accountTypeLabel(g.recipient_group)}`}
                        checked={promptChecked.has(g.recipient_group)}
                        onChange={(e) =>
                          setPromptChecked((prev) => {
                            const next = new Set(prev);
                            if (e.target.checked) next.add(g.recipient_group);
                            else next.delete(g.recipient_group);
                            return next;
                          })
                        }
                      />
                    )}
                    {!alreadyShared && category && !hasCategoryRule && (
                      <div className="lab-rule-indent">
                        <Checkbox
                          name={`ex-share-prompt-rule-${g.recipient_group}`}
                          label={`Share by rule: the whole “${category}” category with ${accountTypeLabel(g.recipient_group)}, future items too`}
                          checked={promptRuleChecked.has(g.recipient_group)}
                          onChange={(e) =>
                            setPromptRuleChecked((prev) => {
                              const next = new Set(prev);
                              if (e.target.checked) next.add(g.recipient_group);
                              else next.delete(g.recipient_group);
                              return next;
                            })
                          }
                        />
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          </div>
        )}
      </Modal>
      {guard.dialog}
    </RequireAuth>
  );
}
