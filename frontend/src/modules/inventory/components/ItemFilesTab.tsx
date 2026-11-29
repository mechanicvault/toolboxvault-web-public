import { useCallback, useState } from "react";
import { Button, Panel } from "../../../components";
import {
  downloadAttachment,
  printUrl,
} from "../../../components/AttachmentViewer";
import { Flipbook, type FlipbookLoader } from "../../../components/Flipbook";
import { SideList, SideListRow } from "../../../components/SideList";
import { apiBlobWithHeaders } from "../../../lib/api";
import { LocateManualPanel } from "../../catalog/LocateManualPanel";
import { ManualLinkForm } from "../../catalog/ManualLinkForm";
import type { Attachment } from "../types";
import { AddFiles } from "./AddFiles";
import { AttachmentList } from "./AttachmentList";

type FileSection = "document" | "receipt" | "manual";

/**
 * The item page's Documents & Receipts tab as a LEFT-HAND MENU
 * (owner's sheet row, 2026-11-15 — the old stack of three panels
 * was "cluttered and hard to read"): the shared Side List frame
 * carries Documents / Receipts / Manuals on the left, and the
 * window on the right shows the picked area's files with its
 * own Add button. The Manuals window also carries a "Locate
 * manual" button that opens the manual finder in place, in the
 * window. One component for both item pages (tools + batteries)
 * so the two tabs can never drift apart.
 */
export function ItemFilesTab({
  basePath,
  segment,
  itemId,
  itemName,
  brand,
  model,
  documents,
  receipts,
  manuals,
  extraReceipts,
  extraDocuments,
  onView,
  onChanged,
}: {
  /** The item's API path (`/inventory/{id}`,
   *  `/inventory/batteries/{id}`) — attachments hang off it. */
  basePath: string;
  segment: "tools" | "batteries";
  itemId: string;
  itemName: string;
  brand: string;
  model: string;
  documents: Attachment[];
  receipts: Attachment[];
  manuals: Attachment[];
  /** Row 420: receipts belonging to the item's set pieces and
   *  attached addon tools, labelled with their owner's name.
   *  They render in the Receipts area view-only — each is
   *  managed where it belongs (the piece / the addon tool). */
  extraReceipts?: Attachment[];
  /** Row 428: a set's pieces' and attached tools' documents,
   *  riding view-only in the Documents area the way receipts
   *  already ride in theirs (row 420's pattern, extended to
   *  documents — they never aggregated before). */
  extraDocuments?: Attachment[];
  onView: (attachment: Attachment, emailPath: string) => void;
  /** Fired after any upload / delete / save — the page re-reads
   *  the record in place. */
  onChanged: () => void;
}) {
  const [section, setSection] = useState<FileSection>("document");
  const [locateOpen, setLocateOpen] = useState(false);
  // Sheet row 224: a picked PDF opens in the flipbook
  // reader, seated in this window in place of the file
  // list — every other file type keeps the shared viewer.
  const [reading, setReading] = useState<Attachment | null>(null);
  const loadReadingPage = useCallback<FlipbookLoader>(
    async (n) => {
      if (!reading) throw new Error("no document open");
      const { blob, headers } = await apiBlobWithHeaders(
        `${basePath}/attachments/pdf-page?key=${encodeURIComponent(reading.key)}&page=${n}`,
      );
      const found = Number(headers.get("x-page-count"));
      return { blob, count: Number.isFinite(found) && found > 0 ? found : null };
    },
    [basePath, reading],
  );
  const viewFile = (a: Attachment, emailPath: string) => {
    if (a.content_type === "application/pdf") {
      setReading(a);
    } else {
      onView(a, emailPath);
    }
  };

  const areas: {
    kind: FileSection;
    title: string;
    items: Attachment[];
    extraItems?: Attachment[];
    addLabel: string;
    emptyText: string;
  }[] = [
    {
      kind: "document",
      title: "Documents",
      items: documents,
      extraItems: extraDocuments ?? [],
      addLabel: "Add a document",
      emptyText: "No documents yet.",
    },
    {
      kind: "receipt",
      title: "Receipts",
      items: receipts,
      extraItems: extraReceipts ?? [],
      addLabel: "Add a receipt",
      emptyText: "No receipts yet.",
    },
    {
      kind: "manual",
      title: "Manuals",
      items: manuals,
      addLabel: "Add a manual",
      emptyText: "No manuals yet.",
    },
  ];
  const active = areas.find((a) => a.kind === section) ?? areas[0];
  const countLine = (n: number) =>
    n === 0 ? "No files yet" : n === 1 ? "1 file" : `${n} files`;

  return (
    <SideList
      listLabel="File areas"
      list={
        <>
          {areas.map((a) => (
            <SideListRow
              key={a.kind}
              selected={section === a.kind}
              onSelect={() => {
                setSection(a.kind);
                setReading(null);
              }}
              title={a.title}
              sub={countLine(a.items.length + (a.extraItems?.length ?? 0))}
            />
          ))}
        </>
      }
      panel={
        reading ? (
          <Flipbook
            key={reading.key}
            title={reading.filename}
            initialCount={null}
            loadPage={loadReadingPage}
            onClose={() => setReading(null)}
            actions={
              <>
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() => printUrl(reading.url)}
                >
                  Print
                </Button>
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() => downloadAttachment(reading)}
                >
                  Download
                </Button>
              </>
            }
          />
        ) : (
        <Panel
          title={`${active.title} (${active.items.length + (active.extraItems?.length ?? 0)})`}
        >
          <AddFiles
            basePath={basePath}
            kind={active.kind}
            addLabel={active.addLabel}
            onUploaded={onChanged}
            extraActions={
              active.kind === "manual" ? (
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  aria-expanded={locateOpen}
                  onClick={() => setLocateOpen((v) => !v)}
                >
                  {locateOpen ? "Close manual finder" : "Locate manual"}
                </Button>
              ) : undefined
            }
          >
            {active.kind === "manual" ? (
              <ManualLinkForm
                segment={segment}
                itemId={itemId}
                itemName={itemName}
                onSaved={onChanged}
              />
            ) : undefined}
          </AddFiles>
          {active.kind === "manual" && locateOpen && (
            <LocateManualPanel
              segment={segment}
              itemId={itemId}
              itemName={itemName}
              brand={brand}
              model={model}
              onSaved={onChanged}
            />
          )}
          {active.items.length > 0 ? (
            <AttachmentList
              items={active.items}
              layout="tiles"
              imageThumbs
              emailPath={`${basePath}/attachments/email`}
              onView={viewFile}
              deletePath={`${basePath}/attachments`}
              onDeleted={onChanged}
            />
          ) : active.extraItems && active.extraItems.length > 0 ? null : (
            <p className="tv-item-tabnote">{active.emptyText}</p>
          )}
          {/* Row 420: the set's pieces' and addon tools' receipts
              ride in the same area, view-only (no deletePath, no
              emailPath — managed on their owners). They open in
              the shared viewer, not this tab's flipbook: the
              flipbook's page loader reads through THIS item's
              path, and these files are not this item's. */}
          {active.extraItems && active.extraItems.length > 0 && (
            <AttachmentList
              items={active.extraItems}
              layout="tiles"
              imageThumbs
              emailPath=""
              onView={onView}
            />
          )}
        </Panel>
        )
      }
    />
  );
}
