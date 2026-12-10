---
name: release
description:
  Use when a new version needs cutting — a CalVer version, changelog entry, git
  tag, GitHub release, and plugin zip assets.
---

# Release

Create a versioned release with changelog, tag, GitHub release, and plugin zip
assets.

## Arguments

None. The version is derived from today's date.

## Instructions

1. Determine the release month: today's `YYYY.0M` (e.g. `2026.11`).

2. Get the current version:

   - Check `git tag --sort=-v:refname | head -1` for the latest tag
   - Tags before `v2026.11.0` used SemVer (`v0.2.0`); ignore them for the MICRO
     calculation

3. Calculate the new version following [CalVer](https://calver.org/)
   `YYYY.0M.MICRO`, as [xarray](https://github.com/pydata/xarray/tags) does —
   see [Version Guidelines](#version-guidelines).

4. Verify readiness:

   - `git status` — must be on `main` with no uncommitted changes
   - `git pull origin main` — must be up to date
   - Warn and stop if not on `main` or if there are uncommitted changes

5. Read `CHANGELOG.md` and check that the `[Unreleased]` section has content.

6. Update `CHANGELOG.md`:

   - Rename `[Unreleased]` to `[YYYY.0M.MICRO] -- YYYY-MM-DD` (today's date)
   - Add a new empty `[Unreleased]` section above it
   - Don't edit a version in `pyproject.toml` or `pixi.toml`: hatch-vcs reads it
     from the tag created in step 9

7. Commit the release preparation:

   ```bash
   git add CHANGELOG.md
   git commit -m "chore(release): prepare vYYYY.0M.MICRO" -m "Assisted-by: <harness>:<model>"
   ```

   See the `commit` skill for the trailer format. Omit it entirely if the
   release was cut without AI assistance.

8. Run the manual regression on the commit from step 7, before anything is
   tagged or pushed:

   - Follow `docs/manual-regression.md` (ADR-0008). Stop here until the check
     gives `RESULT: MATCH` on this commit.
   - The check needs an unpublished workbook that is not in this repository. An
     agent asks the person to run the check, or to give the workbook's location.
     It never searches for the workbook, and it never skips this step because
     the workbook is not on the machine.
   - On `MISMATCH`, or when the pipeline stops, do not tag and do not push.
     Follow the page's section on what to do when the result differs.
   - Keep the summary JSON for the release notes in step 12. Publish nothing
     else from the output folder: the Stage outputs contain the unpublished
     data.
   - Before publishing the summary JSON, check that its `config_dir` is not an
     absolute path from your machine.

9. Create the git tag:

   ```bash
   git tag -a vYYYY.0M.MICRO -m "vYYYY.0M.MICRO"
   ```

10. Push the commit and tag:

    ```bash
    git push origin main --follow-tags
    ```

11. Build plugin zip assets:

    - For each directory in `plugins/`, create a zip archive
    - **Zip naming convention:**
      - Default: `plugin_name_MM_DD_YYYY.zip` (snake_case plugin name + date)
      - If a release already exists for today (check `gh release list`), append
        a sequence suffix: `plugin_name_MM_DD_YYYY_2.zip`, `_3.zip`, etc.
    - Example: `recipe_workshop_03_30_2026.zip`, or
      `recipe_workshop_03_30_2026_2.zip` for a second release that day
    - Create zips from within the `plugins/` directory so the zip root is the
      plugin folder itself:
      ```bash
      cd plugins && zip -r ../plugin_name_MM_DD_YYYY.zip plugin-dir-name/ -x "*.DS_Store" "*__pycache__/*" "*.pyc" && cd ..
      ```
    - Exclude unnecessary files from zip: `.DS_Store`, `__pycache__`, `*.pyc`

12. Create a GitHub release with plugin zips as assets:

    ```bash
    gh release create vYYYY.0M.MICRO --title "vYYYY.0M.MICRO" \
      --notes "$(cat <<'EOF'
    ## What's Changed

    <extract the relevant section from CHANGELOG.md>

    ## Plugin Assets

    <list each plugin zip with name and description>

    ## Manual regression

    ~~~json
    <the summary JSON from step 8>
    ~~~

    **Full Changelog**: <repo compare URL>/compare/vPREVIOUS...vYYYY.0M.MICRO
    EOF
    )" \
      plugin_name_MM_DD_YYYY.zip
    ```

    Publishing the release triggers `.github/workflows/publish.yml`, which
    uploads the package to PyPI. That job fails unless the tag is
    `vYYYY.0M.MICRO` and the built sdist and wheel carry that version.

13. Clean up zip files from the repo root after successful upload.

14. Confirm: "Released vYYYY.0M.MICRO — <release URL>"

## Version Guidelines

Format: `YYYY.0M.MICRO` — four-digit year, zero-padded month, and a MICRO
counter that starts at `0` for the first release of the month and increments for
each further release that month. The version carries no compatibility meaning;
note breaking changes in `CHANGELOG.md`.

| Situation                         | Example                     |
| --------------------------------- | --------------------------- |
| First release in a month          | `v2026.11.0`                |
| Another release in the same month | `v2026.11.0` → `v2026.11.1` |
| First release in a new month      | `v2026.11.1` → `v2026.12.0` |

The package version is the tag without the `v` (`2026.11.0`), set by hatch-vcs
at build time. Package metadata drops month zero-padding (`2026.09.0` →
`2026.9.0`).

## Zip Naming Rules

- Plugin directory name is converted to snake_case: `recipe-workshop` →
  `recipe_workshop`
- Date format is `MM_DD_YYYY`
- Sequence suffix only added when multiple releases occur on the same day
- Sequence starts at `_2` (first release of the day has no suffix)

## Rules

- Must be on `main` branch with no uncommitted changes
- Must have content in `[Unreleased]` section of CHANGELOG.md
- Never create a release from a feature branch
- Never cut a release on `MISMATCH`, on a stopped pipeline, or when the manual
  regression was not run (`docs/manual-regression.md`)
- Tag format is always `vYYYY.0M.MICRO` (with `v` prefix, zero-padded month)
- Ask for confirmation before pushing the tag and creating the release
- If CHANGELOG.md doesn't exist or has no `[Unreleased]` section, warn and ask
  how to proceed
- Never commit generated zip files — they are upload artifacts only
- NEVER add "Generated with" or similar marketing lines to the release notes
- NEVER include sensitive information in the release notes or changelog
