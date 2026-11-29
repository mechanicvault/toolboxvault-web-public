import { Navigate } from "react-router-dom";

/**
 * Row 454 (audit #22, owner agreed 2026-11-29): the orphan
 * /account page is gone — it duplicated Settings → Profile and
 * nothing in the menus led to it. The address itself stays as
 * an alias so a stale bookmark or an old link lands on the
 * real home, Settings → Profile, instead of a dead page.
 */
export default function AccountRedirect() {
  return <Navigate to="/settings/profile" replace />;
}
