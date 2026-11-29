import { Navigate } from "react-router-dom";

/**
 * Sheet row 344 (owner, 2026-11-24): Site pulse moved out of
 * the admin area to its own left-menu page at /site-pulse.
 * The old admin address keeps working as a door, the same
 * way the retired dealer page's URLs redirect into their new
 * home — old bookmarks and links land on the live page.
 */
export default function SitePulseRedirect() {
  return <Navigate to="/site-pulse" replace />;
}
