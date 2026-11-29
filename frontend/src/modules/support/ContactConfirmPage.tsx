import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Alert, Spinner } from "../../components";
import { useT } from "../../i18n/LocaleContext";
import { AuthLayout } from "../core/auth/AuthLayout";
import { confirmContact } from "./api";

/** The landing page of the contact confirmation link
 *  (/contact/confirm?token=…): the click IS the delivery —
 *  it creates the guest's ticket in the support desk. An
 *  unknown, used, or expired token gets one generic failure
 *  that points back at the form. */
export default function ContactConfirmPage() {
  const t = useT();
  const [params] = useSearchParams();
  const [state, setState] = useState<"working" | "done" | "failed">("working");
  const started = useRef(false);

  useEffect(() => {
    if (started.current) return;
    started.current = true;
    const token = params.get("token") ?? "";
    if (!token) {
      setState("failed");
      return;
    }
    confirmContact(token)
      .then(() => setState("done"))
      .catch(() => setState("failed"));
    // Run once on mount.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <AuthLayout
      title={t("contact.confirmTitle")}
      footer={
        <>
          {t("contact.backHome")}{" "}
          <Link to="/" className="tv-auth-link">
            Toolbox Vault
          </Link>
        </>
      }
    >
      {state === "working" && (
        <p className="tv-auth-inline-row">
          <Spinner /> {t("contact.confirming")}
        </p>
      )}
      {state === "done" && (
        <div className="tv-stack">
          <h3>{t("contact.confirmedTitle")}</h3>
          <p className="tv-auth-muted">{t("contact.confirmedBody")}</p>
        </div>
      )}
      {state === "failed" && (
        <Alert tone="danger">
          {t("contact.confirmFailed")}{" "}
          <Link to="/contact" className="tv-auth-link">
            {t("contact.title")}
          </Link>
        </Alert>
      )}
    </AuthLayout>
  );
}
