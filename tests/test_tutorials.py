"""The notebooks are the site's executed tutorials (#59).

The toc and the docs-build flags are checked offline from ``myst.yml`` and
``pixi.toml``. The ``slow`` tests run the getting-started notebook and Stage
notebooks 04 to 08 with Papermill, as the docs build executes them: without
any parameter (they then read ``examples/example_data.xlsx`` and write under
the git-ignored ``outputs/notebooks/``), and with an explicit ``INPUT_CSV`` and
``OUT_DIR`` (they then write there and nowhere else). They also run the
results and plotting notebook, which saves its PNG files to the git-ignored
``notebooks/oa_figures/``, and the extended figures notebook on an explicit input.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

import pandas as pd
import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
NOTEBOOKS = REPO_ROOT / "notebooks"
NOTEBOOK_OUTPUTS = REPO_ROOT / "outputs" / "notebooks"
FIGURES_DIR = NOTEBOOKS / "oa_figures"

GETTING_STARTED = "notebooks/getting_started.ipynb"
STAGE_TUTORIALS = [
    "notebooks/02_ta_ph_qc.ipynb",
    "notebooks/04_stage1a.ipynb",
    "notebooks/05_stage1b.ipynb",
    "notebooks/06_stage2.ipynb",
    "notebooks/07_stage3.ipynb",
    "notebooks/08_stage4.ipynb",
]
RESULTS_TUTORIAL = "notebooks/oa_figures.ipynb"
FIGURE_NOTEBOOKS = [RESULTS_TUTORIAL, "notebooks/oa_figures_extended.ipynb"]

# Notebook stem -> (its output folder as run_pipeline names it, its main data
# file, the run_pipeline folder and file it reads).
STAGES = {
    "04_stage1a": (
        "oa_stage1a_outputs",
        "data/staged.csv",
        "oa_prelim_data__qc_outputs/sheet_oa_data/data/derived.csv",
    ),
    "05_stage1b": (
        "oa_stage1b_outputs",
        "data/analysis_ready_samples.csv",
        "oa_stage1a_outputs/data/staged.csv",
    ),
    "06_stage2": ("oa_stage2_outputs", "data/enhanced.csv", "oa_stage1b_outputs/data/analysis_ready_samples.csv"),
    "07_stage3": ("oa_stage3_outputs", "data/enhanced.csv", "oa_stage2_outputs/data/enhanced.csv"),
    "08_stage4": ("oa_stage4_outputs", "data/analysis_ready.csv", "oa_stage3_outputs/data/enhanced.csv"),
}

# Stage 4's verdicts on the example workbook: 20 Samples and 7 CRM and
# Standard rows (docs/getting-started/quickstart.md).
EXAMPLE_VERDICTS = {"PASS": 16, "FAIL": 3, "REVIEW": 1, "CRM_QC": 4, "STD_QC": 3}
EXAMPLE_ROW_ROLES = {"SAMPLE": 20, "CRM": 4, "STANDARD": 3}


def _toc_files(entries: list) -> list[str]:
    files = []
    for entry in entries:
        if "file" in entry:
            files.append(entry["file"])
        files.extend(_toc_files(entry.get("children", [])))
    return files


@pytest.fixture(scope="module")
def toc() -> list:
    return yaml.safe_load((REPO_ROOT / "myst.yml").read_text(encoding="utf-8"))["project"]["toc"]


def test_tutorials_section_lists_the_notebooks_in_pipeline_order(toc: list) -> None:
    tutorials = next(e for e in toc if e.get("title") == "Tutorials")
    assert _toc_files([tutorials]) == [
        "docs/tutorials/tutorials.md",
        GETTING_STARTED,
        *STAGE_TUTORIALS,
        RESULTS_TUTORIAL,
    ]


def test_toc_stems_stay_unique_with_the_notebooks(toc: list) -> None:
    # A page's URL comes from its file stem; notebooks/quickstart.ipynb would
    # have collided with docs/getting-started/quickstart.md.
    stems = [Path(f).stem.lower() for f in _toc_files(toc)]
    assert len(stems) == len(set(stems)), stems
    assert not (NOTEBOOKS / "quickstart.ipynb").exists()


def test_optional_and_extended_figures_notebooks_stay_out_of_the_toc(toc: list) -> None:
    # oa_figures_extended is a working notebook for a finished run on real data.
    files = _toc_files(toc)
    for name in ("01_excel_viewer", "03_qc_output_review", "oa_figures_extended"):
        assert f"notebooks/{name}.ipynb" not in files


@pytest.mark.parametrize("notebook", FIGURE_NOTEBOOKS)
def test_figure_notebooks_need_no_seaborn(notebook: str) -> None:
    # seaborn is not a dependency of ROAP; both notebooks use matplotlib only.
    cells = json.loads((REPO_ROOT / notebook).read_text(encoding="utf-8"))["cells"]
    for cell in cells:
        if cell["cell_type"] != "code":
            continue
        source = "".join(cell["source"])
        assert not re.search(r"^\s*(import|from)\s+seaborn\b", source, re.MULTILINE), source
        assert not re.search(r"\bsns\.", source), source


def test_docs_build_executes_notebooks_and_fails_on_a_failing_cell() -> None:
    pixi = tomllib.loads((REPO_ROOT / "pixi.toml").read_text(encoding="utf-8"))
    cmd = pixi["feature"]["docs"]["tasks"]["docs-build"]["cmd"]
    # --execute runs every notebook in the toc; without --strict a cell that
    # raises is only logged and the build still exits 0.
    assert "jupyter book build --html --execute --strict" in cmd


def test_notebook_outputs_are_gitignored() -> None:
    # outputs/notebooks/ holds the default outputs of notebooks 04 to 08 and
    # of the getting-started notebook; notebook 02 writes next to the workbook;
    # the results and plotting notebook saves its PNG files to oa_figures/.
    for path in ("outputs/notebooks/", "examples/example_data__qc_outputs/", "notebooks/oa_figures/"):
        result = subprocess.run(["git", "check-ignore", "-q", path], cwd=REPO_ROOT, timeout=60)
        assert result.returncode == 0, f"{path} is not gitignored"


# ---------------------------------------------------------------------------
# Executing the notebooks
# ---------------------------------------------------------------------------


def _untracked_and_modified() -> set[str]:
    """Paths git reports as changed or untracked and not ignored."""
    out = subprocess.run(
        ["git", "status", "--porcelain", "--untracked-files=all"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    ).stdout
    return set(out.splitlines())


def _files_under(root: Path) -> dict[str, int]:
    if not root.exists():
        return {}
    return {p.relative_to(root).as_posix(): p.stat().st_mtime_ns for p in root.rglob("*") if p.is_file()}


def _papermill(notebook: str, executed: Path, **params: str) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if k != "GIT_COMMIT"}
    args = [sys.executable, "-m", "papermill", notebook, str(executed)]
    for name, value in params.items():
        args += ["-p", name, value]
    return subprocess.run(args, cwd=NOTEBOOKS, capture_output=True, text=True, env=env, timeout=600)


def _without_source_columns(df: pd.DataFrame) -> pd.DataFrame:
    # The input's path and the Stage timestamps differ between runs, as in
    # tools/golden_baseline.py.
    volatile = re.compile(r"^(source_file(_stage\w+)?|stage\w+_processed_utc)$")
    return df.drop(columns=[c for c in df.columns if volatile.match(str(c))])


def _verify_bundle(out_dir: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["roap", "verify-bundle", str(out_dir)], capture_output=True, text=True, encoding="utf-8", timeout=120
    )


@pytest.fixture(scope="module")
def pipeline_run(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """run_pipeline's outputs on the example workbook, to compare against."""
    from roap.pipeline import run_pipeline

    out = tmp_path_factory.mktemp("pipeline")
    run_pipeline(REPO_ROOT / "examples" / "example_data.xlsx", out, log=lambda _line: None)
    return out


