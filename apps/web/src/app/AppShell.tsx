import { useQueryClient } from "@tanstack/react-query";
import { Link, Navigate, Outlet, useRouterState } from "@tanstack/react-router";
import { useEffect } from "react";

import { ApiError, keys, useActions, useLogout, useSession } from "../api/client";
import { ErrorState, InlineError, Loading } from "../components/States";
import { useLocale, useT, type Locale } from "../i18n";
import { DemoNotice } from "./DemoNotice";
import styles from "./AppShell.module.css";

const LOCALES: { id: Locale; label: string }[] = [
  { id: "en", label: "English" },
  { id: "es", label: "Español" },
];

/** Re-checks the session whenever any request answers 401 (expired or revoked session). */
function useSessionExpiry() {
  const qc = useQueryClient();
  useEffect(
    () =>
      qc.getQueryCache().subscribe((event) => {
        const error = event.query.state.error;
        if (event.type === "updated" && error instanceof ApiError && error.status === 401) {
          void qc.invalidateQueries({ queryKey: keys.session });
        }
      }),
    [qc],
  );
}

export function LanguageSwitch() {
  const t = useT();
  const { locale, setLocale } = useLocale();
  return (
    <fieldset className={styles.lang}>
      <legend className="visually-hidden">{t("nav.language")}</legend>
      {LOCALES.map((l) => (
        <button
          key={l.id}
          type="button"
          lang={l.id}
          aria-pressed={locale === l.id}
          onClick={() => setLocale(l.id)}
        >
          {l.label}
        </button>
      ))}
    </fieldset>
  );
}

export function AppShell() {
  const t = useT();
  const session = useSession();
  const logout = useLogout();
  const pathname = useRouterState({ select: (s) => s.location.pathname });
  const signedIn = session.data?.mode === "local" || !!session.data?.user;
  const waiting = useActions("pending", signedIn && pathname !== "/signin");
  useSessionExpiry();

  if (pathname === "/signin") return <Outlet />;
  if (session.isPending) {
    return (
      <div className={styles.gate}>
        <Loading what={t("app.session")} />
      </div>
    );
  }
  if (session.isError) {
    return (
      <div className={styles.gate}>
        <ErrorState message={t("app.sessionError")} onRetry={() => void session.refetch()} />
      </div>
    );
  }
  if (session.data.mode === "github" && !session.data.user) return <Navigate to="/signin" />;

  const user = session.data.user;
  const pending = waiting.data?.filter((a) => a.status === "proposed").length ?? 0;
  return (
    <div className={styles.shell}>
      <nav className={styles.nav} aria-label={t("nav.label")}>
        <div className={styles.brand}>
          devpilot<span aria-hidden="true">.</span>
        </div>
        <Link to="/runs" className={styles.item} activeProps={{ "aria-current": "page" }}>
          {t("nav.runs")}
        </Link>
        <Link to="/approvals" className={styles.item} activeProps={{ "aria-current": "page" }}>
          {t("nav.approvals")}
          {pending ? (
            <>
              <span className={styles.count} aria-hidden="true">
                {pending}
              </span>
              <span className="visually-hidden">
                {", "}
                {t("nav.approvalsWaiting", { count: pending })}
              </span>
            </>
          ) : null}
        </Link>
        <Link to="/evals" className={styles.item} activeProps={{ "aria-current": "page" }}>
          {t("nav.evals")}
        </Link>
        <div className={styles.foot}>
          {user ? (
            <div className={styles.user}>
              <span className={styles.login}>{user.login}</span>
              <button
                type="button"
                className={styles.signOut}
                onClick={() => logout.mutate()}
                disabled={logout.isPending}
                aria-label={t("nav.signOutAs", { login: user.login })}
                title={t("nav.signOutAs", { login: user.login })}
              >
                {t("nav.signOut")}
              </button>
            </div>
          ) : (
            <span className={styles.workspace}>
              {session.data.demo ? t("nav.demoMode") : t("nav.localMode")}
            </span>
          )}
          {logout.isError ? (
            <InlineError className={styles.footError}>{t("nav.signOutError")}</InlineError>
          ) : null}
          <LanguageSwitch />
        </div>
      </nav>
      <main className={styles.main}>
        {session.data.demo ? <DemoNotice /> : null}
        <Outlet />
      </main>
    </div>
  );
}
