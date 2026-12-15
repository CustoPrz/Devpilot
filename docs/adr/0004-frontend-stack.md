# ADR-0004 — Frontend: React SPA with Vite, TanStack, and a token-based CSS system

- Status: Accepted (2026-12-15)

## Context
DevPilot is an application behind a login, with no SEO needs. Its hard UI parts are diff viewers, code views, virtualised lists, resizable panels, a command palette and accessible overlays.

## Decision
- **React + TypeScript (strict) + Vite**, built as a SPA.
- **TanStack Router** (type-safe routes and search params as URL state) and **TanStack Query** (server state).
- **React Aria Components** for accessible headless primitives. The final choice will be confirmed in the design phase; Radix is the fallback.
- **Own CSS**: design tokens as CSS custom properties, plus CSS Modules. No Tailwind and no prestyled component library.
- **CodeMirror 6** for code views.
- API types are generated from FastAPI's OpenAPI schema with `openapi-typescript`.

## Alternatives
- **Angular**: the author's professional stack and fully viable, but it has a weaker ecosystem for diff, editor and panel components.
- **Next.js**: its server rendering adds complexity with no benefit for an authenticated tool.
- **Tailwind / shadcn**: they speed up building but pull the product toward a recognisable default look. Explicit tokens keep the design system auditable.

## Consequences
More CSS is written by hand, so the design system (`DESIGN.md`, tokens) must stay strict to prevent drift.
