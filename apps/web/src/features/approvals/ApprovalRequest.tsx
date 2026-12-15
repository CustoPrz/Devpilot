import { Link } from "@tanstack/react-router";
import { useEffect, useRef } from "react";
import { useIntl } from "react-intl";

import { ApiError, useAction, useDecideAction, type ActionDetail } from "../../api/client";
import { ArmedButton, Button } from "../../components/Button";
import { ErrorState, InlineError, Loading, SampleTag } from "../../components/States";
import { ActionStatusTag } from "../../components/Status";
import { useT } from "../../i18n";
import type { MessageKey } from "../../i18n/en";
import styles from "./Approvals.module.css";

// Stable codes from the API, mapped to messages; an unknown code falls back to a generic one.
const DECIDE_ERRORS: Record<string, MessageKey> = {
  hash_mismatch: "action.error.hash_mismatch",
  not_pending: "action.error.not_pending",
  expired: "action.error.expired",
  sample_target: "action.error.sample_target",
};
const FAILURES: Record<string, MessageKey> = {
  permission_missing: "action.failed.permission_missing",
  stale_head: "action.failed.stale_head",
  approval_expired: "action.failed.approval_expired",
  github_rejected: "action.failed.github_rejected",
  target_missing: "action.failed.target_missing",
  github_error: "action.failed.github_error",
};
const EVENTS: Record<string, MessageKey> = {
  proposed: "action.event.proposed",
  approved: "action.event.approved",
  rejected: "action.event.rejected",
  executing: "action.event.executing",
  executed: "action.event.executed",
  failed: "action.event.failed",
  expired: "action.event.expired",
  attempt_restarted: "action.event.attempt_restarted",
};

export function ApprovalRequest({ id }: { id: string }) {
  const t = useT();
  const action = useAction(id);
  if (action.isPending) return <Loading what={t("approvals.requestLoading")} rows={6} />;
  if (action.isError) {
    const missing = action.error instanceof ApiError && action.error.status === 404;
    return (
      <ErrorState
        message={missing ? t("approvals.notFound") : t("approvals.requestError")}
        id={id}
        {...(missing ? {} : { onRetry: () => void action.refetch() })}
      />
    );
  }
  return <Request action={action.data} />;
}

