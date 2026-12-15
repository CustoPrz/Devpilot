---
name: DevPilot
description: A proofreader's desk for AI agents. The machine marks in blue pencil; the human decides in red.
colors:
  ground: "#E9ECE5"
  sheet: "#F7F8F4"
  ink: "#1E2320"
  ink-2: "#4A514B"
  ink-3: "#5E655F"
  rule: "#CBD1C6"
  rule-soft: "#DDE1D8"
  edge-control: "#7A817B"
  machine: "#2F5FC4"
  machine-wash: "#E4EBF8"
  human: "#B8352A"
  human-deep: "#8E241B"
  human-wash: "#F6E3E0"
  ok: "#3E6B47"
  caution: "#8A5A0B"
  diff-add: "#DDEBD9"
  diff-del: "#F3E3DF"
typography:
  title:
    fontFamily: "Atkinson Hyperlegible Next, system-ui, sans-serif"
    fontSize: "21px"
    fontWeight: 700
    lineHeight: 1.25
    letterSpacing: "-0.015em"
  heading:
    fontFamily: "Atkinson Hyperlegible Next, system-ui, sans-serif"
    fontSize: "16px"
    fontWeight: 700
    lineHeight: 1.3
  body:
    fontFamily: "Atkinson Hyperlegible Next, system-ui, sans-serif"
    fontSize: "14px"
    fontWeight: 400
    lineHeight: 1.5
  small:
    fontFamily: "Atkinson Hyperlegible Next, system-ui, sans-serif"
    fontSize: "12.5px"
    fontWeight: 400
    lineHeight: 1.45
  code:
    fontFamily: "JetBrains Mono, ui-monospace, monospace"
    fontSize: "12.5px"
    fontWeight: 400
    lineHeight: "22px"
rounded:
  xs: "2px"
  sm: "3px"
  md: "6px"
spacing:
  "1": "4px"
  "2": "8px"
  "3": "12px"
  "4": "16px"
  "5": "20px"
  "6": "24px"
  "8": "32px"
  "12": "48px"
components:
  button-default:
    backgroundColor: "{colors.sheet}"
    textColor: "{colors.ink}"
    rounded: "{rounded.sm}"
    padding: "6px 12px"
    height: "32px"
  button-primary:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.sheet}"
    rounded: "{rounded.sm}"
    padding: "6px 12px"
    height: "32px"
  button-consequential:
    backgroundColor: "{colors.human}"
    textColor: "#FFFFFF"
    rounded: "{rounded.sm}"
    padding: "6px 14px"
    height: "32px"
  button-consequential-armed:
    backgroundColor: "{colors.human-deep}"
    textColor: "#FFFFFF"
  input:
    backgroundColor: "{colors.sheet}"
    textColor: "{colors.ink}"
    rounded: "{rounded.sm}"
    height: "32px"
    padding: "0 10px"
  finding-note:
    textColor: "{colors.machine}"
    typography: "{typography.small}"
  proposal-block:
    backgroundColor: "{colors.human-wash}"
    textColor: "{colors.ink}"
    rounded: "{rounded.sm}"
    padding: "16px 18px"
---

# Design System: DevPilot

## Overview

**"Proof."** DevPilot is designed as a proofreader's desk. A galley proof is a working document that someone marks up before anything is printed, and that is exactly the relationship between an agent and a repository: the agent marks, a human signs off, and only then does anything go out.

Two pencils carry the whole identity:
- **Machine blue** (`machine`), after the non-reproducing blue pencil editors used, for everything an agent produced: findings, proposed text, model calls.
- **Human red** (`human`) for human decisions and for actions with consequences outside DevPilot.

Everything else is ink on a pale, slightly green-grey sheet. This is an **Operate** surface. Ambition shows as precision: dense, legible tables; exact numbers; no decoration. The only memorable thing is the two-pencil system, and it is never diluted.

Reference implementation: `prototypes/a-proof/index.html`. Tokens: `design/tokens.css` (source of truth for CSS; this frontmatter mirrors it).

## Colors

### Primary
- **Ink `#1E2320`**: text, primary (non-consequential) buttons, the selected-nav marker.
- **Sheet `#F7F8F4`**: the working surface (content panes, tables, code).
- **Ground `#E9ECE5`**: the desk under the sheets (app background, navigation).

