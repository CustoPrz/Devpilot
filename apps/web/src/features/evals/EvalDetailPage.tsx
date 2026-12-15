import { Link } from "@tanstack/react-router";
import { useIntl } from "react-intl";

import { ApiError, useEval, type EvalCaseResult, type EvalDetail } from "../../api/client";
import { ErrorState, Loading, SampleTag } from "../../components/States";
import { Status } from "../../components/Status";
import { useFormatDuration, useT } from "../../i18n";
import { evalRoute } from "../../router";
import { ReviewerTag } from "../runs/Reviewer";
import styles from "./Evals.module.css";
import { EvalProgress, FoundScore } from "./parts";

export function EvalDetailPage() {
  const t = useT();
  const { evalId } = evalRoute.useParams();
  const ev = useEval(evalId);
  if (ev.isPending) {
    return (
      <div className={styles.pad}>
        <Loading what={t("evals.detail.loading")} rows={6} />
      </div>
    );
  }
  if (ev.isError) {
    const missing = ev.error instanceof ApiError && ev.error.status === 404;
    return (
      <div className={styles.pad}>
        <ErrorState
          message={missing ? t("evals.detail.notFound") : t("evals.detail.error")}
          {...(missing ? {} : { onRetry: () => void ev.refetch() })}
        />
      </div>
    );
  }
  return <Detail ev={ev.data} />;
}

function Detail({ ev }: { ev: EvalDetail }) {
  const t = useT();
  const intl = useIntl();
  const duration = useFormatDuration();
  const tokens =
    ev.totals.input_tokens == null
      ? "–"
      : t(ev.totals.usage_estimated ? "evals.tokensEstimated" : "evals.tokens", {
          input: intl.formatNumber(ev.totals.input_tokens),
          output: intl.formatNumber(ev.totals.output_tokens ?? 0),
        });

  return (
    <div className={styles.page}>
      <header className={styles.head}>
        <div className={styles.crumb}>
          <Link to="/evals">{t("nav.evals")}</Link> /{" "}
          {intl.formatDate(ev.created_at, { dateStyle: "medium", timeStyle: "short" })}
        </div>
        <h1 className={styles.title}>{t("evals.detail.title", { suite: ev.suite })}</h1>
        <dl className={styles.facts}>
          <div>
            <dt>{t("evals.col.reviewer")}</dt>
            <dd>
              <ReviewerTag provider={ev.provider} model={ev.model} recorded={ev.recorded} detailed />
            </dd>
          </div>
          <div>
            <dt>{t("evals.col.found")}</dt>
            <dd>
              {ev.status === "running" ? <EvalProgress totals={ev.totals} /> : <FoundScore totals={ev.totals} />}
            </dd>
          </div>
          <div>
            <dt>{t("evals.col.unexpected")}</dt>
            <dd className="tnum">{ev.totals.unexpected}</dd>
          </div>
          <div>
            <dt>{t("evals.col.dropped")}</dt>
            <dd className="tnum">{ev.totals.dropped}</dd>
          </div>
          <div>
            <dt>{t("evals.col.duration")}</dt>
            <dd className={styles.mono}>{duration(ev.totals.duration_ms)}</dd>
          </div>
          <div>
            <dt>{t("evals.col.tokens")}</dt>
            <dd className="tnum">{tokens}</dd>
          </div>
          <div>
            <dt>{t("runs.col.agent")}</dt>
            <dd className={styles.mono}>{ev.agent_version}</dd>
          </div>
        </dl>
        <p className={styles.help}>{t("evals.detail.how")}</p>
      </header>

      <div className={styles.cases}>
        {ev.cases.map((c) => (
          <CaseBlock key={c.case_id} c={c} />
        ))}
      </div>
    </div>
  );
}

function CaseBlock({ c }: { c: EvalCaseResult }) {
  const t = useT();
  const duration = useFormatDuration();
  const found = c.expected.filter((i) => i.finding).length;
  const done = c.run_status === "succeeded";
  return (
    <section className={styles.case} aria-labelledby={`case-${c.case_id}`}>
      <div className={styles.caseHead}>
        <h2 id={`case-${c.case_id}`} className={styles.caseTitle} lang="en">
          {c.title}
        </h2>
        <span className={styles.caseMeta}>
          <SampleTag>{t("common.sample")}</SampleTag>
          <code className={styles.mono}>{c.case_id}</code>
          <Status status={c.run_status} />
          <span className={styles.mono}>{duration(c.duration_ms)}</span>
          <Link to="/runs/$runId" params={{ runId: c.run_id }}>
            {t("evals.case.openRun")}
          </Link>
        </span>
      </div>
      {c.run_status === "failed" ? <p className={styles.help}>{t("evals.case.failed")}</p> : null}

      {c.expected.length === 0 ? (
        <p className={styles.help}>
          {done
            ? c.unexpected.length === 0
              ? t("evals.case.cleanPass")
              : t("evals.case.cleanNoise", { count: c.unexpected.length })
            : t("evals.case.clean")}
        </p>
      ) : (
        <>
          {done ? (
            <p className={styles.caseScore}>
              {t("evals.found", { found, expected: c.expected.length })}
            </p>
          ) : null}
          <ul className={styles.issues}>
            {c.expected.map(({ issue, finding }) => (
              <li
                key={issue.id}
                className={finding ? styles.issueFound : done ? styles.issueMissed : styles.issuePending}
              >
                <span className={styles.verdict}>
                  {finding
                    ? t("evals.case.found")
                    : c.run_status === "failed" || c.run_status === "cancelled"
                      ? t("evals.case.notScored")
                      : done
                        ? t("evals.case.missed")
                        : t("evals.case.pending")}
                </span>
                <span className={styles.issueBody}>
                  <span lang="en">{issue.title}</span>
                  <span className={styles.where}>
                    {issue.file}:{issue.lines[0]}
                    {issue.lines[1] !== issue.lines[0] ? `–${issue.lines[1]}` : ""}
                  </span>
                  {finding ? (
                    <span className={styles.said}>
                      {t("evals.case.said")} <q className={styles.agent} lang="en">
                        {finding.title}
                      </q>{" "}
                      <span className={styles.where}>
                        {t("evals.case.line", { line: finding.line })}
                      </span>
                    </span>
                  ) : null}
                </span>
              </li>
            ))}
          </ul>
        </>
      )}

      {c.acceptable.length > 0 ? (
        <>
          <h3 className={styles.subTitle}>{t("evals.case.acceptable")}</h3>
          <ul className={styles.plain}>
            {c.acceptable.map(({ issue, finding }) => (
              <li key={issue.id}>
                {issue.title}
                {finding ? (
                  <>
                    {" "}
                    <q className={styles.agent}>{finding.title}</q>
                  </>
                ) : null}
              </li>
            ))}
          </ul>
        </>
      ) : null}

      {c.unexpected.length > 0 ? (
        <>
          <h3 className={styles.subTitle}>{t("evals.case.unexpected")}</h3>
          <ul className={styles.plain}>
            {c.unexpected.map((f) => (
              <li key={`${f.file}:${f.line}:${f.title}`}>
                <q className={styles.agent}>{f.title}</q>{" "}
                <span className={styles.where}>
                  {f.file}:{f.line}
                </span>
              </li>
            ))}
          </ul>
        </>
      ) : null}
      {c.dropped > 0 ? (
        <p className={styles.help}>{t("evals.case.dropped", { count: c.dropped })}</p>
      ) : null}
    </section>
  );
}
