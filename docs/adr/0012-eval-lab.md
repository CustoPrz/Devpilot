# ADR-0012: Eval Lab, cases with an answer key, scored in code

- Status: Accepted (2026-12-16)
- Builds on: ADR-0001 (Prove is one of three capabilities), ADR-0003 (job queue), ADR-0009 (local models)

## Context
"Prove" means being able to say how good a reviewer is, with evidence, before trusting it. One demo proves nothing: the first real review of the playground pull request by `qwen3:8b` found none of three seeded defects and called the code "correct and secure".

We need a measurement that:
- is reproducible: the same reviewer on the same input can be run again and compared;
- does not depend on a model's opinion of another model's output;
- uses the same code path as real reviews, so we measure the product and not a test harness;
- costs nothing to run (ADR-0005): the scripted provider and local models only.

## Decision

### Cases are fixture pull requests plus an answer key
A suite is a folder (`evals/code-review/`). Each case is a JSON file that names a fixture pull request (`fixtures/prs/<id>`) and lists:
- **expected** issues: the defects a reviewer must find. Each one has a file and an inclusive line range in the head version.
- **acceptable** issues: real but minor. Finding them is neither rewarded nor counted as noise.

The defects are seeded on purpose and the code is our own, so nothing private is ever needed. A test checks that every case points at an existing fixture and at lines that exist.

### Scoring is deterministic code
A kept finding matches an issue when it names the same file and a line inside the range. Matching is one-to-one, in finding order: one finding cannot claim two issues, and two findings on the same issue count it once.

Each finding then falls into one bucket: found, acceptable, or **unexpected**. "Unexpected" deliberately does not say "false positive": a finding off the answer key may be right. It measures what a person would have to read without it being on the key.

Findings dropped by validation (ADR-0006, line references) are counted separately. That shows how often a model invents line numbers, which is a separate quality signal.

### An evaluation is a batch of ordinary runs
Starting an evaluation creates an `eval_runs` row, one normal review run per case (linked by `runs.eval_run_id`) and their jobs, all in one transaction. So:
- every case can be opened in the Run Inspector, with its steps, tool calls and tokens;
- retries, cancellation and idempotency are the ones the queue already has;
- evaluation runs stay out of the Runs list, which is for real work.

### Scores are computed on read, from a frozen copy of the cases
The cases are copied into the `eval_runs` row when the evaluation starts. The score is a pure function of that copy and the stored findings, computed when the result is read. There is no scoring job to retry, nothing can be half-scored, and editing a case file later never rewrites an old result.

A failed or cancelled run scores nothing and is reported as failed. It is never counted as "no findings".

## Alternatives considered
- **A model as judge** (an LLM decides whether a finding matches a defect). It handles paraphrase and near-misses better, but it adds a second model's errors and cost, and the score changes when the judge changes. It could be added later as a second, clearly labelled signal, never as the only one.
- **Matching on text** (keywords in the finding title). Brittle across wording and languages, and easy to game. Location is the one thing a review comment must get right to be usable on GitHub.
- **A separate evaluation runner** (CLI or pytest) outside the product. Simpler, but it would not exercise the real worker path, and its results would not be visible or comparable in the product.
- **Storing scores.** Faster to list, but it creates a second source of truth that can drift from the findings. With a handful of cases per run, computing on read is cheap.

## Consequences
- Location-only matching misses a correct explanation anchored to the wrong line, and credits a vague finding on the right line. The detail page shows the reviewer's own words next to each expected issue, so a person can check.
- The suite is small (three cases, five defects). Small numbers can only show big differences. Growing the suite is the main way to make the numbers meaningful.
- The scripted provider scores 2 of 5 by construction: it has a script only for one case. It demonstrates the scoring and is labelled as scripted everywhere.
- Running the suite with a local model takes minutes, because cases run one after another on the worker.

## How to defend it
- "Why not use GPT-4 as a judge?" Because the thing being measured is whether the reviewer points at the right place, which code can check exactly, and a judge model would make the metric itself non-reproducible.
- "Isn't three cases too few?" Yes, for comparing two good models. Enough to show that a model which finds 0 of 5 is not ready, and to catch a regression in the pipeline. The format is built to grow.