### Secondary: the two pencils (semantic, never decorative)
- **Machine `#2F5FC4`** (+ `machine-wash #E4EBF8`): agent output. Findings, margin notes, model-call labels and proposed content all use it. If a human wrote it, it is never blue.
- **Human `#B8352A`** (+ `human-deep #8E241B`, `human-wash #F6E3E0`): human decisions and consequences. Approval actions, "waiting for you" status, destructive actions and pending counts use it. It is never used for errors produced by the system (see below).

### Tertiary: state
- **OK `#3E6B47`**: completed, valid, added lines.
- **Caution `#8A5A0B`**: degraded, retrying, approaching a budget limit.
- System **errors** are shown in ink with an explicit error glyph and text. They are not red, because red means "your decision". This is deliberate; do not "fix" it.

### Neutral
- `ink-2 #4A514B`: secondary text.
- `ink-3 #5E655F`: tertiary text, line numbers, metadata.
- `rule #CBD1C6`: dividers.
- `rule-soft #DDE1D8`: row separators and hover.
- `edge-control #7A817B`: borders of interactive controls, which need 3:1.
- Diffs: `diff-add #DDEBD9`, `diff-del #F3E3DF`.

Verified contrast (WCAG 2.2): `ink-3` is at least 4.8:1 on every surface, including diff backgrounds; `machine` and `human` are at least 4.7:1 on sheet, ground and diff backgrounds; white on `human` is 5.9:1; `edge-control` is at least 3:1 on sheet and ground.

### Named Rules
- **Two-Pencil Rule.** Blue means "a machine said this", red means "a human must decide or did decide". No other use of either hue, anywhere.
- **No color without words.** Severity, status and diff type are always carried by text or glyph too, never by color alone.
- **Dark theme ("night desk")** is planned but not yet designed. Components must consume semantic tokens only, so it can be added without touching them.

## Typography

- **Atkinson Hyperlegible Next** for the whole UI. It was designed for legibility (distinct `Il1`, `0O`), which matters on a screen full of identifiers.
- **JetBrains Mono** for code, paths, hashes, IDs and numeric columns, **with ligatures disabled** (`font-variant-ligatures: none`). A review tool must show `<=` and `->` exactly as written.

### Hierarchy
| Role | Size / weight | Use |
|---|---|---|
| title | 21 / 700, -0.015em | One per page: the entity name (PR title, approval action) |
| heading | 16 / 700 | Section and panel headings |
| body | 14 / 400, 1.5 | Default text |
| small | 12.5 / 400 | Metadata, labels, table headers |
| code | 12.5 mono, 22px line | Code, diffs, logs, identifiers |

### Named Rules
- **Sentence case everywhere.** No all-caps labels and no tracked-out eyebrows.
- **Numbers align.** `tabular-nums` on any number that sits in a column or updates live, and only there.
- **No display type.** Nothing in the app is larger than `title`.

## Layout

- App shell: 208px navigation on `ground`, plus a content area. Content is made of **sheets** (panes on `sheet`) separated by `rule` lines, not floating cards.
- Detail pages use a **header band** (crumb, title, facts row) and a **working area** split into panes. The Run Inspector is `steps | proof sheet`; the Approval Inbox is `queue | request`.
- Spacing scale is 4px-based (4/8/12/16/20/24/32/48). Panels use 20–28px horizontal padding; table rows use 6–10px vertical padding.
- Prose is capped at 72ch; code and tables are not capped.
- Breakpoints: ≥1280 full layout; 1024–1279 the proof margin collapses into inline notes; 768–1023 panes stack; <768 is read-and-decide only (run status, findings list, approvals). Editing and evals are desktop-only and say so.

## Elevation & Depth

Flat by default. Depth is expressed by **surface change** (ground versus sheet) and **rules**, never by shadows on content.

### Shadow Vocabulary
- `--shadow-overlay: 0 1px 2px rgb(30 35 32 / .08), 0 8px 24px rgb(30 35 32 / .12)` only for overlays: menus, popovers, command palette, dialogs.

## Shapes

- Radius: `xs 2px` for chips and inline marks, `sm 3px` for controls, panes and code sheets, `md 6px` for overlays only.
- Borders are 1px. Emphasis uses an inset 2–3px bar on the leading edge (selected row, active line, pending item), never a thicker border all round.

## Components

