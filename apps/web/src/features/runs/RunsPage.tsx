import { Link } from "@tanstack/react-router";
import { useIntl } from "react-intl";

import { useRuns } from "../../api/client";
import { Empty, ErrorState, Loading, SampleTag } from "../../components/States";
import { Status } from "../../components/Status";
import { useFormatDuration, useT } from "../../i18n";
import { NewRunForm } from "./NewRunForm";
import { ReviewerTag } from "./Reviewer";
import styles from "./RunsPage.module.css";

export function RunsPage() {
  const t = useT();
  const intl = useIntl();
  const duration = useFormatDuration();
  const runs = useRuns();
  const hasSamples = runs.data?.some((r) => r.source === "fixture") ?? false;

  return (
    <div className={styles.page}>
      <header className={styles.head}>
        <h1 className={styles.title}>{t("runs.title")}</h1>
      </header>

      <NewRunForm />

      <section className={styles.list}>
        {runs.isPending ? (
          <Loading what={t("runs.title").toLowerCase()} />
        ) : runs.isError ? (
          <ErrorState message={t("runs.error")} onRetry={() => void runs.refetch()} />
        ) : runs.data.length === 0 ? (
          <Empty>{t("runs.empty")}</Empty>
        ) : (
          <>
          {hasSamples ? (
            <p className={styles.sampleNote}>
              <SampleTag>{t("common.sample")}</SampleTag> {t("runs.sampleNote")}
            </p>
          ) : null}
          <table className={styles.table}>
            <caption className="visually-hidden">{t("runs.table.caption")}</caption>
            <thead>
              <tr>
                <th scope="col">{t("runs.col.status")}</th>
                <th scope="col">{t("runs.col.pr")}</th>
                <th scope="col" className={styles.num}>
                  {t("runs.col.findings")}
                </th>
                <th scope="col" className={styles.num}>
                  {t("runs.col.duration")}
                </th>
                <th scope="col">{t("runs.col.started")}</th>
                <th scope="col">{t("runs.col.reviewer")}</th>
                <th scope="col">{t("runs.col.agent")}</th>
              </tr>
            </thead>
            <tbody>
              {runs.data.map((run) => (
                <tr key={run.id}>
                  <td>
                    <Status status={run.status} />
                  </td>
                  <td>
                    <div className={styles.prCell}>
                      <Link to="/runs/$runId" params={{ runId: run.id }} className={styles.prLink}>
                        {run.pr.title}
                      </Link>
                      <span className={styles.repo}>
                        {run.pr.repo} #{run.pr.number}
                        {run.source === "fixture" ? (
                          <>
                            {" "}
                            <SampleTag>{t("common.sample")}</SampleTag>
                          </>
                        ) : null}
                      </span>
                    </div>
                  </td>
                  <td className={`${styles.num} tnum`}>
                    {run.status === "succeeded"
                      ? t("runs.findings.value", { kept: run.findings_kept, dropped: run.findings_dropped })
                      : "–"}
                  </td>
                  <td className={`${styles.num} ${styles.mono}`}>{duration(run.duration_ms)}</td>
                  <td className="tnum">
                    {intl.formatDate(run.created_at, { dateStyle: "medium", timeStyle: "short" })}
                  </td>
                  <td>
                    <ReviewerTag provider={run.provider} model={run.model} recorded={run.recorded} />
                  </td>
                  <td className={styles.mono}>{run.agent_version ?? "–"}</td>
                </tr>
              ))}
            </tbody>
          </table>
          </>
        )}
      </section>
    </div>
  );
}
