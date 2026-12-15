# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Stack
Delegated to Claude, with the author's frontend choice: React + TypeScript + Vite SPA (TanStack Router and Query, React Aria, CSS custom properties + CSS Modules), FastAPI + PostgreSQL backend, and a worker process. Rationale lives in `docs/adr/0002`–`0008`.

## Users
Primary: an individual developer, or the tech lead of a small team, who reviews pull requests on GitHub and wants AI agents to help without giving up control over what reaches their repositories. They work long sessions in technical tools (editor, terminal, GitHub) and judge tools by precision and trustworthiness, not by spectacle. Larger teams with roles and centralised governance come later.

## Product Purpose
DevPilot (working name) is a trust layer for AI agents that act on code repositories. It lets a developer:
- **Prove** how well an agent performs on their own codebase, using reproducible evaluation datasets;
- **Observe** every run as an auditable record;
- **Gate** every external action behind explicit human approval of exact content.

Success means the user can decide, based on evidence, whether to let an agent touch their repositories, and can always see what it did.

## Positioning
Review bots (Copilot code review, CodeRabbit, Greptile) produce comments; LLM observability tools (Langfuse, LangSmith) show generic spans. DevPilot measures an agent's quality on the user's own repositories, through seeded bugs and historical fixes. The model never holds write capability: proposals become actions only through hash-bound, single-use human approval.

## Operating Context
- GitHub pull requests, diffs, files and line numbers, commits, and review comments.
- Runs triggered manually or by webhook. Users inspect steps, tool calls, tokens, durations and errors after the fact or live.
- Approvals happen in an inbox where the user reads exactly what will be posted.
- Desktop-first: long sessions on wide screens. Mobile is limited to reading run status and deciding approvals.

## Capabilities and Constraints
- MVP sequence: (1) local run on a fixture repository; (2) GitHub App, read-only; (3) approval and posting; (4) Eval Lab.
- One agent at first: Code Review. Read-only tools; validated structured output; line references checked against diff hunks.
- No live model calls until a budget is defined. Anthropic is the intended provider. Until then a FakeProvider is used, and anything it produces is labelled as such.
- UI in English and Spanish (ICU messages; Spanish strings run about 20–30% longer).
- Not built yet, and must not appear in the navigation: workflow engine, other agents, non-GitHub integrations, multi-member workspaces.
- Undecided: final product name (candidates Assay, Margin, Witness), deployment target.

## Brand Commitments
- No generic "AI aesthetic": no gradients, glow, robot or sparkle iconography, or marketing copy inside the app.
- No invented metrics, fake integrations or non-working controls. Sample data is always labelled.
- The chosen visual direction is "Proof" (see DESIGN.md).

## Evidence on Hand
No real users, customers, benchmarks or testimonials exist, and none may be fabricated. Sample data lives in `prototypes/shared/data.js` and is fictional.

## Product Principles
1. **Evidence over assertion.** Every claim the product makes about an agent comes from a recorded run or eval.
2. **Proposals are not actions.** Machine output and human decisions stay visibly and structurally separate.
3. **Show the record, not the mind.** Display verifiable steps, inputs and outputs. Never imply access to a model's private reasoning.
4. **Density serves the expert.** Optimise for someone who returns every day, not for a first impression.
5. **Ship only what works.** If it is in the UI, it functions end to end.

## Accessibility & Inclusion
WCAG 2.2 AA is mandatory: AA contrast, full keyboard operation, visible focus, `prefers-reduced-motion` respected, and screen-reader labels for all status and severity indicators (never colour alone). Checked on every main screen in both locales.
