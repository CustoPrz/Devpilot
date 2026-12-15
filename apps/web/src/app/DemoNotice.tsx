import { useT } from "../i18n";
import styles from "./AppShell.module.css";

export const SOURCE_URL = "https://github.com/CustoPrz/Devpilot";

/** Public demo only: says what is live, what is recorded, and that nothing leaves the demo. */
export function DemoNotice() {
  const t = useT();
  return (
    <aside className={styles.demo} aria-label={t("demo.label")}>
      <strong>{t("demo.title")}</strong> {t("demo.body")}{" "}
      <a href={SOURCE_URL} target="_blank" rel="noreferrer">
        {t("demo.source")}
        <span className="visually-hidden"> {t("common.newTab")}</span>
      </a>
    </aside>
  );
}
