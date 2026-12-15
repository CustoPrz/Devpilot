# Creative direction prototypes (Phase B)

Three directions applied to the same two screens (Run Inspector, Approval Inbox) with the same sample data from `shared/data.js`. The data is fictional and attributed to the fake provider. These are throwaway prototypes: not production code, not a component library.

Run: `python -m http.server 4310 --bind 127.0.0.1` from this folder, then open `/a-proof/`, `/b-instrument/`, `/c-session/`.

| | A. Proof | B. Instrument | C. Session |
|---|---|---|---|
| Idea | A proofreader's galley. The agent marks in non-repro blue pencil; human decisions are in red. | A measurement instrument: a mid-tone panel with a pale phosphor screen. | A production session: the run as tracks, with replay. |
| Signature element | Findings as margin marks beside the code | Proportional timeline with step probe | Replay from the event log, with live counters |
| Approval gesture | Button that arms and must be confirmed within 4 s | Arm switch, then post | Record-arm button, then post |
| Type | Atkinson Hyperlegible Next + JetBrains Mono | IBM Plex Sans Condensed + Plex Mono | Schibsted Grotesk + Fragment Mono |
| Best for | Reading and judging findings | Debugging time and cost | Understanding what happened, and demos |
| Risk | Light-only identity; diff-centred, weaker on timing | Edges toward the generic dark-tool genre | The metaphor can turn into costume; most expensive to build |

## Revisions made against the frontend-design skill before building
- The original "Ledger" (cream `#F4F1EA` + serif + vermilion + broadsheet rules) matched two known generated-design defaults. It was replaced by "Proof", whose blue and red pencils each carry a meaning: machine versus human.
- The original "Bench" (near-black with a single bright accent and all-caps mono labels) was moved to a mid-tone panel with sentence-case labels.

## Found in browser checks (fixed)
- Coding-font ligatures rendered `<=` as `≤` and `->` as `→`. A code review tool must show code as written, so ligatures are disabled for all code.
- Tabular-figure settings widened punctuation in Schibsted Grotesk, so they are now scoped to numeric elements.
- Margin notes in A were misaligned because they were measured against the wrong container.

Not yet checked: narrow viewports, keyboard-only pass, Spanish strings. Those belong to the design-system phase, once a direction is chosen.
