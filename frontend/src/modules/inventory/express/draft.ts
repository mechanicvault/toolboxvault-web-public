/**
 * Express wizard (sheet row 240, 2026-11-21): the draft tool the
 * 3-step express add flow edits, and how a lookup result lands on
 * it. Ported from the input lab's demo draft and extended with the
 * fields the REAL save carries (dealer, tags, custom data, staged
 * files, the manual pick, the full schedule shape) — the payload
 * contract is the old wizard's, kept in the page's save.
 */
import type { LookupResult } from "../../catalog/api";
import type { StagedFile } from "../components/StagedPhotoPicker";
import { todayLocalIso } from "../../../lib/format";

export interface DraftPiece {
  key: string;
  name: string;
  model: string;
  msrp: string;
  image_url: string | null;
  /** A photo the user picked for this piece (row 199 parity:
   *  uploads to the saved piece after the tool is created). */
  photo_file: File | null;
  include: boolean;
}

export interface DraftManualPick {
  title: string;
  source_name: string;
  source_url: string;
}

export interface Draft {
  name: string;
  brand: string;
  /** Row 249 bookkeeping (never saved): the brand value the
   *  DEALER pick last set. While brand still equals it, a dealer
   *  change moves the brand to the new dealer; any user edit of
   *  brand clears it, and from then on only the user moves brand. */
  brand_from_dealer: string;
  /** Row 309 bookkeeping (never saved): the warranty provider /
   *  contact values the DEALER pick last prefilled. Same rule
   *  as brand_from_dealer: while a field still equals its
   *  tracker, a dealer change re-prefills it; any user edit
   *  clears the tracker and the dealer never touches it again. */
  warranty_provider_from_dealer: string;
  warranty_contact_from_dealer: string;
  model: string;
  upc: string;
  serial: string;
  category: string;
  location_id: string;
  dealer_company_id: string;
  quantity: string;
  purchase_price: string;
  purchase_date: string;
  msrp: string;
  replacement_cost: string;
  size: string;
  notes: string;
  warranty_type: string;
  warranty_months: string;
  warranty_terms: string;
  warranty_provider: string;
  warranty_contact: string;
  tag_ids: string[];
  consumable: boolean;
  business_use: boolean;
  rebuy_store: string;
  rebuy_url: string;
  rebuy_sku: string;
  rebuy_notes: string;
  sched_kind: "calibration" | "service" | "inspection" | "other";
  sched_label: string;
  sched_interval: string;
  sched_due: string;
  is_set: boolean;
  piece_count: number | null;
  pieces: DraftPiece[];
  /** Photo URLs the lookup found (display; the primary one is
   *  staged as a real file when the result is applied). */
  photos: string[];
  photo_files: StagedFile[];
  doc_files: StagedFile[];
  receipt_files: StagedFile[];
  manual_files: StagedFile[];
  manual_pick: DraftManualPick | null;
  manual_link: string;
  custom_data: Record<string, unknown>;
  specs: Record<string, string>;
  source_name: string;
  source_url: string;
  /** Field keys the AI filled (shown with an "AI" chip until edited). */
  ai: string[];
}

export const EMPTY_DRAFT: Draft = {
  name: "",
  brand: "",
  brand_from_dealer: "",
  warranty_provider_from_dealer: "",
  warranty_contact_from_dealer: "",
  model: "",
  upc: "",
  serial: "",
  category: "",
  location_id: "",
  dealer_company_id: "",
  quantity: "1",
  purchase_price: "",
  purchase_date: "",
  msrp: "",
  replacement_cost: "",
  size: "",
  notes: "",
  warranty_type: "",
  warranty_months: "",
  warranty_terms: "",
  warranty_provider: "",
  warranty_contact: "",
  tag_ids: [],
  consumable: false,
  business_use: false,
  rebuy_store: "",
  rebuy_url: "",
  rebuy_sku: "",
  rebuy_notes: "",
  sched_kind: "service",
  sched_label: "",
  sched_interval: "",
  sched_due: "",
  is_set: false,
  piece_count: null,
  pieces: [],
  photos: [],
  photo_files: [],
  doc_files: [],
  receipt_files: [],
  manual_files: [],
  manual_pick: null,
  manual_link: "",
  custom_data: {},
  specs: {},
  source_name: "",
  source_url: "",
  ai: [],
};

export function newDraft(over: Partial<Draft> = {}): Draft {
  return {
    ...EMPTY_DRAFT,
    pieces: [],
    photos: [],
    photo_files: [],
    doc_files: [],
    receipt_files: [],
    manual_files: [],
    tag_ids: [],
    custom_data: {},
    specs: {},
    ai: [],
    // Row 251: a new tool's purchase date is today (the viewer's
    // own calendar date) unless the caller overrides it.
    purchase_date: todayLocalIso(),
    ...over,
  };
}

type StrKey = {
  [K in keyof Draft]: Draft[K] extends string ? K : never;
}[keyof Draft];

/** Set one text field; a user edit clears its AI chip. */
export function setText(d: Draft, key: StrKey, value: string): Draft {
  const next = { ...d, [key]: value, ai: d.ai.filter((k) => k !== key) };
  // A brand edit that isn't the dealer-set value is the user's
  // own — the dealer no longer owns the brand field.
  if (key === "brand" && value !== d.brand_from_dealer)
    next.brand_from_dealer = "";
  // Row 309: same ownership rule for the warranty prefills.
  if (key === "warranty_provider" && value !== d.warranty_provider_from_dealer)
    next.warranty_provider_from_dealer = "";
  if (key === "warranty_contact" && value !== d.warranty_contact_from_dealer)
    next.warranty_contact_from_dealer = "";
  return next;
}

