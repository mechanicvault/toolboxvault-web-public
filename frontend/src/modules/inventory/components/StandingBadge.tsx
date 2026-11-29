import { Badge, type BadgeTone } from "../../../components";
import { STANDING_LABELS, type Standing } from "../types";

export const STANDING_TONES: Record<Exclude<Standing, "in_service">, BadgeTone> = {
  broken: "danger",
  in_repair: "warning",
  // Row 456: lost is a red status — its bulb is the status
  // color, not the neutral engraved grey.
  lost: "danger",
  stolen: "danger",
  sold: "success",
  replaced: "neutral",
};

/** Row 456: the frame each standing wears — red for the
 *  unavailable standings, the neutral grey frame otherwise,
 *  the same scheme the item page's status pill follows. */
const STANDING_FRAMES: Record<
  Exclude<Standing, "in_service">,
  "alert" | "framed"
> = {
  broken: "alert",
  in_repair: "alert",
  lost: "alert",
  stolen: "alert",
  sold: "framed",
  replaced: "framed",
};

/** The standing badge (Package B): renders for any standing other
 *  than in_service — in service is the quiet default and gets no
 *  badge. One look on cards, list rows, and detail pages. */
export function StandingBadge({ standing }: { standing: Standing }) {
  if (!standing || standing === "in_service") return null;
  return (
    <Badge tone={STANDING_TONES[standing]} dot emphasis={STANDING_FRAMES[standing]}>
      {STANDING_LABELS[standing]}
    </Badge>
  );
}
