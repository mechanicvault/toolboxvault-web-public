import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import {
  Alert,
  AttachmentViewer,
  Badge,
  Button,
  DatePicker,
  FormField,
  formGridStyle,
  Panel,
  Select,
  TextInput,
  type ViewableAttachment,
} from "../../../components";
import { buttonClasses } from "../../../components/Button";
import { api, ApiError } from "../../../lib/api";
import {
  acceptForKind,
  attachmentFileError,
  uploadAttachmentFile,
  type AttachmentKind,
} from "./photoTransfer";
import { todayLocalIso } from "../../../lib/format";
import { type DictKey } from "../../../i18n/dictionaries";
import { useT } from "../../../i18n/LocaleContext";
import {
  REPAIR_STATE_LABELS,
  REPAIR_STATE_TONES,
} from "../../maintenance/format";
import {
  DealerPicker,
  dealerBrandPrefill,
} from "../../dealers/components/DealerFields";
import { money } from "../format";
import type { AttachedToolRef, SetPiece, Tool } from "../types";
import { AttachmentDeleteControl } from "./AttachmentList";
import { AddFiles } from "./AddFiles";

const PIECE_STATUSES = ["present", "missing", "sold", "removed"] as const;

const PIECE_STATUS_LABEL_KEYS: Record<(typeof PIECE_STATUSES)[number], DictKey> = {
  present: "wizard.pieceStatus.present",
  missing: "wizard.pieceStatus.missing",
  sold: "wizard.pieceStatus.sold",
  removed: "wizard.pieceStatus.removed",
};

interface PieceFormState {
  name: string;
  part_number: string;
  serial_number: string;
  price: string;
  purchase_date: string;
  /* Row 394: the addon form's own brand + dealer — an addon
   * may come from a different dealer under a different brand
   * than the set itself. The core form ignores both. */
  brand: string;
  dealer_company_id: string;
}

function emptyPiece(): PieceFormState {
  return {
    name: "",
    part_number: "",
    serial_number: "",
    price: "",
    /* A new piece starts on today (owner's date rule, 2026-11-04);
     * editing a piece loads its saved date instead. */
    purchase_date: todayLocalIso(),
    brand: "",
    dealer_company_id: "",
  };
}

function countLabel(count: number, noun: string): string {
  return `${count} ${noun}${count === 1 ? "" : "s"}`;
}

/**
 * The set structure on a set's detail page: core pieces, addon
 * pieces (each may carry its own price — a core piece's price is
 * the piece's own figure and never joins the set's totals), and
 * standalone tools attached as addons. Add-piece / add-addon /
 * attach-existing / detach / status changes all live here; totals
 * come from the backend's resolve_set_members so the page never
 * re-derives set math.
 *
 * Layout (row 226, owner 2026-11-20): headed sections over true
 * lists — a header row with the facts spread in columns, the
 * Main list treatment — never one flowing box of content.
 */