### Buttons
- **Default**: sheet background, `edge-control` border, ink text.
- **Primary**: ink fill. Used for actions that stay inside DevPilot (start run, save).
- **Consequential**: `human` fill. Only for actions that affect something outside DevPilot or cannot be undone (post to GitHub, delete, revoke). It always **arms first**: the first press changes the label to an explicit confirmation ("Confirm: post 3 comments to #87") for 4 seconds, and the second press executes.
- Height is 32px; 28px in dense toolbars. Focus is a 2px `machine` outline with a 2px offset.

### Inputs / Fields
32px height, sheet background, `edge-control` border, label always visible above (never a placeholder used as a label). Errors appear as ink text with an error glyph below the field, linked with `aria-describedby`.

### Navigation
A vertical list of text items. The current item sits on sheet with a 2px inset ink bar. Pending counts appear as `human` bold numerals. Only implemented sections appear.

### Tables and lists
Dense rows (32–36px) with a `rule-soft` separator and a sticky small header. Mono for IDs and numbers, which are right-aligned. Hover uses `rule-soft`; selection uses sheet plus a leading inset bar. Filters live in a toolbar above the table, and their state is reflected in the URL.

### Signature: Proof sheet (diff with margin marks)
A code sheet with a fixed-width right margin (280px). Lines with findings get a wavy `machine` underline (offset 3px), and the margin carries a note aligned to the line: `F1` id, title and severity in words. Selecting a note highlights its line with an inset `machine` bar and opens the full finding below. Findings removed by validation are listed under the sheet, struck through, with the reason. Below 1280px, notes render inline beneath their line.

### Signature: Step ledger
A numbered list of steps (a true sequence, so numbering is meaningful). Each row shows the step name, its kind (System, Model call in machine blue, Tool call, Proposal in human red) and its duration in mono. A 2px **duration rule** under each row is proportional to the step's share of total run time, which shows where the time went without needing a separate chart. Expanding a row shows its recorded inputs and outputs as a key/value list.

### Proposal block
A `human-wash` panel with a `human` border. It states what happens on approval and on rejection, then shows the consequential button and the default button. Above it, "Exactly what will be posted" renders the payload as it will appear, with machine-blue left bars.

### Status
A dot plus words. Waiting for you: `human`. Running: ink with a live indicator. Completed: `ok`. Failed: ink with an error glyph. Cancelled: `ink-3`. Never a coloured pill alone.

### States (every data view has all of them)
- **Loading**: skeleton rows matching the real row height, with no shimmer. After 2s, add text naming what is loading.
- **Empty**: one sentence saying what will appear here and the single action that makes it appear. No illustration.
- **Error**: what failed, the identifier (run or correlation ID, copyable), and a retry action when retrying is safe.
- **Sample data**: a dashed-border tag saying "sample data" or "fake provider", next to any value it applies to.

### Motion
- Durations: 120ms (hover/press), 160ms (expand/collapse), 220ms (pane resize/overlays). Easing `cubic-bezier(.2,.8,.2,1)`.
- No entrance animations on page load.
- **Ink settles**: when a live event arrives, its row's leading bar appears in `machine` and fades to `rule` over 600ms. This is the only ambient motion.
- `prefers-reduced-motion`: every transition becomes instant and the settle effect becomes a static bar.

### Logs, timelines and other patterns
Logs are mono, one event per row: relative time, kind glyph, message, expandable JSON. Command palette, menus, dialogs, tooltips, toasts and resizable panels follow the same tokens (overlays use `md` radius plus the overlay shadow). They will be specified here when first built, not before.

## Do's and Don'ts

### Do:
- Use blue only for machine output and red only for human decisions or consequences.
- Show exact numbers in mono with units. Mark every estimate as "estimated" and every fake-provider value as such.
- Prefer a rule or a surface change over a box. Prefer a table over cards.
- Write copy that says exactly what happens: "Post 3 comments", then "Posted".
- Check both locales: Spanish strings run 20–30% longer.

### Don't:
- No gradients, glows, glass, sparkle or robot icons, or "AI" ornament.
- No cards inside cards, and no grids of identical metric cards.
- No all-caps labels, `·`-joined meta strings, or arrows appended to buttons.
- No charts without real data behind them. An empty state beats a decorative chart.
- No coloured badges for information that is not a status or a severity.
- No controls that do nothing. If a feature isn't built, it isn't in the UI.
- No coding ligatures, ever.
