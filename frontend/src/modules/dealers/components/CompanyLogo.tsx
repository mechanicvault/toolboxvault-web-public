import { useState } from "react";
import type { DealerCompany } from "../types";

import cornwellMark from "../../../assets/brand-marks/cornwell.png";
import macMark from "../../../assets/brand-marks/mac.png";
import matcoMark from "../../../assets/brand-marks/matco.png";
import snaponMark from "../../../assets/brand-marks/snapon.png";

/* Row 193 (Ryan's pick, option 2, 2026-11-22): the big truck
 * brands' wide wordmarks shrink to a smudge in small tiles, so
 * small tiles show the brand's own compact mark instead — the
 * Snap-on S, the Matco hex emblem, the Cornwell circle emblem,
 * the Mac dome badge — harvested from the brands' own published
 * app icons, never redrawn. Matching is by the company's name;
 * any other company keeps its harvested logo. */
const COMPACT_MARKS: { match: (squashed: string) => boolean; src: string }[] = [
  { match: (s) => s.startsWith("snapon"), src: snaponMark },
  { match: (s) => s.startsWith("matco"), src: matcoMark },
  { match: (s) => s.startsWith("cornwell"), src: cornwellMark },
  { match: (s) => s === "mac" || s.startsWith("mactools"), src: macMark },
];

export function compactMarkFor(name: string): string | null {
  const squashed = name.toLowerCase().replace(/[^a-z0-9]/g, "");
  return COMPACT_MARKS.find((m) => m.match(squashed))?.src ?? null;
}

/**
 * The company's logo on a neutral tile (corporate directory,
 * 2026-10-19): the brand's official logo, contained — never
 * stretched, never a substitute. When the brand has no harvested
 * logo (or the stored file fails to load), the tile falls back to
 * the brand's initial as a clean text tile. Logos that are white
 * glyphs on transparency render on the dark tile variant.
 * Small tiles (height ≤ 56) show a big truck brand's compact
 * mark when the company is one of those brands (row 193).
 */
export function CompanyLogo({
  company,
  width = 132,
  height = 56,
}: {
  company: Pick<DealerCompany, "name" | "logo_url" | "logo_tile">;
  width?: number;
  height?: number;
}) {
  const [failed, setFailed] = useState(false);
  const dark = company.logo_tile === "dark";
  const mark = height <= 56 ? compactMarkFor(company.name) : null;
  const src = mark ?? company.logo_url;
  const showImage = Boolean(src) && !failed;
  return (
    <div
      className={`tv-logo-tile${dark ? " tv-logo-tile--dark" : ""}`}
      style={{ width, height }}
      aria-hidden={!showImage}
    >
      {showImage ? (
        <img
          src={src as string}
          alt={`${company.name} logo`}
          onError={() => setFailed(true)}
        />
      ) : (
        <span
          className="tv-logo-tile-initial"
          style={{ fontSize: Math.round(height * 0.44) }}
        >
          {company.name.charAt(0).toUpperCase()}
        </span>
      )}
    </div>
  );
}
