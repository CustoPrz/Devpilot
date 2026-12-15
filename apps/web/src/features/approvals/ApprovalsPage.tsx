import { Link, useNavigate } from "@tanstack/react-router";
import { useEffect } from "react";
import { useIntl } from "react-intl";

import { useActions } from "../../api/client";
import { Empty, ErrorState, Loading, SampleTag } from "../../components/States";
import { ActionStatusTag } from "../../components/Status";
import { useT } from "../../i18n";
import { approvalsRoute } from "../../router";
import { ApprovalRequest } from "./ApprovalRequest";
import styles from "./Approvals.module.css";

/** Approval Inbox: `queue | request` (DESIGN.md "Layout"). Filter and selection live in the URL. */
export function ApprovalsPage() {
  const t = useT();
  const intl = useIntl();
  const { filter = "pending", id } = approvalsRoute.useSearch();
  const navigate = useNavigate({ from: approvalsRoute.fullPath });
  const actions = useActions(filter);
  const selected = id ?? actions.data?.[0]?.id;
  // Pin the default selection into the URL, so a refreshed queue can never swap the request
  // under the reader (for example between reading it and pressing approve).
  useEffect(() => {
    if (id === undefined && selected !== undefined) {
      void navigate({ search: (s) => ({ ...s, id: selected }), replace: true });
    }
  }, [id, selected, navigate]);

  return (
    <div className={styles.page}>
      <header className={styles.head}>
        <h1 className={styles.title}>{t("approvals.title")}</h1>
        <div className={styles.filters} role="group" aria-label={t("approvals.filter")}>
          {(["pending", "all"] as const).map((f) => (
            <button
              key={f}
              type="button"
              className={styles.filter}
              aria-pressed={filter === f}
              onClick={() => void navigate({ search: f === "all" ? { filter: "all" } : {} })}
            >
              {t(`approvals.filter.${f}`)}
            </button>
          ))}
        </div>
      </header>

      <div className={styles.body}>
        <section className={styles.queue} aria-label={t("approvals.queue")}>
          {actions.isPending ? (
            <div className={styles.pad}>
              <Loading what={t("approvals.loading")} rows={3} />
            </div>
          ) : actions.isError ? (
            <div className={styles.pad}>
              <ErrorState message={t("approvals.error")} onRetry={() => void actions.refetch()} />
            </div>
          ) : actions.data.length === 0 ? (
            <div className={styles.pad}>
              <Empty>
                {filter === "pending" ? t("approvals.empty.pending") : t("approvals.empty.all")}{" "}
                <Link to="/runs">{t("approvals.toRuns")}</Link>
              </Empty>
            </div>
          ) : (
            <ul className={styles.list}>
              {actions.data.map((a) => (
                <li key={a.id}>
                  <Link
                    to="/approvals"
                    search={{ ...(filter === "all" ? { filter } : {}), id: a.id }}
                    className={styles.item}
                    aria-current={a.id === selected ? "true" : undefined}
                  >
                    <span className={styles.itemTop}>
                      <ActionStatusTag status={a.status} />
                      <span className={styles.when}>
                        {intl.formatDate(a.created_at, { dateStyle: "medium", timeStyle: "short" })}
                      </span>
                    </span>
                    <span className={styles.itemTitle}>{a.pr_title || t("approvals.untitled")}</span>
                    <span className={styles.itemMeta}>
                      {a.target.source === "github" ? (
                        <span className={styles.itemRepo}>
                          {a.target.repo} #{a.target.number}
                        </span>
                      ) : (
                        <SampleTag>{t("common.sample")}</SampleTag>
                      )}
                      <span>{t("approvals.comments", { count: a.comments })}</span>
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className={styles.request} aria-label={t("approvals.request")}>
          {selected ? (
            <ApprovalRequest key={selected} id={selected} />
          ) : actions.data?.length ? (
            <p className={styles.help}>{t("approvals.select")}</p>
          ) : null}
        </section>
      </div>
    </div>
  );
}
