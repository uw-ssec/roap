"""Property-based tests for the schema and normalisation layer (ADR-0007, #17).

User workbooks arrive with odd header case and whitespace, mixed dtypes, blank
cells and several spellings of the same column. These tests let hypothesis
generate such input and check properties that must hold for all of it:

1. Alias resolution never drops, renames or changes an original column.
2. The unit and pH scale normalisers are idempotent, as is Stage 1B's QC
   status normalisation.
3. Applying the canonical schema leaves columns it does not target untouched.
4. Row roles (ADR-0006) depend only on the Tag prefix.

Synthetic data only. No file system or network access.
"""

from __future__ import annotations

import math
from copy import deepcopy

import pandas as pd
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from roap.common import canonical_colname
from roap.row_roles import RowRole, assign_row_roles
from roap.schema import (
    DEFAULT_CONFIG,
    apply_canonical_schema,
    normalize_carbonate_unit,
    normalize_ph_scale,
    normalize_ta_units,
    resolve_aliases,
)
from roap.stage1b import STAGE1B_DEFAULTS, add_status_normalizations

# pandas makes per-example timing noisy, so no deadline. Function-scoped
# fixtures are not used inside @given tests.
PROPERTY_SETTINGS = settings(
    max_examples=150,
    deadline=None,
)

CANDIDATES: dict[str, list[str]] = DEFAULT_CONFIG["canonical_candidates"]
CONFLICT_GROUPS: dict[str, list[list[str]]] = DEFAULT_CONFIG["conflict_check_alias_groups"]

# Every alias spelling with its canonical column, canonical names included.
ALIAS_PAIRS: list[tuple[str, str]] = sorted(
    {(canonical, alias) for canonical, aliases in CANDIDATES.items() for alias in [canonical, *aliases]}
)
# Alias resolution matches exact, then case-insensitive, then on the
# alphanumeric key, so a header is targeted exactly when its key is one of these.
TARGETED_KEYS = frozenset(canonical_colname(alias) for _, alias in ALIAS_PAIRS)


def _written_by_schema() -> frozenset[str]:
    """Every column name apply_canonical_schema may add or overwrite."""
    empty, _, _ = apply_canonical_schema(pd.DataFrame(index=range(1)), deepcopy(DEFAULT_CONFIG))
    return frozenset(empty.columns)


WRITTEN_BY_SCHEMA = _written_by_schema()
WRITTEN_KEYS = frozenset(canonical_colname(c) for c in WRITTEN_BY_SCHEMA)

# Group index of each alias that the conflict check compares, per canonical.
_CONFLICT_MEMBER = {
    (canonical, alias): (canonical, i)
    for canonical, groups in CONFLICT_GROUPS.items()
    for i, group in enumerate(groups)
    for alias in group
}


# =============================================================================
# Strategies
# =============================================================================

PAD = st.sampled_from(["", " ", "  ", "\t", " \t"])

cell_values = st.one_of(
    st.none(),
    st.just(float("nan")),
    st.just(pd.NA),
    st.sampled_from(["", " ", "  ", "NA", "n/a", "-999", "8.0", "8.00", "Total", "umol/kg"]),
    st.integers(min_value=-5, max_value=5000),
    st.floats(min_value=-10.0, max_value=5000.0, allow_nan=False),
    st.text(alphabet="abcXYZ019 _-./", max_size=8),
    st.booleans(),
)


@st.composite
def messy_spelling(draw, name: str) -> str:
    """``name`` with random per-character case and surrounding whitespace."""
    flips = draw(st.lists(st.booleans(), min_size=len(name), max_size=len(name)))
    cased = "".join(ch.swapcase() if flip else ch for ch, flip in zip(name, flips))
    return draw(PAD) + cased + draw(PAD)


@st.composite
def alias_headers(draw) -> list[tuple[str, str]]:
    """(canonical, header) pairs: messy spellings of known aliases.

    Several spellings of one canonical are allowed (duplicate-looking aliases).
    Headers have distinct alphanumeric keys, because two headers that collapse
    to one key are rejected as ambiguous before any property applies. At most
    one alias per conflict group is kept, because aliases in one group that
    disagree stop the run by design.
    """
    picks = draw(st.lists(st.sampled_from(ALIAS_PAIRS), max_size=8))
    out: list[tuple[str, str]] = []
    seen_keys: set[str] = set()
    seen_groups: set[tuple[str, int]] = set()
    for canonical, alias in picks:
        key = canonical_colname(alias)
        group = _CONFLICT_MEMBER.get((canonical, alias))
        if key in seen_keys or (group is not None and group in seen_groups):
            continue
        seen_keys.add(key)
        if group is not None:
            seen_groups.add(group)
        out.append((canonical, draw(messy_spelling(alias))))
    return out


