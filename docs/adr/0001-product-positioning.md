# ADR-0001 — Product positioning: a trust layer for repository agents

- Status: Accepted (2026-12-15)

## Context
AI code review is a crowded market. Copilot code review, CodeRabbit, Greptile and Graphite already comment on PRs. In 2026, Copilot runs agentic reviews, reads `AGENTS.md`, supports MCP and can approve PRs. Shipping "another PR bot" would not be defensible. These tools leave an unsolved problem: teams cannot tell how good an agent is *on their own codebase*, cannot audit what it did, and have no safe point where a proposed action becomes an executed one.

## Decision
DevPilot (working name) is built around three pillars:
- **Prove**: evaluate agents against reproducible datasets built from the team's own repositories, using seeded bugs and historical fix commits.
- **Observe**: every run is a complete, auditable record of steps, tool calls, tokens, estimated cost and errors.
- **Gate**: agents only *propose*. A human approves exact content, and a deterministic executor performs the action once.

The Code Review Agent is the first agent. It serves as the system's test subject, not as the product itself.

Out of scope until the core loop is validated: generic workflow engine, visual node editor, multi-tenant member management, non-GitHub integrations, and agents other than code review.

## Consequences
- The Run Inspector, Approval Inbox and Eval Lab are first-class surfaces; everything else supports them.
- The name is provisional. Candidates are Assay, Margin and Witness, pending a trademark and domain check.
