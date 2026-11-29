import type { ReactNode } from "react";

export type BadgeTone = "neutral" | "accent" | "success" | "warning" | "danger";

interface BadgeProps {
  tone?: BadgeTone;
  /** Small status dot before the label; glows when the theme supports it. */
  dot?: boolean;
  /** Row 419 (owner, 2026-11-26): a FILLED pill for the states
   *  that must catch the eye — "alert" is a solid bright red,
   *  "caution" a solid amber. The standard badge carries its
   *  tone in a small dot on stamped metal (row 155), which the
   *  owner called a passive indicator on the item page: an
   *  unavailable item looked the same as an available one but
   *  for the dot. Emphasis fills the whole pill. */
  emphasis?: "alert" | "caution";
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
