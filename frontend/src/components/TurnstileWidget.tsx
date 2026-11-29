import { useEffect, useRef } from "react";

/* Cloudflare Turnstile, shared by the public doors (the contact
 * form, row 384; the signup form carries its own inline copy
 * from row 383). Renders interaction-only: invisible unless
 * Cloudflare wants a word with the visitor. The parent passes
 * the site key it got from the door's gate read — with no key
 * the check is not armed and this renders nothing. The token
 * is reported through onToken ("" when it expires or errors);
 * the SERVER verifies it — this widget only proves a browser
 * was here. */
declare global {
  interface Window {
    turnstile?: {
      render: (
        el: HTMLElement,
        opts: {
          sitekey: string;
          appearance?: string;
          callback?: (token: string) => void;
          "expired-callback"?: () => void;
          "error-callback"?: () => void;
        },
      ) => string;
      remove: (id: string) => void;
    };
  }
}

export function TurnstileWidget({
  siteKey,
  onToken,
}: {
  siteKey: string;
  onToken: (token: string) => void;
}) {
  const seat = useRef<HTMLDivElement>(null);
  const widget = useRef<string | null>(null);
  const report = useRef(onToken);
  report.current = onToken;

  useEffect(() => {
    if (!siteKey || !seat.current) return;
    let cancelled = false;
    const render = () => {
      if (cancelled || !window.turnstile || !seat.current) return;
      if (widget.current !== null) return;
      widget.current = window.turnstile.render(seat.current, {
        sitekey: siteKey,
        appearance: "interaction-only",
        callback: (token) => report.current(token),
        "expired-callback": () => report.current(""),
        "error-callback": () => report.current(""),
      });
    };
    if (window.turnstile) {
      render();
    } else {
      const script = document.createElement("script");
      script.src =
        "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit";
      script.async = true;
      script.onload = render;
      document.head.appendChild(script);
    }
    return () => {
      cancelled = true;
      if (window.turnstile && widget.current !== null) {
        window.turnstile.remove(widget.current);
        widget.current = null;
      }
    };
  }, [siteKey]);

  if (!siteKey) return null;
  return <div ref={seat} className="tv-turnstile-seat" />;
}
