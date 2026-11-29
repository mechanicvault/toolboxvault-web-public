import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import {
  Alert,
  Button,
  FormField,
  Select,
  Spinner,
  TextInput,
} from "../../../components";
import { ApiError } from "../../../lib/api";
import { createPrivateCompany, getPickList, useListEntry } from "../api";
import type { DealerCompany, DealerListEntry } from "../types";
import { EMPTY_COMPANY } from "./CompanyForm";

/** The "+ Add a private company" text-button look, shared with
 *  the "Edit my list" link beside it (style by reference — the
 *  inline-style ratchet counts literals only). */
const pickerLinkStyle = {
  background: "none",
  border: "none",
  padding: "0.35rem 0 0",
  color: "var(--accent)",
  cursor: "pointer",
  fontSize: "0.85rem",
  fontWeight: 600,
  textDecoration: "none",
} as const;

const pickErrorStyle = { marginTop: "0.4rem" } as const;

const pickerFooterStyle = {
  display: "flex",
  gap: "1rem",
  flexWrap: "wrap",
  alignItems: "baseline",
} as const;

/**
 * The item dealer picker (dealers module surfaces inside inventory):
 * the user's dealer PICK LIST — the full directory, their private
 * companies, and their own list entries (owner directive,
 * 2026-10-31; the full prefilled directory for every entitled
 * account since 2026-11-22) — plus an inline
 * "add a private company" affordance. Picking a list entry mints
 * the private company from the entry's fields on the spot and
 * selects it; manual entry (the quick-add here, the Add Dealer
 * wizard) is unchanged. The dealer on an item is a TAG — who
 * made/sold this.
 *
 * Removability contract: when the dealers module is off/unassigned
 * the pick-list call 403s and this whole field hides. Callers use
 * `onAvailability` to know whether to include dealer_company_id in
 * their save payload at all — while the module is off the field is
 * ABSENT from the payload, so the stored tag is never cleared by an
 * unrelated edit.
 */
/** Row 194: the dealer is picked FIRST and the brand follows it.
 *  When the picked company is a manufacturer, its name pre-fills
 *  the brand field — but only while the field is empty or still
 *  holds the last pre-fill (`prefill.current`). A brand the user
 *  typed (or a lookup supplied) is never overwritten; retailers
 *  carry no brand, so picking one clears a stale pre-fill back to
 *  empty. The field stays freely editable either way. */
export function dealerBrandPrefill(
  company: DealerCompany | null,
  currentBrand: string,
  prefill: { current: string },
  setBrand: (value: string) => void,
) {
  const candidate =
    company && company.kind === "manufacturer" ? company.name : "";
  if (currentBrand === "" || currentBrand === prefill.current) {
    setBrand(candidate);
    prefill.current = candidate;
  } else {
    prefill.current = "";
  }
}

const _DEALER_SUFFIXES = new Set([
  "inc",
  "llc",
  "corp",
  "corporation",
  "company",
  "co",
  "ltd",
]);

function _dealerTokens(name: string): Set<string> {
  return new Set(
    name
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, " ")
      .split(" ")
      .filter((token) => token && !_DEALER_SUFFIXES.has(token)),
  );
}

/** Row 202: the dealer a lookup result points at. The lookup
 *  names the page its facts came from (and the brand it
 *  found); when those words name exactly ONE company on the
 *  user's pick list — every word of one side appearing in
 *  the other, corporate suffixes ignored, so "Matco" matches
 *  "Matco Tools" and "Snap-on" matches "Snap-on
 *  Incorporated" — that company is the pick. No match, or
 *  more than one, returns null: the field stays the user's
 *  to choose. */
export function matchDealerForLookup(
  companies: DealerCompany[] | null,
  ...names: (string | null | undefined)[]
): DealerCompany | null {
  if (!companies || companies.length === 0) return null;
  const wanted = names
    .filter((name): name is string => Boolean(name && name.trim()))
    .map(_dealerTokens)
    .filter((tokens) => tokens.size > 0);
  if (wanted.length === 0) return null;
  const matches = companies.filter((company) => {
    const companyTokens = _dealerTokens(company.name);
    if (companyTokens.size === 0) return false;
    return wanted.some(
      (tokens) =>
        [...tokens].every((token) => companyTokens.has(token)) ||
        [...companyTokens].every((token) => tokens.has(token)),
    );
  });
  return matches.length === 1 ? matches[0] : null;
}

