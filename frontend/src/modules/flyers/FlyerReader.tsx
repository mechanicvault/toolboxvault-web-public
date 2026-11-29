import { useCallback } from "react";
import { Button } from "../../components";
import {
  downloadAttachment,
  printUrl,
  type ViewableAttachment,
} from "../../components/AttachmentViewer";
import { Flipbook, type FlipbookLoader } from "../../components/Flipbook";
import { useT } from "../../i18n/LocaleContext";
import { apiBlob } from "../../lib/api";
import type { FlyerView } from "./types";

/**
 * The flyer reader — the shared flipbook (sheet row 224,
 * 2026-11-21) seated in the page like any other panel:
 * side arrows, plain page changes (the page-flip animation
 * was removed by row 320), the page position,
 * zoom and the page strip, with the normal preview actions
 * (full screen, print, download) in its header. It began
 * as the book-style reader of sheet row 7 (2026-11-15) —
 * Ryan's words then: "the user needs to easily be able to
 * read these flyers, not complicated at all" — and row 224
 * retired its modal for this in-page panel, on every flyer
 * surface. Pages arrive as JPEGs from
 * GET /flyers/flyers/{id}/pages/{n} through the
 * authenticated blob fetch — nothing is embedded in an
 * iframe.
 */
export function FlyerReader({
  flyer,
  onClose,
}: {
  flyer: FlyerView | null;
  onClose: () => void;
}) {
  if (!flyer) return null;
  return <ReaderBody key={flyer.id} flyer={flyer} onClose={onClose} />;
}

function ReaderBody({
  flyer,
  onClose,
}: {
  flyer: FlyerView;
  onClose: () => void;
}) {
  const t = useT();
  const count = Math.max(1, flyer.page_count);
  const loadPage = useCallback<FlipbookLoader>(
    async (n) => {
      const blob = await apiBlob(`/flyers/flyers/${flyer.id}/pages/${n}`);
      return { blob, count };
    },
    [flyer.id, count],
  );
  const attachment: ViewableAttachment = {
    key: flyer.id,
    filename: flyer.label || t("flyers.title"),
    kind: "Flyer",
    content_type: "application/pdf",
    size_bytes: 0,
    url: flyer.pdf_url ?? "",
  };
  return (
    <Flipbook
      title={flyer.label || t("flyers.title")}
      initialCount={count}
      loadPage={loadPage}
      onClose={onClose}
      actions={
        <>
          {flyer.pdf_url && (
            <Button
              variant="secondary"
              size="sm"
              onClick={() => printUrl(flyer.pdf_url as string)}
            >
              {t("flyers.print")}
            </Button>
          )}
          {flyer.pdf_url && (
            <Button
              variant="secondary"
              size="sm"
              onClick={() => downloadAttachment(attachment)}
            >
              {t("flyers.download")}
            </Button>
          )}
        </>
      }
    />
  );
}
