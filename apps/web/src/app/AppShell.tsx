import { Link, Outlet } from "@tanstack/react-router";

import { useLocale, useT, type Locale } from "../i18n";
import styles from "./AppShell.module.css";

const LOCALES: { id: Locale; label: string }[] = [
  { id: "en", label: "English" },
  { id: "es", label: "Español" },
];

export function AppShell() {
  const t = useT();
  const { locale, setLocale } = useLocale();
  return (
    <div className={styles.shell}>
      <nav className={styles.nav} aria-label={t("nav.label")}>
        <div className={styles.brand}>
          devpilot<span aria-hidden="true">.</span>
        </div>
        <Link to="/runs" className={styles.item} activeProps={{ "aria-current": "page" }}>
          {t("nav.runs")}
        </Link>
        <div className={styles.foot}>
          <span>{t("nav.workspace", { name: "personal" })}</span>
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
        </div>
      </nav>
      <main className={styles.main}>
        <Outlet />
      </main>
    </div>
  );
}