export function SetPanel({
  tool,
  onChanged,
}: {
  tool: Tool;
  onChanged: () => void;
}) {
  const t = useT();
  const [error, setError] = useState("");
  const [addingKind, setAddingKind] = useState<"core" | "addon" | null>(null);
  const [pieceForm, setPieceForm] = useState<PieceFormState>(emptyPiece);
  const [pieceBusy, setPieceBusy] = useState(false);
  // Row 424 (owner, 2026-11-26): the ADDON add form carries a
  // photo and a receipt picker — the files are picked while
  // adding and upload to the new piece on save (they then show
  // in the set's Photos / Receipts areas via the row 420
  // aggregation). Drafts live only while the form is open.
  const [piecePhotoFile, setPiecePhotoFile] = useState<File | null>(null);
  const [pieceReceiptFile, setPieceReceiptFile] = useState<File | null>(null);
  const [pieceDocumentFile, setPieceDocumentFile] = useState<File | null>(null);

  function clearPieceFiles() {
    setPiecePhotoFile(null);
    setPieceReceiptFile(null);
    setPieceDocumentFile(null);
  }

  function pickPieceFile(
    kind: AttachmentKind,
    file: File | null,
    input: HTMLInputElement,
  ) {
    if (!file) return;
    const problem = attachmentFileError(kind, file);
    if (problem) {
      setError(problem);
      input.value = "";
      return;
    }
    if (kind === "photo") setPiecePhotoFile(file);
    else if (kind === "receipt") setPieceReceiptFile(file);
    else setPieceDocumentFile(file);
  }
  /* Row 394: the addon form's dealer picker availability (the
   * DealerFields contract: no answer from the dealers module,
   * no dealer field in the save payload) and the brand
   * pre-fill tracker (row 194: a brand already on the form is
   * the user's own and is never overwritten by a dealer pick). */
  const [dealersAvailable, setDealersAvailable] = useState(false);
  const brandPrefillRef = useRef("");
  const [attachOpen, setAttachOpen] = useState(false);
  const [candidates, setCandidates] = useState<Tool[] | null>(null);
  const [attachId, setAttachId] = useState("");
  const [attachBusy, setAttachBusy] = useState(false);
  // Row 423 (owner, 2026-11-26): a piece edits IN PLACE — its
  // row opens the piece form pre-filled. Shares pieceForm with
  // the add form; the two are never open at once (opening one
  // closes the other).
  const [editingPiece, setEditingPiece] = useState<string | null>(null);
  // Sold tracking (wave 2): the piece Sell flow — the status
  // select above flips presence bare; this writes the ledger.
  const [sellingPiece, setSellingPiece] = useState<string | null>(null);
  const [sellPrice, setSellPrice] = useState("");
  const [sellBuyer, setSellBuyer] = useState("");
  const [sellBusy, setSellBusy] = useState(false);
  const [viewing, setViewing] = useState<{
    attachment: ViewableAttachment;
    emailPath: string;
    /** The owning piece's attachments endpoint — the viewer
     *  hosts the piece photo's delete (owner correction
     *  2026-11-04 22:19: deletes live only inside the viewer). */
    deletePath?: string;
    /** Row 228: the owning piece's attachments — the viewer's
     *  prev/next arrows move through these. */
    siblings?: ViewableAttachment[];
  } | null>(null);

  const set = tool.set;

  /* Row 394: opening the ADDON form seeds it from the set's
   * own brand + dealer — the common case (the addon matches
   * the set) takes no extra work, and both stay changeable
   * for the addon that came from somewhere else. */
  const openAddon = () => {
    clearPieceFiles();
    setEditingPiece(null);
    setPieceForm({
      ...emptyPiece(),
      brand: tool.brand ?? "",
      dealer_company_id: tool.dealer_company_id ?? "",
    });
    brandPrefillRef.current = "";
    setAddingKind("addon");
  };

  useEffect(() => {
    if (!attachOpen) return;
    api<Tool[]>("/inventory?limit=200")
      .then((rows) =>
        setCandidates(
          rows.filter(
            (t) => t.id !== tool.id && !t.is_set && !t.attached_to_set_id,
          ),
        ),
      )
      .catch(() => setCandidates([]));
  }, [attachOpen, tool.id]);

  async function addPiece(e: FormEvent) {
    e.preventDefault();
    if (!addingKind) return;
    setError("");
    if (!pieceForm.name.trim()) {
      setError("Give the piece a name.");
      return;
    }
    if (addingKind === "addon" && !pieceForm.part_number.trim()) {
      setError("An addon piece needs a part number.");
      return;
    }
    setPieceBusy(true);
    try {
      const created = await api<SetPiece>(`/inventory/${tool.id}/pieces`, {
        method: "POST",
        body: JSON.stringify({
          kind: addingKind,
          name: pieceForm.name.trim(),
          part_number: pieceForm.part_number.trim(),
          serial_number: pieceForm.serial_number.trim(),
          price: pieceForm.price !== "" ? pieceForm.price : null,
          purchase_date:
            pieceForm.purchase_date !== "" ? pieceForm.purchase_date : null,
          /* Row 394: an addon carries its own brand + dealer;
           * the dealer rides only when the dealers module
           * answered (the DealerFields contract). Core pieces
           * send neither — they are the set's own. */
          ...(addingKind === "addon"
            ? {
                brand: pieceForm.brand.trim(),
                ...(dealersAvailable
                  ? {
                      dealer_company_id:
                        pieceForm.dealer_company_id || null,
                    }
                  : {}),
              }
            : {}),
        }),
      });
      // Row 424: the files picked in the form upload to the
      // piece that now exists. Best-effort per file — a failed
      // upload never unmakes the piece, and the user hears
      // exactly which file didn't make it.
      const drafts: [AttachmentKind, File][] = [];
      if (piecePhotoFile) drafts.push(["photo", piecePhotoFile]);
      if (pieceReceiptFile) drafts.push(["receipt", pieceReceiptFile]);
      if (pieceDocumentFile) drafts.push(["document", pieceDocumentFile]);
      const failed: string[] = [];
      for (const [kind, file] of drafts) {
        try {
          await uploadAttachmentFile(
            `/inventory/pieces/${created.id}`, kind, file);
        } catch {
          failed.push(kind === "photo" ? "photo" : "receipt");
        }
      }
      setPieceForm(emptyPiece());
      clearPieceFiles();
      setAddingKind(null);
      onChanged();
      if (failed.length > 0) {
        setError(
          `The piece was added, but its ${failed.join(" and ")} didn't ` +
            "upload — you can add it from the piece's Files.",
        );
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't add the piece.");
    } finally {
      setPieceBusy(false);
    }
  }

  async function setStatus(piece: SetPiece, status: string) {
    setError("");
    try {
      await api(`/inventory/pieces/${piece.id}`, {
        method: "PUT",
        body: JSON.stringify({ status }),
      });
      onChanged();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't update the piece.");
    }
  }

  async function sellPiece(piece: SetPiece) {
    if (sellPrice === "") return;
    setSellBusy(true);
    setError("");
    try {
      await api(`/inventory/sets/${tool.id}/pieces/${piece.id}/mark-sold`, {
        method: "POST",
        body: JSON.stringify({
          sale_price: sellPrice,
          buyer_name: sellBuyer.trim(),
          buyer_contact: "",
          sold_on: null,
          note: "",
        }),
      });
      setSellingPiece(null);
      setSellPrice("");
      setSellBuyer("");
      onChanged();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't record that sale.");
    } finally {
      setSellBusy(false);
    }
  }

  function openEdit(piece: SetPiece) {
    clearPieceFiles();
    setPieceForm({
      name: piece.name,
      part_number: piece.part_number ?? "",
      serial_number: piece.serial_number ?? "",
      price: piece.price ?? "",
      purchase_date: piece.purchase_date ?? "",
      brand: piece.brand ?? "",
      dealer_company_id: piece.dealer_company_id ?? "",
    });
    // The saved brand is the user's own — a dealer pick must
    // not overwrite it (the row 194 prefill contract).
    brandPrefillRef.current = "";
    setAddingKind(null);
    setSellingPiece(null);
    setEditingPiece(editingPiece === piece.id ? null : piece.id);
  }

  async function saveEdit(e: FormEvent, piece: SetPiece) {
    e.preventDefault();
    setError("");
    if (!pieceForm.name.trim()) {
      setError("Give the piece a name.");
      return;
    }
    if (piece.kind === "addon" && !pieceForm.part_number.trim()) {
      setError("An addon piece needs a part number.");
      return;
    }
    setPieceBusy(true);
    try {
      await api(`/inventory/pieces/${piece.id}`, {
        method: "PUT",
        body: JSON.stringify({
          name: pieceForm.name.trim(),
          part_number: pieceForm.part_number.trim(),
          serial_number: pieceForm.serial_number.trim(),
          price: pieceForm.price !== "" ? pieceForm.price : null,
          purchase_date:
            pieceForm.purchase_date !== "" ? pieceForm.purchase_date : null,
          ...(piece.kind === "addon"
            ? {
                brand: pieceForm.brand.trim(),
                ...(dealersAvailable
                  ? {
                      dealer_company_id:
                        pieceForm.dealer_company_id || null,
                    }
                  : {}),
              }
            : {}),
        }),
      });
      setPieceForm(emptyPiece());
      setEditingPiece(null);
      onChanged();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't save the piece.");
    } finally {
      setPieceBusy(false);
    }
  }

  async function removePiece(piece: SetPiece) {
    if (!window.confirm(`Remove "${piece.name}" from this set? Its attached files are deleted too.`)) return;
    setError("");
    try {
      await api(`/inventory/pieces/${piece.id}`, { method: "DELETE" });
      onChanged();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't remove the piece.");
    }
  }

  async function attach() {
    if (!attachId) return;
    setAttachBusy(true);
    setError("");
    try {
      await api(`/inventory/${attachId}/attach-to-set`, {
        method: "POST",
        body: JSON.stringify({ set_id: tool.id }),
      });
      setAttachId("");
      setAttachOpen(false);
      onChanged();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't attach that tool.");
    } finally {
      setAttachBusy(false);
    }
  }

  async function detach(toolId: string) {
    setError("");
    try {
      await api(`/inventory/${toolId}/detach`, { method: "POST" });
      onChanged();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't detach that tool.");
    }
  }

  if (!set) return null;

  const listHead = (
    <div className="tv-setp-thead" role="row">
      <span className="tv-setp-th" role="columnheader">Piece</span>
      <span className="tv-setp-th" role="columnheader">Part #</span>
      <span className="tv-setp-th" role="columnheader">Status</span>
      <span className="tv-setp-th tv-setp-th--num" role="columnheader">Price</span>
      <span className="tv-setp-th" role="columnheader">
        <span className="tv-setp-sr">Actions</span>
      </span>
    </div>
  );

  const pieceRow = (piece: SetPiece) => {
    // Row 199: the piece's own photo shows on its row — the
    // first photo attachment, click to view it. (The API
    // serializes a fresh view url onto each attachment; the
    // shared Attachment type predates it.)
    const photo = piece.attachments.find(
      (a) => a.kind === "photo" && (a as { url?: string }).url,
    ) as (typeof piece.attachments)[number] & { url?: string } | undefined;
    // Row 426 (owner, 2026-11-26) supersedes rows 401/412:
    // no dimming — every row renders at full strength whatever
    // its status; the Missing badge is the indicator.
    return (
      <div key={piece.id} className="tv-setp-row" role="row">
        <div className="tv-setp-cell tv-setp-cell--piece" role="cell">
          {photo && photo.url ? (
            <button
              type="button"
              className="tv-setp-thumb-btn"
              onClick={() =>
                setViewing({
                  attachment: photo,
                  emailPath: `/inventory/pieces/${piece.id}/attachments/email`,
                  deletePath: `/inventory/pieces/${piece.id}/attachments`,
                  siblings: piece.attachments,
                })
              }
              aria-label={`View photo of ${piece.name}`}
            >
              <img src={photo.url} alt="" className="tv-setp-thumb" />
            </button>
          ) : null}
          <div className="tv-setp-piece-text">
            <span className="tv-setp-piece-name">{piece.name}</span>
            {piece.serial_number && (
              <span className="tv-setp-piece-sub">SN {piece.serial_number}</span>
            )}
            {(piece.brand || piece.dealer_company_name) && (
              <span className="tv-setp-piece-sub">
                {[piece.brand, piece.dealer_company_name]
                  .filter(Boolean)
                  .join(" · ")}
              </span>
            )}
            {piece.repair_state && piece.repair_state !== "in_service" && (
              <span className="tv-setp-piece-badge">
                {/* Row 419: a piece that is not available (broken,
                    in repair, lost, stolen, missing) fills bright
                    red like the page's other indicators. */}
                <Badge
                  tone={REPAIR_STATE_TONES[piece.repair_state]}
                  dot
                  emphasis="alert"
                >
                  {REPAIR_STATE_LABELS[piece.repair_state]}
                  {piece.repair_problem ? ` — ${piece.repair_problem}` : ""}
                </Badge>
              </span>
            )}
            {piece.status === "missing" && (
              <span className="tv-setp-piece-badge">
                <Badge tone="warning" dot emphasis="alert">
                  {t("wizard.pieceStatus.missing")}
                </Badge>
              </span>
            )}
          </div>
        </div>
        <div className="tv-setp-cell" role="cell">
          {piece.part_number || "—"}
        </div>
        <div className="tv-setp-cell" role="cell">
          <Select
            value={piece.status}
            onChange={(e) => void setStatus(piece, e.target.value)}
            aria-label={`Status of ${piece.name}`}
            inputSize="sm"
          >
            {PIECE_STATUSES.map((s) => (
              <option key={s} value={s}>
                {t(PIECE_STATUS_LABEL_KEYS[s])}
              </option>
            ))}
          </Select>
        </div>
        <div className="tv-setp-cell tv-setp-cell--num" role="cell">
          {piece.price ? money(piece.price) : "—"}
        </div>
        <div className="tv-setp-cell tv-setp-cell--actions" role="cell">
          {piece.kind === "addon" && piece.status !== "sold" && (
            <Button
              size="sm"
              variant="secondary"
              onClick={() => {
                setSellingPiece(sellingPiece === piece.id ? null : piece.id);
                setSellPrice(piece.price ?? "");
                setSellBuyer("");
              }}
            >
              Sell…
            </Button>
          )}
          <Button
            size="sm"
            variant="secondary"
            onClick={() => openEdit(piece)}
          >
            Edit
          </Button>
          <button
            type="button"
            className="tv-list-remove-btn"
            aria-label={`Remove ${piece.name}`}
            title={`Remove ${piece.name}`}
            onClick={() => void removePiece(piece)}
          >
            {"−"}
          </button>
        </div>
        {sellingPiece === piece.id && (
          <div className="tv-setp-subrow">
            <div className="tv-setp-sellform">
              <FormField label="Sale price" htmlFor={`sell-price-${piece.id}`}>
                <TextInput
                  id={`sell-price-${piece.id}`}
                  inputMode="decimal"
                  value={sellPrice}
                  onChange={(e) => setSellPrice(e.target.value)}
                  placeholder="0.00"
                />
              </FormField>
              <FormField label="Buyer (optional)" htmlFor={`sell-buyer-${piece.id}`}>
                <TextInput
                  id={`sell-buyer-${piece.id}`}
                  value={sellBuyer}
                  onChange={(e) => setSellBuyer(e.target.value)}
                />
              </FormField>
              <Button
                size="sm"
                loading={sellBusy}
                disabled={sellPrice === ""}
                onClick={() => void sellPiece(piece)}
              >
                Record sale
              </Button>
              <Button size="sm" variant="ghost" onClick={() => setSellingPiece(null)}>
                Cancel
              </Button>
            </div>
            <p className="tv-setp-hint">
              Records the sale on the ledger (the Sold view + this set's
              history) — not just the status flip.
            </p>
          </div>
        )}
        {/* Row 425 (owner, 2026-11-26): the Files-button
            expander that used to open here is gone — a piece's
            photos, receipts and documents live on the piece's
            own detail page (the piece name links to it), in the
            site's standard areas. */}
        {editingPiece === piece.id && (
          <div className="tv-setp-subrow">
            <form
              onSubmit={(e) => void saveEdit(e, piece)}
              className="tv-setp-form"
            >
              <p className="tv-setp-form-title">Edit piece</p>
              <div style={formGridStyle}>
                <FormField label="Name" required>
                  <TextInput
                    value={pieceForm.name}
                    onChange={(e) =>
                      setPieceForm({ ...pieceForm, name: e.target.value })
                    }
                  />
                </FormField>
                {piece.kind === "addon" && (
                  <>
                    <DealerPicker
                      id="piece-dealer-edit"
                      label="Dealer"
                      value={pieceForm.dealer_company_id}
                      valueLabel={
                        pieceForm.dealer_company_id &&
                        pieceForm.dealer_company_id === tool.dealer_company_id
                          ? (tool.dealer_company_name ?? undefined)
                          : undefined
                      }
                      onChange={(companyId) =>
                        setPieceForm((f) => ({
                          ...f,
                          dealer_company_id: companyId,
                        }))
                      }
                      onAvailability={setDealersAvailable}
                      onCompany={(company) =>
                        dealerBrandPrefill(
                          company,
                          pieceForm.brand,
                          brandPrefillRef,
                          (v) => setPieceForm((f) => ({ ...f, brand: v })),
                        )
                      }
                    />
                    <FormField label="Brand">
                      <TextInput
                        value={pieceForm.brand}
                        onChange={(e) =>
                          setPieceForm({ ...pieceForm, brand: e.target.value })
                        }
                      />
                    </FormField>
                  </>
                )}
                <FormField
                  label="Part number"
                  required={piece.kind === "addon"}
                >
                  <TextInput
                    value={pieceForm.part_number}
                    onChange={(e) =>
                      setPieceForm({
                        ...pieceForm,
                        part_number: e.target.value,
                      })
                    }
                  />
                </FormField>
                <FormField label="Serial number">
                  <TextInput
                    value={pieceForm.serial_number}
                    onChange={(e) =>
                      setPieceForm({
                        ...pieceForm,
                        serial_number: e.target.value,
                      })
                    }
                  />
                </FormField>
                <FormField label="Price (optional)">
                  <TextInput
                    type="number"
                    min="0"
                    step="any"
                    value={pieceForm.price}
                    onChange={(e) =>
                      setPieceForm({ ...pieceForm, price: e.target.value })
                    }
                  />
                </FormField>
                <FormField label="Purchase date">
                  <DatePicker
                    value={pieceForm.purchase_date}
                    onChange={(v) =>
                      setPieceForm({ ...pieceForm, purchase_date: v })
                    }
                    clearable
                  />
                </FormField>
              </div>
              {/* Row 427 (owner, 2026-11-26): a piece's files
                  are managed right here, under the edit form's
                  fields — the current files with delete, and
                  Add controls for photo, receipt and document.
                  (This replaces the short-lived piece detail
                  page of row 425.) */}
              <div>
                <p className="tv-setp-form-title">Files</p>
                {piece.attachments.length > 0 && (
                  <ul className="tv-setp-files">
                    {piece.attachments.map((a) => (
                      <li key={a.key}>
                        <button
                          type="button"
                          className="tv-setp-file-link"
                          onClick={() =>
                            setViewing({
                              attachment: a,
                              emailPath: `/inventory/pieces/${piece.id}/attachments/email`,
                              deletePath: `/inventory/pieces/${piece.id}/attachments`,
                              siblings: piece.attachments,
                            })
                          }
                        >
                          {a.filename}
                        </button>{" "}
                        <span className="tv-setp-file-kind">({a.kind})</span>{" "}
                        <AttachmentDeleteControl
                          attachment={a}
                          deletePath={`/inventory/pieces/${piece.id}/attachments`}
                          onDeleted={onChanged}
                        />
                      </li>
                    ))}
                  </ul>
                )}
                <div className="tv-setp-form-actions">
                  <AddFiles
                    basePath={`/inventory/pieces/${piece.id}`}
                    kind="photo"
                    addLabel="Add a photo"
                    onUploaded={onChanged}
                  />
                  <AddFiles
                    basePath={`/inventory/pieces/${piece.id}`}
                    kind="receipt"
                    addLabel="Add a receipt"
                    onUploaded={onChanged}
                  />
                  <AddFiles
                    basePath={`/inventory/pieces/${piece.id}`}
                    kind="document"
                    addLabel="Add a document"
                    onUploaded={onChanged}
                  />
                </div>
              </div>
              <div className="tv-setp-form-actions">
                <Button type="submit" size="sm" loading={pieceBusy}>
                  Save piece
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  onClick={() => setEditingPiece(null)}
                >
                  Cancel
                </Button>
              </div>
            </form>
          </div>
        )}
      </div>
    );
  };

  const attachedRow = (attached: AttachedToolRef) => (
    <div key={attached.id} className="tv-setp-row" role="row">
      <div className="tv-setp-cell tv-setp-cell--piece" role="cell">
        <div className="tv-setp-piece-text">
          <Link to={`/inventory/${attached.id}`} className="tv-setp-piece-link">
            {attached.name}
          </Link>
          {[attached.brand, attached.model].filter(Boolean).length > 0 && (
            <span className="tv-setp-piece-sub">
              {[attached.brand, attached.model].filter(Boolean).join(" · ")}
              {attached.quantity > 1 ? ` · ×${attached.quantity}` : ""}
            </span>
          )}
        </div>
      </div>
      <div className="tv-setp-cell" role="cell">
        {attached.model || "—"}
      </div>
      <div className="tv-setp-cell" role="cell">
        <Badge tone="neutral">attached tool</Badge>
      </div>
      <div className="tv-setp-cell tv-setp-cell--num" role="cell">
        {attached.purchase_total ? money(attached.purchase_total) : "—"}
      </div>
      <div className="tv-setp-cell tv-setp-cell--actions" role="cell">
        <Button
          size="sm"
          variant="secondary"
          onClick={() => void detach(attached.id)}
        >
          Detach to standalone
        </Button>
      </div>
    </div>
  );

  const pieceFormBlock = (
    <form onSubmit={(e) => void addPiece(e)} className="tv-setp-form">
      <p className="tv-setp-form-title">
        New {addingKind === "core" ? "core piece" : "addon piece"}
      </p>
      <div style={formGridStyle}>
        <FormField label="Name" required>
          <TextInput
            value={pieceForm.name}
            onChange={(e) => setPieceForm({ ...pieceForm, name: e.target.value })}
            placeholder={addingKind === "core" ? "e.g. 10mm socket" : "e.g. 21mm socket"}
          />
        </FormField>
        {addingKind === "addon" && (
          <>
            <DealerPicker
              id="piece-dealer"
              label="Dealer"
              value={pieceForm.dealer_company_id}
              valueLabel={
                pieceForm.dealer_company_id &&
                pieceForm.dealer_company_id === tool.dealer_company_id
                  ? (tool.dealer_company_name ?? undefined)
                  : undefined
              }
              onChange={(companyId) =>
                setPieceForm((f) => ({ ...f, dealer_company_id: companyId }))
              }
              onAvailability={setDealersAvailable}
              onCompany={(company) =>
                dealerBrandPrefill(
                  company,
                  pieceForm.brand,
                  brandPrefillRef,
                  (v) => setPieceForm((f) => ({ ...f, brand: v })),
                )
              }
            />
            <FormField label="Brand">
              <TextInput
                value={pieceForm.brand}
                onChange={(e) =>
                  setPieceForm({ ...pieceForm, brand: e.target.value })
                }
              />
            </FormField>
          </>
        )}
        <FormField label="Part number" required={addingKind === "addon"}>
          <TextInput
            value={pieceForm.part_number}
            onChange={(e) => setPieceForm({ ...pieceForm, part_number: e.target.value })}
          />
        </FormField>
        <FormField label="Serial number">
          <TextInput
            value={pieceForm.serial_number}
            onChange={(e) => setPieceForm({ ...pieceForm, serial_number: e.target.value })}
          />
        </FormField>
        <FormField label="Price (optional)">
          <TextInput
            type="number"
            min="0"
            step="any"
            value={pieceForm.price}
            onChange={(e) => setPieceForm({ ...pieceForm, price: e.target.value })}
          />
        </FormField>
        <FormField label="Purchase date">
          <DatePicker
            value={pieceForm.purchase_date}
            onChange={(v) =>
              setPieceForm({ ...pieceForm, purchase_date: v })
            }
            clearable
          />
        </FormField>
      </div>
      {addingKind === "addon" && (
        <div style={formGridStyle}>
          <FormField label="Photo (optional)">
            <div className="tv-setp-form-actions">
              <label className={buttonClasses("secondary", "sm")}>
                {piecePhotoFile ? "Change photo" : "Choose a photo…"}
                <input
                  type="file"
                  accept={acceptForKind("photo")}
                  className="tv-setp-sr"
                  onChange={(e) =>
                    pickPieceFile(
                      "photo", e.target.files?.[0] ?? null, e.target)
                  }
                />
              </label>
              {piecePhotoFile && (
                <>
                  <span className="tv-setp-hint">{piecePhotoFile.name}</span>
                  <Button
                    type="button"
                    size="sm"
                    variant="ghost"
                    onClick={() => setPiecePhotoFile(null)}
                  >
                    Remove
                  </Button>
                </>
              )}
            </div>
          </FormField>
          <FormField label="Receipt (optional)">
            <div className="tv-setp-form-actions">
              <label className={buttonClasses("secondary", "sm")}>
                {pieceReceiptFile ? "Change receipt" : "Choose a receipt…"}
                <input
                  type="file"
                  accept={acceptForKind("receipt")}
                  className="tv-setp-sr"
                  onChange={(e) =>
                    pickPieceFile(
                      "receipt", e.target.files?.[0] ?? null, e.target)
                  }
                />
              </label>
              {pieceReceiptFile && (
                <>
                  <span className="tv-setp-hint">
                    {pieceReceiptFile.name}
                  </span>
                  <Button
                    type="button"
                    size="sm"
                    variant="ghost"
                    onClick={() => setPieceReceiptFile(null)}
                  >
                    Remove
                  </Button>
                </>
              )}
            </div>
          </FormField>
          <FormField label="Document (optional)">
            <div className="tv-setp-form-actions">
              <label className={buttonClasses("secondary", "sm")}>
                {pieceDocumentFile ? "Change document" : "Choose a document…"}
                <input
                  type="file"
                  accept={acceptForKind("document")}
                  className="tv-setp-sr"
                  onChange={(e) =>
                    pickPieceFile(
                      "document", e.target.files?.[0] ?? null, e.target)
                  }
                />
              </label>
              {pieceDocumentFile && (
                <>
                  <span className="tv-setp-hint">
                    {pieceDocumentFile.name}
                  </span>
                  <Button
                    type="button"
                    size="sm"
                    variant="ghost"
                    onClick={() => setPieceDocumentFile(null)}
                  >
                    Remove
                  </Button>
                </>
              )}
            </div>
          </FormField>
        </div>
      )}
      <p className="tv-setp-hint">
        A piece's price is its own number — what that piece cost,
        or what it would cost to replace. It doesn't change the
        set's price.
      </p>
      <div className="tv-setp-form-actions">
        <Button type="submit" size="sm" loading={pieceBusy}>
          Add piece
        </Button>
        <Button
          type="button"
          size="sm"
          variant="secondary"
          onClick={() => {
            clearPieceFiles();
            setAddingKind(null);
          }}
        >
          Cancel
        </Button>
      </div>
    </form>
  );

  const allPieces = [...set.core_pieces, ...set.addon_pieces];

  /* Row 231 (Ryan, 2026-11-22): the three sections are each
   * their own box with their own banner title — no single
   * "Set contents" panel holding all three. */
  return (
    <div className="tv-setp-stack">
      {error && (
        <div className="tv-setp-error">
          <Alert tone="danger">{error}</Alert>
        </div>
      )}

      <Panel
        title="Core pieces"
        actions={
          <span className="tv-setp-count">
            {countLabel(set.core_pieces.length, "piece")}
          </span>
        }
      >
        <p className="tv-setp-lead">Part of the set from the start.</p>
        {allPieces.length > 0 && (
          <p className="tv-setp-legend">{t("wizard.setStatusHelp")}</p>
        )}
        {set.core_pieces.length > 0 ? (
          <div className="tv-setp-list" role="table">
            {listHead}
            {set.core_pieces.map(pieceRow)}
          </div>
        ) : (
          <p className="tv-setp-empty">No core pieces yet.</p>
        )}
        {addingKind === "core" ? (
          pieceFormBlock
        ) : (
          <div className="tv-setp-addrow">
            <button
              type="button"
              className="tv-setp-add"
              onClick={() => {
                clearPieceFiles();
                setEditingPiece(null);
                setAddingKind("core");
              }}
            >
              <span className="tv-setp-add-disc" aria-hidden="true">+</span>
              Add a core piece
            </button>
          </div>
        )}
      </Panel>

      <Panel
        title="Addon pieces & tools"
        actions={
          <span className="tv-setp-count">
            {countLabel(
              set.addon_pieces.length + set.attached_tools.length,
              "addon",
            )}
          </span>
        }
      >
        <p className="tv-setp-lead">Bought later; each carries its own price.</p>
        {set.addon_pieces.length === 0 && set.attached_tools.length === 0 ? (
          <p className="tv-setp-empty">No addons yet.</p>
        ) : (
          <div className="tv-setp-list" role="table">
            {listHead}
            {set.addon_pieces.map(pieceRow)}
            {set.attached_tools.map(attachedRow)}
          </div>
        )}
        {addingKind === "addon" && pieceFormBlock}
        <div className="tv-setp-addrow">
          {addingKind !== "addon" && (
            <button
              type="button"
              className="tv-setp-add"
              onClick={openAddon}
            >
              <span className="tv-setp-add-disc" aria-hidden="true">+</span>
              Add an addon piece
            </button>
          )}
          {!attachOpen && (
            <Button size="sm" variant="secondary" onClick={() => setAttachOpen(true)}>
              Attach an existing tool
            </Button>
          )}
        </div>
        {attachOpen && (
          <div className="tv-setp-attachform">
            <FormField label="Standalone tool to attach">
              <Select value={attachId} onChange={(e) => setAttachId(e.target.value)}>
                <option value="">Pick a tool…</option>
                {(candidates ?? []).map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.name}
                    {[t.brand, t.model].filter(Boolean).length > 0
                      ? ` — ${[t.brand, t.model].filter(Boolean).join(" ")}`
                      : ""}
                  </option>
                ))}
              </Select>
            </FormField>
            <Button size="sm" onClick={() => void attach()} loading={attachBusy} disabled={!attachId}>
              Attach
            </Button>
            <Button size="sm" variant="secondary" onClick={() => setAttachOpen(false)}>
              Cancel
            </Button>
          </div>
        )}
      </Panel>


      <AttachmentViewer
        attachment={viewing?.attachment ?? null}
        emailPath={viewing?.emailPath}
        siblings={viewing?.siblings}
        onNavigate={(next) =>
          setViewing((v) => (v ? { ...v, attachment: next } : v))
        }
        deleteControl={
          viewing?.attachment.kind === "photo" && viewing.deletePath ? (
            <AttachmentDeleteControl
              attachment={viewing.attachment}
              deletePath={viewing.deletePath}
              onDeleted={() => {
                setViewing(null);
                onChanged();
              }}
            />
          ) : undefined
        }
        onClose={() => setViewing(null)}
      />
    </div>
  );
}