extra_header = st.text(
    alphabet="abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 _-#()",
    min_size=1,
    max_size=14,
).filter(
    lambda h: canonical_colname(h) not in TARGETED_KEYS
    and canonical_colname(h) not in WRITTEN_KEYS
    and h not in WRITTEN_BY_SCHEMA
)


@st.composite
def column_values(draw, n_rows: int) -> list:
    """One column of cells, either mixed types or one numeric/text kind."""
    kind = draw(st.sampled_from(["mixed", "float", "int", "text"]))
    if kind == "float":
        elem = st.one_of(st.floats(min_value=-10.0, max_value=5000.0), st.just(float("nan")))
    elif kind == "int":
        elem = st.integers(min_value=-5, max_value=5000)
    elif kind == "text":
        elem = st.one_of(st.text(alphabet="abcXYZ019 _-.", max_size=8), st.none())
    else:
        elem = cell_values
    return draw(st.lists(elem, min_size=n_rows, max_size=n_rows))


@st.composite
def messy_frames(draw, with_extras: bool = True) -> tuple[pd.DataFrame, list[str]]:
    """A user-like frame of messy alias headers plus untargeted extra columns.

    Returns the frame and its extra (untargeted) column names.
    """
    n_rows = draw(st.integers(min_value=0, max_value=6))
    headers = [h for _, h in draw(alias_headers())]
    extras: list[str] = []
    if with_extras:
        used = {canonical_colname(h) for h in headers}
        for h in draw(st.lists(extra_header, max_size=4, unique_by=canonical_colname)):
            if canonical_colname(h) not in used:
                used.add(canonical_colname(h))
                extras.append(h)
    data = {h: draw(column_values(n_rows)) for h in [*headers, *extras]}
    df = pd.DataFrame(data, index=pd.RangeIndex(n_rows))
    # A shuffled column order, as a workbook may have.
    order = draw(st.permutations(list(df.columns)))
    return df[list(order)], extras


# =============================================================================
# 1. Alias resolution keeps every original column (resolve_aliases)
# =============================================================================


@PROPERTY_SETTINGS
@given(frame=messy_frames())
def test_resolve_aliases_never_drops_or_changes_original_columns(frame) -> None:
    df, _ = frame
    before = df.copy()

    out, audit, _ = resolve_aliases(df, CANDIDATES, CONFLICT_GROUPS)

    pd.testing.assert_frame_equal(df, before)  # input not mutated
    assert list(out.columns[: len(df.columns)]) == list(df.columns)
    for col in df.columns:
        if col in CANDIDATES:
            continue  # a canonical name is refilled in place by design
        pd.testing.assert_series_equal(out[col], df[col])
    assert set(CANDIDATES) <= set(out.columns)
    assert list(audit["canonical_column"]) == list(CANDIDATES)


# =============================================================================
# 2. Unit and scale normalisation is stable
# =============================================================================

UNIT_PARTS = st.tuples(
    PAD,
    st.sampled_from(["umol", "UMOL", "µmol", "μmol", "Μmol", "micromol", "micro mol", "mmol", "mol"]),
    st.sampled_from(["", " ", "/", "_", ".", " / "]),
    st.sampled_from(["kg", "KG", "kg-1", "kg−1", "kg–1", "kg⁻¹", "kg^-1", "kgSW", "kg-SW", "kg seawater", "L", "l-1"]),
    PAD,
).map("".join)

unit_values = st.one_of(
    UNIT_PARTS,
    st.none(),
    st.just(float("nan")),
    st.just(pd.NA),
    st.sampled_from(["", " ", "umol kg-1"]),
    st.floats(allow_nan=False, allow_infinity=False),
    st.integers(),
    st.text(max_size=12),
)

PH_SCALE_PARTS = st.tuples(
    PAD,
    st.sampled_from(["", "pH", "ph", "pH_", "PH "]),
    st.sampled_from(["total", "Total", "TOT", "free", "Free", "seawater", "SWS", "nbs", "NBS", "t", "f", "x"]),
    st.sampled_from(["", " scale", "Scale", " "]),
    PAD,
).map("".join)

ph_scale_values = st.one_of(
    PH_SCALE_PARTS,
    st.none(),
    st.just(float("nan")),
    st.just(pd.NA),
    st.sampled_from(["", " "]),
    st.floats(allow_nan=False, allow_infinity=False),
    st.text(max_size=12),
)

