import { useEffect, useRef, useState } from "react";
import {
  Alert,
  Button,
  Checkbox,
  Panel,
  useToast,
} from "../../components";
import { api, ApiError } from "../../lib/api";
import { useT } from "../../i18n/LocaleContext";
import { useAuth } from "./AuthContext";
import { DealerPicker } from "../dealers/components/DealerFields";
import { LocationTreePicker } from "../inventory/components/LocationTreePicker";
import {
  effectiveCustomOff,
  parseWizardDefaults,
  WIZARD_SECTIONS,
  type WizardDefaults,
} from "../inventory/wizardDefaults";
import type { FieldDefinition } from "../inventory/types";

const stackStyle = { display: "grid", gap: "var(--spacing)" } as const;
const checkColumnStyle = { display: "grid", gap: "0.55rem" } as const;
const hintStyle = {
  margin: 0,
  color: "var(--text-muted)",
} as const;

/**
 * Settings → Add-tool wizard defaults (Wizard Phase 1,
 * 2026-10-25): the user's Add wizard setup — which optional
 * tool sections are pre-checked on the wizard's include step,
 * and the usual storage location + usual dealer the wizard
 * pre-fills. Saved onto the ACCOUNT (PATCH /me wizard_defaults,
 * migration 0058), so the setup follows the user to every
 * device; saving an empty setup is a real save (the bare
 * minimum, explicit), distinct from never having saved.
 */
export default function WizardDefaultsSettings() {
  const t = useT();
  const { toast } = useToast();
  const { user, refreshUser } = useAuth();
  const [sections, setSections] = useState<string[]>([]);
  const [locationId, setLocationId] = useState("");
  const [dealerCompanyId, setDealerCompanyId] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  // Rows 275/276 (owner, 2026-11-22): custom fields are
  // per-field here too — the same switches as the Fields I
  // use window, never one grouped "Custom fields" choice.
  const [fieldDefs, setFieldDefs] = useState<FieldDefinition[] | null>(null);
  const [customOff, setCustomOff] = useState<Set<string> | null>(null);
  const parsedDoc = useRef<WizardDefaults | null>(null);
  useEffect(() => {
    let live = true;
    api<FieldDefinition[]>("/inventory/field-definitions?item_type=tool")
      .then((rows) => live && setFieldDefs(rows))
      .catch(() => live && setFieldDefs([]));
    return () => {
      live = false;
    };
  }, []);
  useEffect(() => {
    if (!fieldDefs || !parsedDoc.current || customOff !== null) return;
    setCustomOff(
      effectiveCustomOff(parsedDoc.current, fieldDefs.map((d) => d.id)),
    );
  }, [fieldDefs, customOff]);
  // Initialize from the account document once per user — a
  // refreshUser() after saving must not clobber in-flight edits
  // with the just-saved values (they are identical anyway, but
  // the guard keeps the form stable).
  const initializedFor = useRef<string | null>(null);
  useEffect(() => {
    if (!user || initializedFor.current === user.id) return;
    initializedFor.current = user.id;
    const parsed = parseWizardDefaults(user.wizard_defaults);
    parsedDoc.current = parsed;
    setSections(parsed.sections);
    setLocationId(parsed.location_id);
    setDealerCompanyId(parsed.dealer_company_id);
  }, [user]);

  function toggleSection(key: string, on: boolean) {
    setSections((prev) =>
      on ? [...prev, key] : prev.filter((s) => s !== key),
    );
  }

  async function onSave() {
    setBusy(true);
    setError("");
    const doc: WizardDefaults = {
      sections: WIZARD_SECTIONS.map((s) => s.key).filter(
        (k) => k !== "custom" && sections.includes(k),
      ),
      location_id: locationId,
      dealer_company_id: dealerCompanyId,
      custom_off: customOff ? [...customOff] : null,
    };
    try {
      await api("/core/me", {
        method: "PATCH",
        body: JSON.stringify({ wizard_defaults: doc }),
      });
      await refreshUser();
      toast(t("wizardDefaults.saved"), { title: "Saved", tone: "success" });
    } catch (err) {
      setError(
        err instanceof ApiError ? err.message : "Couldn't save your wizard defaults.",
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <div style={stackStyle}>
      <p style={hintStyle}>{t("wizardDefaults.intro")}</p>
      {error && <Alert tone="danger">{error}</Alert>}
      <Panel title={t("wizardDefaults.sectionsTitle")}>
        <div style={checkColumnStyle}>
          <p style={hintStyle}>{t("wizardDefaults.sectionsBody")}</p>
          {WIZARD_SECTIONS.filter((s) => s.key !== "custom").map((section) => (
            <Checkbox
              key={section.key}
              name={`wizard-default-${section.key}`}
              label={`${t(section.labelKey)}: ${t(section.hintKey)}`}
              checked={sections.includes(section.key)}
              onChange={(e) => toggleSection(section.key, e.target.checked)}
            />
          ))}
          {fieldDefs && fieldDefs.length > 0 && (
            <>
              <p style={hintStyle}>{t("wizardDefaults.customFieldsBody")}</p>
              {fieldDefs.map((def) => {
                const on = def.required || !(customOff?.has(def.id) ?? false);
                return (
                  <Checkbox
                    key={def.id}
                    name={`wizard-default-cf-${def.id}`}
                    label={def.label}
                    checked={on}
                    disabled={def.required}
                    onChange={(e) =>
                      setCustomOff((prev) => {
                        const next = new Set(prev ?? []);
                        if (e.target.checked) next.delete(def.id);
                        else next.add(def.id);
                        return next;
                      })
                    }
                  />
                );
              })}
            </>
          )}
        </div>
      </Panel>
      <Panel title={t("wizardDefaults.usualLocation")}>
        <LocationTreePicker
          id="wizard-default-location"
          value={locationId || null}
          emptyLabel={t("wizardDefaults.noLocation")}
          onChange={(id) => setLocationId(id ?? "")}
        />
      </Panel>
      <Panel title={t("wizardDefaults.usualDealer")}>
        <DealerPicker
          id="wizard-default-dealer"
          label={t("wizardDefaults.usualDealer")}
          value={dealerCompanyId}
          onChange={setDealerCompanyId}
        />
      </Panel>
      <div>
        <Button onClick={() => void onSave()} loading={busy}>
          {t("wizardDefaults.save")}
        </Button>
      </div>
    </div>
  );
}
