import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from "react";
import { IntlProvider, useIntl } from "react-intl";

import { en, type MessageKey } from "./en";
import { es } from "./es";

export type Locale = "en" | "es";
const CATALOGS: Record<Locale, Record<MessageKey, string>> = { en, es };
const STORAGE_KEY = "devpilot.locale";

function initialLocale(): Locale {
  const fromUrl = new URLSearchParams(window.location.search).get("lang");
  if (fromUrl === "en" || fromUrl === "es") return fromUrl;
  const stored = window.localStorage.getItem(STORAGE_KEY);
  if (stored === "en" || stored === "es") return stored;
  return navigator.language.toLowerCase().startsWith("es") ? "es" : "en";
}

const LocaleContext = createContext<{ locale: Locale; setLocale: (l: Locale) => void } | null>(
  null,
);

export function I18nProvider({ children }: { children: ReactNode }) {
  const [locale, setLocaleState] = useState<Locale>(initialLocale);
  const setLocale = useCallback((l: Locale) => {
    window.localStorage.setItem(STORAGE_KEY, l);
    document.documentElement.lang = l;
    setLocaleState(l);
  }, []);
  document.documentElement.lang = locale;
  const value = useMemo(() => ({ locale, setLocale }), [locale, setLocale]);
  return (
    <LocaleContext.Provider value={value}>
      <IntlProvider locale={locale} messages={CATALOGS[locale]} defaultLocale="en">
        {children}
      </IntlProvider>
    </LocaleContext.Provider>
  );
}

export function useLocale() {
  const ctx = useContext(LocaleContext);
  if (!ctx) throw new Error("useLocale outside I18nProvider");
  return ctx;
}

type Values = Record<string, string | number | Date | null | undefined>;

/** Typed translation: unknown keys are compile errors. */
export function useT() {
  const intl = useIntl();
  return useCallback(
    (id: MessageKey, values?: Values) => intl.formatMessage({ id }, values),
    [intl],
  );
}

/** Like useT, but values may be elements, e.g. a path set in code type inside a sentence. */
export function useRichT() {
  const intl = useIntl();
  return useCallback(
    (id: MessageKey, values: Record<string, ReactNode>): ReactNode =>
      intl.formatMessage({ id }, values as Parameters<typeof intl.formatMessage>[1]),
    [intl],
  );
}

export function useFormatDuration() {
  const intl = useIntl();
  return useCallback(
    (ms: number | null | undefined) => {
      if (ms == null) return "–";
      if (ms < 1000) return `${intl.formatNumber(ms)} ms`;
      return `${intl.formatNumber(ms / 1000, { maximumFractionDigits: 1, minimumFractionDigits: 1 })} s`;
    },
    [intl],
  );
}
