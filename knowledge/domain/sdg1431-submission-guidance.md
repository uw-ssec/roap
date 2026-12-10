---
type: Fact
title:
  What published guidance says about submitting discrete data to the SDG 14.3.1
  portal
description:
  "Guidance found on 2026-12-10 for the six questions to the lab in #20: route,
  licence, sampling time, calculated values, missing values and flags, plus the
  uncertainty and pH-method requirements; suggestions only, nothing decided."
tags: [sdg1431, goa-on, export, guidance, qc-flags, licence, ocads, p3]
generated: { by: agent/claude-code, at: "2026-12-10T19:21:04Z" }
status: draft
---

## Scope and status

This note records what published guidance says about the six questions to the
lab in [#20](https://github.com/uw-ssec/roap/issues/20), and about two
requirements those questions did not cover. It was found on 2026-12-10 and
posted to the lab as suggested answers in
[this comment](https://github.com/uw-ssec/roap/issues/20#issuecomment-7597612162).

Nothing here is a decision. The lab has not answered, and `roap export` is
unchanged. The choices the export makes today are in
[export design](../decisions/sdg1431-export-design.md).

How it was checked: an AI agent read the IOC methodology, the metadata
instructions and the GOA-ON invitation from the downloaded files. The quotes
from Jiang et al. (2021), the IOC Data Policy and the OCADS pages are as a fetch
agent reported them. No human has checked the quotes.

## What the guidance says

### Route (question 1)

- GOA-ON's 2024 invitation: "The preference is for data submission to IOC
  through an NODC if one is available for your country. However, if you do not
  have access to a suitable NODC, you can submit Indicator data directly to the
  IOC through the online SDG 14.3.1 Data Portal."
- The reason: indicator data "must be validated as national data submissions
  from the Member States of IOC", through a National Oceanographic Data Centre
  (NODC), a National Statistical Office or an agency the country names. Where a
  country has no NODC, IODE can help set up an Associated Data Unit.
- IOC collects the data once a year. The sixth collection closed on 2025-01-13.
- IOC is building a federated system so that a data set submitted to one
  database reaches the others. Until then it asks for submission through the
  portal.
- The portal's metadata sheet asks for the URL of the data set "at the relevant
  data centre" and for its DOI. It therefore expects an archive copy elsewhere.
- OCADS (NOAA NCEI) accepts data "from the international community", requires no
  specific file format and mints a DOI on request.

### Account and licence (question 2)

- The metadata sheet has one block for the investigator (entries 6.1 to 6.8) and
  one for the person submitting the data (7.1 to 7.8). It recommends a person
  identifier (OceanExpert, ORCID or Researcher ID) for both.
- The IOC Data Policy and Terms of Use (2023), section 4: data should be
  licensed "under a minimally restrictive and voluntary common-use licence that
  grants permission, ensures proper attribution". It names the Creative Commons
  family as an example and no default licence.
- Section 7 of the policy allows restrictions for "valid reasons". The word
  embargo does not appear in it.

### Sampling time (question 3)

- Jiang et al. (2021): "All date and time information should be in UTC". The
  time of a bottle sample is the time the bottle was closed on the upcast.
- The paper gives no rule for a time that was never recorded.
- The metadata sheet takes the first and last day of measurement as a date alone
  or as a date with time (entries 11.1 and 11.2).

### Calculated values (question 4)

- Jiang et al. (2021): "It is recommended that for data sharing and data
  publication purposes, calculated values not be included in the files, or if
  they are it must be clearly indicated in the metadata."
- The IOC methodology asks for "two variables characterizing the carbonate
  system: pH, TA, DIC or pCO2, plus precise location, temperature, salinity and
  hydrostatic pressure (depth)".
- The methodology does not forbid calculated values. It accepts pH "measured
  either directly or calculated based on data of two other parameters", and the
  metadata sheet asks whether TA was measured or calculated (entry 21.5). A
  calculated value must be declared as one.

### Missing values (question 5)

- Jiang et al. (2021) recommend `-999` in data files and flag 9 in the flag
  column. A column with no measurements should be deleted.
- The portal's templates and the methodology name no missing-value code.

### Flags and REVIEW or FAIL rows (question 6)

- Jiang et al. (2021): "the use of one QC flag column for several variables is
  discouraged". The only row-level flag in their Table 1 is `Niskin_flag`, for
  problems with the bottle itself.
- Jiang et al. (2021): replicates from one bottle are reported as the median,
  with flag 6. The paper gives no rule for replicates that disagree, and none on
  whether values with flag 3 or 4 stay in a submitted file.
- The IOC methodology makes the scientists who collected the data responsible
  for primary quality control. That includes "identifying and flagging of
  outliers" and "making determinations regarding validity of those outlying
  points".
- The methodology: the standard deviation and the range of replicates should be
  reported. The metadata sheet has a row per variable for the repetition of
  sampling and one for uncertainty.
- Flag scheme: the metadata instructions point to the ODV list of quality flag
  sets
  (https://odv.awi.de/fileadmin/user_upload/odv/misc/ODV4_QualityFlagSets.pdf)
  for the "flag scheme" rows. The GOA-ON invitation asks for a "data quality
  flag (e.g., WOCE flags) for core variables". This bears on the flag scheme
  uncertainty in [export design](../decisions/sdg1431-export-design.md).

## Suggested answers posted in #20

| #   | Suggested answer                                                                                                      |
| --- | --------------------------------------------------------------------------------------------------------------------- |
| 1   | Check for a national data centre first; if there is none, upload directly to the portal. Archive at OCADS as well.    |
| 2   | The data manager submits and the PI is named as investigator. CC BY 4.0, once the PI is ready to release the data.    |
| 3   | Take the time from the CTD cast files or the field log. If it cannot be found, leave it blank.                        |
| 4   | Leave calculated values out, as the export does.                                                                      |
| 5   | Blank cell with flag 9, as the export does.                                                                           |
| 6   | Keep every row. A person settles each REVIEW row before upload. Show what is left on the TA and pH flags (see below). |

For question 6 the comment proposes two flag changes in the data sheet. Neither
is implemented:

- A replicate conflict sets flag 3 on the variable whose replicates disagree, or
  on both TA and pH when that is not known.
- A failed DIC check sets flag 3 on both TA and pH. The check shows that the two
  do not agree; it does not show which one is wrong, so flag 4 would claim too
  much.

These two are the agent's reading of the guidance, not something a source
states.

## Requirements the six questions did not cover

- **Uncertainty is required.** The methodology: "All data submitted to SDG
  14.3.1 must include an estimate of measurement uncertainty in the metadata."
  `--metadata-values` does not fill the uncertainty rows.
- **The pH method decides the quality category.** The methodology has three
  categories. Climate quality (1) implies an uncertainty of about 0.003 in pH
  and 2 μmol/kg in TA. Weather quality (2) implies about 0.02 in pH and 10
  μmol/kg in TA. pH from glass electrodes is category 3, "measurements of
  undefined quality", and for those sites "no data values will be visualized".
  An expert group assigns the category after submission.
- The methodology also requires in situ temperature, the temperature of
  measurement when it differs, salinity and depth, and pH on the total scale.
  The data sheet carries all of these.

## Not confirmed

- The portal's licence options. A search summary of the portal's home page lists
  CC0, CC BY, CC BY-NC and an option that lets only IOC-UNESCO use the data for
  the indicator. The page itself was not read.
- Whether the portal leaves values with flag 3 or 4 out of the indicator's mean
  pH.
- Whether the lab's country has an NODC or an Associated Data Unit.
- The licence that applies to data archived at OCADS. Its pages do not state
  one.
- The last third of Jiang et al. (2021) was read as a summary only.
- The UN metadata document for indicator 14.3.1 was not read.

## Reading the IOC documents

The methodology (PDF) and the metadata instructions (XLSX) on oceanexpert.org
are binary downloads. A web fetch returns no usable text for them. Download them
and read them locally. The metadata instructions hold one sheet with two
columns: the help number and its description.

## What would change this note

- The lab's answers in #20.
- A reply from the IOC Secretariat on flags, or the portal's report on the first
  draft upload.
- A human check of the quotes.

## Sources

- GOA-ON invitation to submit SDG 14.3.1 data (2024):
  https://goa-on.org/documents/misc/GOA-ON_2024_SDG_14.3.1_data_invitation.pdf
- SDG 14.3.1 Indicator Methodology (IOC-UNESCO, May 2019):
  https://oceanexpert.org/downloadFile/44514
- SDG 14.3.1 metadata instructions: https://oceanexpert.org/downloadFile/44351
- Jiang et al. (2021):
  https://www.frontiersin.org/journals/marine-science/articles/10.3389/fmars.2021.705638/full
- IOC Data Policy and Terms of Use (2023):
  https://iode.org/resources/ioc-data-policy-and-terms-of-use-2023/
- OCADS submission steps:
  https://ncei.noaa.gov/access/ocean-carbon-acidification-data-system/submission.html
- OCADS FAQ:
  https://www.ncei.noaa.gov/access/ocean-carbon-acidification-data-system/faq.html

See also [Data Standards](data-standards.md),
[open question 11](../project/open-questions.md) and
[Reference Links](../references/links.md).
