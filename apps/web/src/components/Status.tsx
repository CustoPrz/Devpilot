import type { ActionStatus, RunStatus } from "../api/client";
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

const ACTION_LOOK: Record<ActionStatus, string> = {
  proposed: "waiting",
  approved: "running",
  executing: "running",
  executed: "succeeded",
  failed: "failed",
  rejected: "cancelled",
  expired: "cancelled",
};

/** Same marks as run status; "waiting for you" is the only one in human red. */
export function ActionStatusTag({ status }: { status: ActionStatus }) {
  const t = useT();
  return (
    <span className={`${styles.status} ${styles[ACTION_LOOK[status]]}`}>
      <span className={styles.mark} aria-hidden="true" />
      {t(`action.status.${status}`)}
    </span>
  );
}
