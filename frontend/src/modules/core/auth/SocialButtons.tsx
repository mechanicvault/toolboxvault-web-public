import { useEffect, useState } from "react";
import { HrefButton } from "../../../components";
import { api } from "../../../lib/api";
import { useT } from "../../../i18n/LocaleContext";

interface OAuthProviders {
  google: boolean;
  facebook: boolean;
}

/** Session copy of the last providers answer the server actually
 *  gave. The buttons render from it instantly on later login /
 *  signup views in the same session while a fresh answer loads. */
const CACHE_KEY = "tv-auth-providers";

function cachedProviders(): OAuthProviders | null {
  try {
    const raw = sessionStorage.getItem(CACHE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as OAuthProviders;
    return typeof parsed?.google === "boolean" ? parsed : null;
  } catch {
    return null;
  }
}

function storeProviders(p: OAuthProviders): void {
  try {
    sessionStorage.setItem(CACHE_KEY, JSON.stringify(p));
  } catch {
    /* storage unavailable — the retry below still covers us */
  }
}

/** Waits between providers attempts (row 243): the first retry
 *  lands fast, later ones spread out — a busy server or a deploy
 *  restart window is ridden out instead of surrendered to. */
const RETRY_WAITS_MS = [900, 2200, 4500];

/** "Continue with …" buttons for whichever social providers the server
 *  has configured (GET /core/auth/providers). Renders nothing when none
 *  are — the email form stays the only path, exactly as before.
 *
 *  Row 243 (owner report 2026-11-21: "ever so often when i get to
 *  the login page, there is no login with google option, i have to
 *  reload the page for it to show up"): the buttons used to ride on
 *  ONE fetch — a single transient failure (busy server, a deploy
 *  restart, a network blip) was treated as "no providers
 *  configured" and the buttons never rendered for that page view.
 *  Now the fetch retries with backoff before giving up, and the
 *  last known-good answer is kept for the session and rendered
 *  immediately, so one bad load never hides the Google button.
 *
 *  Plain <a> links, not API calls: the start endpoints are full-page
 *  redirects out to the provider and back.
 *
 *  Sweep C2 completion: when the sign-in door was reached with a
 *  kept destination, it rides the start URL as ?next= — the server
 *  validates it and seals it inside the signed OAuth state token,
 *  the one channel that survives the provider round trip, and the
 *  callback hands it to OAuthCallbackPage in the token fragment.
 *  No destination (a plain /login or /signup arrival) renders the
 *  bare start URLs exactly as before. */
export function SocialButtons({ next }: { next?: string | null }) {
  const t = useT();
  const nextQuery = next ? `?next=${encodeURIComponent(next)}` : "";
  const [providers, setProviders] = useState<OAuthProviders | null>(
    () => cachedProviders(),
  );

  useEffect(() => {
    let cancelled = false;
    const load = async () => {
      for (let attempt = 0; attempt <= RETRY_WAITS_MS.length; attempt++) {
        if (attempt > 0) {
          await new Promise((r) =>
            setTimeout(r, RETRY_WAITS_MS[attempt - 1]),
          );
          if (cancelled) return;
        }
        try {
          const p = await api<OAuthProviders>("/core/auth/providers");
          if (cancelled) return;
          storeProviders(p);
          setProviders(p);
          return;
        } catch {
          /* transient — fall through to the next attempt */
        }
      }
      // Every attempt failed: keep showing the session's last
      // known-good answer when there is one; only a session that
      // never got an answer concludes there are no providers.
      if (!cancelled && !cachedProviders()) {
        setProviders({ google: false, facebook: false });
      }
    };
    void load();
    return () => {
      cancelled = true;
    };
  }, []);

  if (!providers || (!providers.google && !providers.facebook)) return null;

  return (
    <div className="tv-auth-social">
      <p className="tv-auth-or">
        {t("auth.or")}
      </p>
      {providers.google && (
        <HrefButton href={`/api/core/auth/google/start${nextQuery}`} className="tv-auth-social-btn" variant="secondary" block>{t("auth.continueGoogle")}</HrefButton>
      )}
      {providers.facebook && (
        <HrefButton href={`/api/core/auth/facebook/start${nextQuery}`} className="tv-auth-social-btn" variant="secondary" block>{t("auth.continueFacebook")}</HrefButton>
      )}
    </div>
  );
}
