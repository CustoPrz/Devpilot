import { Link, Navigate, useSearch } from "@tanstack/react-router";

import { useSession } from "../api/client";
import { buttonClass } from "../components/Button";
import { ErrorState, InlineError, Loading } from "../components/States";
import { useT } from "../i18n";
import { LanguageSwitch } from "./AppShell";
import styles from "./SignInPage.module.css";

const ERRORS = ["state", "exchange", "github"] as const;
type SignInError = (typeof ERRORS)[number];

export function validateSignInSearch(search: Record<string, unknown>): { error?: SignInError } {
  const error = ERRORS.find((e) => e === search.error);
  return error ? { error } : {};
}

export function SignInPage() {
  const t = useT();
  const session = useSession();
  const { error } = useSearch({ from: "/signin" });

  if (session.isPending) return <Loading what={t("app.session")} />;
  if (session.isError) {
    return <ErrorState message={t("app.sessionError")} onRetry={() => void session.refetch()} />;
  }
  if (session.data.user) return <Navigate to="/runs" />;

  return (
    <div className={styles.page}>
      <header className={styles.top}>
        <span className={styles.brand}>
          devpilot<span aria-hidden="true">.</span>
        </span>
        <LanguageSwitch />
      </header>
      <main className={styles.card}>
        <h1 className={styles.title}>{t("signin.title")}</h1>
        {session.data.mode === "local" ? (
          <>
            <p className={styles.body}>{t("signin.local")}</p>
            <Link to="/runs" className={buttonClass("default")}>
              {t("signin.toRuns")}
            </Link>
          </>
        ) : (
          <>
            <p className={styles.body}>{t("signin.body")}</p>
            <ul className={styles.facts}>
              <li>{t("signin.fact.readOnly")}</li>
              <li>{t("signin.fact.noToken")}</li>
              <li>{t("signin.fact.choose")}</li>
            </ul>
            {error ? (
              <InlineError className={styles.error}>{t(`signin.error.${error}`)}</InlineError>
            ) : null}
            {/* A full-page navigation: the API redirects to GitHub and back. */}
            <a href="/api/auth/github/login" className={buttonClass("primary")}>
              {t("signin.github")}
            </a>
          </>
        )}
      </main>
    </div>
  );
}