@pytest.mark.slow
@pytest.mark.parametrize("stem", sorted(STAGES))
def test_stage_notebook_runs_without_parameters(stem: str, tmp_path: Path, pipeline_run: Path) -> None:
    folder, data_file, _ = STAGES[stem]
    before = _untracked_and_modified()
    outputs_before = _files_under(NOTEBOOK_OUTPUTS)

    result = _papermill(f"{stem}.ipynb", tmp_path / f"{stem}.run.ipynb")
    assert result.returncode == 0, result.stderr[-3000:]

    # It wrote its own folder and its input folder under outputs/notebooks/,
    # nothing else there, and nothing git would see.
    assert _untracked_and_modified() == before
    changed = {
        path.split("/", 1)[0]
        for path, mtime in _files_under(NOTEBOOK_OUTPUTS).items()
        if outputs_before.get(path) != mtime
    }
    assert changed == {folder, f"{stem}_input"}

    out_dir = NOTEBOOK_OUTPUTS / folder
    got = pd.read_csv(out_dir / data_file)
    assert got["row_role"].value_counts().to_dict() == EXAMPLE_ROW_ROLES
    # The same rows and values as run_pipeline's own run of this Stage.
    expected = pd.read_csv(pipeline_run / folder / data_file)
    pd.testing.assert_frame_equal(_without_source_columns(got), _without_source_columns(expected))
    if stem == "08_stage4":
        assert got["analysis_audit_status"].value_counts().to_dict() == EXAMPLE_VERDICTS

    verify = _verify_bundle(out_dir)
    assert verify.returncode == 0, verify.stdout + verify.stderr


