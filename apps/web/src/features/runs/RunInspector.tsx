import { Link, useNavigate } from "@tanstack/react-router";
import { useEffect, useState } from "react";
import { useIntl } from "react-intl";

import { ApiError, TERMINAL, useCancelRun, useRun, useRunEvents, type RunDetail } from "../../api/client";
import { Button } from "../../components/Button";
import { Empty, ErrorState, InlineError, Loading } from "../../components/States";
import { Status } from "../../components/Status";
import { useFormatDuration, useRichT, useT } from "../../i18n";
import { runRoute } from "../../router";
import { ProposeReview } from "../approvals/ProposeReview";
import { ProofSheet } from "./ProofSheet";
import { ReviewerTag } from "./Reviewer";
import styles from "./RunInspector.module.css";
import { StepLedger } from "./StepLedger";

const SEVERITY_RANK: Record<string, number> = { high: 0, medium: 1, low: 2 };

/** Milliseconds since `since`, re-rendering every second while `active`. */
function useElapsed(since: string | null | undefined, active: boolean): number | null {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!active) return;
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [active]);
  return since ? Math.max(0, now - Date.parse(since)) : null;
}

export function RunInspector() {
  const t = useT();
  const { runId } = runRoute.useParams();
  const run = useRun(runId);
  const live = useRunEvents(runId, run.data !== undefined && !TERMINAL.has(run.data.status));

  if (run.isPending) {
    return (
      <div className={styles.pad}>
        <Loading what={runId} rows={6} />
      </div>
    );
  }
  if (run.isError) {
    const missing = run.error instanceof ApiError && run.error.status === 404;
    return (
      <div className={styles.pad}>
        <ErrorState
          message={missing ? t("run.notFound") : t("run.error")}
          id={runId}
          {...(missing ? {} : { onRetry: () => void run.refetch() })}
        />
      </div>
    );
  }
  return <Inspector run={run.data} live={live} />;
}

