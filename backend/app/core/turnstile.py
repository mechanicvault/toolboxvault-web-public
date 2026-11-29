"""Cloudflare Turnstile verification (sheet row 383).

The visitor-side bot check on the public doors (signup today,
the public contact form next). The widget runs in the visitor's
browser under the SITE key (public — the signup gate view hands
it out); the browser's answer token comes back with the form,
and the server trades it + the SECRET key at Cloudflare's
siteverify endpoint before believing it.

Arming: the check is live only when BOTH keys are configured
(server .env: TURNSTILE_SITE_KEY / TURNSTILE_SECRET_KEY).
Unarmed, `armed()` is False and callers skip the check — the
doors' other traps (per-IP budget, honeypot, fill-time) still
apply, and the site key the gate view carries is empty so the
form renders no widget. Turning the check on is a config
change, never a deploy.
"""

import httpx

from app.core.config import settings

SITEVERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"


class TurnstileUnavailable(Exception):
    """Siteverify could not be reached or answered nonsense —
    distinct from a negative verdict, so the door can answer
    'try again shortly' instead of accusing the visitor."""


def site_key() -> str:
    """The public site key the form renders its widget with
    ("" when the check is not armed)."""
    return settings.turnstile_site_key.strip()


def armed() -> bool:
    return bool(
        settings.turnstile_site_key.strip()
        and settings.turnstile_secret_key.strip()
    )


def verify(token: str, remote_ip: str = "") -> bool:
    """Cloudflare's verdict on one widget token. Raises
    TurnstileUnavailable on transport/parse failure."""
    data = {
        "secret": settings.turnstile_secret_key.strip(),
        "response": token,
    }
    if remote_ip:
        data["remoteip"] = remote_ip
    try:
        with httpx.Client(timeout=10.0, trust_env=False) as client:
            response = client.post(SITEVERIFY_URL, data=data)
        body = response.json()
    except Exception as exc:
        raise TurnstileUnavailable(str(exc)) from exc
    if not isinstance(body, dict) or "success" not in body:
        raise TurnstileUnavailable("siteverify answered no verdict")
    return bool(body["success"])
