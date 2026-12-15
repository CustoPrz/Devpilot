import type { ButtonHTMLAttributes } from "react";

import styles from "./Button.module.css";

type Variant = "default" | "primary" | "consequential";

/**
 * default: neutral. primary: actions that stay inside DevPilot.
 * consequential: external or irreversible effects; must arm before executing (DESIGN.md).
 */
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
