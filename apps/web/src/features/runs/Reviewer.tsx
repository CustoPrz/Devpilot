import { SampleTag } from "../../components/States";
import type { ProviderInfo } from "../../api/client";
import { useT } from "../../i18n";
import styles from "./Reviewer.module.css";

/** Option label for a provider in the reviewer picker. */
export function useProviderLabel() {
  const t = useT();
  return (p: Pick<ProviderInfo, "id" | "model">) =>
    p.id === "ollama" ? t("provider.ollama.option", { model: p.model }) : t("provider.fake.option");
}

/**
 * Who produced a run's output. Scripted output is always flagged as sample data; a local model
 * is named with its exact model tag, so a result can never pass for something it is not.
 */
export function ReviewerTag({
  provider,
  model,
  detailed = false,
  recorded = false,
}: {
  provider: string | null | undefined;
  model: string | null | undefined;
  detailed?: boolean;
  /** Imported into the public demo from a real run on a development machine. */
  recorded?: boolean | undefined;
}) {
  const t = useT();
  if (provider === "fake") {
    return (
      <SampleTag title={t("common.fakeProviderHint")}>
        {detailed ? t("common.fakeProvider") : t("provider.scripted")}
      </SampleTag>
    );
  }
  if (provider === "ollama") {
    return (
      <span className={styles.local}>
        {detailed ? <span>{t("provider.local")}</span> : null}
        <code className={styles.model}>{model ?? "–"}</code>
        {recorded ? (
          <span className={styles.recorded} title={t("provider.recordedHint")}>
            {t("provider.recorded")}
          </span>
        ) : null}
      </span>
    );
  }
  return <span>–</span>;
}
