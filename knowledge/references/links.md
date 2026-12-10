---
type: Fact
title: Reference Links
description:
  "External papers, tools, networks, and internal repo references for ROAP
  project"
tags: [references, links, frontiers, pyco2sys, goa-on, oa-africa]
generated: { by: agent/cli, at: "2026-10-02T00:42:43Z" }
status: stable
---

# Reference Links and Resources

## External References

- **Frontiers 2021 Paper**:
  https://www.frontiersin.org/articles/10.3389/fmars.2021.705638 - Data standard
  schema
- **PyCO2SYS Docs**: https://pyco2sys.readthedocs.io/en/latest/ - Core math
  engine API
- **PyCO2SYS v2 Beta**: Evaluate against v1 stability
- **GOA-ON Data Portal**: https://goa-on.org/ - Export target compatibility
- **SDG 14.3.1 Data Portal** (IOC-UNESCO): https://oa.iode.org - Where GOA-ON
  asks for discrete data to go; target of `roap export` (ADR-0001 amendment,
  2026-12-08)
  - Data template: https://oceanexpert.org/downloadFile/44711
  - Metadata template (240 rows): https://oceanexpert.org/downloadFile/44740
  - Metadata instructions: https://oceanexpert.org/downloadFile/44351
  - Methodology: https://oceanexpert.org/downloadFile/44514
  - GOA-ON invitation to submit data (2024), with the preferred route:
    https://goa-on.org/documents/misc/GOA-ON_2024_SDG_14.3.1_data_invitation.pdf
  - What these documents say for the questions in #20:
    [submission guidance](../domain/sdg1431-submission-guidance.md)
- **IODE national data centres**: https://iode.org/about/community/ - Where to
  look for a country's NODC before uploading to the portal directly
- **IOC Data Policy and Terms of Use (2023)**:
  https://iode.org/resources/ioc-data-policy-and-terms-of-use-2023/ - Licence
  and sharing terms for IOC data
- **NOAA NCEI OCADS**:
  https://ncei.noaa.gov/access/ocean-carbon-acidification-data-system/submission.html -
  The other archive route; takes international data and mints DOIs
  ([FAQ](https://www.ncei.noaa.gov/access/ocean-carbon-acidification-data-system/faq.html))
- **OA-Africa Network**: https://www.oa-africa.net/ - Regional adoption context
- **Lueker et al. (2000)**: Equilibrium constants set (opt_k_carbonic=10) -
  project default
- **Dickson CRM Batches**: NOAA OCADS - Certified TA values
- **Orr et al. (2005)**: Ω_aragonite undersaturation precedes calcite
- **Moras et al. (2023)**: pH scale mixing corrupts carbonate calculations
- **Keep a Changelog**: https://keepachangelog.com/ - CHANGELOG.md format

## Internal References

- **Prototype Repo**: https://github.com/reez-png/oa_pipeline (git submodule at
  references/prototype/oa_pipeline/)
- **ROAP Repo**: https://github.com/uw-ssec/roap
- **CARBONATE_CHEMISTRY_KNOWLEDGE.md**: Authoritative domain reference
- **EPIC.md**: Delivery plan with 6 priority phases
- **AI-PRD.md**: AI-Friendly Product Requirements Document
