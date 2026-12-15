# Evaluation suites

Each JSON file in a suite folder is one case: a fixture pull request from `fixtures/prs/`
and the issues a reviewer should report on it. Scoring is deterministic code, never a model
judging a model (ADR-0012).

- `expected`: issues the reviewer must find. A kept finding matches an issue when it names the
  same file and a line inside `lines` (inclusive). Each issue and each finding match at most once.
- `acceptable`: real but minor issues. Finding them is neither rewarded nor counted as noise.
- Any other kept finding is **unexpected**. It is not necessarily wrong; it is what a person
  would have to read without it being on the answer key.

The defects are seeded on purpose. Nothing here is real code or a real organisation.
