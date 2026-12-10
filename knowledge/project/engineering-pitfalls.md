---
type: Fact
title:
  "Engineering pitfalls found in P3: tests, CI, branches and open engine defects"
description:
  "Non-obvious behaviour of the test suite, CI, stacked branches, CLI errors and
  Excel writing that cost time in P3, with the open issues for engine defects
  found on the way."
tags: [testing, ci, git, pitfalls, p3]
generated: { by: agent/claude-code, at: "2026-12-09T00:53:20Z" }
status: draft
---

## Scope

Things that are true of this repository, are not obvious from reading it, and
cost time during the P3 work (2026-12-07 to 2026-12-08, pull requests #133 to
#140 and #148 to #150). Each entry says what was seen and what to do.

## Running the tests

- **Run the suite as CI does: `GITHUB_ACTIONS=true pixi run test`.** With that
  variable set, rich styles Typer's usage errors, and the ANSI codes break up
  text such as `No such option: --gui`. A test that passed locally failed on the
  macOS runner only (#137). Strip ANSI codes before asserting on a usage error.
  Why only the macOS runner styled the text was not established.
- **In a git worktree, `tests/test_migration_test_count.py` fails**, because the
  `references/prototype` submodule is not checked out there. One test in
  `tests/test_no_unpublished_data.py` is skipped for the same reason. Expect "1
  failed, 1 skipped" in a worktree; CI checks the submodule out.
- **A stale `src/roap.egg-info` in a checkout gives two local-only failures**
  (`tests/test_changelog.py::test_version_consistency` and one test in
  `tests/test_stage_config.py`), because it reports an old version.
- **A test that creates a symlink must skip on `OSError`.** Windows runners may
  not allow symlinks.
- **`ROAP_REQUIRE_GUI=1`** makes the GUI tests fail instead of skip when no
  display is available. CI's "GUI smoke tests" step runs only
  `tests/test_gui_launcher.py`.
- **Never regenerate `tests/golden/` to make a test pass.** A change that
  legitimately alters a golden file is listed difference by difference and
  checked by a person.

## Tests are not enough for a command

Run a new command by hand with bad inputs before calling it done. The first
version of `roap export` passed its tests and still printed a traceback for an
output path in a folder that does not exist, and for a 0-byte input file. Both
were found by hand runs.

## CI and pull requests

- The `CI` workflow (job `test` on ubuntu, windows and macos) runs for pushes to
  `main` and for pull requests **with base `main`**. A pull request against
  another branch gets no test run.
- Right after a push, `gh pr checks` can report no checks. Wait until the three
  `test` jobs exist and have finished before reading the result.
- `pixi run okf-validate` is in neither CI nor pre-commit. The bundle is
  conformant ([#152](https://github.com/uw-ssec/roap/issues/152)), but nothing
  checks that it stays so. Compare the command's output before and after an edit
  under `knowledge/`. A concept links to a repository file outside the bundle
  with `https://github.com/uw-ssec/roap/blob/main/<path>`: okf reports a
  relative link to a `.md` file outside `knowledge/` as a broken concept link,
  even when the path is right.
- **`okf relate` rewrites the source concept's frontmatter** (okf-agent-memory
  0.4.4): it dropped a multi-line `description`, replaced `generated` with the
  current actor and time, and turned `updated` into a quoted string. After
  `okf relate`, restore the frontmatter from git and keep only the link line it
  appended. `okf create` only appends to the parent index and to `log.md`.

## Branches

- **`CHANGELOG.md` conflicts between parallel pull requests.** Every pull
  request appends under `[Unreleased]`, so two open pull requests conflict as
  soon as one merges. Bring the other up to date by merging `origin/main` into
  it and keeping both entries. Do not rebase a pushed branch.
- **A branch stacked on another pull request's branch conflicts after that pull
  request is squash-merged**, in every file both touch. When the base branch's
  tip and `main` have the same tree (`git rev-parse '<a>^{tree}' '<b>^{tree}'`),
  the right result is the stacked branch's own text in each conflict. Check that
  the tree after the merge equals the tree before it.
- A squash-merged branch is not an ancestor of `main`. Before deleting it,
  compare trees or diffs, not ancestry.

## Engine behaviour worth knowing

- **`common.die()` hides its message from the exception.** It prints to stderr
  and raises `SystemExit(2)`. See
  [validation rules](../decisions/preflight-validation-rules.md).
- **Read a pipeline CSV as text when identifiers matter**: `dtype=str`,
  `keep_default_na=False`. Otherwise a cruise ID `007` becomes `7` and `NA`
  becomes missing. The invariant tests do the same
  ([invariant test comparison](../decisions/invariant-test-comparison.md)).
- **An all-empty text column is read by pandas as float64**, so `.str` raises
  `AttributeError`. This broke the reason-code tally of the manual regression on
  a workbook where every row passes.
- **openpyxl writes a string that starts with `=` as a formula.** Set the cell's
  type to text when writing user text.
- **openpyxl drops a workbook's data-validation extension on load.** Do not load
  and re-save a template that relies on it.
- **A new Stage 4 verdict signal must be written literally** in
  `stage4.add_readiness_status` and added to `FLAG_RULES` or `NOT_MAPPED` in
  `src/roap/qc_flag_export.py`. The completeness test
  (`tests/test_qc_flags_complete.py`) does not see a signal added in a loop
  ([#132](https://github.com/uw-ssec/roap/issues/132)).
- **Exit codes differ by command.** `roap run` exits 2 on a stop, with one
  `Error:` line. `roap validate` and `roap export` exit 1 on an error. A Typer
  usage error exits 2.

## Engine defects found and not fixed

Each was reproduced on `main` and has an open issue.

| Issue | Defect                                                                                                                             |
| ----- | ---------------------------------------------------------------------------------------------------------------------------------- |
| #141  | `GROUP_BY` naming a Stage QC column: some names crash, some run and silently group by another column. #136 fixed only seven names. |
| #142  | An unknown key under `thresholds` in `07_stage3.yaml` crashes the run with a `TypeError` instead of a config error.                |
| #143  | `PHSTD_QC: false` with no pH temperature column crashes Stage 1B while it writes its manifest. The cause is not established.       |
| #144  | A non-numeric Stage QC number such as `TA_MAD_K` stops the run with a message that does not name the parameter.                    |
| #145  | The stamp tool overwrites existing files and existing provenance values without a warning.                                         |
| #146  | Question for the lab: should a CRM Tag that names another batch than `CRM_BATCH` stop the run?                                     |

## Documents

- The implementation plan in `docs/superpowers/plans/` has no text for the tasks
  P3-01 to P3-07 that the P3 issues refer to.
- The `release` skill did not mention the manual regression until 2026-12-09.
  Its step 8 now stops a release until the check gives `MATCH`
  ([#153](https://github.com/uw-ssec/roap/issues/153), #157).
- Several planning documents still describe the GUI's validate button in older
  terms; they were left unchanged.
