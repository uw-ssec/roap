"""The workflow that builds the documentation site and deploys it to GitHub Pages (#56)."""

import re
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "docs.yml"

ON_PUSH_TO_MAIN = "github.event_name == 'push' && github.ref == 'refs/heads/main'"


@pytest.fixture(scope="module")
def workflow() -> dict:
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def job(workflow: dict) -> dict:
    assert list(workflow["jobs"]) == ["build", "deploy"]
    return workflow["jobs"]["build"]


@pytest.fixture(scope="module")
def deploy(workflow: dict) -> dict:
    return workflow["jobs"]["deploy"]


def test_runs_on_pull_requests_and_pushes_to_main_only(workflow: dict) -> None:
    # PyYAML parses the bare `on:` key as boolean True.
    triggers = workflow.get("on", workflow.get(True))
    assert list(triggers) == ["pull_request", "push"]
    assert triggers["pull_request"] == {"branches": ["main"]}
    assert triggers["push"] == {"branches": ["main"]}
    assert "pull_request_target" not in triggers


def test_permissions_are_least_privilege(workflow: dict, job: dict, deploy: dict) -> None:
    assert workflow["permissions"] == {}
    assert job["permissions"] == {"contents": "read"}
    assert deploy["permissions"] == {"pages": "write", "id-token": "write"}


def test_one_linux_job_without_a_matrix(job: dict) -> None:
    assert job["runs-on"] == "blacksmith-2vcpu-ubuntu-2404"
    assert "strategy" not in job
    assert 0 < job["timeout-minutes"] <= 30


def test_every_action_is_pinned_to_a_commit_sha(workflow: dict) -> None:
    uses = [s["uses"] for j in workflow["jobs"].values() for s in j["steps"] if "uses" in s]
    assert uses
    for ref in uses:
        assert re.fullmatch(r"[\w.-]+/[\w.-]+@[0-9a-f]{40}", ref), ref


def test_checkout_does_not_persist_credentials(job: dict) -> None:
    checkout = next(s for s in job["steps"] if s.get("uses", "").startswith("actions/checkout@"))
    assert checkout["with"]["persist-credentials"] is False


def test_checkout_fetches_tags_for_the_roap_version(job: dict) -> None:
    # The tutorials run Stage QC, whose configs require roap >=0.2.0; without
    # tags hatch-vcs gives 0.1.devN and every tutorial stops (#59).
    checkout = next(s for s in job["steps"] if s.get("uses", "").startswith("actions/checkout@"))
    assert checkout["with"]["fetch-depth"] == 0


def test_untagged_version_is_bootstrapped_before_the_build(job: dict) -> None:
    steps = job["steps"]
    names = [s.get("name") for s in steps]
    bootstrap = names.index("Bootstrap untagged development version")
    build = next(i for i, s in enumerate(steps) if "pixi run docs-build" in s.get("run", ""))
    assert bootstrap < build
    run = steps[bootstrap]["run"]
    assert "git describe --tags --match 'v[0-9]*'" in run
    assert "pixi run -e docs python tools/release_version.py dev" in run
    assert 'SETUPTOOLS_SCM_PRETEND_VERSION="$version" pixi reinstall -e docs --locked roap' in run


def test_pixi_installs_the_locked_docs_environment_with_cache(job: dict) -> None:
    setup = next(s for s in job["steps"] if s.get("uses", "").startswith("prefix-dev/setup-pixi@"))
    assert setup["with"]["environments"] == "docs"
    assert setup["with"]["locked"] is True
    assert setup["with"]["cache"] is True


def test_build_runs_docs_build_and_keeps_its_log(job: dict) -> None:
    steps = job["steps"]
    build_index = next(i for i, s in enumerate(steps) if "pixi run docs-build" in s.get("run", ""))
    build = steps[build_index]
    assert build["shell"] == "bash"
    assert "set -o pipefail" in build["run"]
    assert 'tee "$RUNNER_TEMP/docs-build.log"' in build["run"]

    # jupyter book build exits 0 on MyST warnings and errors, so a later step
    # reads the log for the markers MyST prints on them.
    later = [s.get("run", "") for s in steps[build_index + 1 :]]
    check = next(r for r in later if "$RUNNER_TEMP/docs-build.log" in r)
    assert "⚠" in check
    assert "⛔" in check
    assert "::error::" in check


def test_build_uses_the_project_site_base_url(job: dict) -> None:
    # The site is served from https://uw-ssec.github.io/roap/, on pull
    # requests as well, so the build checked in review is the one deployed.
    build = next(s for s in job["steps"] if "pixi run docs-build" in s.get("run", ""))
    env = {**job.get("env", {}), **build.get("env", {})}
    assert env["BASE_URL"] == "/roap"


def test_build_uploads_the_site_only_on_push_to_main(job: dict) -> None:
    upload = next(s for s in job["steps"] if s.get("uses", "").startswith("actions/upload-pages-artifact@"))
    assert upload["if"] == ON_PUSH_TO_MAIN
    assert upload["with"] == {"path": "_build/html"}


def test_deploy_needs_the_build_and_runs_only_on_push_to_main(deploy: dict) -> None:
    assert deploy["needs"] == "build"
    assert deploy["if"] == ON_PUSH_TO_MAIN
    assert deploy["runs-on"] == "ubuntu-latest"
    assert 0 < deploy["timeout-minutes"] <= 30


def test_deploy_uses_the_github_pages_environment(deploy: dict) -> None:
    step = next(s for s in deploy["steps"] if s.get("uses", "").startswith("actions/deploy-pages@"))
    assert deploy["environment"] == {
        "name": "github-pages",
        "url": "${{ steps." + step["id"] + ".outputs.page_url }}",
    }


def test_deploys_do_not_overlap_or_cancel_each_other(deploy: dict) -> None:
    assert deploy["concurrency"]["group"]
    assert deploy["concurrency"]["cancel-in-progress"] is False


def test_no_expressions_inside_run_scripts(workflow: dict) -> None:
    for j in workflow["jobs"].values():
        for step in j["steps"]:
            assert "${{" not in step.get("run", ""), step.get("name")