NORMALIZERS = [
    pytest.param(normalize_ta_units, unit_values, id="normalize_ta_units"),
    pytest.param(normalize_carbonate_unit, unit_values, id="normalize_carbonate_unit"),
    pytest.param(normalize_ph_scale, ph_scale_values, id="normalize_ph_scale"),
]


def _same_cell(a, b) -> bool:
    if pd.isna(a) or pd.isna(b):
        return bool(pd.isna(a) and pd.isna(b))
    return a == b and type(a) is type(b)


@pytest.mark.parametrize(("normalizer", "values"), NORMALIZERS)
@PROPERTY_SETTINGS
@given(data=st.data())
def test_normalizers_are_idempotent(normalizer, values, data) -> None:
    value = data.draw(values)
    once = normalizer(value)
    twice = normalizer(once)
    assert _same_cell(once, twice), (value, once, twice)


@pytest.mark.parametrize(("normalizer", "values"), NORMALIZERS)
@PROPERTY_SETTINGS
@given(data=st.data())
def test_normalized_column_is_a_fixed_point(normalizer, values, data) -> None:
    """Mapping a normaliser over an already normalised column changes nothing,
    as Stage 1A and Stage 1B do when they map a column."""
    column = pd.Series(data.draw(st.lists(values, max_size=8)), dtype="object")
    once = column.map(normalizer).astype("string")
    twice = once.map(normalizer).astype("string")
    pd.testing.assert_series_equal(once, twice)


def test_canonical_unit_spelling_is_its_own_normal_form() -> None:
    assert normalize_ta_units("umol kg-1") == "umol kg-1"
    assert normalize_carbonate_unit("umol kg-1") == "umol kg-1"
    for scale in ["total", "free", "seawater", "nbs"]:
        assert normalize_ph_scale(scale) == scale


status_cells = st.one_of(
    st.none(),
    st.just(float("nan")),
    st.sampled_from(["", " ", "ok", " OK ", "Pass", "fail", "QC passed", "flag 3"]),
    st.integers(min_value=0, max_value=9),
)


@st.composite
def status_frames(draw) -> pd.DataFrame:
    n_rows = draw(st.integers(min_value=0, max_value=6))
    data = {}
    for candidates in STAGE1B_DEFAULTS["status_candidates"].values():
        alias = draw(st.one_of(st.none(), st.sampled_from(candidates)))
        if alias is not None:
            data[draw(messy_spelling(alias)).strip()] = draw(
                st.lists(status_cells, min_size=n_rows, max_size=n_rows)
            )
    return pd.DataFrame(data, index=pd.RangeIndex(n_rows))


@PROPERTY_SETTINGS
@given(df=status_frames())
def test_stage1b_status_normalization_is_idempotent(df) -> None:
    config = deepcopy(STAGE1B_DEFAULTS)
    once = df.copy()
    add_status_normalizations(once, config)
    twice = once.copy()
    add_status_normalizations(twice, config)
    pd.testing.assert_frame_equal(once, twice)


# =============================================================================
# 3. Schema application preserves untargeted columns (apply_canonical_schema)
# =============================================================================


@PROPERTY_SETTINGS
@given(frame=messy_frames())
def test_apply_canonical_schema_preserves_untargeted_columns(frame) -> None:
    df, extras = frame
    before = df.copy()

    out, _, _ = apply_canonical_schema(df, deepcopy(DEFAULT_CONFIG))

    pd.testing.assert_frame_equal(df, before)  # input not mutated
    for col in extras:
        assert list(out.columns).count(col) == 1
        pd.testing.assert_series_equal(out[col], before[col])
    # Every original column survives, untargeted or not.
    assert set(df.columns) <= set(out.columns)


# =============================================================================
# 4. Row roles depend only on the Tag (assign_row_roles, ADR-0006)
# =============================================================================

PREFIX_TEXT = st.text(alphabet="abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-", min_size=1, max_size=5)


@st.composite
def prefix_configs(draw) -> dict | None:
    """None (defaults) or a valid {"CRM": ..., "STANDARD": ...} mapping.

    Overlapping prefixes are invalid config, so the Standard prefix is built
    to differ from the CRM prefix in its first character.
    """
    if draw(st.booleans()):
        return None
    crm = draw(PREFIX_TEXT)
    first = draw(st.sampled_from([c for c in "abcdefghijklmnopqrstuvwxyz0123456789" if c != crm[0].lower()]))
    std = draw(messy_spelling(first)).strip() + draw(PREFIX_TEXT)
    return {
        draw(st.sampled_from(["CRM", "crm", " Crm "])): draw(messy_spelling(crm)),
        draw(st.sampled_from(["STANDARD", "standard"])): draw(messy_spelling(std)),
    }


