import { useEffect, useState } from "react";
import { createPortal } from "react-dom";

import { LinkButton, Modal } from "../../../components";
import { ArtIcon } from "../../../components/ArtIcon";
import { flyerFeed, listSources } from "../../flyers/api";
import { FlyerReader } from "../../flyers/FlyerReader";
import type { FlyerView } from "../../flyers/types";
import { optBool } from "../widgetOptions";
import type { WidgetData, WidgetDef } from "./shared";
import { count, line } from "./shared";

/** Row 360: a flyer tile opens the reader popup right on
 *  Home. The tiles are built inside load() (plain data), so
 *  the popup's state rides a tiny module bus: a tile's
 *  onSelect hands its flyer to the overlay the same load
 *  mounted through WidgetData.overlay. */
let readerListener: ((flyer: FlyerView | null) => void) | null = null;

function openFlyerReader(flyer: FlyerView) {
  readerListener?.(flyer);
}

function FlyerReaderOverlay() {
  const [flyer, setFlyer] = useState<FlyerView | null>(null);
  useEffect(() => {
    readerListener = setFlyer;
    return () => {
      readerListener = null;
    };
  }, []);
  if (!flyer) return null;
  // Portalled to the body: the Home grid seats its slots
  // with transforms, and a fixed overlay inside a transformed
  // ancestor anchors to the slot instead of the viewport —
  // the popup must cover the whole screen (the DatePicker /
  // PillTip portal pattern).
  return createPortal(
    <Modal open onClose={() => setFlyer(null)} size="lg">
      <FlyerReader flyer={flyer} onClose={() => setFlyer(null)} />
    </Modal>,
    document.body,
  );
}

export const flyersWidget: WidgetDef = {
  // Single height (row 372, 2026-11-25 — Ryan's words:
  // "make the thumbnails as large as you can by staying
  // within the widget but keeping the single height for
  // the widget"). Row 360's double-height box is retired:
  // the widget keeps the standard single height and the
  // tiles are sized to fill exactly that (flyers.css) —
  // the dealer name still rides under each thumbnail, and
  // the flyer's own label/date line leaves the tile so the
  // thumbnail gets the room (it lives on the Flyers page
  // and in the reader).
  height: "single",
  // Row 388 (2026-11-25 — Ryan's words: "Current dealer
  // flyers widget can be changed to single or double width
  // option. if either option has more flyers than the width,
  // the list becomes scrollable sideways. Default should be
  // single width"): row 358's full-width lock is retired —
  // the box takes the user's own size through the standard
  // Box width control in its options panel (Half width =
  // single, Full width = double) and defaults to half
  // (single) like every other widget. The strip already
  // scrolls sideways when the tiles overflow either width
  // (.tv-widget-strip's overflow-x), so no strip change
  // rides with the unlock.
  icon: <ArtIcon name="flyers" size={24} />,
  tone: "accent",
  cta: "viewAll",
  load: async (t, ctx) => {
    // Flyers, rebuilt (sheet row 209, 2026-11-21) and
    // re-modelled (rows 359-362, 2026-11-25): dealers are
    // PUBLIC — the strip carries the CURRENT flyer of every
    // public dealer, never past flyers (history lives on the
    // Flyers page, one "View more" button away). Tiles are
    // large, labelled with the dealer's name, and a click
    // opens the flyer reader popup right here. The options
    // narrow the strip two ways: a mode (all public dealers
    // / only my preferred dealers) and a per-dealer on/off
    // list covering every dealer in the system
    // (hiddenCompanies); the legacy per-source hiddenSources
    // from the connection era still reads, so an existing
    // user's choices survive the model change.
    const settings = ctx?.settings ?? {};
    const mode = settings.flyerMode === "preferred" ? "preferred" : "all";
    const hiddenCompanies = new Set(
      Array.isArray(settings.hiddenCompanies)
        ? settings.hiddenCompanies
        : [],
    );
    const hiddenSources = new Set(
      Array.isArray(settings.hiddenSources) ? settings.hiddenSources : [],
    );
    // Custom-widget aspect gates (Lane 2): the count line
    // and the flyer strip carry their own switches, both
    // defaulting ON — absence is today's widget exactly.
    const showCount = optBool(settings, "showCount", true);
    const showRows = optBool(settings, "showRows", true);
    const [sources, feed] = await Promise.all([listSources(), flyerFeed()]);
    const keep = (s: (typeof feed)[number]) =>
      !hiddenCompanies.has(s.company_id) &&
      !hiddenSources.has(s.key) &&
      (mode === "all" || s.in_dealer_list);
    const current = feed.filter(keep);

    const lines: string[] = [];
    if (sources.length === 0) {
      // No dealer has a flyer spot at all — say so plainly.
      lines.push(
        line(
          t,
          "flyers.widgetNoneEver",
          "No flyers yet — when a dealer posts a flyer, it will show up here.",
        ),
      );
      return { lines };
    }
    if (showCount) {
      if (current.length > 0) {
        lines.push(
          current.length === 1
            ? line(t, "flyers.widgetOne", "1 flyer up this week")
            : line(t, "flyers.widgetLive", "{count} flyers up this week", {
                count: count(current.length),
              }),
        );
      } else if (feed.length === 0) {
        lines.push(
          line(
            t,
            "flyers.widgetNoneCurrent",
            "No flyers are current right now — every flyer, current and past, lives on the Flyers page.",
          ),
        );
      } else {
        lines.push(
          line(
            t,
            "flyers.widgetAllHidden",
            "Every dealer with flyers is turned off in this widget's options.",
          ),
        );
      }
    }
    const data: WidgetData = {
      lines,
      actions: (
        <LinkButton to="/flyers">
          {line(t, "flyers.viewMore", "View more")}
        </LinkButton>
      ),
      overlay: <FlyerReaderOverlay />,
    };
    if (showRows && current.length > 0) {
      data.strips = [
        {
          className: "tv-widget-strip--flyers",
          tiles: current.map((s) => ({
            thumb: s.current!.thumb_url ?? undefined,
            icon: <ArtIcon name="flyers" size={40} />,
            // The label under the thumbnail is the DEALER's
            // name (row 360) — an agent's flyer is his
            // dealer's flyer (row 361). No sub line (row
            // 372): at the single height every line under
            // the thumbnail is height the thumbnail loses.
            title: s.company_name,
            onSelect: () => openFlyerReader(s.current!),
          })),
        },
      ];
    }
    return data;
  },
};
