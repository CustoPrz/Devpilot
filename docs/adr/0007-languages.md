# ADR-0007 — Bilingual product: Spanish and English

- Status: Accepted (2026-12-15)

## Decision
- **UI**: English and Spanish from the first screen. No hard-coded user-facing strings. Message catalogs use ICU MessageFormat (plurals, dates and numbers through `Intl`). Locale is detected from the browser and can be overridden in settings and in the URL.
- **Public docs**: `README.md` (English) plus `README.es.md`. The main product docs are written in English first, with Spanish versions maintained for the README and the product overview.
- **Engineering docs** (ADRs, architecture, code comments): English only. Keeping them in one language avoids translation drift.
- **Agent output**: findings are generated in the workspace's configured language. Code identifiers are never translated.

## Consequences
The layout must tolerate Spanish strings being about 20–30% longer. This is checked by the `break-ui` pass and by screenshot reviews in both locales.
