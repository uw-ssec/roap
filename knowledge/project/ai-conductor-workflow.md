---
type: Process
title: How P3 was delivered with an AI conductor and one worker per task
description:
  "One conductor session planned, verified and asked for approvals; each task
  had its own worker in a git worktree; every report was checked against the
  code, by hand runs and by a second review tool."
tags: [process, ai-assisted, review, p3]
generated: { by: agent/claude-code, at: "2026-12-09T00:53:20Z" }
status: draft
---

## Scope and status

This note records the working method the maintainer (Don Setiawan) set for the
P3 milestone on 2026-12-07, and what it showed. It describes one way of working
that was used for eleven pull requests (#133 to #140, #148 to #150). It is not a
rule of the repository: `AGENTS.md`, `.agents/rules/` and `AI_POLICY.md` are.

## Roles

- **Conductor** (one AI session): reads the issues and the code, splits the work
  into tasks, writes each task's brief, checks every report, drafts pull request
  and issue texts, and asks the maintainer for decisions and approvals.
- **Worker** (one AI session per task, in its own git worktree): writes the
  code, tests and documents for one task, test-first, and reports. A worker does
  not push, does not touch pull requests or issues, and does not start further
  agents.
- **Maintainer**: decides, and approves every outward action.

## Rules the maintainer set

- Every push, pull request, merge, issue creation, issue close and comment needs
  the maintainer's go-ahead **for that one action**. An approval does not carry
  over to the next action. The conductor states a recommendation with each
  request.
- One problem per pull request, linked to its issue. Squash-merge with a
  conventional subject and a written body.
- A branch is brought up to date by merging `origin/main` into it, not by a
  rebase.
- A worker never regenerates the golden baseline to make a test pass.
- AI-written pull request bodies, issues and comments start with a line that
  says so. Commits end with `Assisted-by: <harness>:<model>` (`AI_POLICY.md`).
- Merge only when the three `test` jobs are green.

## How a task was checked

1. The conductor read the whole diff.
2. The conductor ran the full suite and `pixi run pre-commit-all` itself, in the
   worker's worktree, and did not repeat the worker's numbers.
3. The conductor ran the changed command by hand, or compared the change with
   the real behaviour of the pipeline in a small script.
4. A second tool reviewed the branch statically (`codex review --base <base>`).
5. Each claim of the worker's report was checked against the code before it went
   into a pull request body.
6. A finding went back to the same worker as a test-first fix, in a new commit.

## What it showed

- **Each of the three checks found defects the others missed.** Hand runs found
  two tracebacks in `roap export`. Comparison with the real run found four false
  "valid" answers in the first `roap validate`. The second review tool found,
  among others, a formula written from user text, a crash on an all-empty
  column, and an `--overwrite` path that could replace the run's own export.
- **Local "verified" was wrong once.** A test passed locally and failed on one
  CI platform (see [engineering pitfalls](engineering-pitfalls.md)).
- **A review loop has to be stopped on purpose.** After three rounds on the
  validation module the review still found cases with exotic configs. The
  conductor stopped, listed them as known limits in the pull request, and told
  the maintainer.
- **Parallel tasks conflict in `CHANGELOG.md`.** Merge order was planned for it,
  and a push was held back until the pull request before it had merged, to save
  a CI round.
- **Pull requests grew past the 200 to 400 line target** when a module, its
  tests and its documentation were one unit. Each such pull request says so.
- **Side findings became issues, not scope.** Seven follow-up issues (#141 to
  #147) came from defects found while working on something else; three more
  (#151 to #153) from documents that did not match the code.
- **A recovery ledger was needed.** The conductor kept a running file of
  decisions, commit ids and pending approvals, because a long session loses its
  early context.

## Unpublished data

The April 2026 dataset (see
[Requested Dataset](../prototype/requested-dataset.md)) was used only on the
maintainer's machine, outside the repository. The conductor read counts and
column structure only, deleted the Stage outputs after each run, and put nothing
but the summary of `docs/manual-regression.md` into public text.
