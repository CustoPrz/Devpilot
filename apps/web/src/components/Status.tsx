import type { RunStatus } from "../api/client";
import { useT } from "../i18n";
import styles from "./Status.module.css";

/** Status is always a word plus a mark; color is never the only signal (DESIGN.md). */
export function Status({ status }: { status: RunStatus }) {
  const t = useT();
  return (
    <span className={`${styles.status} ${styles[status]}`}>
      <span className={styles.mark} aria-hidden="true" />
      {t(`status.${status}`)}
    </span>
  );
}