@pytest.mark.slow
@pytest.mark.parametrize("stem", sorted(STAGES))
def test_stage_notebook_with_explicit_paths_writes_only_there(stem: str, tmp_path: Path, pipeline_run: Path) -> None:
    folder, data_file, upstream = STAGES[stem]
    before = _untracked_and_modified()
    outputs_before = _files_under(NOTEBOOK_OUTPUTS)
    out_dir = tmp_path / "explicit_out"

    result = _papermill(
        f"{stem}.ipynb",
        tmp_path / f"{stem}.run.ipynb",
        INPUT_CSV=str(pipeline_run / upstream),
        OUT_DIR=str(out_dir),
    )
    assert result.returncode == 0, result.stderr[-3000:]

    assert _untracked_and_modified() == before
    assert _files_under(NOTEBOOK_OUTPUTS) == outputs_before
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(["explicit_out", f"{stem}.run.ipynb"])
    got = pd.read_csv(out_dir / data_file)
    expected = pd.read_csv(pipeline_run / folder / data_file)
    pd.testing.assert_frame_equal(_without_source_columns(got), _without_source_columns(expected))
    if stem == "08_stage4":
        assert got["analysis_audit_status"].value_counts().to_dict() == EXAMPLE_VERDICTS


@pytest.mark.slow
def test_getting_started_notebook_runs_and_leaves_the_tree_clean(tmp_path: Path) -> None:
    tracked = {"examples/example_data.xlsx": (REPO_ROOT / "examples" / "example_data.xlsx").read_bytes()}
    before = _untracked_and_modified()

    result = _papermill("getting_started.ipynb", tmp_path / "getting_started.run.ipynb")
    assert result.returncode == 0, result.stderr[-3000:]

    assert _untracked_and_modified() == before
    for rel, content in tracked.items():
        assert (REPO_ROOT / rel).read_bytes() == content, f"{rel} was rewritten"

    out_root = NOTEBOOK_OUTPUTS / "getting_started"
    final = pd.read_csv(out_root / "oa_stage4_outputs" / "data" / "analysis_ready.csv")
    assert final["analysis_audit_status"].value_counts().to_dict() == EXAMPLE_VERDICTS
    verify = _verify_bundle(out_root / "oa_stage4_outputs")
    assert verify.returncode == 0, verify.stdout + verify.stderr


# ---------------------------------------------------------------------------
# The figure notebooks
# ---------------------------------------------------------------------------

# The PNG files the results and plotting notebook saves on the example workbook.
RESULTS_FIGURES = {
    "timeseries_by_cruise.png",
    "season_depth_profiles.png",
    "by_transect_boxplots.png",
    "crossplots.png",
    "station_map.png",
}


def _printed(executed: Path) -> str:
    """Everything the executed notebook printed."""
    cells = json.loads(executed.read_text(encoding="utf-8"))["cells"]
    return "".join(
        "".join(out.get("text", ""))
        for cell in cells
        for out in cell.get("outputs", [])
        if out.get("output_type") == "stream"
    )