export function DealerPicker({
  id,
  value,
  valueLabel,
  onChange,
  onAvailability,
  onCompany,
  label = "Dealer / brand company",
  ariaLabel,
  hint,
}: {
  id: string;
  value: string;
  /** Display name of the current value, when the caller already
   *  knows it (the edit forms hold the item's dealer_company_name).
   *  Deep audit F1-07: while the companies list is loading the
   *  select must still SHOW the item's real dealer, never fall
   *  back to displaying "No dealer tagged" for a tagged item. */
  valueLabel?: string;
  onChange: (companyId: string) => void;
  onAvailability?: (available: boolean) => void;
  /** The resolved company OBJECT for the current value, fired when
   *  it changes (selection, list load, inline create). Callers that
   *  need more than the id — the item forms prefill the warranty
   *  provider/contact from the dealer's own data — use this. Never
   *  fires while the companies list hasn't answered. */
  onCompany?: (company: DealerCompany | null) => void;
  /** Field caption + helper line; defaults keep the original
   *  wording for existing callers. `label={null}` renders NO
   *  caption of the picker's own — for callers that field the
   *  picker inside their own labelled field (row 306: the
   *  wizard's BasicsFields, whose "Dealer (bought from)"
   *  caption is the one the user should see; the picker's
   *  default caption doubled it). Pass `ariaLabel` with it so
   *  the select keeps an accessible name. */
  label?: string | null;
  ariaLabel?: string;
  hint?: string;
}) {
  const [companies, setCompanies] = useState<DealerCompany[] | null>(null);
  const [entries, setEntries] = useState<DealerListEntry[]>([]);
  const [unavailable, setUnavailable] = useState(false);
  const [adding, setAdding] = useState(false);
  const [newName, setNewName] = useState("");
  const [addBusy, setAddBusy] = useState(false);
  const [addError, setAddError] = useState("");
  const [usingEntry, setUsingEntry] = useState(false);
  const [pickError, setPickError] = useState("");

  useEffect(() => {
    // F1-07: the load must RESOLVE or FAIL GRACEFULLY — a hung
    // request used to leave "Loading companies…" spinning forever
    // beside a select that misreported the item's dealer. Ten
    // seconds without an answer is a failure: the field hides
    // (the unavailable path), and onAvailability(false) keeps the
    // stored tag out of the save payload, so nothing is lost.
    let live = true;
    const timeout = new Promise<never>((_, reject) =>
      setTimeout(() => reject(new Error("companies load timed out")), 10000),
    );
    Promise.race([getPickList(), timeout])
      .then((result) => {
        if (!live) return;
        setCompanies(result.companies);
        setEntries(result.entries);
        onAvailability?.(true);
      })
      .catch(() => {
        if (!live) return;
        setUnavailable(true);
        onAvailability?.(false);
      });
    return () => {
      live = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // onCompany emission: resolve the current value against the
  // loaded list whenever either moves, and fire only on a real
  // change of the resolved company (the ref holds the last id).
  const emittedCompanyRef = useRef<string | null | undefined>(undefined);
  useEffect(() => {
    if (companies === null || !onCompany) return;
    const company = companies.find((c) => c.id === value) ?? null;
    const key = company?.id ?? null;
    if (emittedCompanyRef.current !== key) {
      emittedCompanyRef.current = key;
      onCompany(company);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [companies, value]);

  async function addPrivate() {
    if (!newName.trim()) return;
    setAddBusy(true);
    setAddError("");
    try {
      const created = await createPrivateCompany({
        ...EMPTY_COMPANY,
        name: newName.trim(),
      });
      setCompanies((rows) => [...(rows ?? []), created]);
      onChange(created.id);
      setNewName("");
      setAdding(false);
    } catch (err) {
      setAddError(err instanceof ApiError ? err.message : "Couldn't add the company.");
    } finally {
      setAddBusy(false);
    }
  }

  /** Picking a list entry: mint its company (once — the backend
   *  returns the same company on later picks), fold it into the
   *  companies list, drop the spent entry, and select the company
   *  like any other pick. A failure leaves the current selection
   *  untouched and says so under the field. */
  async function pickEntry(entryId: string) {
    setUsingEntry(true);
    setPickError("");
    try {
      const company = await useListEntry(entryId);
      setCompanies((rows) =>
        rows?.some((c) => c.id === company.id) ? rows : [...(rows ?? []), company],
      );
      setEntries((rows) => rows.filter((e) => e.id !== entryId));
      onChange(company.id);
    } catch (err) {
      setPickError(
        err instanceof ApiError ? err.message : "Couldn't add that dealer.",
      );
    } finally {
      setUsingEntry(false);
    }
  }

  function handleSelect(next: string) {
    if (next.startsWith("entry:")) {
      void pickEntry(next.slice("entry:".length));
      return;
    }
    onChange(next);
  }

  if (unavailable) return null;
  // No filter box (owner ruling 2026-10-25): most users have only
  // a few dealers, so the full list is the picker — choose one, or
  // add one below. No narrowing means the list can never silently
  // hide or change the current pick either. (A current value
  // outside the list still renders via the fallback option below.)
  /* Rows 285/286 (owner, 2026-11-22): the picker's groups are
   * the Dealers page's groups — Preferred dealers (the ones
   * the user starred) first, then All Dealers: every other
   * company on the list, with the user's own list entries at
   * the end. This replaces row 270's My dealers / Other
   * dealers split the same day the preferred model replaced
   * the hide-based list. */
  const preferredDealers = (companies ?? []).filter((c) => c.is_preferred);
  const allDealers = (companies ?? []).filter((c) => !c.is_preferred);

  const body = (
    <>
      <Select
        id={id}
        value={value}
        disabled={usingEntry}
        aria-label={label === null ? ariaLabel : undefined}
        onChange={(e) => handleSelect(e.target.value)}
      >
        <option value="">No dealer tagged</option>
        {value &&
          !(companies ?? []).some((c) => c.id === value) && (
            <option value={value}>{valueLabel || "Selected company"}</option>
          )}
        {preferredDealers.length > 0 && (
          <optgroup label="Preferred dealers">
            {preferredDealers.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </optgroup>
        )}
        {(allDealers.length > 0 || entries.length > 0) && (
          <optgroup label="All Dealers">
            {allDealers.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
            {entries.map((entry) => (
              <option key={entry.id} value={`entry:${entry.id}`}>
                {entry.name}
              </option>
            ))}
          </optgroup>
        )}
      </Select>
      {pickError && (
        <div style={pickErrorStyle}>
          <Alert tone="danger">{pickError}</Alert>
        </div>
      )}
      {companies === null ? (
        <p style={{ color: "var(--text-muted)", fontSize: "0.85rem", margin: "0.35rem 0 0" }}>
          <Spinner size="sm" /> Loading companies…
        </p>
      ) : adding ? (
        <div style={{ display: "grid", gap: "0.4rem", marginTop: "0.4rem" }}>
          <TextInput
            value={newName}
            onChange={(e) => setNewName(e.target.value)}
            placeholder="New dealer name"
            aria-label="New dealer name"
          />
          {addError && <Alert tone="danger">{addError}</Alert>}
          <div style={{ display: "flex", gap: "0.5rem" }}>
            <Button type="button" size="sm" onClick={() => void addPrivate()} loading={addBusy}>
              Add dealer
            </Button>
            <Button
              type="button"
              size="sm"
              variant="secondary"
              onClick={() => setAdding(false)}
            >
              Cancel
            </Button>
          </div>
        </div>
      ) : (
        <div style={pickerFooterStyle}>
          <button
            type="button"
            onClick={() => setAdding(true)}
            style={{
              background: "none",
              border: "none",
              padding: "0.35rem 0 0",
              color: "var(--accent)",
              cursor: "pointer",
              fontSize: "0.85rem",
              fontWeight: 600,
            }}
          >
            + Add dealer
          </button>
          <Link to="/dealers" style={pickerLinkStyle}>
            Edit my list
          </Link>
        </div>
      )}
    </>
  );
  // Row 306: label={null} renders the picker bare — the
  // caller's own field caption is the one that shows.
  if (label === null) return body;
  // The body rides as an array child so FormField leaves it
  // un-cloned, exactly as the old inline children behaved.
  return (
    <FormField label={label} htmlFor={id} hint={hint}>
      {[body]}
    </FormField>
  );
}
