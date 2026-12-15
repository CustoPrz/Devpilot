import { Link } from "@tanstack/react-router";
import { useState } from "react";
import { useIntl } from "react-intl";

import {
  ApiError,
  useEvalSuite,
  useEvals,
  useProviders,
  useStartEval,
  type ProviderId,
} from "../../api/client";
import { Button } from "../../components/Button";
import { Empty, ErrorState, InlineError, Loading } from "../../components/States";
import { useFormatDuration, useT } from "../../i18n";
import type { MessageKey } from "../../i18n/en";
import { ReviewerTag, useProviderLabel } from "../runs/Reviewer";
import styles from "./Evals.module.css";
import { EvalProgress, FoundScore } from "./parts";

const START_ERRORS: Record<string, MessageKey> = {
  provider_not_enabled: "evals.error.provider_not_enabled",
  suite_invalid: "evals.error.suite_invalid",
  demo_rate_limited: "demo.error.rate_limited",
  demo_busy: "demo.error.busy",
};

/** Eval Lab: run the review agent over cases with an answer key; scoring is code (ADR-0012). */
export function EvalsPage() {
  const t = useT();
  const intl = useIntl();
  const duration = useFormatDuration();
  const suite = useEvalSuite();
  const evals = useEvals();
  const providers = useProviders();
  const providerLabel = useProviderLabel();
  const start = useStartEval();
  const [providerId, setProviderId] = useState<ProviderId>("fake");
  const chosen = providers.data?.find((p) => p.id === providerId);
  const expected = suite.data?.cases.reduce((n, c) => n + c.expected.length, 0) ?? 0;
  const code = start.error instanceof ApiError ? start.error.message : "";

  return (
    <div className={styles.page}>
      <header className={styles.head}>
        <h1 className={styles.title}>{t("evals.title")}</h1>
      </header>

      <section className={styles.start} aria-labelledby="evals-start">
        <h2 id="evals-start" className={styles.sectionTitle}>
          {t("evals.start.title")}
        </h2>
        {suite.isPending ? (
          <Loading what={t("evals.suite.loading")} rows={1} />
        ) : suite.isError ? (
          <InlineError onRetry={() => void suite.refetch()}>{t("evals.suite.error")}</InlineError>
        ) : (
          <p className={styles.help}>
            {t("evals.suite.summary", { cases: suite.data.cases.length, expected })}
          </p>
        )}
        <form
          className={styles.form}
          onSubmit={(e) => {
            e.preventDefault();
            start.mutate(providerId);
          }}
        >
          <label className={styles.field}>
            <span className={styles.label}>{t("runs.new.reviewer")}</span>
            <select
              className={styles.select}
              value={providerId}
              onChange={(e) => setProviderId(e.target.value as ProviderId)}
              disabled={!providers.data}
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
          <Button
            variant="primary"
            type="submit"
            disabled={!suite.data || chosen?.state !== "ready" || start.isPending}
          >
            {start.isPending ? t("evals.start.starting") : t("evals.start.submit")}
          </Button>
        </form>
        <p className={styles.help}>
          {providerId === "ollama" ? t("evals.start.hintLocal") : t("evals.start.hintFake")}
        </p>
        {start.isError ? (
          <InlineError>{t(START_ERRORS[code] ?? "evals.error.generic")}</InlineError>
        ) : null}
      </section>

      <section className={styles.list} aria-labelledby="evals-results">
        <h2 id="evals-results" className={styles.sectionTitle}>
          {t("evals.results.title")}
        </h2>
        {evals.isPending ? (
          <Loading what={t("evals.results.loading")} />
        ) : evals.isError ? (
          <ErrorState message={t("evals.results.error")} onRetry={() => void evals.refetch()} />
        ) : evals.data.length === 0 ? (
          <Empty>{t("evals.results.empty")}</Empty>
        ) : (
          <table className={styles.table}>
            <caption className="visually-hidden">{t("evals.results.caption")}</caption>
            <thead>
              <tr>
                <th scope="col">{t("evals.col.reviewer")}</th>
                <th scope="col">{t("evals.col.found")}</th>
                <th scope="col" className={styles.num}>
                  {t("evals.col.unexpected")}
                </th>
                <th scope="col" className={styles.num}>
                  {t("evals.col.dropped")}
                </th>
                <th scope="col" className={styles.num}>
                  {t("evals.col.duration")}
                </th>
                <th scope="col">{t("evals.col.started")}</th>
                <th scope="col">{t("runs.col.agent")}</th>
              </tr>
            </thead>
            <tbody>
              {evals.data.map((ev) => (
                <tr key={ev.id}>
                  <td>
                    <Link
                      to="/evals/$evalId"
                      params={{ evalId: ev.id }}
                      className={styles.rowLink}
                      aria-label={t("evals.open", {
                        reviewer: ev.provider === "fake" ? t("provider.scripted") : (ev.model ?? ev.provider),
                        when: intl.formatDate(ev.created_at, { dateStyle: "medium", timeStyle: "medium" }),
                      })}
                    >
                      <ReviewerTag provider={ev.provider} model={ev.model} recorded={ev.recorded} />
                    </Link>
                  </td>
                  <td>
                    {ev.status === "running" ? (
                      <EvalProgress totals={ev.totals} />
                    ) : (
                      <FoundScore totals={ev.totals} />
                    )}
                  </td>
                  <td className={`${styles.num} tnum`}>
                    {ev.status === "running" ? "–" : ev.totals.unexpected}
                  </td>
                  <td className={`${styles.num} tnum`}>
                    {ev.status === "running" ? "–" : ev.totals.dropped}
                  </td>
                  <td className={`${styles.num} ${styles.mono}`}>{duration(ev.totals.duration_ms)}</td>
                  <td className="tnum">
                    {intl.formatDate(ev.created_at, { dateStyle: "medium", timeStyle: "short" })}
                  </td>
                  <td className={styles.mono}>{ev.agent_version}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </div>
  );
}
