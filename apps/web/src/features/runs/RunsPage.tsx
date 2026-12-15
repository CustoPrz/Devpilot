import { Link, useNavigate } from "@tanstack/react-router";
import { useState, type FormEvent } from "react";
import { useIntl } from "react-intl";

import { ApiError, useCreateRun, useFixtures, useRuns } from "../../api/client";
import { Button } from "../../components/Button";
import { Empty, ErrorState, Loading, SampleTag } from "../../components/States";
import { Status } from "../../components/Status";
import { useFormatDuration, useT } from "../../i18n";
import styles from "./RunsPage.module.css";

export function RunsPage() {
  const t = useT();
  const intl = useIntl();
  const duration = useFormatDuration();
  const navigate = useNavigate();
  const runs = useRuns();
  const fixtures = useFixtures();
  const create = useCreateRun();
  const [prId, setPrId] = useState("");
  const selected = prId || fixtures.data?.[0]?.id || "";

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (!selected) return;
    create.mutate(selected, {
      onSuccess: (run) => void navigate({ to: "/runs/$runId", params: { runId: run.id } }),
    });
  };

  return (
    <div className={styles.page}>
      <header className={styles.head}>
        <h1 className={styles.title}>{t("runs.title")}</h1>
      </header>

      <section className={styles.new} aria-labelledby="new-run">
        <h2 id="new-run" className={styles.sectionTitle}>
          {t("runs.new.title")}
        </h2>
        <form className={styles.form} onSubmit={onSubmit}>
          <label className={styles.field}>
            <span className={styles.label}>
              {t("runs.new.label")} <SampleTag>{t("common.sample")}</SampleTag>
            </span>
            <select
              className={styles.select}
              value={selected}
              onChange={(e) => setPrId(e.target.value)}
              disabled={!fixtures.data?.length}
              aria-describedby="new-run-hint"
            >
              {fixtures.data?.map((pr) => (
                <option key={pr.id} value={pr.id}>
                  {pr.repo} #{pr.number}: {pr.title}
                </option>
              ))}
            </select>
          </label>
          <Button variant="primary" type="submit" disabled={!selected || create.isPending}>
            {create.isPending ? t("runs.new.starting") : t("runs.new.submit")}
          </Button>
        </form>
        <p id="new-run-hint" className={styles.hint}>
          {t("runs.new.hint")}
        </p>
        {create.isError ? (
          <p className={styles.formError} role="alert">
            {t("runs.new.error", {
              detail: create.error instanceof ApiError ? create.error.message : "",
            })}
          </p>
        ) : null}
      </section>

      <section className={styles.list}>
        {runs.isPending ? (
          <Loading what={t("runs.title").toLowerCase()} />
        ) : runs.isError ? (
          <ErrorState message={t("runs.error")} onRetry={() => void runs.refetch()} />
        ) : runs.data.length === 0 ? (
          <Empty>{t("runs.empty")}</Empty>
        ) : (
          <>
          <p className={styles.sampleNote}>
            <SampleTag title={t("common.fakeProviderHint")}>{t("common.sample")}</SampleTag> {t("runs.sampleNote")}
          </p>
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
