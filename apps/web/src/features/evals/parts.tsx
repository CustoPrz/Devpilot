import type { EvalSummary } from "../../api/client";
import { Status } from "../../components/Status";
import { useT } from "../../i18n";
import styles from "./Evals.module.css";

type Totals = EvalSummary["totals"];

/** "2 of 5 found", plus one cell per expected issue: filled when found, open when missed. */
export function FoundScore({ totals }: { totals: Totals }) {
  const t = useT();
  return (
    <span className={styles.score}>
      <span className="tnum">{t("evals.found", { found: totals.found, expected: totals.expected })}</span>
      <span className={styles.cells} aria-hidden="true">
        {Array.from({ length: totals.expected }, (_, i) => (
          <span key={i} className={i < totals.found ? styles.cellOn : styles.cell} />
        ))}
      </span>
      {totals.failed ? (
        <span className={styles.failedNote}>{t("evals.failedCases", { count: totals.failed })}</span>
      ) : null}
    </span>
  );
}

export function EvalProgress({ totals }: { totals: Totals }) {
  const t = useT();
  return (
    <span className={styles.score}>
      <Status status="running" />
      <span className="tnum">{t("evals.progress", { done: totals.finished, cases: totals.cases })}</span>
    </span>
  );
}