def _effective(prefixes: dict | None) -> dict[RowRole, str]:
    if prefixes is None:
        return {RowRole.CRM: "RM", RowRole.STANDARD: "TRIS"}
    out = {}
    for key, value in prefixes.items():
        out[RowRole(key.strip().upper())] = value.strip()
    return out


tag_cells = st.one_of(
    st.none(),
    st.just(float("nan")),
    st.just(pd.NA),
    st.sampled_from(["", " ", "RM213_1", "rm213_2", " TRIS_A ", "tris-b", "S_RM_01", "Batch213_1", "BLANK"]),
    st.text(alphabet="abcRMTISrmtis0123456789_- ", max_size=10),
    st.integers(min_value=0, max_value=999),
    st.floats(allow_nan=False, allow_infinity=False),
)

sample_type_cells = st.one_of(
    st.none(), st.sampled_from(["", "crm", "CRM", "sample", "std", "tris", "Sample"]), st.integers(0, 3)
)


@st.composite
def tag_frames(draw):
    prefixes = draw(prefix_configs())
    eff = _effective(prefixes)
    n_rows = draw(st.integers(min_value=0, max_value=10))
    # Mix free tags with tags built from a configured prefix.
    tags = []
    for _ in range(n_rows):
        how = draw(st.sampled_from(["free", "crm", "std"]))
        if how == "free":
            tags.append(draw(tag_cells))
        else:
            role = RowRole.CRM if how == "crm" else RowRole.STANDARD
            suffix = draw(st.text(alphabet="abc0123456789_- ", max_size=6))
            tags.append(draw(PAD) + draw(messy_spelling(eff[role])).strip() + suffix + draw(PAD))
    # A default index, or a shuffled, offset one as after filtering rows.
    order = draw(st.permutations(range(n_rows)))
    offset = draw(st.integers(min_value=-1000, max_value=1000))
    index = draw(st.sampled_from([pd.RangeIndex(n_rows), pd.Index([offset + 3 * i for i in order])]))
    df = pd.DataFrame({"sample_tag": pd.Series(tags, dtype="object").to_numpy()}, index=index)
    return df, prefixes, eff


def _expected_role(tag, eff: dict[RowRole, str]) -> str:
    """The rule assign_row_roles documents: case-insensitive prefix match on the
    stripped tag; missing or blank tags are Samples."""
    if tag is None or (isinstance(tag, float) and math.isnan(tag)) or tag is pd.NA:
        return RowRole.SAMPLE.value
    text = str(tag).strip().upper()
    for role in (RowRole.CRM, RowRole.STANDARD):
        if text.startswith(eff[role].upper()):
            return role.value
    return RowRole.SAMPLE.value


@PROPERTY_SETTINGS
@given(frame=tag_frames())
def test_every_row_gets_exactly_one_documented_role(frame) -> None:
    df, prefixes, eff = frame

    roles = assign_row_roles(df, prefixes)

    assert roles.index.equals(df.index)
    assert not roles.isna().any()
    assert set(roles) <= {r.value for r in RowRole}
    expected = [_expected_role(t, eff) for t in df["sample_tag"]]
    assert list(roles) == expected


@PROPERTY_SETTINGS
@given(frame=tag_frames(), data=st.data())
def test_role_depends_only_on_the_tag(frame, data) -> None:
    df, prefixes, _ = frame
    baseline = assign_row_roles(df, prefixes)

    n = len(df)
    with_type = df.assign(
        sample_type=data.draw(st.lists(sample_type_cells, min_size=n, max_size=n))
    )
    changed_type = with_type.assign(
        sample_type=data.draw(st.lists(sample_type_cells, min_size=n, max_size=n))
    )
    noise = df.assign(
        crm_or_sample=data.draw(st.lists(sample_type_cells, min_size=n, max_size=n)),
        flag_is_crm=data.draw(st.lists(st.booleans(), min_size=n, max_size=n)),
    )

    for variant in (with_type, changed_type, noise, with_type.drop(columns="sample_type")):
        pd.testing.assert_series_equal(assign_row_roles(variant, prefixes), baseline)


@PROPERTY_SETTINGS
@given(frame=tag_frames(), data=st.data())
def test_tag_with_configured_prefix_always_gets_that_role(frame, data) -> None:
    _, prefixes, eff = frame
    role = data.draw(st.sampled_from([RowRole.CRM, RowRole.STANDARD]))
    suffix = data.draw(st.text(max_size=8))
    tag = data.draw(PAD) + data.draw(messy_spelling(eff[role])).strip() + suffix + data.draw(PAD)

    roles = assign_row_roles(pd.DataFrame({"sample_tag": [tag]}), prefixes)

    assert roles.iloc[0] == role.value, (tag, prefixes)
