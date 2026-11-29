/** Status UI — the read-only face of a post's board
 *  status. One component so the word and its color can
 *  never drift between surfaces (the board list renders
 *  the same Badge from the same STATUS_TONES /
 *  STATUS_LABEL_KEYS tables). Row 204 (2026-11-21): the
 *  Home Feedback widget's rows wear this pill in the seat
 *  the urgency pill used to hold. */

import { Badge } from "../../components";
import { useT } from "../../i18n/LocaleContext";
import type { DictKey } from "../../i18n/dictionaries";
import {
  STATUS_LABEL_KEYS,
  STATUS_TONES,
  type FeedbackStatus,
} from "./types";

export function StatusPill({ status }: { status: FeedbackStatus }) {
  const t = useT();
  return (
    <Badge tone={STATUS_TONES[status]}>
      {t(STATUS_LABEL_KEYS[status] as DictKey)}
    </Badge>
  );
}
