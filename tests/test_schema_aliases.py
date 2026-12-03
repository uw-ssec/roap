"""User schema aliases (configs/schema_aliases.yaml, #15).

Covers the loader's checks, alias priority and sparse coalescing, the
stage-dependent conflict groups, Stage QC's raw-only column fallback, and
real pipeline runs on a synthetic workbook whose headers are archive-style
names mapped only through the alias file. Synthetic headers only: a real
archive still needs its own verified headers and units.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pandas as pd
import pytest
import yaml

from roap import qc_ta_ph, stage2
from roap.pipeline import run_pipeline
from roap.schema import (
    DEFAULT_CONFIG,
    check_user_alias_conflicts,
    merge_user_aliases,
    resolve_aliases,
)
from roap.stage_config import load_schema_aliases, load_stage_config

REPO_ROOT = Path(__file__).resolve().parent.parent
WORKBOOK = REPO_ROOT / "examples" / "example_data.xlsx"
CONFIGS = REPO_ROOT / "configs"

# Archive-style header -> the example workbook column it replaces.
ARCHIVE_HEADERS = {
    "Alk_Total": "ta",
    "pH_spec_25C": "pH_lab",
    "T_meas_pH": "temp_lab",
    "Bottle_Tag": "sample_tag",
    "Sal_PSS78": "salinity",
}
ALIASES = {
    "ta_umol_kg": ["Alk_Total"],
    "ph_observed": ["pH_spec_25C"],
    "temperature_measurement_c": ["T_meas_pH"],
    "record_id": ["Bottle_Tag"],
    "salinity": ["Sal_PSS78"],
}
# Added to every CRM TA so Stage QC applies a nonzero correction (between
# TA_NO_ADJUST=2 and TA_REJECT=20 umol/kg).
CRM_TA_OFFSET = 5.0


def _write_aliases(path: Path, aliases, **extra) -> Path:
    doc = {"compatible_pipeline_version": ">=0.2.0", "aliases": aliases, **extra}
    path.write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")
    return path


def _example() -> pd.DataFrame:
    return pd.read_excel(WORKBOOK, sheet_name=0)


def _archive_frame() -> pd.DataFrame:
    df = _example()
    crm = df["sample_tag"].astype(str).str.upper().str.startswith("RM")
    df.loc[crm, "ta"] = df.loc[crm, "ta"] + CRM_TA_OFFSET
    return df.rename(columns={old: new for new, old in ARCHIVE_HEADERS.items()})


def _config_dir(tmp_path: Path, aliases=ALIASES) -> Path:
    cfg = tmp_path / "configs"
    shutil.copytree(CONFIGS, cfg)
    _write_aliases(cfg / "schema_aliases.yaml", aliases)
    return cfg


def _write_workbook(path: Path, sheets: dict) -> Path:
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        for name, frame in sheets.items():
            frame.to_excel(writer, sheet_name=name, index=False)
    return path


def _quiet(_msg: str) -> None:
    pass


# =============================================================================
# Loader
# =============================================================================


def test_loader_reads_aliases_hash_and_version(tmp_path) -> None:
    path = _write_aliases(tmp_path / "a.yaml", ALIASES)
    aliases, source, sha, warnings = load_schema_aliases(path)
    assert aliases == ALIASES
    assert source == str(path.resolve())
    assert len(sha) == 64 and warnings == []


def test_loader_none_means_no_aliases() -> None:
    assert load_schema_aliases(None) == ({}, None, None, [])


def test_shipped_alias_file_loads_empty() -> None:
    aliases, _, _, warnings = load_schema_aliases(CONFIGS / "schema_aliases.yaml")
    assert aliases == {} and warnings == []


@pytest.mark.parametrize(
    "aliases, message",
    [
        ({"not_a_column": ["X"]}, "unknown canonical column 'not_a_column'"),
        ({"salinity": "Sal_PSS78"}, "must be a list"),
        ({"salinity": [""]}, "non-empty strings"),
        ({"salinity": [12]}, "non-empty strings"),
        ({"salinity": ["__"]}, "no letters or digits"),
        # Normalised duplicate of the built-in `sal` of the same canonical.
        ({"salinity": ["Sal"]}, "built-in 'sal' of 'salinity'"),
        # Resolves the built-in pH column pH_lab under the real matcher.
        ({"salinity": ["pH lab"]}, "built-in 'pH_lab' of 'ph_observed'"),
        # A canonical name of another column.
        ({"salinity": ["TA-umol-kg"]}, "built-in 'ta_umol_kg' of 'ta_umol_kg'"),
        ({"salinity": ["Sal_A"], "ta_umol_kg": ["sal a"]}, "user alias 'Sal_A' of 'salinity'"),
        ({"salinity": ["Sal_A", "SAL-A"]}, "user alias 'Sal_A' of 'salinity'"),
        (["salinity"], "'aliases' must be a mapping"),
    ],
)
def test_loader_rejects_bad_aliases(tmp_path, aliases, message) -> None:
    path = _write_aliases(tmp_path / "a.yaml", aliases)
    with pytest.raises(SystemExit) as exc:
        load_schema_aliases(path)
    assert message in str(exc.value)
    assert str(path.resolve()) in str(exc.value)


def test_loader_rejects_unknown_top_level_key(tmp_path) -> None:
    path = _write_aliases(tmp_path / "a.yaml", ALIASES, canonical_candidates={})
    with pytest.raises(SystemExit, match="unknown key"):
        load_schema_aliases(path)


def test_loader_runs_the_version_check(tmp_path) -> None:
    path = tmp_path / "a.yaml"
    path.write_text('compatible_pipeline_version: ">=9999.0"\naliases: {}\n', encoding="utf-8")
    with pytest.raises(SystemExit):
        load_schema_aliases(path)
    path.write_text("aliases: {}\n", encoding="utf-8")
    assert "compatible_pipeline_version" in load_schema_aliases(path)[3][0]


# =============================================================================
# Merge, priority and coalescing
# =============================================================================


def test_user_aliases_follow_the_built_ins() -> None:
    merged = merge_user_aliases(DEFAULT_CONFIG["canonical_candidates"], {"salinity": ["Sal_PSS78"]})
    assert merged["salinity"] == [*DEFAULT_CONFIG["canonical_candidates"]["salinity"], "Sal_PSS78"]
    assert merged["ta_umol_kg"] == DEFAULT_CONFIG["canonical_candidates"]["ta_umol_kg"]


@pytest.mark.parametrize("stage, key", [("stage1a", "canonical_candidates"), ("stage2", "canonical_aliases"),
                                        ("stage3", "canonical_aliases"), ("stage4", "canonical_aliases")])
def test_stage_configs_carry_merged_aliases(tmp_path, stage, key) -> None:
    path = _write_aliases(tmp_path / "a.yaml", ALIASES)
    cfg = load_stage_config(stage, None, path)
    assert cfg.config[key]["salinity"][-1] == "Sal_PSS78"
    assert cfg.schema_aliases == ALIASES
    assert cfg.aliases_provenance()["sha256"] == load_schema_aliases(path)[2]


def test_resolve_aliases_coalesces_sparse_rows_and_keeps_originals() -> None:
    df = pd.DataFrame({"salinity": [35.0, None, None], "Sal_PSS78": [35.0, 34.5, None]})
    candidates = merge_user_aliases({"salinity": ["salinity", "sal"]}, {"salinity": ["Sal_PSS78"]})
    out, audit, lookup = resolve_aliases(df, candidates)
    assert out["salinity"].tolist()[:2] == [35.0, 34.5] and pd.isna(out["salinity"].iloc[2])
    assert out["Sal_PSS78"].equals(df["Sal_PSS78"])
    assert lookup["salinity"] == "Sal_PSS78;salinity"
    assert audit.loc[0, "action"] == "coalesced"


# =============================================================================
# Conflict groups
# =============================================================================

TA_ALIAS = {"ta_umol_kg": ["Alk_Total"]}


def test_archive_salinity_conflict_stops_before_stage1a() -> None:
    df = pd.DataFrame({"salinity": [35.0, 35.0], "archive_salinity": [35.0, 36.0]})
    with pytest.raises(SystemExit, match="'archive_salinity' and 'salinity'|'salinity' and 'archive_salinity'"):
        check_user_alias_conflicts(df, {"salinity": ["archive_salinity"]}, after_stage1a=False)
    with pytest.raises(SystemExit):
        check_user_alias_conflicts(df, {"salinity": ["archive_salinity"]}, after_stage1a=True)


def test_corrected_ta_is_never_compared_with_archive_ta() -> None:
    df = pd.DataFrame({"Alk_Total": [2300.0], "ta": [2300.0], "ta_corrected_umolkg": [2301.0]})
    check_user_alias_conflicts(df, TA_ALIAS, after_stage1a=False)


def test_raw_ta_conflict_stops_before_and_after_stage1a() -> None:
    # Before Stage 1A: raw input only. After: ta_umol_kg may hold the
    # corrected 2301, which is left out, but raw `ta` is still compared.
    raw = pd.DataFrame({"Alk_Total": [2300.0], "ta": [2299.0]})
    with pytest.raises(SystemExit, match="'Alk_Total' and 'ta'"):
        check_user_alias_conflicts(raw, TA_ALIAS, after_stage1a=False)
    staged = raw.assign(ta_umol_kg=2301.0)
    with pytest.raises(SystemExit, match="'Alk_Total' and 'ta'"):
        check_user_alias_conflicts(staged, TA_ALIAS, after_stage1a=True)


def test_corrected_canonical_is_left_out_after_stage1a_whatever_the_spelling() -> None:
    # Built-in `ta_umolkg` normalises to the canonical `ta_umol_kg` column;
    # it must not bring the corrected canonical back into the check.
    df = pd.DataFrame({"Alk_Total": [2300.0], "ta_umol_kg": [2301.0]})
    check_user_alias_conflicts(df, TA_ALIAS, after_stage1a=True)
    # Before Stage 1A the canonical column is raw input and is compared.
    with pytest.raises(SystemExit):
        check_user_alias_conflicts(df, TA_ALIAS, after_stage1a=False)


def test_separate_raw_spelling_is_still_compared_after_stage1a() -> None:
    df = pd.DataFrame({"Alk_Total": [2300.0], "ta_umol_kg": [2301.0], "ta_umolkg": [2299.0]})
    with pytest.raises(SystemExit, match="'Alk_Total' and 'ta_umolkg'"):
        check_user_alias_conflicts(df, TA_ALIAS, after_stage1a=True)


def test_documented_limitation_corrected_canonical_alone_is_unchecked() -> None:
    """Known gap (configs/schema_aliases.yaml): with no preserved raw column, a
    may-be-corrected canonical that disagrees with an archive alias is not
    detected after Stage 1A. This is not full conflict detection."""
    df = pd.DataFrame({"Alk_Total": [2300.0], "ta_umol_kg": [2400.0]})
    check_user_alias_conflicts(df, TA_ALIAS, after_stage1a=True)


def test_stage2_without_alias_file_still_only_warns() -> None:
    df = pd.DataFrame({"salinity": [35.0], "sal": [36.0]})
    notes: list = []
    stage2.materialize_canonical_aliases(df, {"salinity": ["salinity", "sal"]}, notes)
    assert any("conflicting" in note for note in notes)


# =============================================================================
# Stage QC column fallback
# =============================================================================


def test_qc_configured_column_wins() -> None:
    df = pd.DataFrame({"ta": [1.0], "TA_other": [2.0]})
    assert qc_ta_ph.resolve_qc_column(df, "TA_COL", "TA_other") == "TA_other"


def test_qc_falls_back_to_the_single_raw_synonym_issue_112() -> None:
    df = pd.DataFrame({"pH_lab": [8.0]})
    assert qc_ta_ph.resolve_qc_column(df, "PH_COL", "ph_observed") == "pH_lab"


def test_qc_falls_back_to_a_user_alias() -> None:
    df = pd.DataFrame({"Alk_Total": [2300.0]})
    assert qc_ta_ph.resolve_qc_column(df, "TA_COL", "ta", TA_ALIAS) == "Alk_Total"


def test_qc_never_substitutes_corrected_values() -> None:
    df = pd.DataFrame({"ta_corrected_umolkg": [2300.0], "ph_corrected_from_phstd": [8.0]})
    with pytest.raises(SystemExit, match="none of its raw synonyms"):
        qc_ta_ph.resolve_qc_column(df, "TA_COL", "ta")
    with pytest.raises(SystemExit, match="none of its raw synonyms"):
        qc_ta_ph.resolve_qc_column(df, "PH_COL", "pH_lab")


def test_qc_stops_on_several_raw_synonyms() -> None:
    df = pd.DataFrame({"pH_lab": [8.0], "ph_observed": [8.1]})
    with pytest.raises(SystemExit, match="several raw synonyms"):
        qc_ta_ph.resolve_qc_column(df, "PH_COL", "pH")


def test_qc_name_outside_any_group_fails_as_before() -> None:
    df = pd.DataFrame({"pH_lab": [8.0]})
    with pytest.raises(SystemExit):
        qc_ta_ph.resolve_qc_column(df, "PH_COL", "my_ph")


def test_qc_run_resolves_each_sheet_and_records_it(tmp_path) -> None:
    """Direct Stage QC use, as notebook 02 does, with no orchestrator."""
    plain = _example()
    archive = _archive_frame()
    aliases = _write_aliases(tmp_path / "schema_aliases.yaml", ALIASES)
    cfg = load_stage_config("qc", CONFIGS / "02_ta_ph_qc.yaml", aliases)
    cfg.load_crm_values(CONFIGS / "crm_certified_values.yaml")
    result = qc_ta_ph.run({"plain": plain, "archive": archive}, cfg, source="two_sheets.xlsx")

    resolved = result.manifest["resolved_columns"]
    assert resolved["plain"] == {
        "SAMPLE_TAG_COL": "sample_tag", "TA_COL": "ta", "PH_COL": "pH_lab", "PH_TEMP_COL": "temp_lab",
    }
    assert resolved["archive"] == {
        "SAMPLE_TAG_COL": "Bottle_Tag", "TA_COL": "Alk_Total", "PH_COL": "pH_spec_25C", "PH_TEMP_COL": "T_meas_pH",
    }
    assert result.manifest["schema_aliases"]["aliases"] == ALIASES
    summaries = result.manifest["sheet_summaries"]
    assert summaries["archive"]["row_role_counts"] == summaries["plain"]["row_role_counts"]
    for sheet in ("plain", "archive"):
        derived = result.tables[f"sheet_{sheet}/data/derived.csv"]
        assert set(derived["row_role"]) >= {"CRM", "STANDARD", "SAMPLE"}
    archive_ta = result.tables["sheet_archive/data/derived.csv"]
    samples = archive_ta["row_role"].eq("SAMPLE") & archive_ta["Alk_Total"].notna()
    shift = (archive_ta.loc[samples, "ta_corrected_umolkg"] - archive_ta.loc[samples, "Alk_Total"]).dropna()
    assert not shift.empty and (shift.abs() > 1).all()


# =============================================================================
# Whole pipeline
# =============================================================================


@pytest.fixture(scope="module")
def archive_run(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("archive_run")
    xlsx = _write_workbook(tmp / "archive.xlsx", {"oa_data": _archive_frame()})
    cfg_dir = _config_dir(tmp)
    out = tmp / "out"
    result = run_pipeline(xlsx, out, cfg_dir, log=_quiet)
    return {"xlsx": xlsx, "cfg": cfg_dir, "out": out, "result": result}


def test_archive_headers_run_through_the_whole_pipeline(archive_run) -> None:
    assert archive_run["result"]["final"] is not None
    final = pd.read_csv(archive_run["result"]["final"])
    assert len(final) > 0 and final["salinity"].notna().all()


def test_stage1a_ta_is_the_corrected_value(archive_run) -> None:
    staged = pd.read_csv(archive_run["out"] / "oa_stage1a_outputs" / "data" / "staged.csv")
    samples = staged["row_role"].eq("SAMPLE") & staged["ta_corrected_umolkg"].notna()
    assert samples.any()
    pd.testing.assert_series_equal(
        staged.loc[samples, "ta_umol_kg"], staged.loc[samples, "ta_corrected_umolkg"], check_names=False
    )
    assert (staged.loc[samples, "ta_umol_kg"] - staged.loc[samples, "Alk_Total"]).abs().gt(1).all()
    assert "Alk_Total" in staged.columns  # original column kept


def test_every_stage_records_the_alias_file(archive_run) -> None:
    for folder in ("oa_prelim_data__qc_outputs", "oa_stage1a_outputs", "oa_stage2_outputs",
                   "oa_stage3_outputs", "oa_stage4_outputs"):
        manifest = json.loads((archive_run["out"] / folder / "logs" / "manifest.json").read_text())
        provenance = manifest["schema_aliases"]
        assert provenance["aliases"] == ALIASES
        assert provenance["source"] == str((archive_run["cfg"] / "schema_aliases.yaml").resolve())
        assert len(provenance["sha256"]) == 64


def test_resume_from_stage2_passes(archive_run) -> None:
    result = run_pipeline(archive_run["xlsx"], archive_run["out"], archive_run["cfg"], start_from="06", log=_quiet)
    assert result["final"] is not None


def _resume_with(archive_run, tmp_path, edit) -> None:
    out = tmp_path / "out"
    shutil.copytree(archive_run["out"], out)
    samples = out / "oa_stage1b_outputs" / "data" / "analysis_ready_samples.csv"
    df = pd.read_csv(samples)
    edit(df)
    df.to_csv(samples, index=False)
    run_pipeline(archive_run["xlsx"], out, archive_run["cfg"], start_from="06", log=_quiet)


def test_resume_stops_on_archive_salinity_conflict(archive_run, tmp_path) -> None:
    def edit(df):
        df["salinity"] = df["Sal_PSS78"] + 1.0

    with pytest.raises(SystemExit, match="'salinity'"):
        _resume_with(archive_run, tmp_path, edit)


def test_resume_stops_on_raw_ta_conflict(archive_run, tmp_path) -> None:
    def edit(df):
        df["ta"] = df["Alk_Total"] - 1.0

    with pytest.raises(SystemExit, match="'Alk_Total' and 'ta'"):
        _resume_with(archive_run, tmp_path, edit)


def test_stage1a_stops_on_archive_salinity_conflict(tmp_path) -> None:
    frame = _archive_frame()
    frame["salinity"] = frame["Sal_PSS78"] + 1.0
    xlsx = _write_workbook(tmp_path / "conflict.xlsx", {"oa_data": frame})
    with pytest.raises(SystemExit, match="'Sal_PSS78' and 'salinity'"):
        run_pipeline(xlsx, tmp_path / "out", _config_dir(tmp_path), log=_quiet)


def test_stage1a_stops_on_raw_ta_conflict(tmp_path) -> None:
    frame = _archive_frame()
    frame["ta"] = frame["Alk_Total"] - 1.0
    xlsx = _write_workbook(tmp_path / "conflict.xlsx", {"oa_data": frame})
    with pytest.raises(SystemExit, match="'Alk_Total' and 'ta'"):
        run_pipeline(xlsx, tmp_path / "out", _config_dir(tmp_path), log=_quiet)


# =============================================================================
# Scale and unit metadata: equivalent spellings agree, different values stop
# =============================================================================

# (canonical, example column it replaces, archive header, archive value
# equivalent to Stage 1A's normalised form, genuinely different value)
METADATA_CASES = {
    "ph_scale": ("ph_scale_observed", "ph_scale_observed", "ArchiveScale", "Total", "Free"),
    "ta_units": ("ta_units", "ta_units", "ArchiveUnit", "umol/kg", "mmol/kg"),
}


def _metadata_frame(case: str) -> pd.DataFrame:
    _canonical, column, header, value, _other = METADATA_CASES[case]
    frame = _archive_frame().drop(columns=[column])
    frame[header] = value
    return frame


def _metadata_aliases(case: str) -> dict:
    canonical, _column, header, _value, _other = METADATA_CASES[case]
    return {**ALIASES, canonical: [header]}


@pytest.fixture(scope="module", params=sorted(METADATA_CASES))
def metadata_run(request, tmp_path_factory):
    case = request.param
    tmp = tmp_path_factory.mktemp(f"metadata_{case}")
    xlsx = _write_workbook(tmp / "archive.xlsx", {"oa_data": _metadata_frame(case)})
    cfg_dir = _config_dir(tmp, _metadata_aliases(case))
    out = tmp / "out"
    result = run_pipeline(xlsx, out, cfg_dir, log=_quiet)
    return {"case": case, "xlsx": xlsx, "cfg": cfg_dir, "out": out, "result": result}


def test_equivalent_metadata_spelling_passes_the_whole_run(metadata_run) -> None:
    """Stage 1A normalises the canonical; the preserved archive spelling agrees."""
    canonical, _column, header, value, _other = METADATA_CASES[metadata_run["case"]]
    assert metadata_run["result"]["final"] is not None
    samples = pd.read_csv(metadata_run["out"] / "oa_stage1b_outputs" / "data" / "analysis_ready_samples.csv")
    assert (samples[header] == value).all()
    assert (samples[canonical] != value).all()  # normalised spelling differs


def test_equivalent_metadata_spelling_passes_on_resume(metadata_run) -> None:
    result = run_pipeline(
        metadata_run["xlsx"], metadata_run["out"], metadata_run["cfg"], start_from="06", log=_quiet
    )
    assert result["final"] is not None


def test_different_metadata_stops_on_resume(metadata_run, tmp_path) -> None:
    canonical, _column, header, _value, other = METADATA_CASES[metadata_run["case"]]
    out = tmp_path / "out"
    shutil.copytree(metadata_run["out"], out)
    samples = out / "oa_stage1b_outputs" / "data" / "analysis_ready_samples.csv"
    df = pd.read_csv(samples)
    df[header] = other
    df.to_csv(samples, index=False)
    with pytest.raises(SystemExit, match=f"'{header}' and '{canonical}'"):
        run_pipeline(metadata_run["xlsx"], out, metadata_run["cfg"], start_from="06", log=_quiet)


@pytest.mark.parametrize("case", sorted(METADATA_CASES))
def test_different_metadata_stops_at_stage1a(case, tmp_path) -> None:
    canonical, column, header, _value, other = METADATA_CASES[case]
    frame = _archive_frame()  # keeps the example's own canonical column
    frame[header] = other
    assert (frame[column].astype(str).str.strip() != other).all()
    xlsx = _write_workbook(tmp_path / "conflict.xlsx", {"oa_data": frame})
    with pytest.raises(SystemExit, match=f"'{header}' and '{canonical}'"):
        run_pipeline(xlsx, tmp_path / "out", _config_dir(tmp_path, _metadata_aliases(case)), log=_quiet)


@pytest.mark.parametrize("case", sorted(METADATA_CASES))
def test_equivalent_metadata_spelling_agrees_before_and_after_stage1a(case) -> None:
    canonical, _column, header, value, other = METADATA_CASES[case]
    normalised = {"ph_scale": "total", "ta_units": "umol kg-1"}[case]
    df = pd.DataFrame({header: [value, value], canonical: [normalised, value]})
    for after in (False, True):
        check_user_alias_conflicts(df, {canonical: [header]}, after_stage1a=after)
    df[header] = [value, other]
    for after in (False, True):
        with pytest.raises(SystemExit, match=f"'{header}' and '{canonical}'"):
            check_user_alias_conflicts(df, {canonical: [header]}, after_stage1a=after)


# =============================================================================
# Stage bundles record the alias file (notebooks run by hand)
# =============================================================================


def _verify_bundle(out_dir: Path) -> dict:
    import subprocess

    proc = subprocess.run(
        ["roap", "verify-bundle", str(out_dir), "--json"], capture_output=True, text=True, encoding="utf-8"
    )
    report = json.loads(proc.stdout)
    return {
        "returncode": proc.returncode,
        "aliases": [c["status"] for c in report["checks"] if Path(c["path"]).name == "schema_aliases.yaml"],
    }


def _stage_inputs(out: Path) -> dict:
    derived = sorted((out / "oa_prelim_data__qc_outputs").glob("**/data/derived.csv"))
    assert len(derived) == 1
    return {
        "stage1a": derived[0],
        "stage2": out / "oa_stage1b_outputs" / "data" / "analysis_ready_samples.csv",
        "stage3": out / "oa_stage2_outputs" / "data" / "enhanced.csv",
        "stage4": out / "oa_stage3_outputs" / "data" / "enhanced.csv",
    }


@pytest.mark.parametrize("stage", ["qc", "stage1a", "stage2", "stage3", "stage4"])
def test_stage_bundle_verifies_the_alias_file(archive_run, stage, tmp_path) -> None:
    """Changed or missing alias files fail verify-bundle for every consuming stage."""
    from roap import stage1a, stage3, stage4
    from roap.stage_result import write_stage_result

    aliases = _write_aliases(tmp_path / "schema_aliases.yaml", ALIASES)
    config = {"qc": CONFIGS / "02_ta_ph_qc.yaml", "stage3": CONFIGS / "07_stage3.yaml",
              "stage4": CONFIGS / "08_stage4.yaml"}.get(stage)
    cfg = load_stage_config(stage, config, aliases)
    if stage == "qc":
        cfg.load_crm_values(CONFIGS / "crm_certified_values.yaml")
        source = _write_workbook(tmp_path / "archive.xlsx", {"oa_data": _archive_frame()})
        result = qc_ta_ph.run({"oa_data": _archive_frame()}, cfg, source=str(source))
    else:
        source = _stage_inputs(archive_run["out"])[stage]
        runner = {"stage1a": stage1a.run, "stage2": stage2.run, "stage3": stage3.run, "stage4": stage4.run}[stage]
        result = runner(pd.read_csv(source), cfg, source=str(source))
    assert str(aliases.resolve()) in [str(Path(p).resolve()) for p in result.config_files if p]

    out_dir = tmp_path / "out"
    write_stage_result(result, out_dir, parquet=False, bundle=True)
    ok = _verify_bundle(out_dir)
    assert ok == {"returncode": 0, "aliases": ["ok"]}

    aliases.write_text(aliases.read_text(encoding="utf-8") + "# edited\n", encoding="utf-8")
    assert _verify_bundle(out_dir) == {"returncode": 1, "aliases": ["mismatch"]}
    aliases.unlink()
    assert _verify_bundle(out_dir) == {"returncode": 1, "aliases": ["missing"]}
