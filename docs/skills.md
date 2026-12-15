# Design and engineering skills

Which skills are used, where they come from, and which one leads each phase. Third-party skills are installed only after their contents have been read.

| Skill | Source / version | Scope | Role |
|---|---|---|---|
| `frontend-design` | anthropics/claude-plugins-official, plugin v1.1.1 (markdown only) | project (`.claude/settings.json`) | Aesthetic direction (phase B) |
| `web-design-guidelines` | vercel-labs/agent-skills @ `18e8440f`; rules snapshot SHA-256 `d246b026…0234` (verified) | project (`.claude/skills/`, installed locally and not committed: the upstream repository publishes no licence) | Accessibility and interaction checklist (phases D–F) |
| `impeccable` | pre-installed, user scope | user | Critique, audit, polish, DESIGN.md (phases C, E) |
| `taste-skill` | pre-installed, user scope | user | Anti-slop art direction, app-screen rules (phase B, E) |
| `emil-design-eng`, `animate`, `review-animations`, `animation-performance` | pre-installed, user scope | user | Motion and interaction detail (phases D, E) |
| `break-ui` | pre-installed, user scope | user | Worst-case data stress test (phase E) |
| Playwright MCP | pre-configured | user | Screenshots and interaction checks (phase F) |

## Evaluated, not installed
- **ui-ux-pro-max**: a broad catalog of styles and palettes, which risks catalog-driven decisions. It would overlap with `impeccable` and `taste-skill`.
- **interface-design**: its goal (keeping the design system consistent across sessions) is met by `DESIGN.md` and the token files in this repo.
- **Vercel `react-best-practices`**: deferred until the web app exists (phase D).

## Lead per phase
B Creative direction: `frontend-design` leads, and `taste-skill` reviews. They are not loaded together, to avoid conflicting instructions.
C Design system: `impeccable` + token files.
D Implementation: follows `DESIGN.md`.
E Critique: `impeccable` + `break-ui` + `review-animations`, run by an agent that did not do the implementation.
F Verification: Playwright, in both locales (es, en).
