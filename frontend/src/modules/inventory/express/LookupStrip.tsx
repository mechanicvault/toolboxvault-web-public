/** Tool-input lab: the compact "dealer + part number + Look up"
 *  row. Row 242 (owner-directed 2026-11-21): the first box is the
 *  dealer dropdown (DealerLookupDropdown) — picking one of the
 *  user's dealer companies sets the lookup brand from it (a
 *  manufacturer's name; a retailer leaves the brand open) and
 *  tags the draft with that dealer. When the dealer pick list
 *  can't load (dealers module off), the box falls back to the
 *  plain brand input so the lookup always works. */
import { useState } from "react";

import { Button, TextInput } from "../../../components";
import { useT } from "../../../i18n/LocaleContext";
import type { DealerCompany } from "../../dealers/types";
import { DealerLookupDropdown } from "./DealerLookupDropdown";
import type { LabLookup } from "./useLabLookup";

export function LookupStrip({
  lk,
  initialBrand = "",
  initialModel = "",
  dealerId = "",
  onDealerChange,
  onDealerAvailability,
  compact,
  onSkip,
}: {
  lk: LabLookup;
  initialBrand?: string;
  initialModel?: string;
  /** The draft's dealer_company_id + its change handler (row 242). */
  dealerId?: string;
  onDealerChange?: (company: DealerCompany | null) => void;
  /** Reports whether the dealer pick list loaded, so the page
   *  can gate its other search paths (photo) the same way. */
  onDealerAvailability?: (ok: boolean) => void;
  compact?: boolean;
  onSkip?: () => void;
}) {
  const t = useT();
  const [brand, setBrand] = useState(initialBrand);
  const [model, setModel] = useState(initialModel);
  const [dealerListOk, setDealerListOk] = useState(true);
  // Row 301 (owner, 2026-11-22): no match search without a
  // dealer — while the pick list is live, submitting with no
  // dealer picked stops here and says so in plain words. When
  // the list can't load, the brand-box fallback keeps the
  // lookup working ungated (the row 244 posture).
  const [dealerError, setDealerError] = useState("");

  const brandFromDealer = (company: DealerCompany | null) => {
    setBrand(company && company.kind === "manufacturer" ? company.name : "");
  };

  return (
    <form
      className={`lab-strip ${compact ? "lab-strip--compact" : ""}`}
      onSubmit={(e) => {
        e.preventDefault();
        if (dealerListOk && !dealerId) {
          setDealerError(t("wizard.find.dealerRequired"));
          return;
        }
        setDealerError("");
        const m = model.trim();
        if (/^\d{12,14}$/.test(m)) void lk.run({ upc: m });
        else if (/^https?:\/\//i.test(m)) void lk.run({ link: m });
        else if (m) void lk.run({ brand: brand.trim(), model: m });
      }}
    >
      {dealerListOk ? (
        <DealerLookupDropdown
          value={dealerId}
          onPick={(company) => {
            brandFromDealer(company);
            if (company) setDealerError("");
            onDealerChange?.(company);
          }}
          onResolved={brandFromDealer}
          onUnavailable={() => {
            setDealerListOk(false);
            onDealerAvailability?.(false);
          }}
        />
      ) : (
        <TextInput aria-label="Brand" placeholder="Brand (Matco, Snap-on…)" value={brand} onChange={(e) => setBrand(e.target.value)} />
      )}
      <TextInput aria-label="Part number, barcode or link" placeholder="Part number, barcode or link" value={model} onChange={(e) => setModel(e.target.value)} />
      <Button type="submit" loading={lk.busy}>
        {t("catalog.quickSearch")}
      </Button>
      {onSkip && (
        <Button type="button" variant="ghost" onClick={onSkip}>
          Skip
        </Button>
      )}
      {dealerError && (
        <p className="lab-error" role="alert">
          {dealerError}
        </p>
      )}
    </form>
  );
}
