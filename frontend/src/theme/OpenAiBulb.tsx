import { useEffect, useState } from "react";

import { api } from "../lib/api";
import { useAuth } from "../modules/core/AuthContext";

/**
 * THE API BULB (owner, sheet row 348, 2026-11-24; moved by
 * row 458, 2026-11-29): a permanent glowing bulb with NO
 * label of its own. It began in the header (rows 348/399);
 * row 458 takes it out of the header — it "just doesn't
 * look right there" — and seats it on the left rail's Home
 * button, immediately after the word Home. It renders for
 * EVERY logged-in account — "anyone can see it, but no one
 * will know what it is, it is essentially just a glowing bulb
 * to everyone except me" — and never for signed-out visitors.
 *
 * It mirrors the tracked OpenAI account balance (the same
 * status as the System Health AI line): green while the
 * credit is healthy, amber as it runs low (or when tracking
 * isn't set up / can't be read), red when it's nearly out or
 * OpenAI has answered out-of-credits. The endpoint answers
 * amounts only to operators; every account gets the status.
 * The server caches the spend pull for 30 minutes, so this
 * fetch is cheap.
 */
export function OpenAiBulb() {
  const { user } = useAuth();
  const [status, setStatus] = useState<string>("unknown");

  useEffect(() => {
    if (!user) return;
    let live = true;
    api<{ status?: string }>("/admin/openai-balance")
      .then((data) => {
        if (live) setStatus(data.status ?? "unknown");
      })
      .catch(() => {
        if (live) setStatus("unknown");
      });
    return () => {
      live = false;
    };
  }, [user]);

  if (!user) return null;
  return <span className="tv-api-bulb" data-status={status} aria-hidden="true" />;
}
