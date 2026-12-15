import { useEffect, useState, type ReactNode } from "react";

import { useT } from "../i18n";
import { Button } from "./Button";
import styles from "./States.module.css";

/** Skeleton rows matching real row height; after 2 s, say what is loading. */
export function Loading({ what, rows = 4 }: { what: string; rows?: number }) {
  const t = useT();
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    const id = window.setTimeout(() => setSlow(true), 2000);
    return () => window.clearTimeout(id);
  }, []);
  return (
    <div className={styles.loading} role="status" aria-live="polite">
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className={styles.skeleton} style={{ width: `${88 - i * 9}%` }} />
      ))}
      <span className={slow ? styles.slow : "visually-hidden"}>{t("common.loading", { what })}</span>
    </div>
  );
}

export function ErrorState({
  message,
  id,
  onRetry,
}: {
  message: string;
  id?: string;
  onRetry?: () => void;
}) {
  const t = useT();
  const [copied, setCopied] = useState(false);
  return (
    <div className={styles.error} role="alert">
      <p className={styles.errorText}>
        <span className={styles.glyph} aria-hidden="true" />
        {message}
      </p>
      {id ? (
        <p className={styles.errorId}>
          <code>{id}</code>
          <button
            type="button"
            className={styles.copy}
            onClick={() => {
              void navigator.clipboard.writeText(id).then(() => setCopied(true));
            }}
          >
            {copied ? t("common.copied") : t("common.copy")}
          </button>
        </p>
      ) : null}
      {onRetry ? <Button onClick={onRetry}>{t("common.retry")}</Button> : null}
    </div>
  );
}

/** A short error tied to one control or form: ink, explicit glyph, optional retry (DESIGN.md "States"). */
export function InlineError({
  children,
  id,
  className,
  onRetry,
}: {
  children: ReactNode;
  id?: string | undefined;
  className?: string | undefined;
  onRetry?: (() => void) | undefined;
}) {
  const t = useT();
  return (
    <div id={id} className={[styles.inline, className].filter(Boolean).join(" ")} role="alert">
      <p className={styles.errorText}>
        <span className={styles.glyph} aria-hidden="true" />
        <span>{children}</span>
      </p>
      {onRetry ? (
        <button type="button" className={styles.retry} onClick={onRetry}>
          {t("common.retry")}
        </button>
      ) : null}
    </div>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className={styles.empty}>{children}</p>;
}

/** Dashed tag that marks sample or simulated values (DESIGN.md "Sample data"). */
export function SampleTag({ children, title }: { children: ReactNode; title?: string }) {
  return (
    <span className={styles.sample} title={title}>
      {children}
    </span>
  );
}
