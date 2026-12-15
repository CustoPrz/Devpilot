import { Link } from "@tanstack/react-router";
import { useEffect, useRef, useState } from "react";

import {
  ACTION_OPEN,
  ApiError,
  useProposeReview,
  useRunActions,
  type RunDetail,
} from "../../api/client";
import { Button } from "../../components/Button";
import { InlineError, Loading, SampleTag } from "../../components/States";
import { ActionStatusTag } from "../../components/Status";
import { useT } from "../../i18n";
import type { MessageKey } from "../../i18n/en";
import styles from "./Approvals.module.css";

const PROPOSE_ERRORS: Record<string, MessageKey> = {
  invalid_findings: "propose.error.invalid_findings",
  open_proposal_exists: "propose.error.open_proposal_exists",
  run_not_succeeded: "propose.error.run_not_succeeded",
};

/** Gate, step one: choose findings and prepare a review. Nothing leaves DevPilot here. */
export function ProposeReview({
  run,
  labels,
}: {
  run: RunDetail;
  /** Run-wide finding labels from the inspector (F1 = most serious), in display order. */
  labels: ReadonlyMap<string, string>;
}) {
  const t = useT();
  const kept = [...labels.keys()]
    .map((id) => run.findings.find((f) => f.id === id))
    .filter((f): f is RunDetail["findings"][number] => f !== undefined);
  const actions = useRunActions(run.id, run.status === "succeeded");
  const propose = useProposeReview(run.id);
  const [unchecked, setUnchecked] = useState<ReadonlySet<string>>(new Set());
  // After preparing, move focus to the confirmation so it is announced and reachable.
  const doneRef = useRef<HTMLParagraphElement>(null);
  const done = propose.isSuccess;
  useEffect(() => {
    if (done) doneRef.current?.focus();
  }, [done]);

  if (run.status !== "succeeded") return null;
  const sample = run.source === "fixture";
  const open = actions.data?.find((a) => ACTION_OPEN.has(a.status));
  const latest = open ?? actions.data?.[0];
  const chosen = kept.filter((f) => !unchecked.has(f.id)).map((f) => f.id);
  const code = propose.error instanceof ApiError ? propose.error.message : "";

  return (
    <section className={styles.propose} aria-labelledby="propose-title">
      <h2 id="propose-title" className={styles.proposeTitle}>
        {t("propose.title")} {sample ? <SampleTag>{t("common.sample")}</SampleTag> : null}
      </h2>
      {kept.length === 0 ? (
        <p className={styles.help}>{t("propose.none")}</p>
      ) : actions.isPending ? (
        <Loading what={t("propose.loading")} rows={2} />
      ) : actions.isError ? (
        <InlineError onRetry={() => void actions.refetch()}>{t("propose.loadError")}</InlineError>
      ) : propose.isSuccess ? (
        <p ref={doneRef} tabIndex={-1} className={styles.help} role="status">
          {t("propose.done")}{" "}
          <Link to="/approvals" search={{ id: propose.data.id }}>
            {t("propose.openLink")}
          </Link>
        </p>
      ) : open ? (
        <p className={styles.help}>
          <ActionStatusTag status={open.status} /> {t("propose.open")}{" "}
          <Link to="/approvals" search={{ id: open.id }}>
            {t("propose.openLink")}
          </Link>
        </p>
      ) : (
        <>
          <p className={styles.help}>{sample ? t("propose.helpSample") : t("propose.help")}</p>
          {latest?.status === "executed" ? (
            <p className={styles.help}>{t("propose.alreadyPosted")}</p>
          ) : null}
          <fieldset className={styles.choices}>
            <legend className="visually-hidden">{t("propose.choose")}</legend>
            {kept.map((f) => (
              <label key={f.id} className={styles.choice}>
                <input
                  type="checkbox"
                  checked={!unchecked.has(f.id)}
                  onChange={(e) => {
                    const next = new Set(unchecked);
                    if (e.target.checked) next.delete(f.id);
                    else next.add(f.id);
                    setUnchecked(next);
                  }}
                />
                <span className={styles.choiceId}>{labels.get(f.id)}</span>
                <span className={styles.choiceText}>
                  {f.title}{" "}
                  <span className={styles.where}>
                    {f.file}:{f.line}
                  </span>
                </span>
              </label>
            ))}
          </fieldset>
          <div className={styles.proposeRow}>
            <Button
              variant="primary"
              disabled={chosen.length === 0 || propose.isPending}
              onClick={() => propose.mutate(chosen)}
            >
              {propose.isPending ? t("propose.preparing") : t("propose.submit", { count: chosen.length })}
            </Button>
            {latest && !open ? (
              <span className={styles.help}>
                {t("propose.previous")} <ActionStatusTag status={latest.status} />{" "}
                <Link to="/approvals" search={{ id: latest.id, filter: "all" }}>
                  {t("propose.openLink")}
                </Link>
              </span>
            ) : null}
          </div>
          {propose.isError ? (
            <InlineError>
              {t(PROPOSE_ERRORS[code] ?? "propose.error.generic")}
            </InlineError>
          ) : null}
        </>
      )}
    </section>
  );
}
