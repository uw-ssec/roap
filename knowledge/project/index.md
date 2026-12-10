# Project

<!-- prettier-ignore -->
- [ROAP Project Overview](overview.md) - Production-grade OA pipeline from research prototype
- [ROAP v1.0.0 Epic Delivery Plan](epic.md) - Revised priority matrix with P-1
  migration blocking all work
- [Project Tech Stack](tech-stack.md) - Pixi-only, Python 3.11, single engine
  three doors, pytest+hypothesis, cross-platform CI, conventional commits
- [Detailed Project Overview](overview-detailed.md) - Mission, problem,
  solution, 6 personas, current state (prototype v0.2.0), target (v1.0.0),
  success metrics
- [Meeting Prep 2026-09-15](meeting-prep-2026-09-15.md) - Council review
  preparation, prototype location blocker, priority restructuring, real dataset
  regression gate, Kofi bidirectional workflow
- [AI-Friendly PRD](ai-prd.md) - Complete PRD for ROAP v1.0.0: objective,
  12-week timeline, constraints, non-goals, code paths, glossary, acceptance
  criteria, references, risks, metrics, open questions
- [Open Questions for Engineering](open-questions.md) - 10 engineering
  questions: queryable layer scope (resolved: NetCDF, ADR-0001), PyCO2SYS
  version, real dataset access, GPG signing, PyPI publishing, cross-platform vs
  export, wider codebase, data volume, ADR-0012 domain confirmation, laboratory
  blanks

* [A run reads configs/ only with --config-dir](run-configuration.md) - Without
  --config-dir a run uses the built-in defaults; the files in configs/ are
  overrides that change three settings, and only the CRM certified values are
  found without the option.
* [Engineering pitfalls found in P3: tests, CI, branches and open engine defects](engineering-pitfalls.md) -
  Non-obvious behaviour of the test suite, CI, stacked branches, CLI errors and
  Excel writing that cost time in P3, with the open issues for engine defects
  found on the way.
* [How P3 was delivered with an AI conductor and one worker per task](ai-conductor-workflow.md) -
  One conductor session planned, verified and asked for approvals; each task had
  its own worker in a git worktree; every report was checked against the code,
  by hand runs and by a second review tool.
