# Cut a release

For maintainers: publish a new ROAP version to GitHub and PyPI. The `release`
skill in `.agents/skills/release/SKILL.md` is the full checklist; this page is
the same procedure as a recipe.

## The version number

Releases use [CalVer](https://calver.org/) `YYYY.0M.MICRO`, tagged
`vYYYY.0M.MICRO`: the four-digit year, the zero-padded month, and a MICRO
counter that starts at 0 each month.

| Situation                         | Example                     |
| --------------------------------- | --------------------------- |
| First release in a month          | `v2026.11.0`                |
| Another release in the same month | `v2026.11.0` → `v2026.11.1` |
| First release in a new month      | `v2026.11.1` → `v2026.12.0` |

Tags before `v2026.11.0` used SemVer (`v0.2.0`); ignore them. Do not edit a
version in `pyproject.toml` or `pixi.toml`: hatch-vcs takes the package version
from the tag (`2026.11.0` for `v2026.11.0`) when the package is built. The
package metadata drops the month's zero padding (`2026.09.0` becomes
`2026.9.0`).

## Before you start

- You are on `main`, with no uncommitted changes, up to date with `origin/main`.
  Never release from another branch.
- The `## [Unreleased]` section of `CHANGELOG.md` has entries.
- You can run the manual regression (step 4). It needs a workbook that is not in
  this repository and is never added to it.

## Steps

1. Find the last release and work out the new version:

   ```bash
   git tag --sort=-v:refname | head -1
   ```

   Check that the new tag has the right form; this changes nothing:

   ```bash
   pixi run -e build python tools/release_version.py check-tag v2026.12.0
   ```

   ```text
   v2026.12.0 is a CalVer release tag
   ```

2. In `CHANGELOG.md`, rename `## [Unreleased]` to the version and today's date,
   in the form of the existing entries (`## [2026.11.0] - 2026-11-04`), and add
   a new empty `## [Unreleased]` section above it.

3. Commit the change:

   ```bash
   git add CHANGELOG.md
   git commit -m "chore(release): prepare vYYYY.0M.MICRO"
   ```

   If an AI assistant helped, end the message with an
   `Assisted-by: <harness>:<model>` trailer, as `AI_POLICY.md` says.

4. Run the manual regression on this commit, before anything is tagged or
   pushed. It runs the whole pipeline on an unpublished workbook that is not in
   this repository, and compares the [Stage 4](../../GLOSSARY.md#pipeline)
   verdict counts on [Samples](../../GLOSSARY.md#rows) with the expected ones.
   Follow
   [docs/manual-regression.md](https://github.com/uw-ssec/roap/blob/main/docs/manual-regression.md)
   for where the workbook and the output must live and what to do with the
   result. The command is:

   ```bash
   pixi run manual-regression /path/outside/repo/<workbook>.xlsx
   ```

   It exits 0 and ends with `RESULT: MATCH` when the counts match, exits 1 on
   `RESULT: MISMATCH`, and exits 2 when the pipeline could not run. Go on only
   on `RESULT: MATCH`. Keep the summary JSON it prints for the release notes;
   publish nothing else from its output folder.

5. Tag the commit:

   ```bash
   git tag -a vYYYY.0M.MICRO -m "vYYYY.0M.MICRO"
   ```

6. Push the commit and the tag:

   ```bash
   git push origin main --follow-tags
   ```

7. Create the GitHub release from the tag, with the changelog section under
   `## What's Changed`, the summary JSON under `## Manual regression`, and a
   compare link to the previous tag. With those notes written to a file
   `notes.md` outside the repository:

   ```bash
   gh release create vYYYY.0M.MICRO --title "vYYYY.0M.MICRO" --notes-file /path/outside/repo/notes.md
   ```

   The skill's steps for plugin zip files do not apply: this repository has no
   `plugins/` folder.

8. Watch the Publish workflow (`.github/workflows/publish.yml`). Publishing the
   release starts it: it checks the tag, builds the sdist and wheel, checks that
   both carry the tag's version, and uploads them to PyPI.

## What goes wrong most often

- **A tag that is not `vYYYY.0M.MICRO`**, such as `v2026.12` or an unpadded
  `v2026.9.0`. The workflow's tag check fails and nothing is published:

  ```text
  tag 'v2026.9.0' is not a CalVer release tag (expected 'vYYYY.0M.MICRO')
  ```

  Check the tag with `tools/release_version.py check-tag` before you push it.

- **`RESULT: MISMATCH`, or the pipeline stopped**, in step 4. Do not tag and do
  not push; `docs/manual-regression.md` says what to check.
- **Expecting the merge to `main` to release.** Each merge to `main` publishes a
  development build, `YYYY.0M.MICRO.devN`, to TestPyPI only. PyPI gets a version
  only from a published GitHub release.
