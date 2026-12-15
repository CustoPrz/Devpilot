import { Link, useNavigate } from "@tanstack/react-router";
import { useState, type FormEvent } from "react";
import { useIntl } from "react-intl";

import {
  ApiError,
  useCreateRun,
  useFixtures,
  useProviders,
  useRuns,
  type ProviderId,
} from "../../api/client";
import { ReviewerTag, useProviderLabel } from "./Reviewer";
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
  const providers = useProviders();
  const providerLabel = useProviderLabel();
  const [prId, setPrId] = useState("");
  const [providerId, setProviderId] = useState<ProviderId>("fake");
  const selected = prId || fixtures.data?.[0]?.id || "";
  const chosen = providers.data?.find((p) => p.id === providerId);
  const ready = chosen?.state === "ready";
  const local = providers.data?.find((p) => p.id === "ollama");

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (!selected || !ready) return;
    create.mutate({ prId: selected, provider: providerId }, {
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
          <label className={styles.reviewerField}>
            <span className={styles.label}>{t("runs.new.reviewer")}</span>
            <select
              className={styles.select}
              value={providerId}
              onChange={(e) => setProviderId(e.target.value as ProviderId)}
              disabled={!providers.data}
              aria-describedby="new-run-provider-hint"
            >
              {(providers.data ?? []).map((p) => (
                <option key={p.id} value={p.id} disabled={p.state !== "ready"}>
                  {p.state === "ready"
                    ? providerLabel(p)
                    : t(`provider.state.${p.state}`, { label: providerLabel(p) })}
                </option>
              ))}
            </select>
          </label>
          <Button variant="primary" type="submit" disabled={!selected || !ready || create.isPending}>
            {create.isPending ? t("runs.new.starting") : t("runs.new.submit")}
          </Button>
        </form>
        <p id="new-run-hint" className={styles.hint}>
          {t("runs.new.hint")}
        </p>
        <p id="new-run-provider-hint" className={styles.hint}>
          {chosen?.id === "ollama"
            ? t("provider.ollama.hint", { model: chosen.model })
            : t("provider.fake.hint")}
          {local && local.state !== "ready" ? (
            <>
              {" "}
              {t("provider.ollama.unavailable", { model: local.model })}
            </>
          ) : null}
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
            <SampleTag>{t("common.sample")}</SampleTag> {t("runs.sampleNote")}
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
                    <ReviewerTag provider={run.provider} model={run.model} />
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
