import { useLayoutEffect, useRef, useState } from "react";

import type { ChangedFile, FindingOut } from "../../api/client";
import { useRichT, useT } from "../../i18n";
import styles from "./ProofSheet.module.css";

const NOTE_GAP = 6;

/**
 * The proof sheet: one file's diff with the agent's findings as margin marks
 * (DESIGN.md "Signature: Proof sheet"). Machine output is blue; nothing here is a human decision.
 *
 * `labels` maps finding id to its run-wide label (F1, F2, ...). Labels are unique per run
 * because they are what a person quotes in a comment or an approval.
 */
// Files the source did not review for a reason other than policy; the backend sends stable codes.
const SKIP_CODES = { "no-text-diff": "noTextDiff", "file-limit": "fileLimit" } as const;

function skipCode(rule: string | null | undefined): (typeof SKIP_CODES)[keyof typeof SKIP_CODES] | null {
  return rule && rule in SKIP_CODES ? SKIP_CODES[rule as keyof typeof SKIP_CODES] : null;
}

export function ProofSheet({
  files,
  findings,
  labels,
  file,
  findingId,
  onSelectFile,
  onSelectFinding,
}: {
  files: ChangedFile[];
  findings: FindingOut[];
  labels: ReadonlyMap<string, string>;
  file: ChangedFile;
  findingId: string | undefined;
  onSelectFile: (path: string) => void;
  onSelectFinding: (id: string) => void;
}) {
  const t = useT();
  const rt = useRichT();
  const kept = findings.filter((f) => f.status === "kept");
  const inFile = kept.filter((f) => f.file === file.path).sort((a, b) => a.line - b.line);
  const selected = inFile.find((f) => f.id === findingId) ?? inFile[0];
  const countFor = (path: string) => kept.filter((f) => f.file === path).length;

  return (
    <div className={styles.proof}>
      {/* A set of toggle buttons, not ARIA tabs: the sheet below is not a tab panel. */}
      <div className={styles.files} role="group" aria-label={t("proof.files")}>
        {files.map((f) => (
          <button
            key={f.path}
            type="button"
            aria-current={f.path === file.path ? "true" : undefined}
            className={styles.file}
            onClick={() => onSelectFile(f.path)}
          >
            <span className={styles.path}>{f.path}</span>
            {f.excluded ? (
              <span className={styles.excludedTag}>
                {skipCode(f.exclusion_rule) ? (
                  t(`proof.skipped.${skipCode(f.exclusion_rule)!}`)
                ) : (
                  <>
                    {t("proof.excluded")} <code>{f.exclusion_rule}</code>
                  </>
                )}
              </span>
            ) : (
              <span className={styles.counts}>
                <span className={styles.add}>+{f.additions}</span>{" "}
                <span className={styles.del}>−{f.deletions}</span>
                {countFor(f.path) ? (
                  <span className={styles.marks}> {t("proof.findingsCount", { n: countFor(f.path) })}</span>
                ) : null}
              </span>
            )}
          </button>
        ))}
      </div>

      {file.excluded ? (
        <p className={styles.excluded}>
          {skipCode(file.exclusion_rule)
            ? rt(`proof.skipped.${skipCode(file.exclusion_rule)!}.body`, { path: <code>{file.path}</code> })
            : rt("proof.excluded.body", {
                path: <code>{file.path}</code>,
                rule: <code>{file.exclusion_rule}</code>,
              })}
        </p>
      ) : (
        <Sheet
          file={file}
          findings={inFile}
          labels={labels}
          selectedId={selected?.id}
          onSelect={onSelectFinding}
        />
      )}

      {selected ? (
        <article className={styles.detail} aria-live="polite">
          <h3>
            {labels.get(selected.id)}. {selected.title}
          </h3>
          <p className={styles.meta}>
            <code>
              {selected.file}:{selected.line}
            </code>
            {", "}
            {t("proof.finding.meta", {
              severity: t(`severity.${selected.severity}`),
              confidence: t(`severity.${selected.confidence}`),
            })}
          </p>
          <p className={styles.body}>{selected.body}</p>
        </article>
      ) : !file.excluded && kept.length > 0 ? (
        <p className={styles.quiet}>{t("proof.noFindingsInFile")}</p>
      ) : null}
    </div>
  );
}

