import { useState } from "react";
import { useIntl } from "react-intl";

import type { Step } from "../../api/client";
import { useFormatDuration, useT } from "../../i18n";
import type { MessageKey } from "../../i18n/en";
import styles from "./StepLedger.module.css";

// Backend step names are stable English identifiers; translate the known ones.
const SYSTEM_STEPS: Record<string, MessageKey> = {
  "Snapshot pull request": "steps.name.snapshot",
  "Model call": "steps.kind.model",
  "Validate output schema": "steps.name.schema",
  "Validate line references": "steps.name.lines",
};

function Value({ value }: { value: unknown }) {
  if (value === null || value === undefined) return <>–</>;
  if (typeof value === "string" || typeof value === "number" || typeof value === "boolean") {
    return <>{String(value)}</>;
  }
  if (Array.isArray(value) && value.every((v) => typeof v !== "object")) {
    return <>{value.length ? value.join(", ") : "–"}</>;
  }
  return <pre className={styles.json}>{JSON.stringify(value, null, 2)}</pre>;
}

function Pairs({ data }: { data: Record<string, unknown> }) {
  const t = useT();
  const entries = Object.entries(data);
  if (!entries.length) return <p className={styles.none}>{t("steps.detail.empty")}</p>;
  return (
    <dl className={styles.pairs}>
      {entries.map(([k, v]) => (
        <div key={k} className={styles.pair}>
          <dt>{k.replace(/_/g, " ")}</dt>
          <dd>
            <Value value={v} />
          </dd>
        </div>
      ))}
    </dl>
  );
}

/**
 * The step ledger: a numbered sequence of what the run did, each with a duration rule
 * proportional to its share of total run time (DESIGN.md "Signature: Step ledger").
 */
export function StepLedger({
  steps,
  totalMs,
  live,
}: {
  steps: Step[];
  totalMs: number;
  live: ReadonlySet<string>;
}) {
  const t = useT();
  const intl = useIntl();
  const duration = useFormatDuration();
  const [open, setOpen] = useState<ReadonlySet<string>>(new Set());
  const toggle = (id: string) =>
    setOpen((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });

  return (
    <ol className={styles.ledger}>
      {steps.map((step, i) => {
        const expanded = open.has(step.id);
        const share = step.duration_ms != null && totalMs > 0 ? step.duration_ms / totalMs : 0;
        return (
          <li
            key={step.id}
            className={[styles.step, styles[step.kind], live.has(step.id) ? styles.settle : ""].join(" ")}
          >
            <button
              type="button"
              className={styles.row}
              aria-expanded={expanded}
              aria-controls={`step-${step.id}`}
              onClick={() => toggle(step.id)}
            >
              <span className={styles.n}>{String(i + 1).padStart(2, "0")}</span>
              <span className={styles.name}>
                {step.kind === "tool" ? <code>{step.name}</code> : (SYSTEM_STEPS[step.name] ? t(SYSTEM_STEPS[step.name]!) : step.name)}
                {step.kind !== "model" ? <span className={styles.kind}>{t(`steps.kind.${step.kind}`)}</span> : null}
              </span>
              <span className={styles.dur}>
                {step.state === "running"
                  ? t("steps.running")
                  : step.state === "failed"
                    ? t("steps.failed")
                    : duration(step.duration_ms)}
              </span>
              <span
                className={styles.rule}
                style={{ width: `${share >= 0.005 ? share * 100 : 0}%` }}
                title={t("steps.share", {
                  percent: intl.formatNumber(share * 100, { maximumFractionDigits: 1 }),
                })}
                aria-hidden="true"
              />
            </button>
            {expanded ? (
              <div id={`step-${step.id}`} className={styles.detail}>
                <h4>{t("steps.detail.input")}</h4>
                <Pairs data={step.input} />
                <h4>{t("steps.detail.output")}</h4>
                <Pairs data={step.output} />
                {step.usage ? (
                  <>
                    <h4>{t("steps.detail.usage")}</h4>
                    <p className={styles.usage}>
                      {t("run.tokens.value", {
                        input: intl.formatNumber(step.usage.input_tokens),
                        output: intl.formatNumber(step.usage.output_tokens),
                      })}
                      {step.usage.estimated ? ` (${t("common.estimated")})` : ""}
                    </p>
                  </>
                ) : null}
                {step.error ? (
                  <>
                    <h4>{t("steps.detail.error")}</h4>
                    <p className={styles.usage}>{step.error}</p>
                  </>
                ) : null}
              </div>
            ) : null}
          </li>
        );
      })}
    </ol>
  );
}
