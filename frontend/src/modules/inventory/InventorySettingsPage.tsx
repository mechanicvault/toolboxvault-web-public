import { useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { SectionPageHeader, Tabs } from "../../components";
import { HeaderArt } from "../../components/HeaderArt";
import { useT } from "../../i18n/LocaleContext";
import { RequireAuth } from "../core";
import CustomFieldsSettings from "../core/CustomFieldsSettings";
import WizardDefaultsSettings from "../core/WizardDefaultsSettings";
import ImportMatchingSettings from "./ImportMatchingSettings";
import { LocationTreePanel } from "./components/LocationTreeManager";
import { CategoriesManager, TagsManager } from "./CategoriesPage";

/**
 * Inventory Settings (sheet row 448, owner 2026-11-29): ONE
 * home for the inventory's own settings — Locations,
 * Categories, Tags, Custom Fields, Add tool defaults and
 * Import matching — as tabs on a normal tab page, reached by
 * the single "Inventory Settings" entry in the Inventory
 * page's Actions menu. Each tab body is the manager that
 * already existed for that area (the locations panel, the
 * categories/tags managers, the three settings panels), so
 * every save flow is the one those surfaces already had: a
 * change is saved from inside its own tab.
 *
 * The tab rides the URL hash (#locations, #categories, #tags,
 * #custom-fields, #wizard-defaults, #import-matching), so the
 * old /inventory#custom-fields and /inventory#wizard-defaults
 * arrivals forward straight to their tab here.
 */
const TAB_IDS = [
  "locations",
  "categories",
  "tags",
  "custom-fields",
  "wizard-defaults",
  "import-matching",
] as const;

type InventorySettingsTab = (typeof TAB_IDS)[number];

function tabFromHash(hash: string): InventorySettingsTab {
  const h = hash.replace(/^#/, "") as InventorySettingsTab;
  return TAB_IDS.includes(h) ? h : "locations";
}

export default function InventorySettingsPage() {
  return (
    <RequireAuth>
      <InventorySettingsContent />
    </RequireAuth>
  );
}

function InventorySettingsContent() {
  const t = useT();
  const location = useLocation();
  const navigate = useNavigate();
  const [active, setActive] = useState<InventorySettingsTab>(() =>
    tabFromHash(location.hash),
  );

  return (
    <>
      <SectionPageHeader
        thumb={<HeaderArt name="inventory" />}
        title={t("inventory.settingsTitle")}
      />
      <Tabs
        orderKey="tabs-inventory-settings"
        activeId={active}
        onChange={(id) => {
          setActive(id as InventorySettingsTab);
          navigate(`#${id}`, { replace: true });
        }}
        tabs={[
          {
            id: "locations",
            label: t("inventory.fact.locations"),
            content: <LocationTreePanel />,
          },
          {
            id: "categories",
            label: t("inventory.categories"),
            content: <CategoriesManager />,
          },
          {
            id: "tags",
            label: t("inventory.tags"),
            content: <TagsManager />,
          },
          {
            id: "custom-fields",
            label: t("settings.section.custom-fields"),
            content: <CustomFieldsSettings />,
          },
          {
            id: "wizard-defaults",
            label: t("settings.section.wizard-defaults"),
            content: <WizardDefaultsSettings />,
          },
          {
            id: "import-matching",
            label: t("settings.section.import-matching"),
            content: <ImportMatchingSettings />,
          },
        ]}
      />
    </>
  );
}