@pytest.mark.slow
def test_results_tutorial_runs_on_the_example_workbook(tmp_path: Path) -> None:
    before = _untracked_and_modified()
    figures_before = _files_under(FIGURES_DIR)
    executed = tmp_path / "oa_figures.run.ipynb"

    result = _papermill("oa_figures.ipynb", executed)
    assert result.returncode == 0, result.stderr[-3000:]

    assert _untracked_and_modified() == before
    written = {name for name, mtime in _files_under(FIGURES_DIR).items() if figures_before.get(name) != mtime}
    assert written == RESULTS_FIGURES
    printed = _printed(executed)
    # The 20 Samples of the example workbook; its 4 CRMs and 3 Standards dropped.
    assert "Loaded example_data.xlsx: 20 sample rows (CRM/std dropped)" in printed
    assert "saved notebooks/oa_figures/station_map.png" in printed


def _run_extended_on(csv: Path, tmp_path: Path) -> tuple[str, set[str]]:
    """Run a copy of the extended notebook with INPUT and INPUT_PROFILE set to csv.

    Returns what it printed and the PNG files it wrote to its own OUTDIR.
    """
    nb = json.loads((NOTEBOOKS / "oa_figures_extended.ipynb").read_text(encoding="utf-8"))
    edited = 0
    for cell in nb["cells"]:
        for i, line in enumerate(cell["source"]):
            for name in ("INPUT", "INPUT_PROFILE"):
                if line.startswith(f"{name} = "):
                    cell["source"][i] = f"{name} = Path({str(csv)!r})\n"
                    edited += 1
            if line.startswith('OUTDIR = Path("oa_figures")'):
                cell["source"][i] = f"OUTDIR = Path({str(tmp_path / 'figures')!r})\n"
                edited += 1
    assert edited == 3
    notebook = tmp_path / "oa_figures_extended.ipynb"
    notebook.write_text(json.dumps(nb), encoding="utf-8")

    executed = tmp_path / "oa_figures_extended.run.ipynb"
    result = _papermill(str(notebook), executed)
    assert result.returncode == 0, result.stderr[-3000:]
    return _printed(executed), {p.name for p in (tmp_path / "figures").glob("*.png")}


@pytest.mark.slow
@pytest.mark.parametrize("with_saturation", [True, False])
def test_extended_figures_notebook_runs_on_an_explicit_input(
    with_saturation: bool, tmp_path: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    from roap.pipeline import run_pipeline

    # configs/08_stage4.yaml turns on Stage 4's carbonate calculation, which
    # fills the saturation states; without a config they stay empty.
    run = run_pipeline(
        REPO_ROOT / "examples" / "example_data.xlsx",
        tmp_path_factory.mktemp("run"),
        config_dir=REPO_ROOT / "configs" if with_saturation else None,
        log=lambda _line: None,
    )
    final = pd.read_csv(run["final"])
    assert final["omega_aragonite_calc"].notna().sum() == (20 if with_saturation else 0)

    before = _untracked_and_modified()
    printed, written = _run_extended_on(run["final"], tmp_path)

    assert _untracked_and_modified() == before
    assert "Loaded analysis_ready.csv: 20 sample rows (CRM/std dropped)" in printed
    # The profile section averages replicates by sample tag over every row.
    tags = final["sample_tag"].astype(str).str.replace(r"\(R\)", "", regex=True)
    assert f"Loaded profile input: {tags.nunique()} samples after replicate averaging" in printed
    drawn = {
        "timeseries_by_cruise.png",
        "season_depth_profiles.png",
        "by_transect_boxplots.png",
        "crossplots.png",
        "station_map.png",
        "eastwest_omega_slide.png",
        "eastwest_multipanel.png",
        "seasonal_all_sites.png",
        "depth_season_all_sites.png",
        "vertical_profile.png",
    }
    if with_saturation:
        assert written == drawn | {"omega_temp_model.png"}
        assert "Omega-temperature model: data summary" in printed
    else:
        assert written == drawn
        assert "fewer than 2 rows with both T and Omega; skip" in printed