function Inspector({ run, live }: { run: RunDetail; live: ReadonlySet<string> }) {
  const t = useT();
  const rt = useRichT();
  const intl = useIntl();
  const duration = useFormatDuration();
  const navigate = useNavigate({ from: runRoute.fullPath });
  const search = runRoute.useSearch();
  const cancel = useCancelRun(run.id);

  const kept = run.findings.filter((f) => f.status === "kept");
  const dropped = run.findings.filter((f) => f.status === "dropped");
  const reviewable = run.files.filter((f) => !f.excluded);
  // Run-wide labels, most serious first: F1 is always the finding to read first, and a label
  // means the same thing wherever it is quoted.
  const ordered = [...kept].sort(
    (a, b) =>
      (SEVERITY_RANK[a.severity] ?? 3) - (SEVERITY_RANK[b.severity] ?? 3) ||
      a.file.localeCompare(b.file) ||
      a.line - b.line,
  );
  const labels = new Map(ordered.map((f, i) => [f.id, `F${i + 1}`]));
  const worst = ordered[0];
  const defaultFile =
    run.files.find((f) => f.path === worst?.file) ?? reviewable[0] ?? run.files[0];
  const file = run.files.find((f) => f.path === search.file) ?? defaultFile;
  const lastStep = run.steps.at(-1);
  const totalMs =
    run.duration_ms ??
    (lastStep ? lastStep.offset_ms + (lastStep.duration_ms ?? 0) : 0);
  const canCancel = run.status === "queued" || run.status === "running";
  const active = !TERMINAL.has(run.status);
  const elapsed = useElapsed(run.started_at, active);

  return (
    <div className={styles.page}>
      <header className={styles.head}>
        <div className={styles.crumb}>
          <Link to="/runs">{t("nav.runs")}</Link> / {run.pr.repo} / {t("run.crumb.pr", { number: run.pr.number })}
        </div>
        <div className={styles.titleRow}>
          <h1 className={styles.title}>{run.pr.title}</h1>
          {canCancel ? (
            <Button onClick={() => cancel.mutate()} disabled={cancel.isPending}>
              {cancel.isPending ? t("run.cancelling") : t("run.cancel")}
            </Button>
          ) : null}
        </div>
        {cancel.isError ? (
          <InlineError className={styles.inlineError}>{t("run.cancel.error")}</InlineError>
        ) : null}
        <dl className={styles.facts}>
          <div>
            <dt>{t("run.fact.status")}</dt>
            <dd>
              <Status status={run.status} />
            </dd>
          </div>
          {run.pr.url ? (
            <div>
              <dt>{t("run.fact.pullRequest")}</dt>
              <dd>
                <a href={run.pr.url} target="_blank" rel="noreferrer" className={styles.external}>
                  {run.pr.repo} #{run.pr.number}
                  <span className="visually-hidden"> {t("common.newTab")}</span>
                </a>
              </dd>
            </div>
          ) : null}
          <div>
            <dt>{t("run.fact.agent")}</dt>
            <dd>
              {t("agent.codeReview")} <code className={styles.hash}>{run.agent_version ?? "–"}</code>
            </dd>
          </div>
          <div>
            <dt>{t("run.fact.provider")}</dt>
            <dd>
              <ReviewerTag provider={run.provider} model={run.model} detailed recorded={run.recorded} />
            </dd>
          </div>
          <div>
            <dt>{t("run.fact.created")}</dt>
            <dd className="tnum">{intl.formatDate(run.created_at, { dateStyle: "medium", timeStyle: "medium" })}</dd>
          </div>
          <div>
            <dt>{t("run.fact.duration")}</dt>
            <dd className={styles.mono}>{duration(run.duration_ms ?? (active ? elapsed : null))}</dd>
          </div>
          {run.input_tokens != null && run.output_tokens != null ? (
            <div>
              <dt>{t("run.fact.tokens")}</dt>
              <dd className="tnum">
                {t("run.tokens.value", {
                  input: intl.formatNumber(run.input_tokens),
                  output: intl.formatNumber(run.output_tokens),
                })}
                {run.usage_estimated ? ` (${t("common.estimated")})` : ""}
              </dd>
            </div>
          ) : null}
        </dl>
      </header>

      <div className={styles.body}>
        <aside className={styles.steps} aria-labelledby="steps-title">
          <h2 id="steps-title" className={styles.sectionTitle}>
            {t("steps.title")}
          </h2>
          {run.attempts > 1 ? <p className={styles.note}>{t("run.attempts", { n: run.attempts })}</p> : null}
          {run.steps.length === 0 ? (
            <p className={styles.note}>{run.status === "cancelled" ? t("run.cancelled.note") : t("steps.waiting")}</p>
          ) : (
            <StepLedger steps={run.steps} totalMs={totalMs} live={live} />
          )}
        </aside>

        <section className={styles.main} aria-labelledby="proof-title">
          <h2 id="proof-title" className={styles.sectionTitle}>
            {t("proof.title")}
          </h2>

          {run.status === "failed" ? (
            <ErrorState
              message={run.error ? `${t("run.failed.title")}: ${run.error}` : t("run.failed.title")}
              id={run.id}
            />
          ) : null}
          {run.status === "cancelled" && run.steps.length > 0 ? (
            <p className={styles.note}>{t("run.cancelled.note")}</p>
          ) : null}

          {run.summary ? (
            <div className={styles.summary}>
              <span className={styles.summaryLabel}>{t("run.summary.label")}</span>
              <p lang={run.provider === "fake" ? "en" : undefined}>{run.summary}</p>
            </div>
          ) : null}

          {!file ? (
            <Empty>{t("proof.waiting")}</Empty>
          ) : (
            <>
              {active ? <p className={styles.note}>{t("proof.running")}</p> : null}
              {run.status === "succeeded" && kept.length === 0 ? (
                <Empty>{t("proof.noFindings", { files: reviewable.length })}</Empty>
              ) : null}
              <ProofSheet
                files={run.files}
                findings={run.findings}
                labels={labels}
                file={file}
                findingId={search.finding}
                onSelectFile={(path) => void navigate({ search: { file: path }, replace: true })}
                onSelectFinding={(id) =>
                  void navigate({ search: (s) => ({ ...s, file: file.path, finding: id }), replace: true })
                }
              />
            </>
          )}

          <ProposeReview run={run} labels={labels} />

          {dropped.length > 0 ? (
            <div className={styles.dropped}>
              <h3>{t("proof.dropped.title")}</h3>
              <ul>
                {dropped.map((d) => (
                  <li key={d.id}>
                    <s>
                      {rt("proof.dropped.item", {
                        location: (
                          <code>
                            {d.file}:{d.line}
                          </code>
                        ),
                        title: d.title,
                      })}
                    </s>{" "}
                    {d.drop_reason
                      ? rt(`proof.dropReason.${d.drop_reason}`, { file: <code>{d.file}</code>, line: d.line })
                      : null}
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
        </section>
      </div>
    </div>
  );
}