function Request({ action }: { action: ActionDetail }) {
  const t = useT();
  const intl = useIntl();
  const decide = useDecideAction(action.id);
  const sample = action.target.source !== "github";
  const count = action.payload.comments.length;
  const number = action.target.number ?? 0;
  const commit = action.payload.commit_id.slice(0, 7);
  const code = decide.error instanceof ApiError ? decide.error.message : "";
  const posted = action.status === "executed";
  // After a decision, move focus to its outcome so keyboard and screen reader users land on it.
  const outcomeRef = useRef<HTMLDivElement>(null);
  const decided = decide.isSuccess;
  useEffect(() => {
    if (decided) outcomeRef.current?.focus();
  }, [decided]);

  return (
    <article className={styles.sheet}>
      <div className={styles.crumb}>
        {t("nav.approvals")} /{" "}
        {sample ? (
          <SampleTag>{t("common.sample")}</SampleTag>
        ) : (
          <>
            {action.target.repo} / {t("run.crumb.pr", { number })}
          </>
        )}
      </div>
      <h2 className={styles.requestTitle}>
        {sample
          ? t("action.titleSample", { title: action.pr_title })
          : t("action.title", { repo: action.target.repo, number })}
      </h2>
      <dl className={styles.facts}>
        <div>
          <dt>{t("action.fact.status")}</dt>
          <dd>
            <ActionStatusTag status={action.status} />
          </dd>
        </div>
        <div>
          <dt>{t("action.fact.pullRequest")}</dt>
          <dd>{action.pr_title || "–"}</dd>
        </div>
        <div>
          <dt>{t("action.fact.commit")}</dt>
          <dd className={styles.mono}>{commit}</dd>
        </div>
        <div>
          <dt>{t("action.fact.run")}</dt>
          <dd>
            <Link to="/runs/$runId" params={{ runId: action.run_id }}>
              {t("approvals.fromRun")}
            </Link>
          </dd>
        </div>
        {action.status === "proposed" ? (
          <div>
            <dt>{t("action.fact.expires")}</dt>
            <dd className="tnum">
              {intl.formatDate(action.expires_at, { dateStyle: "medium", timeStyle: "short" })}
            </dd>
          </div>
        ) : null}
      </dl>

      <h3 className={styles.sectionTitle}>
        {posted
          ? t("action.exactPosted")
          : ["rejected", "expired", "failed"].includes(action.status)
            ? t("action.exactProposed")
            : t("action.exact")}
      </h3>
      {["rejected", "expired"].includes(action.status) ? null : (
        <p className={styles.help}>{t("action.exactNote")}</p>
      )}
      <div className={styles.payload}>
        <div className={`${styles.payloadPart} ${styles.byCode}`}>
          <span className={styles.payloadLabel}>{t("action.reviewBody")}</span>
          <pre className={styles.payloadText}>{action.payload.body}</pre>
        </div>
        {action.payload.comments.map((c) => (
          <div key={`${c.path}:${c.line}`} className={styles.payloadPart}>
            <span className={styles.payloadLabel}>
              {t("action.comment", { path: c.path, line: c.line })}
            </span>
            <pre className={styles.payloadText}>{c.body}</pre>
          </div>
        ))}
      </div>
      <p className={styles.hashLine}>
        {t("action.hash")} <code className={styles.mono}>{action.payload_sha256}</code>
      </p>

      {action.status === "proposed" ? (
        <div className={styles.decision}>
          {sample ? (
            <p className={styles.decisionText}>
              <SampleTag>{t("common.sample")}</SampleTag> {t("action.sample")}
            </p>
          ) : (
            <>
              <p className={styles.decisionText}>
                {t("action.onApprove", { count, repo: action.target.repo, number, commit })}
              </p>
              <p className={styles.decisionText}>{t("action.validity")}</p>
              <p className={styles.decisionText}>{t("action.permission")}</p>
            </>
          )}
          <p className={styles.decisionText}>{t("action.onReject")}</p>
          <div className={styles.decisionRow}>
            {sample ? null : (
              <ArmedButton
                hint={t("action.armHint")}
                label={t("action.approve", { count, number })}
                armedLabel={t("action.approveArmed", { count, number })}
                disabled={decide.isPending}
                onConfirm={() => decide.mutate({ approve: true, sha: action.payload_sha256 })}
              />
            )}
            <Button disabled={decide.isPending} onClick={() => decide.mutate({ approve: false })}>
              {t("action.reject")}
            </Button>
            {decide.isPending ? (
              <span className={styles.help}>{t("action.recording")}</span>
            ) : null}
          </div>
          {decide.isError ? (
            <InlineError>
              {code in DECIDE_ERRORS
                ? t(DECIDE_ERRORS[code] as MessageKey)
                : t("action.error.generic", { detail: code })}
            </InlineError>
          ) : null}
        </div>
      ) : (
        <div ref={outcomeRef} tabIndex={-1} className={styles.outcomeBox}>
          <Outcome action={action} />
        </div>
      )}

      <h3 className={styles.sectionTitle}>{t("action.history")}</h3>
      <ol className={styles.history}>
        {action.events.map((e) => (
          <li key={e.seq}>
            <span className="tnum">
              {intl.formatDate(e.at, { dateStyle: "medium", timeStyle: "medium" })}
            </span>
            <span>
              {e.type in EVENTS ? t(EVENTS[e.type] as MessageKey) : e.type}
              {e.actor ? ` ${t("action.event.by", { login: e.actor })}` : ""}
            </span>
          </li>
        ))}
      </ol>
    </article>
  );
}

function Outcome({ action }: { action: ActionDetail }) {
  const t = useT();
  if (action.status === "approved" || action.status === "executing") {
    return (
      <p className={styles.outcome} role="status">
        {t("action.posting")}
      </p>
    );
  }
  if (action.status === "executed") {
    return (
      <p className={styles.outcome} role="status">
        {t("action.posted")}{" "}
        {action.external_url ? (
          <a href={action.external_url} target="_blank" rel="noreferrer">
            {t("action.openPosted")}
            <span className="visually-hidden"> {t("common.newTab")}</span>
          </a>
        ) : null}
      </p>
    );
  }
  if (action.status === "failed") {
    const key = FAILURES[action.error_code ?? ""] ?? "action.failed.github_error";
    return <InlineError className={styles.outcome}>{t(key)}</InlineError>;
  }
  return (
    <p className={styles.outcome}>
      {t(action.status === "rejected" ? "action.rejected" : "action.expired")}
    </p>
  );
}