function fieldValue(r: LookupResult, key: string): string {
  const f = r.fields?.[key];
  if (!f || f.value === null || f.value === undefined) return "";
  return String(f.value);
}

let pieceSeq = 0;
export function pieceKey(): string {
  pieceSeq += 1;
  return `p${pieceSeq}`;
}

/** Land a lookup result on the draft. Never overwrites what the
 *  user typed themselves (only empty or AI-filled fields move). */
export function applyLookup(d: Draft, r: LookupResult): Draft {
  const next: Draft = { ...d, ai: [...d.ai] };
  const fill = (key: StrKey, value: string) => {
    if (!value) return;
    const cur = next[key];
    if (cur && !next.ai.includes(key)) return;
    (next as unknown as Record<string, unknown>)[key] = value;
    if (!next.ai.includes(key)) next.ai.push(key);
  };
  fill("name", fieldValue(r, "name"));
  // Row 249: brand follows the DEALER once one is picked — the AI
  // never fills or changes brand on a dealer-tagged draft; only
  // the user's own edit (or a dealer pick) sets it.
  if (!d.dealer_company_id) fill("brand", fieldValue(r, "brand"));
  fill("model", fieldValue(r, "model"));
  // Row 250: category is a user-defined field — the AI never picks
  // it, so it is not filled here at all.
  fill("size", fieldValue(r, "size"));
  fill("msrp", fieldValue(r, "msrp"));
  fill("upc", fieldValue(r, "upc"));
  fill("notes", fieldValue(r, "description"));
  if (!next.purchase_price && next.msrp) {
    next.purchase_price = next.msrp;
    next.ai.push("purchase_price");
  }
  if (r.warranty_type) fill("warranty_type", r.warranty_type);
  if (r.warranty_months != null) fill("warranty_months", String(r.warranty_months));
  if (r.warranty_terms) fill("warranty_terms", r.warranty_terms);
  const photos = [...(r.photos ?? [])];
  if (r.image_url && !photos.includes(r.image_url)) photos.unshift(r.image_url);
  if (photos.length) next.photos = photos;
  if (r.specs && Object.keys(r.specs).length) next.specs = { ...next.specs, ...r.specs };
  if (r.source_name) next.source_name = r.source_name;
  if (r.source_url) next.source_url = r.source_url;
  if (r.pieces && r.pieces.length) {
    next.is_set = true;
    next.pieces = r.pieces.map((p) => ({
      key: pieceKey(),
      name: p.name ?? "",
      model: p.model ?? "",
      msrp: p.msrp != null ? String(p.msrp) : "",
      image_url: p.image_url ?? null,
      photo_file: null,
      include: true,
    }));
  }
  if (r.piece_count != null) {
    next.piece_count = r.piece_count;
    if (r.piece_count > 1) next.is_set = true;
  }
  return next;
}

/** What the lookup result says, in one word. */
export type LookupVerdict = "hit" | "partial" | "miss" | "linkfail";

export function verdictOf(r: LookupResult): LookupVerdict {
  if (r.link_error) return "linkfail";
  if (r.partial) return "partial";
  if (fieldValue(r, "name")) return "hit";
  const anything = Object.keys(r.fields ?? {}).length > 0;
  return anything ? "partial" : "miss";
}

export function lookupName(r: LookupResult): string {
  return fieldValue(r, "name");
}
export function lookupField(r: LookupResult, key: string): string {
  return fieldValue(r, key);
}

/** The required fields (same as the real wizard): a name and a
 *  whole-number quantity of 1 or more. Row 244 (owner-directed
 *  2026-11-21): the dealer is required too whenever the dealer
 *  pick list is available — a tool cannot be entered without
 *  the dealer it came from, and the pick is what the saved
 *  tool's dealer field carries. Row 337 (owner-directed
 *  2026-11-24): the purchase price and the purchase date are
 *  required too — every tool needs what it cost and when it
 *  was bought. */
export function requiredProblems(
  d: Draft,
  dealerRequired = false,
): Record<string, string> {
  const errs: Record<string, string> = {};
  if (!d.name.trim()) errs.name = "Give the tool a name.";
  if (dealerRequired && !d.dealer_company_id)
    errs.dealer = "Pick the dealer you bought it from — every tool needs one.";
  const q = Number(d.quantity);
  if (!Number.isInteger(q) || q < 1) errs.quantity = "Quantity is a whole number, 1 or more.";
  if (!d.purchase_price.trim()) errs.purchase_price = "Add the purchase price.";
  else if (!Number.isFinite(Number(d.purchase_price)) || Number(d.purchase_price) < 0)
    errs.purchase_price = "Purchase price is a number, 0 or more.";
  if (!d.purchase_date) errs.purchase_date = "Add the purchase date.";
  return errs;
}

export function money(v: string | number | null | undefined): string {
  const n = Number(v);
  if (v === "" || v === null || v === undefined || !Number.isFinite(n)) return "";
  return n.toLocaleString("en-US", { style: "currency", currency: "USD" });
}
