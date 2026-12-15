import { useNavigate } from "@tanstack/react-router";
import { useState, type FormEvent } from "react";

import {
  ApiError,
  useCreateRun,
  useFixtures,
  useProviders,
  usePulls,
  useRepos,
  useSession,
  type CreateRunBody,
  type ProviderId,
} from "../../api/client";
import { Button } from "../../components/Button";
import { InlineError, SampleTag } from "../../components/States";
import { useT } from "../../i18n";
import { useProviderLabel } from "./Reviewer";
import styles from "./RunsPage.module.css";

type Source = "github" | "fixture";

/** Starts a review. Sources: GitHub (when signed in with GitHub) and the labelled samples. */
export function NewRunForm() {
  const t = useT();
  const navigate = useNavigate();
  const session = useSession();
  const github = session.data?.mode === "github";
  const [source, setSource] = useState<Source | null>(null);
  const activeSource: Source = source ?? (github ? "github" : "fixture");

  const fixtures = useFixtures();
  const repos = useRepos(github && activeSource === "github");
  const [repoKey, setRepoKey] = useState("");
  const repoList = repos.data?.repos ?? [];
  const repo = repoList.find((r) => `${r.installation_id}|${r.full_name}` === repoKey) ?? repoList[0];
  const onGitHub = github && activeSource === "github";
  const pulls = usePulls(repo?.installation_id ?? null, repo?.full_name ?? null, onGitHub);
  const [prNumber, setPrNumber] = useState<number | null>(null);
  const pull = pulls.data?.find((p) => p.number === prNumber) ?? pulls.data?.[0];
  const [prId, setPrId] = useState("");
  const fixtureId = prId || fixtures.data?.[0]?.id || "";

  const providers = useProviders();
  const providerLabel = useProviderLabel();
  const [providerId, setProviderId] = useState<ProviderId>("fake");
  const chosen = providers.data?.find((p) => p.id === providerId);
  const ready = chosen?.state === "ready";
  const local = providers.data?.find((p) => p.id === "ollama");
  const create = useCreateRun();

  const body: CreateRunBody | null =
    activeSource === "fixture"
      ? fixtureId
        ? { source: "fixture", pr_id: fixtureId, provider: providerId }
        : null
      : repo && pull
        ? {
            source: "github",
            installation_id: repo.installation_id,
            repo: repo.full_name,
            number: pull.number,
            provider: providerId,
          }
        : null;

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (!body || !ready) return;
    create.mutate(body, {
      onSuccess: (run) => void navigate({ to: "/runs/$runId", params: { runId: run.id } }),
    });
  };

  return (
    <section className={styles.new} aria-labelledby="new-run">
      <h2 id="new-run" className={styles.sectionTitle}>
        {t("runs.new.title")}
      </h2>

      {github ? (
        <fieldset className={styles.sources}>
          <legend className={styles.label}>{t("runs.new.source")}</legend>
          {(["github", "fixture"] as const).map((s) => (
            <label key={s} className={styles.sourceOption}>
              <input
                type="radio"
                name="source"
                value={s}
                checked={activeSource === s}
                onChange={() => setSource(s)}
              />
              {t(`runs.new.source.${s}`)}
            </label>
          ))}
        </fieldset>
      ) : null}

      <form className={styles.form} onSubmit={onSubmit}>
        {activeSource === "fixture" ? (
          <label className={styles.field}>
            <span className={styles.label}>
              {t("runs.new.label")} <SampleTag>{t("common.sample")}</SampleTag>
            </span>
            <select
              className={styles.select}
              value={fixtureId}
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
        ) : (
          <>
            <div className={styles.repoField}>
              <label className={styles.label} htmlFor="new-run-repo">
                {t("runs.new.repo")}
              </label>
              <select
                id="new-run-repo"
                className={styles.select}
                value={repo ? `${repo.installation_id}|${repo.full_name}` : ""}
                onChange={(e) => {
                  setRepoKey(e.target.value);
                  setPrNumber(null);
                }}
                disabled={!repoList.length}
                aria-describedby={repos.isError ? "new-run-repo-error" : "new-run-hint"}
              >
                {repos.isPending ? <option value="">{t("runs.new.repo.loading")}</option> : null}
                {repos.isError ? <option value="">{t("runs.new.unavailable")}</option> : null}
                {repos.data && repoList.length === 0 ? <option value="">{t("runs.new.repo.empty")}</option> : null}
                {repoList.map((r) => (
                  <option key={`${r.installation_id}|${r.full_name}`} value={`${r.installation_id}|${r.full_name}`}>
                    {r.full_name}
                  </option>
                ))}
              </select>
            </div>
            <div className={styles.field}>
              <label className={styles.label} htmlFor="new-run-pr">
                {t("runs.new.label")}
              </label>
              <select
                id="new-run-pr"
                className={styles.select}
                value={pull?.number ?? ""}
                onChange={(e) => setPrNumber(Number(e.target.value))}
                disabled={!pulls.data?.length}
                aria-describedby={pulls.isError ? "new-run-pr-error" : "new-run-hint"}
              >
                {!repo ? <option value="">—</option> : null}
                {repo && pulls.isPending && !pulls.isError ? (
                  <option value="">{t("runs.new.pr.loading")}</option>
                ) : null}
                {pulls.isError ? <option value="">{t("runs.new.unavailable")}</option> : null}
                {pulls.data?.length === 0 ? <option value="">{t("runs.new.pr.none")}</option> : null}
                {pulls.data?.map((p) => (
                  <option key={p.number} value={p.number}>
                    #{p.number}: {p.title}
                  </option>
                ))}
              </select>
            </div>
          </>
        )}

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
        <Button variant="primary" type="submit" disabled={!body || !ready || create.isPending}>
          {create.isPending ? t("runs.new.starting") : t("runs.new.submit")}
        </Button>
      </form>

      {onGitHub && (repos.isError || pulls.isError) ? (
        <div className={styles.fieldErrors}>
          {repos.isError ? (
            <InlineError id="new-run-repo-error" onRetry={() => void repos.refetch()}>
              {t("runs.new.repo.error")}
            </InlineError>
          ) : null}
          {pulls.isError ? (
            <InlineError id="new-run-pr-error" onRetry={() => void pulls.refetch()}>
              {t("runs.new.pr.error")}
            </InlineError>
          ) : null}
        </div>
      ) : null}

      <p id="new-run-hint" className={styles.hint} aria-live="polite">
        {!onGitHub ? (
          github || session.data?.demo ? t("runs.new.hint.samples") : t("runs.new.hint")
        ) : repos.isError || pulls.isError ? null : repos.data && repoList.length === 0 ? (
          <>
            {t("runs.new.repo.none")}{" "}
            {session.data?.install_url ? (
              <a href={session.data.install_url}>{t("runs.new.install")}</a>
            ) : null}
          </>
        ) : (
          <>
            {repo && pulls.data?.length === 0
              ? t("runs.new.pr.noneIn", { repo: repo.full_name })
              : t("runs.new.hint.github")}{" "}
            {session.data?.install_url ? (
              <a href={session.data.install_url}>{t("runs.new.installMore")}</a>
            ) : null}
          </>
        )}
        {onGitHub && repos.data?.unavailable.length ? (
          <>
            {" "}
            {t("runs.new.repo.unavailable", { accounts: repos.data.unavailable.join(", ") })}
          </>
        ) : null}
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
        <InlineError className={styles.formError}>
          {create.error instanceof ApiError && create.error.message === "demo_rate_limited"
            ? t("demo.error.rate_limited")
            : create.error instanceof ApiError && create.error.message === "demo_busy"
              ? t("demo.error.busy")
              : t("runs.new.error", {
                  detail: create.error instanceof ApiError ? create.error.message : "",
                })}
        </InlineError>
      ) : null}
    </section>
  );
}
