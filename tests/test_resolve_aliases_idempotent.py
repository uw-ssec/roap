"""Alias resolution is idempotent (#17, ADR-0007).

A header that reaches its canonical name only through the case-insensitive or
punctuation-ignoring lookup (``SALINITY`` for ``salinity``) sits next to the
canonical column once that column exists. That pair is the canonical column
and the alias it came from, not an ambiguity: resolving again, or a later
Stage resolving the previous Stage's output, gives the same result. Two
different loose headers with no exact canonical column still stop the run.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from roap.common import canonical_colname
from roap.pipeline import run_pipeline
from roap.schema import DEFAULT_CONFIG, resolve_aliases

REPO_ROOT = Path(__file__).resolve().parent.parent
WORKBOOK = REPO_ROOT / "examples" / "example_data.xlsx"

CANDIDATES: dict[str, list[str]] = DEFAULT_CONFIG["canonical_candidates"]
CONFLICT_GROUPS: dict[str, list[list[str]]] = DEFAULT_CONFIG["conflict_check_alias_groups"]


def _twice(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    once, _, _ = resolve_aliases(df, CANDIDATES, CONFLICT_GROUPS)
    twice, _, _ = resolve_aliases(once, CANDIDATES, CONFLICT_GROUPS)
    return once, twice


# =============================================================================
# Examples
# =============================================================================


@pytest.mark.parametrize(
    "header",
    [
        "SALINITY",  # case-insensitive match only; survives header stripping
        "silicate_umolkg ",  # trailing whitespace: punctuation-ignoring match only
    ],
)
def test_resolving_a_loose_header_twice_gives_the_same_frame(header) -> None:
    df = pd.DataFrame({header: [35.0, None, 34.2], "Notes": ["a", "", None]})
    once, twice = _twice(df)
    pd.testing.assert_frame_equal(twice, once)


def test_second_pass_keeps_the_canonical_value_and_fills_its_blanks() -> None:
    """The exact canonical column wins; a loose alias fills only its blanks,
    as when canonical and alias are both present in a first pass."""
    df = pd.DataFrame({"salinity": [35.0, None, None], "SALINITY": [30.0, 34.0, None]})
    out, _, lookup = resolve_aliases(df, CANDIDATES, CONFLICT_GROUPS)
    assert out["salinity"].tolist()[:2] == [35.0, 34.0]
    assert pd.isna(out["salinity"].iloc[2])
    assert out["SALINITY"].tolist()[:2] == [30.0, 34.0]
    assert lookup["salinity"] == "SALINITY;salinity"


@pytest.mark.parametrize(
    "headers",
    [
        ["SALINITY", "SaLiNiTy"],  # both case-insensitive spellings, no exact canonical
        ["silicate umolkg", "Silicate-UMOL-kg"],  # both punctuation-ignoring
    ],
)
def test_two_loose_headers_without_the_canonical_still_stop(headers) -> None:
    df = pd.DataFrame({h: [1.0] for h in headers})
    with pytest.raises(SystemExit):
        resolve_aliases(df, CANDIDATES, CONFLICT_GROUPS)


def test_two_loose_headers_beside_the_canonical_still_stop() -> None:
    df = pd.DataFrame({"salinity": [35.0], "SALINITY": [35.0], "SaLiNiTy": [35.0]})
    with pytest.raises(SystemExit):
        resolve_aliases(df, CANDIDATES, CONFLICT_GROUPS)


# =============================================================================
# Property
# =============================================================================

ALIAS_PAIRS = sorted({(c, a) for c, aliases in CANDIDATES.items() for a in [c, *aliases]})
# Aliases the conflict check compares, as (canonical, group index).
_GROUP_OF = {
    (canonical, alias): (canonical, i)
    for canonical, groups in CONFLICT_GROUPS.items()
    for i, group in enumerate(groups)
    for alias in group
}
# Aliases of a conflict-checked canonical that are outside its group: the
# corrected pH columns, ranked above the raw group members.
_OUTSIDE_GROUP = {
    (canonical, alias)
    for canonical in CONFLICT_GROUPS
    for alias in CANDIDATES[canonical]
    if (canonical, alias) not in _GROUP_OF
}
PAD = st.sampled_from(["", " ", "  ", "\t"])
cells = st.one_of(
    st.none(),
    st.just(float("nan")),
    st.sampled_from(["", " ", "NA", "8.0", "Total", "umol/kg"]),
    st.integers(min_value=-5, max_value=5000),
    st.floats(min_value=-10.0, max_value=5000.0, allow_nan=False),
)


@st.composite
def messy_spelling(draw, name: str) -> str:
    flips = draw(st.lists(st.booleans(), min_size=len(name), max_size=len(name)))
    return draw(PAD) + "".join(c.swapcase() if f else c for c, f in zip(name, flips)) + draw(PAD)


@st.composite
def messy_frames(draw) -> pd.DataFrame:
    """Messy alias headers with distinct alphanumeric keys (two headers with
    one key are a genuine ambiguity) and at most one alias per conflict group
    (disagreeing group members stop the run by design).

    Excluded case: a frame never holds both an alias outside a canonical's
    conflict group (``ph_corrected_from_phstd`` or ``pH_corrected_from_std``
    for ``ph_observed``) and a member of that group (``ph_observed``,
    ``pH_lab``, ``ph_lab``, ``pH``, ``ph``), in any spelling. There the first
    pass fills ``ph_observed`` from the corrected column, and a second pass
    compares that corrected value with the raw group member and stops on a
    conflict. Which value should win there is an open decision (#17), so this
    property covers every other frame.
    """
    n_rows = draw(st.integers(min_value=0, max_value=6))
    headers: list[str] = []
    keys: set[str] = set()
    groups: set[tuple[str, int]] = set()
    outside: set[str] = set()
    for canonical, alias in draw(st.lists(st.sampled_from(ALIAS_PAIRS), max_size=8)):
        key, group = canonical_colname(alias), _GROUP_OF.get((canonical, alias))
        is_outside = (canonical, alias) in _OUTSIDE_GROUP
        if key in keys or (group is not None and group in groups):
            continue
        if (is_outside and any(g[0] == canonical for g in groups)) or (
            group is not None and canonical in outside
        ):
            continue
        keys.add(key)
        if group is not None:
            groups.add(group)
        if is_outside:
            outside.add(canonical)
        headers.append(draw(messy_spelling(alias)))
    data = {h: draw(st.lists(cells, min_size=n_rows, max_size=n_rows)) for h in headers}
    return pd.DataFrame(data, index=pd.RangeIndex(n_rows))


@settings(max_examples=200, deadline=None)
@given(df=messy_frames())
def test_resolve_aliases_is_idempotent(df) -> None:
    once, twice = _twice(df)
    pd.testing.assert_frame_equal(twice, once)


# =============================================================================
# Real run path
# =============================================================================


def test_uppercase_header_runs_through_the_whole_pipeline(tmp_path) -> None:
    """Stage 2 resolves Stage 1B's output, which carries ``salinity`` next to
    the workbook's ``SALINITY``; that pair must not stop the run."""
    df = pd.read_excel(WORKBOOK, sheet_name=0).rename(columns={"salinity": "SALINITY"})
    xlsx = tmp_path / "upper.xlsx"
    with pd.ExcelWriter(xlsx, engine="openpyxl") as writer:
        df.to_excel(writer, sheet_name="oa_data", index=False)

    result = run_pipeline(xlsx, tmp_path / "out", log=lambda _msg: None)

    final = pd.read_csv(result["final"])
    assert len(final) > 0
    assert final["salinity"].notna().all()
    pd.testing.assert_series_equal(final["salinity"], final["SALINITY"], check_names=False)
