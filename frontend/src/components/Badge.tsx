import type { ReactNode } from "react";

export type BadgeTone = "neutral" | "accent" | "success" | "warning" | "danger";

interface BadgeProps {
  tone?: BadgeTone;
  /** Small status dot before the label; glows when the theme supports it. */
  dot?: boolean;
  /** Row 456 (owner, 2026-11-29) supersedes the row 419
   *  fills: an emphasized pill keeps the stamped-metal face —
   *  never a solid fill — and carries its status in a thick
   *  bevelled FRAME around the pill, mimicking the owner's
   *  reference frames: "alert" is a red frame (broken, stolen,
   *  missing, lost), "caution" an amber frame (checked out),
   *  "framed" the neutral grey frame every other status pill
   *  wears. The dot is a lit bulb in the status color. */
  emphasis?: "alert" | "caution" | "framed";
  children: ReactNode;
}

/** Status pill. One look for every tag/status in the system. */
export function Badge({ tone = "neutral", dot = false, emphasis, children }: BadgeProps) {
  return (
    <span
      className={`tv-badge${tone !== "neutral" ? ` tv-badge--${tone}` : ""}${
        emphasis ? ` tv-badge--${emphasis}` : ""
      }`}
    >
      {dot && <span className="tv-badge-dot" aria-hidden="true" />}
      {/* The label span is what truncates (F1-06): a bare text node
          as a flex child cannot shrink/ellipsise, so a long pill
          ("Checked out to Mike Kowalski (neighbor)") escaped its
          card. The span carries min-width:0 + ellipsis in CSS. */}
      <span className="tv-badge-label">{children}</span>
    </span>
  );
}
