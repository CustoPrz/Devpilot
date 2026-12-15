import { useEffect, useId, useState, type ButtonHTMLAttributes } from "react";

import styles from "./Button.module.css";

type Variant = "default" | "primary" | "consequential";

/**
 * default: neutral. primary: actions that stay inside DevPilot.
 * consequential: external or irreversible effects; must arm before executing (DESIGN.md).
 */
/** Button styling for elements that must stay links (full-page navigations). */
export function buttonClass(variant: Variant = "default", className?: string | undefined) {
  return [styles.button, styles.link, styles[variant], className].filter(Boolean).join(" ");
}

export function Button({
  variant = "default",
  className,
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant }) {
  return (
    <button
      type="button"
      {...rest}
      className={[styles.button, styles[variant], className].filter(Boolean).join(" ")}
    />
  );
}

/** Read from the `--arm-timeout` token so CSS and behaviour cannot drift apart. */
function armMs(): number {
  const raw = getComputedStyle(document.documentElement).getPropertyValue("--arm-timeout");
  const ms = Number.parseFloat(raw);
  return Number.isFinite(ms) && ms > 0 ? ms : 4000;
}
/** A confirm this soon after arming is a double click, not a decision. */
const SETTLE_MS = 500;

/**
 * Consequential actions arm first (DESIGN.md "Buttons"): the first press shows an explicit
 * confirmation, the second press within the arm timeout executes. Double clicks, key
 * repeat and presses in the first half second after arming never confirm; Escape and
 * leaving the button disarm it.
 */
export function ArmedButton({
  label,
  armedLabel,
  hint,
  onConfirm,
  disabled,
}: {
  label: string;
  armedLabel: string;
  /** Read by screen readers while armed, e.g. "Press again within 4 seconds to confirm". */
  hint: string;
  onConfirm: () => void;
  disabled?: boolean | undefined;
}) {
  const [armedAt, setArmedAt] = useState<number | null>(null);
  const hintId = useId();
  const armed = armedAt !== null;
  useEffect(() => {
    if (!armed) return;
    const id = window.setTimeout(() => setArmedAt(null), armMs());
    return () => window.clearTimeout(id);
  }, [armed]);
  return (
    <>
      <button
        type="button"
        disabled={disabled}
        aria-describedby={armed ? hintId : undefined}
        className={[styles.button, styles.consequential, armed ? styles.armed : ""].join(" ")}
        onKeyDown={(e) => {
          if (e.repeat && (e.key === "Enter" || e.key === " ")) e.preventDefault();
          if (e.key === "Escape") setArmedAt(null);
        }}
        onBlur={() => setArmedAt(null)}
        onClick={(e) => {
          if (e.detail > 1) return;
          if (armedAt === null) {
            setArmedAt(performance.now());
            return;
          }
          if (performance.now() - armedAt < SETTLE_MS) return;
          setArmedAt(null);
          onConfirm();
        }}
      >
        {armed ? armedLabel : label}
      </button>
      <span id={hintId} className="visually-hidden" aria-live="polite">
        {armed ? hint : ""}
      </span>
    </>
  );
}
