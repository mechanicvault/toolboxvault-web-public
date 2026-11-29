import { useEffect, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { Alert, Button, FormField, TextArea, TextInput } from "../../components";
import { TurnstileWidget } from "../../components/TurnstileWidget";
import { ApiError } from "../../lib/api";
import { useLocale, useT } from "../../i18n/LocaleContext";
import { AuthLayout } from "../core/auth/AuthLayout";
import { fetchContactGate, submitContact, type ContactGate } from "./api";

/** The public contact form (sheet row 384): an unregistered
 *  visitor's way to reach the support desk — linked from the
 *  landing page, the footer, and the sign-in door, where the
 *  locked-out visitor actually is.
 *
 *  Submitting delivers NOTHING by itself: the server parks the
 *  message as pending and emails the sender a confirmation
 *  link; only the click creates the ticket in the desk. The
 *  form carries the visitor traps (honeypot, the gate's
 *  fill-time stamp cookie, Turnstile while armed) — a person
 *  filling it in feels none of them. */
export default function ContactPage() {
  const t = useT();
  const { locale } = useLocale();
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [subject, setSubject] = useState("");
  const [message, setMessage] = useState("");
  const [honeypot, setHoneypot] = useState("");
  const [turnstileToken, setTurnstileToken] = useState("");
  const [gate, setGate] = useState<ContactGate | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState(false);

  useEffect(() => {
    let live = true;
    void fetchContactGate()
      .then((posture) => {
        if (live) setGate(posture);
      })
      .catch(() => {
        if (live) setGate({ turnstile_site_key: "" });
      });
    return () => {
      live = false;
    };
  }, []);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      await submitContact({
        name: name.trim(),
        email: email.trim(),
        subject: subject.trim(),
        message: message.trim(),
        website: honeypot,
        turnstile_token: turnstileToken || undefined,
        locale,
      });
      setSent(true);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t("contact.failed"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthLayout
      title={t("contact.title")}
      footer={
        <>
          {t("contact.backHome")}{" "}
          <Link to="/" className="tv-auth-link">
            Toolbox Vault
          </Link>
        </>
      }
    >
      {sent ? (
        <div className="tv-stack">
          <h3>{t("contact.sentTitle")}</h3>
          <p className="tv-auth-muted">{t("contact.sentBody")}</p>
        </div>
      ) : (
        <form onSubmit={onSubmit} noValidate className="tv-auth-form">
          <p className="tv-auth-muted">{t("contact.intro")}</p>
          <FormField label={t("contact.name")} htmlFor="ct-name" required>
            <TextInput
              id="ct-name"
              value={name}
              onChange={(e) => setName(e.target.value)}
              autoComplete="name"
              required
            />
          </FormField>
          <FormField label={t("contact.email")} htmlFor="ct-email" required>
            <TextInput
              id="ct-email"
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              autoComplete="email"
              required
            />
          </FormField>
          <FormField label={t("contact.subject")} htmlFor="ct-subject" required>
            <TextInput
              id="ct-subject"
              value={subject}
              onChange={(e) => setSubject(e.target.value)}
              required
            />
          </FormField>
          <FormField label={t("contact.message")} htmlFor="ct-message" required>
            <TextArea
              id="ct-message"
              value={message}
              onChange={(e) => setMessage(e.target.value)}
              rows={6}
              required
            />
          </FormField>
          {/* Row 384 honeypot: invisible to people, filled by
           *  bots — the server drops those submissions silently. */}
          <div className="tv-hp" aria-hidden="true">
            <label>
              Website
              <input
                type="text"
                name="website"
                tabIndex={-1}
                autoComplete="off"
                value={honeypot}
                onChange={(e) => setHoneypot(e.target.value)}
              />
            </label>
          </div>
          <TurnstileWidget
            siteKey={gate?.turnstile_site_key ?? ""}
            onToken={setTurnstileToken}
          />
          {error && <Alert tone="danger">{error}</Alert>}
          <Button type="submit" loading={busy} block>
            {busy ? t("contact.sending") : t("contact.submit")}
          </Button>
        </form>
      )}
    </AuthLayout>
  );
}
