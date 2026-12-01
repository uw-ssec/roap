# QC Flag Scale & Column Naming Reference

> **Verified against the paper:** the table below is Table 2 ("Consolidated
> primary level quality control (QC) flags") of the paper, checked on
> 2026-11-30. It consolidates three prior WOCE-era flag schemes into one scale.

## QC flag scale

| Flag | Meaning                       |
| ---- | ----------------------------- |
| 0    | Interpolated data\*           |
| 1    | Not evaluated/quality unknown |
| 2    | Acceptable                    |
| 3    | Questionable                  |
| 4    | Known bad                     |
| 6    | Median of replicates          |
| 9    | Missing value                 |

\* "GLODAP also uses flag 0 to indicate calculated data." Flag 0 is mainly for
data products and should not be used in submitted data unless interpolated or
calculated values are included. Flags 5, 7 and 8 are not defined. Use only one
numeric flag per QC field: the median of replicates gets 6, not both 2 and 6.
Source: Table 2 of the paper
(https://www.frontiersin.org/journals/marine-science/articles/10.3389/fmars.2021.705638/full#T2).

## Column naming — legacy vs. standard

Examples of the clarification the paper recommends (confirmed pattern from the
paper's stated examples — extend this table as more legacy-to-standard mappings
are identified during the codebase audit):

| Legacy WOCE Exchange abbreviation | Standard clarified name            |
| --------------------------------- | ---------------------------------- |
| `SILCAT`                          | Silicate                           |
| `NH4`                             | Ammonium                           |
| `PHSPHT`                          | Phosphate _(verify against paper)_ |
| `NITRAT`                          | Nitrate _(verify against paper)_   |

## Missing value sentinel

`-999` — universal across all fields, regardless of data type. On export,
normalize any of the following raw representations to `-999`:

- Blank / empty cell
- `NA`, `N/A`, `NaN`
- `null` / `None`

## Action item for the codebase audit (Phase 1)

Build the full legacy-to-standard column mapping table by cross-referencing:

1. The existing spreadsheet/script column headers (from the codebase audit)
2. The paper's complete recommended naming table
3. GOA-ON data portal's expected field names, if published separately

This becomes the input mapping layer referenced in the parent `SKILL.md`.