function Sheet({
  file,
  findings,
  labels,
  selectedId,
  onSelect,
}: {
  file: ChangedFile;
  findings: FindingOut[];
  labels: ReadonlyMap<string, string>;
  selectedId: string | undefined;
  onSelect: (id: string) => void;
}) {
  const t = useT();
  const codeRef = useRef<HTMLDivElement>(null);
  const noteRefs = useRef(new Map<string, HTMLButtonElement>());
  const [tops, setTops] = useState<Record<string, number>>({});
  const byLine = new Map<number, FindingOut[]>();
  for (const f of findings) byLine.set(f.line, [...(byLine.get(f.line) ?? []), f]);
  const selectedLine = findings.find((f) => f.id === selectedId)?.line;

  // Align each margin note with its line, then push overlapping notes down.
  useLayoutEffect(() => {
    const code = codeRef.current;
    if (!code) return;
    const place = () => {
      const next: Record<string, number> = {};
      let floor = 0;
      for (const f of findings) {
        const line = code.querySelector<HTMLElement>(`[data-new="${f.line}"]`);
        if (!line) continue;
        const top = Math.max(line.offsetTop, floor);
        next[f.id] = top;
        floor = top + (noteRefs.current.get(f.id)?.offsetHeight ?? 22) + NOTE_GAP;
      }
      setTops(next);
    };
    place();
    const observer = new ResizeObserver(place);
    observer.observe(code);
    return () => observer.disconnect();
  }, [findings, file.path]);

  const note = (f: FindingOut, inline: boolean) => (
    <button
      key={f.id}
      type="button"
      ref={
        inline
          ? undefined
          : (el) => {
              if (el) noteRefs.current.set(f.id, el);
              else noteRefs.current.delete(f.id);
            }
      }
      className={inline ? styles.inlineNote : styles.note}
      aria-pressed={f.id === selectedId}
      style={inline ? undefined : { top: tops[f.id] ?? 0, visibility: f.id in tops ? "visible" : "hidden" }}
      onClick={() => onSelect(f.id)}
    >
      <b>{labels.get(f.id)}</b> <span className={styles.noteTitle}>{f.title}</span>{" "}
      <span className={styles.sev}>({t(`severity.${f.severity}`)})</span>
    </button>
  );

  return (
    <div className={[styles.sheet, findings.length === 0 ? styles.noMargin : ""].join(" ")}>
      <div className={styles.code} ref={codeRef}>
        {file.hunks.map((hunk, h) => (
          <div key={h} className={styles.hunk}>
            <div className={styles.hunkHead}>
              {t("proof.hunk", { start: hunk.new_start, end: hunk.new_start + Math.max(hunk.new_len - 1, 0) })}
            </div>
            {hunk.lines.map((line, i) => {
              const marks = line.kind !== "-" && line.new_no != null ? byLine.get(line.new_no) : undefined;
              const cls = [
                styles.line,
                line.kind === "+" ? styles.lineAdd : line.kind === "-" ? styles.lineDel : "",
                marks ? styles.marked : "",
                marks && line.new_no === selectedLine ? styles.active : "",
              ].join(" ");
              const indent = line.text.length - line.text.trimStart().length;
              return (
                <div key={i}>
                  <div className={cls} data-new={line.kind === "-" ? undefined : (line.new_no ?? undefined)}>
                    <span className={styles.no}>{line.kind === "-" ? line.old_no : line.new_no}</span>
                    <span className={styles.sign} aria-hidden="true">
                      {line.kind.trim()}
                    </span>
                    {line.kind !== " " ? (
                      <span className="visually-hidden">
                        {t(line.kind === "+" ? "proof.line.added" : "proof.line.removed")}
                      </span>
                    ) : null}
                    <span className={styles.text}>
                      {line.text.slice(0, indent)}
                      {/* Only the code itself is marked, not its indentation. */}
                      <span className={styles.ink}>{line.text.slice(indent) || " "}</span>
                    </span>
                    {marks ? (
                      <span className="visually-hidden">
                        {t("proof.line.marked", { labels: marks.map((m) => labels.get(m.id)).join(", ") })}
                      </span>
                    ) : null}
                  </div>
                  {marks ? <div className={styles.inlineNotes}>{marks.map((m) => note(m, true))}</div> : null}
                </div>
              );
            })}
          </div>
        ))}
      </div>
      {findings.length > 0 ? <div className={styles.margin}>{findings.map((f) => note(f, false))}</div> : null}
    </div>
  );
}
